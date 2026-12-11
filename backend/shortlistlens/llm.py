"""Local Ollama client: JSON-schema output, thinking off, one retry, call budget, run log.

Hard rule 1: candidate text goes to 127.0.0.1 only. The transport refuses any other host,
ignores proxy settings and refuses redirects. Every call sends `think: false`, temperature 0
and a fixed seed; output is validated against a Pydantic model, retried once, and otherwise
reported as None (the stage then says `unparsed`; nothing is guessed).

A "call" is one logical stage call; a retry is an extra attempt within it, logged as such.
"""

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from urllib.parse import urlparse

from pydantic import BaseModel, ValidationError

DEFAULT_HOST = "http://127.0.0.1:11434"
DEFAULT_MODEL = "qwen3.5:9b"
DEFAULT_SEED = 7
DEFAULT_NUM_CTX = 8192
TIMEOUT_S = 600
MAX_RESPONSE_BYTES = 10_000_000


class RemoteModelError(ValueError):
    """The model would run off this machine (an Ollama cloud model). Hard rule 1."""


class CallBudgetExceeded(RuntimeError):
    """A resume needed more LLM calls than ADR-007 allows."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class OllamaTransport:
    def __init__(self, host: str = DEFAULT_HOST):
        parsed = urlparse(host)
        if parsed.scheme != "http" or parsed.hostname != "127.0.0.1":
            raise ValueError("Ollama host must be local (127.0.0.1)")
        self.host = host.rstrip("/")
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def _open(self, req: urllib.request.Request | str, timeout: float) -> dict:
        with self.opener.open(req, timeout=timeout) as resp:
            body = resp.read(MAX_RESPONSE_BYTES + 1)
        if len(body) > MAX_RESPONSE_BYTES:
            raise ValueError("Ollama response larger than the cap")
        return json.loads(body)

    def show(self, model: str) -> dict:
        req = urllib.request.Request(  # noqa: S310 - host checked local in __init__
            self.host + "/api/show",
            data=json.dumps({"model": model}).encode(),
            headers={"Content-Type": "application/json"},
        )
        return self._open(req, 60)

    def assert_local_model(self, model: str) -> None:
        """Refuse a model Ollama would forward to a remote host (cloud models)."""
        info = self.show(model)
        if info.get("remote_host") or info.get("remote_model"):
            raise RemoteModelError(f"{model} runs on a remote host; only local models are allowed")

    def chat(self, body: dict) -> dict:
        req = urllib.request.Request(  # noqa: S310 - host checked local in __init__
            self.host + "/api/chat",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        return self._open(req, TIMEOUT_S)

    def version(self) -> str:
        return str(self._open(self.host + "/api/version", 30).get("version", "unknown"))

    def unload(self, model: str) -> None:
        req = urllib.request.Request(  # noqa: S310 - host checked local in __init__
            self.host + "/api/generate",
            data=json.dumps({"model": model, "keep_alive": 0}).encode(),
            headers={"Content-Type": "application/json"},
        )
        self._open(req, 120)


@dataclass
class CallRecord:
    stage: str
    model: str
    attempts: int
    valid: bool
    seconds: float
    eval_count: int = 0
    prompt_eval_count: int = 0
    thinking_seen: bool = False
    attempt_seconds: list[float] = field(default_factory=list)


class LLM:
    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        transport=None,
        seed: int = DEFAULT_SEED,
        num_ctx: int = DEFAULT_NUM_CTX,
        max_calls: int | None = None,
    ):
        if "cloud" in model.lower():
            raise RemoteModelError(f"{model} looks like a cloud model; only local models allowed")
        self.model = model
        self.transport = transport or OllamaTransport()
        self.seed = seed
        self.num_ctx = num_ctx
        self.max_calls = max_calls
        self.calls = 0
        self.log: list[CallRecord] = []

    def settings(self) -> dict:
        return {"model": self.model, "think": False, "temperature": 0, "seed": self.seed,
                "num_ctx": self.num_ctx}  # fmt: skip

    def structured[T: BaseModel](
        self, *, stage: str, system: str, data: str, schema: type[T]
    ) -> T | None:
        if self.max_calls is not None and self.calls >= self.max_calls:
            raise CallBudgetExceeded(f"more than {self.max_calls} LLM calls for one resume")
        self.calls += 1
        body = {
            "model": self.model,
            "stream": False,
            "think": False,
            "format": schema.model_json_schema(),
            "options": {"temperature": 0, "seed": self.seed, "num_ctx": self.num_ctx},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": data},
            ],
        }
        rec = CallRecord(stage=stage, model=self.model, attempts=0, valid=False, seconds=0.0)
        start = time.perf_counter()
        result: T | None = None
        for attempt in range(2):
            # The retry changes the seed: with temperature 0 an identical request would
            # return the identical invalid output.
            sent = {**body, "options": {**body["options"], "seed": self.seed + attempt}}
            t0 = time.perf_counter()
            try:
                out = self.transport.chat(sent)
            except (urllib.error.URLError, TimeoutError, OSError, ValueError):
                out = {}  # a transport or JSON error is a failed attempt, not a crash
            rec.attempt_seconds.append(time.perf_counter() - t0)
            rec.attempts += 1
            rec.eval_count += int(out.get("eval_count") or 0)
            rec.prompt_eval_count += int(out.get("prompt_eval_count") or 0)
            message = out.get("message") or {}
            rec.thinking_seen |= bool(message.get("thinking"))
            try:
                result = schema.model_validate_json(message.get("content") or "")
                break
            except ValidationError:
                continue
        rec.valid = result is not None
        rec.seconds = time.perf_counter() - start
        self.log.append(rec)
        return result
