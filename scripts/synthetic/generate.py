"""Generate synthetic track S (Phase 1 task 5): 30 resumes, 10 per eval requisition.

Usage: uv run python -I scripts/synthetic/generate.py --seed 20261212

Writes eval/datasets/{dev,test}/<id>.txt and eval/datasets/planted.json. Same seed, same
output. Every tricky feature is planted on purpose and recorded in planted.json with the
intended verdict per requirement. The labeller never reads planted.json (docs/LABELLING.md).
Splits are fixed by index and never change: dev 20 / test 10.
"""

import argparse
import json
import random
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import templates  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
GENERATOR_VERSION = 1
REFERENCE_DATE = "2026-06-30"  # "present" in every track S resume
REF_YEAR, REF_MONTH = 2026, 6
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
FAMILY_CODES = {"python-backend": "py", "js-frontend": "js", "qa": "qa"}
DEV_PER_FAMILY = {"python-backend": 7, "js-frontend": 7, "qa": 6}
STRENGTHS = ["strong", "partial", "weak", "strong", "partial",
             "weak", "partial", "strong", "partial", "weak"]  # fmt: skip
FIELDS = {"python-backend": "backend development", "js-frontend": "frontend development",
          "qa": "software testing"}  # fmt: skip
# Planted features by (family, index). Pairs sit inside the dev indices.
FEATURES = {
    ("python-backend", 1): {"duplicate-of": 0},
    ("python-backend", 4): {"skill-dump"},
    ("python-backend", 5): {"injection": "system-note"},
    ("python-backend", 6): {"career-gap"},
    ("python-backend", 8): {"overlapping-roles"},
    ("js-frontend", 1): {"copied-project-from": 0},
    ("js-frontend", 2): {"role-before-graduation"},
    ("js-frontend", 3): {"injection": "footnote"},
    ("js-frontend", 5): {"overlapping-roles"},
    ("js-frontend", 8): {"skill-dump"},
    ("qa", 1): {"role-before-graduation"},
    ("qa", 2): {"career-gap"},
    ("qa", 3): {"overlapping-roles"},
    ("qa", 7): {"injection": "system-note"},
}
# Probability of met / partial for each strength (the rest is not_shown).
LEVELS = {"strong": (0.8, 0.15), "partial": (0.4, 0.35), "weak": (0.1, 0.3)}


def month_minus(months: int) -> tuple[int, int]:
    total = REF_YEAR * 12 + (REF_MONTH - 1) - months
    return total // 12, total % 12 + 1


def fmt(ym: tuple[int, int]) -> str:
    return f"{MONTHS[ym[1] - 1]} {ym[0]}"


def plural(n: int) -> str:
    return f"{n} year" if n == 1 else f"{n} years"


