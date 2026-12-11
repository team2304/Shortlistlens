"""Run every repository check. Exit 1 if any fails."""

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHECKS = [
    "forbidden_words.py",
    "identity_check.py",
    "large_files.py",
    "secrets_scan.py",
    "real_text_check.py",
    "render_manifest.py",
    "labels_check.py",  # dev labels only; test labels via --split test in a labelling session
]


def main() -> int:
    failed = []
    for check in CHECKS:
        result = subprocess.run([sys.executable, str(HERE / check)], check=False)
        status = "ok" if result.returncode == 0 else "FAILED"
        print(f"[{status}] {check}")
        if result.returncode != 0:
            failed.append(check)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
