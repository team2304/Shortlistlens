"""Repository checks must fail on planted violations and pass on clean files."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKS = ROOT / "scripts" / "checks"


def run_check(script: str, *paths: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(CHECKS / script), *map(str, paths)],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
    )


# Built by concatenation so this test file never contains the words itself.
BAD_WORD = "fr" + "aud"


def test_forbidden_words_fails_on_planted_word(tmp_path):
    prompt = tmp_path / "judge_v1.md"
    prompt.write_text(f"Decide if the candidate committed {BAD_WORD}.\n", encoding="utf-8")
    result = run_check("forbidden_words.py", prompt)
    assert result.returncode == 1
    assert "judge_v1.md:1" in result.stdout


def test_forbidden_words_catches_variants(tmp_path):
    ui = tmp_path / "Card.tsx"
    ui.write_text("<Badge>" + "Fa" + "ke certificate</Badge>\n", encoding="utf-8")
    assert run_check("forbidden_words.py", ui).returncode == 1


def test_forbidden_words_allow_comment(tmp_path):
    f = tmp_path / "x.py"
    f.write_text(f'WORDS = ["{BAD_WORD}"]  # allow-word: list of banned terms\n', encoding="utf-8")
    assert run_check("forbidden_words.py", f).returncode == 0


def test_forbidden_words_passes_clean(tmp_path):
    f = tmp_path / "judge_v1.md"
    f.write_text("Write an item to clarify, phrased as a question.\n", encoding="utf-8")
    assert run_check("forbidden_words.py", f).returncode == 0


def test_identity_check_fails_on_real_email(tmp_path):
    f = tmp_path / "resume.txt"
    f.write_text("Contact: priya.k@" + "gmail.com\n", encoding="utf-8")
    result = run_check("identity_check.py", f)
    assert result.returncode == 1
    assert "email" in result.stdout


def test_identity_check_fails_on_real_looking_phone(tmp_path):
    f = tmp_path / "resume.txt"
    f.write_text("Phone: +91 98" + "765 43210\n", encoding="utf-8")
    assert run_check("identity_check.py", f).returncode == 1


def test_identity_check_passes_fictional(tmp_path):
    f = tmp_path / "resume.txt"
    f.write_text(
        "Contact: cand07@example.com, +91-00000-01234, 555-0142\nRevenue 2023: 1500000\n",
        encoding="utf-8",
    )
    assert run_check("identity_check.py", f).returncode == 0


def test_large_files_fails(tmp_path):
    f = tmp_path / "big.bin"
    f.write_bytes(b"0" * (6 * 1024 * 1024))
    assert run_check("large_files.py", f).returncode == 1


def test_secret_scan_finds_planted_key(tmp_path):
    f = tmp_path / "config.py"
    planted = "wJalrXUtnFEMI/K7MDENG/bPxRfiCY"  # pragma: allowlist secret (AWS docs example)
    f.write_text('AWS_SECRET_ACCESS_KEY = "' + planted + 'EXAMPLEKEY"\n')
    assert run_check("secrets_scan.py", f).returncode == 1


def test_secret_scan_passes_clean(tmp_path):
    f = tmp_path / "config.py"
    f.write_text('OLLAMA_HOST = "http://127.0.0.1:11434"\n')
    assert run_check("secrets_scan.py", f).returncode == 0


# --- real_text_check (ADR-006). Every sample text below is an invented sentence. ---

SAMPLE_ITEM = (
    "The harbour lantern guided seven copper boats across quiet winter water "
    "toward a distant granite lighthouse before morning tides returned"
)
SHARED_RUN = SAMPLE_ITEM.split()[2:14]  # 12 consecutive words


def make_sample(root: Path, text: str = SAMPLE_ITEM) -> Path:
    item = root / "djinni-cv-en" / "sample" / "dev" / "item42.txt"
    item.parent.mkdir(parents=True)
    item.write_text(text + "\n", encoding="utf-8")
    return root


def run_real_text(sample_root: Path, *paths) -> subprocess.CompletedProcess:
    return run_check("real_text_check.py", *paths, "--sample-root", sample_root)


def test_real_text_flags_shared_run_without_printing_it(tmp_path):
    ext = make_sample(tmp_path / "ext")
    notes = tmp_path / "notes.md"
    notes.write_text("# Notes\n\nWe saw " + " ".join(SHARED_RUN) + " today.\n", encoding="utf-8")
    result = run_real_text(ext, notes)
    assert result.returncode == 1
    assert "notes.md:3: shares a 12-word run with djinni-cv-en item item42" in result.stdout
    leaked = [w for w in SHARED_RUN if len(w) >= 5 and w.lower() in result.stdout.lower()]
    assert leaked == []


def test_real_text_matches_across_case_punctuation_and_lines(tmp_path):
    ext = make_sample(tmp_path / "ext")
    upper = [w.upper() for w in SHARED_RUN]
    notes = tmp_path / "notes.md"
    notes.write_text(
        "# Notes\n- " + ", ".join(upper[:6]) + ",\n" + ", ".join(upper[6:]) + ".\n",
        encoding="utf-8",
    )
    result = run_real_text(ext, notes)
    assert result.returncode == 1
    assert "notes.md:2:" in result.stdout


def test_real_text_passes_unrelated_text(tmp_path):
    ext = make_sample(tmp_path / "ext")
    notes = tmp_path / "notes.md"
    notes.write_text("A recruiter reads the requisition and asks one question.\n", encoding="utf-8")
    assert run_real_text(ext, notes).returncode == 0


def test_real_text_fails_on_external_path(tmp_path):
    empty = tmp_path / "ext"
    empty.mkdir()
    forward = "data/external/djinni-cv-en/sample/dev/a.txt"
    backslash = forward.replace("/", "\\")
    result = run_real_text(empty, forward, backslash)
    assert result.returncode == 1
    assert result.stdout.count("under data/external/ (real data is never committed)") == 2


def test_real_text_skip_message_when_no_sample(tmp_path):
    empty = tmp_path / "ext"
    empty.mkdir()
    notes = tmp_path / "notes.md"
    notes.write_text("Plain text.\n", encoding="utf-8")
    result = run_real_text(empty, notes)
    assert result.returncode == 0
    assert "real_text_check: no local sample, window check skipped" in result.stdout


def test_real_text_ignores_binary_and_short_items(tmp_path):
    ext = make_sample(tmp_path / "ext", text="five words only right here")
    blob = tmp_path / "blob.bin"
    blob.write_bytes(bytes(range(256)))
    result = run_real_text(ext, blob)
    assert result.returncode == 0
    assert "Traceback" not in result.stdout + result.stderr


def test_identity_check_skips_external_by_default(tmp_path):
    planted = "Contact: priya.k@" + "gmail.com\n"
    external = tmp_path / "data" / "external" / "x" / "sample" / "dev" / "a.txt"
    external.parent.mkdir(parents=True)
    external.write_text(planted, encoding="utf-8")
    assert run_check("identity_check.py", "--root", tmp_path).returncode == 0
    synthetic = tmp_path / "data" / "synthetic" / "a.txt"
    synthetic.parent.mkdir(parents=True)
    synthetic.write_text(planted, encoding="utf-8")
    assert run_check("identity_check.py", "--root", tmp_path).returncode == 1


def test_identity_check_scans_folders_named_external_outside_data(tmp_path):
    fixture = tmp_path / "tests" / "fixtures" / "external" / "a.txt"
    fixture.parent.mkdir(parents=True)
    fixture.write_text("Contact: priya.k@" + "gmail.com\n", encoding="utf-8")
    assert run_check("identity_check.py", "--root", tmp_path).returncode == 1


def test_identity_check_hides_matched_value(tmp_path):
    address = "priya.k@" + "gmail.com"
    f = tmp_path / "resume.txt"
    f.write_text(f"Contact: {address}\n", encoding="utf-8")
    result = run_check("identity_check.py", f)
    assert ":1:" in result.stdout
    assert address not in result.stdout


def test_gitignore_covers_sensitive_files():
    def ignored(path: str) -> int:
        return subprocess.run(
            ["git", "check-ignore", "-q", "--no-index", path], cwd=ROOT, check=False
        ).returncode

    for path in [
        "data/external/x/sample/dev/a.txt",
        "stray.parquet",
        "resume.pdf",
        "app.db-wal",
        ".env" + "rc",
    ]:
        assert ignored(path) == 0, path
    assert ignored("data/synthetic/cv_001.pdf") == 1
