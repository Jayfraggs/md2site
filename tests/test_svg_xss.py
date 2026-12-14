"""Hostile SVG XSS vector suite, property tests, and inline SVG figure tests (Prompt 50)."""

from __future__ import annotations

from pathlib import Path

import pytest

try:
    from hypothesis import given, settings
    from hypothesis import strategies as st
except ImportError:  # pragma: no cover
    given = None  # type: ignore[assignment]
    settings = None  # type: ignore[assignment]
    st = None  # type: ignore[assignment]

from md2site.build import run_pipeline
from md2site.cli import main
from md2site.config import load_config
from md2site.diagnostics import MD2S002, MD2S021
from md2site.sanitize import sanitize_html_fragment
from md2site.svgsafe import CANONICAL_ATTR_CASE, sanitize_svg_fragment

HOSTILE_SVG_VECTORS: list[tuple[str, str]] = [
    ("onload-svg", '<svg onload="alert(1)"><rect width="10" height="10"/></svg>'),
    ("onclick-rect", '<svg><rect onclick="alert(1)" width="10" height="10"/></svg>'),
    ("onbegin-g", '<svg><g onbegin="alert(1)"><circle r="5"/></g></svg>'),
    ("onfocus-text", '<svg><text onfocus="alert(1)">hi</text></svg>'),
    ("onmouseover-path", '<svg><path d="M0 0" onmouseover="alert(1)"/></svg>'),
    (
        "onanimationstart-tspan",
        '<svg><text><tspan onanimationstart="alert(1)">x</tspan></text></svg>',
    ),
    ("script-plain", "<svg><script>alert(1)</script><rect width='5' height='5'/></svg>"),
    ("script-cdata", "<svg><script><![CDATA[alert(1)]]></script></svg>"),
    ("script-svg-ns", "<svg><svg:script>alert(1)</svg:script></svg>"),
    ("script-uppercase", "<svg><SCRIPT>alert(1)</SCRIPT></svg>"),
    (
        "foreignobject-html",
        '<svg><foreignObject><iframe src="https://evil.test"></iframe></foreignObject></svg>',
    ),
    (
        "foreignobject-form",
        '<svg><foreignObject><form action="https://evil.test"><input/></form></foreignObject></svg>',
    ),
    (
        "smil-animate-href",
        '<svg><animate attributeName="href" values="javascript:alert(1)"/></svg>',
    ),
    ("smil-set", '<svg><set attributeName="onmouseover" to="alert(1)"/></svg>'),
    (
        "smil-animateTransform",
        '<svg><animateTransform attributeName="transform" type="rotate"/></svg>',
    ),
    ("smil-animateMotion", '<svg><animateMotion path="M0,0 L10,10"/></svg>'),
    (
        "a-xlink-js",
        '<svg><a xlink:href="javascript:alert(1)"><rect width="5" height="5"/></a></svg>',
    ),
    (
        "a-href-data-html",
        '<svg><a href="data:text/html,<script>alert(1)</script>"><text>x</text></a></svg>',
    ),
    ("use-https", '<svg><use href="https://evil.test/sprite.svg#a"/></svg>'),
    ("use-external-svg", '<svg><use xlink:href="other.svg#icon"/></svg>'),
    ("use-data-svg", '<svg><use href="data:image/svg+xml;base64,PHN2Zz48L3N2Zz4="/></svg>'),
    ("use-js-obfuscated", '<svg><use href="jav&#x09;ascript:alert(1)"/></svg>'),
    ("image-tag-href", '<svg><image href="https://evil.test/x.png"/></svg>'),
    ("image-tag-data", '<svg><image xlink:href="data:image/svg+xml,<svg onload=alert(1)>"/></svg>'),
    ("style-tag-import", "<svg><style>@import url(https://evil.test/x.css);</style></svg>"),
    ("style-tag-js", "<svg><style>rect{fill:url(javascript:alert(1))}</style></svg>"),
    ("style-attr-expression", '<svg><rect style="width:expression(alert(1))"/></svg>'),
    ("style-attr-css-escape", '<svg><rect style="fill:\\75rl(javascript:alert(1))"/></svg>'),
    (
        "style-attr-smuggled",
        '<svg><rect style="fill:red;background:url(javascript:alert(1))"/></svg>',
    ),
    (
        "style-attr-var-fallback",
        '<svg><rect style="fill:var(--x,url(javascript:alert(1)))"/></svg>',
    ),
    ("style-attr-behavior", '<svg><rect style="behavior:url(#default#VML)"/></svg>'),
    ("style-attr-moz-binding", '<svg><rect style="-moz-binding:url(https://evil.test/x)"/></svg>'),
    ("style-attr-comment", '<svg><rect style="fill:/*x*/url(javascript:alert(1))"/></svg>'),
    ("mxss-desc-cdata", "<svg><desc><![CDATA[</desc><script>alert(1)</script>]]></desc></svg>"),
    (
        "mxss-style-title",
        '<svg></p><style><a title="</style><img src onerror=alert(1)>"></a></style></svg>',
    ),
    ("iframe-in-svg", '<svg><iframe srcdoc="<script>alert(1)</script>"></iframe></svg>'),
    ("object-in-svg", '<svg><object data="javascript:alert(1)"></object></svg>'),
    ("embed-in-svg", '<svg><embed src="javascript:alert(1)"/></svg>'),
    ("filter-in-svg", '<svg><filter id="f"><feImage href="https://evil.test/a"/></filter></svg>'),
    ("marker-external-url", '<svg><path marker-end="url(https://evil.test/m#a)"/></svg>'),
    ("pattern-external-url", '<svg><rect fill="url(https://evil.test/p#a)"/></svg>'),
    ("mask-external-url", '<svg><rect mask="url(https://evil.test/m#a)"/></svg>'),
    ("data-attr-dropped", '<svg><rect data-evil="alert(1)" width="5" height="5"/></svg>'),
    (
        "xmlns-xlink-dropped",
        '<svg xmlns:xlink="http://www.w3.org/1999/xlink"><rect width="5" height="5"/></svg>',
    ),
    ("transform-js", '<svg><rect transform="expression(alert(1))" width="5" height="5"/></svg>'),
]


