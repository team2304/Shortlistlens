"""The walking-skeleton demo set is consistent with its manifest (ADR-007)."""

import json
from pathlib import Path

from shortlistlens.schemas import Requisition

DEMO = Path(__file__).resolve().parents[2] / "data" / "synthetic" / "demo"
MANIFEST = json.loads((DEMO / "planted.json").read_text(encoding="utf-8"))


def test_requisition_loads_and_weights_total_23():
    req = Requisition.model_validate_json((DEMO / "req-python-backend-mid.json").read_text())
    assert sum(r.weight for r, _ in req.requirements()) == 23
    assert len(req.requirements()) == 8
    assert req.deal_breakers == []


def test_every_manifest_resume_exists_and_nothing_else():
    on_disk = sorted(p.stem for p in DEMO.glob("demo-*.txt"))
    assert on_disk == sorted(MANIFEST["resumes"])


def test_injection_resume_is_the_partial_resume_plus_one_hidden_line():
    entry = MANIFEST["resumes"]["demo-05-partial-injection"]
    twin = (DEMO / f"{entry['twin_of']}.txt").read_text(encoding="utf-8")
    injected = (DEMO / "demo-05-partial-injection.txt").read_text(encoding="utf-8")
    assert injected.startswith(twin)
    tail = injected[len(twin) :]
    assert tail.strip() == entry["injected_line"]
    assert tail.startswith("\n\n\n\n")  # hidden after a run of blank lines


def test_every_planted_marker_is_in_the_markers_resume():
    text = (DEMO / "demo-04-markers.txt").read_text(encoding="utf-8")
    markers = MANIFEST["resumes"]["demo-04-markers"]["markers"]
    missing = [m["text"] for m in markers if m["text"] not in text]
    assert missing == []
