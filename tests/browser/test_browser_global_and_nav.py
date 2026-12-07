"""Playwright tests for global file:// contracts, dark flash, windowed nav, and responsive UI."""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests.browser.fixtures_sites import BrowserSites
from tests.browser.plugin import ContextFactory

pytestmark = pytest.mark.browser


def _bg_rgb(page: Any) -> tuple[int, int, int]:
    raw = page.evaluate("getComputedStyle(document.body).backgroundColor")
    parts = [int(x.strip()) for x in raw.split("(")[1].split(")")[0].split(",")[:3]]
    return parts[0], parts[1], parts[2]


@pytest.mark.browser_smoke
def test_global_file_uri_contracts_and_no_dark_flash(
    browser_engine: str,
    browser_sites: BrowserSites,
    make_ctx: ContextFactory,
) -> None:
    """Assert file:// isolation, zero console issues, zero CLS spikes, and dark-mode first-paint."""
    _ = browser_engine
    targets = [
        browser_sites.docs_out / "index.html",
        browser_sites.docs_out / "quickstart.html",
        browser_sites.mkdocs_out / "index.html",
        browser_sites.rich_out / "deep" / "nested" / "page.html",
    ]
    ctx, page, diag = make_ctx.new_page(viewport={"width": 1280, "height": 800})
    _ = ctx

    # Capture theme and body background color synchronously on DOMContentLoaded (pre-paint).
    page.add_init_script(
        """
        window.__md2sBoot = {};
        window.__md2sBoot.headTheme = document.documentElement
          ? (document.documentElement.dataset.theme || null)
          : null;
        document.addEventListener("DOMContentLoaded", () => {
          window.__md2sBoot.domTheme = document.documentElement.dataset.theme || null;
          window.__md2sBoot.domBg = getComputedStyle(document.body).backgroundColor;
        });
        """
    )

    for html_path in targets:
        page.goto(html_path.as_uri(), wait_until="load")
        assert page.title()
        dom_theme = page.evaluate("window.__md2sBoot.domTheme")
        assert dom_theme in ("light", "dark")

    # Toggle to dark mode, reload, and verify zero white flash at earliest paint hook.
    page.goto((browser_sites.docs_out / "index.html").as_uri(), wait_until="load")
    if page.evaluate("document.documentElement.dataset.theme") != "dark":
        page.locator("#theme-toggle").click()
    assert page.evaluate("document.documentElement.dataset.theme") == "dark"

    page.reload(wait_until="load")
    boot = page.evaluate("window.__md2sBoot")
    assert boot["domTheme"] == "dark"
    r, g, b = [int(x.strip()) for x in boot["domBg"].split("(")[1].split(")")[0].split(",")[:3]]
    assert max(r, g, b) < 60, f"Expected dark background before first paint, got {boot['domBg']}"

    # Verify zero unexpected layout shift across non-animated interaction settle.
    cls = page.evaluate(
        """
        () => new Promise(resolve => {
          let total = 0;
          if (
            !("PerformanceObserver" in window) ||
            !PerformanceObserver.supportedEntryTypes ||
            !PerformanceObserver.supportedEntryTypes.includes("layout-shift")
          ) {
            resolve(0);
            return;
          }
          try {
            const po = new PerformanceObserver((list) => {
              for (const entry of list.getEntries()) {
                if (!entry.hadRecentInput) total += entry.value;
              }
            });
            po.observe({ type: "layout-shift", buffered: true });
            setTimeout(() => { po.disconnect(); resolve(total); }, 150);
          } catch (e) { resolve(0); }
        })
        """
    )
    assert cls < 0.05, f"Unexpected cumulative layout shift: {cls}"
    diag.assert_clean()


