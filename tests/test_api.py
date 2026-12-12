"""Recruiter app: upload -> screen -> review -> audit -> export, with a canned local model."""

import csv
import io
import json
import re
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from shortlistlens.api.app import _cell, create_app
from shortlistlens.llm import LLM
from shortlistlens.store import Store

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "data" / "synthetic" / "demo"
H = {"X-ShortlistLens": "1"}


class CannedTransport:
    """Answers like Ollama: empty profile; Met with the quote 'Python' for every requirement."""

    def __init__(self):
        self.bodies = []

    def chat(self, body):
        self.bodies.append(body)
        if body["format"].get("title", "").startswith("ExtractOut"):
            content = {key: [] for key in body["format"]["properties"]}
        else:
            ids = re.findall(r'"id": "([\w-]+)"', body["messages"][1]["content"])
            content = {"verdicts": [{"requirement_id": i, "verdict": "met", "quote": "Python",
                                     "reason": "r"} for i in ids]}  # fmt: skip
        return {"message": {"role": "assistant", "content": json.dumps(content)}}


@pytest.fixture
def env(tmp_path):
    transport = CannedTransport()
    app = create_app(
        store=Store(tmp_path / "t.db"),
        llm_factory=lambda: LLM(model="test-local", transport=transport),
        today=lambda: date(2026, 12, 12),
        start_worker=False,
        extra_hosts=("testserver",),
    )
    client = TestClient(app)
    demo = client.get("/api/demo/requisition").json()
    assert client.post("/api/requisitions", json=demo, headers=H).status_code == 200
    return client, app, transport, demo["id"]


def upload(client, rid, name, raw):
    return client.post(f"/api/requisitions/{rid}/candidates", params={"ext": Path(name).suffix},
                       content=raw, headers=H)  # fmt: skip


def test_writes_without_the_csrf_header_are_refused(env):
    client, _, _, rid = env
    r = client.post(f"/api/requisitions/{rid}/candidates", params={"filename": "a.txt"},
                    content=b"Python developer")  # fmt: skip
    assert r.status_code == 403


def test_unknown_host_is_refused(env):
    client, *_ = env
    assert client.get("/api/meta", headers={"Host": "evil.example.com"}).status_code == 400


def test_upload_screen_and_shortlist(env):
    client, app, transport, rid = env
    raw = (DEMO / "demo-01-strong.txt").read_bytes()
    r = upload(client, rid, "demo-01-strong.txt", raw)
    assert r.status_code == 200 and r.json()["created"]
    assert upload(client, rid, "again.txt", raw).json()["created"] is False  # dedup by hash
    assert app.state.worker.run_pending() == 1
    rows = client.get(f"/api/requisitions/{rid}/candidates").json()
    assert rows[0]["status"] == "done" and rows[0]["ai"]["complete"]
    # Only redacted text reached the model: no email address from the synthetic resume.
    sent = " ".join(m["content"] for b in transport.bodies for m in b["messages"])
    assert "@example.com" not in sent and "[REDACTED]" in sent
    detail = client.get(f"/api/candidates/{rows[0]['id']}").json()
    assert "@example.com" not in detail["redacted_text"]
    assert all(v["span"] for v in detail["verdicts"] if v["verdict"] == "met")


def test_refused_upload_is_reported_and_audited(env):
    client, _, _, rid = env
    r = upload(client, rid, "cv.exe", b"MZ\x90\x00")
    assert r.status_code == 422 and "unsupported" in r.json()["detail"]
    actions = [a["action"] for a in client.get(f"/api/requisitions/{rid}/audit").json()]
    assert "upload_refused" in actions


