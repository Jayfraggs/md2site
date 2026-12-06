"""Unit tests for Markdown engine, alerts, fences, headings, and Pygments CSS."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

import pytest

from md2site.config import Config, ConfigError
from md2site.markdown import make_engine, parse, pygments_css, render
from md2site.model import Heading, Page


def _make_page(rel: str = "sample.md") -> Page:
    return Page(
        src=Path(rel),
        rel=PurePosixPath(rel),
        out_rel=PurePosixPath(rel).with_suffix(".html"),
        title="Sample",
        order=None,
        hidden=False,
        draft=False,
        aliases=(),
        tags=(),
        meta={},
    )


def test_headings_anchors_and_duplicates() -> None:
    cfg = Config()
    engine = make_engine(cfg)
    page = _make_page()
    md = "# Title\n\n## Setup\n\n### Details `v1`\n\n## Setup\n\n## Setup\n"
    parse(page, md, engine)
    html_out = render(page, engine)

    assert page.headings == [
        Heading(level=1, text="Title", id="title"),
        Heading(level=2, text="Setup", id="setup"),
        Heading(level=3, text="Details v1", id="details-v1"),
        Heading(level=2, text="Setup", id="setup-1"),
        Heading(level=2, text="Setup", id="setup-2"),
    ]
    assert '<h2 id="setup">Setup<a class="anchor" href="#setup"' in html_out
    assert '<h2 id="setup-1">Setup<a class="anchor" href="#setup-1"' in html_out
    assert '<h2 id="setup-2">Setup<a class="anchor" href="#setup-2"' in html_out
    assert 'aria-label="Link to this section">#</a></h2>' in html_out


@pytest.mark.parametrize(
    ("marker", "kind", "title"),
    [
        ("NOTE", "note", "Note"),
        ("tip", "tip", "Tip"),
        ("IMPORTANT", "important", "Important"),
        ("Warning", "warning", "Warning"),
        ("CAUTION", "caution", "Caution"),
    ],
)
def test_github_alerts_all_types_and_nested_content(marker: str, kind: str, title: str) -> None:
    engine = make_engine(Config())
    page = _make_page()
    md = (
        f"> [!{marker}]\n"
        "> First paragraph.\n"
        ">\n"
        "> - nested item\n"
        "> - second item\n"
        ">\n"
        "> ```python\n"
        "> x = 1\n"
        "> ```\n"
        "\n"
        "> Plain blockquote stays normal.\n"
    )
    parse(page, md, engine)
    html_out = render(page, engine)

    assert f'<div class="callout callout-{kind}" role="note" data-callout="{kind}">' in html_out
    assert f'<p class="callout-title">{title}</p>' in html_out
    assert "<li>nested item</li>" in html_out
    assert 'data-lang="python"' in html_out
    assert "<blockquote>\n<p>Plain blockquote stays normal.</p>\n</blockquote>" in html_out


def test_alert_marker_with_inline_text_and_empty_first_paragraph() -> None:
    engine = make_engine(Config())
    page = _make_page()
    md = "> [!TIP] Try **bold** first.\n\n> [!WARNING]\n>\n> - only a list\n"
    parse(page, md, engine)
    html_out = render(page, engine)
    assert (
        '<div class="callout callout-tip" role="note" data-callout="tip">'
        '<p class="callout-title">Tip</p>'
    ) in html_out
    assert "<p>Try <strong>bold</strong> first.</p>" in html_out
    assert (
        '<div class="callout callout-warning" role="note" data-callout="warning">'
        '<p class="callout-title">Warning</p>\n<ul>'
    ) in html_out
    assert "<p></p>" not in html_out


def test_tasklists_footnotes_and_tables() -> None:
    engine = make_engine(Config())
    page = _make_page()
    md = (
        "- [x] Done\n"
        "- [ ] Pending\n\n"
        "| Col A | Col B |\n"
        "| --- | --- |\n"
        "| 1 | 2 |\n\n"
        "See note[^1] and ~~old~~.\n\n"
        "[^1]: Footnote body.\n"
    )
    parse(page, md, engine)
    html_out = render(page, engine)

    assert (
        '<input class="task-list-item-checkbox" checked="checked" '
        'disabled="disabled" type="checkbox">'
    ) in html_out
    assert '<input class="task-list-item-checkbox" disabled="disabled" type="checkbox">' in html_out
    assert '<div class="table-wrap">\n<table>' in html_out
    assert "</table>\n</div>" in html_out
    assert 'class="footnote-ref"' in html_out
    assert "Footnote body." in html_out
    assert "<del>old</del>" in html_out


def test_fences_pygments_unknown_mermaid_and_tilde() -> None:
    engine = make_engine(Config())
    page = _make_page()
    md = (
        '```python title="demo.py"\n'
        "def hi():\n"
        '    return "<ok>"\n'
        "```\n\n"
        "~~~~unknownlang\n"
        "a < b & c\n"
        "~~~~\n\n"
        "```\n"
        "plain block\n"
        "```\n\n"
        "````mermaid\n"
        'graph TD; A["<1>"] --> B;\n'
        "````\n"
    )
    parse(page, md, engine)
    html_out = render(page, engine)

    assert page.meta.get("_has_mermaid") is True
    assert (
        '<div class="code-block" data-lang="python"><div class="code-title">demo.py</div>\n'
        '<div class="highlight"><pre>'
    ) in html_out
    assert (
        '<div class="code-block" data-lang="unknownlang">'
        "<pre><code>a &lt; b &amp; c\n</code></pre></div>"
    ) in html_out
    assert (
        '<div class="code-block" data-lang=""><pre><code>plain block\n</code></pre></div>'
        in html_out
    )
    assert (
        '<pre class="mermaid" data-src="graph TD; A[&quot;&lt;1&gt;&quot;] --&gt; B;\n">'
        "graph TD; A[&quot;&lt;1&gt;&quot;] --&gt; B;\n</pre>"
    ) in html_out
    assert "<button" not in html_out


def test_raw_html_allowed_vs_disallowed() -> None:
    md = "Hello <span>inline</span>\n\n<div>block</div>\n"

    page_allowed = _make_page()
    eng_allowed = make_engine(Config(allow_html=True))
    parse(page_allowed, md, eng_allowed)
    out_allowed = render(page_allowed, eng_allowed)
    assert "<span>inline</span>" in out_allowed
    assert "<div>block</div>" in out_allowed

    page_escaped = _make_page()
    eng_escaped = make_engine(Config(allow_html=False))
    parse(page_escaped, md, eng_escaped)
    out_escaped = render(page_escaped, eng_escaped)
    assert "&lt;span&gt;inline&lt;/span&gt;" in out_escaped
    assert "&lt;div&gt;block&lt;/div&gt;" in out_escaped


def test_line_numbers_with_front_matter_offset() -> None:
    engine = make_engine(Config())
    page = _make_page()
    fm = "---\ntitle: Line Test\norder: 1\ntags: [a, b]\nhidden: false\n---\n"
    # 6 lines of front matter; pad 33 blank lines -> heading lands on line 40 (1-based)
    body = ("\n" * 33) + "## Target Heading\n"
    full_text = fm + body
    assert full_text.splitlines()[39] == "## Target Heading"

    parse(page, full_text, engine)
    heading_tokens = [t for t in page.tokens if t.type == "heading_open"]
    assert len(heading_tokens) == 1
    assert heading_tokens[0].map is not None
    assert heading_tokens[0].map[0] + 1 == 40


def test_fenced_hash_comment_not_heading_and_plain_text_excludes_code_and_html() -> None:
    engine = make_engine(Config())
    page = _make_page()
    md = (
        "# Real Title\n\n"
        "Prose with `inline_code` and <em>html</em>.\n\n"
        "<div>raw html block</div>\n\n"
        "```bash\n"
        "# not a heading\n"
        "echo secret_fence_word\n"
        "```\n\n"
        "[A link](./other.md)\n"
    )
    parse(page, md, engine)

    assert [h.text for h in page.headings] == ["Real Title"]
    assert "not a heading" not in page.text
    assert "secret_fence_word" not in page.text
    assert "<div>" not in page.text
    assert "raw html block" not in page.text
    assert "<em>" not in page.text
    assert page.text == "Real Title Prose with inline_code and html. A link"

    # Link tokens are left untouched by markdown.py
    html_out = render(page, engine)
    assert 'href="./other.md"' in html_out


def test_pygments_css_scopes_and_validation() -> None:
    css = pygments_css("default", "github-dark")
    assert '[data-theme="light"] .highlight' in css
    assert '[data-theme="dark"] .highlight' in css

    with pytest.raises(ConfigError) as exc_info:
        pygments_css("nonexistent-theme", "github-dark")
    assert "nonexistent-theme" in str(exc_info.value)
    assert "Valid styles include:" in str(exc_info.value)


def test_render_is_deterministic_and_repeatable() -> None:
    engine = make_engine(Config())
    page = _make_page()
    md = "# Title\n\n> [!NOTE]\n> Deterministic[^1]\n\n```python\nprint(1)\n```\n\n[^1]: One\n"
    parse(page, md, engine)

    first = render(page, engine)
    second = render(page, engine)
    assert first == second


def test_fence_respects_max_highlight_bytes_limit() -> None:
    code = "x = 1\n" * 40  # ~240 bytes
    md = f"# Code\n\n```python\n{code}```\n"

    # Under limit -> Pygments highlighted
    p_under = _make_page()
    eng_under = make_engine(Config(max_highlight_bytes=1024))
    parse(p_under, md, eng_under)
    out_under = render(p_under, eng_under)
    assert '<div class="code-block" data-lang="python"><div class="highlight">' in out_under

    # Over limit -> fallback escaped pre/code block without Pygments spans
    p_over = _make_page()
    eng_over = make_engine(Config(max_highlight_bytes=64))
    parse(p_over, md, eng_over)
    out_over = render(p_over, eng_over)
    assert '<div class="code-block" data-lang="python"><pre><code>' in out_over
    assert '<div class="highlight">' not in out_over

    # 0 disables the limit
    p_unlim = _make_page()
    eng_unlim = make_engine(Config(max_highlight_bytes=0))
    parse(p_unlim, md, eng_unlim)
    assert '<div class="highlight">' in render(p_unlim, eng_unlim)
