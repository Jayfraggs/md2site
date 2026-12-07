"""Playwright tests for sharded search, lightbox dialog, tabs, KaTeX MathML, Mermaid, and Copy."""

from __future__ import annotations

import contextlib
import math
from typing import Any

import pytest

from tests.browser.fixtures_sites import BrowserSites
from tests.browser.harness import attach_diagnostics
from tests.browser.plugin import ContextFactory
from tests.search_ref import search_entries as ref_search_entries

pytestmark = pytest.mark.browser


def _relative_luminance(rgb: tuple[int, int, int]) -> float:
    def _chan(c: int) -> float:
        s = c / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = (_chan(rgb[0]), _chan(rgb[1]), _chan(rgb[2]))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _parse_rgb(raw: str) -> tuple[int, int, int]:
    inner = raw.split("(")[1].split(")")[0]
    parts = [int(float(x.strip())) for x in inner.split(",")[:3]]
    return parts[0], parts[1], parts[2]


def _contrast_ratio(fg: tuple[int, int, int], bg: tuple[int, int, int]) -> float:
    l1 = _relative_luminance(fg)
    l2 = _relative_luminance(bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.browser_smoke
def test_sharded_search_file_uri_and_scorer_parity(
    browser_engine: str,
    browser_sites: BrowserSites,
    make_ctx: ContextFactory,
) -> None:
    """Assert sharded search loading, >=20 queries parity, keyboard navigation, and error state."""
    _ = browser_engine
    ctx, page, diag = make_ctx.new_page(viewport={"width": 1280, "height": 800})
    _ = ctx

    page.goto((browser_sites.sharded_out / "index.html").as_uri(), wait_until="load")

    # Ctrl+K opens modal cleanly with proper ARIA roles and labels
    page.keyboard.press("Control+k")
    modal = page.locator(".search-modal")
    modal.wait_for(state="visible", timeout=3000)
    assert modal.get_attribute("role") == "dialog"
    assert modal.get_attribute("aria-modal") == "true"
    assert modal.get_attribute("aria-labelledby") == "search-modal-title"
    search_input = modal.locator("#search-input")
    assert search_input.get_attribute("role") == "combobox"
    assert search_input.get_attribute("aria-controls") == "search-results"
    assert modal.locator("#search-results").get_attribute("role") == "listbox"

    # Wait for all body shards to finish loading (>= 2 shards)
    page.wait_for_function(
        "() => window.__MD2SITE_META__ && window.__MD2SITE_SHARDS__ && "
        "Object.keys(window.__MD2SITE_SHARDS__).length >= window.__MD2SITE_META__.shards"
    )
    shard_count = page.evaluate("Object.keys(window.__MD2SITE_SHARDS__).length")
    shard_script_tags = page.evaluate(
        "document.querySelectorAll('script[src*=\"search-body-\"]').length"
    )
    assert shard_count >= 2 and shard_script_tags >= 2, (
        f"Expected >= 2 body shards loaded, got shards={shard_count}, scripts={shard_script_tags}"
    )

    # 22 queries compared between live JS DOM results and Python reference scorer
    queries = [
        "AlphaZuluBeacon",
        "ShardZeroCobaltToken",
        "ShardOneAmberSignal",
        "ShardTwoEmeraldMarker",
        "Emerald SubAnchor",
        "Page 0500",
        "Page 0880",
        "networking",
        "sockets",
        "tls handshake",
        "btree",
        "write-ahead logging",
        "worksteal",
        "dominator tree",
        "seccomp",
        "capability tokens",
        "quantum",
        "shard-one",
        "shard-two",
        "Page 000",
        "sandbox",
        "zzzznomatch999",
    ]
    index_entries: list[dict[str, Any]] = page.evaluate("window.__MD2SITE_INDEX__")
    for q in queries:
        search_input.fill(q)
        dom_urls: list[str] = page.evaluate(
            """
            () => Array.from(document.querySelectorAll('#search-results a.search-result-link'))
                .slice(0, 5)
                .map(a => a.getAttribute('href').replace(/^(\\.\\/|\\.\\.\\/)+/, ''))
            """
        )
        expected = [item["url"] for item in ref_search_entries(index_entries, q, limit=10)[:5]]
        assert dom_urls == expected, (
            f"Parity mismatch for query {q!r}: js={dom_urls} vs py={expected}"
        )

    # Keyboard Up/Down, focus trap Tab/Shift+Tab, Esc focus restore
    search_input.fill("networking")
    page.wait_for_function("document.querySelectorAll('#search-results [role=option]').length >= 2")
    assert (
        page.locator("#search-results [role='option']").nth(0).get_attribute("aria-selected")
        == "true"
    )
    page.keyboard.press("ArrowDown")
    assert (
        page.locator("#search-results [role='option']").nth(1).get_attribute("aria-selected")
        == "true"
    )
    page.keyboard.press("ArrowUp")
    assert (
        page.locator("#search-results [role='option']").nth(0).get_attribute("aria-selected")
        == "true"
    )

    # Focus trap inside dialog (input -> closeBtn -> result links -> wraps to input)
    page.keyboard.press("Tab")
    assert page.evaluate(
        "document.activeElement && document.activeElement.className === 'search-close'"
    )
    max_steps = page.locator("#search-results a.search-result-link").count() + 5
    wrapped = False
    for _ in range(max_steps):
        page.keyboard.press("Tab")
        assert page.evaluate(
            "document.querySelector('.search-modal').contains(document.activeElement)"
        )
        if page.evaluate("document.activeElement && document.activeElement.id === 'search-input'"):
            wrapped = True
            break
    assert wrapped, "Focus did not wrap back to #search-input inside search modal"
    page.keyboard.press("Shift+Tab")
    assert page.evaluate("document.querySelector('.search-modal').contains(document.activeElement)")

    # Esc restores focus to search trigger when opened via button
    page.keyboard.press("Escape")
    modal.wait_for(state="hidden", timeout=2000)
    page.locator("#search-open").click()
    modal.wait_for(state="visible", timeout=2000)
    page.keyboard.press("Escape")
    assert page.evaluate("document.activeElement && document.activeElement.id === 'search-open'")

    # Enter navigates to selected search result
    page.locator("#search-open").click()
    search_input.fill("ShardTwoEmeraldMarker")
    page.wait_for_function("document.querySelectorAll('#search-results [role=option]').length >= 1")
    search_input.press("Enter")
    page.wait_for_url("**/page_0880.html", timeout=5000)
    diag.assert_clean()


def test_sharded_search_meta_before_body_and_shard_failure(
    browser_engine: str,
    browser_sites: BrowserSites,
    make_ctx: ContextFactory,
    tmp_path: Any,
) -> None:
    """Assert meta results render and missing body shard surfaces visible error state on file://."""
    import shutil

    _ = browser_engine
    broken_out = tmp_path / "sharded_broken"
    shutil.copytree(browser_sites.sharded_out, broken_out)
    missing_shard = broken_out / "assets" / "search-body-1.js"
    assert missing_shard.exists()
    missing_shard.unlink()

    ctx, page, diag = make_ctx.new_page(
        allow_blocked=("ERR_FILE_NOT_FOUND", "search-body-1.js", "Failed to load"),
        viewport={"width": 1280, "height": 800},
    )
    _ = ctx

    page.goto((broken_out / "index.html").as_uri(), wait_until="load")
    page.locator("#search-open").click()
    page.locator(".search-modal").wait_for(state="visible", timeout=3000)

    # Meta title query works even when shard 1 failed to load
    search_input = page.locator("#search-input")
    search_input.fill("Page 0880")
    page.wait_for_function("document.querySelectorAll('#search-results [role=option]').length >= 1")

    # Visible error indicator surfaces in #search-status
    status = page.locator("#search-status")
    page.wait_for_function(
        "() => { const s = document.getElementById('search-status'); "
        "return s && s.getAttribute('data-shard-error') === 'true' && "
        "/failed|error|incomplete/i.test(s.textContent || ''); }",
        timeout=3000,
    )
    assert any(
        w in (status.text_content() or "").lower() for w in ("error", "failed", "incomplete")
    )
    assert not diag.page_errors


@pytest.mark.browser_smoke
def test_content_tabs_keyboard_sync_persistence_nojs_print(
    browser_engine: str,
    browser_sites: BrowserSites,
    make_ctx: ContextFactory,
) -> None:
    """Assert roving tabindex, Arrow/Home/End, sync, persistence, no-JS, and print expansion."""
    _ = browser_engine
    ctx, page, diag = make_ctx.new_page(viewport={"width": 1280, "height": 800})
    _ = ctx
    page.goto((browser_sites.rich_out / "index.html").as_uri(), wait_until="load")

    first = page.locator(".tabs").nth(0)
    second = page.locator(".tabs").nth(1)
    t_linux = first.locator('.tab:has-text("Linux")')
    t_macos = first.locator('.tab:has-text("macOS")')
    t_win = first.locator('.tab:has-text("Windows")')

    assert t_linux.get_attribute("tabindex") == "0"
    assert t_macos.get_attribute("tabindex") == "-1"
    t_linux.focus()
    page.keyboard.press("End")
    assert t_win.get_attribute("aria-selected") == "true"
    assert t_win.get_attribute("tabindex") == "0"
    assert second.locator('.tab:has-text("Windows")').get_attribute("aria-selected") == "true"

    page.keyboard.press("Home")
    assert t_linux.get_attribute("aria-selected") == "true"
    page.keyboard.press("ArrowRight")
    assert t_macos.get_attribute("aria-selected") == "true"
    assert second.locator('.tab:has-text("macOS")').get_attribute("aria-selected") == "true"
    page.keyboard.press("ArrowLeft")
    assert t_linux.get_attribute("aria-selected") == "true"
    page.keyboard.press("ArrowRight")
    assert t_macos.get_attribute("aria-selected") == "true"

    # Persistence across reload
    assert page.evaluate("localStorage.getItem('md2site-tabs')") == "macOS"
    page.reload(wait_until="load")
    assert first.locator('.tab:has-text("macOS")').get_attribute("aria-selected") == "true"
    assert second.locator('.tab:has-text("macOS")').get_attribute("aria-selected") == "true"

    # Print emulation expands all panels
    page.emulate_media(media="print")
    assert first.locator(".tab-panel:has-text('Linux setup steps A.')").is_visible()
    assert first.locator(".tab-panel:has-text('macOS setup steps A.')").is_visible()
    assert first.locator(".tab-panel:has-text('Windows setup steps A.')").is_visible()
    assert not first.locator(".tabs-list").is_visible()
    page.emulate_media(media="screen")
    diag.assert_clean()

    # No-JS fallback shows all panels with labels
    nojs_ctx = make_ctx.new_context(
        java_script_enabled=False, viewport={"width": 1280, "height": 800}
    )
    nojs_page = nojs_ctx.new_page()
    nojs_diag = attach_diagnostics(nojs_page)
    nojs_page.goto((browser_sites.rich_out / "index.html").as_uri(), wait_until="load")
    assert (
        nojs_page.locator(".tabs")
        .first.locator(".tab-panel:has-text('Linux setup steps A.')")
        .is_visible()
    )
    assert (
        nojs_page.locator(".tabs")
        .first.locator(".tab-panel:has-text('Windows setup steps A.')")
        .is_visible()
    )
    nojs_diag.assert_clean()


def test_lightbox_dialog_behavior(
    browser_engine: str,
    browser_sites: BrowserSites,
    make_ctx: ContextFactory,
) -> None:
    """Assert lightbox click/Enter, Esc/backdrop close, focus restore, Tab trap, and opt-outs."""
    _ = browser_engine
    ctx, page, diag = make_ctx.new_page(viewport={"width": 1280, "height": 800})
    _ = ctx
    page.goto((browser_sites.rich_out / "index.html").as_uri(), wait_until="load")

    zoomable = page.locator(".doc-article img.md2s-zoomable").first
    dlg = page.locator("dialog.md2s-lightbox")

    # Click opens dialog and sets caption from alt
    zoomable.click()
    dlg.wait_for(state="visible", timeout=2000)
    assert "Architecture diagram alt text" in (
        dlg.locator(".md2s-lightbox-caption").text_content() or ""
    )

    # Tab stays inside modal dialog
    page.keyboard.press("Tab")
    assert page.evaluate(
        "document.querySelector('dialog.md2s-lightbox').contains(document.activeElement)"
    )

    # Esc closes and restores focus to triggering image
    page.keyboard.press("Escape")
    assert not page.evaluate("document.querySelector('dialog.md2s-lightbox').open")
    assert page.evaluate(
        "document.activeElement === document.querySelector('.doc-article img.md2s-zoomable')"
    )

    # Enter on focused image re-opens dialog, backdrop click closes it
    page.keyboard.press("Enter")
    dlg.wait_for(state="visible", timeout=2000)
    page.mouse.click(2, 2)
    assert not page.evaluate("document.querySelector('dialog.md2s-lightbox').open")

    # .no-lightbox image does not open lightbox
    no_lb = page.locator(".doc-article img.no-lightbox").first
    assert "md2s-zoomable" not in (no_lb.get_attribute("class") or "")
    no_lb.click()
    assert not page.evaluate("document.querySelector('dialog.md2s-lightbox').open")

    # Image inside link navigates instead of opening lightbox
    page.locator(".doc-article a > img").first.click()
    page.wait_for_url("**/other.html", timeout=5000)
    diag.assert_clean()


def test_katex_mathml_layout_and_contrast(
    browser_engine: str,
    browser_sites: BrowserSites,
    make_ctx: ContextFactory,
) -> None:
    """Assert KaTeX MathML output, inline baseline, display scroll, and dark-mode contrast."""
    _ = browser_engine
    ctx, page, diag = make_ctx.new_page(viewport={"width": 1280, "height": 800})
    _ = ctx
    page.goto((browser_sites.math_out / "index.html").as_uri(), wait_until="load")
    page.wait_for_function("document.querySelectorAll('.math:not([data-rendered])').length === 0")

    math_nodes = page.locator(".math")
    assert math_nodes.count() >= 4
    assert page.locator(".math[data-rendered='true'] math").count() == math_nodes.count()

    # Inline math has non-zero bounding box and sits on paragraph text baseline tolerance
    inline_metrics = page.evaluate(
        """
        () => {
          const p = document.querySelector('.doc-article p');
          const m = p.querySelector('.math-inline math');
          const rM = m.getBoundingClientRect();
          const range = document.createRange();
          range.selectNodeContents(p.firstChild);
          const rT = range.getBoundingClientRect();
          return {
            w: rM.width, h: rM.height,
            mMid: (rM.top + rM.bottom)/2, tMid: (rT.top + rT.bottom)/2
          };
        }
        """
    )
    assert inline_metrics["w"] > 5 and inline_metrics["h"] > 5
    assert abs(inline_metrics["mMid"] - inline_metrics["tMid"]) <= 12.0, inline_metrics

    # Display math centred; wide display math scrolls locally without page overflow
    display_check = page.evaluate(
        """
        () => {
          const displays = document.querySelectorAll('.math-display');
          const shortBox = displays[0].getBoundingClientRect();
          const shortMath = displays[0].querySelector('math').getBoundingClientRect();
          const wideEl = displays[1];
          return {
            shortLeftMargin: shortMath.left - shortBox.left,
            shortRightMargin: shortBox.right - shortMath.right,
            wideScrollW: wideEl.scrollWidth,
            wideClientW: wideEl.clientWidth,
            docScrollW: document.documentElement.scrollWidth,
            docClientW: document.documentElement.clientWidth,
          };
        }
        """
    )
    assert math.isclose(
        display_check["shortLeftMargin"], display_check["shortRightMargin"], abs_tol=25.0
    ), display_check
    assert display_check["wideScrollW"] > display_check["wideClientW"], display_check
    assert display_check["docScrollW"] <= display_check["docClientW"] + 1, display_check

    # Dark mode computed math contrast >= 4.5:1
    if page.evaluate("document.documentElement.dataset.theme") != "dark":
        page.locator("#theme-toggle").click()
    colors = page.evaluate(
        """
        () => {
          const m = document.querySelector('.math-inline math');
          return {
            fg: getComputedStyle(m).color,
            bg: getComputedStyle(document.body).backgroundColor,
          };
        }
        """
    )
    ratio = _contrast_ratio(_parse_rgb(colors["fg"]), _parse_rgb(colors["bg"]))
    assert ratio >= 4.5, f"Dark mode math contrast too low: {ratio:.2f} ({colors})"
    diag.assert_clean()


def test_mermaid_and_copy_button(
    browser_engine: str,
    browser_sites: BrowserSites,
    make_ctx: ContextFactory,
) -> None:
    """Assert Mermaid theme re-render and Copy button omitting .code-ln line numbers."""
    ctx, page, diag = make_ctx.new_page(viewport={"width": 1280, "height": 800})
    if browser_engine == "chromium":
        with contextlib.suppress(Exception):
            ctx.grant_permissions(["clipboard-read", "clipboard-write"])

    page.goto((browser_sites.rich_out / "index.html").as_uri(), wait_until="load")

    # Mermaid SVG renders and re-renders on theme change
    page.locator(".mermaid-rendered svg").first.wait_for(state="visible", timeout=5000)
    first_svg = page.locator(".mermaid-rendered").first.inner_html()
    page.locator("#theme-toggle").click()
    page.wait_for_function(
        "(prev) => { const el = document.querySelector('.mermaid-rendered svg'); "
        "return el && el.parentElement.innerHTML !== prev; }",
        arg=first_svg,
    )

    # Intercept clipboard/execCommand cleanly for cross-browser verification
    page.evaluate(
        """
        () => {
          window.__copiedText = null;
          if (navigator.clipboard && navigator.clipboard.writeText) {
            const origWrite = navigator.clipboard.writeText.bind(navigator.clipboard);
            navigator.clipboard.writeText = (txt) => {
              window.__copiedText = txt;
              return origWrite(txt).catch(() => {});
            };
          }
          const origExec = document.execCommand ? document.execCommand.bind(document) : null;
          document.execCommand = (cmd) => {
            const active = document.activeElement;
            if (cmd === 'copy' && active && active.tagName === 'TEXTAREA') {
              window.__copiedText = active.value;
              return true;
            }
            return origExec ? origExec(cmd) : false;
          };
        }
        """
    )
    copy_btn = page.locator(".code-block .copy-btn").first
    copy_btn.click(force=True)
    page.wait_for_function("window.__copiedText !== null", timeout=3000)
    copied = page.evaluate("window.__copiedText")
    assert "def greet(" in copied
    assert 'print(greet("world"))' in copied
    assert not copied.lstrip().startswith("1")
    assert "\n2" not in copied and "\n3" not in copied
    diag.assert_clean()


def test_mdx_tabs_and_include_interaction(
    browser_engine: str,
    browser_sites: BrowserSites,
    make_ctx: ContextFactory,
) -> None:
    """Assert .mdx Docusaurus <Tabs> and {{#include}} work interactively over file://."""
    _ = browser_engine
    ctx, page, diag = make_ctx.new_page(viewport={"width": 1280, "height": 800})
    _ = ctx
    page.goto((browser_sites.rich_out / "mdx_guide.html").as_uri(), wait_until="load")

    article_txt = page.locator(".doc-article").inner_text()
    assert "import Tabs" not in article_txt
    assert "<Tabs>" not in article_txt
    assert "{{#include" not in article_txt
    assert "Included from snippet" in article_txt

    t_npm = page.locator('.tabs .tab:has-text("npm")')
    t_yarn = page.locator('.tabs .tab:has-text("yarn")')
    assert t_npm.get_attribute("aria-selected") == "true"
    assert t_yarn.get_attribute("aria-selected") == "false"

    t_yarn.click()
    assert t_yarn.get_attribute("aria-selected") == "true"
    assert page.locator(".tabs .tab-panel:has-text('yarn add md2site')").is_visible()
    assert (
        page.locator('.mdx-component[data-component="Badge"]').get_attribute("data-prop-text")
        == "v2"
    )
    diag.assert_clean()
