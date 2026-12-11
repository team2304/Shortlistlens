import hashlib

import pytest
from shortlistlens.pipeline.parse import MAX_BYTES, ParseError, parse_text


def test_text_is_decoded_and_hashed():
    raw = b"Backend Engineer\r\nBuilt APIs\r\n"
    doc = parse_text(raw, doc_id="d1")
    assert doc.doc_id == "d1"
    assert doc.text == "Backend Engineer\nBuilt APIs\n"
    assert doc.sha256 == hashlib.sha256(raw).hexdigest()


def test_utf8_bom_is_dropped():
    assert parse_text("﻿Hello there".encode(), doc_id="d").text == "Hello there"


def test_control_characters_are_dropped_but_tabs_and_newlines_stay():
    doc = parse_text(b"a\x00b\x07c\td\ne", doc_id="d")
    assert doc.text == "abc\td\ne"


def test_oversized_input_is_refused():
    with pytest.raises(ParseError, match="too large"):
        parse_text(b"a" * (MAX_BYTES + 1), doc_id="d")


def test_non_utf8_input_is_refused():
    with pytest.raises(ParseError, match="UTF-8"):
        parse_text(b"\xff\xfe\x00binary", doc_id="d")


def test_empty_input_is_refused():
    with pytest.raises(ParseError, match="empty"):
        parse_text(b"  \n\t ", doc_id="d")
