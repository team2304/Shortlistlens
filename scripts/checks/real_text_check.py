"""Fail if the repo would hold real dataset text (ADR-006).

Two checks:
1. No path under data/external/ is ever committed.
2. No file shares a 12-word run with a local sample or derived item under
   <sample-root>/<dataset-id>/{sample,derived}/**/*.txt. Only hashes of the
   runs are compared, and findings print locations, never the text.

Usage: real_text_check.py [paths...] [--sample-root DIR]
Default paths: files git tracks or would add. Default sample root: <repo>/data/external.
"""

import argparse
import hashlib
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WINDOW = 12
PUNCTUATION = re.compile(r"[^\w\s]")
SKIP_MESSAGE = "real_text_check: no local sample, window check skipped"


def normalise(text: str) -> list[str]:
    """Lowercase, drop punctuation, split on whitespace."""
    return PUNCTUATION.sub("", text.lower()).split()


def window_hash(words: list[str]) -> bytes:
    return hashlib.blake2b(" ".join(words).encode("utf-8"), digest_size=8).digest()


def read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return None


def under_external(path: str) -> bool:
    p = path.replace("\\", "/").lower()
    return p.startswith("data/external/") or "/data/external/" in p


def load_sample(root: Path) -> tuple[dict[bytes, tuple[str, str]], int]:
    """Map each 12-word window hash to (dataset id, item id). Also return the item count."""
    index: dict[bytes, tuple[str, str]] = {}
    items = 0
    if not root.is_dir():
        return index, items
    for dataset in sorted(p for p in root.iterdir() if p.is_dir()):
        for part in ("sample", "derived"):
            for item in sorted((dataset / part).rglob("*.txt")):
                text = read_text(item)
                if text is None:
                    continue
                items += 1
                words = normalise(text)
                for i in range(len(words) - WINDOW + 1):
                    index.setdefault(window_hash(words[i : i + WINDOW]), (dataset.name, item.stem))
    return index, items


def words_with_lines(text: str) -> list[tuple[str, int]]:
    return [(w, n) for n, line in enumerate(text.splitlines(), 1) for w in normalise(line)]


def shared_runs(text: str, index: dict[bytes, tuple[str, str]]) -> list[tuple[int, str, str]]:
    """Return (start line, dataset id, item id), once per item, at its first matching window."""
    words = words_with_lines(text)
    seen: set[tuple[str, str]] = set()
    found = []
    for i in range(len(words) - WINDOW + 1):
        key = index.get(window_hash([w for w, _ in words[i : i + WINDOW]]))
        if key and key not in seen:
            seen.add(key)
            found.append((words[i][1], *key))
    return found


def default_paths() -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.splitlines() if result.returncode == 0 else []


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="*")
    parser.add_argument("--sample-root", type=Path, default=ROOT / "data" / "external")
    args = parser.parse_args(argv)
    paths = args.paths or default_paths()

    hits = 0
    for path in paths:
        if under_external(path):
            hits += 1
            print(f"{path}: under data/external/ (real data is never committed)")

    index, items = load_sample(args.sample_root)
    if not items:
        print(SKIP_MESSAGE)
        return 1 if hits else 0

    for path in paths:
        if under_external(path):
            continue
        file = Path(path) if Path(path).is_absolute() else ROOT / path
        text = read_text(file) if file.is_file() else None
        if text is None:
            continue
        for line, dataset, item in shared_runs(text, index):
            hits += 1
            print(f"{path}:{line}: shares a 12-word run with {dataset} item {item}")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
