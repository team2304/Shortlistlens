"""redact: ParsedDocument -> (RedactedDocument, IdentityRecord). Rules only (spaCy: Phase 2).

Hard rule 4: protected attributes and proxies are removed before any model call. Every
removal becomes the single token [REDACTED], so the token itself doesn't reveal the
category to the model; per-category counts go in the record.

Order:
1. Section blocks (Education, Personal Details, Language...) are removed whole.
2. The name: looked for near the top. It is cut at the first character that can't be part
   of a name (tab, double space, | / : , ( + @ digits, " - "), and its words are replaced
   across the resume only when the line is clearly a name (first content line, a title,
   "CV of ...", or contact details or "|" on the same line). Otherwise nothing is guessed
   and `name_not_found` is counted.
3. Labelled personal fields ("Address:", "DOB:" ...).
4. Whole lines with gap remarks, family, marital, birth-year, age, service, religion or
   citizenship mentions, language proficiency, degrees, schools or colleges.
5. Inline: email, URL, handle, phone, PIN, places, age, gender words.
6. Every later capitalised use of the name's words.

Patterns aim at personal context so work evidence survives ("Relocated services to AWS",
"a Polish bank", "MS SQL Server"). Known limits until the Phase 2 named-entity model:
places come from a small gazetteer plus "based in ..." phrases, and college names written
without a keyword ("VJTI") are missed.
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
    "contacts", "references", "education", "academics", "academic background",
    "qualifications", "educational qualifications", "personal details",
    "personal information", "personal data", "personal profile", "declaration",
}  # fmt: skip
# Headings that may sit above the name without ending the search for it.
_PRE_NAME_HEADINGS = {"contact", "contacts", "profile", "about", "about me"}
# A heading opens a block removed whole when every word is from this vocabulary and one is
# a core word: "Languages spoken", "EDUCATION DETAILS", "Personal Details and Declaration".
# "Languages & Frameworks", "Personal Projects" and "Language models ..." stay readable.
_BLOCK_CORE = {
    "education", "educational", "academic", "academics", "qualification", "qualifications",
    "personal", "declaration", "language", "languages", "linguistic", "schooling",
}  # fmt: skip
_BLOCK_QUALIFIERS = {
    "spoken", "known", "proficiency", "proficiencies", "skills", "details", "detail", "info",
    "information", "data", "profile", "background", "history", "record", "records",
    "credentials", "and", "training", "certifications", "certificates", "certification",
    "achievements", "particulars", "level", "levels", "courses", "course", "coursework",
    "school", "schooling",
}  # fmt: skip
_DOC_TITLES = {"resume", "résumé", "cv", "curriculum vitae", "bio", "biodata"}
_TITLES = r"(?:Mr|Mrs|Ms|Miss|Mx|Dr|Shri|Smt|Sri|Kumari)\.?"
_WORD = r"[A-Za-z][A-Za-z'\-]*\.?"
# Name words separated by single spaces; the rest of the line must start with something
# that can't be part of a name.
_NAME_START = re.compile(
    rf"^\s*(?P<prefix>(?:cv|resume|résumé|curriculum vitae|profile) of\s+)?"
    rf"(?P<title>{_TITLES}\s+)?(?P<name>{_WORD}(?: {_WORD}){{0,4}})"
    r"(?P<rest>\s*$|\t.*|\s{2,}.*|\s*[|/:,(•·+@<\[].*|\s+[-–—]\s.*|\s+\+?\d.*|\s+\S+@.*)$",
    re.IGNORECASE,
)
_NAME_CUE = re.compile(r"[|@]|\+?\d[\d\s().-]{6,}\d")
# Words that make a candidate a job or document title, not a name.
_NOT_A_NAME = {
    "resume", "résumé", "cv", "curriculum", "vitae", "profile", "developer", "engineer",
    "engineering", "programmer", "architect", "analyst", "scientist", "designer", "manager",
    "lead", "head", "consultant", "intern", "trainee", "specialist", "administrator", "admin",
    "tester", "qa", "devops", "sre", "senior", "junior", "middle", "principal", "staff",
    "software", "backend", "back-end", "frontend", "front-end", "fullstack", "full-stack",
    "full", "stack", "web", "mobile", "data", "machine", "learning", "cloud", "python", "java",
    "javascript", "golang", "go", "ruby", "php", "android", "ios", "net", "c", "product",
    "project", "technical", "systems", "security", "network", "database", "student",
    "graduate", "contact", "summary", "experience", "skills", "about", "the", "and", "of",
    "built", "worked", "with", "for", "in", "at",
}  # fmt: skip
# Technology words: a fallback name candidate made of these is a skills line, and they are
# never spread across the resume as name tokens.
_TECH = {
    "celery", "redis", "kafka", "docker", "kubernetes", "django", "flask", "fastapi", "react",
    "angular", "vue", "node", "spring", "postgres", "postgresql", "mysql", "mongodb", "aws",
    "azure", "gcp", "linux", "git", "jenkins", "terraform", "ansible", "spark", "hadoop",
    "airflow", "pandas", "numpy", "pytorch", "tensorflow", "kotlin", "swift", "rust", "scala",
    "typescript", "graphql", "rest", "api", "apis", "grafana", "prometheus", "elastic",
    "elasticsearch", "rabbitmq", "nginx", "selenium", "pytest", "jira", "figma", "excel",
    "power", "bi", "tableau", "salesforce", "sap", "oracle", "sql", "nosql", "html", "css",
    "sass", "webpack", "laravel", "symfony", "rails", "unity", "unreal", "flutter", "dart",
}  # fmt: skip
_FIELD = re.compile(
    r"^\s*(?:name|full name|address|permanent address|current address|present address|"
    r"location|city|hometown|home town|native place|place of birth|dob|d\.o\.b\.?|"
    r"date of birth|birth ?date|age|gender|sex|pronouns|marital status|nationality|"
    r"citizenship|religion|caste|category|father'?s name|mother'?s name|spouse'?s? name|"
    r"husband'?s name|wife'?s name|passport(?: no\.?| number)?|visa status|blood group|"
    r"birthday|languages known|mother tongue|phone|mobile|email|e-mail)\s*[:\-–]",
    re.IGNORECASE,
)
_GAP = re.compile(
    r"\b(?:career break|career gap|employment gap|gap in (?:my )?(?:career|employment)|"
    r"gap year|sabbatical|hiatus|leave of absence|maternity|paternity|"
    r"(?:was|went|been|being) on leave|on leave (?:in|from|during|since|for|to)\b|"
    r"parental leave|caregiving|caregiver|care giving|medical leave|sick leave|"
    r"family reasons|personal reasons|family responsibilities|break in career|"
    r"break from work|stepped away|step away|back to work|return(?:ing)? to work|"
    r"returnship|after a break|housewife|homemaker|stay[- ]at[- ]home|"
    r"(?:took|taking) care of (?:my|our|a|the) (?:parents?|family|child\w*|kids|mother|"
    r"father|son|daughter|baby|spouse|husband|wife)|"
    r"look(?:ed|ing)? after (?:my|our|a|the) |unemploy\w*|between jobs|"
    r"relocat\w* (?:to|from|due|with|because|back)|open to relocation|willing to relocate|"
    r"for relocation)\b"
    r"|\b(?:took |taking )time off\b|\btime off (?:in|from|during|for|to|between)\b"
    r"|\b(?:gap|break)\s+(?:in|of|between|from|during|for)\b[^\n]{0,60}?\b(?:19|20)\d\d\b"
    r"|^\W*on leave\b",
    re.IGNORECASE,
)
_PERSONAL_LINE = re.compile(
    r"\b(?:married|divorced|widowed|engaged to|spouse|single parent|kids|children|mom|mum|"
    r"dad|grand(?:mother|father|parent|ma|pa)\w*|pregnan\w*|year of birth|army|"
    r"(?:in|with) the navy|navy (?:service|veteran|officer|reserve)|indian navy|air force|"
    r"military|armed forces|veteran|ncc|cadet|national service|reservist|mobili[sz]\w*|"
    r"conscript\w*|religio\w*|church|mosque|temple|caste|hindu|muslim|christian|sikh|"
    r"buddhist|jewish|catholic|citizenship|national of|disabled|disabilit\w*|wheelchair|"
    r"deaf|blind|neurodivergent|autis\w*|dyslexi\w*|adhd)\b"
    r"|\bborn\b(?!-)|(?<![a-z] )\b[A-Z][a-z]+ citizen\b|\b(?:i am|i'm) an? \w+ citizen\b"
    r"|\bclass of (?:19|20)\d\d\b"
    r"|\bchild\b(?! (?:process|component|node|element|class|table|theme|window|entity))",
    re.IGNORECASE,
)
_AGE_LINE = re.compile(
    r"\baged?\s*:?\s*\d{2}\b|\b\d{2}[- ]?(?:years?|yrs?)[- ]old\b|\b\d{2}\s*y/o\b"
    r"|\b\d{2} years of age\b|\b(?:dob|d\.o\.b\.?|date of birth|birth ?date)\s*[:\-–]?\s*\d",
    re.IGNORECASE,
)
_LANGUAGES = (
    r"English|Hindi|Tamil|Telugu|Urdu|Bengali|Bangla|Marathi|Kannada|Malayalam|Gujarati|"
    r"Punjabi|Odia|Assamese|Ukrainian|Russian|Polish|German|French|Spanish|Italian|"
    r"Portuguese|Arabic|Chinese|Mandarin|Japanese|Korean|Turkish"
)
_LANGUAGE_LINE = re.compile(
    rf"\b(?:{_LANGUAGES})\b.*\b(?:fluent|fluency|mother tongue|speaker|proficien\w*|"
    r"bilingual|conversational|(?:upper|pre)[- ]?intermediate|native)\b"
    rf"|\b(?:fluent|fluency|native|bilingual|conversational)\b.*\b(?:{_LANGUAGES})\b"
    rf"|\b(?:{_LANGUAGES})\b\s*[:(-]\s*[ABC][12]\b"
)
_DEGREE = re.compile(
    r"\b(?:B|M)\.(?:E|A|S|Sc|Tech)\."
    r"|\b(?:B\.?\s?Sc|M\.?\s?Sc|B\.?\s?Tech|M\.?\s?Tech|MBA|Ph\.?D|Bachelor\w*|"
    r"Master'?s?\s+(?:degree|of|in)|degree in|alumn\w*|"
    r"undergraduate|postgraduate|HSC|SSC|HSLC|SSLC|CBSE|ICSE|PUC)\b"
    r"|\b(?:10|12)th\b(?=\s*[(,:-]?\s*(?:(?:19|20)\d\d|grade|standard|std|class|board))"
    r"|\bB\.?E\b\.?(?=\s*[(,/]|\s+(?:in|CSE|IT|ECE|EEE|Mech|Civil|Computer))"
    r"|\b[BM]S\s+(?:in\b|Computer|CS\b|Information|Electrical|Mechanical)"
    r"|\bclass (?:x|xii|10|12)\b"
    r"|\bgraduat(?:ed|ion|e of)\b(?=[^\n]{0,40}(?:\b(?:19|20)\d\d\b|\b(?:university|college|"
    r"institute|degree|honou?rs)\b|from (?-i:[A-Z])))",
    re.IGNORECASE,
)
_COLLEGE = re.compile(
    r"[A-Z][\w.'&-]*\s+(?:(?i:university|college|institute|polytechnic|vidyalaya)|"
    r"School|Academy)\b"
    r"|\b(?i:university|college|institute|polytechnic|school|academy) of [A-Z]"
    r"|\b(?:IIT|IITs|NIT|NITs|IIIT|BITS|IIM)\b"
)
_PLACES = (
    "Ukraine Ukrainian Ukrainians India Indian Poland Polish Russia Russian Belarus "
    "Belarusian Moldova Romania Romanian Georgia Kazakhstan Uzbekistan Armenia Azerbaijan "
    "Turkey Turkish Germany German France French Spain Spanish Italy Italian Portugal "
    "Netherlands Dutch UK British England USA American Canada Canadian Mexico Mexican Brazil "
    "Brazilian China Chinese Japan Japanese Korea Korean Vietnam Vietnamese Pakistan "
    "Pakistani Bangladesh Bangladeshi Nepal Nepali Nigeria Nigerian Kenya Kenyan Egypt "
    "Egyptian Philippines Filipino Israel UAE Dubai Singapore Kyiv Kiev Lviv Kharkiv Kharkov "
    "Odesa Odessa Dnipro Zaporizhzhia Vinnytsia Ivano-Frankivsk Ternopil Chernivtsi Uzhhorod "
    "Lutsk Rivne Poltava Sumy Chernihiv Mykolaiv Kherson Cherkasy Zhytomyr Khmelnytskyi "
    "Warsaw Krakow Wroclaw Gdansk Berlin Munich London Paris Amsterdam Prague Vilnius Riga "
    "Tallinn Tbilisi Lisbon Bengaluru Bangalore Mumbai Delhi Chennai Hyderabad Pune Kolkata "
    "Kochi Ahmedabad Jaipur Noida Gurgaon Gurugram Bhopal Indore Lucknow Chandigarh "
    "Coimbatore Thanjavur Odisha Kerala Karnataka Maharashtra"
).split()
# A place word followed by one of these names an employer or market, not the candidate.
_ORG_AFTER_PLACE = re.compile(
    r" (?:bank|company|startup|client|clients|market|fintech|retailer|team|product|"
    r"customers|government|airline|telecom|[A-Z][a-z]+)\b"
)
_PLACE_NAMES = set(_PLACES)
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
            r"|(?<![\w.-])(?:[a-z0-9-]{1,63}\.){1,8}(?:com|org|in|edu|co\.in)\b"
            r"|\b(?i:github|gitlab|linkedin|twitter|telegram|skype|x)\s*:\s*\S{1,100}"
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
            r"(?<!\w)(?:Mr|Mrs|Ms|Mx)\.|\b(?:she|he|they|xe|ze)/\w+\b"
            r"|\b(?:he|she|him|her|his|hers|himself|herself|"
            r"miss|male|female|man|woman|men|women|boy|boys|girl|girls|gentleman|lady|ladies|"
            r"husband|wife|mother|father|son|daughter|brother|sister|transgender|non-binary)\b",
            re.IGNORECASE,
        ),
    ),
]
_DATE = r"\(?(?:\d{1,2}[./])?(?:19|20)\d\d\)?"
_YEAR_RANGE = re.compile(rf"^{_DATE}(?:\s*(?:[-–]|to)\s*{_DATE})?$")
_LINE_RULES = [
    ("gap", _GAP),
    ("age", _AGE_LINE),
    ("personal_line", _PERSONAL_LINE),
    ("language", _LANGUAGE_LINE),
    ("education", _DEGREE),
    ("college", _COLLEGE),
]


def _heading(line: str) -> str | None:
    key = re.sub(r"\([^)]{0,60}\)", " ", line.strip().rstrip(":").strip().lower())
    key = re.sub(r"\s*[&/,|+]\s*", " and ", key)  # "Education / Certifications"
    key = re.sub(r"\s+[-–—]\s+", " and ", key)  # "Education - Training"
    key = re.sub(r"\s+", " ", key).strip()
    return key if key in _HEADINGS or _is_block(key) else None


def _is_block(key: str) -> bool:
    words = key.split()
    return (
        0 < len(words) <= 5
        and any(w in _BLOCK_CORE for w in words)
        and all(w in _BLOCK_CORE or w in _BLOCK_QUALIFIERS for w in words)
    )


def _block(key: str) -> str | None:
    return "section" if _is_block(key) else None


def _find_name(line: str, first_content: bool) -> str | None:
    """The name at the start of `line` if the line clearly carries one, else None."""
    m = _NAME_START.match(line)
    if not m:
        return None
    words = []
    raw = m.group("name").split(" ")
    if m.group("rest").startswith("@") and len(raw) > 1:
        raw = raw[:-1]  # "Priya Sharma priya@example.com": the last word is the email's
    for w in raw:
        if w.lower().strip(".") in _NOT_A_NAME or w.lower() in _TECH:
            break
        words.append(w)
    full = [w for w in words if len(w.strip(".")) >= 2]
    if not full or (len(words) < 2 and not m.group("title")):
        return None
    styles = {"upper" if w.isupper() else "title" if w[0].isupper() else "lower" for w in full}
    if "lower" in styles and (len(styles) > 1 or not first_content):
        return None  # an all-lowercase name is trusted only on the first content line
    cue = first_content or m.group("title") or m.group("prefix") or _NAME_CUE.search(line)
    # Fallback near the top: a line that is only 2-5 Title-case or UPPER words, none of them
    # job or technology words, is taken for a name (when unsure, redact).
    standalone = (
        not m.group("rest").strip() and len(words) == len(raw) >= 2 and "lower" not in styles
    )
    return " ".join(words) if cue or standalone else None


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

    out: list[str] = []
    block: str | None = None
    name_window = 4  # non-empty lines near the top where a name may appear
    first_content = True
    for line in doc.text.split("\n"):
        heading = _heading(line)
        if heading is not None:
            block = _block(heading)
            out.append(line)
            if heading not in _PRE_NAME_HEADINGS:
                name_window = 0
            continue
        if not line.strip():
            out.append(line)
            continue
        if block:
            out.append(remove(block, line))
            continue
        if name_window and not name_tokens:
            name_window -= 1
            is_doc_title = line.strip().lower().rstrip(":") in _DOC_TITLES
            name = None if is_doc_title else _find_name(line, first_content)
            if not is_doc_title:
                first_content = False
            if name:
                take_name(name)
                out.append(remove("name", line))
                continue
        field = _FIELD.match(line)
        if field and re.match(r"\s*(?:phone|mobile|email|e-mail)", line, re.IGNORECASE):
            if not re.search(r"\d{3}|@", line[field.end() :]):
                field = None  # "Mobile: React Native" is a skills line
        if field:
            if field.group(0).strip().lower().startswith(("name", "full name")):
                take_name(line[field.end() :])
                out.append(remove("name", line))
            else:
                out.append(remove("personal_field", line))
            continue
        rule = next((cat for cat, pattern in _LINE_RULES if pattern.search(line)), None)
        if rule:
            out.append(remove(rule, line))
            continue
        out.append(_inline(line, remove))

    if not name_tokens:
        counts["name_not_found"] += 1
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
            if category == "place" and value in _PLACE_NAMES:
                after = _ORG_AFTER_PLACE.match(m.string, m.end())
                if after and after.group(0).strip() not in _PLACE_NAMES:
                    return value  # "India Post", "a Polish bank": an employer, not the person
            if PLACEHOLDER in value:
                return value
            return remove(category, value)

        line = pattern.sub(repl, line)
    return line