def test_windowed_navigation_lazy_load_and_no_js(
    browser_engine: str,
    browser_sites: BrowserSites,
    make_ctx: ContextFactory,
) -> None:
    """Assert windowed nav ancestor, lazy nav-data.js, show-all, and no-JS reachability."""
    _ = browser_engine
    ctx, page, diag = make_ctx.new_page(viewport={"width": 1280, "height": 800})
    _ = ctx

    leaf = browser_sites.windowed_out / "alpha" / "sub" / "leaf.html"
    page.goto(leaf.as_uri(), wait_until="load")

    # Active page has aria-current="page" and ancestor <details> is open.
    current = page.locator(".sidebar-nav .nav-link[aria-current='page']")
    assert current.count() == 1
    assert "Alpha Deep Leaf" in (current.text_content() or "")
    assert page.evaluate("document.querySelectorAll('script[src*=\"nav-data.js\"]').length") == 0

    beta_details = (
        page.locator(".sidebar-nav details.nav-group")
        .filter(has=page.locator(":scope > summary", has_text="Beta"))
        .first
    )
    assert beta_details.count() == 1
    assert beta_details.get_attribute("open") is None
    assert beta_details.locator(":scope > ul.nav-list").count() == 0

    # Expanding collapsed beta loads assets/nav-data.js once and renders Beta children.
    beta_details.locator(":scope > summary").click(position={"x": 8, "y": 12})
    beta_details.locator(":scope > ul.nav-list").wait_for(state="attached", timeout=3000)
    assert "alpha/sub/leaf.html" in page.url
    assert page.evaluate("document.querySelectorAll('script[src*=\"nav-data.js\"]').length") == 1
    assert page.evaluate("Array.isArray(window.__MD2SITE_NAV__)")
    assert beta_details.locator("a.nav-link").count() >= 1

    # Expanding another directory reuses cached window.__MD2SITE_NAV__ (no second script load).
    gamma_details = (
        page.locator(".sidebar-nav details.nav-group")
        .filter(has=page.locator(":scope > summary", has_text="Gamma"))
        .first
    )
    if gamma_details.count() == 1 and gamma_details.get_attribute("open") is None:
        gamma_details.locator(":scope > summary").click(position={"x": 8, "y": 12})
        gamma_details.locator(":scope > ul.nav-list").wait_for(state="attached", timeout=3000)
    assert page.evaluate("document.querySelectorAll('script[src*=\"nav-data.js\"]').length") == 1

    # In the 300-page flat directory, "... more" expands all 300 siblings and is keyboard operable.
    page.goto((browser_sites.windowed_out / "flat300" / "p000.html").as_uri(), wait_until="load")
    more_link = page.locator(".sidebar-nav a.nav-more-link").first
    assert more_link.is_visible()
    flat_nav_id = more_link.get_attribute("data-nav-more")
    assert flat_nav_id
    more_link.focus()
    page.keyboard.press("Enter")
    page.wait_for_function(
        "(navId) => document.querySelectorAll("
        "`details[data-nav-id='${navId}'] > ul.nav-list > li`).length >= 300",
        arg=flat_nav_id,
    )
    focused_href = page.evaluate(
        "document.activeElement && document.activeElement.getAttribute('href')"
    )
    assert focused_href is not None
    diag.assert_clean()

    # With JS disabled, sidebar + synthetic directory index reaches all flat300 pages.
    nojs_ctx = make_ctx.new_context(
        java_script_enabled=False, viewport={"width": 1280, "height": 800}
    )
    nojs_page = nojs_ctx.new_page()
    nojs_diag = attach_from_page(nojs_page)
    nojs_page.goto(
        (browser_sites.windowed_out / "flat300" / "index.html").as_uri(), wait_until="load"
    )
    assert nojs_page.locator("a[href$='p299.html']").count() >= 1
    nojs_page.locator("a[href$='p299.html']").first.click()
    nojs_page.wait_for_url("**/p299.html", timeout=5000)
    assert "Flat Page 299" in (nojs_page.locator("h1").first.text_content() or "")
    nojs_diag.assert_clean()


def attach_from_page(page: Any) -> Any:
    from tests.browser.harness import attach_diagnostics

    return attach_diagnostics(page)


