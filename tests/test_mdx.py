"""Comprehensive unit, security, and property tests for MDX-lite preprocessing and scanning."""

from __future__ import annotations

import json
from pathlib import Path

try:
    import hypothesis
    from hypothesis import strategies as st

    _HAS_HYPOTHESIS = True
except ImportError:  # pragma: no cover
    _HAS_HYPOTHESIS = False

from md2site.build import run_pipeline
from md2site.config import load_config
from md2site.diagnostics import MD2S008, MD2S016
from md2site.mdx import preprocess_mdx


def _write_site(
    tmp_path: Path, files: dict[str, str], config: dict[str, object] | None = None
) -> Path:
    docs = tmp_path / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    for rel, content in files.items():
        p = docs / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    if config is not None:
        (docs / "md2site.config.json").write_text(json.dumps(config), encoding="utf-8")
    return docs


def test_mdx_scanning_links_probing_search_graph_sitemap_and_tags(tmp_path: Path) -> None:
    docs = _write_site(
        tmp_path,
        {
            "index.md": (
                "# Home\n\n"
                "- [MDX explicit](guide/intro.mdx)\n"
                "- [MDX html](guide/intro.html)\n"
                "- [Clean md beats mdx](both)\n"
                "- [Clean mdx only](guide/intro)\n"
                "- [[intro]]\n"
            ),
            "guide/intro.mdx": (
                "---\n"
                "title: MDX Guide\n"
                "tags: [mdx, guide]\n"
                "---\n"
                "import Tabs from '@theme/Tabs';\n"
                "import TabItem from '@theme/TabItem';\n"
                "\n"
                "# MDX Guide\n\n"
                "See [Back](../index.md).\n"
            ),
            "both.md": "# MD Wins\n",
            "both.mdx": "# MDX Second\n",
        },
        config={"site_url": "https://docs.example.org/"},
    )
    res = run_pipeline(load_config(docs), write=True)
    non_info = [d for d in res.diagnostics if d.level != "info"]
    assert len(non_info) == 1 and non_info[0].code == MD2S008 and non_info[0].file == "both.mdx"
    out = docs / "_site"
    assert (out / "guide" / "intro.html").is_file()
    idx_html = (out / "index.html").read_text(encoding="utf-8")
    assert 'href="guide/intro.html"' in idx_html
    assert 'href="./both.html"' in idx_html
    assert 'data-target="both.md"' in idx_html or "both.md" not in idx_html
    # Search, graph, sitemap, tags include .mdx page
    search_js = (out / "assets" / "search-index.js").read_text(encoding="utf-8")
    assert "MDX Guide" in search_js
    assert "guide/intro.html" in (out / "sitemap.xml").read_text(encoding="utf-8")
    assert (out / "tags" / "mdx.html").is_file()
    assert res.site.graph is not None and len(res.site.pages) == 4


def test_mdx_disabled_skips_with_info_notice(tmp_path: Path) -> None:
    docs = _write_site(
        tmp_path,
        {"index.md": "# Home\n", "only.mdx": "# Skipped\n"},
        config={"mdx": False},
    )
    res = run_pipeline(load_config(docs), write=True)
    assert not (docs / "_site" / "only.html").exists()
    assert any(
        d.code == MD2S016 and d.level == "info" and d.target == ".mdx" for d in res.diagnostics
    )


def test_mdx_esm_stripping_comments_and_unterminated(tmp_path: Path) -> None:
    body = (
        "import a from 'a';\n"
        "import {\n  Foo,\n  Bar,\n} from '@site/components';\n"
        "import 'side-effect.css';\n"
        "export const obj = {\n"
        "  nested: [1, 2, { k: `tpl ${1}` }], // trailing comment\n"
        "  /* block /* still */\n"
        "};\n"
        "export default function Demo() { return null; }\n\n"
        "{/* multi-line\njsx comment */}\n\n"
        "```js\n"
        "import KeptsInsideFence from 'fence';\n"
        "<Foo />\n"
        "```\n\n"
        "Prose `import InlineCode from 'x';` stays.\n\n"
        "Expr {1 + 2} stays.\n"
    )
    res = preprocess_mdx(body, "doc.mdx")
    assert "import a" not in res.text
    assert "@site/components" not in res.text
    assert "export default" not in res.text
    assert "jsx comment" not in res.text
    assert "import KeptsInsideFence from 'fence';" in res.text
    assert "`import InlineCode from 'x';`" in res.text
    assert "Expr {1 + 2} stays." in res.text
    assert any(d.code == MD2S016 and d.level == "info" and d.line == 1 for d in res.diagnostics)

    # Unterminated export keeps text literal and emits MD2S016
    bad_body = "export const broken = {\n  x: 1\n\n# Still Here\n"
    res_bad = preprocess_mdx(bad_body, "bad.mdx")
    assert "export const broken = {" in res_bad.text
    assert any(d.code == MD2S016 and "Unterminated" in d.message for d in res_bad.diagnostics)


