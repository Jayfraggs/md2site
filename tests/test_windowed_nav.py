"""Unit and integration tests for Prompt 22 windowed navigation and synthetic indexes."""

from __future__ import annotations

import json
import posixpath
import re
from collections import deque
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

from md2site.build import run_pipeline
from md2site.config import Config, load_config


class _AnchorAndNavParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[str] = []
        self.aria_currents: list[str] = []
        self.open_details: list[str | None] = []
        self.more_labels: list[str] = []
        self._in_more = False
        self._more_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if tag == "a":
            href = attr_map.get("href")
            if href:
                self.links.append(href)
            if attr_map.get("aria-current") == "page":
                self.aria_currents.append(href or "")
            cls = (attr_map.get("class") or "").split()
            if "nav-more-link" in cls:
                self._in_more = True
                self._more_buf.clear()
        elif tag == "details" and "open" in attr_map:
            self.open_details.append(attr_map.get("data-nav-id"))

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._in_more:
            self.more_labels.append("".join(self._more_buf).strip())
            self._in_more = False

    def handle_data(self, data: str) -> None:
        if self._in_more:
            self._more_buf.append(data)


def _crawl_reachable(out_dir: Path, start_rel: str = "index.html") -> set[str]:
    visited: set[str] = set()
    q: deque[str] = deque([start_rel])
    while q:
        rel = q.popleft()
        if rel in visited:
            continue
        target_file = out_dir / rel
        if not target_file.is_file():
            continue
        visited.add(rel)
        parser = _AnchorAndNavParser()
        parser.feed(target_file.read_text(encoding="utf-8"))
        parser.close()
        rel_dir = posixpath.dirname(rel)
        for href in parser.links:
            if href.startswith(("#", "http://", "https://", "mailto:", "javascript:")):
                continue
            path_only = unquote(href.split("#", 1)[0].split("?", 1)[0])
            if not path_only or path_only.startswith("/"):
                continue
            resolved = posixpath.normpath(posixpath.join(rel_dir, path_only))
            if (
                not resolved.startswith("..")
                and resolved.endswith(".html")
                and resolved not in visited
            ):
                q.append(resolved)
    return visited


def test_full_mode_matches_auto_below_threshold_byte_identical(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    (docs / "guide").mkdir(parents=True)
    (docs / "index.md").write_text("# Home\n\nSee [Setup](guide/setup.md).\n", encoding="utf-8")
    (docs / "guide" / "setup.md").write_text("# Setup\n\nBody.\n", encoding="utf-8")

    out_full = tmp_path / "out_full"
    out_auto = tmp_path / "out_auto"
    run_pipeline(
        Config(docs_dir=docs, output_dir=out_full, repo_root=tmp_path, nav_mode="full"),
        write=True,
    )
    run_pipeline(
        Config(
            docs_dir=docs,
            output_dir=out_auto,
            repo_root=tmp_path,
            nav_mode="auto",
            nav_window_threshold=150,
        ),
        write=True,
    )

    assert not (out_auto / "assets" / "nav-tree.js").exists()
    assert not (out_auto / "assets" / "nav-data.js").exists()
    for rel in ("index.html", "guide/setup.html"):
        assert (out_full / rel).read_bytes() == (out_auto / rel).read_bytes()


def test_windowed_nav_reachability_without_js_and_window_bounds(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    (docs / "sec_a").mkdir(parents=True)
    (docs / "sec_b").mkdir(parents=True)
    # sec_a has no index.md -> synthetic index; 120 pages -> triggers sibling window
    for i in range(120):
        (docs / "sec_a" / f"p{i:03d}.md").write_text(f"# A {i}\n\nText.\n", encoding="utf-8")
    for i in range(5):
        (docs / "sec_b" / f"b{i}.md").write_text(f"# B {i}\n\nText.\n", encoding="utf-8")
    (docs / "index.md").write_text("# Root\n\nMain landing.\n", encoding="utf-8")

    out = tmp_path / "_site"
    cfg = Config(
        docs_dir=docs,
        output_dir=out,
        repo_root=tmp_path,
        nav_mode="windowed",
        nav_sibling_limit=20,
    )
    res = run_pipeline(cfg, write=True)

    # 1. Synthetic directory indexes created and tracked on Site
    assert (out / "sec_a" / "index.html").is_file()
    assert (out / "sec_b" / "index.html").is_file()
    assert {p.as_posix() for p in res.site.synthetic_out_rels} == {
        "sec_a/index.html",
        "sec_b/index.html",
    }

    # 2. Lazy JS assets generated cleanly and nav-tree.js <= 10 KB
    nav_tree_js = out / "assets" / "nav-tree.js"
    nav_data_js = out / "assets" / "nav-data.js"
    assert nav_tree_js.is_file() and nav_tree_js.stat().st_size <= 10_240
    assert nav_data_js.is_file()
    raw_nav = nav_data_js.read_text(encoding="utf-8")
    assert raw_nav.startswith("window.__MD2SITE_NAV__=[")
    decoded = json.loads(raw_nav.removeprefix("window.__MD2SITE_NAV__=").removesuffix(";"))
    assert len(decoded) >= 3

    # 3. No-JS reachability of every single page from root index.html
    reachable = _crawl_reachable(out, "index.html")
    expected_pages = {p.out_rel.as_posix() for p in res.site.pages}
    assert expected_pages <= reachable

    # 4. Sibling window at start/middle/end; collapsed sec_b omitted; 1 aria-current
    for check_rel, expect_top_more, expect_bot_more in (
        ("sec_a/p000.html", False, True),
        ("sec_a/p060.html", True, True),
        ("sec_a/p119.html", True, False),
    ):
        html_text = (out / check_rel).read_text(encoding="utf-8")
        assert 'href="/' not in html_text
        assert 'src="/' not in html_text
        parser = _AnchorAndNavParser()
        parser.feed(html_text)
        parser.close()
        assert len(parser.aria_currents) == 1
        assert check_rel in parser.aria_currents[0]
        assert len(parser.open_details) == 1  # only sec_a is open
        assert 'data-nav-id="' in html_text
        sidebar_start = html_text.index('<nav class="sidebar-nav"')
        sidebar_end = html_text.index("</nav>", sidebar_start)
        sidebar_html = html_text[sidebar_start:sidebar_end]
        # sec_b children must be omitted from sidebar on sec_a pages
        assert "sec_b/b0.html" not in sidebar_html
        if expect_top_more and expect_bot_more:
            assert len(parser.more_labels) == 2
        else:
            assert len(parser.more_labels) == 1
        assert all(re.fullmatch(r"\u2026 \d+ more", lbl) for lbl in parser.more_labels)


def test_windowed_nav_config_keys_roundtrip(tmp_path: Path) -> None:
    cfg_path = tmp_path / "md2site.config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "nav_mode": "windowed",
                "nav_window_threshold": 42,
                "nav_sibling_limit": 12,
                "max_front_matter_bytes": 65536,
                "max_diagnostics_shown": 50,
                "search": {"shard_threshold_bytes": 100000},
            }
        ),
        encoding="utf-8",
    )
    cfg = load_config(cfg_path)
    assert cfg.nav_mode == "windowed"
    assert cfg.nav_window_threshold == 42
    assert cfg.nav_sibling_limit == 12
    assert cfg.max_front_matter_bytes == 65536
    assert cfg.max_diagnostics_shown == 50
    assert cfg.search.shard_threshold_bytes == 100000
