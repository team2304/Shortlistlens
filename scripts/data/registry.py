"""Pinned approved datasets (docs/DATASETS.md is the register; tests keep the two in step).

Revisions and SHA-256 values are public pins, not secrets (hence the allowlist pragmas).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Pin:
    id: str
    repo: str
    revision: str
    file: str
    size: int
    sha256: str

    @property
    def url(self) -> str:
        return f"https://huggingface.co/datasets/{self.repo}/resolve/{self.revision}/{self.file}"


PINS = {
    "djinni-cv-en": Pin(
        id="djinni-cv-en",
        repo="lang-uk/recruitment-dataset-candidate-profiles-english",
        revision="86255174c6c378a2b52cd7e81d79002c64d899a6",  # pragma: allowlist secret
        file="data/train-00000-of-00001.parquet",
        size=237_415_736,
        sha256="a7b1378e0b231507c377659bf2c80fa4ba60c4e31e1107b13425d103879ecc3b",  # pragma: allowlist secret  # noqa: E501
    ),
    "djinni-jd-en": Pin(
        id="djinni-jd-en",
        repo="lang-uk/recruitment-dataset-job-descriptions-english",
        revision="b56a6054c10f1266a141e37c8df66c79ff2863af",  # pragma: allowlist secret
        file="data/train-00000-of-00001.parquet",
        size=145_859_589,
        sha256="71dddaf0d9660f34ddf946953b67f54f1e7d60e22dcf9a4b8139b6378b18aab9",  # pragma: allowlist secret  # noqa: E501
    ),
}
