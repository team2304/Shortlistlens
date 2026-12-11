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
