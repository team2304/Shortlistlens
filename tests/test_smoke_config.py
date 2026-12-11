"""The smoke script's HTTP client must ignore proxy settings and never follow redirects."""

import importlib.util
import urllib.request
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "smoke_ollama.py"


def load_smoke():
    spec = importlib.util.spec_from_file_location("smoke_ollama", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def handler(opener, kind):
    return next(h for h in opener.handlers if isinstance(h, kind))


def test_opener_ignores_proxy_settings(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.example.org:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example.org:8080")
    smoke = load_smoke()
    # urllib drops a ProxyHandler({}) (it has no *_open methods) and then skips the default
    # env-based one, so no handler in the opener may carry proxies.
    proxied = [
        h for h in smoke.OPENER.handlers if isinstance(h, urllib.request.ProxyHandler) and h.proxies
    ]
    assert proxied == []
    default = urllib.request.build_opener()
    assert any(isinstance(h, urllib.request.ProxyHandler) and h.proxies for h in default.handlers)


def test_opener_refuses_redirects():
    smoke = load_smoke()
    redirect = handler(smoke.OPENER, urllib.request.HTTPRedirectHandler)
    request = urllib.request.Request("http://127.0.0.1:11434/api/tags")
    new = redirect.redirect_request(request, None, 302, "Found", {}, "http://example.org/")
    assert new is None
