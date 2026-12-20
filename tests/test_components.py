"""Tests for the single-source-of-truth component catalog and ``md2site components``."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from md2site.build import run_pipeline
from md2site.cli import main
from md2site.components import (
    ALL_COMPONENT_NAMES,
    COMPONENTS,
    COMPONENTS_BY_NAME,
    render_components_markdown,
)
from md2site.config import Config

_REPO_ROOT = Path(__file__).resolve().parent.parent

_EXPECTED_V05_FEATURES = (
    "badges",
    "tldr",
    "compare",
    "timeline",
    "steps",
    "cards",
    "components",
    "page_header",
    "source_chips",
    "prompt_panel",
    "copy_markdown",
    "sortable_tables",
    "interactive_checklists",
    "abbr",
    "glossary",
    "charts",
    "stats",
    "safe_svg",
    "svg_figure",
    "artifact_pages",
    "artifact_search",
    "artifact_links",
    "artifact_embed",
    "gallery",
)


def test_component_catalog_completeness() -> None:
    assert set(_EXPECTED_V05_FEATURES).issubset(set(ALL_COMPONENT_NAMES))
    assert len(COMPONENTS) == len(COMPONENTS_BY_NAME)
    for comp in COMPONENTS:
        assert comp.name.strip()
        assert comp.status in ("planned", "shipped", "experimental")
        assert comp.tier in ("must", "should", "could")
        assert comp.kind.strip()
        assert comp.syntax.strip()
        assert comp.example.strip()
        assert comp.contract.strip()
        assert comp.a11y.strip()
        assert comp.search_text.strip()
        assert comp.since in ("0.5.0", "0.6.0")


def test_docs_components_in_sync_with_catalog() -> None:
    docs_comp = _REPO_ROOT / "docs" / "components.md"
    assert docs_comp.is_file()
    assert docs_comp.read_text(encoding="utf-8") == render_components_markdown()


@pytest.mark.parametrize("name", ALL_COMPONENT_NAMES)
def test_every_component_example_builds_without_diagnostics(
    name: str,
    tmp_path: Path,
) -> None:
    comp = COMPONENTS_BY_NAME[name]
    docs_dir = tmp_path / "docs"
    out_dir = tmp_path / "site"
    docs_dir.mkdir()
    if name == "svg_figure":
        (docs_dir / "figs").mkdir()
        (docs_dir / "figs" / "pipeline.svg").write_text(
            '<svg viewBox="0 0 120 40"><title>Pipeline</title>'
            '<rect width="120" height="40" fill="var(--accent)"/></svg>',
            encoding="utf-8",
        )
    if name == "gallery":
        (docs_dir / "item.md").write_text(
            "---\ntags: [demo]\n---\n\n# Sample Item\n\nBody.\n", encoding="utf-8"
        )
    (docs_dir / "index.md").write_text(f"# {comp.name}\n\n{comp.example}\n", encoding="utf-8")
    cfg = Config(docs_dir=docs_dir, output_dir=out_dir, repo_root=tmp_path)
    result = run_pipeline(cfg, write=True)
    assert result.diagnostics == [], (
        f"Component {name!r} example emitted diagnostics: {result.diagnostics}"
    )


def test_cli_components_list_detail_and_json(capsys: pytest.CaptureFixture[str]) -> None:
    rc = main(["components"])
    assert rc == 0
    out = capsys.readouterr().out
    for name in ALL_COMPONENT_NAMES:
        assert name in out

    rc_json = main(["components", "--json"])
    assert rc_json == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["version"] == 1
    assert [c["name"] for c in payload["components"]] == list(ALL_COMPONENT_NAMES)

    rc_one = main(["components", "badges"])
    assert rc_one == 0
    out_one = capsys.readouterr().out
    assert "badges" in out_one
    assert "Syntax:" in out_one
    assert "Contract:" in out_one

    rc_one_json = main(["components", "tldr", "--json"])
    assert rc_one_json == 0
    one_payload = json.loads(capsys.readouterr().out)
    assert one_payload["version"] == 1
    assert one_payload["component"]["name"] == "tldr"

    rc_bad = main(["components", "nonexistent_widget"])
    assert rc_bad == 2
    assert "nonexistent_widget" in capsys.readouterr().err
