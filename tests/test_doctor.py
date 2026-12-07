"""Tests for read-only ``md2site doctor``, foreign-syntax registry, and recommendations."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from md2site.build import run_pipeline
from md2site.cli import main
from md2site.config import Config, IgnoreRuleConfig, load_config
from md2site.doctor import (
    ForeignSyntaxDetector,
    format_doctor_report,
    register_foreign_detector,
    run_doctor,
)
from tests.test_patches_and_fix import _validate_against_schema

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SCHEMA_PATH = _REPO_ROOT / "docs" / "schema" / "doctor-output.schema.json"
_FIXTURES_DIR = _REPO_ROOT / "tests" / "fixtures"

_V04_FIXTURES = (
    "attr_lists",
    "frontmatter",
    "jekyll_like",
    "link_edge_cases",
    "mdbook_like",
    "mdx_like",
    "mkdocs_nav",
    "obsidian_vault",
)


def _load_doctor_schema() -> dict[str, object]:
    return json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))


@pytest.mark.parametrize("fixture_name", _V04_FIXTURES)
def test_doctor_validates_schema_and_read_only_on_v04_fixtures(
    fixture_name: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    src = _FIXTURES_DIR / fixture_name / "docs"
    work = tmp_path / fixture_name
    shutil.copytree(src, work)

    rc = main(["doctor", str(work), "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    _validate_against_schema(payload, _load_doctor_schema())
    assert payload["version"] == 1
    assert not (work / "_site").exists(), "doctor must remain strictly read-only"

    # Re-run human output to verify clean formatting and exact resolved count
    rc_hum = main(["doctor", str(work)])
    assert rc_hum == 0
    hum = capsys.readouterr().out
    resolved = payload["summary"]["warnings_resolved"]
    assert f"Expected to resolve {resolved} warning(s)" in hum


def test_doctor_recommendations_and_real_recheck_accuracy(tmp_path: Path) -> None:
    repo = tmp_path / "proj"
    docs = repo / "docs"
    (docs / "plugins").mkdir(parents=True)
    (docs / "SUMMARY.md").write_text("# Summary\n", encoding="utf-8")
    (docs / "extra.mdx").write_text("import Tabs from '@theme/Tabs';\n", encoding="utf-8")
    (docs / "index.md").write_text(
        "---\npermalink: /home/\n---\n"
        "# Home\n\n"
        "- [GuideA](/v2/guide)\n"
        "- [GuideB](/v2/plugins/a)\n"
        "- [Std1](../std/vec/index.html)\n"
        "- [Std2](../std/option/index.html)\n"
        "See `{% raw_in_code %}`.\n"
        "{% if site.flag %}\n",
        encoding="utf-8",
    )
    (docs / "guide.md").write_text("# Guide\n", encoding="utf-8")
    (docs / "plugins" / "a.md").write_text(
        "# Plugin A\n\n" + "\n".join(f"- [Opt {i}](#config.opt_{i})" for i in range(6)) + "\n",
        encoding="utf-8",
    )

    cfg = Config(docs_dir=docs, output_dir=docs / "_site", repo_root=repo, mdx=False)
    report = run_doctor(cfg)
    assert report.alias_pages == 1
    assert report.skipped_by_ext == {".mdx": 1}
    assert any(f.id == "liquid" and f.count == 1 for f in report.foreign_syntax)
    assert report.recommended_config["url_prefix"] == "/v2"
    assert report.recommended_config["link_map"] == {"../std/": "https://doc.rust-lang.org/std/"}
    assert report.recommended_config["nav_from"] == "summary"
    assert report.recommended_config["mdx"] is True
    assert report.recommended_config["ignore"] == [
        {
            "code": "MD2S005",
            "file": "plugins/**",
            "target": "#config.*",
            "reason": "generated at build time",
        }
    ]

    # Verify reported warnings_resolved equals real post-config run_pipeline check
    applied_cfg = Config(
        docs_dir=docs,
        output_dir=docs / "_site",
        repo_root=repo,
        url_prefix=str(report.recommended_config["url_prefix"]),
        link_map=(("../std/", "https://doc.rust-lang.org/std/"),),
        ignore=(
            IgnoreRuleConfig(
                code="MD2S005",
                file="plugins/**",
                target="#config.*",
                reason="generated at build time",
            ),
        ),
    )
    actual_after = sum(
        1
        for d in run_pipeline(applied_cfg, drafts=False, write=False).diagnostics
        if d.level in ("error", "warning")
    )
    assert report.warnings_after == actual_after
    assert report.warnings_before - actual_after == report.warnings_resolved == 10
    assert "plugins/**" in format_doctor_report(report)


def test_doctor_prose_import_not_flagged_and_custom_detector_registry(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text(
        "# Data Tables\n\n"
        "You can import data from a CSV or Excel file directly.\n\n"
        "```js\nimport React from 'react';\n```\n\n"
        "::custom-foreign-marker::\n",
        encoding="utf-8",
    )

    def _custom(line: str) -> str | None:
        return "::custom-foreign-marker::" if "::custom-foreign-marker::" in line else None

    from md2site import doctor as doctor_mod

    register_foreign_detector(ForeignSyntaxDetector("custom_test", "Custom test syntax", _custom))
    try:
        rep = run_doctor(Config(docs_dir=docs, output_dir=docs / "_site", repo_root=tmp_path))
        ids = {f.id for f in rep.foreign_syntax}
        assert "mdx_jsx" not in ids
        assert "custom_test" in ids
    finally:
        doctor_mod._FOREIGN_DETECTORS[:] = [
            d for d in doctor_mod._FOREIGN_DETECTORS if d.id != "custom_test"
        ]


def test_doctor_determinism_on_realworld_caches_if_present() -> None:
    cache = Path.home() / ".cache" / "md2site-stress"
    rust_book = next(cache.glob("rust_book-*"), None)
    if rust_book is None or not (rust_book / "src").is_dir():
        pytest.skip("realworld corpus cache not populated locally")

    cfg = Config(
        docs_dir=rust_book / "src", output_dir=rust_book / "_tmp_site", repo_root=rust_book
    )
    rep1 = run_doctor(cfg).to_dict()
    rep2 = run_doctor(cfg).to_dict()
    rep1["summary"]["duration_ms"] = 0  # type: ignore[index]
    rep2["summary"]["duration_ms"] = 0  # type: ignore[index]
    assert rep1 == rep2
    assert "link_map" in rep1["recommended_config"]  # type: ignore[operator]
    assert rep1["summary"]["warnings_resolved"] == 33  # type: ignore[index]

    _ = load_config(rust_book / "src")
