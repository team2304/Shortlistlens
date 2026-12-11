"""Load versioned prompt files from prompts/ (front matter, then the system prompt)."""

from functools import cache
from pathlib import Path

PROMPTS = Path(__file__).resolve().parent / "prompts"


@cache
def load_prompt(name: str) -> str:
    """Return the system prompt of prompts/<name>.md without its front matter."""
    if not name.replace("_", "").isalnum():
        raise ValueError(f"bad prompt name: {name!r}")
    text = (PROMPTS / f"{name}.md").read_text(encoding="utf-8")
    if text.startswith("---\n"):
        end = text.index("\n---\n", 4)
        text = text[end + 5 :]
    return text.strip()
