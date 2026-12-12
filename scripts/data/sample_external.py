"""Sample an approved dataset into rendered texts (ADR-006). Prints counts and ids, never text.

Usage:
  uv run python -I scripts/data/sample_external.py <id> --schema
  uv run python -I scripts/data/sample_external.py djinni-cv-en --split smoke --seed 20261211

Splits:
  smoke  5 profiles for the walking skeleton (ADR-007): never labelled, never in eval.
         Their ids are reserved: the Phase 1 sampler must exclude every id in
         eval/datasets/real/<id>.smoke.json, so smoke and the 60 eval profiles are disjoint.
  dev, test  djinni-cv-en only, Phase 1 (EVAL_FAMILIES): 60 profiles, 40 dev and 20 test, in
         3 role families of 14 primary-keyword profiles plus 6 hard negatives. Profiles that
         mention protected attributes are kept as a tagged group (ADR-008); name and contact
         matches stay excluded. `--split dev` records the draw in
         eval/datasets/real/djinni-cv-en.sample.json and renders dev texts by family;
         `--split test` renders test texts only if the draw matches that record.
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


# Phase 1 eval sample (Talent Head plan, 2026-12-12). Per family: 14 primary-keyword profiles
# (protected-word profiles among them, tagged) and 6 hard negatives from neighbouring keywords.
EVAL_FAMILIES = {
    "python-backend": {"primary": "Python", "dev": 10, "test": 4,
                       "protected": {"dev": 2, "test": 0},
                       "neighbours": ["Data Science", "Node.js"]},
    "js-frontend": {"primary": "JavaScript", "dev": 9, "test": 5,
                    "protected": {"dev": 1, "test": 1}, "neighbours": ["Node.js", "Design"]},
    "qa": {"primary": "QA", "dev": 9, "test": 5,
           "protected": {"dev": 1, "test": 1}, "neighbours": ["QA Automation", "Support"]},
}  # fmt: skip
NEIGHBOUR_PICKS = {"dev": 2, "test": 1}
TEST_SHARE = (7, 20)  # an id lands in test if its seeded hash mod 20 is below 7


def split_of(seed: int, item_id: str) -> str:
    """Fixed per id and seed, before any draw, so an exclusion never moves another item."""
    share, base = TEST_SHARE
    return "test" if int(order_key(seed, "split", item_id), 16) % base < share else "dev"


def draw_eval(
    rows: list[dict], seed: int, reserved: set | frozenset = frozenset(),
    excluded: set | frozenset = frozenset(),
) -> list[dict]:  # fmt: skip
    """The 60-profile dev/test draw. Raises ValueError if any pool is too small."""
    pools: dict[tuple[str, bool, str], list[str]] = {}
    for r in rows:
        item_id = str(r["id"])
        if item_id in reserved or item_id in excluded or (r.get("CV_lang") or "en") != "en":
            continue
        reason = exclusion(render(r))
        if reason not in (None, "protected"):
            continue
        key = (r.get("Primary Keyword") or "(none)", reason == "protected", split_of(seed, item_id))
        pools.setdefault(key, []).append(item_id)
    for ids in pools.values():
        ids.sort(key=lambda i: order_key(seed, "pick", i))

    taken: set[str] = set()
    items: list[dict] = []

    def take(keyword, protected, split, n, family, group):
        pool = [i for i in pools.get((keyword, protected, split), []) if i not in taken]
        if len(pool) < n:
            kind = "protected-word " if protected else ""
            raise ValueError(f"pool {keyword!r} ({kind}{split}) has {len(pool)}, needs {n}")
        for item_id in pool[:n]:
            taken.add(item_id)
            items.append({"id": item_id, "split": split, "family": family, "group": group,
                          "tagged_protected": protected})  # fmt: skip

    for family, plan in EVAL_FAMILIES.items():
        for split in ("dev", "test"):
            tagged = plan["protected"][split]
            take(plan["primary"], True, split, tagged, family, "primary")
            take(plan["primary"], False, split, plan[split] - tagged, family, "primary")
            for keyword in plan["neighbours"]:
                take(keyword, False, split, NEIGHBOUR_PICKS[split], family, "neighbour")
    return items


def _ids_in(path: Path, key: str) -> set[str]:
    if not path.exists():
        return set()
    data = json.loads(path.read_text(encoding="utf-8"))
    entries = data.get(key, []) if isinstance(data, dict) else data
    return {e["id"] if isinstance(e, dict) else str(e) for e in entries}


def run_eval(split: str, seed: int, root: Path = ROOT, rows: list[dict] | None = None) -> dict:
    """Render one split of the eval sample. dev records the draw; test must match it."""
    dataset = "djinni-cv-en"
    pin = PINS[dataset]
    real = root / "eval" / "datasets" / "real"
    reserved = _ids_in(real / f"{dataset}.smoke.json", "ids")
    excluded = _ids_in(real / f"{dataset}.exclusions.json", "exclusions")
    rows = rows if rows is not None else load_rows(dataset)
    items = draw_eval(rows, seed, reserved=reserved, excluded=excluded)
    dest = real / f"{dataset}.sample.json"
    if split == "test":
        if not dest.exists():
            raise ValueError("no recorded draw: run the dev split first")
        recorded = json.loads(dest.read_text(encoding="utf-8"))
        if [(i["id"], i["split"]) for i in recorded["items"]] != [
            (i["id"], i["split"]) for i in items
        ]:
            raise ValueError("this draw differs from the recorded sample; splits are fixed")
    by_id = {str(r["id"]): r for r in rows}
    out = root / "data" / "external" / dataset / "sample" / split
    for old in out.rglob("*.txt") if out.exists() else []:
        old.unlink()
    lengths = []
    for item in items:
        if item["split"] != split:
            continue
        text = render(by_id[item["id"]])
        lengths.append(len(text))
        (out / item["family"]).mkdir(parents=True, exist_ok=True)
        (out / item["family"] / f"{_safe_id(item['id'])}.txt").write_text(
            text, encoding="utf-8", newline="\n"
        )
    manifest = {
        "dataset": dataset,
        "pin": f"{dataset}@{pin.revision[:12]}",
        "seed": seed,
        "filter_version": FILTER_VERSION,
        "renderer_version": RENDERER_VERSION,
        "plan": EVAL_FAMILIES,
        "reserved_smoke_ids": len(reserved),
        "excluded_ids": len(excluded),
        "counts": {s: sum(i["split"] == s for i in items) for s in ("dev", "test")}
        | {
            f"tagged_protected_{s}": sum(i["split"] == s and i["tagged_protected"] for i in items)
            for s in ("dev", "test")
        },  # fmt: skip
        "items": items,
    }
    if split == "dev":
        manifest["dev_rendered_chars"] = (
            {"min": min(lengths), "median": statistics.median(lengths), "max": max(lengths)}
            if lengths
            else {}
        )
        real.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    return manifest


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
            (fam_dir / f"{_safe_id(str(row['id']))}.txt").write_text(
                text, encoding="utf-8", newline="\n"
            )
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
    dest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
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
        (out_dir / f"{row['id']}.txt").write_text(text, encoding="utf-8", newline="\n")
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
    dest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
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
    if args.split in ("dev", "test"):
        if args.dataset != "djinni-cv-en":
            print("refused: dev and test splits exist only for djinni-cv-en")
            return 2
        try:
            m = run_eval(args.split, args.seed)
        except ValueError as err:
            print(f"refused: {err}")
            return 2
        print(f"split {args.split}: dev {m['counts']['dev']}, test {m['counts']['test']}; "
              f"tagged protected dev {m['counts']['tagged_protected_dev']}, "
              f"test {m['counts']['tagged_protected_test']}; reserved smoke "
              f"{m['reserved_smoke_ids']}, excluded {m['excluded_ids']}")  # fmt: skip
        if args.split == "dev":
            print(f"dev rendered chars: {m['dev_rendered_chars']}")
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