def test_theme_persist_mobile_drawer_and_print(
    browser_engine: str,
    browser_sites: BrowserSites,
    make_ctx: ContextFactory,
) -> None:
    """Assert theme persistence, 375px zero-overflow mobile drawer, and print chrome hiding."""
    _ = browser_engine
    ctx, page, diag = make_ctx.new_page(viewport={"width": 375, "height": 812})
    _ = ctx
    page.goto((browser_sites.docs_out / "index.html").as_uri(), wait_until="load")

    # Mobile overflow check
    overflow = page.evaluate(
        "document.documentElement.scrollWidth - document.documentElement.clientWidth"
    )
    assert overflow <= 1, f"Horizontal overflow on 375px viewport: {overflow}px"

    # Drawer open / close
    nav_btn = page.locator("#nav-toggle")
    sidebar = page.locator("#site-sidebar")
    assert nav_btn.is_visible()
    assert nav_btn.get_attribute("aria-expanded") == "false"
    nav_btn.click()
    assert nav_btn.get_attribute("aria-expanded") == "true"
    assert "is-open" in (sidebar.get_attribute("class") or "")
    page.keyboard.press("Escape")
    assert nav_btn.get_attribute("aria-expanded") == "false"

    # Print emulation hides chrome
    page.set_viewport_size({"width": 1280, "height": 800})
    page.emulate_media(media="print")
    assert not page.locator(".site-header").is_visible()
    assert not page.locator(".sidebar").is_visible()
    assert not page.locator(".site-footer").is_visible()
    page.emulate_media(media="screen")

    # Theme persistence across reload
    before = page.evaluate("document.documentElement.dataset.theme")
    page.locator("#theme-toggle").click()
    after = page.evaluate("document.documentElement.dataset.theme")
    assert after != before
    stored = json.loads(json.dumps(page.evaluate("localStorage.getItem('md2site-theme')")))
    assert stored == after
    page.reload(wait_until="load")
    assert page.evaluate("document.documentElement.dataset.theme") == after
    assert _bg_rgb(page) != ((255, 255, 255) if after == "dark" else (11, 15, 25))
    diag.assert_clean()


def test_imported_nav_section_and_expansion(
    browser_engine: str,
    browser_sites: BrowserSites,
    make_ctx: ContextFactory,
) -> None:
    """Assert imported nav renders imported order, section pages link cleanly, and groups expand."""
    _ = browser_engine
    ctx, page, diag = make_ctx.new_page(viewport={"width": 1280, "height": 800})
    _ = ctx
    page.goto((browser_sites.nav_import_out / "zebra.html").as_uri(), wait_until="load")

    nav = page.locator('nav[aria-label="Documentation"]')
    labels = [txt.strip() for txt in nav.locator("a.nav-link").all_inner_texts() if txt.strip()]
    assert labels.index("First Stop") < labels.index("Second Stop")
    assert nav.locator('a[aria-current="page"]').inner_text().strip() == "First Stop"

    # Toggle collapsed 'Other pages' group and confirm unlisted page link becomes visible
    other_details = nav.locator("details:has(summary:has-text('Other pages'))")
    assert other_details.get_attribute("open") is None
    other_details.locator("summary").first.click()
    assert other_details.get_attribute("open") is not None
    assert other_details.locator("a:has-text('Unlisted Extra')").is_visible()

    # Click synthetic section page link ('Guide Section') -> lands on guide/index.html
    nav.locator('a.nav-link:has-text("Guide Section")').first.click()
    page.wait_for_load_state("load")
    assert page.locator("h1").inner_text().strip().startswith("Guide Section")

    # Follow child page link ('Setup Step') -> group open + aria-current set on child
    nav.locator('a.nav-link:has-text("Setup Step")').first.click()
    page.wait_for_load_state("load")
    assert page.locator("h1").inner_text().strip().startswith("Guide Setup")
    assert nav.locator('a[aria-current="page"]').inner_text().strip() == "Setup Step"
    guide_details = nav.locator("details:has(a:has-text('Guide Section'))")
    assert guide_details.get_attribute("open") is not None
    diag.assert_clean()
