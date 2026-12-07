"""Unit, security corpus, and property tests for attribute lists."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from md2site.attrs import BLOCKED_ATTR_NAMES, parse_attr_list, sanitize_attr_list
from md2site.build import run_pipeline
from md2site.config import DEFAULT_ATTR_ALLOWLIST, Config, load_config
from md2site.markdown import make_engine, parse, render
from md2site.model import Page
from md2site.titles import extract_h1


class _AttrCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.attrs_seen: list[tuple[str, str, str | None]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for k, v in attrs:
            self.attrs_seen.append((tag, k.lower(), v))


def _render_snippet(
    md_text: str,
    *,
    attr_lists: bool = True,
    allowlist: tuple[str, ...] = DEFAULT_ATTR_ALLOWLIST,
) -> tuple[Page, str]:
    cfg = Config(attr_lists=attr_lists, attr_allowlist=allowlist)
    engine = make_engine(cfg)
    from pathlib import PurePosixPath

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
    return page, render(page, engine)


def test_attr_list_attach_positions_and_exclusion_from_search_toc() -> None:
    md_text = (
        "# Main Title { #top .hero data-page=home }\n\n"
        "[TOC]\n\n"
        "Setext Section { #setext-id .sec }\n"
        "--------------\n\n"
        'See [Docs](other.md){ .btn target="_blank" } and '
        "![Pic](pic.png){ width=200 loading=lazy align=center }.\n\n"
        "Paragraph one { #p1 .lead align=right }\n\n"
        "Paragraph two\n{: .note-box lang=fr dir=rtl }\n\n"
        "- tight item { #li-1 .item-cls }\n"
        "- second item\n\n"
        "{: .my-list }\n\n"
        "> Quoted block\n{: .bq-cls }\n\n"
        "> Quoted after blank\n\n{: .bq-blank }\n\n"
        "```python\nx = 1\n```\n{: .hl-code }\n\n"
        "| A | B |\n|---|---|\n| 1 | 2 |\n{: .data-grid }\n\n"
        "Mid { .not-at-end } braces stay literal.\n\n"
        "Invalid tokens { bad!token } stay literal.\n\n"
        "Escaped \\{ #escaped .stay } stays literal.\n"
    )
    page, html_out = _render_snippet(md_text)

    # Headings
    assert '<h1 class="hero" data-page="home" id="top">Main Title' in html_out
    assert '<h2 class="sec" id="setext-id">Setext Section' in html_out
    assert extract_h1(md_text) == "Main Title"

    # TOC & Search text exclude attr lists
    assert ".hero" not in page.text
    assert "data-page" not in page.text
    assert ".hl-code" not in page.text
    assert ".data-grid" not in page.text
    assert "Setext Section" in page.text
    assert "Setext Section" in [h.text for h in page.headings]
    assert "{ #setext-id" not in html_out

    # Link & image
    assert '<a href="other.md" class="btn" target="_blank" rel="noopener">Docs</a>' in html_out
    assert (
        '<img src="pic.png" alt="Pic" class="md-align-center" width="200" loading="lazy" />'
        in html_out
    )

    # Paragraphs
    assert '<p class="lead md-align-right" id="p1">Paragraph one</p>' in html_out
    assert '<p class="note-box" lang="fr" dir="rtl">Paragraph two</p>' in html_out

    # List & item
    assert '<li class="item-cls" id="li-1">tight item</li>' in html_out
    assert '<ul class="my-list">' in html_out

    # Blockquotes
    assert '<blockquote class="bq-cls">' in html_out
    assert '<blockquote class="bq-blank">' in html_out

    # Fence & table (classes merged; table attr row stripped)
    assert '<div class="code-block hl-code" data-lang="python">' in html_out
    assert '<table class="data-grid">' in html_out
    assert "{: .data-grid }" not in html_out

    # Literals stay intact
    assert "Mid { .not-at-end } braces stay literal." in html_out
    assert "Invalid tokens { bad!token } stay literal." in html_out
    assert "Escaped { #escaped .stay } stays literal." in html_out


def test_heading_duplicate_id_and_disabled_toggle(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text(
        "# First {#dup .a}\n\n## Second {#dup .b}\n\nPara { .x }\n",
        encoding="utf-8",
    )
    res = run_pipeline(load_config(docs), write=False)
    assert any(d.code == "MD2S013" and d.target == "dup" for d in res.diagnostics)

    page, html_off = _render_snippet("# Title {#kept}\n\nPara { .literal }\n", attr_lists=False)
    assert 'id="kept"' in html_off
    assert "Para { .literal }" in html_off
    assert page.headings[0].id == "kept"


_HOSTILE_ATTR_CORPUS: list[str] = [
    "{ onclick=alert(1) }",
    '{ onmouseover="fetch(1)" }',
    "{ onload='evil()' }",
    "{ onerror=alert(document.cookie) }",
    "{ onfocus=alert(1) }",
    "{ ONCLICK=alert(1) }",
    "{ OnPoInTeRoVeR=alert(1) }",
    "{ ontoggle=alert(1) onwheel=alert(2) }",
    "{ onbeforeunload=evil() onpageshow=evil() }",
    "{ onanimationstart=alert(1) }",
    "{ ondragstart=x() }",
    '{ style="color:red;background:url(javascript:alert(1))" }',
    "{ STYLE='expression(alert(1))' }",
    '{ srcdoc="alert(1)" }',
    "{ srcdoc=abc action=/pwn formaction=/pwn }",
    '{ href="javascript:alert(1)" }',
    '{ src="https://evil.example/x.js" }',
    '{ formaction="https://evil.example" }',
    '{ action="https://evil.example" }',
    '{ xmlns="http://www.w3.org/2000/svg" }',
    '{ xmlns:xlink="http://evil" }',
    '{ xlink:href="javascript:alert(1)" }',
    "{ form=evil }",
    '{ background="https://evil.example/bg.png" }',
    '{ poster="https://evil.example/p.jpg" }',
    "{ #id onmouseover=1 style='x:y' }",
    "{ .btn onanimationstart=alert(1) }",
    '{: onclick="x()" }',
    '{ target="_blank" onclick=alert(1) }',
    '{ data-safe=1 onclick=alert(1) href="javascript:1" }',
    '{ aria-label="ok" style="display:none" }',
    '{ align="javascript:alert(1)" }',
    "{ custom-not-allowed=1 }",
    "{ tabindex=0 }",
    "{ accesskey=x }",
    "{ autofocus }",
    "{ contenteditable=true }",
    "{ draggable=true }",
    "{ hidden }",
    "{ role=button }",
    "{ itemprop=name }",
    '{ id="bad id space" }',
    '{ class="good bad!cls" }',
]


@pytest.mark.parametrize("hostile", _HOSTILE_ATTR_CORPUS)
def test_hostile_attr_security_corpus(hostile: str) -> None:
    assert len(_HOSTILE_ATTR_CORPUS) >= 40
    # Default allowlist blocks every unsafe and non-allowlisted attr cleanly with MD2S021
    md_text = f"[Link](other.md){hostile}\n"
    page, html_out = _render_snippet(md_text)

    parser = _AttrCollector()
    parser.feed(html_out)
    for tag, attr_name, _val in parser.attrs_seen:
        if tag == "a" and attr_name == "href":
            continue  # From Markdown link destination itself, never from attr list
        assert not attr_name.startswith("on"), f"Executable attr leaked: {attr_name}"
        assert attr_name not in BLOCKED_ATTR_NAMES, f"Blocked attr leaked: {attr_name}"

    parse_diags = page.meta.get("_parse_diagnostics", [])
    assert any(d.code == "MD2S021" for d in parse_diags)
    assert hostile.strip() not in html_out

    # Even with an overly permissive allowlist, unconditionally blocked attrs never pass
    permissive = ("*", "style", "onclick", "href", "src", "srcdoc", "xmlns", "xmlns:xlink")
    _p2, html_perm = _render_snippet(md_text, allowlist=permissive)
    parser2 = _AttrCollector()
    parser2.feed(html_perm)
    for tag, attr_name, _val in parser2.attrs_seen:
        if tag == "a" and attr_name == "href":
            continue
        assert not attr_name.startswith("on")
        assert not attr_name.startswith("xmlns:")
        assert attr_name not in BLOCKED_ATTR_NAMES


def test_attr_list_target_blank_adds_noopener_and_adversarial_over_2kb() -> None:
    huge = "{ .a " + ("data-k=v " * 400) + "}"
    assert len(huge.encode("utf-8")) > 2048
    assert parse_attr_list(huge) is None

    parsed = parse_attr_list('{ target="_blank" rel="external" }')
    assert parsed is not None
    san = sanitize_attr_list(parsed, DEFAULT_ATTR_ALLOWLIST)
    assert dict(san.attrs) == {"target": "_blank", "rel": "external noopener"}
    assert not san.dropped


def test_hypothesis_attr_value_escaping_property() -> None:
    hypothesis = pytest.importorskip("hypothesis")
    st = pytest.importorskip("hypothesis.strategies")

    @hypothesis.given(
        val=st.text(
            alphabet="abcdefghijklmnopqrstuvwxyz0123456789 _-\"'<>&=/{}[]\\",
            min_size=1,
            max_size=40,
        )
    )
    def _prop(val: str) -> None:
        safe_q = val.replace("\\", "\\\\").replace('"', '\\"')
        md = f'Paragraph {{ data-test="{safe_q}" }}\n'
        _page, html_out = _render_snippet(md)
        # Never breaks out into an executable attribute or extra tag
        assert not re.search(r"<script|onerror=|onclick=", html_out, re.IGNORECASE)
        parser = _AttrCollector()
        parser.feed(html_out)
        for _tag, k, _v in parser.attrs_seen:
            assert k in ("data-test",)

    _prop()