def test_override_dismiss_decision_are_audited_and_change_the_adjusted_score(env):
    client, app, _, rid = env
    cid = upload(client, rid, "d.txt", (DEMO / "demo-02-partial.txt").read_bytes()).json()["id"]
    app.state.worker.run_pending()
    req_id = client.get(f"/api/candidates/{cid}").json()["requirements"][0]["id"]
    bad = client.post(
        f"/api/candidates/{cid}/override",
        headers=H,
        json={"requirement_id": req_id, "verdict": "not_shown", "reason": ""},
    )
    assert bad.status_code == 422  # a reason is required
    r = client.post(f"/api/candidates/{cid}/override", headers=H,
                    json={"requirement_id": req_id, "verdict": "not_shown",
                          "reason": "quote is about coursework"})  # fmt: skip
    assert r.status_code == 200
    view = r.json()
    assert view["adjusted_score"] < view["ai"]["score"]
    client.post(f"/api/candidates/{cid}/dismiss-ai", headers=H,
                json={"dismissed": True, "reason": "judging manually"})  # fmt: skip
    client.post(f"/api/candidates/{cid}/decision", headers=H,
                json={"decision": "shortlisted", "reason": ""})  # fmt: skip
    log = client.get(f"/api/requisitions/{rid}/audit").json()
    actions = [a["action"] for a in log]
    for a in ("resume_uploaded", "screening_done", "verdict_override", "ai_result_dismissed",
              "recruiter_decision"):  # fmt: skip
        assert a in actions
    ov = next(a for a in log if a["action"] == "verdict_override")
    assert ov["detail"]["reason"] == "quote is about coursework" and ov["actor"] == "recruiter"


def test_only_recruiter_decisions_exist_and_nothing_is_automatic(env):
    client, app, _, rid = env
    cid = upload(client, rid, "d.txt", (DEMO / "demo-03-weak.txt").read_bytes()).json()["id"]
    app.state.worker.run_pending()
    assert client.get(f"/api/candidates/{cid}").json()["decision"] == "unreviewed"
    bad = client.post(f"/api/candidates/{cid}/decision", headers=H,
                      json={"decision": "rejected_and_emailed"})  # fmt: skip
    assert bad.status_code == 422


def test_csv_export_guards_formula_cells(env):
    client, app, _, rid = env
    upload(client, rid, "=HYPERLINK(1).txt", b"Python developer since 2019 with Django")
    app.state.worker.run_pending()
    r = client.get(f"/api/requisitions/{rid}/export.csv")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows[0][0].startswith("Screening aid only")
    assert "HYPERLINK" not in r.text  # the upload's file name is never kept
    assert _cell("-1") == "'-1" and _cell("ok") == "ok"


def test_model_failure_is_shown_and_can_be_retried(env, tmp_path):
    client, app, _, rid = env

    def broken():
        raise ConnectionError("ollama down")

    app.state.worker.llm_factory = broken
    cid = upload(client, rid, "d.txt", b"Python developer since 2019").json()["id"]
    app.state.worker.run_pending()
    c = client.get(f"/api/candidates/{cid}").json()
    assert c["status"] == "error" and c["ai"] is None
    assert client.post(f"/api/candidates/{cid}/retry", headers=H).status_code == 200
    assert client.get(f"/api/candidates/{cid}").json()["status"] == "queued"


def test_security_headers_and_ui_served(env):
    client, *_ = env
    r = client.get("/")
    assert r.status_code == 200 and "ShortlistLens" in r.text
    assert "script-src 'self'" in r.headers["content-security-policy"]
    assert client.get("/static/..%2F..%2Fstore.py").status_code == 404
    js = client.get("/static/app.js").text
    assert ".innerHTML" not in js and "insertAdjacentHTML" not in js


def test_file_name_is_never_stored_or_shown(env):
    client, app, _, rid = env
    upload(client, rid, "Jordan_Rivera_CV.txt", b"Python developer since 2019 with Django")
    app.state.worker.run_pending()
    everything = (
        client.get(f"/api/requisitions/{rid}/candidates").text
        + client.get(f"/api/requisitions/{rid}/audit").text
        + client.get(f"/api/requisitions/{rid}/export.csv").text
    )
    assert "Jordan" not in everything and "Rivera" not in everything


def test_bad_content_length_is_refused(env):
    client, _, _, rid = env
    r = client.post(
        f"/api/requisitions/{rid}/candidates",
        params={"filename": "a.txt"},
        content=b"x",
        headers=H | {"Content-Length": "abc"},
    )
    assert r.status_code in (400, 422)


def test_dismissed_result_is_unranked_and_kept_out_of_the_csv(env):
    client, app, _, rid = env
    a = upload(client, rid, "a.txt", (DEMO / "demo-01-strong.txt").read_bytes()).json()["id"]
    b = upload(client, rid, "b.txt", (DEMO / "demo-03-weak.txt").read_bytes()).json()["id"]
    app.state.worker.run_pending()
    client.post(f"/api/candidates/{a}/dismiss-ai", headers=H,
                json={"dismissed": True, "reason": "judging manually"})  # fmt: skip
    rows = client.get(f"/api/requisitions/{rid}/candidates").json()
    assert [r["id"] for r in rows] == [b, a]
    lines = list(csv.reader(io.StringIO(client.get(f"/api/requisitions/{rid}/export.csv").text)))
    dismissed = next(row for row in lines[2:] if row[0] == str(a))
    assert dismissed[3] == "" and dismissed[6] == "True"


