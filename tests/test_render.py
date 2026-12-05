"""Unit tests for Jinja2 page rendering, theme injection, nav state, and UI invariants."""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

from md2site.config import Config, ThemeConfig, ThemePaletteConfig
from md2site.markdown import make_engine, parse, render
from md2site.model import Site
from md2site.nav import build_nav
from md2site.render import render_landing, render_page
from md2site.scanner import scan


def _build_fixture_site(
    tmp_path: Path,
    *,
    with_custom_css: bool = False,
    with_root_index: bool = True,
    mermaid_enabled: bool = True,
) -> tuple[Site, dict[PurePosixPath, str]]:
    docs = tmp_path / "docs"
    (docs / "guide").mkdir(parents=True)
    (docs / "a" / "b" / "c").mkdir(parents=True)

    if with_root_index:
        (docs / "index.md").write_text("# Home\n\n## Overview\n\nWelcome.\n", encoding="utf-8")
    (docs / "guide" / "index.md").write_text("# Guide\n\n## Intro\n", encoding="utf-8")
    (docs / "guide" / "setup.md").write_text(
        "# Setup\n\n"
        "## Prerequisites\n\n"
        "### Python Version\n\n"
        "#### Ignored H4\n\n"
        "```mermaid\ngraph TD; A-->B;\n```\n",
        encoding="utf-8",
    )
    (docs / "other").mkdir()
    (docs / "other" / "unrelated.md").write_text("# Unrelated\n", encoding="utf-8")
    (docs / "a" / "b" / "c" / "deep.md").write_text(
        "# Deep Page\n\n## Deep Heading\n", encoding="utf-8"
    )
    if with_custom_css:
        (docs / "custom.css").write_text("body { color: red; }\n", encoding="utf-8")

    theme = ThemeConfig(
        default_mode="dark",
        accent_color="#112233",
        accent_color_dark="#445566",
        light=ThemePaletteConfig(
            bg_primary="#fefefe", bg_sidebar="#f5f5f5", text_primary="#111111"
        ),
        dark=ThemePaletteConfig(bg_primary="#101010", bg_sidebar="#181818", text_primary="#eeeeee"),
    )
    cfg = Config(
        site_title="Test Docs",
        docs_dir=docs,
        output_dir=docs / "_site",
        repo_root=tmp_path,
        mermaid=mermaid_enabled,
        theme=theme,
    )
    pages, diags = scan(cfg)
    engine = make_engine(cfg)
    body_map: dict[PurePosixPath, str] = {}
    for p in pages:
        parse(p, p.src.read_text(encoding="utf-8"), engine)
        body_map[p.rel] = render(p, engine)
    site = Site(
        config=cfg,
        pages=pages,
        nav=build_nav(pages),
        by_rel={p.rel: p for p in pages},
        assets=[],
        diagnostics=diags,
    )
    return site, body_map


def _assert_file_protocol_invariants(html_doc: str) -> None:
    assert 'href="/' not in html_doc
    assert 'src="/' not in html_doc
    assert "<base" not in html_doc.lower()
    assert 'type="module"' not in html_doc
    assert "fetch(" not in html_doc
    for match in re.finditer(r'class="nav-link[^"]*"[^>]*href="([^"]+)"', html_doc):
        assert match.group(1).endswith(".html")


