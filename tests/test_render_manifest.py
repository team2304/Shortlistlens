"""render_manifest.py: every tracked PDF/DOCX is listed with its SHA-256 and synthetic source."""

import hashlib
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("rm", ROOT / "scripts/checks/render_manifest.py")
rm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rm)


def setup(tmp_path, entries=None, files=("eval/datasets/dev/s-py-01.pdf",)):
    src = tmp_path / "eval/datasets/dev/s-py-01.txt"
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text("synthetic\n", encoding="utf-8")
    for f in files:
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_bytes(b"%PDF-1.4 synthetic")
    sha = hashlib.sha256(b"%PDF-1.4 synthetic").hexdigest()
    if entries is None:
        entries = [{"path": f, "sha256": sha, "source": "eval/datasets/dev/s-py-01.txt"}
                   for f in files]  # fmt: skip
    return list(files), {"files": entries}


def test_no_binaries_and_an_empty_manifest_pass(tmp_path):
    assert rm.problems([], {"files": []}, tmp_path) == []


def test_listed_file_with_matching_hash_and_source_passes(tmp_path):
    tracked, manifest = setup(tmp_path)
    assert rm.problems(tracked, manifest, tmp_path) == []


def test_unlisted_file_fails(tmp_path):
    tracked, _ = setup(tmp_path)
    assert any("not listed" in p for p in rm.problems(tracked, {"files": []}, tmp_path))


def test_hash_mismatch_fails(tmp_path):
    tracked, manifest = setup(tmp_path)
    manifest["files"][0]["sha256"] = "0" * 64
    assert any("SHA-256" in p for p in rm.problems(tracked, manifest, tmp_path))


def test_missing_or_non_synthetic_source_fails(tmp_path):
    tracked, manifest = setup(tmp_path)
    manifest["files"][0]["source"] = "eval/datasets/dev/missing.txt"
    assert any("source" in p for p in rm.problems(tracked, manifest, tmp_path))
    manifest["files"][0]["source"] = "docs/STATUS.md"
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/STATUS.md").write_text("x", encoding="utf-8")
    assert any("synthetic" in p for p in rm.problems(tracked, manifest, tmp_path))


def test_stale_entry_for_a_missing_file_fails(tmp_path):
    _, manifest = setup(tmp_path)
    assert any("no such tracked file" in p for p in rm.problems([], manifest, tmp_path))


def test_the_repo_passes():
    assert rm.main([]) == 0
    assert json.loads((ROOT / rm.MANIFEST).read_text(encoding="utf-8"))["files"] is not None
