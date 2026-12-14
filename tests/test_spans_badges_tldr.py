"""Unit and integration tests for bracketed spans, badges, TL;DR, and zero-cost output."""

from __future__ import annotations

import shutil
from pathlib import Path, PurePosixPath

import pytest

from md2site.build import run_pipeline
from md2site.config import Config
from md2site.diagnostics import MD2S021, MD2S025
from md2site.markdown import make_engine, parse, render
from md2site.model import Page
from md2site.site_files import extract_meta_description

_FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _render_md(md_text: str, meta: dict | None = None) -> tuple[str, Page, list]:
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
        meta=meta or {},
    )
    parse(page, md_text, engine)
    html = render(page, engine)
    diags = page.meta.get("_parse_diagnostics", [])
    return html, page, diags


_SPAN_CASES: list[tuple[str, str, list[str], list[str]]] = [
    ("basic_class", "[hello]{.accent-text}", ['<span class="accent-text">hello</span>'], []),
    ("basic_id", "[hello]{#hero}", ['<span id="hero">hello</span>'], []),
    ("badge_default", "[Nit]{.badge}", ['<span class="badge badge-neutral">Nit</span>'], []),
    ("badge_info", "[Info]{.badge .info}", ['<span class="badge badge-info">Info</span>'], []),
    (
        "badge_success",
        "[OK]{.badge .success}",
        ['<span class="badge badge-success">OK</span>'],
        [],
    ),
    (
        "badge_warning",
        "[Warn]{.badge .warning}",
        ['<span class="badge badge-warning">Warn</span>'],
        [],
    ),
    (
        "badge_danger",
        "[Blocking]{.badge .danger}",
        ['<span class="badge badge-danger">Blocking</span>'],
        [],
    ),
    (
        "badge_accent",
        "[New]{.badge .accent}",
        ['<span class="badge badge-accent">New</span>'],
        [],
    ),
    (
        "badge_extra_class_after",
        "[Big]{.badge .danger .big}",
        ['<span class="badge badge-danger big">Big</span>'],
        [],
    ),
    (
        "badge_explicit_prefix",
        "[Wait]{.badge .badge-warning}",
        ['<span class="badge badge-warning">Wait</span>'],
        [],
    ),
    (
        "adjacent_spans",
        "[a]{.x}[b]{.y}",
        ['<span class="x">a</span><span class="y">b</span>'],
        [],
    ),
    ("escaped_open", r"\[x]{.y}", ["[x]"], ["<span"]),
    ("literal_array_no_class_or_id", "array[0]{x}", ["array[0]{x}"], ["<span"]),
    ("literal_just_brackets", "[just brackets]", ["[just brackets]"], ["<span"]),
    ("literal_empty_braces", "[foo]{}", ["[foo]{}"], ["<span"]),
    ("literal_whitespace_braces", "[foo]{   }", ["[foo]{   }"], ["<span"]),
    ("literal_open_brace_only", "[foo]{", ["[foo]{"], ["<span"]),
    ("literal_unterminated_bracket", "[foo{.x}", ["[foo"], ["<span"]),
    ("literal_unterminated_brace", "[foo]{.x", ["[foo]{.x"], ["<span"]),
    (
        "nested_brackets_inner_only",
        "[[nested]{.a}]{.b}",
        ['[<span class="a">nested</span>]'],
        ['class="b"'],
    ),
    (
        "link_containing_span",
        "[go [now]{.badge .info}](https://example.com)",
        ['<a href="https://example.com">go <span class="badge badge-info">now</span></a>'],
        [],
    ),
    (
        "link_ref_wins_over_span",
        "[ref]{.x}\n\n[ref]: https://example.com",
        ['<a href="https://example.com" class="x">ref</a>'],
        ["<span"],
    ),
    (
        "code_inline_untouched",
        "`[x]{.badge}`",
        ["<code>[x]{.badge}</code>"],
        ["<span"],
    ),
    (
        "span_wrapping_emphasis",
        "[*em*]{.badge .info}",
        ['<span class="badge badge-info"><em>em</em></span>'],
        [],
    ),
    (
        "span_wrapping_code",
        "[`code`]{.badge}",
        ['<span class="badge badge-neutral"><code>code</code></span>'],
        [],
    ),
    (
        "span_in_heading",
        "## [New]{.badge .info} Feature",
        ['<span class="badge badge-info">New</span> Feature'],
        [],
    ),
    (
        "span_in_list_item",
        "- Item [Beta]{.badge .warning}",
        ['<li>Item <span class="badge badge-warning">Beta</span></li>'],
        [],
    ),
    (
        "span_in_table_cell",
        "| A |\n|---|\n| [OK]{.badge .success} |",
        ['<td><span class="badge badge-success">OK</span></td>'],
        [],
    ),
    (
        "crlf_line_endings",
        "Line\r\n[ok]{.badge .success}\r\n",
        ['<span class="badge badge-success">ok</span>'],
        [],
    ),
    (
        "emoji_inside_span",
        "[🚀 Ship]{.badge .accent}",
        ['<span class="badge badge-accent">🚀 Ship</span>'],
        [],
    ),
    (
        "over_2kb_attr_cap",
        "[x]{." + ("a" * 2100) + "}",
        ["[x]{"],
        ["<span"],
    ),
    (
        "unsafe_attr_dropped",
        "[x]{.badge onclick=alert(1)}",
        ['<span class="badge badge-neutral">x</span>'],
        ["onclick"],
    ),
]


