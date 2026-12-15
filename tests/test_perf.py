"""Performance benchmark test for 100-page cold build."""

from __future__ import annotations

import os
import sys
import warnings
from pathlib import Path

import pytest

from md2site.build import run_pipeline
from md2site.config import Config


def _under_coverage() -> bool:
    if sys.gettrace() is not None or bool(os.environ.get("COV_CORE_SOURCE")):
        return True
    cov_mod = sys.modules.get("coverage")
    if cov_mod is not None:
        cov_cls = getattr(cov_mod, "Coverage", None)
        if cov_cls is not None and cov_cls.current() is not None:
            return True
    return False


@pytest.mark.perf
def test_100_page_cold_build_under_perf_budget(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()

    filler = (
        "This documentation paragraph exercises typical prose, inline `code`, "
        "and cross-references so each generated page is around two kilobytes.\n\n"
    )
    body_block = filler * 8

    for i in range(100):
        next_idx = (i + 1) % 100
        fname = "index.md" if i == 0 else f"page_{i:03d}.md"
        content = (
            f"---\n"
            f"title: Page {i}\n"
            f"order: {i}\n"
            f"---\n"
            f"# Page {i}\n\n"
            f"See [Next Page](./{'index.md' if next_idx == 0 else f'page_{next_idx:03d}.md'}).\n\n"
            f"## Overview\n\n"
            f"{body_block}"
            f"```python\n"
            f"def compute_{i}(x: int) -> int:\n"
            f"    return x * {i} + 1\n"
            f"```\n\n"
            f"| Key | Value |\n"
            f"| --- | ----- |\n"
            f"| id  | {i}   |\n"
        )
        (docs / fname).write_text(content, encoding="utf-8")

    cfg = Config(docs_dir=docs, output_dir=docs / "_site", repo_root=tmp_path)
    result = run_pipeline(cfg, write=True)

    assert len(result.site.pages) == 100
    assert result.diagnostics == []
    elapsed_s = result.duration_ms / 1000.0
    print(f"\n100-page cold build: {result.duration_ms} ms ({elapsed_s:.3f}s)")
    if elapsed_s >= 1.5:
        warnings.warn(
            f"100-page cold build took {elapsed_s:.3f}s (target < 1.5s)",
            stacklevel=1,
        )
    limit_s = 15.0 if _under_coverage() else 5.0
    assert elapsed_s < limit_s, f"100-page cold build too slow: {elapsed_s:.3f}s"


@pytest.mark.perf
def test_large_file_with_oversized_code_fence_stays_fast(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()

    prose = (
        "Documentation prose without excessive inline bloat so markdown parsing stays brisk.\n\n"
        * 12000
    )
    big_json = '{"item": 123, "ok": true, "tags": ["a", "b", "c"]}\n' * 10000  # ~550 KB
    (docs / "large.md").write_text(
        f"# Large Reference\n\n{prose}\n```json\n{big_json}```\n",
        encoding="utf-8",
    )

    cfg = Config(docs_dir=docs, output_dir=docs / "_site", repo_root=tmp_path)
    result = run_pipeline(cfg, write=True)

    assert len(result.site.pages) == 1
    assert result.diagnostics == []
    elapsed_s = result.duration_ms / 1000.0
    print(
        f"\nLarge page (~1.5 MB w/ 550 KB code fence): {result.duration_ms} ms ({elapsed_s:.3f}s)"
    )
    limit_s = 15.0 if _under_coverage() else 5.0
    assert elapsed_s < limit_s, f"Large page build too slow: {elapsed_s:.3f}s"
    html_out = (docs / "_site" / "large.html").read_text(encoding="utf-8")
    assert '<div class="code-block" data-lang="json"><pre><code>' in html_out
