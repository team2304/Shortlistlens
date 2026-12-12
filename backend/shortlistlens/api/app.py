"""Recruiter app: a local FastAPI service plus a one-page UI (no Node build step).

Guardrails:
- Binds to 127.0.0.1 only (see run()); unknown Host headers are refused (DNS rebinding).
- Every state-changing request needs the `X-ShortlistLens: 1` header, which a cross-site
  form cannot send; no CORS is enabled.
- Uploads are parsed and redacted at upload time; the raw bytes are then dropped. The
  worker sends only redacted text to the local Ollama model (hard rules 1 and 4).
- The model never decides. The AI score is code-computed from verdicts; the recruiter can
  override any verdict, dismiss the AI result and record their own decision. Nothing here
  contacts a candidate (hard rule 2). Every change is written to the audit log.
"""

import csv
import hashlib
import io
import threading
import time
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from shortlistlens.isolate import prepare_isolated
from shortlistlens.pipeline.extract import PROMPT
from shortlistlens.pipeline.parse import MAX_UPLOAD_BYTES, ParseError
from shortlistlens.pipeline.score import score
from shortlistlens.schemas import RedactedDocument, RequirementVerdict, Requisition
from shortlistlens.screen import screen_redacted
from shortlistlens.store import Store, default_home
from shortlistlens.wording import shown_reason

ROOT = Path(__file__).resolve().parents[3]
STATIC = Path(__file__).resolve().parent / "static"
DEMO = ROOT / "data" / "synthetic" / "demo"
DEMO_REQ = DEMO / "req-python-backend-mid.json"
HEADER = "Screening aid only. A recruiter makes every decision."
CSRF_HEADER = "x-shortlistlens"
VIEW_AUDIT_GAP_S = 300
Decision = Literal["unreviewed", "shortlisted", "on_hold", "not_progressing"]
OverrideVerdict = Literal["met", "partial", "not_shown"]


class OverrideIn(BaseModel):
    requirement_id: str
    verdict: OverrideVerdict | None  # None clears the override
    reason: str = Field(min_length=3, max_length=500)


class DismissIn(BaseModel):
    dismissed: bool
    reason: str = Field(min_length=3, max_length=500)


class DeleteIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class DecisionIn(BaseModel):
    decision: Decision
    reason: str = Field(default="", max_length=500)


class Worker:
    """One background thread; one resume at a time (one local model loaded at a time)."""

    def __init__(self, store: Store, llm_factory: Callable[[], object], today: Callable[[], date],
                 extract_prompt: str | None):  # fmt: skip
        self.store, self.llm_factory, self.today = store, llm_factory, today
        self.extract_prompt = extract_prompt
        self.wake = threading.Event()
        self.stop = threading.Event()
        self.llm = None
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        self.thread = threading.Thread(target=self._loop, name="screening-worker", daemon=True)
        self.thread.start()

    def _loop(self) -> None:
        while not self.stop.is_set():
            if not self.run_pending():
                self.wake.wait(timeout=5)
                self.wake.clear()

    def run_pending(self) -> int:
        """Screen every queued candidate; returns how many were processed."""
        done = 0
        for cid in self.store.queued():
            if self.stop.is_set():
                break
            self.screen(cid)
            done += 1
        return done

    def screen(self, cid: int) -> None:
        cand = self.store.candidate(cid)
        req = self.store.requisition(cand["requisition_id"]) if cand else None
        if cand is None or req is None:
            return
        self.store.set_status(cid, "screening")
        try:
            if self.llm is None:
                self.llm = self.llm_factory()
            redacted = RedactedDocument(doc_id=f"c{cid}", text=cand["redacted_text"])
            r = screen_redacted(redacted, req, self.llm, self.today(), self.extract_prompt,
                                sha256=cand["sha256"])  # fmt: skip
        except Exception as err:  # noqa: BLE001 - any failure is shown, never guessed past
            self.store.set_status(cid, "error", f"screening failed: {type(err).__name__}")
            return
        self.store.save_result(cid, r.redacted_text, {
            "fit": r.fit.model_dump(),
            "verdicts": [v.model_dump() for v in r.verdicts],
            "profile": r.profile.model_dump(),
            "quotes_verified": list(r.shown_quotes_verified),
            "instruction_lines": r.instruction_lines,
            "model": getattr(self.llm, "model", "unknown"),
            "seconds": round(r.seconds, 1),
        })  # fmt: skip


