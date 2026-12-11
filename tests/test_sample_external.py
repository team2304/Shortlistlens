"""sample_external.py on synthetic rows only: filters, rendering, smoke draw, test-split gate."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "data"))
spec = importlib.util.spec_from_file_location("sampler", ROOT / "scripts/data/sample_external.py")
sampler = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sampler)

BODY = "Built REST APIs in Django and FastAPI for a logistics platform. " * 6


def row(i, keyword="Python", cv=BODY, **kw):
    base = {"id": f"id{i:03d}", "Position": "Python Developer", "Highlights": "Shipped APIs",
            "CV": cv, "Moreinfo": "", "Primary Keyword": keyword, "Experience Years": 4.0,
            "CV_lang": "en", "English Level": "upper", "Looking For": "remote, 5000"}  # fmt: skip
    return base | kw


def test_render_keeps_approved_fields_and_drops_the_rest():
    text = sampler.render(row(1))
    assert text.startswith("Position: Python Developer\nExperience: 4 years (self-reported)")
    assert "Highlights\nShipped APIs" in text and "CV\n" + BODY.strip() in text
    assert "upper" not in text and "5000" not in text and "Python\n" not in text.split("CV")[0][-8:]


@pytest.mark.parametrize(
    ("cv", "reason"),
    [
        ("short", "length"),
        (BODY + " Write to dev@example.com", "contact"),
        (BODY + " Call +91-00000-12345", "contact"),
        (BODY + " see github.com/someone", "contact"),
        (BODY + " Telegram me", "contact"),
        (BODY + " My name is Somebody.", "name"),
        (BODY + " I'm Somebody, a dev", "name"),
        (BODY + " She led the team", "protected"),
        (BODY + " Married, two kids", "protected"),
        (BODY + " Served in the army", "protected"),
        (BODY + " Age: 31", "protected"),
        (BODY + " Worked 2019 - 2022 and 2015-2018 on (2020) data", None),
        (BODY, None),
    ],
)
def test_exclusion_reasons(cv, reason):
    assert sampler.exclusion(sampler.render(row(1, cv=cv))) == reason


def test_smoke_draw_is_deterministic_and_grouped():
    rows = [row(i, keyword="Python" if i % 2 else "Java") for i in range(40)]
    rows.append(row(99, cv=BODY + " she"))
    a, reasons, keywords = sampler.draw_smoke(rows, seed=7)
    b, _, _ = sampler.draw_smoke(list(reversed(rows)), seed=7)
    assert [r["id"] for r in a] == [r["id"] for r in b]
    assert sum(r["Primary Keyword"] == "Python" for r in a) == 3 and len(a) == 5
    assert reasons["protected"] == 1 and reasons["eligible"] == 40
    assert keywords["Python"] == 21
    c, _, _ = sampler.draw_smoke(rows, seed=8)
    assert [r["id"] for r in a] != [r["id"] for r in c]


def test_run_smoke_writes_texts_locally_and_only_ids_to_the_manifest(tmp_path):
    rows = [row(i) for i in range(10)] + [row(50 + i, keyword="Go") for i in range(5)]
    m = sampler.run_smoke("djinni-cv-en", 7, root=tmp_path, rows=rows)
    files = sorted((tmp_path / "data/external/djinni-cv-en/sample/smoke").glob("*.txt"))
    assert [f.stem for f in files] == sorted(m["ids"]) and len(files) == 5
    manifest = (tmp_path / "eval/datasets/real/djinni-cv-en.smoke.json").read_text()
    assert "Django" not in manifest and "Python Developer" not in manifest
    assert json.loads(manifest)["reserved_from_eval"] is True
    assert (
        json.loads(manifest)["pin"] == "djinni-cv-en@" + sampler.PINS["djinni-cv-en"].revision[:12]
    )


def test_committed_smoke_manifest_matches_the_pin():
    path = ROOT / "eval/datasets/real/djinni-cv-en.smoke.json"
    m = json.loads(path.read_text(encoding="utf-8"))
    assert m["pin"] == "djinni-cv-en@" + sampler.PINS["djinni-cv-en"].revision[:12]
    assert len(m["ids"]) == 5 and len(set(m["ids"])) == 5 and m["reserved_from_eval"]


def test_test_split_is_refused_without_talent_head_approval(capsys):
    assert sampler.main(["djinni-cv-en", "--split", "test"]) == 2
    assert "refused" in capsys.readouterr().out


def test_dev_split_is_not_built_yet(capsys):
    assert sampler.main(["djinni-cv-en", "--split", "dev"]) == 2
    assert "not built yet" in capsys.readouterr().out


# --- djinni-jd-en ads (Phase 1 task 2) --------------------------------------------------------

AD_BODY = "We build a logistics platform. You will design REST APIs in Django and FastAPI. " * 5


def ad(i, keyword="Python", text=AD_BODY, company="Acmeforge", **kw):
    base = {"id": f"ad{i:03d}", "Position": "Middle Python Engineer", "Long Description": text,
            "Company Name": company, "Exp Years": "3y", "Primary Keyword": keyword,
            "English Level": "upper", "Published": "2023-01-01",
            "Long Description_lang": "en"}  # fmt: skip
    return base | kw


def test_render_ad_keeps_role_fields_and_masks_the_company():
    text = sampler.render_ad(ad(1, text=AD_BODY + " Join ACMEFORGE today."))
    assert text.startswith("Position: Middle Python Engineer\nExperience: 3y\n")
    assert "acmeforge" not in text.lower() and "[COMPANY]" in text
    assert "upper" not in text and "2023-01-01" not in text


def test_render_ad_leaves_short_company_names_alone():
    assert "[COMPANY]" not in sampler.render_ad(ad(1, company="AI"))


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("short", "length"),
        (AD_BODY + " Send your CV to jobs@example.com", "contact"),
        (AD_BODY + " Apply at https://example.com/apply", "contact"),
        (AD_BODY + " Questions? Telegram the recruiter", "contact"),
        (AD_BODY + " My name is Somebody, the recruiter.", "name"),
        (AD_BODY + " Regards,\nSomebody", "name"),
        (AD_BODY + " She will onboard you", None),  # ads describe roles, not people
        (AD_BODY, None),
    ],
)
def test_ad_exclusion_reasons(text, reason):
    assert sampler.ad_exclusion(sampler.render_ad(ad(1, text=text))) == reason


def test_ad_draw_takes_five_per_family_deterministically():
    rows = [ad(i, keyword=k) for i, k in enumerate(["Python", "JavaScript", "QA", "Java"] * 10)]
    rows.append(ad(900, text=AD_BODY + " jobs@example.com"))
    a, reasons, _ = sampler.draw_ads(rows, seed=7)
    b, _, _ = sampler.draw_ads(list(reversed(rows)), seed=7)
    assert {f: [r["id"] for r in rs] for f, rs in a.items()} == {
        f: [r["id"] for r in rs] for f, rs in b.items()
    }
    assert set(a) == set(sampler.AD_FAMILIES) and all(len(rs) == 5 for rs in a.values())
    assert all(r["Primary Keyword"] == sampler.AD_FAMILIES[f] for f, rs in a.items() for r in rs)
    assert reasons["contact"] == 1


def test_run_ads_writes_texts_locally_and_only_ids_to_the_manifest(tmp_path):
    rows = [ad(i, keyword=k) for i, k in enumerate(["Python", "JavaScript", "QA"] * 6)]
    m = sampler.run_ads(7, root=tmp_path, rows=rows)
    base = tmp_path / "data/external/djinni-jd-en/sample/ads"
    files = sorted(p.relative_to(base).as_posix() for p in base.rglob("*.txt"))
    assert len(files) == 15
    assert files == sorted(f"{f}/{i}.txt" for f, ids in m["ids"].items() for i in ids)
    manifest = (tmp_path / "eval/datasets/real/djinni-jd-en.ads.json").read_text()
    assert "Django" not in manifest and "Acmeforge" not in manifest and "Middle" not in manifest
    pin = sampler.PINS["djinni-jd-en"]
    assert json.loads(manifest)["pin"] == "djinni-jd-en@" + pin.revision[:12]


def test_ads_split_only_exists_for_job_ads(capsys):
    assert sampler.main(["djinni-cv-en", "--split", "ads"]) == 2
    assert "ads" in capsys.readouterr().out