@pytest.mark.parametrize(
    ("name", "md_text", "must_have", "must_not_have"), _SPAN_CASES, ids=[c[0] for c in _SPAN_CASES]
)
def test_bracketed_span_table(
    name: str,
    md_text: str,
    must_have: list[str],
    must_not_have: list[str],
) -> None:
    html, page, diags = _render_md(md_text)
    for sub in must_have:
        assert sub in html, f"{name}: missing {sub!r} in {html!r}"
    for sub in must_not_have:
        assert sub not in html, f"{name}: unexpected {sub!r} in {html!r}"
    if name == "unsafe_attr_dropped":
        assert any(d.code == MD2S021 if hasattr(d, "code") else d[1] == MD2S021 for d in diags)
    if name == "span_in_heading":
        assert page.headings[0].text == "New Feature"


def test_tldr_container_and_empty_diagnostic() -> None:
    html, page, diags = _render_md("# Title\n\n::: tldr\nSummary **here**.\n:::\n")
    assert '<aside class="tldr" aria-label="TL;DR">' in html
    assert '<p class="tldr-title">TL;DR</p>' in html
    assert "Summary <strong>here</strong>." in html
    assert "Summary here." in page.text
    assert diags == []

    _, _, empty_diags = _render_md("# Title\n\n::: tldr\n:::\n")
    assert any((d.code == MD2S025 if hasattr(d, "code") else d[1] == MD2S025) for d in empty_diags)


def test_tldr_front_matter_and_description_preference() -> None:
    html, page, diags = _render_md(
        "# Title\n\nFirst body paragraph.\n",
        meta={"tldr": "Short *TL;DR* summary."},
    )
    assert '</h1>\n<aside class="tldr" aria-label="TL;DR">' in html
    assert "Short <em>TL;DR</em> summary." in html
    assert "Short TL;DR summary." in page.text
    assert extract_meta_description(page) == "Short TL;DR summary."
    assert diags == []

    # When explicit description exists, TL;DR is NOT repeated into description
    _, page_with_desc, _ = _render_md(
        "# Title\n\nFirst body paragraph.\n",
        meta={"tldr": "Short summary.", "description": "Explicit meta description."},
    )
    assert extract_meta_description(page_with_desc) == "Explicit meta description."

    # Body ::: tldr suppresses front-matter tldr:
    html_both, _, _ = _render_md(
        "# Title\n\n::: tldr Custom\nBody TLDR.\n:::\n",
        meta={"tldr": "FM TLDR."},
    )
    assert html_both.count('class="tldr"') == 1
    assert "Body TLDR." in html_both
    assert "FM TLDR." not in html_both


def test_zero_cost_no_components_js_when_unused(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "out"
    shutil.copytree(_FIXTURES_DIR / "attr_lists" / "docs", docs)
    cfg = Config(docs_dir=docs, output_dir=out, repo_root=tmp_path)
    res = run_pipeline(cfg, write=True)
    assert not (out / "assets" / "components.js").exists()
    for p in res.site.pages:
        html = (out / p.out_rel).read_text(encoding="utf-8")
        assert "components.js" not in html