def default_llm_factory():
    from shortlistlens.llm import DEFAULT_MODEL, LLM, OllamaTransport

    transport = OllamaTransport()
    transport.assert_local_model(DEFAULT_MODEL)  # hard rule 1: refuse cloud-forwarded models
    return LLM(model=DEFAULT_MODEL, transport=transport)


def recruiter_view(cand: dict, req: Requisition) -> dict:
    """Join AI output with the recruiter's overrides; the recruiter's word wins."""
    res = cand["result"]
    out = {k: v for k, v in cand.items() if k not in ("result", "redacted_text")}
    out["ai"] = None
    out["adjusted_score"] = None
    if res is None:
        return out
    verdicts = [RequirementVerdict(**v) for v in res["verdicts"]]
    adjusted = [
        v.model_copy(update={"verdict": cand["overrides"][v.requirement_id], "note": None})
        if v.requirement_id in cand["overrides"] else v
        for v in verdicts
    ]  # fmt: skip
    fit = score(verdicts, req)  # current weights; the stored score may predate an edit
    out["ai"] = {
        "score": fit.score,
        "complete": res["fit"]["complete"],
        "unparsed": res["fit"]["unparsed"],
        "unverified": res["fit"]["unverified"],
        "quotes_verified": res["quotes_verified"],
        "instruction_lines": res.get("instruction_lines", 0),
    }
    out["adjusted_score"] = score(adjusted, req).score if cand["overrides"] else None
    # Evidence first (Talent Head, Phase 6a): counts of the recruiter-adjusted verdicts.
    by_id = {v.requirement_id: v.verdict for v in adjusted}
    out["counts"] = {k: 0 for k in ("met", "partial", "not_shown", "unparsed")}
    for r, _tier in req.requirements():
        out["counts"][by_id.get(r.id, "unparsed")] += 1
    return out


