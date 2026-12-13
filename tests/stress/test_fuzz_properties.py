"""Property-based fuzzing invariants using Hypothesis (Prompt 21 Task 1)."""

from __future__ import annotations

import json
import os
import posixpath
import tempfile
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import unquote

import pytest

pytest.importorskip("hypothesis")

from hypothesis import HealthCheck, example, given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from md2site.build import run_pipeline
from md2site.config import Config
from md2site.diagnostics import MD2S005, MD2S020
from md2site.frontmatter import split_front_matter
from md2site.links import resolve_site
from md2site.markdown import make_engine, parse, render
from md2site.model import Page, Site
from md2site.nav import build_nav, flatten
from md2site.navimport import parse_mkdocs_nav, parse_summary_or_sidebar
from md2site.paths import assign_out_rels
from md2site.search import build_search_index_js
from tests.stress.harness import tree_hash
from tests.stress.strategies import filenames, hrefs, markdown_text

pytestmark = [pytest.mark.stress, pytest.mark.timeout(600)]

# Register Hypothesis profiles: quick=50, ci=100, nightly=2000 examples
settings.register_profile(
    "quick", max_examples=50, deadline=None, suppress_health_check=[HealthCheck.too_slow]
)
settings.register_profile(
    "ci", max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow]
)
settings.register_profile(
    "nightly", max_examples=2000, deadline=None, suppress_health_check=[HealthCheck.too_slow]
)

_ENV_PROFILE = os.environ.get("MD2SITE_HYPOTHESIS_PROFILE", "quick")
if _ENV_PROFILE not in ("quick", "ci", "nightly"):
    _ENV_PROFILE = "quick"
settings.load_profile(_ENV_PROFILE)


class _HtmlInspector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.anchors: list[tuple[str, dict[str, str]]] = []
        self.media_srcs: list[str] = []
        self.scripts: list[dict[str, str]] = []
        self.ids: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k: (v or "") for k, v in attrs}
        if attr_map.get("id"):
            self.ids.add(attr_map["id"])
        if tag == "a" and "href" in attr_map:
            self.anchors.append((attr_map["href"], attr_map))
        elif tag == "img" and "src" in attr_map:
            self.media_srcs.append(attr_map["src"])
        elif tag == "script":
            self.scripts.append(attr_map)


def _in_memory_parse_resolve_render(
    docs_map: dict[str, str],
    *,
    allow_html: bool = True,
) -> tuple[Site, dict[str, str]]:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        docs = root / "docs"
        out = root / "_site"
        docs.mkdir()
        rels: list[PurePosixPath] = []
        for rel_str, text in sorted(docs_map.items()):
            p = docs / rel_str
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
            rels.append(PurePosixPath(rel_str))

        cfg = Config(docs_dir=docs, output_dir=out, repo_root=root, allow_html=allow_html)
        out_map, diags = assign_out_rels(rels)
        eng = make_engine(cfg)
        pages: list[Page] = []
        for rel in rels:
            raw = (docs / rel).read_text(encoding="utf-8")
            meta, body, offset, fm_err = split_front_matter(raw)
            if fm_err is not None:
                diags.append(_make_fm_diag(rel.as_posix(), fm_err))
            p = Page(
                src=docs / rel,
                rel=rel,
                out_rel=out_map[rel],
                title=str(meta.get("title") or rel.stem),
                order=None,
                hidden=bool(meta.get("hidden", False)),
                draft=False,
                aliases=(),
                tags=(),
                meta=meta,
            )
            parse(p, body, eng, body_line_offset=offset)
            pages.append(p)

        site = Site(cfg, pages, build_nav(pages), {}, [], list(diags))
        resolve_site(site)
        rendered = {p.rel.as_posix(): render(p, eng) for p in pages}
        return site, rendered


def _make_fm_diag(file_rel: str, msg: str) -> Any:
    from md2site.model import Diagnostic

    return Diagnostic(level="warning", code="MD2S009", file=file_rel, line=1, message=msg)


