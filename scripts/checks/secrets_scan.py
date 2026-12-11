"""Fail if detect-secrets finds a likely secret.

Usage: secrets_scan.py [paths...]   (default: files tracked or staged in git)
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def files(args: list[str]) -> list[str]:
    if args:
        return args
    out = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
    ).stdout
    return [line for line in out.splitlines() if line and not line.endswith(".lock")]


SCAN = "import sys; from detect_secrets.main import main; sys.exit(main(sys.argv[1:]))"


def scan(cwd: Path, names: list[str]) -> dict:
    """detect-secrets skips paths outside its working folder, so scan from each file's folder."""
    result = subprocess.run(
        [sys.executable, "-c", SCAN, "scan", *names],
        capture_output=True,
        text=True,
        cwd=cwd,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr or result.stdout)
    return json.loads(result.stdout).get("results", {})


def main(argv: list[str]) -> int:
    targets = files(argv)
    if not targets:
        return 0
    groups: dict[Path, list[str]] = {}
    for t in targets:
        path = (ROOT / t) if not Path(t).is_absolute() else Path(t)
        groups.setdefault(path.parent, []).append(path.name)
    hits = 0
    for folder, names in groups.items():
        for filename, secrets in scan(folder, names).items():
            for s in secrets:
                hits += 1
                print(f"{folder / filename}:{s['line_number']}: possible {s['type']}")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
