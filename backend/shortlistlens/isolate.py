"""Parse + redact a binary upload in a child process with a hard wall-clock limit.

A crafted PDF or DOCX can make a parser spin or eat memory. The child is killed when the
limit passes, so one file can't freeze or crash the app. Plain text stays in-process (it is
small and has no parser to exploit). The child returns only the redacted text.
"""

import multiprocessing as mp
from pathlib import PurePath

from shortlistlens.pipeline.parse import ParseError
from shortlistlens.schemas import RedactedDocument
from shortlistlens.screen import prepare

PARSE_TIMEOUT_S = 30
_TEXT = {"", ".txt", ".md"}


def _child(conn, raw: bytes, filename: str, doc_id: str) -> None:
    try:
        _parsed, redacted = prepare(raw, filename, doc_id)
        conn.send(("ok", redacted.model_dump()))
    except ParseError as err:
        conn.send(("refused", str(err)))
    except BaseException as err:  # noqa: BLE001 - reported to the parent as a refusal
        conn.send(("refused", f"the file could not be read ({type(err).__name__})"))
    finally:
        conn.close()


def prepare_isolated(
    raw: bytes, filename: str, doc_id: str, timeout: float = PARSE_TIMEOUT_S
) -> RedactedDocument:
    if PurePath(filename).suffix.lower() in _TEXT:
        return prepare(raw, filename, doc_id)[1]
    ctx = mp.get_context("spawn")
    parent, child = ctx.Pipe(duplex=False)
    proc = ctx.Process(target=_child, args=(child, raw, filename, doc_id), daemon=True)
    proc.start()
    child.close()
    try:
        if not parent.poll(timeout):
            raise ParseError(f"the file took longer than {timeout:.0f} s to read; refused")
        status, payload = parent.recv()
    except EOFError as err:  # the child died (for example, out of memory)
        raise ParseError("the file could not be read (reader stopped)") from err
    finally:
        if proc.is_alive():
            proc.kill()
        proc.join(5)
        parent.close()
    if status != "ok":
        raise ParseError(payload)
    return RedactedDocument.model_validate(payload)
