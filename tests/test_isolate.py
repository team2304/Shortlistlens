"""Binary uploads are parsed in a killable child process."""

import pytest
from shortlistlens import isolate
from shortlistlens.pipeline.parse import ParseError


def test_text_stays_in_process_and_is_redacted():
    doc = isolate.prepare_isolated(b"Python developer. Mail: someone@example.com", "a.txt", "d")
    assert "@example.com" not in doc.text


def test_refusal_in_the_child_comes_back_as_parse_error():
    with pytest.raises(ParseError, match="PDF"):
        isolate.prepare_isolated(b"not a pdf", "a.pdf", "d")


def test_timeout_kills_the_child():
    with pytest.raises(ParseError, match="longer than"):
        isolate.prepare_isolated(b"%PDF-1.4 x", "a.pdf", "d", timeout=0.001)
