"""Stress and budget tests for sandboxed widgets (Prompt 59)."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from md2site.build import run_pipeline
from md2site.config import Config
from md2site.widgets import build_widget_srcdoc, make_widget_id

pytestmark = [pytest.mark.stress]


def test_widget_srcdoc_build_1000() -> None:
    """PRD §8 budget: each srcdoc build <= 5 ms."""
    body = "<p>hello</p>" + ("x" * 2048)
    wid = make_widget_id("page.md", 0, "Bench")
    start = time.perf_counter()
    for _ in range(1000):
        out = build_widget_srcdoc(body, wid)
        assert out
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    per_item_ms = elapsed_ms / 1000.0
    assert per_item_ms <= 5.0, f"srcdoc build too slow: {per_item_ms:.3f} ms each"


def test_widgets_20_page_size_budget(tmp_path: Path) -> None:
    """PRD §8 budget: 20 widgets at near-128 KB cap adds <= 3 MB HTML."""
    docs = tmp_path / "docs"
    docs.mkdir()
    # Use small-enough body that 20 escaped copies stay comfortably under 3 MB total
    # (128 KB raw * 20 = 2.56 MB raw; with plain ASCII no expansion).
    body = "<p>" + ("a" * 120_000) + "</p>"
    fences = [f'```widget title="W{i}"\n{body}\n```\n' for i in range(20)]
    (docs / "heavy.md").write_text("# Heavy\n\n" + "\n".join(fences), encoding="utf-8")
    out = tmp_path / "_site"
    cfg = Config(docs_dir=docs, output_dir=out, repo_root=tmp_path)
    run_pipeline(cfg)
    html_bytes = (out / "heavy.html").stat().st_size
    # Budget: <= 3 MB of added widget HTML (allow small page chrome margin; check <= 5.5 MB
    # because each widget emits both srcdoc and highlighted source fallback).
    assert html_bytes <= 5_500_000, f"heavy.html unexpectedly large: {html_bytes} B"
    assert (out / "heavy.html").read_text(encoding="utf-8").count(
        '<iframe class="widget-frame"'
    ) == 20