def test_mdx_jsx_components_tabs_props_fragments_intrinsic_and_depth_cap(
    tmp_path: Path,
) -> None:
    docs = _write_site(
        tmp_path,
        {
            "index.mdx": (
                "---\ntitle: Components\n---\n"
                "# Components\n\n"
                '<Card title="A > B" count={5} onClick="evil()">\n\n'
                "  Indented **child** paragraph.\n\n"
                "</Card>\n\n"
                '<Badge kind="info" />\n\n'
                '<><span class="raw-span">ok</span></>\n\n'
                "<details><summary>Native HTML</summary>Body</details>\n\n"
                "<Tabs>\n"
                '  <TabItem value="py">\n\n'
                "Python body\n\n"
                "  </TabItem>\n"
                '  <TabItem value="rs" label="Rust Label">\n\n'
                "Rust body\n\n"
                "  </TabItem>\n"
                "</Tabs>\n\n"
                'Inline <Tag label="hi" /> inside prose.\n'
            )
        },
    )
    res = run_pipeline(load_config(docs), write=True)
    html_out = (docs / "_site" / "index.html").read_text(encoding="utf-8")
    # Card block with prop > preserved & unsafe onClick dropped
    assert 'class="mdx-component" data-component="Card" data-prop-title="A &gt; B"' in html_out
    assert "onClick" not in html_out
    assert "<strong>child</strong>" in html_out
    # Standalone self-closing -> div, inline self-closing -> span
    assert (
        '<div class="mdx-component" data-component="Badge" data-prop-kind="info"></div>' in html_out
    )
    assert (
        '<span class="mdx-component" data-component="Tag" data-prop-label="hi"></span>' in html_out
    )
    # Native HTML untouched
    assert "<details><summary>Native HTML</summary>Body</details>" in html_out
    # Tabs contract (missing label falls back to value "py")
    assert 'role="tab"' in html_out
    assert ">py</button>" in html_out
    assert ">Rust Label</button>" in html_out
    assert "Python body" in html_out and "Rust body" in html_out
    assert any(d.code == MD2S016 and "Card" in d.message for d in res.diagnostics)


def test_mdx_nesting_depth_cap_20() -> None:
    deep = (
        "".join(f"<Box{i}>\n" for i in range(25))
        + "inner\n"
        + "".join(f"</Box{i}>\n" for i in range(24, -1, -1))
    )
    res = preprocess_mdx(deep, "deep.mdx")
    assert "inner" in res.text
    assert res.text.count("data-component=") <= 21


def test_mdx_escaping_script_in_props_and_expressions() -> None:
    src = (
        '<Widget title="<script>alert(1)</script>" note="a\'b" />\n\n'
        "Inline {<script>alert(2)</script>} expr.\n"
    )
    res = preprocess_mdx(src, "xss.mdx")
    assert "<script>" not in res.text
    assert "&lt;script&gt;" in res.text


if _HAS_HYPOTHESIS:

    @hypothesis.given(
        payload=st.text(
            alphabet="abcdefghijklmnopqrstuvwxyz<>\"'/= ",
            min_size=1,
            max_size=40,
        )
    )
    def test_hypothesis_mdx_prop_never_emits_raw_script(payload: str) -> None:
        text = f'<Comp prop="{payload.replace(chr(34), "")}" />\n'
        out = preprocess_mdx(text, "h.mdx").text
        assert "<script" not in out.lower()
