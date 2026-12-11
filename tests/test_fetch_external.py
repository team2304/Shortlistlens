"""fetch_external.py: pinned, hash-checked, Hugging Face only. No network in these tests."""

import hashlib
import importlib.util
import io
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "data"))
spec = importlib.util.spec_from_file_location("fetch", ROOT / "scripts/data/fetch_external.py")
fetch_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch_mod)
from registry import PINS, Pin  # noqa: E402

DATA = b"x" * 3000


def pin(**kw):
    base = dict(id="t", repo="o/r", revision="a" * 40, file="data/t.parquet", size=len(DATA),
                sha256=hashlib.sha256(DATA).hexdigest())  # fmt: skip
    return Pin(**(base | kw))


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class FakeOpener:
    def __init__(self, data):
        self.data = data
        self.requests = []

    def open(self, req, timeout):
        self.requests.append(req)
        return FakeResp(self.data)


def test_good_download_is_kept(tmp_path):
    opener = FakeOpener(DATA)
    dest = fetch_mod.fetch(pin(), root=tmp_path, opener=opener)
    assert dest.read_bytes() == DATA
    assert dest == tmp_path / "data/external/t/raw/t.parquet"
    req = opener.requests[0]
    assert req.full_url.startswith("https://huggingface.co/datasets/o/r/resolve/" + "a" * 40)
    assert req.get_header("User-agent") == fetch_mod.USER_AGENT
    assert req.get_header("Authorization") is None


@pytest.mark.parametrize(
    ("data", "message"),
    [(b"y" * 3000, "SHA-256"), (b"x" * 10, "size"), (b"x" * 5000, "larger")],
)
def test_bad_download_is_deleted(tmp_path, data, message):
    with pytest.raises(fetch_mod.FetchError, match=message):
        fetch_mod.fetch(pin(), root=tmp_path, opener=FakeOpener(data))
    raw = tmp_path / "data/external/t/raw"
    assert list(raw.iterdir()) == []


@pytest.mark.parametrize(
    ("url", "ok"),
    [
        ("https://huggingface.co/x", True),
        ("https://cdn-lfs.huggingface.co/x", True),
        ("https://cas-bridge.xethub.hf.co/x", True),
        ("http://huggingface.co/x", False),
        ("https://huggingface.co.example.com/x", False),
        ("https://example.com/huggingface.co", False),
    ],
)
def test_only_hugging_face_https_hosts(url, ok):
    assert fetch_mod.allowed_host(url) is ok


def test_redirect_off_hugging_face_is_refused():
    handler = fetch_mod.HFOnlyRedirect()
    with pytest.raises(fetch_mod.FetchError, match="outside"):
        handler.redirect_request(None, None, 302, "", {}, "https://evil.example.com/f")


def test_opener_ignores_proxies():
    handlers = fetch_mod.build_opener().handlers
    assert not any(getattr(h, "proxies", None) for h in handlers)


def test_registry_matches_the_datasets_register():
    register = (ROOT / "docs" / "DATASETS.md").read_text(encoding="utf-8")
    for p in PINS.values():
        assert p.revision in register and p.sha256 in register
        assert f"{p.size:,}" in register
        assert p.repo in register
