"""Self-consistency of the Talent Head's labels (docs/LABELLING.md §9); prints counts only.

uv run python -I scripts/eval/self_consistency.py
"""

import json
import sys
from pathlib import Path

from shortlistlens.evaluation import self_consistency

ROOT = Path(__file__).resolve().parents[2]
FAMILY_OF = {"req-python-backend": "python-backend", "req-js-frontend": "js-frontend",
             "req-qa": "qa"}  # fmt: skip


def load(path: Path) -> list[dict]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(x) for x in lines if x.strip() and not x.startswith("#")]


def main() -> int:
    labels = ROOT / "eval" / "labels" / "dev"
    out = self_consistency(load(labels / "real.jsonl"), load(labels / "relabel-real.jsonl"),
                           FAMILY_OF)  # fmt: skip
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
