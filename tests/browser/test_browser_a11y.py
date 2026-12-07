"""Automated axe-core accessibility audits across 6 representative pages and both themes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.browser.fixtures_sites import BrowserSites
from tests.browser.harness import ARTIFACT_DIR, AXE_MIN_JS_PATH
from tests.browser.plugin import ContextFactory

pytestmark = pytest.mark.browser

_REPO_ROOT = Path(__file__).resolve().parents[2]
_WAIVERS_PATH = _REPO_ROOT / "tests" / "browser" / "axe_waivers.json"


def _load_waivers() -> dict[tuple[str, str], dict[str, str]]:
    if not _WAIVERS_PATH.exists():
        return {}
    data = json.loads(_WAIVERS_PATH.read_text(encoding="utf-8"))
    out: dict[tuple[str, str], dict[str, str]] = {}
    for item in data.get("waivers", []):
        out[(item["rule"], item.get("page", "*"))] = item
    return out


def _run_axe_on_page(page: Any, axe_src: str) -> dict[str, Any]:
    page.add_script_tag(content=axe_src)
    return page.evaluate("() => axe.run(document, { resultTypes: ['violations'] })")


def _make_404_route_handler(base: str, root: Path):
    def _handler(route: Any) -> None:
        url = str(route.request.url)
        if url.startswith(base):
            rel = url[len(base) :].lstrip("/")
            target = (root / rel).resolve()
            if root.resolve() in target.parents and target.is_file():
                suffix = target.suffix.lower()
                ctype = {
                    ".css": "text/css; charset=utf-8",
                    ".js": "application/javascript; charset=utf-8",
                    ".svg": "image/svg+xml",
                    ".html": "text/html; charset=utf-8",
                }.get(suffix, "application/octet-stream")
                route.fulfill(status=200, content_type=ctype, body=target.read_bytes())
                return
        route.abort("blockedbyclient")

    return _handler


def test_axe_accessibility_six_pages_two_themes(
    browser_engine: str,
    browser_sites: BrowserSites,
    make_ctx: ContextFactory,
) -> None:
    """Run axe-core on 6 pages in light/dark themes plus mobile; fail on serious/critical."""
    assert AXE_MIN_JS_PATH.exists(), f"Missing vendored axe-core at {AXE_MIN_JS_PATH}"
    axe_src = AXE_MIN_JS_PATH.read_text(encoding="utf-8")
    waivers = _load_waivers()

    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {"engine": browser_engine, "runs": []}
    serious_failures: list[str] = []

    pages_spec: list[tuple[str, Path, bool, bool]] = [
        # (name, path, open_search, include_mobile)
        ("home", browser_sites.docs_out / "index.html", False, True),
        ("deep", browser_sites.rich_out / "deep" / "nested" / "page.html", False, True),
        ("search_open", browser_sites.rich_out / "index.html", True, False),
        ("tabs_callouts_backlinks", browser_sites.rich_out / "index.html", False, False),
        ("math", browser_sites.math_out / "index.html", False, False),
        ("404", browser_sites.mkdocs_out / "404.html", False, False),
    ]

    for name, html_path, open_search, include_mobile in pages_spec:
        viewports = [("desktop", 1280, 800)]
        if include_mobile:
            viewports.append(("mobile", 375, 812))

        for vp_name, vw, vh in viewports:
            for theme in ("light", "dark"):
                ctx, page, diag = make_ctx.new_page(viewport={"width": vw, "height": vh})
                if name == "404":
                    base_url = "https://mkdocs-fixture.example.com/"
                    ctx.route(
                        f"{base_url}**",
                        _make_404_route_handler(base_url, browser_sites.mkdocs_out),
                    )
                    diag.non_file_requests.clear()

                page.add_init_script(f"localStorage.setItem('md2site-theme', '{theme}');")
                page.goto(html_path.as_uri(), wait_until="load")

                if (browser_sites.math_out / "index.html") == html_path:
                    page.wait_for_function(
                        "document.querySelectorAll('.math:not([data-rendered])').length === 0"
                    )

                if open_search:
                    page.locator("#search-open").click()
                    page.locator(".search-modal").wait_for(state="visible", timeout=2000)
                    page.locator("#search-input").fill("Showcase")
                    page.wait_for_function(
                        "document.querySelectorAll('#search-results [role=option]').length >= 1"
                    )

                if name == "404":
                    # site_url-rooted 404 uses configured https:// origin for any URL depth;
                    # verify no unexpected third-party hosts or console errors occurred.
                    unexpected = [
                        u
                        for u in diag.non_file_requests
                        if not u.startswith("https://mkdocs-fixture.example.com/")
                    ]
                    assert not unexpected, f"Unexpected external requests on 404: {unexpected}"
                    assert not diag.page_errors
                    assert not diag.console_errors
                    assert not diag.console_warnings
                else:
                    diag.assert_clean()
                res = _run_axe_on_page(page, axe_src)
                violations = res.get("violations", [])

                # Save desktop screenshot (light & dark) for all 6 pages (12 screenshots)
                if vp_name == "desktop" and browser_engine == "chromium":
                    page.screenshot(
                        path=str(ARTIFACT_DIR / f"{name}_{theme}.png"),
                        full_page=False,
                    )

                unwaived_serious: list[dict[str, Any]] = []
                for viol in violations:
                    impact = viol.get("impact") or ""
                    if impact not in ("serious", "critical"):
                        continue
                    rule_id = viol["id"]
                    if (rule_id, name) in waivers or (rule_id, "*") in waivers:
                        continue
                    unwaived_serious.append(
                        {
                            "id": rule_id,
                            "impact": impact,
                            "help": viol.get("help"),
                            "nodes": [
                                {
                                    "target": n.get("target"),
                                    "html": n.get("html"),
                                    "failureSummary": n.get("failureSummary"),
                                }
                                for n in viol.get("nodes", [])
                            ],
                        }
                    )

                report["runs"].append(
                    {
                        "page": name,
                        "viewport": vp_name,
                        "theme": theme,
                        "violation_count": len(violations),
                        "serious_critical": unwaived_serious,
                    }
                )
                if unwaived_serious:
                    serious_failures.append(
                        f"{name} [{vp_name}/{theme}]: "
                        + ", ".join(
                            f"{v['id']} ({v['impact']}, {len(v['nodes'])} nodes)"
                            for v in unwaived_serious
                        )
                    )

    (ARTIFACT_DIR / f"axe-report-{browser_engine}.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    assert not serious_failures, (
        "Serious/critical axe-core accessibility violations detected:\n"
        + "\n".join(serious_failures)
    )
