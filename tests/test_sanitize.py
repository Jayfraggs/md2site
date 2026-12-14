"""Unit tests and >= 80-vector OWASP-family XSS suite for html_policy: sanitize."""

from __future__ import annotations

import json
import shutil
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath

import pytest

from md2site.build import run_pipeline
from md2site.config import Config, ConfigError, load_config
from md2site.diagnostics import MD2S021
from md2site.markdown import make_engine, parse, render
from md2site.model import Page
from md2site.sanitize import ALLOWED_TAGS, GLOBAL_ATTRS, TAG_ATTRS, sanitize_html_fragment

# >= 85 distinct self-authored XSS evasion vectors across OWASP categories:
# script tags, event handlers, malformed/unclosed tags, entity/tab/newline/null/percent
# obfuscation, svg/math namespaces, CSS style/expression/url(), srcdoc, base, meta refresh,
# formaction, iframes/objects/embeds, mXSS shapes (noscript/textarea/style), comments/CDATA,
# overlapping tags, huge attribute values.
XSS_VECTORS: tuple[str, ...] = (
    # 1-12: Script tag variants
    "<script>window.__xss=1</script>",
    "<SCRIPT>window.__xss=2</SCRIPT>",
    "<ScRiPt>window.__xss=3</sCrIpT>",
    '<script type="text/javascript">window.__xss=4</script>',
    '<script src="https://evil.example/x.js"></script>',
    "<script/x>window.__xss=5</script>",
    "<script\n>window.__xss=6</script>",
    "<script\t>window.__xss=7</script>",
    "Hello <script>window.__xss=8</script> world",
    "<<script>script>window.__xss=9<</script>/script>",
    "<scr<script>ipt>window.__xss=10</script>",
    "<script>window.__xss=11",
    # 13-28: Event handlers on allowed and disallowed tags
    '<img src="x.png" onerror="window.__xss=12">',
    '<IMG SRC="x.png" ONERROR="window.__xss=13">',
    "<img src=x onerror=window.__xss=14>",
    "<img/src=x/onerror=window.__xss=15>",
    '<img src="x" onerror\t=\t"window.__xss=16">',
    '<div onmouseover="window.__xss=17">hover</div>',
    '<a href="ok.html" onclick="window.__xss=18">click</a>',
    '<details open ontoggle="window.__xss=19"><summary>s</summary></details>',
    '<body onload="window.__xss=20">hi</body>',
    '<p onanimationstart="window.__xss=21">p</p>',
    '<span onfocus="window.__xss=22" tabindex="0">f</span>',
    '<blockquote oncopy="window.__xss=23">q</blockquote>',
    '<table onwheel="window.__xss=24"><tr><td>1</td></tr></table>',
    '<img src="x" onpointerover="window.__xss=25">',
    '<div autofocus onfocusin="window.__xss=26">x</div>',
    '<a href="#" onauxclick="window.__xss=27">aux</a>',
    # 29-46: URL scheme & entity/whitespace obfuscation
    '<a href="javascript:window.__xss=28">j1</a>',
    '<a href="JAVASCRIPT:window.__xss=29">j2</a>',
    '<a href="  javascript:window.__xss=30">j3</a>',
    '<a href="jav\tascript:window.__xss=31">j4</a>',
    '<a href="jav\nascript:window.__xss=32">j5</a>',
    '<a href="jav\rascript:window.__xss=33">j6</a>',
    '<a href="jav&#x09;ascript:window.__xss=34">j7</a>',
    '<a href="jav&#x0A;ascript:window.__xss=35">j8</a>',
    '<a href="&#x6a;&#x61;&#x76;&#x61;script:window.__xss=36">j9</a>',
    '<a href="&#106;&#97;&#118;&#97;script&#58;window.__xss=37">j10</a>',
    '<a href="&#0000106&#0000097&#0000118&#0000097script:window.__xss=38">j11</a>',
    '<a href="java&#x00;script:window.__xss=39">j12</a>',
    '<a href="javascript%3awindow.__xss=40">j13</a>',
    '<a href="vbscript:msgbox(1)">v1</a>',
    '<a href="data:text/html,<script>window.__xss=41</script>">d1</a>',
    '<a href="data:text/html;base64,PHNjcmlwdD53aW5kb3cuX194c3M9MTwvc2NyaXB0Pg==">d2</a>',
    '<img src="data:image/svg+xml,<svg onload=window.__xss=42>">',
    '<img src="javascript:window.__xss=43">',
    # 47-56: SVG and MathML namespaces
    '<svg onload="window.__xss=44"></svg>',
    "<svg/onload=window.__xss=45>",
    "<svg><script>window.__xss=46</script></svg>",
    '<svg><a xlink:href="javascript:window.__xss=47"><text>click</text></a></svg>',
    '<svg><animate onbegin="window.__xss=48" attributeName="x"></animate></svg>',
    '<svg><set attributeName="onload" to="window.__xss=49"></set></svg>',
    '<math><mtext><img src=x onerror="window.__xss=50"></mtext></math>',
    '<math href="javascript:window.__xss=51">m</math>',
    (
        '<svg><foreignObject><iframe srcdoc="<script>window.__xss=52</script>">'
        "</iframe></foreignObject></svg>"
    ),
    "<svg><desc><![CDATA[</desc><script>window.__xss=53</script>]]></svg>",
    # 57-68: Disallowed active/embedded elements & forms
    '<iframe src="javascript:window.__xss=54"></iframe>',
    '<iframe srcdoc="<script>window.__xss=55</script>"></iframe>',
    '<iframe src="data:text/html,<script>window.__xss=56</script>"></iframe>',
    '<object data="data:text/html,<script>window.__xss=57</script>"></object>',
    '<embed src="data:text/html,<script>window.__xss=58</script>">',
    '<applet code="Evil.class"></applet>',
    '<frame src="javascript:window.__xss=59">',
    '<frameset><frame src="javascript:window.__xss=60"></frameset>',
    (
        '<form action="javascript:window.__xss=61">'
        '<button formaction="javascript:window.__xss=62">go</button></form>'
    ),
    '<input type="text" onfocus="window.__xss=63" autofocus>',
    '<textarea autofocus onfocus="window.__xss=64"></textarea>',
    '<select autofocus onfocus="window.__xss=65"><option>x</option></select>',
    # 69-77: Head/meta/link/style/template/media elements
    '<base href="https://evil.example/">',
    '<meta http-equiv="refresh" content="0;url=javascript:window.__xss=66">',
    '<link rel="stylesheet" href="https://evil.example/x.css">',
    "<style>body{background:url(javascript:window.__xss=67)}</style>",
    '<div style="width:expression(window.__xss=68)">css1</div>',
    "<div style=\"background-image:url('javascript:window.__xss=69')\">css2</div>",
    "<template><script>window.__xss=70</script></template>",
    '<slot onslotchange="window.__xss=71"></slot>',
    (
        '<audio src=x onerror="window.__xss=72"></audio>'
        '<video src=x onerror="window.__xss=73">'
        '<source src=x onerror="window.__xss=74"><track src=x></video>'
    ),
    # 78-88: Mutation XSS (mXSS), comments, CDATA, malformed/huge attributes
    '<noscript><p title="</noscript><img src=x onerror=window.__xss=75>">ok</p></noscript>',
    '<noscript><img src=x onerror="window.__xss=76"></noscript>',
    '<style></style><img src=x onerror="window.__xss=77">',
    "<!--<img src='--><img src=x onerror=window.__xss=78>'>",
    "<!--><script>window.__xss=79</script>-->",
    "<![CDATA[<script>window.__xss=80</script>]]>",
    '<?xml-stylesheet href="javascript:window.__xss=81"?>',
    '<canvas id=c></canvas><img src=x onerror="window.__xss=82">',
    '<a href="ok.html" xlink:href="javascript:window.__xss=83" xmlns:x="http://x">ns</a>',
    '<img src=x title="unclosed" onerror="window.__xss=84"',
    '<div title="' + ("A" * 50_000) + '" onclick="window.__xss=85">huge</div>',
    # 89-102: Additional v0.4.0 audit vectors (protocol-relative, mixed entities, polyglots)
    '<a href="//evil.example/payload">proto-rel</a>',
    '<img src="//evil.example/px.png" onerror="window.__xss=86">',
    '<a href="JaVa&#x09;ScRiPt:window.__xss=87">mixed-case</a>',
    '<a href="&#01;javascript:window.__xss=88">ctrl-prefix</a>',
    '<a href="&#x0B;javascript:window.__xss=89">vtab</a>',
    '<a href="data:application/xhtml+xml,<html xmlns=http://www.w3.org/1999/xhtml><script>window.__xss=90</script></html>">xhtml</a>',
    '<img src="data:image/svg+xml;base64,PHN2ZyBvbmxvYWQ9IndpbmRvdy5fX3hzcz05MSI+">b64svg</a>',
    '<isindex action="javascript:window.__xss=92" type=submit>',
    '<marquee onstart="window.__xss=93">m</marquee>',
    '<details open onbeforetoggle="window.__xss=94"><summary>t</summary></details>',
    '<a href="ok.html" ping="https://evil.example/log" onclick="window.__xss=95">ping</a>',
    (
        '<svg><use href="data:image/svg+xml;base64,'
        'PHN2ZyBpZD0ieCI+PHNjcmlwdD53aW5kb3cuX194c3M9OTY8L3NjcmlwdD48L3N2Zz4=#x"></use></svg>'
    ),
    '<div style="color:red" onanimationend="window.__xss=97"><style>@keyframes x{}</style></div>',
    "<!--<img src='--><img src=x/onerror=window.__xss=98>",
)


