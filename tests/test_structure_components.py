"""Unit and integration tests for Prompt 47: steps, compare, and timeline."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from md2site.build import run_pipeline
from md2site.config import Config
from md2site.diagnostics import MD2S002, MD2S007, MD2S021, MD2S025
from md2site.markdown import make_engine, parse, render
from md2site.model import Page


def _render_md(md_text: str) -> tuple[str, Page, list]:
    engine = make_engine(Config())
    page = Page(
        src=Path("test.md"),
        rel=PurePosixPath("test.md"),
        out_rel=PurePosixPath("test.html"),
        title="Test",
        order=None,
        hidden=False,
        draft=False,
        aliases=(),
        tags=(),
        meta={},
    )
    parse(page, md_text, engine)
    html = render(page, engine)
    return html, page, page.meta.get("_parse_diagnostics", [])


def test_steps_open_start_numbering_ids_and_misuse() -> None:
    html, page, diags = _render_md(
        "# Guide\n\n::: steps open\n\n"
        "3. **First** `a.py:1`\n   Body 1.\n"
        "4. **First** { .open }\n   Body 2.\n:::\n"
    )
    assert diags == []
    assert '<ol class="steps" start="3">' in html
    assert html.count('<details class="step-details"') == 2
    assert 'id="step-3-first" open>' in html
    assert 'id="step-4-first" open>' in html
    assert "components-js" in page.needs
    assert (
        page.headings == [{"level": 1, "text": "Guide", "id": "guide"}] or len(page.headings) == 1
    )

    # Misuse cases: empty, unordered list, two ordered lists
    for bad in (
        "::: steps\n:::\n",
        "::: steps\n- bullet\n:::\n",
        "::: steps\n1. a\n\n2) b\n:::\n",
    ):
        bad_html, _, bad_diags = _render_md(bad)
        assert '<div class="component-fallback">' in bad_html
        assert any(d.code == MD2S025 and d.level == "warning" for d in bad_diags)


def test_steps_chips_missing_and_escaping(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "site"
    docs.mkdir()
    (docs / "ok.py").write_text("x = 1\n", encoding="utf-8")
    (docs / "index.md").write_text(
        "# Steps\n\n::: steps\n\n"
        "1. **Good** `ok.py:1`\n   Text.\n"
        "2. **Missing** `nope.py:2`\n   Text.\n"
        "3. **Escape** `../../etc/passwd`\n   Text.\n:::\n",
        encoding="utf-8",
    )
    res = run_pipeline(Config(docs_dir=docs, output_dir=out, repo_root=tmp_path), write=True)
    codes = {d.code for d in res.diagnostics}
    assert MD2S002 in codes
    assert MD2S007 in codes
    html = (out / "index.html").read_text(encoding="utf-8")
    assert 'href="./ok.py"' in html
    assert 'data-missing="true"' in html


def test_compare_options_recommended_pros_cons_and_misuse() -> None:
    html, page, diags = _render_md(
        "# Decisions\n\n::: compare Pick one\n\nIntro text.\n\n"
        "### Option A {.recommended .extra}\n\n**Pros:**\n\n- Fast\n\n**Cons**\n\n- Cost\n\n"
        "### Option B\n\n**Pros**\n\nNot a list.\n\n:::\n"
    )
    assert diags == []
    assert '<div class="compare" data-columns="2">' in html
    assert '<p class="compare-title">Pick one</p>' in html
    assert 'data-recommended="true" aria-label="Option A (Recommended)"' in html
    assert 'class="extra"' in html
    assert "recommended" not in html.split('class="extra"')[0].split("<h3")[-1]
    assert '<div class="compare-pros">' in html
    assert '<div class="compare-cons">' in html
    # Option B's **Pros** followed by a paragraph (not a list) is NOT wrapped
    assert html.count('class="compare-pros"') == 1
    assert len(page.headings) == 3  # h1 + 2 h3s

    # Misuse: no headings
    bad_html, _, bad_diags = _render_md("::: compare\nJust a paragraph.\n:::\n")
    assert '<div class="component-fallback">' in bad_html
    assert any(d.code == MD2S025 for d in bad_diags)

    # > 6 options emits info
    seven = "::: compare\n" + "\n".join(f"### Opt {i}\nBody." for i in range(7)) + "\n:::\n"
    _, _, seven_diags = _render_md(seven)
    assert any(d.code == MD2S021 and d.level == "info" for d in seven_diags)


def test_timeline_iso_dates_levels_and_misuse() -> None:
    html, _, diags = _render_md(
        "::: timeline Events\n\n"
        "- **2026-12-02** Valid ISO\n"
        "- **2026-13-45** Invalid ISO\n"
        "- **14:00** Alert {.danger .unknown-cls}\n"
        "- No bold label\n"
        ":::\n"
    )
    assert '<time datetime="2026-12-02" class="timeline-when">2026-12-02</time>' in html
    assert '<span class="timeline-when">2026-13-45</span>' in html
    assert '<li class="timeline-item" data-level="danger">' in html
    assert '<span class="timeline-when"></span>' in html
    assert any(d.code == MD2S021 and d.level == "info" for d in diags)

    # Misuse: empty or no list
    for bad in ("::: timeline\n:::\n", "::: timeline\nParagraph.\n:::\n"):
        bad_html, _, bad_diags = _render_md(bad)
        assert '<div class="component-fallback">' in bad_html
        assert any(d.code == MD2S025 for d in bad_diags)
