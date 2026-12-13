"""Browser security verification for html_policy: sanitize across engines."""

from __future__ import annotations

from pathlib import Path

import pytest

from md2site.build import run_pipeline
from md2site.config import Config
from tests.browser.plugin import ContextFactory
from tests.test_sanitize import XSS_VECTORS

pytestmark = pytest.mark.browser


def test_sanitized_xss_corpus_never_executes_in_browser(
    browser_engine: str,
    make_ctx: ContextFactory,
    tmp_path: Path,
) -> None:
    _ = browser_engine
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    docs.mkdir()
    body = "\n\n".join(f"### V{i}\n\n{vec}" for i, vec in enumerate(XSS_VECTORS))
    (docs / "index.md").write_text(f"# Security Check\n\n{body}\n", encoding="utf-8")

    cfg = Config(docs_dir=docs, output_dir=out, repo_root=tmp_path, html_policy="sanitize")
    run_pipeline(cfg, write=True)

    ctx, page, _ = make_ctx.new_page(viewport={"width": 1280, "height": 800})
    ctx.add_init_script("window.__xss = 0;")
    dialogs: list[str] = []
    page.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))

    page.goto((out / "index.html").as_uri(), wait_until="load")
    assert page.evaluate("window.__xss") == 0
    assert dialogs == []
    assert page.locator("article script").count() == 0
