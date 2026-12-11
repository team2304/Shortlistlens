"""Fail if accusatory words appear in prompts, UI text or user-facing strings.

ShortlistLens raises "items to clarify" as questions. It never calls a person or a
document fraudulent, fake and so on. A line may opt out with `allow-word: <reason>`.

Usage: forbidden_words.py [paths...]   (default: the repo's user-facing folders)
Exit 1 and print file:line for every hit.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DIRS = ["backend/shortlistlens", "web/src", "web/app", "web/components"]
EXCLUDE = {"docs/RECRUITING.md"}
SUFFIXES = {".py", ".md", ".txt", ".json", ".ts", ".tsx", ".js", ".jsx", ".html", ".jinja", ".j2"}
# allow-word: the banned list itself
PATTERN = re.compile(
    r"\b(fraud\w*|fake\w*|liars?|cheat\w*|scam\w*|blacklist\w*|forged|forgery)\b", re.I
)


def files(args: list[str]) -> list[Path]:
    if args:
        return [Path(a) for a in args]
    out = []
    for d in DEFAULT_DIRS:
        base = ROOT / d
        if base.exists():
            out += [p for p in base.rglob("*") if p.is_file() and p.suffix in SUFFIXES]
    return [p for p in out if p.relative_to(ROOT).as_posix() not in EXCLUDE]


def main(argv: list[str]) -> int:
    hits = 0
    for path in files(argv):
        if path.suffix and path.suffix not in SUFFIXES:
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (UnicodeDecodeError, OSError):
            continue
        for n, line in enumerate(lines, 1):
            if "allow-word:" in line:
                continue
            m = PATTERN.search(line)
            if m:
                hits += 1
                print(f"{path}:{n}: '{m.group(0)}' -> phrase it as an item to clarify")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
