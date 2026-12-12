"""parse: uploaded bytes -> ParsedDocument. Plain text, DOCX and text-layer PDF.

Nothing is executed. Text must be UTF-8. DOCX is read as a zip of XML: macro-carrying
files, DOCTYPE/entity declarations and decompression bombs are refused. PDF is read with
pypdf: encrypted files, files with no text layer and long files are refused. Every format
ends in the same normalisation, so quotes are checked against one text.
"""

import hashlib
import io
import re
import unicodedata
import zipfile
from pathlib import PurePath
from xml.etree import ElementTree  # noqa: S405 - DOCTYPE/ENTITY refused before parsing

from shortlistlens.schemas import ParsedDocument

MAX_BYTES = 200_000  # a long resume is ~20 KB of text; this leaves ample room
MAX_UPLOAD_BYTES = 5_000_000  # DOCX/PDF files carry layout overhead
MAX_XML_BYTES = 5_000_000  # inflated document.xml cap (zip bomb guard)
MAX_PDF_PAGES = 20
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class ParseError(ValueError):
    """The input was refused; the message says why."""


def _normalise(text: str, raw: bytes, doc_id: str, hidden: int = 0) -> ParsedDocument:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL.sub("", unicodedata.normalize("NFC", text))
    # Zero-width, bidi-override and tag characters can hide text from the recruiter and from
    # the instruction check; they carry no resume content, so they are dropped and counted.
    kept = "".join(c for c in text if unicodedata.category(c) != "Cf")
    removed = len(text) - len(kept) + hidden
    if not kept.strip():
        raise ParseError("file is empty")
    if len(kept.encode()) > MAX_BYTES:
        raise ParseError(f"text too large: over {MAX_BYTES} bytes")
    return ParsedDocument(
        doc_id=doc_id, text=kept, sha256=hashlib.sha256(raw).hexdigest(),
        format_chars_removed=removed,
    )  # fmt: skip


def parse_text(raw: bytes, doc_id: str) -> ParsedDocument:
    if len(raw) > MAX_BYTES:
        raise ParseError(f"file too large: {len(raw)} bytes (limit {MAX_BYTES})")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as err:
        raise ParseError("not UTF-8 text; upload .txt (UTF-8), .docx or .pdf") from err
    return _normalise(text, raw, doc_id)


def _docx_text(raw: bytes) -> tuple[str, int]:
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile as err:
        raise ParseError("not a valid DOCX file") from err
    if any(n.lower().endswith("vbaproject.bin") for n in z.namelist()):
        raise ParseError("DOCX contains macros; refused")
    try:
        info = z.getinfo("word/document.xml")
    except KeyError as err:
        raise ParseError("not a valid DOCX file (no document.xml)") from err
    if info.file_size > MAX_XML_BYTES:
        raise ParseError("DOCX content too large")
    with z.open(info) as fh:
        xml = fh.read(MAX_XML_BYTES + 1)
    if len(xml) > MAX_XML_BYTES:
        raise ParseError("DOCX content too large")
    if xml[:2] in (b"\xff\xfe", b"\xfe\xff") or b"\x00" in xml[:200]:
        raise ParseError("DOCX XML is not UTF-8; refused")
    if b"<!DOCTYPE" in xml.upper() or b"<!ENTITY" in xml.upper():
        raise ParseError("DOCX contains a DOCTYPE or entity declaration; refused")
    try:
        root = ElementTree.fromstring(xml)  # noqa: S314 - DOCTYPE/ENTITY refused above
    except ElementTree.ParseError as err:
        raise ParseError("DOCX XML could not be read") from err
    lines = []
    hidden = 0
    for p in root.iter(_W + "p"):
        parts = []
        for run in p.iter(_W + "r"):
            # Hidden runs (w:vanish) are invisible to the recruiter but readable by a model:
            # a channel for planted instructions. They are dropped and counted.
            vanish = run.find(f"{_W}rPr/{_W}vanish")
            if vanish is not None and vanish.get(_W + "val", "true") not in ("0", "false", "off"):
                hidden += sum(len(t.text or "") for t in run.iter(_W + "t"))
                continue
            for el in run.iter():
                if el.tag == _W + "t" and el.text:
                    parts.append(el.text)
                elif el.tag == _W + "tab":
                    parts.append("\t")
                elif el.tag in (_W + "br", _W + "cr"):
                    parts.append("\n")
        lines.append("".join(parts))
    return "\n".join(lines), hidden


def _pdf_text(raw: bytes) -> str:
    if not raw.startswith(b"%PDF-"):
        raise ParseError("not a valid PDF file")
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(raw))
        encrypted = reader.is_encrypted
        pages = [] if encrypted else list(reader.pages)
        if len(pages) > MAX_PDF_PAGES:
            raise ParseError(f"PDF has more than {MAX_PDF_PAGES} pages")
        text = "\n".join((page.extract_text() or "") for page in pages)
    except ParseError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, AttributeError) as err:
        raise ParseError("PDF could not be read") from err
    if encrypted:
        raise ParseError("PDF is encrypted; refused")
    if not text.strip():
        raise ParseError("PDF has no text layer (scanned image?); upload a text PDF or DOCX")
    return text


def parse_upload(raw: bytes, filename: str, doc_id: str) -> ParsedDocument:
    """Dispatch on the file extension; the content is checked, never trusted."""
    ext = PurePath(filename).suffix.lower()
    if ext in ("", ".txt", ".md"):
        return parse_text(raw, doc_id)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ParseError(f"file too large: {len(raw)} bytes (limit {MAX_UPLOAD_BYTES})")
    if ext == ".docx":
        text, hidden = _docx_text(raw)
        return _normalise(text, raw, doc_id, hidden)
    if ext == ".pdf":
        return _normalise(_pdf_text(raw), raw, doc_id)
    raise ParseError(f"unsupported file type {ext!r}; upload .txt, .docx or .pdf")
