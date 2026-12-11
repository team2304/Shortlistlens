"""redact: ParsedDocument -> (RedactedDocument, IdentityRecord). Rules only (spaCy: Phase 2).

Hard rule 4: protected attributes and proxies are removed before any model call. When a
rule is unsure it redacts. Every removal becomes the single token [REDACTED], so the token
itself doesn't reveal the category to the model; per-category counts go in the record.

Order: section blocks (Education, Personal Details) -> the name line -> labelled personal
fields -> whole lines with gap remarks or college words -> inline patterns (email, URL,
handle, phone, PIN, age, gender words) -> every later use of the name's tokens.
Employer names are kept.
"""

import re
from collections import Counter

from shortlistlens.schemas import IdentityItem, IdentityRecord, ParsedDocument, RedactedDocument

PLACEHOLDER = "[REDACTED]"

_HEADINGS = {
    "summary", "profile", "objective", "about", "about me", "experience", "work experience",
    "professional experience", "employment", "employment history", "work history", "projects",
    "personal projects", "skills", "technical skills", "certifications", "certificates",
    "achievements", "awards", "publications", "languages", "interests", "hobbies", "contact",
    "references", "education", "academics", "academic background", "qualifications",
    "educational qualifications", "personal details", "personal information", "personal data",
    "personal profile", "declaration",
}  # fmt: skip
_BLOCK_SECTIONS = {
    "education": "section",
    "academics": "section",
    "academic background": "section",
    "qualifications": "section",
    "educational qualifications": "section",
    "personal details": "section",
    "personal information": "section",
    "personal data": "section",
    "personal profile": "section",
    "declaration": "section",
}
_TITLES = r"(?:Mr|Mrs|Ms|Miss|Mx|Dr|Shri|Smt|Sri|Kumari)\.?"
_NAME_WORD = r"[A-Z][a-zA-Z'\-]+\.?"
_NAME_LINE = re.compile(rf"^\s*(?:{_TITLES}\s+)?({_NAME_WORD}(?:\s+{_NAME_WORD}){{0,3}})\s*$")
_FIELD = re.compile(
    r"^\s*(?:name|full name|address|permanent address|current address|present address|"
    r"location|city|hometown|home town|native place|place of birth|dob|d\.o\.b\.?|"
    r"date of birth|birth ?date|age|gender|sex|pronouns|marital status|nationality|"
    r"religion|caste|category|father'?s name|mother'?s name|spouse'?s? name|husband'?s name|"
    r"wife'?s name|passport(?: no\.?| number)?|visa status|blood group|languages known|"
    r"phone|mobile|email|e-mail)\s*[:\-–]",
    re.IGNORECASE,
)
_GAP = re.compile(
    r"\b(?:career break|sabbatical|maternity|paternity|parental leave|caregiving|caregiver|"
    r"care giving|medical leave|sick leave|gap year|family reasons|personal reasons|"
    r"break in career|time off)\b",
    re.IGNORECASE,
)
_COLLEGE = re.compile(
    r"\b(?:University|College|Institute|Polytechnic|School|Academy|Vidyalaya|"
    r"IIT|IITs|NIT|NITs|IIIT|BITS|IIM)\b"
)
_INLINE: list[tuple[str, re.Pattern[str]]] = [
    ("email", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    (
        "url",
        # Scheme or www; a lowercase domain with a path; or a bare lowercase domain on a
        # personal-site TLD. Library names like socket.io or ASP.NET stay.
        re.compile(
            r"(?i:https?://|www\.)\S+"
            r"|\b(?:[a-z0-9-]+\.)+[a-z]{2,}/\S*"
            r"|\b(?:[a-z0-9-]+\.)+(?:com|org|net|in|edu|co\.in)\b"
        ),
    ),
    ("handle", re.compile(r"(?<![\w.])@[A-Za-z0-9_]{2,}")),
    ("phone", re.compile(r"(?<![\w-])\+?\(?\d[\d\s().-]{5,}\d(?![\w-])")),
    ("pin", re.compile(r"(?<![\w.,-])\d{6}(?![\w.,-]|\s*(?:ms|requests|users|rows))")),
    (
        "age",
        re.compile(r"\b(?:aged?\s*:?\s*)?\d{2}\s*(?:years? old|yrs? old|y/o)\b", re.IGNORECASE),
    ),
    (
        "gender",
        re.compile(
            r"(?<!\w)(?:Mr|Mrs|Ms|Mx)\.|\b(?:he|she|him|her|his|hers|himself|herself|"
            r"miss|male|female|man|woman|men|women|boy|boys|girl|girls|gentleman|lady|ladies|"
            r"husband|wife|mother|father|son|daughter|brother|sister|transgender|non-binary)\b",
            re.IGNORECASE,
        ),
    ),
]
_YEAR_RANGE = re.compile(r"^\(?(?:19|20)\d\d\)?\s*[-–to]+\s*\(?(?:19|20)\d\d\)?$")


def _heading(line: str) -> str | None:
    key = line.strip().rstrip(":").strip().lower()
    return key if key in _HEADINGS else None


def redact(doc: ParsedDocument) -> tuple[RedactedDocument, IdentityRecord]:
    counts: Counter[str] = Counter()
    items: list[IdentityItem] = []
    name_tokens: set[str] = set()

    def remove(category: str, value: str) -> str:
        counts[category] += 1
        if value.strip():
            items.append(IdentityItem(kind=category, value=value.strip()))
        return PLACEHOLDER

    def take_name(fragment: str) -> None:
        for token in re.findall(r"[A-Za-z][A-Za-z'\-]+", fragment):
            if not re.fullmatch(_TITLES, token, re.IGNORECASE) and len(token) >= 2:
                name_tokens.add(token.removesuffix("'s").rstrip("'"))

    lines = doc.text.split("\n")
    out: list[str] = []
    block: str | None = None
    first_content = True
    for line in lines:
        heading = _heading(line)
        if heading is not None:
            block = _BLOCK_SECTIONS.get(heading)
            out.append(line)
            first_content = False
            continue
        if not line.strip():
            out.append(line)
            continue
        if block:
            out.append(remove(block, line))
            continue
        if first_content:
            first_content = False
            m = _NAME_LINE.match(line)
            if m:
                take_name(m.group(1))
                out.append(remove("name", line))
                continue
        field = _FIELD.match(line)
        if field:
            label = field.group(0).lower()
            if label.strip().startswith(("name", "full name")):
                take_name(line[field.end() :])
                out.append(remove("name", line))
            else:
                out.append(remove("personal_field", line))
            continue
        if _GAP.search(line):
            out.append(remove("gap", line))
            continue
        if _COLLEGE.search(line):
            out.append(remove("college", line))
            continue
        out.append(_inline(line, remove))

    text = "\n".join(out)
    for token in sorted(name_tokens, key=len, reverse=True):
        pattern = re.compile(rf"(?<!\w){re.escape(token)}(?:'s)?(?!\w)", re.IGNORECASE)
        text = pattern.sub(lambda m: remove("name", m.group(0)), text)

    return (
        RedactedDocument(
            doc_id=doc.doc_id, text=text, redaction_counts=dict(sorted(counts.items()))
        ),
        IdentityRecord(doc_id=doc.doc_id, items=items),
    )


def _inline(line: str, remove) -> str:
    for category, pattern in _INLINE:

        def repl(m: re.Match[str], category: str = category) -> str:
            value = m.group(0)
            if category == "phone":
                digits = re.sub(r"\D", "", value)
                if len(digits) < 7 or _YEAR_RANGE.match(value.strip()):
                    return value
            if PLACEHOLDER in value:
                return value
            return remove(category, value)

        line = pattern.sub(repl, line)
    return line