def create_app(
    store: Store | None = None,
    llm_factory: Callable[[], object] = default_llm_factory,
    today: Callable[[], date] = date.today,
    start_worker: bool = True,
    extract_prompt: str | None = PROMPT,
    extra_hosts: tuple[str, ...] = (),
) -> FastAPI:
    store = store or Store(default_home() / "shortlistlens.db")
    worker = Worker(store, llm_factory, today, extract_prompt)
    app = FastAPI(title="ShortlistLens", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.store, app.state.worker = store, worker
    app.add_middleware(TrustedHostMiddleware,
                       allowed_hosts=["127.0.0.1", "localhost", *extra_hosts])  # fmt: skip

    @app.middleware("http")
    async def csrf_guard(request: Request, call_next):
        if request.method not in ("GET", "HEAD") and request.headers.get(CSRF_HEADER) != "1":
            return JSONResponse({"detail": "missing X-ShortlistLens header"}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; "
            "connect-src 'self'; frame-ancestors 'none'; form-action 'none'"
        )
        return response

    if start_worker:
        app.router.on_startup.append(worker.start)
        app.router.on_shutdown.append(worker.stop.set)

    def get_req(rid: str) -> Requisition:
        req = store.requisition(rid)
        if req is None:
            raise HTTPException(404, "requisition not found")
        return req

    def get_cand(cid: int) -> dict:
        cand = store.candidate(cid)
        if cand is None:
            raise HTTPException(404, "candidate not found")
        return cand

    def enqueue(rid: str, ext: str, raw: bytes) -> dict:
        sha = hashlib.sha256(raw).hexdigest()
        # File names often carry the candidate's name (Firstname_Lastname_CV.pdf). Only the
        # extension is used; the recruiter sees "<type> file <short hash>" (hard rule 4).
        # Only the extension is ever received: file names often carry the candidate's name.
        ext = "." + "".join(ch for ch in ext.lower() if ch.isalnum())[:8]
        ext = "" if ext == "." else ext
        ext = ext or ".txt"
        safe_name = f"{ext.lstrip('.')} file {sha[:8]}"
        try:
            redacted = prepare_isolated(raw, "upload" + ext, doc_id="upload")
        except ParseError as err:
            store.audit("system", "upload_refused", {"file": safe_name, "reason": str(err)},
                        requisition_id=rid)  # fmt: skip
            raise HTTPException(422, f"refused: {err}") from err
        except Exception as err:  # noqa: BLE001 - a crafted file must not crash the app
            reason = f"could not be read ({type(err).__name__})"
            store.audit("system", "upload_refused", {"file": safe_name, "reason": reason},
                        requisition_id=rid)  # fmt: skip
            raise HTTPException(422, "refused: the file could not be read") from err
        cid, created = store.add_candidate(rid, safe_name, sha, redacted.text)
        if created:
            worker.wake.set()
        return {"id": cid, "created": created}

    # --- pages -----------------------------------------------------------------------------

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/static/{name}", include_in_schema=False)
    def static(name: str):
        path = STATIC / Path(name).name
        if not path.is_file():
            raise HTTPException(404)
        return FileResponse(path)

    # --- requisitions ----------------------------------------------------------------------

    @app.get("/api/meta")
    def meta():
        return {"header": HEADER, "max_upload_bytes": MAX_UPLOAD_BYTES,
                "queued": len(store.queued())}  # fmt: skip

    @app.get("/api/requisitions")
    def list_requisitions():
        return [r.model_dump() for r in store.requisitions()]

    @app.post("/api/requisitions")
    def put_requisition(req: Requisition):
        store.put_requisition(req)
        return req.model_dump()

    @app.get("/api/demo/requisition")
    def demo_requisition():
        return Requisition.model_validate_json(DEMO_REQ.read_text(encoding="utf-8")).model_dump()

    @app.post("/api/requisitions/{rid}/demo-resumes")
    def demo_resumes(rid: str):
        get_req(rid)
        out = []
        for path in sorted(DEMO.glob("demo-*.txt")):  # synthetic resumes only
            out.append(enqueue(rid, path.suffix, path.read_bytes()))
        return out

    # --- candidates ------------------------------------------------------------------------

    @app.post("/api/requisitions/{rid}/candidates")
    async def upload(rid: str, request: Request, ext: str = ".txt"):
        get_req(rid)
        try:
            size = int(request.headers.get("content-length") or 0)
        except ValueError as err:
            raise HTTPException(400, "bad Content-Length") from err
        if size > MAX_UPLOAD_BYTES:
            raise HTTPException(413, f"file too large (limit {MAX_UPLOAD_BYTES} bytes)")
        body = bytearray()
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_UPLOAD_BYTES:
                raise HTTPException(413, f"file too large (limit {MAX_UPLOAD_BYTES} bytes)")
        # Parsing is CPU-bound; keep it off the event loop so one file can't freeze the UI.
        return await run_in_threadpool(enqueue, rid, ext, bytes(body))

    @app.get("/api/requisitions/{rid}/candidates")
    def list_candidates(rid: str):
        req = get_req(rid)
        rows = [recruiter_view(c, req) for c in store.candidates(rid)]

        def key(c):
            # A dismissed AI result must not decide the order: those rows go last, by upload.
            if c["ai_dismissed"]:
                return (1, 0, c["id"])
            s = c["adjusted_score"] if c["adjusted_score"] is not None else (
                c["ai"]["score"] if c["ai"] else -1)  # fmt: skip
            return (0, -s, c["id"])

        return sorted(rows, key=key)

    last_view: dict[int, float] = {}

    @app.get("/api/candidates/{cid}")
    def candidate(cid: int):
        cand = get_cand(cid)
        t = time.monotonic()
        if t - last_view.get(cid, -1e9) > VIEW_AUDIT_GAP_S:  # one entry per viewing session
            store.audit("recruiter", "candidate_viewed", {}, candidate_id=cid,
                        requisition_id=cand["requisition_id"])  # fmt: skip
        last_view[cid] = t
        req = get_req(cand["requisition_id"])
        out = recruiter_view(cand, req)
        out["redacted_text"] = cand["redacted_text"]
        out["verdicts"] = [
            v | {"reason": shown_reason(v.get("reason", ""), bool(v.get("quote")))}
            for v in (cand["result"]["verdicts"] if cand["result"] else [])
        ]
        out["profile"] = cand["result"]["profile"] if cand["result"] else None
        out["requirements"] = [
            {"id": r.id, "text": r.text, "tier": t, "weight": r.weight}
            for r, t in req.requirements()
        ]
        out["model"] = cand["result"]["model"] if cand["result"] else None
        return out

    @app.post("/api/candidates/{cid}/override")
    def override(cid: int, body: OverrideIn):
        cand = get_cand(cid)
        req = get_req(cand["requisition_id"])
        if body.requirement_id not in {r.id for r, _ in req.requirements()}:
            raise HTTPException(422, "unknown requirement id")
        overrides = dict(cand["overrides"])
        before = overrides.get(body.requirement_id)
        if body.verdict is None:
            overrides.pop(body.requirement_id, None)
        else:
            overrides[body.requirement_id] = body.verdict
        store.update_review(cid, overrides=overrides, action="verdict_override",
                            detail={"requirement_id": body.requirement_id, "before": before,
                                    "after": body.verdict, "reason": body.reason})  # fmt: skip
        return recruiter_view(get_cand(cid), req)

    @app.post("/api/candidates/{cid}/dismiss-ai")
    def dismiss(cid: int, body: DismissIn):
        get_cand(cid)
        action = "ai_result_dismissed" if body.dismissed else "ai_result_restored"
        store.update_review(cid, ai_dismissed=body.dismissed, action=action,
                            detail={"reason": body.reason})  # fmt: skip
        return {"ok": True}

    @app.post("/api/candidates/{cid}/decision")
    def decision(cid: int, body: DecisionIn):
        cand = get_cand(cid)
        store.update_review(cid, decision=body.decision, action="recruiter_decision",
                            detail={"before": cand["decision"], "after": body.decision,
                                    "reason": body.reason})  # fmt: skip
        return {"ok": True}

    @app.post("/api/candidates/{cid}/delete")
    def delete(cid: int, body: DeleteIn):
        cand = get_cand(cid)
        if cand["status"] == "screening":
            raise HTTPException(409, "wait until screening finishes")
        store.delete_candidate(cid, body.reason)
        return {"ok": True}

    @app.post("/api/candidates/{cid}/retry")
    def retry(cid: int):
        cand = get_cand(cid)
        if cand["status"] != "error":
            raise HTTPException(409, "only a failed screening can be retried")
        store.set_status(cid, "queued")
        store.audit("recruiter", "screening_retry", {}, candidate_id=cid,
                    requisition_id=cand["requisition_id"])  # fmt: skip
        worker.wake.set()
        return {"ok": True}

    # --- audit and export ------------------------------------------------------------------

    @app.get("/api/requisitions/{rid}/audit")
    def audit(rid: str):
        get_req(rid)
        return store.audit_log(rid)

    @app.get("/api/requisitions/{rid}/export.csv")
    def export(rid: str):
        req = get_req(rid)
        reqs = [r for r, _ in req.requirements()]
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow([HEADER])
        w.writerow(["candidate_id", "file", "status", "ai_score", "ai_complete", "adjusted_score",
                    "ai_dismissed", "recruiter_decision"] + [r.id for r in reqs])  # fmt: skip
        for c in list_candidates(rid):
            full = get_cand(c["id"])
            by_id = {v["requirement_id"]: v["verdict"] for v in
                     (full["result"]["verdicts"] if full["result"] else [])}  # fmt: skip
            cells = [
                (c["overrides"].get(r.id, by_id.get(r.id, "")) +
                 (" (recruiter)" if r.id in c["overrides"] else ""))
                for r in reqs
            ]  # fmt: skip
            ai = {} if c["ai_dismissed"] else (c["ai"] or {})  # a dismissed score stays out
            w.writerow([_cell(x) for x in [
                c["id"], c["filename"], c["status"], ai.get("score", ""), ai.get("complete", ""),
                c["adjusted_score"] if c["adjusted_score"] is not None else "",
                c["ai_dismissed"], c["decision"], *cells,
            ]])  # fmt: skip
        store.audit("recruiter", "csv_exported", {"rows": len(list_candidates(rid))},
                    requisition_id=rid)  # fmt: skip
        return Response(
            buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="shortlist-{_safe(rid)}.csv"'},
        )

    return app


def _cell(x) -> str:
    """CSV formula-injection guard: a cell that a spreadsheet would evaluate gets a quote."""
    s = str(x)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def _safe(s: str) -> str:
    return "".join(ch for ch in s if ch.isalnum() or ch in "-_")[:60] or "export"


def run() -> None:
    import os

    import uvicorn

    port = int(os.environ.get("SHORTLISTLENS_PORT", "8799"))
    print(f"ShortlistLens on http://127.0.0.1:{port}/  ({HEADER})")
    uvicorn.run(create_app(), host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    run()
