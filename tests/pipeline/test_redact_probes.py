"""Fairness re-review probes (phase 0b): layouts and proxies the rules must catch, and work
evidence they must keep. Every string here is synthetic."""

import re

import pytest
from shortlistlens.pipeline.parse import parse_text
from shortlistlens.pipeline.redact import redact

WORK = "Experience\nBuilt APIs with Celery Redis workers\nCelery Redis tuning cut latency 40%"


def run(text: str):
    return redact(parse_text(text.encode(), doc_id="p"))[0]


def absent(marker: str, text: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(marker)}(?!\w)", text, re.IGNORECASE) is None


@pytest.mark.parametrize(
    "first",
    [
        "Priya Sharma\tpriya@example.com",
        "Priya Sharma  priya@example.com",
        "Priya Sharma +91-00000-12345",
        "Priya Sharma / Backend Engineer",
        "Priya Sharma: Backend Engineer",
        "Priya Sharma (she/her)",
        "CV of Priya Sharma",
        "priya sharma",
        "PRIYA SHARMA",
        "P. R. Sharma",
        "Resume\n\nContact\nPriya Sharma | priya@example.com",
    ],
)
def test_name_layouts_are_redacted_and_work_words_survive(first):
    red = run(f"{first}\n{WORK}")
    assert absent("Sharma", red.text), red.text
    assert "Built APIs with Celery Redis workers" in red.text
    assert "Celery Redis tuning cut latency 40%" in red.text


def test_no_name_found_is_counted_not_guessed():
    red = run("Backend Engineer\nBuilt APIs\nCelery Redis\n" + WORK)
    assert red.redaction_counts.get("name_not_found") == 1
    assert "Built APIs" in red.text and "Celery Redis" in red.text


@pytest.mark.parametrize(
    "line",
    [
        "Age 34", "34-year-old engineer", "Year of birth 1990", "Class of 2012", "Born '90",
        "BE (CSE), 2012", "B.S. in CS, 2012", "BS Computer Science 2012", "HSC 2008, SSC 2006",
        "10th 2006, 12th 2008", "Hiatus 2018-2020", "On leave 2020",
        "Stepped away from work 2019-2021 to look after my parents",
        "Back to work after a break", "Housewife 2015-2018", "Homemaker",
        "Fluent in Hindi and Tamil, native Urdu speaker", "English: B2",
        "Hindu", "Muslim", "Christian", "Nigerian citizen", "Single parent",
        "Navy service 2010", "NCC cadet",
    ],
)  # fmt: skip
def test_proxy_lines_are_removed(line):
    red = run(f"Backend Engineer\n{line}\n{WORK}")
    words = [w for w in re.findall(r"[A-Za-z]{4,}", line)
             if w.lower() not in {"engineer", "work", "after", "with", "from"}]  # fmt: skip
    assert all(absent(w, red.text) for w in words), red.text
    assert line not in red.text
    assert "Built APIs with Celery Redis workers" in red.text


@pytest.mark.parametrize("heading", ["Language", "Languages:", "Language Skills"])
def test_language_headings_open_a_redacted_block(heading):
    red = run(f"Backend Engineer\n{heading}\nTamil (native)\nSkills\nPython")
    assert absent("Tamil", red.text) and "Python" in red.text


@pytest.mark.parametrize(
    "kept",
    [
        "Relocated services to AWS and fixed a time off-by-one bug",
        "Built a School management SaaS for 200 clients",
        "Wrote a gap analysis tool in 2020",
        "Graduated from manual to automated deploys",
        "Integrated India Post and Dubai Holding APIs",
        "Built payments for a Polish bank",
        "Moved MS SQL Server jobs to PostgreSQL",
    ],
)
def test_work_evidence_is_not_over_redacted(kept):
    red = run(f"Backend Engineer\n{kept}")
    assert kept in red.text, red.text


SWAP_TEMPLATES = [
    "{name}\t{handle}@example.com\n{work}\nMentored juniors; {pron} led reviews.\n",
    "{name} / Backend Engineer\nBased in {city}\n{work}\n",
    "CV of {name}\n{work}\nEducation\nB.Tech, {college} ({year})\n",
    "{name} ({pron}/{obj})\n{work}\nLanguages\n{lang} (native)\n",
]
PEOPLE = [
    dict(name="Priya Sharma", handle="priya", pron="she", obj="her", city="Pune",
         college="Riverside Institute", year="2012", lang="Marathi"),
    dict(name="Arjun Rao", handle="arjun", pron="he", obj="him", city="Kochi",
         college="Hillside College", year="2016", lang="Malayalam"),
    dict(name="Olena Kovalenko", handle="olena", pron="she", obj="her", city="Lviv",
         college="Lviv Polytechnic", year="2010", lang="Ukrainian"),
]  # fmt: skip


@pytest.mark.parametrize("template", SWAP_TEMPLATES)
def test_swaps_give_identical_redacted_text(template):
    """Identical redacted text means an identical model payload, so the score cannot move."""
    work = "Experience\nBuilt Django REST APIs and pytest suites"
    texts = {run(template.format(work=work, **p)).text for p in PEOPLE}
    assert len(texts) == 1, texts


