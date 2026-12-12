"""Local SQLite store for the recruiter app: requisitions, candidates, results, audit log.

Privacy by construction:
- Raw uploads are never stored. Only the redacted text (what the model saw, so evidence
  spans can be shown), the file hash and the upload's file name are kept.
- The IdentityRecord is not stored at all in this version (verification is Phase 5).
- The database lives in the user's local app-data folder (SHORTLISTLENS_HOME overrides),
  never inside the repo.
- The audit log is append-only: the store has no update or delete for it.
"""

import hashlib
import json
import os
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

from shortlistlens.schemas import Requisition

SCHEMA = """
CREATE TABLE IF NOT EXISTS requisitions (
  id TEXT PRIMARY KEY, body TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS candidates (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  requisition_id TEXT NOT NULL REFERENCES requisitions(id),
  filename TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  status TEXT NOT NULL,             -- queued | screening | done | refused | error
  status_reason TEXT NOT NULL DEFAULT '',
  redacted_text TEXT NOT NULL DEFAULT '',
  result TEXT,                      -- JSON: AI output (verdicts, profile, fit)
  overrides TEXT NOT NULL DEFAULT '{}',  -- JSON: requirement_id -> recruiter verdict
  ai_dismissed INTEGER NOT NULL DEFAULT 0,
  decision TEXT NOT NULL DEFAULT 'unreviewed',
  created_at TEXT NOT NULL,
  UNIQUE (requisition_id, sha256)
);
CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL,
  actor TEXT NOT NULL,              -- recruiter | system
  candidate_id INTEGER,
  requisition_id TEXT,
  action TEXT NOT NULL,
  detail TEXT NOT NULL              -- JSON
);
"""


