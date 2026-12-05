"""Unit tests for configuration loading, merging, and validation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from md2site.config import ConfigError, load_config


def test_zero_config_defaults_and_repo_root_auto(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    docs = repo / "docs"
    docs.mkdir()

    cfg = load_config(docs)
    assert cfg.site_title == "Project Documentation"
    assert cfg.docs_dir == docs.resolve()
    assert cfg.output_dir == (docs / "_site").resolve()
    assert cfg.repo_root == repo.resolve()
    assert cfg.warnings == ()


def test_config_deep_merge_relative_paths_and_unknown_warnings(tmp_path: Path) -> None:
    docs = tmp_path / "content"
    docs.mkdir()
    config_data = {
        "site_title": "My Docs",
        "docs_dir": "content",
        "output_dir": "build/site",
        "repo_root": ".",
        "unknown_top": 123,
        "theme": {
            "accent_color": "#ff0000",
            "unknown_theme_key": True,
            "light": {"bg_primary": "#fafafa"},
        },
        "search": {"body_chars": 1500},
    }
    (tmp_path / "md2site.config.json").write_text(json.dumps(config_data), encoding="utf-8")

    cfg = load_config(tmp_path)
    assert cfg.site_title == "My Docs"
    assert cfg.docs_dir == docs.resolve()
    assert cfg.output_dir == (tmp_path / "build" / "site").resolve()
    assert cfg.repo_root == tmp_path.resolve()
    assert cfg.theme.accent_color == "#ff0000"
    assert cfg.theme.light.bg_primary == "#fafafa"
    assert cfg.theme.light.bg_sidebar == "#f8fafc"
    assert cfg.search.body_chars == 1500
    assert cfg.search.enabled is True
    assert len(cfg.warnings) == 2
    assert any("unknown_top" in w for w in cfg.warnings)
    assert any("theme.unknown_theme_key" in w for w in cfg.warnings)


def test_config_does_not_walk_upward(tmp_path: Path) -> None:
    (tmp_path / "md2site.config.json").write_text(
        json.dumps({"site_title": "Parent Config"}), encoding="utf-8"
    )
    sub = tmp_path / "sub"
    sub.mkdir()
    cfg = load_config(sub)
    assert cfg.site_title == "Project Documentation"
    assert cfg.config_path is None


@pytest.mark.parametrize(
    ("payload", "expected_key"),
    [
        ({"source_link_mode": "invalid"}, "source_link_mode"),
        ({"theme": {"default_mode": "sepia"}}, "theme.default_mode"),
        ({"search": {"body_chars": True}}, "search.body_chars"),
        ({"exclude": "not-a-list"}, "exclude"),
        ({"wikilinks": "yes"}, "wikilinks"),
        ({"theme": "dark"}, "theme"),
        ({"max_highlight_bytes": -1}, "max_highlight_bytes"),
        ({"max_highlight_bytes": True}, "max_highlight_bytes"),
        ({"search": {"max_index_bytes": -5}}, "search.max_index_bytes"),
        ({"search": {"max_index_bytes": "1mb"}}, "search.max_index_bytes"),
    ],
)
def test_config_validation_errors(tmp_path: Path, payload: dict, expected_key: str) -> None:
    (tmp_path / "md2site.config.json").write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ConfigError) as exc_info:
        load_config(tmp_path)
    assert expected_key in str(exc_info.value)


def test_config_bad_json_raises_config_error(tmp_path: Path) -> None:
    (tmp_path / "md2site.config.json").write_text("{bad json", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(tmp_path)


def test_config_nav_valid_entries(tmp_path: Path) -> None:
    assert load_config(tmp_path).nav is None

    payload = {
        "nav": [
            "index.md",
            "guide/",
            {"label": "Start Here", "page": "./quickstart.md"},
            {
                "label": "Reference",
                "page": "ref/index.md",
                "children": ["ref/cli.md", {"label": "Config", "page": "ref/config.md"}],
            },
            {"label": "More", "children": ["about.md"]},
        ]
    }
    (tmp_path / "md2site.config.json").write_text(json.dumps(payload), encoding="utf-8")
    cfg = load_config(tmp_path)
    assert cfg.nav is not None
    assert len(cfg.nav) == 5
    assert cfg.nav[0].path == "index.md"
    assert cfg.nav[1].path == "guide"
    assert cfg.nav[1].is_dir_auto is True
    assert cfg.nav[2].label == "Start Here"
    assert cfg.nav[2].path == "quickstart.md"
    assert cfg.nav[3].has_children is True
    assert cfg.nav[3].children[1].label == "Config"
    assert cfg.nav[4].path is None
    assert cfg.nav[4].label == "More"


@pytest.mark.parametrize(
    ("nav_payload", "expected_msg"),
    [
        ("index.md", "nav"),
        ([123], "nav[0]"),
        ([""], "nav[0]"),
        (["/abs.md"], "absolute"),
        (["../escape.md"], ".."),
        (["./"], "invalid"),
        ([{"label": "Empty"}], "nav[0]"),
        ([{"children": ["a.md"]}], "label"),
        ([{"label": "Bad", "page": "dir/"}], "directory"),
        ([{"label": "Bad", "page": "a.md", "extra": 1}], "Unknown key"),
    ],
)
def test_config_nav_validation_errors(
    tmp_path: Path, nav_payload: object, expected_msg: str
) -> None:
    (tmp_path / "md2site.config.json").write_text(
        json.dumps({"nav": nav_payload}), encoding="utf-8"
    )
    with pytest.raises(ConfigError) as exc_info:
        load_config(tmp_path)
    assert expected_msg in str(exc_info.value)
