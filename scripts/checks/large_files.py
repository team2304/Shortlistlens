"""Fail on files over 5 MB (resume batches, models and dumps don't belong in git).

Usage: large_files.py [paths...]   (default: files tracked or staged in git)
"""

import subprocess
import sys
from pathlib import Path

LIMIT = 5 * 1024 * 1024
ROOT = Path(__file__).resolve().parents[2]


def files(args: list[str]) -> list[Path]:
    if args:
        return [Path(a) for a in args]
    out = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
    ).stdout
    return [ROOT / line for line in out.splitlines() if line]


def main(argv: list[str]) -> int:
    hits = 0
    for path in files(argv):
        if path.is_file() and path.stat().st_size > LIMIT:
            hits += 1
            print(f"{path}: {path.stat().st_size / 1e6:.1f} MB > 5 MB")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