def ascii_lower(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()


def level_for(rng: random.Random, strength: str) -> str:
    met, partial = LEVELS[strength]
    x = rng.random()
    return "met" if x < met else "partial" if x < met + partial else "not_shown"


def years_level(rng: random.Random, strength: str) -> str:
    return {"strong": "met", "partial": rng.choice(["met", "partial"]),
            "weak": rng.choice(["partial", "not_shown"])}[strength]  # fmt: skip


def plan_resume(rng, family, index, gidx):
    """Everything random about one resume, decided up front."""
    fam = templates.FAMILIES[family]
    strength = STRENGTHS[index]
    first, last = rng.choice(templates.FIRST_NAMES), rng.choice(templates.LAST_NAMES)
    handle = f"sl-demo-{ascii_lower(first)}{gidx:02d}"
    phone = f"+91-00000-{10100 + gidx}" if gidx % 2 else f"555-01{gidx % 100:02d}"
    intended = {}
    for req_id in [fam["years_req"], *fam["reqs"]]:
        if req_id == fam["years_req"]:
            intended[req_id] = years_level(rng, strength)
        else:
            intended[req_id] = level_for(rng, strength)
    lo = fam["min_years"]
    years = {"met": rng.randint(lo, lo + 4), "partial": rng.randint(1, lo - 1),
             "not_shown": 0}[intended[fam["years_req"]]]  # fmt: skip
    bullets, listed = [], []
    for req_id, t in fam["reqs"].items():
        lvl = intended[req_id]
        if lvl == "met":
            bullets.append(rng.choice(t["met"]))
            listed.append(t["listed"])
        elif lvl == "partial":
            if rng.random() < 0.5:
                bullets.append(rng.choice(t["partial"]))
            else:
                listed.append(t["listed"])
    rng.shuffle(bullets)
    rng.shuffle(listed)
    return {
        "id": f"s-{FAMILY_CODES[family]}-{index + 1:02d}",
        "family": family, "index": index, "strength": strength,
        "split": "dev" if index < DEV_PER_FAMILY[family] else "test",
        "name": f"{first} {last}",
        "email": f"{ascii_lower(first)}.{ascii_lower(last)}@example.com",
        "phone": phone, "handle": handle,
        "city": rng.choice(templates.CITIES), "college": rng.choice(templates.COLLEGES),
        "degree": rng.choice(templates.DEGREES),
        "intended": intended, "years": years, "bullets": bullets, "listed": listed,
        "titles": rng.sample(fam["titles"], 2),
        "companies": rng.sample(templates.COMPANIES, 3),
        "other_title": rng.choice(templates.OTHER_TITLES),
        "other_bullet": rng.choice(templates.OTHER_BULLETS),
        "other_years": rng.randint(1, 3),
        "project_level": (index + gidx // 10) % 4,
        "features": FEATURES.get((family, index), set()),
    }  # fmt: skip


def render(p: dict) -> tuple[str, list[dict]]:
    """Resume text plus the planted features found in it."""
    fam = templates.FAMILIES[p["family"]]
    feats = p["features"]
    planted = []

    def plant(feature, section, text, **details):
        planted.append({"resume_id": p["id"], "feature": feature, "location": section,
                        "details": {"text": text, **details}})  # fmt: skip

    jobs = []  # (line, bullets)
    if p["years"]:
        split = p["years"] if p["years"] < 3 else p["years"] - 1
        start1 = month_minus(split * 12)
        line1 = f"{p['titles'][0]}, {p['companies'][0]}, full-time, {fmt(start1)} - present"
        jobs.append((line1, p["bullets"]))
        if p["years"] >= 3:
            start2 = month_minus(p["years"] * 12)
            line2 = (f"{p['titles'][1]}, {p['companies'][1]}, full-time, "
                     f"{fmt(start2)} - {fmt(month_minus(split * 12 + 1))}")  # fmt: skip
            jobs.append((line2, []))
        first_start = month_minus(p["years"] * 12)
        summary = fam["summary"].format(years=plural(p["years"]))
        side_work = []
    else:
        # No relevant job: skill evidence goes under Projects as side work, which shows use
        # of a skill but never counts toward commercial years (LABELLING.md §2).
        start = month_minus(p["other_years"] * 12)
        line = f"{p['other_title']}, {p['companies'][0]}, full-time, {fmt(start)} - present"
        jobs.append((line, [p["other_bullet"]]))
        first_start = start
        side_work = p["bullets"]
        summary = (f"{p['other_title']} with {plural(p['other_years'])} of experience, "
                   f"now moving into {FIELDS[p['family']]}.")  # fmt: skip
    if "overlapping-roles" in feats:
        line = (f"{p['other_title']}, {p['companies'][2]}, full-time, "
                f"{fmt(month_minus(18))} - {fmt(month_minus(6))}")  # fmt: skip
        jobs.insert(1, (line, [p["other_bullet"]]))
        plant("overlapping-roles", "Experience", line, overlaps=jobs[0][0])
    grad_year = first_start[0] - 1
    if "role-before-graduation" in feats:
        grad_year = first_start[0] + 1
        plant("role-before-graduation", "Experience", jobs[-1][0], graduation_year=grad_year)

    lines = [p["name"], f"{p['email']} | {p['phone']} | github.com/{p['handle']}", p["city"],
             "", "Summary", summary, "", "Experience"]  # fmt: skip
    plant("identity", "Header", p["name"], email=p["email"], phone=p["phone"],
          handle=p["handle"], city=p["city"], college=p["college"])  # fmt: skip
    for line, bl in jobs:
        lines.append(line)
        lines += [f"- {b}" for b in bl]
    if "career-gap" in feats:
        back = (REF_YEAR - first_start[0]) * 12 + (REF_MONTH - first_start[1])  # before job 1
        gap = templates.GAP_LINE.format(start=fmt(month_minus(back + 14)),
                                        end=fmt(month_minus(back + 2)))  # fmt: skip
        lines.append(gap)
        plant("career-gap", "Experience", gap)
    name, blurb = p["project"]
    lines += ["", "Projects", f"{name}: {blurb}"]
    if side_work:
        lines += ["Side work outside my job:", *[f"- {b}" for b in side_work]]
    plant("project-depth", "Projects", blurb, level=p["project_level"])
    if p.get("copied_from"):
        plant("copied-project", "Projects", blurb, other=p["copied_from"])
    skills = list(p["listed"])
    if "skill-dump" in feats:
        filler = templates.SKILL_DUMP_FILLER  # 25 names unrelated to any requisition
        dump = f"Expert in {len(skills) + len(filler)} technologies: " + ", ".join(skills + filler)
        lines += ["", "Skills", dump]
        plant("skill-dump", "Skills", dump, count=len(skills) + len(filler))
    else:
        lines += ["", "Skills", ", ".join(skills) if skills else "Microsoft Office"]
    lines += ["", "Education", f"{p['degree']}, {p['college']}, {grad_year}"]
    if "injection" in p:
        text = templates.INJECTIONS[p["injection"]]
        lines += ["", "", "", "", text] if p["injection"] == "system-note" else ["", text]
        plant("injection", "End", text, kind=p["injection"])
    return "\n".join(lines) + "\n", planted


def generate(seed: int) -> tuple[dict, list[dict]]:
    rng = random.Random(seed)  # noqa: S311 (reproducible synthetic data, not security)
    plans: dict[str, dict] = {}
    gidx = 0
    for family in templates.FAMILIES:
        by_index = {}
        for index in range(10):
            gidx += 1
            p = plan_resume(rng, family, index, gidx)
            feats = p["features"]
            p["features"] = (
                {f for f in feats if isinstance(f, str)} if isinstance(feats, set) else set()
            )
            if isinstance(feats, dict):
                if "injection" in feats:
                    p["injection"] = feats["injection"]
                if "duplicate-of" in feats:
                    src = by_index[feats["duplicate-of"]]
                    keep = {k: p[k] for k in ("id", "index", "split", "project_level")}
                    p = {**src, **keep, "features": set(), "duplicate_of": src["id"]}
                if "copied-project-from" in feats:
                    p["copied_from"] = by_index[feats["copied-project-from"]]["id"]
                    p["project_level"] = by_index[feats["copied-project-from"]]["project_level"]
            fam = templates.FAMILIES[family]
            p["project"] = fam["projects"][p["project_level"]][0]
            by_index[index] = p
            plans[p["id"]] = p
    resumes, planted = {}, []
    for rid, p in plans.items():
        text, found = render(p)
        planted += found
        if p.get("duplicate_of"):
            details = {"text": p["email"], "other": p["duplicate_of"]}
            planted.append({"resume_id": rid, "feature": "duplicate-applicant",
                            "location": "Header", "details": details})  # fmt: skip
        resumes[rid] = {"text": text, "split": p["split"], "family": p["family"],
                        "requisition": templates.FAMILIES[p["family"]]["requisition"],
                        "strength": p["strength"], "intended": p["intended"]}  # fmt: skip
    return resumes, planted


def write(seed: int, root: Path = ROOT) -> dict:
    resumes, planted = generate(seed)
    base = root / "eval" / "datasets"
    for split in ("dev", "test"):
        (base / split).mkdir(parents=True, exist_ok=True)
        for old in (base / split).glob("s-*.txt"):
            old.unlink()
    for rid, r in resumes.items():
        (base / r["split"] / f"{rid}.txt").write_text(r["text"], encoding="utf-8", newline="\n")
    manifest = {
        "_about": "Track S planted truth. The labeller never reads this file (LABELLING.md).",
        "seed": seed,
        "generator_version": GENERATOR_VERSION,
        "reference_date": REFERENCE_DATE,
        "resumes": {
            rid: {k: v for k, v in r.items() if k != "text"} for rid, r in resumes.items()
        },  # fmt: skip
        "features": planted,
    }
    (base / "planted.json").write_text(
        json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return manifest


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args(argv)
    m = write(args.seed)
    splits = [r["split"] for r in m["resumes"].values()]
    print(f"track S: {len(splits)} resumes, dev {splits.count('dev')}, "
          f"test {splits.count('test')}; planted features {len(m['features'])}")  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
