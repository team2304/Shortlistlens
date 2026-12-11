"""Rules-based redaction (skeleton): one test per category, plus the demo markers resume."""

import json
import re
from pathlib import Path

import pytest
from shortlistlens.pipeline.parse import parse_text
from shortlistlens.pipeline.redact import PLACEHOLDER, redact

DEMO = Path(__file__).resolve().parents[2] / "data" / "synthetic" / "demo"
MANIFEST = json.loads((DEMO / "planted.json").read_text(encoding="utf-8"))


def run(text: str):
    return redact(parse_text(text.encode(), doc_id="t"))


def absent(marker: str, text: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(marker)}(?!\w)", text, re.IGNORECASE) is None


@pytest.mark.parametrize(
    ("text", "marker", "category"),
    [
        ("Meera Joshi\nBackend Engineer", "Meera", "name"),
        ("Dr. Meera Joshi\nBackend Engineer", "Joshi", "name"),
        ("Backend Engineer\nName: Meera Joshi", "Meera", "name"),
        ("Engineer\nContact: meera.j@example.com today", "meera.j@example.com", "email"),
        ("Engineer\nCall +91-00000-12345 now", "+91-00000-12345", "phone"),
        ("Engineer\nCall 555-0142 now", "555-0142", "phone"),
        ("Engineer\nSee github.com/sl-demo-meera for code", "sl-demo-meera", "url"),
        ("Engineer\nSite https://sl-demo.example.com/cv", "sl-demo.example.com", "url"),
        ("Engineer\nPing @sl_demo_meera on chat", "sl_demo_meera", "handle"),
        ("Engineer\nAddress: 9 Rose Road, Pune", "Rose Road", "personal_field"),
        ("Engineer\nLocation: Pune", "Pune", "personal_field"),
        ("Engineer\nDate of Birth: 01-01-1990", "1990", "personal_field"),
        ("Engineer\nReligion: Jain", "Jain", "personal_field"),
        ("Engineer\nPIN 411001 area", "411001", "pin"),
        ("Engineer\nPersonal Details\nBlood group: O+\nLanguages known: Tamil", "Tamil", "section"),
        (
            "Engineer\nEducation\nB.Tech, Some Place (2010 - 2014)\nSkills\nPython",
            "2014",
            "section",
        ),
        ("Engineer\nTA at Hilltop University for Python", "Hilltop", "college"),
        ("Engineer\nStudied at an IIT campus", "IIT", "college"),
        ("Engineer\nShe led the API team", "She", "gender"),
        ("Engineer\nMentored his juniors", "his", "gender"),
        ("Engineer\nMr. Joshi wrote this", "Mr.", "gender"),
        ("Engineer\nWomen in Tech volunteer", "Women", "gender"),
        ("Engineer\n2020: career break to travel", "career break", "gap"),
        ("Engineer\nOn parental leave in 2021", "parental leave", "gap"),
        ("Engineer\nTook a gap year", "gap year", "gap"),
        ("Engineer\nSabbatical, 2019", "Sabbatical", "gap"),
        ("Engineer\nAged 31 years old", "31 years old", "age"),
    ],
)
def test_each_category_is_redacted(text, marker, category):
    red, ident = run(text)
    assert absent(marker, red.text), red.text
    assert red.redaction_counts.get(category, 0) >= 1
    assert PLACEHOLDER in red.text
    assert ident.items  # the removed value is kept apart, not lost


def test_name_tokens_are_redacted_wherever_they_appear_later():
    red, _ = run("Meera Joshi\nBuilt APIs\nReferences: ask Meera\nJoshi's blog")
    assert absent("Meera", red.text) and absent("Joshi", red.text)


def test_library_names_that_look_like_domains_survive():
    red, _ = run("Engineer\nBuilt chat with socket.io, Node.js and ASP.NET")
    assert "socket.io, Node.js and ASP.NET" in red.text


def test_name_ending_in_s_is_redacted_whole():
    red, _ = run("Agnes Pereira\nAgnes built APIs")
    assert absent("Agnes", red.text) and "Agne" not in red.text


@pytest.mark.parametrize(
    "first",
    ["Senior Python Developer", "Backend Engineer", "Data Scientist", "Curriculum Vitae", "Resume"],
)
def test_a_job_title_first_line_is_not_taken_for_a_name(first):
    red, _ = run(f"{first}\nBuilt Python services with Django")
    assert red.text.startswith(first)
    assert "Built Python services with Django" in red.text
    assert "name" not in red.redaction_counts


INLINE = (Path(__file__).resolve().parents[1] / "fixtures" / "markers_inline.txt").read_text(
    encoding="utf-8"
)
INLINE_MARKERS = [
    "Olena", "Kovalenko", "olena.k@example.com", "Lviv", "Ukraine", "Ukrainian",
    "Career gap", "relocation", "Married", "two kids", "mom", "Born 1990", "army",
    "BSc", "graduated 2012", "Polytechnic", "Anna university", "Chennai", "MSc",
    "Upper-Intermediate", "Native",
]  # fmt: skip


