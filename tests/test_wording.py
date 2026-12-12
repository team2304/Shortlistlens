"""Runtime wording check matches the repo check and hides unsupported model reasons."""

import importlib.util
from pathlib import Path

from shortlistlens.wording import HIDDEN, PATTERN, shown_reason

ROOT = Path(__file__).resolve().parents[1]


def test_runtime_pattern_matches_the_repo_check():
    spec = importlib.util.spec_from_file_location(
        "fw", ROOT / "scripts" / "checks" / "forbidden_words.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.PATTERN.pattern == PATTERN.pattern and mod.PATTERN.flags == PATTERN.flags


def test_reason_needs_a_quote_and_clean_wording():
    assert shown_reason("Uses Django daily", has_quote=True) == "Uses Django daily"
    assert shown_reason("Uses Django daily", has_quote=False) == ""
    bad = "looks " + "fa" + "ke"
    assert shown_reason(bad, has_quote=True) == HIDDEN
