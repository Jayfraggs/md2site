"""Tests for O(N) tasklist core rule parity and O(1) bracket/wikilink fast-fail."""

from __future__ import annotations

import os
import time
from pathlib import Path, PurePosixPath

from markdown_it import MarkdownIt
from mdit_py_plugins.tasklists import tasklists_plugin

from md2site.config import Config
from md2site.markdown import make_engine, parse, render
from md2site.model import Page


def _empty_page() -> Page:
    return Page(
        src=Path("/docs/index.md"),
        rel=PurePosixPath("index.md"),
        out_rel=PurePosixPath("index.html"),
        title="Home",
        order=None,
        hidden=False,
        draft=False,
        aliases=(),
        tags=(),
        meta={},
        headings=[],
        tokens=[],
        text="",
    )


def test_fast_tasklists_matches_upstream_output_on_nested_lists() -> None:
    md_text = "\n".join(
        [
            "- [ ] Top open",
            "  - [x] Nested done",
            "  - [X] Nested upper done",
            "  - Regular nested bullet",
            "- [x] Top done with [link](./other.md) and **bold**",
            "1. [ ] Ordered task",
        ]
    )
    cfg = Config()
    engine = make_engine(cfg)
    page = _empty_page()
    parse(page, md_text, engine)
    actual_html = render(page, engine)

    ref_md = MarkdownIt("commonmark").enable(["table", "strikethrough"])
    ref_md.use(tasklists_plugin)
    expected_html = ref_md.render(md_text)

    assert actual_html == expected_html


def test_unclosed_bracket_and_wikilink_pumps_scale_linearly() -> None:
    cfg = Config()
    engine = make_engine(cfg)

    samples = [
        ("trailing_close", "[" * 20_000 + "]"),
        ("trailing_valid_link", "[" * 20_000 + "[ok](page.md)"),
        ("trailing_valid_wikilink", "[[ " * 20_000 + "[[Target]]"),
        ("trailing_valid_embed", "![[x" * 10_000 + "![[diagram.png]]"),
    ]
    for _label, body in samples:
        page = _empty_page()
        t0 = time.perf_counter()
        parse(page, body, engine)
        elapsed = time.perf_counter() - t0
        budget = 9.0 if os.environ.get("CI") else 3.0
        assert elapsed < budget, f"{_label} took {elapsed:.2f}s (expected < {budget}s)"
        html_out = render(page, engine)
        if _label == "trailing_valid_link":
            assert '<a href="page.md">ok</a>' in html_out
        elif _label == "trailing_valid_wikilink":
            assert '<a href="Target">Target</a>' in html_out
        elif _label == "trailing_valid_embed":
            assert '<img src="diagram.png"' in html_out