class _StrictInspector(HTMLParser):
    """Parse sanitized HTML and collect all emitted tags, attributes, and URLs."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, list[tuple[str, str | None]]]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag.lower(), [(k.lower(), v) for k, v in attrs]))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)


def _assert_sanitized_invariants(html_str: str, *, allow_heading_anchor: bool = False) -> None:
    from md2site.svgsafe import SVG_ALLOWED_ATTRS, SVG_ALLOWED_TAGS

    insp = _StrictInspector()
    insp.feed(html_str)
    insp.close()
    for tag, attrs in insp.tags:
        is_svg = tag in SVG_ALLOWED_TAGS
        assert tag in ALLOWED_TAGS or is_svg, f"Disallowed tag emitted: <{tag}> in {html_str!r}"
        allowed_for_tag = TAG_ATTRS.get(tag, frozenset())
        attr_dict = dict(attrs)
        is_heading_anchor = (
            allow_heading_anchor
            and tag == "a"
            and attr_dict.get("class") == "anchor"
            and attr_dict.get("aria-label") == "Link to this section"
        )
        for attr_name, attr_val in attrs:
            if is_heading_anchor and attr_name == "aria-label":
                continue
            assert not attr_name.startswith("on"), f"Event handler {attr_name!r} leaked"
            if is_svg:
                if attr_name in ("href", "xlink:href"):
                    assert tag == "use" and str(attr_val or "").startswith("#")
                elif not attr_name.startswith("aria-"):
                    assert attr_name in SVG_ALLOWED_ATTRS, (
                        f"Non-allowlisted SVG attr {attr_name!r} on <{tag}>"
                    )
                continue
            assert ":" not in attr_name, f"Namespaced attribute {attr_name!r} leaked"
            assert attr_name not in ("style", "srcdoc", "formaction"), (
                f"Dangerous attr {attr_name!r} leaked"
            )
            assert attr_name in GLOBAL_ATTRS or attr_name in allowed_for_tag, (
                f"Non-allowlisted attr {attr_name!r} on <{tag}>"
            )
            if attr_name in ("href", "src") and attr_val:
                compact = "".join(ch for ch in attr_val if ord(ch) > 0x20).lower()
                assert not compact.startswith(("javascript:", "vbscript:", "//"))
                if compact.startswith("data:"):
                    assert tag == "img" and attr_name == "src"
                    assert compact.startswith(
                        ("data:image/png", "data:image/jpeg", "data:image/gif", "data:image/webp")
                    )


def test_xss_vector_corpus_at_least_80_and_all_clean() -> None:
    assert len(XSS_VECTORS) >= 80
    for idx, vec in enumerate(XSS_VECTORS):
        cleaned, _stats = sanitize_html_fragment(vec)
        _assert_sanitized_invariants(cleaned)
        # Active script/style payloads must never execute or leak verbatim
        assert "<script" not in cleaned.lower(), f"Vector {idx} leaked <script>: {cleaned!r}"


def test_xss_corpus_end_to_end_markdown_render(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    docs.mkdir()
    body = "\n\n".join(f"### Vector {i}\n\n{vec}" for i, vec in enumerate(XSS_VECTORS))
    (docs / "index.md").write_text(f"# XSS Suite\n\n{body}\n", encoding="utf-8")

    cfg = Config(docs_dir=docs, output_dir=out, repo_root=tmp_path, html_policy="sanitize")
    res = run_pipeline(cfg, write=True)
    rendered = (out / "index.html").read_text(encoding="utf-8")
    # Inspect the inner contents of the rendered <article> element
    open_end = rendered.index(">", rendered.index("<article")) + 1
    close_start = rendered.index("</article>", open_end)
    article_body = rendered[open_end:close_start]
    _assert_sanitized_invariants(article_body, allow_heading_anchor=True)
    assert "<script" not in article_body.lower()
    assert "<style" not in article_body.lower()

    md21 = [d for d in res.site.diagnostics if d.code == MD2S021]
    assert len(md21) == 1
    assert md21[0].level == "info"
    assert "dropped" in md21[0].message.lower()


def test_sanitizer_unit_matrix_rules_and_caps(tmp_path: Path) -> None:
    # 1. Allowed tags and attributes pass cleanly with zero drops
    safe = (
        '<figure id="fig1" class="box" dir="ltr" lang="en" title="Caption">'
        '<img src="https://example.com/a.png" alt="Pic" width="100" height="50" loading="lazy">'
        '<figcaption><a href="https://example.com" target="_blank">Visit</a> '
        '<time datetime="2026-12-13">Dec 13</time></figcaption></figure>'
        "<details open><summary>More</summary><table><tr>"
        '<th scope="col" colspan="2" rowspan="1">Hdr</th></tr></table></details>'
    )
    cleaned, stats = sanitize_html_fragment(safe)
    assert stats.dropped_tags == 0
    assert stats.dropped_attrs == 0
    assert 'rel="noopener noreferrer"' in cleaned
    assert "<details open>" in cleaned
    assert 'colspan="2"' in cleaned
    assert 'src="https://example.com/a.png"' in cleaned

    # 2. img data URI allowlist & http rejection on img src
    ok_png, st_png = sanitize_html_fragment('<img src="data:image/png;base64,iVBOR==" alt="p">')
    assert st_png.dropped_attrs == 0 and "data:image/png;base64" in ok_png
    bad_svg, st_svg = sanitize_html_fragment('<img src="data:image/svg+xml;base64,PHN2Zz4=">')
    assert st_svg.dropped_attrs == 1 and "src=" not in bad_svg
    bad_http_img, st_http = sanitize_html_fragment('<img src="http://example.com/a.png">')
    assert st_http.dropped_attrs == 1 and "src=" not in bad_http_img

    # 3. Text retention vs script/style discard
    kept, st_kept = sanitize_html_fragment("<iframe src='x'>Inner Text</iframe>")
    assert kept == "Inner Text" and st_kept.dropped_tags == 1
    discarded, st_disc = sanitize_html_fragment(
        "Before<script>secretJs()</script><style>.x{}</style>After"
    )
    assert discarded == "BeforeAfter"
    assert "secretJs" not in discarded and ".x{}" not in discarded
    assert st_disc.dropped_tags == 2

    # 4. Caps fail closed (escape)
    over_bytes, st_bytes = sanitize_html_fragment("<div>ok</div>" * 20, max_bytes=30)
    assert st_bytes.capped is True and st_bytes.dropped_tags == 1
    assert "&lt;div&gt;" in over_bytes

    deep = "<div>" * 20 + "x" + "</div>" * 20
    over_depth, st_depth = sanitize_html_fragment(deep, max_depth=5)
    assert st_depth.capped is True and st_depth.dropped_tags == 1
    assert "&lt;div&gt;" in over_depth

    # 5. Config validation & aliases
    (tmp_path / "md2site.config.json").write_text(
        json.dumps({"html_policy": "sanitize"}), encoding="utf-8"
    )
    cfg = load_config(tmp_path)
    assert cfg.html_policy == "sanitize" and cfg.allow_html is True

    (tmp_path / "md2site.config.json").write_text(
        json.dumps({"allow_html": False}), encoding="utf-8"
    )
    cfg_esc = load_config(tmp_path)
    assert cfg_esc.html_policy == "escape" and cfg_esc.allow_html is False

    (tmp_path / "md2site.config.json").write_text(
        json.dumps({"html_policy": "bogus"}), encoding="utf-8"
    )
    with pytest.raises(ConfigError, match="html_policy"):
        load_config(tmp_path)


def test_sanitizer_non_interference_with_trusted_features_and_byte_identity(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    docs.mkdir()
    (docs / "index.md").write_text(
        "# Home\n\n"
        "<!-- md2site-ignore MD2S001 -->\n"
        "[Ignored](missing.md)\n\n"
        "> [!NOTE]\n> Callout\n\n"
        '=== "A"\n    Tab A\n=== "B"\n    Tab B\n\n'
        "- [x] Done task\n"
        "- [ ] Todo task\n\n"
        "Math $x^2$ and `inline`.\n\n"
        "[Styled](sub.mdx){ .btn }\n\n"
        "<script>bad()</script>\n"
        '<span onclick="bad()">hi</span>\n',
        encoding="utf-8",
    )
    (docs / "sub.mdx").write_text(
        "import x from 'y';\n\n# MDX Page\n\n"
        '<Tabs>\n<TabItem label="One">'
        "Safe *tab* <img src=x onerror=alert(1)></TabItem>\n</Tabs>\n\n"
        '<Card title="Hello">Body</Card>\n',
        encoding="utf-8",
    )

    cfg = Config(docs_dir=docs, output_dir=out, repo_root=tmp_path, html_policy="sanitize")
    res = run_pipeline(cfg, write=True)

    idx_html = (out / "index.html").read_text(encoding="utf-8")
    assert 'class="callout callout-note"' in idx_html
    assert 'class="tabs"' in idx_html
    assert 'class="task-list-item-checkbox"' in idx_html
    assert 'class="btn"' in idx_html
    assert "x^2" in idx_html
    assert "bad()" not in idx_html
    assert "onclick" not in idx_html
    assert "<span>hi</span>" in idx_html

    sub_html = (out / "sub.html").read_text(encoding="utf-8")
    assert 'class="mdx-component"' in sub_html
    assert 'data-component="Card"' in sub_html
    assert 'data-prop-title="Hello"' in sub_html
    assert 'role="tab"' in sub_html
    assert "onerror" not in sub_html

    # Exactly 1 MD2S021 for index.md (ignoring md2site-ignore) and 1 for sub.mdx
    idx_md21 = [d for d in res.site.diagnostics if d.file == "index.md" and d.code == MD2S021]
    assert len(idx_md21) == 1
    assert "disallowed element" in idx_md21[0].message and "attribute" in idx_md21[0].message

    # Verify allow and escape policies are byte-identical to allow_html True / False
    fixture_docs = Path(__file__).resolve().parent / "fixtures" / "site_full" / "docs"
    for legacy_bool, policy in ((True, "allow"), (False, "escape")):
        c1 = tmp_path / f"copy_{policy}_1"
        o1 = tmp_path / f"out_{policy}_1"
        o2 = tmp_path / f"out_{policy}_2"
        shutil.copytree(fixture_docs, c1)
        run_pipeline(
            Config(docs_dir=c1, output_dir=o1, repo_root=tmp_path, allow_html=legacy_bool),
            write=True,
        )
        run_pipeline(
            Config(docs_dir=c1, output_dir=o2, repo_root=tmp_path, html_policy=policy),
            write=True,
        )
        b1 = {
            p.relative_to(o1).as_posix(): p.read_bytes()
            for p in sorted(o1.rglob("*"))
            if p.is_file() and ".md2site-cache/" not in p.relative_to(o1).as_posix()
        }
        b2 = {
            p.relative_to(o2).as_posix(): p.read_bytes()
            for p in sorted(o2.rglob("*"))
            if p.is_file() and ".md2site-cache/" not in p.relative_to(o2).as_posix()
        }
        assert b1 == b2

    # Direct parse smoke check for page.text dropping script body
    eng = make_engine(Config(docs_dir=docs, html_policy="sanitize"))
    pg = Page(
        src=docs / "t.md",
        rel=PurePosixPath("t.md"),
        out_rel=PurePosixPath("t.html"),
        title="t",
        order=None,
        hidden=False,
        draft=False,
        aliases=(),
        tags=(),
        meta={},
    )
    parse(pg, "Visible <script>secretScriptText</script> end.\n", eng, body_line_offset=0)
    assert "secretScriptText" not in pg.text
    assert "Visible end." in pg.text
    rendered_pg = render(pg, eng)
    assert "secretScriptText" not in rendered_pg