# --- round 3: fairness re-review 2 and code review ----------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Priya Sharma priya@example.com\nPriya built APIs",
        "Senior Python Developer\nPriya Sharma\nPriya built APIs",
        "Maria Del Carmen Garcia Lopez\nMaria built APIs",
    ],
)
def test_round3_name_layouts(text):
    red = run(text)
    first = text.split("\n")[-2].split()[0] if "Senior" in text else text.split()[0]
    assert absent(first, red.text), red.text
    assert "built APIs" in red.text


def test_fallback_name_never_erases_tech_words():
    red = run("Backend Engineer\nCelery Redis\nKafka Docker\n" + WORK)
    assert "Celery Redis tuning cut latency 40%" in red.text


@pytest.mark.parametrize(
    ("line", "gone"),
    [
        ("DOB 01/02/1990", "1990"),
        ("I am 34 years of age", "34"),
        ("Grandmother of three", "Grandmother"),
        ("Wheelchair user; disabled", "Wheelchair"),
        ("Pronouns they/them", "they"),
        ("github: priyasharma", "priyasharma"),
    ],
)
def test_round3_proxies_are_removed(line, gone):
    red = run(f"Backend Engineer\n{line}\n{WORK}")
    assert absent(gone, red.text), red.text


@pytest.mark.parametrize(
    "kept",
    [
        "Engaged with clients to ship a billing API",
        "Built a citizen services portal in Django",
        "Took care of on-call rotations and deployments",
        "Built an on leave tracker in Flask",
        "Built time off tracking module in Django",
        "Navy Federal Credit Union, Backend Developer",
        "Migrated a born-digital archive to S3",
        "Cut p99 to 10th of baseline",
        "Built KPI dashboards in Grafana for 12 teams",
        "Built a Python school timetable service",
        "Skilled in asp.net core and vb.net",
        "Backend Engineer, Acme  01.2019" + " - " + "03.2021",  # split: not a phone
        "Backend Engineer, Acme (06/2018 - 12/2020)",
    ],
)
def test_round3_work_evidence_survives(kept):
    red = run(f"Backend Engineer\n{kept}")
    assert kept in red.text, red.text


@pytest.mark.parametrize(
    "lines",
    [
        "Skills\nLanguages & Frameworks\nPython, Django, FastAPI\nPostgreSQL, Redis",
        "Skills\nMobile: React Native, Kotlin",
        "Experience\nLanguage models fine-tuning at Acme\nBuilt RAG search in Python",
    ],
)
def test_skill_subheadings_and_labels_are_not_personal(lines):
    red = run(f"Backend Engineer\n{lines}")
    for kept in lines.split("\n")[1:]:
        assert kept in red.text, red.text


@pytest.mark.parametrize(
    "heading",
    [
        "Languages spoken",
        "Language Proficiency",
        "Personal Info",
        "EDUCATION DETAILS",
        "Academic Profile",
        "Education & Certifications:",
        "Personal Details and Declaration",
        "Spoken Languages",
        "Educational Background",
    ],
)
def test_heading_variants_open_a_redacted_block(heading):
    red = run(f"Backend Engineer\n{heading}\nHindi\n2008 - 2012\nSkills\nPython")
    assert absent("Hindi", red.text), red.text
    assert "2008 - 2012" not in red.text, red.text
    assert "Python" in red.text


@pytest.mark.parametrize(
    "heading", ["Personal Projects", "Languages & Frameworks", "Programming Languages"]
)
def test_work_headings_starting_like_personal_ones_stay(heading):
    red = run(f"Backend Engineer\nSkills\n{heading}\nPython, Django, FastAPI")
    assert "Python, Django, FastAPI" in red.text, red.text


def test_birthday_label_is_a_personal_field():
    red = run("Backend Engineer\nBirthday: 1 Jan\n" + WORK)
    assert "1 Jan" not in red.text, red.text


@pytest.mark.parametrize(
    "heading",
    [
        "Education / Certifications",
        "Education, Training",
        "Education | Languages",
        "Education + Courses",
        "Education (Bachelors)",
        "Education and Courses",
        "Schooling",
        "Academic Coursework",
    ],
)
def test_heading_variants_with_other_punctuation_open_a_redacted_block(heading):
    red = run(f"Backend Engineer\n{heading}\nHindi\n2008 - 2012\nSkills\nPython")
    assert absent("Hindi", red.text), red.text
    assert "2008 - 2012" not in red.text, red.text
    assert "Python" in red.text


@pytest.mark.parametrize("heading", ["School Projects", "Skills / Tools", "Languages, Frameworks"])
def test_work_headings_with_punctuation_stay(heading):
    red = run(f"Backend Engineer\nSkills\n{heading}\nPython, Django, FastAPI")
    assert "Python, Django, FastAPI" in red.text, red.text


@pytest.mark.parametrize("heading", ["Education - Training", "Education – Languages"])
def test_heading_split_by_a_spaced_dash_opens_a_redacted_block(heading):
    red = run(f"Backend Engineer\n{heading}\nHindi\n2008 - 2012\nSkills\nPython")
    assert absent("Hindi", red.text) and "2008 - 2012" not in red.text, red.text
