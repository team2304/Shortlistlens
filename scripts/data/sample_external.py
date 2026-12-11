"""Sample an approved dataset into rendered texts (ADR-006). Prints counts and ids, never text.

Usage:
  uv run python -I scripts/data/sample_external.py <id> --schema
  uv run python -I scripts/data/sample_external.py djinni-cv-en --split smoke --seed 20261211

Splits:
  smoke  5 profiles for the walking skeleton (ADR-007): never labelled, never in eval.
         Their ids are reserved: the Phase 1 sampler must exclude every id in
         eval/datasets/real/<id>.smoke.json, so smoke and the 60 eval profiles are disjoint.
  dev, test  Phase 1 (not built yet).
  ads    djinni-jd-en only: 5 job ads per role family, for the Talent Head to read and rewrite
         as our own requisitions (eval/requisitions/). The company name is masked as [COMPANY];
         ads with contact details, URLs, handles or recruiter names are skipped.

Test-split rules (hard rule 9), in force before the first run:
  - The test split is rendered only for a Talent Head labelling session or a run-eval run
    the Talent Head approved; the sampler refuses `--split test` without
    `--talent-head-approved`.
  - Nothing here prints, logs or records profile text: ids, counts and lengths only.
  - Splits are fixed once drawn; never move an id between splits.
"""

import argparse
import hashlib
import json
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_external import ROOT, raw_path, sha256_of  # noqa: E402
from registry import PINS  # noqa: E402

FILTER_VERSION = 1
RENDERER_VERSION = 1
MIN_CHARS, MAX_CHARS = 300, 6000
SMOKE = {"Python": 3, "other": 2}

_CONTACT = re.compile(
    r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"  # email
    r"|(?i:https?://|www\.)\S+|\b(?:[a-z0-9-]+\.)+(?:com|org|net|io|ua|dev|me)\b"  # url
    r"|(?<![\w.])@[A-Za-z0-9_]{2,}"  # handle
    r"|(?:\+?\d[\d\s().-]{8,}\d)"  # phone-like run (years are filtered out below)
    r"|\b(?:telegram|skype|whatsapp|viber|linkedin|github)\b",
    re.IGNORECASE,
)
_DIGIT_RUN = re.compile(r"[\d\s().+-]+")
_NAME = re.compile(
    r"\bmy name is\b|\bname\s*:|\bI(?:'m| am) [A-Z][a-z]+[,.]"
    r"|\b(?:regards|sincerely),?\s*\n?\s*[A-Z][a-z]+",
    re.IGNORECASE,
)
_PROTECTED = re.compile(
    r"\b(?:he|she|his|her|him|hers|male|female|woman|women|man|men|girl|boy|mother|father|"
    r"wife|husband|son|daughter|maternity|paternity|pregnan\w*|married|divorced|kids|"
    r"children|child|religio\w*|christian|muslim|jewish|catholic|church|military|army|"
    r"mobili[sz]\w*|veteran|armed forces|conscript\w*|disabilit\w*|disabled|citizenship|"
    r"nationality|born in|years old)\b"
    r"|\bage\s*:?\s*\d{2}\b",
    re.IGNORECASE,
)


def render(row: dict) -> str:
    """Rendered fields only (docs/DATASETS.md); English level, Looking For, keyword excluded."""
    parts = [f"Position: {(row.get('Position') or '').strip()}"]
    years = row.get("Experience Years")
    if years is not None:
        parts.append(f"Experience: {years:g} years (self-reported)")
    for title, key in (("Highlights", "Highlights"), ("CV", "CV"), ("More info", "Moreinfo")):
        value = (row.get(key) or "").strip()
        if value:
            parts += ["", title, value]
    return "\n".join(parts) + "\n"


def exclusion(text: str) -> str | None:
    """Reason code if a rendered profile must be skipped, else None."""
    if not (MIN_CHARS <= len(text) <= MAX_CHARS):
        return "length"
    for m in _CONTACT.finditer(text):
        found = m.group(0)
        if not _DIGIT_RUN.fullmatch(found) or _phone_like(found):  # digit runs: phones only
            return "contact"
    if _NAME.search(text):
        return "name"
    if _PROTECTED.search(text):
        return "protected"
    return None


def _phone_like(s: str) -> bool:
    digits = re.sub(r"\D", "", s)
    years = re.fullmatch(r"\(?(?:19|20)\d\d\)?(?:\s*[-–]\s*\(?(?:19|20)\d\d\)?)*", s.strip())
    return len(digits) >= 9 and not years


def order_key(seed: int, split: str, item_id: str) -> str:
    return hashlib.blake2b(f"{seed}:{split}:{item_id}".encode(), digest_size=16).hexdigest()


