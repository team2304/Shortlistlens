"""Fetch one approved dataset file at its pinned revision (ADR-006, docs/DATASETS.md).

Usage: uv run python -I scripts/data/fetch_external.py <dataset-id>

HTTPS GET only; redirects only to Hugging Face hosts; no token or cookie is sent and
proxy settings are ignored; generic User-Agent; stops past the pinned size; checks
SHA-256 before anything parses the file and deletes it on any mismatch. Writes to
data/external/<id>/raw/. Prints sizes and hashes only.
"""

import hashlib
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
from registry import PINS, Pin  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
USER_AGENT = "dataset-fetch/0.1"
CHUNK = 1 << 20
DEADLINE_S = 1800  # whole download; the socket timeout only bounds each read


class FetchError(RuntimeError):
    pass


def allowed_host(url: str) -> bool:
    p = urlparse(url)
    host = (p.hostname or "").lower()
    return p.scheme == "https" and (
        host == "huggingface.co" or host.endswith(".huggingface.co") or host.endswith(".hf.co")
    )


class HFOnlyRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed_host(newurl):
            raise FetchError(
                f"redirect to a host outside Hugging Face: {urlparse(newurl).hostname}"
            )
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            for h in ("Authorization", "Cookie"):
                new.remove_header(h)
        return new


def build_opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), HFOnlyRedirect())


def raw_path(pin: Pin, root: Path = ROOT) -> Path:
    return root / "data" / "external" / pin.id / "raw" / Path(pin.file).name


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def fetch(pin: Pin, root: Path = ROOT, opener=None) -> Path:
    dest = raw_path(pin, root)
    if dest.exists() and dest.stat().st_size == pin.size and sha256_of(dest) == pin.sha256:
        print(f"{pin.id}: already present, SHA-256 ok")
        return dest
    if not allowed_host(pin.url):
        raise FetchError("pinned URL is not a Hugging Face HTTPS URL")
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    opener = opener or build_opener()
    req = urllib.request.Request(pin.url, headers={"User-Agent": USER_AGENT})  # noqa: S310
    h = hashlib.sha256()
    size = 0
    deadline = time.monotonic() + DEADLINE_S
    try:
        with opener.open(req, timeout=120) as resp, part.open("wb") as out:
            for block in iter(lambda: resp.read(CHUNK), b""):
                size += len(block)
                if time.monotonic() > deadline:
                    raise FetchError("download took longer than the deadline")
                if size > pin.size:
                    raise FetchError(f"download larger than the pinned {pin.size} bytes")
                h.update(block)
                out.write(block)
        if size != pin.size:
            raise FetchError(f"size {size} differs from the pinned {pin.size}")
        if h.hexdigest() != pin.sha256:
            raise FetchError("SHA-256 differs from the pin")
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    part.replace(dest)
    print(f"{pin.id}: {size} bytes, SHA-256 ok, revision {pin.revision[:12]}")
    return dest


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] not in PINS:
        print(f"usage: fetch_external.py <{'|'.join(PINS)}>")
        return 2
    try:
        fetch(PINS[argv[0]])
    except FetchError as err:
        print(f"fetch failed: {err}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
