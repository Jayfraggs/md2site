"""Tests for the internal link graph builder, reports, and graph CLI command."""

from __future__ import annotations

import json
import time
from pathlib import Path, PurePosixPath

from md2site.build import run_pipeline
from md2site.cli import main
from md2site.config import ConfigError, load_config
from md2site.graph import build_link_graph, graph_to_dict, graph_to_dot
from md2site.model import Page


def _write_graph_fixture(root: Path) -> Path:
    docs = root / "docs"
    docs.mkdir()
    (docs / "img.png").write_bytes(
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    (docs / "index.md").write_text(
        "# Home\n\n- [Alpha](alpha.md)\n- [Self](index.md)\n- [Ext](https://example.com)\n![Pic](img.png)\n",
        encoding="utf-8",
    )
    (docs / "alpha.md").write_text(
        "# Alpha Page\n\nLinks to [[Beta]] and [Missing](missing.md) and [Clean](./guide/intro).\n",
        encoding="utf-8",
    )
    (docs / "beta.md").write_text(
        "# Beta\n\nNo outbound links here.\n",
        encoding="utf-8",
    )
    guide = docs / "guide"
    guide.mkdir()
    (guide / "intro.md").write_text(
        "# Guide Intro\n\nLinks to [Beta](../beta.md).\n",
        encoding="utf-8",
    )
    (docs / "orphan.md").write_text(
        "# Lonely Orphan\n\nLinks to [[Alpha Page]].\n",
        encoding="utf-8",
    )
    return docs


def test_graph_resolution_orphans_dead_ends_and_top(tmp_path: Path) -> None:
    docs = _write_graph_fixture(tmp_path)
    cfg = load_config(docs)
    res = run_pipeline(cfg, write=False)
    graph = res.site.graph
    assert graph is not None

    assert graph.outbound_for(PurePosixPath("index.md")) == (PurePosixPath("alpha.md"),)
    assert graph.outbound_for(PurePosixPath("alpha.md")) == (
        PurePosixPath("beta.md"),
        PurePosixPath("guide/intro.md"),
    )
    assert graph.outbound_for(PurePosixPath("orphan.md")) == (PurePosixPath("alpha.md"),)
    assert graph.inbound_for(PurePosixPath("beta.md")) == (
        PurePosixPath("alpha.md"),
        PurePosixPath("guide/intro.md"),
    )

    assert graph.orphans() == [PurePosixPath("orphan.md")]
    assert graph.orphans(include_home=True) == [
        PurePosixPath("index.md"),
        PurePosixPath("orphan.md"),
    ]
    assert graph.dead_ends() == [PurePosixPath("beta.md")]
    assert graph.top_linked(2) == [
        (PurePosixPath("alpha.md"), 2),
        (PurePosixPath("beta.md"), 2),
    ]


def test_graph_json_and_dot_deterministic(tmp_path: Path) -> None:
    docs = _write_graph_fixture(tmp_path)
    cfg = load_config(docs)
    res1 = run_pipeline(cfg, write=False)
    res2 = run_pipeline(cfg, write=False)

    d1 = graph_to_dict(res1.site)
    d2 = graph_to_dict(res2.site)
    assert d1 == d2
    assert d1["stats"] == {"nodes": 5, "edges": 5, "orphans": 1, "dead_ends": 1}
    assert d1["orphans"] == ["orphan.md"]
    assert d1["dead_ends"] == ["beta.md"]
    assert {"source": "alpha.md", "target": "beta.md"} in d1["edges"]
    assert all(e["source"] != e["target"] for e in d1["edges"])

    dot1 = graph_to_dot(res1.site)
    dot2 = graph_to_dot(res2.site)
    assert dot1 == dot2
    assert dot1.startswith("digraph md2site {")
    assert '"alpha.md" -> "beta.md";' in dot1
    assert '"guide/intro.md" [label="Guide Intro"];' in dot1


def test_cli_graph_subcommands(tmp_path: Path, capsys) -> None:
    docs = _write_graph_fixture(tmp_path)

    rc = main(["graph", str(docs), "--orphans", "--dead-ends", "--top", "2"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Link Graph: 5 pages, 5 edges, 1 orphans, 1 dead ends" in out
    assert "orphan.md" in out
    assert "beta.md" in out
    assert "Top linked (up to 2):" in out

    rc_json = main(["graph", str(docs), "--json", "--top", "3"])
    assert rc_json == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["stats"]["nodes"] == 5
    assert len(payload["top_linked"]) == 3

    rc_dot = main(["graph", str(docs), "--dot"])
    assert rc_dot == 0
    dot = capsys.readouterr().out
    assert '"orphan.md" -> "alpha.md";' in dot

    rc_bad = main(["graph", str(docs), "--top", "-1"])
    assert rc_bad == 2
    capsys.readouterr()


def test_reader_config_flags_and_validation(tmp_path: Path) -> None:
    cfg_default = load_config(tmp_path)
    assert cfg_default.backlinks is True
    assert cfg_default.edit_url == ""
    assert cfg_default.git_dates is False
    assert cfg_default.tags is True
    assert cfg_default.lightbox is True

    (tmp_path / "md2site.config.json").write_text(
        json.dumps(
            {
                "backlinks": False,
                "edit_url": "https://github.com/org/repo/edit/main/{path}",
                "git_dates": True,
                "tags": False,
                "lightbox": False,
            }
        ),
        encoding="utf-8",
    )
    cfg = load_config(tmp_path)
    assert cfg.backlinks is False
    assert cfg.edit_url == "https://github.com/org/repo/edit/main/{path}"
    assert cfg.git_dates is True
    assert cfg.tags is False
    assert cfg.lightbox is False

    (tmp_path / "md2site.config.json").write_text(
        json.dumps({"backlinks": "yes"}), encoding="utf-8"
    )
    try:
        load_config(tmp_path)
        raise AssertionError("Expected ConfigError")
    except ConfigError as exc:
        assert "backlinks" in str(exc)


def test_graph_builder_5000_pages_speed() -> None:
    pages = [
        Page(
            src=Path(f"/docs/p{i:04d}.md"),
            rel=PurePosixPath(f"p{i:04d}.md"),
            out_rel=PurePosixPath(f"p{i:04d}.html"),
            title=f"Page {i}",
            order=None,
            hidden=False,
            draft=False,
            aliases=(),
            tags=(),
            meta={},
        )
        for i in range(5000)
    ]
    edges: list[tuple[PurePosixPath, PurePosixPath]] = []
    for i in range(5000):
        src = pages[i].rel
        for offset in (1, 2, 7, 31):
            edges.append((src, pages[(i + offset) % 5000].rel))

    t0 = time.perf_counter()
    graph = build_link_graph(pages, edges)
    orphans = graph.orphans()
    dead_ends = graph.dead_ends()
    top = graph.top_linked(10)
    elapsed = time.perf_counter() - t0

    assert len(graph.pages) == 5000
    assert orphans == []
    assert dead_ends == []
    assert len(top) == 10
    assert elapsed < 1.0