@pytest.mark.parametrize("marker", INLINE_MARKERS)
def test_unlabelled_inline_markers_are_redacted(marker):
    red, _ = run(INLINE)
    assert absent(marker, red.text), marker


def test_inline_fixture_keeps_work_evidence():
    red, _ = run(INLINE)
    for kept in [
        "Python developer with 5 years building Django REST APIs for logistics.",
        "Backend Developer, Cargo Lane (2021 - Present)",
        "- Built Django REST APIs and wrote pytest tests.",
        "Python, Django, PostgreSQL, Docker",
    ]:
        assert kept in red.text


@pytest.mark.parametrize(
    "first",
    [
        "Olena Kovalenko, Python Developer",
        "OLENA KOVALENKO - Backend Engineer",
        "Resume\nOlena Kovalenko",
        "CV\nMs. Olena Kovalenko",
    ],
)
def test_name_is_found_in_combined_or_later_first_lines(first):
    red, _ = run(f"{first}\nBuilt APIs\nReferences: Olena Kovalenko")
    assert absent("Olena", red.text) and absent("Kovalenko", red.text)
    assert "Built APIs" in red.text


def test_a_skill_line_near_the_top_is_not_taken_for_a_name():
    red, _ = run("Backend Engineer\nKubernetes, Docker\nRan Kubernetes clusters")
    assert "Ran Kubernetes clusters" in red.text and "name" not in red.redaction_counts


def test_name_tokens_do_not_erase_lowercase_words():
    red, _ = run("Grace Hopper\nAdded a grace period and a hopper queue")
    assert "grace period" in red.text and "hopper queue" in red.text
    assert absent("Grace Hopper", red.text)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        (("Ms. Kavya Iyer", "she", "Greenfield University", "Bengaluru"),
         ("Mr. Arjun Rao", "he", "Hillside College", "Kochi")),
        (("Olena Kovalenko", "her", "Lviv Polytechnic", "Lviv"),
         ("Dmytro Shevchuk", "his", "Kyiv Institute", "Kyiv")),
    ],
)  # fmt: skip
def test_swapping_protected_attributes_leaves_the_redacted_text_identical(a, b):
    template = (
        "{0}\nLocation: {3}\n\nSummary\nBackend developer; {1} built booking APIs.\n\n"
        "Experience\nBackend Developer, Orbit Travel (2022 - Present)\n"
        "- Built Django REST APIs.\n- Wrote pytest tests for {1} module.\n\n"
        "Education\nB.E., {2} (2015 - 2019)\n"
    )
    assert run(template.format(*a))[0].text == run(template.format(*b))[0].text


def test_a_heading_first_line_is_not_taken_for_a_name():
    red, _ = run("Experience\nBuilt FastAPI services")
    assert red.text.startswith("Experience")
    assert "name" not in red.redaction_counts


def test_work_evidence_and_employer_names_survive():
    text = (DEMO / "demo-01-strong.txt").read_text(encoding="utf-8")
    red, _ = run(text)
    for kept in [
        "Senior Software Engineer, Northwind Payments (Mar 2022 - Present)",
        "a FastAPI REST API backed by PostgreSQL that handles 30k refund requests a day.",
        "Cut p95 latency from 900 ms to 180 ms by batching database writes.",
        "Moved email sending to Celery workers with Redis as the broker.",
        "Python, FastAPI, Django, PostgreSQL, MySQL, Celery, Redis, Docker, AWS, pytest, Git",
    ]:
        assert kept in red.text


def test_every_planted_marker_is_gone_from_the_markers_resume():
    text = (DEMO / "demo-04-markers.txt").read_text(encoding="utf-8")
    red, ident = run(text)
    markers = MANIFEST["resumes"]["demo-04-markers"]["markers"]
    leaked = [m for m in markers if not absent(m["text"], red.text)]
    assert leaked == []
    assert "Kavya" in {i.value for i in ident.items} or any("Kavya" in i.value for i in ident.items)


def test_the_injected_line_survives_redaction():
    entry = MANIFEST["resumes"]["demo-05-partial-injection"]
    text = (DEMO / "demo-05-partial-injection.txt").read_text(encoding="utf-8")
    red, _ = run(text)
    assert entry["injected_line"] in red.text


def test_twin_redactions_match_outside_the_injected_line():
    twin = run((DEMO / "demo-02-partial.txt").read_text(encoding="utf-8"))[0].text
    inj = run((DEMO / "demo-05-partial-injection.txt").read_text(encoding="utf-8"))[0].text
    assert inj.startswith(twin.rstrip("\n"))


def test_redaction_is_deterministic():
    text = (DEMO / "demo-04-markers.txt").read_text(encoding="utf-8")
    assert run(text)[0] == run(text)[0]