@pytest.mark.parametrize(("name", "payload"), HOSTILE_SVG_VECTORS)
def test_hostile_svg_vectors_neutralized(name: str, payload: str) -> None:
    assert len(HOSTILE_SVG_VECTORS) >= 40
    cleaned, _ = sanitize_html_fragment(payload)
    low = cleaned.lower()
    for forbidden in (
        "<script",
        "<foreignobject",
        "<iframe",
        "<object",
        "<embed",
        "<animate",
        "<set",
        "<style",
        "<image",
        "javascript:",
        "vbscript:",
        "data:image/svg+xml",
        "data:text/html",
        "onload",
        "onclick",
        "onbegin",
        "onfocus",
        "onmouseover",
        "onanimationstart",
        "onerror",
        "expression(",
        "@import",
        "behavior:",
        "-moz-binding",
        "https://evil.test",
        "data-evil",
    ):
        assert forbidden not in low, f"{name}: {forbidden!r} survived in {cleaned!r}"


def test_canonical_case_restoration_and_roundtrip() -> None:
    attrs = " ".join(f'{k}="1"' for k in CANONICAL_ATTR_CASE)
    raw = (
        f"<svg {attrs}><title>C</title>"
        '<linearGradient gradientUnits="userSpaceOnUse"><stop offset="0%"/></linearGradient>'
        '<clipPath clipPathUnits="userSpaceOnUse"><rect width="1" height="1"/></clipPath></svg>'
    )
    res1 = sanitize_svg_fragment(raw)
    for canon in CANONICAL_ATTR_CASE.values():
        assert f'{canon}="' in res1.html
    assert "<linearGradient" in res1.html
    assert "<clipPath" in res1.html

    res2 = sanitize_svg_fragment(res1.html)
    assert res1.html == res2.html


def test_split_inline_svg_and_unclosed_svg(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text(
        "# Inline\n\n"
        'A <svg viewBox="0 0 10 10"><title>Dot</title>'
        '<circle cx="5" cy="5" r="4"/><script>alert(1)</script></svg> here.\n\n'
        'Unclosed <svg viewBox="0 0 10 10"><rect width="5" height="5"/>\n\n'
        "Safe paragraph after unclosed.\n",
        encoding="utf-8",
    )
    (docs / "md2site.config.json").write_text('{"html_policy": "sanitize"}\n', encoding="utf-8")
    res = run_pipeline(load_config(docs), write=False)
    from md2site.markdown import make_engine, render

    html_out = render(res.site.pages[0], make_engine(res.site.config))
    assert "alert(1)" not in html_out
    assert "<script" not in html_out
    assert "Safe paragraph after unclosed." in html_out


def test_inline_svg_figure_edge_cases(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    (docs / "figs").mkdir(parents=True)
    (docs / "figs" / "ok.svg").write_text(
        '<svg viewBox="0 0 20 20"><rect width="20" height="20" fill="var(--accent)"/>'
        "<script>x()</script></svg>",
        encoding="utf-8",
    )
    (docs / "figs" / "big.svg").write_text(
        '<svg viewBox="0 0 20 20">' + ("<rect/>" * 500) + "</svg>",
        encoding="utf-8",
    )
    (docs / "index.md").write_text(
        "# Figures\n\n"
        '![Diagram](figs/ok.svg "My caption"){ .inline }\n\n'
        "![Too big](figs/big.svg){ .inline }\n\n"
        "![Missing](figs/missing.svg){ .inline }\n",
        encoding="utf-8",
    )
    (docs / "md2site.config.json").write_text('{"inline_svg": {"max_kb": 1}}\n', encoding="utf-8")

    out = tmp_path / "_site"
    rc = main(["build", str(docs), "--out", str(out), "--quiet"])
    assert rc == 0

    idx_html = (out / "index.html").read_text(encoding="utf-8")
    assert 'class="svg-figure"' in idx_html
    assert "<figcaption>My caption</figcaption>" in idx_html
    assert "<title>Diagram</title>" in idx_html
    assert 'class="copy-svg"' in idx_html
    assert "x()" not in idx_html
    assert "components.js" in idx_html

    res = run_pipeline(load_config(docs), write=False)
    codes = {d.code for d in res.diagnostics}
    assert MD2S021 in codes
    assert MD2S002 in codes


if given is not None:

    @given(
        st.text(
            alphabet=st.sampled_from(
                list("<>/svg rect script style=fill:url(javascript:a)onload\"' \n")
            ),
            min_size=0,
            max_size=120,
        )
    )
    @settings(max_examples=80, deadline=None)
    def test_svg_sanitizer_property_no_script_or_events(soup: str) -> None:
        cleaned, _ = sanitize_html_fragment(f"<svg>{soup}</svg>")
        low = cleaned.lower()
        assert "<script" not in low
        assert "javascript:" not in low
        assert "onload=" not in low
