"""Unit tests for ``llms.txt``, ``llms-full.txt``, and stripped Markdown page copies."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from md2site.build import run_pipeline
from md2site.config import ConfigError, load_config

_LINK_RE = re.compile(r"- \[([^\]]+)\]\(([^)]+)\)")


def _write_cfg(tmp_path: Path, docs: Path, **extra: object) -> Path:
    payload = {"docs_dir": str(docs), "output_dir": str(tmp_path / "_site"), **extra}
    cfg_path = tmp_path / "md2site.config.json"
    cfg_path.write_text(json.dumps(payload), encoding="utf-8")
    return cfg_path


def test_llms_structure_url_modes_exclusions_and_rewrites(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    (docs / "guide").mkdir(parents=True)
    (docs / "assets").mkdir(parents=True)
    (docs / "assets" / "logo.png").write_bytes(b"PNG")
    (docs / "index.md").write_text(
        "---\ndescription: Main overview.\n---\n\n"
        "# Overview\n\nSee [Setup](./guide/setup.md#install).\n",
        encoding="utf-8",
    )
    (docs / "guide" / "setup.md").write_text(
        "---\ntitle: Setup Guide\norder: 1\n---\n\n"
        "# Setup Guide\n\n"
        "## Install\n\n"
        "See [Home](../index.md) or [CleanHome](/) and [[Overview]] "
        "and ![Logo](../assets/logo.png).\n\n"
        "```markdown\n"
        "[UntouchedInsideFence](../index.md)\n"
        "```\n",
        encoding="utf-8",
    )
    (docs / "guide" / "hidden.md").write_text(
        "---\nhidden: true\n---\n\n# Hidden\n", encoding="utf-8"
    )
    (docs / "guide" / "draft.md").write_text("---\ndraft: true\n---\n\n# Draft\n", encoding="utf-8")
    (docs / "guide" / "optout.md").write_text(
        "---\nllms: false\n---\n\n# Opt Out\n", encoding="utf-8"
    )

    # 1. Relative URL mode (no site_url)
    cfg_rel = load_config(docs)
    res1 = run_pipeline(cfg_rel, drafts=True)
    assert not [d for d in res1.diagnostics if d.level == "error"]

    out = cfg_rel.output_dir
    llms_txt = (out / "llms.txt").read_text(encoding="utf-8")
    lines = llms_txt.splitlines()
    assert lines[0] == "# Project Documentation"
    assert lines[2].startswith("> ")
    assert "## Docs" in llms_txt
    assert "## Guide" in llms_txt
    assert "- [Overview](index.md): Main overview." in llms_txt
    assert "- [Setup Guide](guide/setup.md):" in llms_txt
    assert "Hidden" not in llms_txt
    assert "Draft" not in llms_txt
    assert "Opt Out" not in llms_txt

    # Every linked .md copy exists and has front matter stripped + links rewritten
    for _, url in _LINK_RE.findall(llms_txt):
        assert (out / url).is_file(), f"Missing .md copy for {url}"

    setup_copy = (out / "guide" / "setup.md").read_text(encoding="utf-8")
    assert not setup_copy.startswith("---")
    assert (
        "See [Home](../index.md) or [CleanHome](../index.md) and [Overview](../index.md)"
        in setup_copy
    )
    assert "[UntouchedInsideFence](../index.md)" in setup_copy
    assert not (out / "guide" / "hidden.md").exists()
    assert not (out / "guide" / "optout.md").exists()

    # Deterministic re-build skips rewriting
    res2 = run_pipeline(cfg_rel, drafts=True)
    assert res2.written_files == []

    # 2. Absolute URL mode with path prefix & without path prefix
    for base_url in ("https://docs.example.com/proj/", "https://docs.example.com/"):
        cfg_file = _write_cfg(tmp_path, docs, site_url=base_url, description="All documentation.")
        cfg_abs = load_config(docs, config_file=cfg_file)
        run_pipeline(cfg_abs)
        abs_llms = (cfg_abs.output_dir / "llms.txt").read_text(encoding="utf-8")
        assert "> All documentation." in abs_llms
        assert f"- [Overview]({base_url}index.md): Main overview." in abs_llms
        assert f"- [Setup Guide]({base_url}guide/setup.md):" in abs_llms

        full_txt = (cfg_abs.output_dir / "llms-full.txt").read_text(encoding="utf-8")
        assert f"Source: {base_url}index.md" in full_txt
        assert f"Source: {base_url}guide/setup.md" in full_txt
        assert "Hidden" not in full_txt
        assert "Opt Out" not in full_txt


def test_llms_full_auto_threshold_and_disabled(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("# Big\n\n" + ("word " * 200) + "\n", encoding="utf-8")

    # Exceeds max_full_bytes under full="auto" -> llms-full.txt omitted (and stale-cleaned!)
    cfg_path = _write_cfg(
        tmp_path, docs, llms={"enabled": True, "full": "true", "max_full_bytes": 50}
    )
    run_pipeline(load_config(docs, config_file=cfg_path))
    assert (tmp_path / "_site" / "llms-full.txt").is_file()

    _write_cfg(tmp_path, docs, llms={"enabled": True, "full": "auto", "max_full_bytes": 50})
    run_pipeline(load_config(docs, config_file=cfg_path))
    assert (tmp_path / "_site" / "llms.txt").is_file()
    assert not (tmp_path / "_site" / "llms-full.txt").exists()

    # full="false" omits llms-full.txt; enabled=False omits everything + cleans stale files
    _write_cfg(tmp_path, docs, llms={"enabled": True, "full": False})
    run_pipeline(load_config(docs, config_file=cfg_path))
    assert (tmp_path / "_site" / "llms.txt").is_file()
    assert not (tmp_path / "_site" / "llms-full.txt").exists()

    _write_cfg(tmp_path, docs, llms={"enabled": False})
    run_pipeline(load_config(docs, config_file=cfg_path))
    assert not (tmp_path / "_site" / "llms.txt").exists()
    assert not (tmp_path / "_site" / "index.md").exists()

    # Invalid full value raises ConfigError
    _write_cfg(tmp_path, docs, llms={"full": "invalid"})
    with pytest.raises(ConfigError, match="llms.full"):
        load_config(docs, config_file=cfg_path)


def test_llms_copies_in_default_site_dir_ignored_by_custom_out_build(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("# Home\n", encoding="utf-8")

    # Build once into default docs/_site (creates docs/_site/index.md + .md2site-manifest.json)
    cfg1 = load_config(docs)
    run_pipeline(cfg1)
    assert (docs / "_site" / "index.md").is_file()

    # Build again to an external --out directory: must NOT pick up docs/_site/index.md
    from dataclasses import replace

    other_out = tmp_path / "alt_site"
    res2 = run_pipeline(replace(cfg1, output_dir=other_out))
    assert not res2.diagnostics
    assert len(res2.site.pages) == 1
    assert not (other_out / "_site").exists()