def test_requisition_edit_is_audited_with_before_and_after(env):
    client, _, _, rid = env
    req = client.get("/api/demo/requisition").json()
    req["must_haves"][0]["weight"] = 1
    client.post("/api/requisitions", json=req, headers=H)
    upd = [a for a in client.get(f"/api/requisitions/{rid}/audit").json()
           if a["action"] == "requisition_updated"][-1]  # fmt: skip
    assert upd["detail"]["body"]["must_haves"][0]["weight"] == 1
    assert upd["detail"]["previous_body"]["must_haves"][0]["weight"] != 1


def test_delete_removes_text_and_audits_without_content(env):
    client, app, _, rid = env
    cid = upload(client, rid, "a.txt", b"Python developer since 2019 with Django").json()["id"]
    app.state.worker.run_pending()
    assert client.post(f"/api/candidates/{cid}/delete", headers=H,
                       json={"reason": "candidate asked"}).status_code == 200  # fmt: skip
    assert client.get(f"/api/candidates/{cid}").status_code == 404
    log = client.get(f"/api/requisitions/{rid}/audit").json()
    deleted = [a for a in log if a["action"] == "candidate_deleted"]
    assert deleted and "Django" not in json.dumps(log)


def test_requirement_change_requeues_and_weight_change_rescores(env):
    client, app, _, rid = env
    cid = upload(client, rid, "a.txt", (DEMO / "demo-02-partial.txt").read_bytes()).json()["id"]
    app.state.worker.run_pending()
    req = client.get("/api/demo/requisition").json()
    req["nice_to_haves"][0]["weight"] = 9  # weight only: rescored, not re-screened
    client.post("/api/requisitions", json=req, headers=H)
    assert client.get(f"/api/candidates/{cid}").json()["status"] == "done"
    req["must_haves"][0]["text"] = "5 or more years of Python"
    client.post("/api/requisitions", json=req, headers=H)
    c = client.get(f"/api/candidates/{cid}").json()
    assert c["status"] == "queued" and c["ai"] is None


def test_candidate_views_are_audited_once_per_session(env):
    client, app, _, rid = env
    cid = upload(client, rid, "a.txt", b"Python developer since 2019").json()["id"]
    client.get(f"/api/candidates/{cid}")
    client.get(f"/api/candidates/{cid}")
    views = [a for a in client.get(f"/api/requisitions/{rid}/audit").json()
             if a["action"] == "candidate_viewed"]  # fmt: skip
    assert len(views) == 1


def test_counts_follow_overrides(env):
    client, app, _, rid = env
    cid = upload(client, rid, "a.txt", (DEMO / "demo-01-strong.txt").read_bytes()).json()["id"]
    app.state.worker.run_pending()
    before = next(r for r in client.get(f"/api/requisitions/{rid}/candidates").json()
                  if r["id"] == cid)["counts"]  # fmt: skip
    req_id = client.get(f"/api/candidates/{cid}").json()["requirements"][0]["id"]
    client.post(f"/api/candidates/{cid}/override", headers=H,
                json={"requirement_id": req_id, "verdict": "not_shown",
                      "reason": "checked by hand"})  # fmt: skip
    after = next(r for r in client.get(f"/api/requisitions/{rid}/candidates").json()
                 if r["id"] == cid)["counts"]  # fmt: skip
    assert after["met"] == before["met"] - 1 and after["not_shown"] == before["not_shown"] + 1
    assert sum(after.values()) == len(client.get(f"/api/candidates/{cid}").json()["requirements"])


def test_a_file_name_sent_by_an_old_client_is_ignored(env):
    client, app, _, rid = env
    client.post(f"/api/requisitions/{rid}/candidates",
                params={"filename": "Jane_Doe_CV.txt", "ext": ".txt"},
                content=b"Python developer since 2019", headers=H)  # fmt: skip
    rows = app.state.store.db.execute("SELECT * FROM candidates").fetchall()
    log = client.get(f"/api/requisitions/{rid}/audit").text
    assert "Jane" not in str([tuple(r) for r in rows]) and "Jane" not in log
