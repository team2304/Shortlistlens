"""extract_v2 (ADR-008): smaller output for CPU speed. v1 stays runnable for comparison."""

import pytest
from pydantic import ValidationError
from shortlistlens.cli import main
from shortlistlens.pipeline.extract import PROMPT, PROMPTS, extract
from shortlistlens.prompt_files import load_prompt
from shortlistlens.schemas import ExtractOut, ExtractOutV2, ProjectOutV2, SkillOut

from pipeline.fakes import FakeLLM
from pipeline.test_extract_match import DOC, TEXT


def v2(skills=(), projects=()):
    return ExtractOutV2(experience=[], skills=list(skills), projects=list(projects))


def test_both_versions_are_registered_and_v2_is_the_default_after_sign_off():
    # ADR-009: the Talent Head signed off extract_v2; v1 stays runnable for old records.
    assert set(PROMPTS) >= {"extract_v1", "extract_v2"}
    assert PROMPT == "extract_v2"
    assert PROMPTS["extract_v1"][0] is ExtractOut
    assert PROMPTS["extract_v2"][0] is ExtractOutV2


def test_v2_prompt_loads_without_front_matter():
    text = load_prompt("extract_v2")
    assert not text.startswith("---") and "<resume>" in text


def test_v2_schema_has_no_education_or_certificates():
    props = ExtractOutV2.model_json_schema()["properties"]
    assert set(props) == {"experience", "skills", "projects"}


def test_v2_schema_caps_item_counts_and_quote_length():
    schema = ExtractOutV2.model_json_schema()
    assert schema["properties"]["experience"]["maxItems"] == 8
    assert schema["properties"]["skills"]["maxItems"] == 15
    assert schema["properties"]["projects"]["maxItems"] == 5
    with pytest.raises(ValidationError):
        ProjectOutV2(name="x", quote="a" * 151)
    with pytest.raises(ValidationError):
        ExtractOutV2(
            experience=[],
            skills=[SkillOut(skill="s", used_in="job", quote="Python")] * 16,
            projects=[],
        )


def test_v2_extract_sends_delimited_data_and_verifies_quotes():
    out = v2(
        skills=[
            SkillOut(skill="FastAPI", used_in="job", quote="Built a FastAPI service"),
            SkillOut(skill="Kafka", used_in="job", quote="Ran Kafka clusters"),
        ],
        projects=[ProjectOutV2(name="billing tests", quote="Wrote pytest suites")],
    )
    llm = FakeLLM({"extract": out})
    profile, tally = extract(DOC, llm, prompt="extract_v2")
    req = llm.requests[0]
    assert req["system"] == load_prompt("extract_v2") and req["schema"] is ExtractOutV2
    assert req["data"].startswith("<resume>\n") and TEXT in req["data"]
    assert [s.skill for s in profile.skills] == ["FastAPI"]
    assert [p.name for p in profile.projects] == ["billing tests"]
    assert profile.education == [] and profile.certificates == []
    assert profile.dropped_quotes == 1 and tally.returned == 3


def test_v2_unparsed_is_explicit():
    profile, _ = extract(DOC, FakeLLM({"extract": None}), prompt="extract_v2")
    assert profile.status == "unparsed"


def test_unknown_prompt_version_is_refused():
    with pytest.raises(ValueError):
        extract(DOC, FakeLLM({}), prompt="extract_v9")


def test_cli_offers_the_extract_prompt_flag(capsys):
    with pytest.raises(SystemExit):
        main(["screen", "--help"])
    assert "--extract-prompt" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["demo", "--help"])
    assert "--extract-prompt" in capsys.readouterr().out