@example(body="# T\n\n[[unclosed [a](b) ![x](y)\n```py\nx\n")
@given(body=markdown_text())
def test_prop_1_parse_resolve_render_never_raises(body: str) -> None:
    site, rendered = _in_memory_parse_resolve_render({"index.md": body, "other.md": "# Other\n"})
    assert "index.md" in rendered
    assert len(site.pages) == 2


@example(body="# Title\n\n- [Other](./other)\n- [Broken](./missing)\n- [[Missing]]\n")
@given(body=markdown_text())
def test_prop_2_resolve_idempotent(body: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        docs = root / "docs"
        docs.mkdir()
        (docs / "index.md").write_text(body, encoding="utf-8")
        (docs / "other.md").write_text("# Other\n\n## Sub\n", encoding="utf-8")
        cfg = Config(docs_dir=docs, output_dir=root / "_site", repo_root=root)
        eng = make_engine(cfg)
        p1 = Page(
            src=docs / "index.md",
            rel=PurePosixPath("index.md"),
            out_rel=PurePosixPath("index.html"),
            title="Index",
            order=None,
            hidden=False,
            draft=False,
            aliases=(),
            tags=(),
            meta={},
        )
        p2 = Page(
            src=docs / "other.md",
            rel=PurePosixPath("other.md"),
            out_rel=PurePosixPath("other.html"),
            title="Other",
            order=None,
            hidden=False,
            draft=False,
            aliases=(),
            tags=(),
            meta={},
        )
        _, b1, o1, _ = split_front_matter(body)
        parse(p1, b1, eng, body_line_offset=o1)
        parse(p2, "# Other\n\n## Sub\n", eng)
        site = Site(cfg, [p1, p2], build_nav([p1, p2]), {}, [], [])

        resolve_site(site)
        first_html = {p.rel.as_posix(): render(p, eng) for p in site.pages}
        first_diags = list(site.diagnostics)

        resolve_site(site)
        second_html = {p.rel.as_posix(): render(p, eng) for p in site.pages}
        second_diags = list(site.diagnostics)

        assert first_html == second_html
        assert first_diags == second_diags


@example(href="guide\\setup")
@example(href="javascript:alert(1)")
@example(href="vbscript:msgbox(1)")
@example(href="irc://irc.libera.chat/#jekyll")
@given(href=hrefs)
def test_prop_3_url_shape_and_no_dangerous_schemes(href: str) -> None:
    safe_href = href.replace("\n", "").replace(")", "")
    md = f"# Home\n\n- [Link](<{safe_href}>)\n"
    _site, rendered = _in_memory_parse_resolve_render(
        {"index.md": md, "guide/setup.md": "# Setup\n", "other.md": "# Other\n"},
        allow_html=False,
    )
    inspector = _HtmlInspector()
    inspector.feed(rendered["index.md"])
    inspector.close()
    for val, attrs in inspector.anchors:
        low = val.strip().lower()
        assert not low.startswith(("javascript:", "data:", "vbscript:")), (
            f"dangerous href emitted: {val!r}"
        )
        if "broken-link" in attrs.get("class", "").split():
            continue
        if attrs.get("data-scheme"):
            continue
        if low.startswith(("http://", "https://", "//", "mailto:", "tel:", "#")) or val == "":
            continue
        assert "\\" not in val, f"backslash in href: {val!r}"
        if not low.startswith(("file://", "vscode://")):
            assert not val.startswith("/"), f"root-absolute href emitted: {val!r}"
            assert not val.endswith("/"), f"trailing-slash href emitted: {val!r}"


@example(href="/nonexistent-page")
@example(href="./sub/target")
@given(href=st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789_-./#", min_size=1, max_size=30))
def test_prop_4_no_silent_drops(href: str) -> None:
    md = f"# Home\n\n[Ref]({href})\n"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        docs = root / "docs"
        out = root / "_site"
        docs.mkdir()
        (docs / "index.md").write_text(md, encoding="utf-8")
        (docs / "sub").mkdir()
        (docs / "sub" / "target.md").write_text("# Target\n\n## Sec\n", encoding="utf-8")
        res = run_pipeline(Config(docs_dir=docs, output_dir=out, repo_root=root), write=True)
        html = (out / "index.html").read_text(encoding="utf-8")
        inspector = _HtmlInspector()
        inspector.feed(html)
        inspector.close()

        ref_links = [
            (h, a)
            for h, a in inspector.anchors
            if "header" not in a.get("class", "") and "anchor" not in a.get("class", "")
        ]
        if ref_links:
            out_href, attrs = ref_links[0]
            if "broken-link" in attrs.get("class", "").split():
                assert len(res.diagnostics) >= 1
            elif out_href.startswith("#"):
                pass
            else:
                path_part = out_href.split("#", 1)[0].split("?", 1)[0]
                if path_part:
                    resolved = posixpath.normpath(unquote(path_part))
                    assert (out / resolved).is_file() or any(
                        d.code == "MD2S007" for d in res.diagnostics
                    )


@example(evil='<script>alert(1)</script>" onclick="alert(1)')
@given(evil=st.text(alphabet="abcdefghijklmnopqrstuvwxyz<>\"'&/=_ ", min_size=1, max_size=50))
def test_prop_5_escaping_prevents_script_injection(evil: str) -> None:
    clean = evil.replace("\n", " ").replace("`", "")
    md = (
        f'---\ntitle: "{clean.replace(chr(34), "")}"\n---\n\n'
        f"# {clean}\n\n"
        f"[{clean.replace(']', '')}](./index.md)\n"
    )
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        docs = root / "docs"
        out = root / "_site"
        docs.mkdir()
        (docs / "index.md").write_text(md, encoding="utf-8")
        run_pipeline(
            Config(
                docs_dir=docs, output_dir=out, repo_root=root, site_title=clean, allow_html=False
            ),
            write=True,
        )
        html = (out / "index.html").read_text(encoding="utf-8")
        inspector = _HtmlInspector()
        inspector.feed(html)
        inspector.close()
        for script_attrs in inspector.scripts:
            src = script_attrs.get("src", "")
            # Only built-in assets scripts or single inline theme-init script allowed
            assert src in (
                "",
                "./assets/app.js",
                "./assets/search.js",
                "./assets/vendor/mermaid.min.js",
                "assets/app.js",
                "assets/search.js",
                "assets/vendor/mermaid.min.js",
            ) or src.endswith(("/assets/app.js", "/assets/search.js", "/assets/search-core.js"))
        article = html.split("<article", 1)[-1].split("</article>", 1)[0]
        art_insp = _HtmlInspector()
        art_insp.feed(article)
        art_insp.close()
        assert art_insp.scripts == [], f"Unexpected <script> in article body: {art_insp.scripts}"


@example(names=["alpha", "beta", "gamma"])
@given(
    names=st.lists(
        filenames.filter(lambda s: s.lower() not in ("index", "readme")),
        min_size=1,
        max_size=5,
        unique_by=lambda s: s.lower(),
    )
)
def test_prop_6_determinism_shuffled_creation_order(names: list[str]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        hashes: list[str] = []
        for idx, order in enumerate((names, list(reversed(names)))):
            docs = root / f"docs_{idx}"
            out = root / f"out_{idx}"
            docs.mkdir()
            (docs / "index.md").write_text("# Home\n", encoding="utf-8")
            for n in order:
                (docs / f"{n}.md").write_text(
                    f"# {n}\n\nLink to [Home](index).\n", encoding="utf-8"
                )
            run_pipeline(Config(docs_dir=docs, output_dir=out, repo_root=root), write=True)
            hashes.append(tree_hash(out))
        assert hashes[0] == hashes[1]


@example(headings=["Setup", "Setup", "API {@}", "Part {#custom}"], frag="setup")
@given(
    headings=st.lists(
        st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789 _-{#}", min_size=1, max_size=24),
        min_size=1,
        max_size=12,
    ),
    frag=st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789_-", min_size=1, max_size=16),
)
def test_prop_7_heading_ids_unique_and_fragments_checked(headings: list[str], frag: str) -> None:
    body_lines = [f"## {h.replace(chr(10), ' ')}" for h in headings] + [f"\n[Jump](#{frag})\n"]
    site, _ = _in_memory_parse_resolve_render({"index.md": "# Top\n\n" + "\n".join(body_lines)})
    page = site.pages[0]
    ids = [h.id for h in page.headings]
    assert len(ids) == len(set(ids)), f"Duplicate heading ids: {ids}"
    if frag in ids:
        assert not any(d.code == MD2S005 and d.target == f"#{frag}" for d in site.diagnostics)
    else:
        assert any(d.code == MD2S005 and d.target == f"#{frag}" for d in site.diagnostics)


@example(raw="---\nkey: [unclosed\n")
@given(raw=st.text(min_size=0, max_size=300))
def test_prop_8_frontmatter_never_raises(raw: str) -> None:
    meta, body, offset, err = split_front_matter(raw)
    assert isinstance(meta, dict)
    assert isinstance(body, str)
    assert isinstance(offset, int)
    assert err is None or isinstance(err, str)


@example(evil_title="</script><script>\u2028\u2029\"'", evil_body="</script><script>\u2028")
@given(
    evil_title=st.text(min_size=0, max_size=60),
    evil_body=st.text(min_size=0, max_size=120),
)
def test_prop_9_search_index_js_safe(evil_title: str, evil_body: str) -> None:
    p = Page(
        src=Path("/docs/index.md"),
        rel=PurePosixPath("index.md"),
        out_rel=PurePosixPath("index.html"),
        title=evil_title,
        order=None,
        hidden=False,
        draft=False,
        aliases=(),
        tags=(),
        meta={},
        headings=[],
        tokens=[],
        text=evil_body,
    )
    site = Site(Config(), [p], [], {}, [], [])
    js = build_search_index_js(site)
    assert "</script" not in js.lower()
    assert "\u2028" not in js
    assert "\u2029" not in js
    assert js.startswith("window.__MD2SITE_INDEX__=")
    payload = js.removeprefix("window.__MD2SITE_INDEX__=").rstrip(";\n")
    parsed = json.loads(payload)
    assert isinstance(parsed, list) and len(parsed) == 1


@example(body="# Home\n\n- [Broken](./nope)\n- [[MissingWiki]]\n- [Bad](#missing)\n")
@given(body=markdown_text())
def test_prop_10_check_and_build_diagnostics_identical(body: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        docs = root / "docs"
        out = root / "_site"
        docs.mkdir()
        (docs / "index.md").write_text(body, encoding="utf-8")
        (docs / "other.md").write_text("# Other\n", encoding="utf-8")
        cfg = Config(docs_dir=docs, output_dir=out, repo_root=root)
        check_res = run_pipeline(cfg, write=False)
        build_res = run_pipeline(cfg, write=True)
        assert check_res.diagnostics == build_res.diagnostics


@given(
    kind=st.sampled_from(["summary", "mkdocs"]),
    unlisted_mode=st.sampled_from(["append", "hide"]),
    page_count=st.integers(min_value=2, max_value=8),
    entries=st.lists(
        st.tuples(
            st.integers(min_value=0, max_value=9),  # >= page_count triggers missing target
            st.booleans(),  # indented inside section
        ),
        min_size=1,
        max_size=10,
    ),
)
def test_prop_11_imported_nav_invariants(
    kind: str,
    unlisted_mode: str,
    page_count: int,
    entries: list[tuple[int, bool]],
) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        docs = root / "docs"
        out = root / "_site"
        docs.mkdir()
        page_rels = [f"p{i}.md" for i in range(page_count)]
        for rel in page_rels:
            (docs / rel).write_text(f"# Title {rel}\n", encoding="utf-8")

        if kind == "summary":
            lines = ["# Summary\n", "- Section Group"]
            for idx, (target_i, nested) in enumerate(entries):
                tgt = f"p{target_i}.md"
                pref = "  - " if nested else "- "
                lines.append(f"{pref}[Label {idx}]({tgt})")
            (docs / "SUMMARY.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        else:
            lines = ["site_name: Fuzz", "nav:", "  - Section Group:"]
            in_sec = True
            for idx, (target_i, nested) in enumerate(entries):
                tgt = f"p{target_i}.md"
                if nested:
                    if not in_sec:
                        lines.append("  - Group Again:")
                        in_sec = True
                    lines.append(f"      - Label {idx}: {tgt}")
                else:
                    in_sec = False
                    lines.append(f"  - Label {idx}: {tgt}")
            (docs / "mkdocs.yml").write_text("\n".join(lines) + "\n", encoding="utf-8")

        cfg = Config(
            docs_dir=docs,
            output_dir=out,
            repo_root=root,
            nav_from=kind,
            nav_unlisted=unlisted_mode,
        )
        res = run_pipeline(cfg, write=True)
        nav_pages = {p.rel.as_posix() for p in flatten(res.site.nav)}

        # Duplicate tracking & missing target warnings match inputs
        listed_valid: set[str] = set()
        expected_missing = 0
        expected_dups = 0
        for target_i, _ in entries:
            tgt = f"p{target_i}.md"
            if target_i < page_count:
                if tgt in listed_valid:
                    expected_dups += 1
                listed_valid.add(tgt)
            else:
                expected_missing += 1

        md20_warn = [d for d in res.diagnostics if d.code == MD2S020 and d.level == "warning"]
        md20_info = [d for d in res.diagnostics if d.code == MD2S020 and d.level == "info"]
        assert len(md20_warn) == expected_missing
        assert len(md20_info) == expected_dups
        assert all(d.line is not None for d in (*md20_warn, *md20_info))

        if unlisted_mode == "append":
            assert set(page_rels).issubset(nav_pages)
        else:
            assert nav_pages == listed_valid


@given(raw=st.text(min_size=0, max_size=400))
def test_prop_12_nav_parsers_never_raise(raw: str) -> None:
    s_items, s_diags = parse_summary_or_sidebar(raw, nav_display_file="SUMMARY.md", is_summary=True)
    m_items, m_diags = parse_mkdocs_nav(raw, nav_display_file="mkdocs.yml")
    assert isinstance(s_items, list) and isinstance(s_diags, list)
    assert isinstance(m_items, list) and isinstance(m_diags, list)


@given(raw=st.text(min_size=0, max_size=250))
def test_prop_13_search_tokenizer_and_query_invariants(raw: str) -> None:
    from tests.search_ref import parse_query, tokenize

    tokens = tokenize(raw)
    assert isinstance(tokens, list)
    for tok in tokens:
        assert tok
        # Idempotent on every non-CJK token (and single-char/bigram CJK tokens emit self cleanly)
        assert tokenize(tok) == [tok]
    pq = parse_query(raw)
    total_terms = (
        len(pq["posTerms"])
        + len(pq["negTerms"])
        + len(pq["tagFilters"])
        + len(pq["titleFilters"])
        + len(pq["inFilters"])
        + sum(len(p) for p in pq["phrases"])
        + sum(len(p) for p in pq["negPhrases"])
    )
    assert total_terms <= 8


@given(payload=st.text(min_size=0, max_size=200))
def test_prop_14_search_index_and_dom_escaping(payload: str) -> None:
    from md2site.search import render_search_index_js

    candidate = f"</script><img src=x onerror=alert(1)>{payload}\u2028\u2029"
    js_str = render_search_index_js([{"t": candidate, "u": "p.html", "h": [], "b": candidate}])
    assert "</script" not in js_str.lower()
    assert "\u2028" not in js_str and "\u2029" not in js_str
    search_js = (
        Path(__file__).resolve().parents[2] / "src" / "md2site" / "static" / "js" / "search.js"
    ).read_text(encoding="utf-8")
    assert "innerHTML" not in search_js


@given(
    body=markdown_text(),
    name_frag=st.text(
        alphabet="abcdefghijklmnopqrstuvwxyz0123456789_- \"<>'&",
        min_size=1,
        max_size=24,
    ),
)
def test_prop_15_obsidian_escaping_and_parse_invariants(
    body: str,
    name_frag: str,
) -> None:
    import html
    import tempfile
    from pathlib import PurePosixPath

    from md2site.config import Config
    from md2site.links import resolve_site_with_index
    from md2site.markdown import make_engine, parse, render
    from md2site.model import Page, Site

    with tempfile.TemporaryDirectory() as td:
        docs = Path(td) / "docs"
        docs.mkdir()
        cfg = Config(docs_dir=docs, output_dir=Path(td) / "out", obsidian=True, allow_html=False)
        eng = make_engine(cfg)
        safe_tag = "t_" + "".join(c for c in name_frag if c.isalnum() or c in "_-")
        alias_val = f'alias_{name_frag}_<script>"x'
        page = Page(
            src=docs / "note.md",
            rel=PurePosixPath("note.md"),
            out_rel=PurePosixPath("note.html"),
            title=f"Title {name_frag}",
            order=None,
            hidden=False,
            draft=False,
            aliases=(alias_val,),
            tags=(safe_tag,) if len(safe_tag) > 2 else ("tag",),
            meta={},
        )
        text = f"[[{alias_val}]] ![[{name_frag}#^blk]] #{safe_tag}\n\n{body}"
        parse(page, text, eng, body_line_offset=0)
        site = Site(
            config=cfg, pages=[page], nav=[], by_rel={page.rel: page}, assets=[], diagnostics=[]
        )
        resolve_site_with_index(site)
        rendered = render(page, eng)
        assert "<script>" not in rendered.lower()
        assert html.escape(alias_val, quote=True) in rendered or "note.html" in rendered


@given(
    frags=st.lists(
        st.tuples(
            st.sampled_from(
                [
                    "a",
                    "img",
                    "div",
                    "span",
                    "script",
                    "style",
                    "svg",
                    "math",
                    "iframe",
                    "noscript",
                    "details",
                    "p",
                    "form",
                    "template",
                ]
            ),
            st.sampled_from(
                [
                    "href",
                    "src",
                    "onclick",
                    "onerror",
                    "style",
                    "srcdoc",
                    "formaction",
                    "xlink:href",
                    "title",
                    "id",
                    "target",
                    "open",
                ]
            ),
            st.sampled_from(
                [
                    "javascript:alert(1)",
                    "jav&#x09;ascript:alert(1)",
                    "data:text/html,<script>1</script>",
                    "data:image/svg+xml,<svg>",
                    "data:image/png;base64,AAA=",
                    "https://example.com/a",
                    "_blank",
                    "</noscript><img src=x onerror=alert(1)>",
                    "expression(alert(1))",
                    "hello",
                ]
            ),
            st.sampled_from(['"', "'", ""]),
            st.booleans(),
        ),
        min_size=1,
        max_size=12,
    )
)
def test_prop_16_sanitizer_tagsoup_allowlist(
    frags: list[tuple[str, str, str, str, bool]],
) -> None:
    from md2site.sanitize import sanitize_html_fragment
    from tests.test_sanitize import _assert_sanitized_invariants

    parts: list[str] = []
    for tag, attr, val, q, close_tag in frags:
        attr_seg = f"{attr}={q}{val}{q}" if q else f"{attr}={val.split()[0]}"
        parts.append(f"<{tag} {attr_seg}>inner")
        if close_tag:
            parts.append(f"</{tag}>")
    soup = "".join(parts)
    cleaned, _stats = sanitize_html_fragment(soup)
    _assert_sanitized_invariants(cleaned)
    assert "<script" not in cleaned.lower()
    assert "<style" not in cleaned.lower()
