"""Tests verifying release metadata, changelog consistency, and workflow files."""

from __future__ import annotations

import re
from pathlib import Path

from md2site import __version__

ROOT = Path(__file__).resolve().parents[1]


def test_version_is_pep440_release() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__), f"Unexpected version: {__version__!r}"


def test_changelog_has_current_version_section() -> None:
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"## [{__version__}]" in changelog


def test_readme_has_no_prompt11_todo() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "TODO(11)" not in readme


def test_workflows_and_third_party_licenses_present() -> None:
    for rel in (
        ".github/workflows/ci.yml",
        ".github/workflows/release.yml",
        ".github/workflows/pages.yml",
        "THIRD_PARTY_LICENSES.md",
    ):
        path = ROOT / rel
        assert path.is_file(), f"Missing {rel}"
        assert path.read_text(encoding="utf-8").strip()
