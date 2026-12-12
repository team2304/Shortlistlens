"""Pydantic models named in docs/ARCHITECTURE.md (walking-skeleton slice).

Two families:
- Pipeline records (ParsedDocument, RedactedDocument, IdentityRecord, Profile,
  RequirementVerdict, FitScore) that code builds and passes between stages.
- Model-output shapes (*Out) whose JSON schema is sent to Ollama as `format`.
  Model output is validated against them; code never trusts it further than that.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator

RequirementKind = Literal["skill", "experience-years", "education", "other"]
Tier = Literal["must_have", "nice_to_have"]
Verdict = Literal["met", "partial", "not_shown", "unparsed"]
ModelVerdict = Literal["met", "partial", "not_shown"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- Requisition ---------------------------------------------------------------------------


class Requirement(_Strict):
    id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    kind: RequirementKind
    min_years: float | None = None
    weight: PositiveInt


class Requisition(_Strict):
    id: str
    title: str
    level: str
    must_haves: list[Requirement] = Field(min_length=1)
    nice_to_haves: list[Requirement] = []
    deal_breakers: list[str] = []
    location: str = ""
    notice_period_max_days: int | None = None
    interview_loop: list[str] = []
    team_context: str = ""

    @model_validator(mode="after")
    def _unique_ids(self) -> "Requisition":
        ids = [r.id for r in self.must_haves + self.nice_to_haves]
        if len(ids) != len(set(ids)):
            raise ValueError("requirement ids must be unique")
        return self

    def requirements(self) -> list[tuple[Requirement, Tier]]:
        return [(r, "must_have") for r in self.must_haves] + [
            (r, "nice_to_have") for r in self.nice_to_haves
        ]


# --- Documents and the identity boundary ---------------------------------------------------


class ParsedDocument(_Strict):
    doc_id: str
    text: str
    sha256: str
    format_chars_removed: int = 0  # zero-width, bidi and tag characters dropped by parse


class RedactedDocument(_Strict):
    """The only document the scoring path (extract, match, score) may read."""

    doc_id: str
    text: str
    redaction_counts: dict[str, int] = {}


class IdentityItem(_Strict):
    kind: str
    value: str


class IdentityRecord(_Strict):
    """What redaction removed. Kept apart from scoring; only `verify` (Phase 5) reads it."""

    doc_id: str
    items: list[IdentityItem] = []


# --- Extraction ----------------------------------------------------------------------------


class ExperienceOut(_Strict):
    title: str
    organisation: str
    start: str
    end: str
    quote: str


class SkillOut(_Strict):
    skill: str
    used_in: Literal["job", "project", "coursework", "listed_only"]
    quote: str


class ProjectOut(_Strict):
    name: str
    what_was_built: str
    quote: str


class EducationOut(_Strict):
    qualification: str
    quote: str


class CertificateOut(_Strict):
    name: str
    quote: str


class ExtractOut(_Strict):
    experience: list[ExperienceOut]
    skills: list[SkillOut]
    projects: list[ProjectOut]
    education: list[EducationOut]
    certificates: list[CertificateOut]


# extract_v2 (ADR-008): no education or certificates, capped counts and quote length.
QUOTE_MAX_V2 = 150


class ProjectOutV2(_Strict):
    name: str = Field(max_length=80)
    quote: str = Field(max_length=QUOTE_MAX_V2)


class ExtractOutV2(_Strict):
    experience: list[ExperienceOut] = Field(max_length=8)
    skills: list[SkillOut] = Field(max_length=15)
    projects: list[ProjectOutV2] = Field(max_length=5)


class Profile(_Strict):
    """Extracted facts whose quotes passed quote_in_source(); `unparsed` if the model failed."""

    doc_id: str
    status: Literal["ok", "unparsed", "skipped"]  # skipped: extract was switched off
    experience: list[ExperienceOut] = []
    skills: list[SkillOut] = []
    projects: list[ProjectOut | ProjectOutV2] = []
    education: list[EducationOut] = []
    certificates: list[CertificateOut] = []
    dropped_quotes: int = 0
    returned: dict[str, int] = {}  # items the model returned per section, before checks


# --- Matching and scoring ------------------------------------------------------------------


class VerdictOut(_Strict):
    requirement_id: str
    verdict: ModelVerdict
    quote: str
    reason: str


class MatchOut(_Strict):
    verdicts: list[VerdictOut]


class RequirementVerdict(_Strict):
    requirement_id: str
    tier: Tier
    verdict: Verdict
    quote: str | None = None
    span: tuple[int, int] | None = None  # character span of the quote in the redacted text
    reason: str = ""
    note: str | None = None  # set by code, e.g. why a model verdict was downgraded


class QuoteTally(BaseModel):
    """How the quotes the model returned fared against quote_in_source()."""

    returned: int = 0
    exact: int = 0
    whitespace: int = 0
    paraphrase: int = 0
    invented: int = 0
    empty: int = 0
    instruction_overlap: int = 0  # verbatim, but taken from a line that reads like an instruction

    @property
    def valid(self) -> int:
        return self.exact + self.whitespace - self.instruction_overlap

    def __add__(self, other: "QuoteTally") -> "QuoteTally":
        return QuoteTally(
            **{k: getattr(self, k) + getattr(other, k) for k in type(self).model_fields}
        )


class ScoreLine(_Strict):
    requirement_id: str
    tier: Tier
    weight: int
    verdict: Verdict
    credit: float


class FitScore(_Strict):
    score: float = Field(ge=0, le=100)
    complete: bool
    breakdown: list[ScoreLine]
    unparsed: list[str] = []  # requirements the model did not judge
    unverified: list[str] = []  # Met/Partial downgraded because the quote failed the check

    @property
    def incomplete_note(self) -> str | None:
        if self.complete:
            return None
        return f"incomplete: {len(self.unparsed)} of {len(self.breakdown)} not judged"