def draw_smoke(rows: list[dict], seed: int) -> tuple[list[dict], Counter, Counter]:
    reasons: Counter = Counter()
    keywords: Counter = Counter()
    eligible = []
    for row in rows:
        keywords[row.get("Primary Keyword") or "(none)"] += 1
        if (row.get("CV_lang") or "en") != "en":
            reasons["language"] += 1
            continue
        reason = exclusion(render(row))
        if reason:
            reasons[reason] += 1
        else:
            eligible.append(row)
    reasons["eligible"] = len(eligible)
    eligible.sort(key=lambda r: order_key(seed, "smoke", str(r["id"])))
    chosen, need = [], dict(SMOKE)
    for row in eligible:
        group = "Python" if row.get("Primary Keyword") == "Python" else "other"
        if need[group]:
            need[group] -= 1
            chosen.append(row)
        if not any(need.values()):
            break
    return chosen, reasons, keywords


AD_FAMILIES = {"python-backend": "Python", "js-frontend": "JavaScript", "qa": "QA"}
ADS_PER_FAMILY = 5
AD_RENDERER_VERSION = 1


def render_ad(row: dict) -> str:
    """Position, experience band and description; company name masked, other fields dropped."""
    text = (row.get("Long Description") or "").strip()
    company = (row.get("Company Name") or "").strip()
    if len(company) >= 3:
        text = re.sub(re.escape(company), "[COMPANY]", text, flags=re.IGNORECASE)
    parts = [f"Position: {(row.get('Position') or '').strip()}"]
    if row.get("Exp Years"):
        parts.append(f"Experience: {row['Exp Years']}")
    return "\n".join(parts + ["", text]) + "\n"


def ad_exclusion(text: str) -> str | None:
    """Like exclusion(), minus the protected-word filter: ads describe roles, not people."""
    if not (MIN_CHARS <= len(text) <= MAX_CHARS):
        return "length"
    for m in _CONTACT.finditer(text):
        found = m.group(0)
        if not _DIGIT_RUN.fullmatch(found) or _phone_like(found):
            return "contact"
    if _NAME.search(text):
        return "name"
    return None


def draw_ads(rows: list[dict], seed: int) -> tuple[dict[str, list[dict]], Counter, Counter]:
    reasons: Counter = Counter()
    keywords: Counter = Counter()
    by_keyword = {kw: fam for fam, kw in AD_FAMILIES.items()}
    eligible: dict[str, list[dict]] = {fam: [] for fam in AD_FAMILIES}
    for row in rows:
        kw = row.get("Primary Keyword") or "(none)"
        keywords[kw] += 1
        if kw not in by_keyword:
            continue
        if (row.get("Long Description_lang") or "en") != "en":
            reasons["language"] += 1
            continue
        reason = ad_exclusion(render_ad(row))
        if reason:
            reasons[reason] += 1
        else:
            eligible[by_keyword[kw]].append(row)
    reasons["eligible"] = sum(len(v) for v in eligible.values())
    chosen = {}
    for fam, pool in eligible.items():
        pool.sort(key=lambda r: order_key(seed, f"ads-{fam}", str(r["id"])))
        chosen[fam] = pool[:ADS_PER_FAMILY]
    return chosen, reasons, keywords


