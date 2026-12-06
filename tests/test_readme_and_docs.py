"""Tests for README link validity and dogfooded docs/ build."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from md2site.cli import main
from md2site.config import Config
from md2site.markdown import make_engine, parse


def test_readme_relative_links_and_images_exist() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    readme = repo_root / "README.md"
    cfg = Config(docs_dir=repo_root, output_dir=repo_root / "_site", repo_root=repo_root)
    eng = make_engine(cfg)

    from pathlib import PurePosixPath

    from md2site.model import Page

    page = Page(
        src=readme,
        rel=PurePosixPath("README.md"),
        out_rel=PurePosixPath("index.html"),
        title="README",
        order=None,
        hidden=False,
        draft=False,
        aliases=(),
        tags=(),
        meta={},
    )
    parse(page, readme.read_text(encoding="utf-8"), eng)

    checked = 0
    for token in page.tokens:
        if token.type != "inline" or not token.children:
            continue
        for child in token.children:
            if child.type == "link_open":
                href = str(child.attrGet("href") or "")
                if not href or href.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                target = href.split("#", 1)[0]
                assert (repo_root / target).exists(), f"Broken README link: {href}"
                checked += 1
            elif child.type == "image":
                src = str(child.attrGet("src") or "")
                if src and not src.startswith(("http://", "https://")):
                    assert (repo_root / src).exists(), f"Broken README image: {src}"
                    checked += 1

    # Also verify the HTML <img src="..."> in the overview block exists
    assert (repo_root / "docs" / "assets" / "md2site-overview.jpg").is_file()
    assert checked >= 5


def test_dogfood_docs_check_and_strict_build(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo_root = Path(__file__).resolve().parent.parent
    docs_src = repo_root / "docs"
    out_dir = tmp_path / "docs_site"

    # Build docs/ into a temporary output_dir so repo stays clean
    rc_check = main(["check", str(docs_src), "--json"])
    assert rc_check == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["diagnostics"] == []
    assert payload["summary"]["pages"] >= 10

    rc_build = main(["build", str(docs_src), "--out", str(out_dir), "--strict"])
    assert rc_build == 0
    capsys.readouterr()
    assert (out_dir / "index.html").is_file()
    assert (out_dir / "assets" / "md2site-overview.jpg").is_file()
    assert (out_dir / "assets" / "vendor" / "mermaid.min.js").is_file()
    assert (out_dir / "architecture.html").is_file()
    shutil.rmtree(out_dir, ignore_errors=True)


def test_configuration_md_covers_all_default_keys() -> None:
    import re

    from md2site.config import default_config_dict

    repo_root = Path(__file__).resolve().parent.parent
    cfg_doc = (repo_root / "docs" / "configuration.md").read_text(encoding="utf-8")
    m = re.search(r"## Full Default Schema\s+```json\n(.*?)\n```", cfg_doc, re.S)
    assert m is not None, "Full Default Schema JSON block missing from docs/configuration.md"
    doc_schema = json.loads(m.group(1))
    actual_schema = default_config_dict()

    def _flatten(d: dict, prefix: str = "") -> dict[str, object]:
        out: dict[str, object] = {}
        for k, v in d.items():
            key = f"{prefix}.{k}" if prefix else k
            if isinstance(v, dict) and v:
                out.update(_flatten(v, key))
            else:
                out[key] = v
        return out

    assert _flatten(doc_schema) == _flatten(actual_schema)
    assert "## Key Reference" in cfg_doc
    key_ref = cfg_doc.split("## Key Reference", 1)[1]
    for top_key in actual_schema:
        assert f"`{top_key}`" in key_ref or f"`{top_key}." in key_ref or top_key in m.group(1)
