"""Browser security verification for html_policy: sanitize across engines."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import pytest

from md2site.build import run_pipeline
from md2site.config import Config, MathConfig
from tests.browser.plugin import ContextFactory
from tests.test_sanitize import XSS_VECTORS

pytestmark = pytest.mark.browser


def _make_png(width: int = 32, height: int = 32) -> bytes:
    def _chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack("!I", len(data))
            + tag
            + data
            + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\x7c\x3a\xed" * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(raw))
        + _chunk(b"IEND", b"")
    )


_TEST_PNG = _make_png(32, 32)


def test_sanitized_xss_corpus_never_executes_in_browser(
    browser_engine: str,
    make_ctx: ContextFactory,
    tmp_path: Path,
) -> None:
    _ = browser_engine
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    docs.mkdir(exist_ok=True)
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


def test_csp_allows_interactive_features_across_engines(
    browser_engine: str,
    make_ctx: ContextFactory,
    tmp_path: Path,
) -> None:
    _ = browser_engine
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    docs.mkdir(exist_ok=True)
    (docs / "pic.png").write_bytes(_TEST_PNG)
    (docs / "index.md").write_text(
        "# Interactive CSP Check\n\n"
        "Searchable keyword: `obsidian-lighthouse`.\n\n"
        "![Pic](pic.png)\n\n"
        "Inline math $\\R$ and display math:\n\n$$E = mc^2$$\n\n"
        '=== "Alpha"\n\n    First tab content\n\n'
        '=== "Beta"\n\n    Second tab content\n\n'
        "```mermaid\ngraph LR\n  A-->B\n```\n",
        encoding="utf-8",
    )

    cfg = Config(
        docs_dir=docs,
        output_dir=out,
        repo_root=tmp_path,
        csp=True,
        mermaid=True,
        math=MathConfig(enabled=True, macros={"\\R": "\\mathbb{R}"}),
    )
    run_pipeline(cfg, write=True)

    _, page, _ = make_ctx.new_page(viewport={"width": 1280, "height": 800})
    page_errors: list[str] = []
    page.on("pageerror", lambda err: page_errors.append(str(err)))

    page.goto((out / "index.html").as_uri(), wait_until="load")
    assert page_errors == []

    # 1. Image loads under img-src 'self' data: on file:// and opens lightbox.
    assert page.evaluate("document.querySelector('article img')?.naturalWidth") == 32
    page.locator("article img").first.click()
    assert page.locator("dialog.md2s-lightbox[open]").count() == 1
    page.keyboard.press("Escape")

    # 2. Content tabs work.
    beta_btn = page.get_by_role("tab", name="Beta")
    beta_btn.click()
    assert beta_btn.get_attribute("aria-selected") == "true"

    # 3. KaTeX MathML and Mermaid SVG render.
    page.wait_for_function("document.querySelectorAll('.mermaid-rendered svg').length >= 1")
    assert page.locator("math").count() >= 2

    # 4. Offline search works.
    page.locator("#search-open").click()
    page.locator("#search-input").fill("obsidian-lighthouse")
    page.wait_for_function("document.querySelectorAll('#search-results a').length >= 1")


def test_csp_blocks_untrusted_xss_even_with_html_policy_allow(
    browser_engine: str,
    make_ctx: ContextFactory,
    tmp_path: Path,
) -> None:
    _ = browser_engine
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    docs.mkdir(exist_ok=True)
    body = "\n\n".join(f"### V{i}\n\n{vec}" for i, vec in enumerate(XSS_VECTORS))
    (docs / "index.md").write_text(f"# CSP Blocks Raw XSS\n\n{body}\n", encoding="utf-8")

    cfg = Config(docs_dir=docs, output_dir=out, repo_root=tmp_path, html_policy="allow", csp=True)
    run_pipeline(cfg, write=True)

    ctx, page, _ = make_ctx.new_page(viewport={"width": 1280, "height": 800})
    ctx.add_init_script("window.__xss = 0;")
    dialogs: list[str] = []
    page.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))

    page.goto((out / "index.html").as_uri(), wait_until="load")
    assert page.evaluate("window.__xss") == 0
    assert dialogs == []
