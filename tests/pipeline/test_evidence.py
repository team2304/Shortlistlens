"""quote_in_source(): the code check behind hard rule 3 (every judgement has a verbatim quote)."""

import pytest
from shortlistlens.evidence import quote_in_source

SOURCE = """Backend Engineer (Jun 2021 - Present)
- Built a FastAPI service that routes 40k orders a day.
- Wrote pytest   suites that raised coverage
  from 35% to 82%."""


def test_exact_fragment_is_found():
    assert quote_in_source("Built a FastAPI service", SOURCE)


def test_whitespace_differences_are_ignored():
    assert quote_in_source("Wrote pytest suites that raised coverage from 35% to 82%.", SOURCE)


def test_leading_and_trailing_space_is_ignored():
    assert quote_in_source("  routes 40k orders a day.\n", SOURCE)


@pytest.mark.parametrize(
    "quote",
    [
        "Built a Django service",  # changed word
        "built a fastapi service",  # case differs: exact means exact
        "Built a FastAPI service that routes 50k orders",  # changed number
        "Led a team of five engineers",  # invented
    ],
)
def test_changed_or_invented_text_is_rejected(quote):
    assert not quote_in_source(quote, SOURCE)


@pytest.mark.parametrize("quote", ["", "   ", "\n", "a", "Bu"])
def test_empty_or_trivial_quotes_are_rejected(quote):
    assert not quote_in_source(quote, SOURCE)


def test_unicode_composed_and_decomposed_forms_match():
    source = "Worked at Café Systems on billing"  # composed é
    assert quote_in_source("Café Systems", source)  # e + combining acute


def test_non_string_quote_is_rejected():
    assert not quote_in_source(None, SOURCE)  # type: ignore[arg-type]