def default_home() -> Path:
    env = os.environ.get("SHORTLISTLENS_HOME")
    if env:
        return Path(env)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "ShortlistLens"


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA secure_delete = ON")  # deleted rows are overwritten
        with self.lock:
            self.db.executescript(SCHEMA)
            # A crash mid-screening leaves rows "screening"; they go back to the queue.
            self.db.execute("UPDATE candidates SET status='queued' WHERE status='screening'")
            self.db.commit()

    # --- audit -----------------------------------------------------------------------------

    def _audit(self, actor, action, detail, candidate_id=None, requisition_id=None) -> None:
        self.db.execute(
            "INSERT INTO audit_log (at, actor, candidate_id, requisition_id, action, detail) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (now(), actor, candidate_id, requisition_id, action, json.dumps(detail)),
        )

    def audit(self, actor, action, detail, candidate_id=None, requisition_id=None) -> None:
        with self.lock:
            self._audit(actor, action, detail, candidate_id, requisition_id)
            self.db.commit()

    def audit_log(self, requisition_id: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM audit_log", ()
        if requisition_id:
            sql, args = sql + " WHERE requisition_id = ?", (requisition_id,)
        with self.lock:
            rows = self.db.execute(sql + " ORDER BY id", args).fetchall()
        return [dict(r) | {"detail": json.loads(r["detail"])} for r in rows]

    # --- requisitions ----------------------------------------------------------------------

    def put_requisition(self, req: Requisition) -> None:
        with self.lock:
            old = self.db.execute(
                "SELECT body FROM requisitions WHERE id = ?", (req.id,)
            ).fetchone()
            body = req.model_dump_json()
            self.db.execute(
                "INSERT INTO requisitions (id, body, created_at) VALUES (?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET body = excluded.body",
                (req.id, body, now()),
            )
            action = "requisition_updated" if old else "requisition_created"
            detail = {"title": req.title, "body_sha256": hashlib.sha256(body.encode()).hexdigest()}
            requeued = 0
            if old:
                detail["previous_body"] = json.loads(old["body"])  # lets a score change be traced
                detail["body"] = json.loads(body)
                if _judged_fields(detail["previous_body"]) != _judged_fields(detail["body"]):
                    # The model judged different requirements: old verdicts no longer apply.
                    cur = self.db.execute(
                        "UPDATE candidates SET status = 'queued', status_reason = "
                        "'requirements changed; screening again', result = NULL, overrides = '{}' "
                        "WHERE requisition_id = ? AND status IN ('done', 'error')",
                        (req.id,),
                    )
                    requeued = cur.rowcount
                detail["results_requeued"] = requeued
            self._audit("recruiter", action, detail, requisition_id=req.id)
            self.db.commit()

    def requisitions(self) -> list[Requisition]:
        with self.lock:
            rows = self.db.execute("SELECT body FROM requisitions ORDER BY created_at").fetchall()
        return [Requisition.model_validate_json(r["body"]) for r in rows]

    def requisition(self, rid: str) -> Requisition | None:
        with self.lock:
            row = self.db.execute("SELECT body FROM requisitions WHERE id = ?", (rid,)).fetchone()
        return Requisition.model_validate_json(row["body"]) if row else None

    # --- candidates ------------------------------------------------------------------------

    def add_candidate(
        self, rid: str, filename: str, sha256: str, redacted_text: str = ""
    ) -> tuple[int, bool]:
        """Returns (candidate id, created). The same file twice for one requisition is one row."""
        with self.lock:
            row = self.db.execute(
                "SELECT id FROM candidates WHERE requisition_id = ? AND sha256 = ?", (rid, sha256)
            ).fetchone()
            if row:
                return row["id"], False
            cur = self.db.execute(
                "INSERT INTO candidates (requisition_id, filename, sha256, redacted_text, status, "
                "created_at) VALUES (?, ?, ?, ?, 'queued', ?)",
                (rid, filename, sha256, redacted_text, now()),
            )
            cid = cur.lastrowid
            self._audit("recruiter", "resume_uploaded", {"filename": filename},
                        candidate_id=cid, requisition_id=rid)  # fmt: skip
            self.db.commit()
            return cid, True

    def set_status(self, cid: int, status: str, reason: str = "") -> None:
        with self.lock:
            self.db.execute(
                "UPDATE candidates SET status = ?, status_reason = ? WHERE id = ?",
                (status, reason, cid),
            )
            if status in ("refused", "error"):
                rid = self._rid(cid)
                self._audit("system", f"screening_{status}", {"reason": reason},
                            candidate_id=cid, requisition_id=rid)  # fmt: skip
            self.db.commit()

    def save_result(self, cid: int, redacted_text: str, result: dict) -> None:
        with self.lock:
            self.db.execute(
                "UPDATE candidates SET status = 'done', status_reason = '', redacted_text = ?, "
                "result = ? WHERE id = ?",
                (redacted_text, json.dumps(result), cid),
            )
            fit = result.get("fit", {})
            self._audit("system", "screening_done",
                        {"ai_score": fit.get("score"), "complete": fit.get("complete")},
                        candidate_id=cid, requisition_id=self._rid(cid))  # fmt: skip
            self.db.commit()

    def _rid(self, cid: int) -> str | None:
        row = self.db.execute("SELECT requisition_id FROM candidates WHERE id = ?", (cid,))
        r = row.fetchone()
        return r["requisition_id"] if r else None

    def queued(self) -> list[int]:
        with self.lock:
            rows = self.db.execute(
                "SELECT id FROM candidates WHERE status = 'queued' ORDER BY id"
            ).fetchall()
        return [r["id"] for r in rows]

    def candidate(self, cid: int) -> dict | None:
        with self.lock:
            row = self.db.execute("SELECT * FROM candidates WHERE id = ?", (cid,)).fetchone()
        return _row(row) if row else None

    def candidates(self, rid: str) -> list[dict]:
        with self.lock:
            rows = self.db.execute(
                "SELECT * FROM candidates WHERE requisition_id = ? ORDER BY id", (rid,)
            ).fetchall()
        return [_row(r) for r in rows]

    def delete_candidate(self, cid: int, reason: str) -> None:
        """Removes the candidate's stored text and results; the audit keeps no content."""
        with self.lock:
            rid = self._rid(cid)
            self.db.execute("DELETE FROM candidates WHERE id = ?", (cid,))
            self._audit("recruiter", "candidate_deleted", {"reason": reason},
                        candidate_id=cid, requisition_id=rid)  # fmt: skip
            self.db.commit()
            self.db.execute("VACUUM")

    def update_review(self, cid: int, *, overrides=None, ai_dismissed=None, decision=None,
                      action: str, detail: dict) -> None:  # fmt: skip
        with self.lock:
            if overrides is not None:
                self.db.execute("UPDATE candidates SET overrides = ? WHERE id = ?",
                                (json.dumps(overrides), cid))  # fmt: skip
            if ai_dismissed is not None:
                self.db.execute("UPDATE candidates SET ai_dismissed = ? WHERE id = ?",
                                (int(ai_dismissed), cid))  # fmt: skip
            if decision is not None:
                self.db.execute("UPDATE candidates SET decision = ? WHERE id = ?",
                                (decision, cid))  # fmt: skip
            self._audit("recruiter", action, detail, candidate_id=cid,
                        requisition_id=self._rid(cid))  # fmt: skip
            self.db.commit()


def _row(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["result"] = json.loads(d["result"]) if d["result"] else None
    d["overrides"] = json.loads(d["overrides"])
    d["ai_dismissed"] = bool(d["ai_dismissed"])
    return d


def _judged_fields(body: dict) -> list:
    """What the model is asked about. Weights are left out: scores are recomputed by code."""
    return [
        (r["id"], r["text"], r["kind"], r.get("min_years"))
        for r in body.get("must_haves", []) + body.get("nice_to_haves", [])
    ]
