"""Fail unless every tracked PDF or DOCX is listed with its SHA-256 and a synthetic source file.

Rendered resumes must come from our own synthetic text (hard rule 6). The manifest at
eval/datasets/renders.json maps each rendered file to the .txt it was made from, so a binary
file can never slip in from anywhere else. Prints paths and reasons only.

Usage: render_manifest.py
"""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = "eval/datasets/renders.json"
SUFFIXES = (".pdf", ".docx")
SYNTHETIC_DIRS = ("eval/datasets/", "data/synthetic/")


def tracked(root: Path) -> list[str]:
    """Tracked and staged files (the index), so a new binary fails before it is committed."""
    out = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, check=True)
    names = [n for n in out.stdout.decode("utf-8").split("\0") if n]
    return [n for n in names if n.lower().endswith(SUFFIXES)]


def problems(files: list[str], manifest: dict, root: Path) -> list[str]:
    found = []
    entries = {e["path"]: e for e in manifest.get("files", [])}
    for path in files:
        entry = entries.get(path)
        if entry is None:
            found.append(f"{path}: not listed in {MANIFEST}")
            continue
        if hashlib.sha256((root / path).read_bytes()).hexdigest() != entry.get("sha256"):
            found.append(f"{path}: SHA-256 differs from {MANIFEST}")
        source = entry.get("source", "")
        if not source.startswith(SYNTHETIC_DIRS):
            found.append(f"{path}: source is not a synthetic file ({source})")
        elif not (root / source).is_file():
            found.append(f"{path}: source {source} does not exist")
    for path in sorted(set(entries) - set(files)):
        found.append(f"{path}: listed in {MANIFEST} but no such tracked file")
    return found


def main(argv: list[str]) -> int:
    path = ROOT / MANIFEST
    manifest = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"files": []}
    found = problems(tracked(ROOT), manifest, ROOT)
    for line in found:
        print(line)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
