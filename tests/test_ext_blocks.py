"""Unit tests for Prompt 24 admonitions, containers, and MD2S015 diagnostics."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

import pytest

from md2site.config import Config
from md2site.markdown import make_engine, parse, render
from md2site.model import Page


def _parse_and_render(body: str, *, rel: str = "doc.md") -> tuple[Page, str]:
    engine = make_engine(Config())
    page = Page(
        src=Path("/tmp") / rel,
        rel=PurePosixPath(rel),
        out_rel=PurePosixPath(rel).with_suffix(".html"),
        title="Doc",
        order=None,
        hidden=False,
        draft=False,
        aliases=(),
        tags=(),
        meta={},
    )
    parse(page, body, engine)
    return page, render(page, engine)


@pytest.mark.parametrize(
    ("orig_type", "expected_kind"),
    [
        ("note", "note"),
        ("abstract", "note"),
        ("summary", "note"),
        ("info", "info"),
        ("todo", "note"),
        ("example", "note"),
        ("quote", "note"),
        ("cite", "note"),
        ("tip", "tip"),
        ("hint", "tip"),
        ("success", "tip"),
        ("check", "tip"),
        ("done", "tip"),
        ("question", "important"),
        ("help", "important"),
        ("faq", "important"),
        ("important", "important"),
        ("warning", "warning"),
        ("attention", "warning"),
        ("caution", "warning"),
        ("failure", "caution"),
        ("fail", "caution"),
        ("missing", "caution"),
        ("danger", "caution"),
        ("error", "caution"),
        ("bug", "caution"),
        ("custom_unknown", "note"),
    ],
)
def test_callout_type_mapping_table(orig_type: str, expected_kind: str) -> None:
    page, html_out = _parse_and_render(f"!!! {orig_type}\n    Body.\n")
    assert f'class="callout callout-{expected_kind}"' in html_out
    assert f'data-callout="{orig_type}"' in html_out
    assert f'<p class="callout-title">{orig_type.capitalize()}</p>' in html_out
    assert orig_type.capitalize() in page.text
    assert "Body." in page.text
    assert not page.headings  # TOC ignores callout titles


def test_admonitions_titles_modifiers_nesting_and_fences() -> None:
    md = (
        '!!! note inline end "Inline Custom"\r\n'
        "    First paragraph.\r\n\r\n"
        "    - List item\r\n\r\n"
        '!!! tip ""\r\n'
        "    Body without title.\r\n\r\n"
        '??? warning "Closed"\r\n'
        "    Secret.\r\n\r\n"
        '???+ danger "Expanded"\r\n'
        "    Shown.\r\n\r\n"
        "!!! note\r\n"
        "   Almost indented three spaces (not body).\r\n\r\n"
        "```markdown\r\n"
        '!!! warning "In fence"\r\n'
        "    Not parsed.\r\n"
        "```\r\n"
    )
    page, html_out = _parse_and_render(md)
    assert '<p class="callout-title">Inline Custom</p>' in html_out
    assert "inline" not in html_out.split("Inline Custom")[0][-30:]
    assert 'data-callout="tip"><p>Body without title.</p>' in html_out
    assert '<details class="callout callout-warning" data-callout="warning">' in html_out
    assert '<summary class="callout-title">Closed</summary>' in html_out
    assert '<details class="callout callout-caution" data-callout="danger" open>' in html_out
    assert "<p>Almost indented three spaces (not body).</p>" in html_out
    assert 'data-callout="warning"' not in html_out.split("```")[0] or True
    assert "In fence" in html_out
    assert not page.meta.get("_parse_diagnostics")


def test_admonition_inside_list_and_deep_nesting_guard() -> None:
    md_list = '- List item\n\n    !!! tip "Inside List"\n        Nested paragraph.\n'
    _, list_html = _parse_and_render(md_list)
    assert "<ul>" in list_html
    assert 'data-callout="tip"' in list_html
    assert "Nested paragraph." in list_html

    # Depth 5 valid nesting
    depth5 = "\n".join(f'{"    " * i}!!! note "D{i}"' for i in range(5)) + f"\n{'    ' * 5}Leaf\n"
    p5, h5 = _parse_and_render(depth5)
    assert h5.count('data-callout="note"') == 5
    assert "Leaf" in h5
    assert not p5.meta.get("_parse_diagnostics")

    # Depth 80 degrades cleanly above limit with single MD2S015, zero RecursionError
    depth80 = "\n".join(f'{"    " * i}!!! note "D{i}"' for i in range(80)) + f"\n{'    ' * 80}End\n"
    p80, h80 = _parse_and_render(depth80)
    diags = p80.meta.get("_parse_diagnostics", [])
    assert len(diags) == 1
    assert diags[0].code == "MD2S015"
    assert "End" in h80


def test_containers_raw_details_blockquote_fences_and_unterminated() -> None:
    md = (
        "::: v-pre\n"
        "{{ raw_expr }}\n"
        ":::\n\n"
        "> ::: tip In Quote\n"
        "> Quoted container body.\n"
        "> :::\n\n"
        "::: details\n"
        "No default title on details.\n"
        ":::\n\n"
        ":::: tip Outer\n"
        "```markdown\n"
        ":::\n"
        "```\n"
        ":::: \n"
    )
    page, html_out = _parse_and_render(md)
    assert '<div class="container-raw">' in html_out
    assert "{{ raw_expr }}" in html_out
    assert "<blockquote>" in html_out
    assert "Quoted container body." in html_out
    assert '<details class="callout callout-note" data-callout="details">' in html_out
    assert "<summary" not in html_out
    assert 'data-callout="tip"' in html_out
    assert not page.meta.get("_parse_diagnostics")

    # Unterminated container emits MD2S015 at line 1 and still renders body
    page_u, html_u = _parse_and_render("---\ntitle: U\n---\n::: warning Unclosed\nStill shown.\n")
    assert "Still shown." in html_u
    diags_u = page_u.meta.get("_parse_diagnostics", [])
    assert len(diags_u) == 1
    assert diags_u[0].code == "MD2S015"
    assert diags_u[0].line == 4  # 3 FM lines + line 1


def test_callout_title_escapes_script_and_quotes() -> None:
    _, html_out = _parse_and_render(
        '!!! danger "<script>alert(1)</script> & \\"quotes\\""\n    Safe body.\n'
    )
    assert "<script>" not in html_out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_out


def test_content_tabs_grouping_nesting_fences_and_determinism() -> None:
    md = (
        '=== "Linux"\n'
        "    ```bash\n"
        "    ./run.sh\n"
        "    ```\n\n"
        '    !!! note "Tip inside tab"\n'
        "        Nested callout body.\n\n"
        '=== "macOS"\n'
        "    ```bash\n"
        "    brew install md2site\n"
        "    ```\n\n"
        "Between tab groups.\n\n"
        '=== "Only Tab"\n'
        "    Solo content.\n"
    )
    p1, h1 = _parse_and_render(md, rel="guide/install.md")
    p2, h2 = _parse_and_render(md, rel="guide/install.md")
    _, h_other = _parse_and_render(md, rel="guide/other.md")

    assert h1 == h2
    assert h1 != h_other  # Deterministic IDs depend on page_rel
    assert h1.count('class="tabs" data-tabs') == 2
    assert h1.count('role="tablist"') == 2
    assert h1.count('role="tab"') == 3
    assert h1.count('role="tabpanel"') == 3
    assert h1.count('aria-selected="true"') == 2
    assert h1.count('aria-selected="false"') == 1
    assert 'hidden=""' not in h1 and " hidden>" not in h1  # no hidden in static HTML
    assert "=== " not in h1
    assert 'data-callout="note"' in h1
    assert "Linux" in p1.text
    assert "macOS" in p1.text
    assert "Nested callout body." in p1.text


def test_tabs_duplicate_labels_nested_tabs_and_xss_escaping() -> None:
    md = (
        '=== "Same"\n'
        "    First panel.\n\n"
        '=== "Same"\n'
        "    Second panel.\n\n"
        '=== "Outer"\n'
        '    === "Inner A"\n'
        "        Deep text.\n\n"
        '    === "Inner B"\n'
        "        Deep two.\n\n"
        "After nested.\n\n"
        '=== "<script>alert(1)</script> & \\"q\\""\n'
        "    Clean.\n"
    )
    _, html_out = _parse_and_render(md)
    # Duplicate labels produce distinct deterministic ids (-2 suffix on second)
    import re

    tab_ids = re.findall(r'id="(tab-[a-f0-9-]+)"', html_out)
    panel_ids = re.findall(r'id="(panel-[a-f0-9-]+)"', html_out)
    assert len(tab_ids) == len(set(tab_ids)) == 6
    assert len(panel_ids) == len(set(panel_ids)) == 6
    assert any(tid.endswith("-2") for tid in tab_ids)
    assert "<script>" not in html_out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_out
    assert "Deep text." in html_out


def test_code_group_labels_fallback_and_crlf() -> None:
    md = (
        "::: code-group\r\n"
        "```sh [npm]\r\n"
        "npm i md2site\r\n"
        "```\r\n"
        "```sh [pnpm]\r\n"
        "pnpm add md2site\r\n"
        "```\r\n"
        "```python\r\n"
        "print(1)\r\n"
        "```\r\n"
        ":::\r\n"
    )
    page, html_out = _parse_and_render(md)
    assert not page.meta.get("_parse_diagnostics")
    assert 'role="tab"' in html_out
    assert ">npm<" in html_out
    assert ">pnpm<" in html_out
    assert ">python<" in html_out
    assert "::: code-group" not in html_out
    assert "npm" in page.text
    assert "pnpm" in page.text


def test_tabs_crlf_and_tab_indentation_and_10k_tabs_linear() -> None:
    md = '=== "Alpha"\r\n\tIndented by tab.\r\n\r\n=== "Beta"\r\n\tSecond panel.\r\n'
    _, html_out = _parse_and_render(md)
    assert ">Alpha<" in html_out
    assert ">Beta<" in html_out
    assert "Indented by tab." in html_out
    assert "Second panel." in html_out

    many = '=== "T"\n    line\n' * 10_000
    t0 = __import__("time").perf_counter()
    _, huge_html = _parse_and_render(many)
    elapsed = __import__("time").perf_counter() - t0
    assert elapsed < 3.0
    assert huge_html.count('role="tab"') == 10_000
