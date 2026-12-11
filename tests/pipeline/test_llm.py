import json

import pytest
from pydantic import BaseModel
from shortlistlens.llm import LLM, CallBudgetExceeded, OllamaTransport


class Out(BaseModel):
    answer: str


class FakeTransport:
    """Returns queued Ollama /api/chat responses and records every request body."""

    def __init__(self, contents: list[str], thinking: str = ""):
        self.contents = list(contents)
        self.thinking = thinking
        self.bodies: list[dict] = []

    def chat(self, body: dict) -> dict:
        self.bodies.append(body)
        msg = {"role": "assistant", "content": self.contents.pop(0)}
        if self.thinking:
            msg["thinking"] = self.thinking
        return {"message": msg, "eval_count": 10, "eval_duration": 1_000_000_000}

    def version(self) -> str:
        return "0.0-test"


def make(contents, **kw):
    t = FakeTransport(contents, **kw)
    return LLM(model="m:test", transport=t), t


def test_valid_output_is_parsed_and_settings_are_pinned():
    llm, t = make([json.dumps({"answer": "ok"})])
    out = llm.structured(stage="extract", system="SYS", data="DATA", schema=Out)
    assert out == Out(answer="ok")
    body = t.bodies[0]
    assert body["think"] is False
    assert body["stream"] is False
    assert body["options"]["temperature"] == 0
    assert isinstance(body["options"]["seed"], int)
    assert body["format"] == Out.model_json_schema()
    assert body["messages"][0] == {"role": "system", "content": "SYS"}
    assert body["messages"][1]["content"] == "DATA"


def test_one_retry_on_invalid_json():
    llm, t = make(["not json", json.dumps({"answer": "ok"})])
    assert llm.structured(stage="s", system="", data="", schema=Out) == Out(answer="ok")
    assert len(t.bodies) == 2
    assert llm.log[-1].attempts == 2 and llm.log[-1].valid


def test_schema_violation_counts_as_invalid():
    llm, _ = make([json.dumps({"wrong": 1}), json.dumps({"answer": "ok"})])
    assert llm.structured(stage="s", system="", data="", schema=Out) == Out(answer="ok")


def test_two_failures_return_none_never_a_default():
    llm, t = make(["nope", "{}"])
    assert llm.structured(stage="s", system="", data="", schema=Out) is None
    assert len(t.bodies) == 2
    assert llm.log[-1].valid is False


def test_calls_are_counted_and_the_budget_is_enforced():
    llm, _ = make([json.dumps({"answer": "a"})] * 3)
    llm.max_calls = 2
    llm.structured(stage="s", system="", data="", schema=Out)
    llm.structured(stage="s", system="", data="", schema=Out)
    assert llm.calls == 2
    with pytest.raises(CallBudgetExceeded):
        llm.structured(stage="s", system="", data="", schema=Out)


def test_thinking_content_is_detected_and_logged():
    llm, _ = make([json.dumps({"answer": "a"})], thinking="hmm")
    llm.structured(stage="s", system="", data="", schema=Out)
    assert llm.log[-1].thinking_seen is True


def test_log_records_timing_and_tokens():
    llm, _ = make([json.dumps({"answer": "a"})])
    llm.structured(stage="extract", system="", data="", schema=Out)
    rec = llm.log[-1]
    assert rec.stage == "extract" and rec.model == "m:test"
    assert rec.seconds >= 0 and rec.eval_count == 10


def test_transport_refuses_non_local_hosts():
    with pytest.raises(ValueError, match="local"):
        OllamaTransport(host="http://example.com:11434")
    with pytest.raises(ValueError, match="local"):
        OllamaTransport(host="http://127.0.0.1.example.com:11434")


def test_transport_ignores_proxies_and_redirects():
    t = OllamaTransport()
    handlers = t.opener.handlers
    assert not any(getattr(h, "proxies", None) for h in handlers)
    assert any(type(h).__name__ == "NoRedirect" for h in handlers)