def _safe_id(item_id: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", item_id):
        raise ValueError(f"unsafe id for a file name: {len(item_id)} chars")
    return item_id


def run_ads(seed: int, root: Path = ROOT, rows: list[dict] | None = None) -> dict:
    dataset = "djinni-jd-en"
    pin = PINS[dataset]
    if rows is None:
        cols = ["id", "Position", "Long Description", "Company Name", "Exp Years",
                "Primary Keyword", "Long Description_lang"]  # fmt: skip
        rows = load_rows(dataset, cols)
    chosen, reasons, keywords = draw_ads(rows, seed)
    out_dir = root / "data" / "external" / dataset / "sample" / "ads"
    lengths, bands = [], Counter()
    for fam, picked in chosen.items():
        fam_dir = out_dir / fam
        fam_dir.mkdir(parents=True, exist_ok=True)
        for old in fam_dir.glob("*.txt"):
            old.unlink()
        for row in picked:
            text = render_ad(row)
            lengths.append(len(text))
            bands[row.get("Exp Years") or "(none)"] += 1
            (fam_dir / f"{_safe_id(str(row['id']))}.txt").write_text(text, encoding="utf-8")
    manifest = {
        "dataset": dataset,
        "pin": f"{dataset}@{pin.revision[:12]}",
        "split": "ads",
        "seed": seed,
        "filter_version": FILTER_VERSION,
        "renderer_version": AD_RENDERER_VERSION,
        "families": AD_FAMILIES,
        "ids": {fam: [str(r["id"]) for r in picked] for fam, picked in chosen.items()},
        "counts": {"rows": len(rows), **dict(sorted(reasons.items()))},
        "chosen_experience_bands": dict(sorted(bands.items())),
        "primary_keyword_counts": dict(keywords.most_common()),
        "rendered_chars": {
            "min": min(lengths),
            "median": statistics.median(lengths),
            "max": max(lengths),
        }
        if lengths
        else {},  # fmt: skip
    }
    dest = root / "eval" / "datasets" / "real" / f"{dataset}.ads.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def load_rows(dataset: str, cols: list[str] | None = None) -> list[dict]:
    import pyarrow.parquet as pq

    pin = PINS[dataset]
    path = raw_path(pin)
    if sha256_of(path) != pin.sha256:
        raise SystemExit("raw file does not match the pinned SHA-256; re-fetch")
    cols = cols or ["id", "Position", "Highlights", "CV", "Moreinfo", "Primary Keyword",
                    "Experience Years", "CV_lang"]  # fmt: skip
    return pq.read_table(path, columns=cols).to_pylist()


def show_schema(dataset: str) -> int:
    import pyarrow.parquet as pq

    pin = PINS[dataset]
    path = raw_path(pin)
    if sha256_of(path) != pin.sha256:
        print("raw file does not match the pinned SHA-256; re-fetch")
        return 1
    print(f"rows: {pq.read_metadata(path).num_rows}")
    for field in pq.read_schema(path):
        print(f"column: {field.name} ({field.type})")
    return 0


def run_smoke(dataset: str, seed: int, root: Path = ROOT, rows: list[dict] | None = None) -> dict:
    pin = PINS[dataset]
    rows = rows if rows is not None else load_rows(dataset)
    chosen, reasons, keywords = draw_smoke(rows, seed)
    out_dir = root / "data" / "external" / dataset / "sample" / "smoke"
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.txt"):
        old.unlink()
    lengths = []
    for row in chosen:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(row["id"])):
            raise ValueError(f"unsafe id for a file name: {len(str(row['id']))} chars")
        text = render(row)
        lengths.append(len(text))
        (out_dir / f"{row['id']}.txt").write_text(text, encoding="utf-8")
    manifest = {
        "dataset": dataset,
        # Full revision and SHA-256 live in registry.py (secret scanners flag long hex here).
        "pin": f"{dataset}@{pin.revision[:12]}",
        "split": "smoke",
        "seed": seed,
        "filter_version": FILTER_VERSION,
        "renderer_version": RENDERER_VERSION,
        "reserved_from_eval": True,
        "ids": [str(r["id"]) for r in chosen],
        "groups": {"Python": SMOKE["Python"], "other": SMOKE["other"]},
        "counts": {"rows": len(rows), **dict(sorted(reasons.items()))},
        "primary_keyword_counts": dict(keywords.most_common()),
        "rendered_chars": {
            "min": min(lengths),
            "median": statistics.median(lengths),
            "max": max(lengths),
        }
        if lengths
        else {},  # fmt: skip
    }
    dest = root / "eval" / "datasets" / "real" / f"{dataset}.smoke.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dataset", choices=sorted(PINS))
    parser.add_argument("--schema", action="store_true")
    parser.add_argument("--split", choices=["smoke", "dev", "test", "ads"])
    parser.add_argument("--seed", type=int, default=20261211)
    parser.add_argument("--talent-head-approved", action="store_true")
    args = parser.parse_args(argv)
    if args.schema:
        return show_schema(args.dataset)
    if args.split == "test" and not args.talent_head_approved:
        print("refused: the test split is rendered only for a Talent Head labelling session or "
              "an approved run-eval run (--talent-head-approved)")  # fmt: skip
        return 2
    if args.split == "ads":
        if args.dataset != "djinni-jd-en":
            print("refused: the ads split exists only for djinni-jd-en")
            return 2
        m = run_ads(args.seed)
        print(
            f"rows {m['counts']['rows']}; eligible in families {m['counts']['eligible']}; "
            + ", ".join(f"{k} {v}" for k, v in m["counts"].items() if k not in {"rows", "eligible"})
        )
        for fam, ids in m["ids"].items():
            print(f"{fam}: {len(ids)} ads: {', '.join(ids)}")
        print(f"experience bands: {m['chosen_experience_bands']}")
        print(f"rendered chars: {m['rendered_chars']}")
        return 0
    if args.split != "smoke" or args.dataset != "djinni-cv-en":
        print("not built yet: only the djinni-cv-en smoke split exists (dev/test: Phase 1)")
        return 2
    m = run_smoke(args.dataset, args.seed)
    print(
        f"rows {m['counts']['rows']}; eligible {m['counts']['eligible']}; excluded "
        + ", ".join(f"{k} {v}" for k, v in m["counts"].items() if k not in {"rows", "eligible"})
    )
    print(f"smoke ids: {', '.join(m['ids'])}")
    print(f"rendered chars: {m['rendered_chars']}")
    print(f"distinct primary keywords: {len(m['primary_keyword_counts'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
