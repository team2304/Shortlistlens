"""Fail if repo data looks like a real person's contact details.

Synthetic data and fixtures may only use:
- emails at example.com / example.org / example.net
- phone numbers in reserved fictional patterns: +91-00000-NNNNN or 555-01NN

Usage: identity_check.py [paths...] [--root DIR]   (default: data/, eval/, tests/ under the root)
Findings name the file and line, never the matched value.
"""

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DIRS = ["data", "eval", "tests"]
SKIP_ROOTS = {("data", "private"), ("data", "external")}  # never read; real data lives there
SUFFIXES = {".txt", ".md", ".json", ".jsonl", ".csv", ".py", ".yaml", ".yml", ".html"}

EMAIL = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
ALLOWED_DOMAINS = re.compile(r"^example\.(com|org|net)$", re.I)
# A phone-like run: optional +country code, then 10+ digits split by spaces/dashes/dots/brackets.
PHONE = re.compile(r"(?<![\w-])(\+?\d[\d\s().-]{8,}\d)(?![\w-])")
FICTIONAL_PHONE = re.compile(r"^(\+91-00000-\d{5}|(\+1[ -])?555-01\d\d)$")


def files(paths: list[str], root: Path) -> list[Path]:
    if paths:
        return [Path(a) for a in paths]
    out = []
    for d in DEFAULT_DIRS:
        base = root / d
        if base.exists():
            out += [
                p
                for p in base.rglob("*")
                if p.is_file()
                and p.suffix in SUFFIXES
                and p.relative_to(root).parts[:2] not in SKIP_ROOTS
                and "__pycache__" not in p.parts
            ]
    return out


def looks_like_phone(raw: str) -> bool:
    digits = re.sub(r"\D", "", raw)
    has_separator_shape = bool(re.search(r"[\s().-]", raw)) or raw.startswith("+")
    return 10 <= len(digits) <= 13 and has_separator_shape


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="*")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    hits = 0
    for path in files(args.paths, args.root):
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (UnicodeDecodeError, OSError):
            continue
        for n, line in enumerate(lines, 1):
            for m in EMAIL.finditer(line):
                if not ALLOWED_DOMAINS.match(m.group(1)):
                    hits += 1
                    print(f"{path}:{n}: email domain is not example.com/.org/.net")
            for m in PHONE.finditer(line):
                raw = m.group(1).strip()
                if looks_like_phone(raw) and not FICTIONAL_PHONE.match(raw):
                    hits += 1
                    print(
                        f"{path}:{n}: phone number is not a fictional pattern"
                        " (+91-00000-NNNNN or 555-01NN)"
                    )
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
