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
