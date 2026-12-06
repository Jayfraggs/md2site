"""Optional headless Chromium browser smoke tests over file:// URLs (Prompt 21 Task 5)."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

import pytest

from md2site.build import run_pipeline
from md2site.config import Config

pytestmark = pytest.mark.browser


def _ensure_playwright_chromium():
    playwright_sync = pytest.importorskip(
        "playwright.sync_api",
        reason="Playwright not installed (install optional extra '.[browser]')",
    )
    return playwright_sync.sync_playwright


def test_browser_file_uri_smoke(tmp_path: Path) -> None:
    sync_playwright = _ensure_playwright_chromium()

    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    nested = docs / "a" / "b" / "c"
    nested.mkdir(parents=True)
    (docs / "assets").mkdir()

    # Copy real tiny raster/vector asset if available in docs/assets, or write minimal SVG
    svg_asset = docs / "assets" / "logo.svg"
    svg_asset.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32">'
        '<rect width="32" height="32" fill="#0ea5e9"/></svg>\n',
        encoding="utf-8",
    )

    (docs / "index.md").write_text(
        "# Home Page\n\n"
        "Searchable phrase: **AlphaKiloZulu**.\n\n"
        "See [Deep Leaf](a/b/c/leaf.md).\n\n"
        '=== "Linux"\n'
        "    Linux body A.\n\n"
        '=== "macOS"\n'
        "    macOS body A.\n\n"
        "Between.\n\n"
        '=== "Linux"\n'
        "    Linux body B.\n\n"
        '=== "macOS"\n'
        "    macOS body B.\n\n"
        "Formula $E = mc^2$ and display:\n\n"
        "$$\n\\nabla \\cdot \\mathbf{E} = \\frac{\\rho}{\\varepsilon_0}\n$$\n\n"
        "```mermaid\nflowchart LR\n  A[Start] --> B[End]\n```\n",
        encoding="utf-8",
    )
    (nested / "leaf.md").write_text(
        "# Deep Leaf Page\n\n"
        "![Logo](../../../assets/logo.svg)\n\n"
        "Back [Home](../../../index.md).\n",
        encoding="utf-8",
    )

    cfg = Config(site_title="Browser Smoke", docs_dir=docs, output_dir=out, repo_root=tmp_path)
    res = run_pipeline(cfg, write=True)
    assert not any(d.level == "error" for d in res.diagnostics)

    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(headless=True)
            except Exception as exc:
                pytest.skip(
                    f"Chromium browser binary not available ({exc}); run "
                    "`python -m playwright install chromium`"
                )
                return

            try:
                context = browser.new_context(viewport={"width": 1280, "height": 800})
                page = context.new_page()

                console_errors: list[str] = []
                page_errors: list[str] = []
                non_file_requests: list[str] = []

                page.on(
                    "console",
                    lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
                )
                page.on("pageerror", lambda err: page_errors.append(str(err)))
                page.on(
                    "request",
                    lambda req: (
                        non_file_requests.append(req.url)
                        if not req.url.startswith(("file://", "data:", "blob:"))
                        else None
                    ),
                )

                # 1. Load index.html via file://
                page.goto((out / "index.html").as_uri(), wait_until="load")
                assert page.title()

                # 2. Check Mermaid rendered an <svg> and KaTeX rendered <math> (MathML-only)
                svg_count = page.locator("svg").count()
                assert svg_count >= 1, "Expected Mermaid SVG output on index page"
                assert page.locator(".math[data-rendered='true'] math").count() >= 2

                # 2b. Content tabs keyboard nav, cross-group sync, and print mode
                first_tabs = page.locator(".tabs").first
                first_linux = first_tabs.locator('.tab:has-text("Linux")')
                first_linux.focus()
                page.keyboard.press("ArrowRight")
                second_macos = page.locator(".tabs").nth(1).locator('.tab:has-text("macOS")')
                assert second_macos.get_attribute("aria-selected") == "true"
                assert page.locator(".tab-panel:has-text('macOS body B.')").is_visible()
                assert not page.locator(".tab-panel:has-text('Linux body B.')").is_visible()

                # Print CSS expands all tab panels and hides tab list
                page.emulate_media(media="print")
                assert page.locator(".tab-panel:has-text('Linux body A.')").is_visible()
                assert page.locator(".tab-panel:has-text('macOS body A.')").is_visible()
                page.emulate_media(media="screen")

                # 3. Ctrl+K and / search shortcuts & timing
                page.keyboard.press("Control+k")
                modal = page.locator(".search-modal")
                modal.wait_for(state="visible", timeout=2000)
                t0 = time.perf_counter()
                search_input = modal.locator("input[type='search'], input").first
                search_input.fill("AlphaKiloZulu")
                modal.get_by_text("Home Page").first.wait_for(state="visible", timeout=2000)
                assert time.perf_counter() - t0 < 1.0
                page.keyboard.press("Escape")

                # Re-open with / shortcut outside inputs
                page.locator("h1").first.click()
                page.keyboard.press("/")
                modal.wait_for(state="visible", timeout=2000)
                page.keyboard.press("Escape")

                # 3b. Heading # anchor copy announcement
                page.locator(".doc-article a.anchor").first.click()
                page.wait_for_function(
                    "document.getElementById('a11y-announcer').textContent === 'Link copied'"
                )

                # 4. Theme toggle persistence via pre-paint data-theme script
                before_theme = page.evaluate("document.documentElement.dataset.theme")
                page.locator("#theme-toggle").click()
                after_theme = page.evaluate("document.documentElement.dataset.theme")
                assert after_theme != before_theme
                page.reload(wait_until="domcontentloaded")
                reloaded_theme = page.evaluate("document.documentElement.dataset.theme")
                assert reloaded_theme == after_theme

                # 5. Depth >= 3 asset, lightbox dialog, and CSS check (Leaf has no math)
                leaf_url = (out / "a" / "b" / "c" / "leaf.html").as_uri()
                page.goto(leaf_url, wait_until="load")
                img_ok = page.evaluate(
                    "Array.from(document.images).every(img => img.complete && img.naturalWidth > 0)"
                )
                assert img_ok, "Depth >= 3 image failed to load over file://"
                stylesheets_loaded = page.evaluate("Array.from(document.styleSheets).length >= 2")
                assert stylesheets_loaded

                # Lightbox open & Escape close
                page.locator(".doc-article img.md2s-zoomable").first.click()
                lb = page.locator("dialog.md2s-lightbox")
                lb.wait_for(state="visible", timeout=2000)
                page.keyboard.press("Escape")
                assert page.evaluate("!document.querySelector('dialog.md2s-lightbox').open")

                # 6. Mobile 375px viewport horizontal overflow audit
                page.set_viewport_size({"width": 375, "height": 812})
                page.goto((out / "index.html").as_uri(), wait_until="load")
                overflow = page.evaluate(
                    "document.documentElement.scrollWidth - document.documentElement.clientWidth"
                )
                assert overflow <= 2, f"Horizontal overflow on 375px viewport: {overflow}px"

                # 7. No-JS progressive fallback shows stacked tab panels and monospace TeX source
                nojs_ctx = browser.new_context(java_script_enabled=False)
                try:
                    nojs_page = nojs_ctx.new_page()
                    nojs_page.goto((out / "index.html").as_uri(), wait_until="load")
                    assert nojs_page.locator(".tab-panel:has-text('Linux body A.')").is_visible()
                    assert nojs_page.locator(".tab-panel:has-text('macOS body A.')").is_visible()
                    assert nojs_page.locator(".math.math-inline:has-text('E = mc^2')").is_visible()
                finally:
                    nojs_ctx.close()

                assert not non_file_requests, (
                    f"Non-file network requests detected: {non_file_requests}"
                )
                assert not page_errors, f"Uncaught page errors: {page_errors}"
                assert not console_errors, f"Browser console errors: {console_errors}"
            finally:
                browser.close()
    finally:
        shutil.rmtree(out, ignore_errors=True)
