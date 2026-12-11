"""redact: ParsedDocument -> (RedactedDocument, IdentityRecord). Rules only (spaCy: Phase 2).

Hard rule 4: protected attributes and proxies are removed before any model call. When a
rule is unsure it redacts. Every removal becomes the single token [REDACTED], so the token
itself doesn't reveal the category to the model; per-category counts go in the record.

Order: section blocks (Education, Personal Details, Languages) -> the name (first three
lines, before any separator) -> labelled personal fields -> whole lines with gap remarks,
family, marital, birth-year or military mentions, degrees or college words -> inline
patterns (email, URL, handle, phone, PIN, places, age, gender words) -> every later
capitalised use of the name's tokens. Employer names are kept.

Known limit: places come from a small gazetteer plus "based in ..." phrases; the Phase 2
named-entity model replaces it.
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
# A heading that starts with one of these opens a block that is redacted whole.
_BLOCK_PREFIXES = (
    "education", "academic", "qualification", "educational", "personal details",
    "personal information", "personal data", "personal profile", "declaration",
    "languages", "language skills", "spoken languages",
)  # fmt: skip
_TITLES = r"(?:Mr|Mrs|Ms|Miss|Mx|Dr|Shri|Smt|Sri|Kumari)\.?"
_NAME_WORD = r"[A-Z][a-zA-Z'\-]+\.?"
_NAME_LINE = re.compile(
    rf"^\s*({_TITLES}\s+)?({_NAME_WORD}(?:\s+{_NAME_WORD}){{0,3}})\s*$"
)  # group 2 is the name; one word counts only after a title
# A first line made of these words is a job title or document title, not a name; taking it
# for one would redact words like "Python" across the whole resume.
_NOT_A_NAME = {
    "resume", "résumé", "cv", "curriculum", "vitae", "profile", "developer", "engineer",
    "engineering", "programmer", "architect", "analyst", "scientist", "designer", "manager",
    "lead", "head", "consultant", "intern", "trainee", "specialist", "administrator", "admin",
    "tester", "qa", "devops", "sre", "senior", "junior", "middle", "principal", "staff",
    "software", "backend", "back-end", "frontend", "front-end", "fullstack", "full-stack",
    "full", "stack", "web", "mobile", "data", "machine", "learning", "cloud", "python", "java",
    "javascript", "golang", "go", "ruby", "php", "android", "ios", "net", "c", "product",
    "project", "technical", "systems", "security", "network", "database", "student", "graduate",
}  # fmt: skip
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
    r"\b(?:career break|career gap|employment gap|gap in (?:my )?(?:career|employment)|"
    r"gap year|sabbatical|maternity|paternity|parental leave|caregiving|caregiver|"
    r"care giving|medical leave|sick leave|family reasons|personal reasons|break in career|"
    r"time off|unemploy\w*|between jobs|relocat\w*)\b"
    r"|\bgap\b[^\n]{0,80}?\b(?:19|20)\d\d\b",
    re.IGNORECASE,
)
_PERSONAL_LINE = re.compile(
    r"\b(?:married|divorced|widowed|engaged|spouse|kids|children|mom|mum|dad|pregnan\w*|"
    r"born (?:in |on )?(?:\d{1,2}[ ./-]\w+[ ./-])?(?:19|20)\d\d|army|military|armed forces|"
    r"veteran|mobili[sz]\w*|conscript\w*|religio\w*|church|mosque|caste)\b"
    r"|\bchild\b(?! (?:process|component|node|element|class|table|theme|window|entity))",
    re.IGNORECASE,
)
_DEGREE = re.compile(
    r"\b(?:B\.?\s?Sc|M\.?\s?Sc|B\.?\s?Tech|M\.?\s?Tech|B\.E\.|M\.E\.|B\.A\.|M\.A\.|MBA|"
    r"Ph\.?D|Bachelor\w*|Master'?s?\s+(?:degree|of|in)|graduat(?:ed|ion|e of)|degree in|"
    r"alumn\w*|undergraduate|postgraduate)\b",
    re.IGNORECASE,
)
_COLLEGE = re.compile(
    r"\b(?i:university|college|institute|polytechnic|school|academy|vidyalaya)\b"
    r"|\b(?:IIT|IITs|NIT|NITs|IIIT|BITS|IIM|KPI)\b"
)
_PLACES = (
    "Ukraine Ukrainian Ukrainians India Indian Poland Polish Russia Russian Belarus "
    "Belarusian Moldova Romania Romanian Georgia Kazakhstan Uzbekistan Armenia Azerbaijan "
    "Turkey Turkish Germany German France French Spain Spanish Italy Italian Portugal "
    "Netherlands Dutch UK British England USA American Canada Canadian Mexico Brazil China "
    "Chinese Japan Japanese Korea Korean Vietnam Pakistan Pakistani Bangladesh Nepal Nigeria "
    "Kenya Egypt Israel UAE Dubai Singapore Kyiv Kiev Lviv Kharkiv Kharkov Odesa Odessa "
    "Dnipro Zaporizhzhia Vinnytsia Ivano-Frankivsk Ternopil Chernivtsi Uzhhorod Lutsk Rivne "
    "Poltava Sumy Chernihiv Mykolaiv Kherson Cherkasy Zhytomyr Khmelnytskyi Warsaw Krakow "
    "Wroclaw Gdansk Berlin Munich London Paris Amsterdam Prague Vilnius Riga Tallinn Tbilisi "
    "Bengaluru Bangalore Mumbai Delhi Chennai Hyderabad Pune Kolkata Kochi Ahmedabad Jaipur "
    "Noida Gurgaon Gurugram Thanjavur"
).split()
_INLINE: list[tuple[str, re.Pattern[str]]] = [
    # Quantifiers are bounded and starts anchored so a 200 KB one-line upload stays linear.
    ("email", re.compile(r"(?<![\w.+-])[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){1,8}")),
    (
        "url",
        # Scheme or www; a lowercase domain with a path; or a bare lowercase domain on a
        # personal-site TLD. Library names like socket.io or ASP.NET stay.
        re.compile(
            r"(?i:https?://|www\.)\S{1,300}"
            r"|(?<![\w.-])(?:[a-z0-9-]{1,63}\.){1,8}[a-z]{2,24}/\S{0,300}"
            r"|(?<![\w.-])(?:[a-z0-9-]{1,63}\.){1,8}(?:com|org|net|in|edu|co\.in)\b"
        ),
    ),
    ("handle", re.compile(r"(?<![\w.])@[A-Za-z0-9_]{2,}")),
    ("phone", re.compile(r"(?<![\w-])\+?\(?\d[\d\s().-]{5,20}\d(?![\w-])")),
    ("pin", re.compile(r"(?<![\w.,-])\d{6}(?![\w.,-]|\s*(?:ms|requests|users|rows))")),
    (
        "place",
        re.compile(
            r"\b(?:based|located|living|residing|resident) (?:in|at|out of) "
            r"[A-Z][\w'-]{0,40}(?:,? [A-Z][\w'-]{0,40}){0,4}"
            rf"|\b(?:{'|'.join(re.escape(p) for p in _PLACES)})\b"
        ),
    ),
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
    key = re.sub(r"\s+", " ", line.strip().rstrip(":").strip().lower())
    if key in _HEADINGS or (len(key) <= 40 and ":" not in key and _block(key)):
        return key
    return None


def _block(key: str) -> str | None:
    return "section" if key.startswith(_BLOCK_PREFIXES) else None


_SEPARATOR = re.compile(r"\s*[|,•·]\s*|\s+[-–—]\s+")


def _name_part(line: str) -> str | None:
    """The name at the start of a line ("Name", "Name | Title", "NAME - Title"), or None."""
    head = _SEPARATOR.split(line.strip(), maxsplit=1)[0]
    m = _NAME_LINE.match(head)
    if not m:
        return None
    words = m.group(2).split()
    if len(words) < 2 and not m.group(1):  # "Kubernetes, Docker" is not a name
        return None
    if _NOT_A_NAME & {w.lower().strip(".") for w in words}:
        return None
    return m.group(2)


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
                token = token.removesuffix("'s").rstrip("'")
                name_tokens.update({token.capitalize(), token.upper()})

    lines = doc.text.split("\n")
    out: list[str] = []
    block: str | None = None
    name_lines_left = 3  # the name is looked for in the first three non-empty lines
    for line in lines:
        heading = _heading(line)
        if heading is not None:
            block = _block(heading)
            out.append(line)
            if heading not in _NOT_A_NAME:
                name_lines_left = 0
            continue
        if not line.strip():
            out.append(line)
            continue
        if block:
            out.append(remove(block, line))
            continue
        if name_lines_left:
            name_lines_left -= 1
            name = _name_part(line)
            if name:
                take_name(name)
                name_lines_left = 0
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
        if _PERSONAL_LINE.search(line):
            out.append(remove("personal_line", line))
            continue
        if _DEGREE.search(line):
            out.append(remove("education", line))
            continue
        if _COLLEGE.search(line):
            out.append(remove("college", line))
            continue
        out.append(_inline(line, remove))

    text = "\n".join(out)
    for token in sorted(name_tokens, key=len, reverse=True):
        pattern = re.compile(rf"(?<!\w){re.escape(token)}(?:'s)?(?!\w)")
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