def test_render_page_depths_landmarks_theme_and_strict(tmp_path: Path) -> None:
    site, bodies = _build_fixture_site(tmp_path, with_custom_css=True)

    # Depth 0: index.html
    home = site.by_rel[PurePosixPath("index.md")]
    home_html = render_page(site, home, bodies[home.rel], strict=True)
    _assert_file_protocol_invariants(home_html)
    assert '<meta name="md2site-root" content="./">' in home_html
    assert 'href="./assets/pygments.css"' in home_html
    assert 'href="./assets/md2site.css"' in home_html
    assert 'href="./custom.css"' in home_html
    assert 'src="./assets/app.js"' in home_html
    assert home_html.count('aria-current="page"') == 1
    assert "mermaid.min.js" not in home_html

    # Depth 1: guide/setup.html (has mermaid + custom.css)
    setup = site.by_rel[PurePosixPath("guide/setup.md")]
    setup_html = render_page(site, setup, bodies[setup.rel], strict=True)
    _assert_file_protocol_invariants(setup_html)
    assert '<meta name="md2site-root" content="../">' in setup_html
    assert 'href="../assets/md2site.css"' in setup_html
    assert 'href="../custom.css"' in setup_html
    assert setup_html.count('aria-current="page"') == 1

    # Inline theme script appears BEFORE stylesheet links, and custom.css is last
    script_pos = setup_html.index("md2site-theme")
    pygments_pos = setup_html.index('href="../assets/pygments.css"')
    main_css_pos = setup_html.index('href="../assets/md2site.css"')
    custom_css_pos = setup_html.index('href="../custom.css"')
    assert script_pos < pygments_pos < main_css_pos < custom_css_pos

    # Theme tokens injected cleanly without &#39; escaping inside <style>
    assert "--accent: #112233;" in setup_html
    assert "--accent: #445566;" in setup_html
    assert "--font-mono: 'JetBrains Mono', 'Fira Code', monospace;" in setup_html
    assert "&#39;" not in setup_html.split("</style>")[0]

    # Landmarks and skip link
    assert '<a class="skip-link" href="#content">Skip to content</a>' in setup_html
    assert '<header class="site-header">' in setup_html
    assert '<nav class="sidebar-nav" aria-label="Documentation">' in setup_html
    assert '<main id="content" class="main-content"' in setup_html
    assert '<nav class="toc" aria-label="On this page">' in setup_html

    # TOC includes H2/H3 only, never H1 or H4
    toc_section = setup_html.split('<nav class="toc"')[1].split("</nav>")[0]
    assert "Prerequisites" in toc_section
    assert "Python Version" in toc_section
    assert "Ignored H4" not in toc_section
    assert ">Setup<" not in toc_section

    # Mermaid scripts present in exact order (vendor before init)
    vendor_pos = setup_html.index('src="../assets/vendor/mermaid.min.js"')
    init_pos = setup_html.index('src="../assets/mermaid-init.js"')
    assert vendor_pos < init_pos

    # Depth 3: a/b/c/deep.html — ancestors open, unrelated folder closed
    deep = site.by_rel[PurePosixPath("a/b/c/deep.md")]
    deep_html = render_page(site, deep, bodies[deep.rel], strict=True)
    _assert_file_protocol_invariants(deep_html)
    assert '<meta name="md2site-root" content="../../../">' in deep_html
    assert 'href="../../../assets/md2site.css"' in deep_html
    assert deep_html.count('aria-current="page"') == 1
    assert deep_html.count('<details class="nav-group" open>') == 3
    assert '<details class="nav-group">\n      <summary class="nav-summary">' in deep_html


def test_custom_css_omitted_and_mermaid_disabled_respected(tmp_path: Path) -> None:
    site, bodies = _build_fixture_site(tmp_path, with_custom_css=False, mermaid_enabled=False)
    setup = site.by_rel[PurePosixPath("guide/setup.md")]
    html_out = render_page(site, setup, bodies[setup.rel], strict=True)
    assert "custom.css" not in html_out
    assert "mermaid.min.js" not in html_out
    assert "mermaid-init.js" not in html_out


def test_render_landing_and_determinism(tmp_path: Path) -> None:
    site, bodies = _build_fixture_site(tmp_path, with_root_index=False)
    landing1 = render_landing(site, strict=True)
    landing2 = render_landing(site, strict=True)
    assert landing1 == landing2
    _assert_file_protocol_invariants(landing1)
    assert "Test Docs" in landing1
    assert 'href="guide/index.html"' in landing1
    assert 'href="a/b/c/deep.html"' in landing1

    deep = site.by_rel[PurePosixPath("a/b/c/deep.md")]
    assert render_page(site, deep, bodies[deep.rel], strict=True) == render_page(
        site, deep, bodies[deep.rel], strict=True
    )


def test_static_js_has_no_fetch_or_modules() -> None:
    js_dir = Path(__file__).resolve().parent.parent / "src" / "md2site" / "static" / "js"
    for name in ("theme-init.js", "app.js"):
        content = (js_dir / name).read_text(encoding="utf-8")
        assert "fetch(" not in content
        assert not re.search(r"^\s*(?:import|export)\s", content, re.MULTILINE)
    app_js = (js_dir / "app.js").read_text(encoding="utf-8")
    assert "md2site:themechange" in app_js
    assert "execCommand" in app_js
    assert "data-remote" in app_js
