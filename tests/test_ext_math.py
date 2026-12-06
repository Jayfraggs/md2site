"""Unit tests for Prompt 25 math extension, delimiters, tables, MD2S014, and escaping."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from md2site.config import Config, MathConfig, load_config
from md2site.markdown import make_engine, parse, render
from md2site.model import Page


def _render_math(body: str, *, config: Config | None = None) -> tuple[Page, str]:
    cfg = config or Config()
    engine = make_engine(cfg)
    page = Page(
        src=Path("/tmp/m.md"),
        rel=PurePosixPath("m.md"),
        out_rel=PurePosixPath("m.html"),
        title="Math",
        order=None,
        hidden=False,
        draft=False,
        aliases=(),
        tags=(),
        meta={},
    )
    parse(page, body, engine)
    return page, render(page, engine)


def test_pandoc_inline_and_display_delimiter_edges() -> None:
    md = (
        "Inline $E = mc^2$ and adjacent $a$$b$.\n\n"
        "Invalid currency $5 and $10 total.\n\n"
        "Invalid spaces $ x$ and $x $ and digit after $x$5.\n\n"
        "Escaped \\$not math\\$ stays.\n\n"
        "Unmatched $ stays literal.\n\n"
        "Code `$x$` and URL https://example.com/$a$/$b$ and "
        '<span title="$attr$">html</span> stay untouched.\n\n'
        "$$\n\\int_0^1 x\\,dx = \\frac{1}{2}\n$$\n\n"
        "$$a = b$$\n"
    )
    page, html_out = _render_math(md)
    assert '<span class="math math-inline">E = mc^2</span>' in html_out
    assert (
        '<span class="math math-inline">a</span><span class="math math-inline">b</span>' in html_out
    )
    assert "$5 and $10 total" in html_out
    assert "$ x$" in html_out
    assert "$x $" in html_out
    assert "$x$5" in html_out
    assert "Escaped $not math$ stays" in html_out
    assert "\\$" not in html_out
    assert "Unmatched $ stays literal" in html_out
    assert "<code>$x$</code>" in html_out
    assert '<a href="https://example.com/$a$/$b$">' in html_out
    assert 'title="$attr$"' in html_out
    assert html_out.count('class="math math-display"') == 2
    assert page.meta.get("_has_math") is True


def test_paren_bracket_and_math_fence() -> None:
    md = (
        "Inline paren \\(x + y\\) and display bracket:\n\n"
        "\\[\\sum_{i=1}^n i = \\frac{n(n+1)}{2}\\]\n\n"
        "```math\n\\nabla \\cdot E = 0\n```\n"
    )
    page, html_out = _render_math(md)
    assert '<span class="math math-inline">x + y</span>' in html_out
    assert html_out.count('class="math math-display"') == 2
    assert "\\nabla \\cdot E = 0" in html_out
    assert page.meta.get("_has_math") is True


def test_math_in_lists_blockquotes_footnotes_headings_and_tables() -> None:
    md = (
        "# Energy $E = mc^2$\n\n"
        "- List formula $f(x) = x^2$\n\n"
        "> Quote $\\alpha + \\beta$\n\n"
        "Footnote ref[^1]\n\n"
        "| Expr | Kind |\n"
        "| --- | --- |\n"
        "| $|x|$ | norm |\n"
        "| $\\mathbf{v}$ | vec |\n\n"
        "[^1]: Footnote $\\gamma$\n"
    )
    page, html_out = _render_math(md)
    assert page.headings[0].text == "Energy E = mc^2"
    # TeX source excluded from search index plain text; surrounding prose remains
    assert "List formula" in page.text
    assert "\\alpha" not in page.text
    assert "\\gamma" not in page.text
    # Table pipe inside $|x|$ must not split cells
    assert '<td><span class="math math-inline">|x|</span></td>' in html_out
    assert "<td>norm</td>" in html_out


def test_math_max_length_boundary_md2s014_and_line_offset() -> None:
    exact = "x" * 4000
    over = "x" * 4001
    p_ok, h_ok = _render_math(f"${exact}$")
    assert 'class="math math-inline"' in h_ok
    assert not p_ok.meta.get("_parse_diagnostics")
    assert p_ok.meta.get("_has_math") is True

    p_over, h_over = _render_math(f"---\ntitle: M\n---\n\n${over}$\n")
    assert 'class="math math-inline"' not in h_over
    assert f"${over}$" in h_over
    assert not p_over.meta.get("_has_math")
    diags = p_over.meta.get("_parse_diagnostics", [])
    assert len(diags) == 1
    assert diags[0].code == "MD2S014"
    assert diags[0].line == 5  # 3 FM lines + blank + line 5

    # Fenced ```math over limit falls back cleanly with 1 MD2S014
    p_fence, h_fence = _render_math(f"```math\n{over}\n```\n")
    assert 'class="math math-display"' not in h_fence
    assert "<pre><code>" in h_fence
    assert len(p_fence.meta.get("_parse_diagnostics", [])) == 1
    assert not p_fence.meta.get("_has_math")


def test_math_disabled_escapes_and_config_macros(tmp_path: Path) -> None:
    cfg_disabled = Config(math=MathConfig(enabled=False))
    p_dis, h_dis = _render_math("$E=mc^2$\n\n\\(a\\)\n\n```math\nx\n```\n", config=cfg_disabled)
    assert 'class="math' not in h_dis
    assert "$E=mc^2$" in h_dis
    assert not p_dis.meta.get("_has_math")

    # XSS escaping inside math TeX body
    _, h_xss = _render_math('$$<script>alert("xss")</script> & a < b$$')
    assert "<script>" not in h_xss
    assert "&lt;script&gt;alert" in h_xss
    assert "&amp;" in h_xss

    # Config loads math.enabled, math.max_length, and math.macros without warnings
    (tmp_path / "md2site.config.json").write_text(
        '{"math": {"enabled": true, "max_length": 2000, "macros": {"\\\\R": "\\\\mathbb{R}"}}}',
        encoding="utf-8",
    )
    loaded = load_config(tmp_path)
    assert not loaded.warnings
    assert loaded.math.enabled is True
    assert loaded.math.max_length == 2000
    assert loaded.math.macros == (("\\R", "\\mathbb{R}"),)
