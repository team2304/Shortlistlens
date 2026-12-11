"""Test doubles for the LLM boundary."""

from pydantic import BaseModel


class FakeLLM:
    """Stands in for shortlistlens.llm.LLM: returns queued outputs and records each call."""

    def __init__(self, outputs: dict[str, BaseModel | None]):
        self.outputs = outputs
        self.requests: list[dict] = []
        self.calls = 0

    def structured(self, *, stage: str, system: str, data: str, schema):
        self.calls += 1
        self.requests.append({"stage": stage, "system": system, "data": data, "schema": schema})
        return self.outputs.get(stage)
