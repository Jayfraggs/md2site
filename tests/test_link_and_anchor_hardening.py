"""Tests for Prompt 31 URI schemes, query links, excluded dirs, and HTML/footnote anchors."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

import pytest

from md2site.build import run_pipeline
from md2site.config import Config
from md2site.diagnostics import MD2S001, MD2S002, MD2S005, MD2S006, MD2S007, MD2S016
from md2site.links import (
    AnchorIndex,
    build_index,
    classify,
    classify_with_scheme,
    resolve_relative,
    resolve_site,
    scan_uri_scheme,
)
from md2site.markdown import extract_html_anchor_ids, make_engine, parse
from md2site.model import Page, Site
from md2site.nav import build_nav
from md2site.scanner import scan


def _make_page(rel: str, out_rel: str | None = None) -> Page:
    rel_p = PurePosixPath(rel)
    if out_rel is None:
        out_p = (
            rel_p.with_name("index.html")
            if rel_p.stem in ("index", "README")
            else rel_p.with_suffix(".html")
        )
    else:
        out_p = PurePosixPath(out_rel)
    return Page(
        src=Path("/docs") / rel,
        rel=rel_p,
        out_rel=out_p,
        title=rel_p.stem,
        order=None,
        hidden=False,
        draft=False,
        aliases=(),
        tags=(),
        meta={},
    )


# 44-row table covering URI schemes, Windows drives, line specs, query/fragment, and local shapes.
@pytest.mark.parametrize(
    ("href", "expected_kind", "expected_scheme"),
    [
        ("irc://irc.libera.chat/#jekyll", "external_scheme", "irc"),
        ("IRC://IRC.LIBERA.CHAT/#jekyll", "external_scheme", "irc"),
        ("ftp://example.com/pub/file.tar.gz", "external_scheme", "ftp"),
        ("ftps://example.com/archive.zip", "external_scheme", "ftps"),
        ("ssh://git@example.com/org/repo.git", "external_scheme", "ssh"),
        ("git+ssh://git@github.com/org/repo.git", "external_scheme", "git+ssh"),
        ("slack://channel?team=T1&id=C2", "external_scheme", "slack"),
        ("sms:+15551234567", "external_scheme", "sms"),
        ("vscode://file/path/to/main.py:10", "external_scheme", "vscode"),
        ("cursor://file/path/to/app.py:42", "external_scheme", "cursor"),
        ("magnet:?xt=urn:btih:1234", "external_scheme", "magnet"),
        ("news:comp.lang.python", "external_scheme", "news"),
        ("urn:isbn:0451450523", "external_scheme", "urn"),
        ("z39.50r://example.com:210/db", "external_scheme", "z39.50r"),
        ("custom-scheme.v1+beta:payload", "external_scheme", "custom-scheme.v1+beta"),
        ("s" * 64 + ":ok", "external_scheme", "s" * 64),
        ("s" * 65 + ":too_long", "relative", None),
        ("http://example.com", "external", "http"),
        ("https://example.com/docs?q=1#top", "external", "https"),
        ("HTTPS://EXAMPLE.COM", "external", "https"),
        ("//cdn.example.com/app.js", "external", None),
        ("mailto:docs@example.com", "mailto_tel", "mailto"),
        ("MAILTO:docs@example.com", "mailto_tel", "mailto"),
        ("tel:+1-555-0100", "mailto_tel", "tel"),
        ("javascript:alert(1)", "scheme_ignored", "javascript"),
        ("JAVASCRIPT:void(0)", "scheme_ignored", "javascript"),
        ("data:text/html,<script>alert(1)</script>", "scheme_ignored", "data"),
        ("vbscript:msgbox(1)", "scheme_ignored", "vbscript"),
        ("VBSCRIPT:CreateObject()", "scheme_ignored", "vbscript"),
        ("C:/Users/dev/file.md", "relative", None),
        ("D:\\repo\\docs\\guide.md", "relative", None),
        ("z:/archive/spec.md", "relative", None),
        ("1abc:not-rfc3986", "relative", None),
        ("+plus:not-rfc3986", "relative", None),
        ("./sub/foo:bar.md", "relative", None),
        ("dir/file.py:42", "relative", None),
        ("server.py:42", "relative", None),
        ("server.py:10-20", "relative", None),
        ("?q=search", "relative", None),
        ("?q=search#sec", "relative", None),
        ("/?q=search", "absolute", None),
        ("/guide/setup", "absolute", None),
        ("#section-1", "anchor", None),
        ("   ", "empty", None),
    ],
)
def test_scheme_classification_table(
    href: str, expected_kind: str, expected_scheme: str | None
) -> None:
    kind, scheme = classify_with_scheme(href)
    assert kind == expected_kind
    assert classify(href) == expected_kind
    assert scheme == expected_scheme
    if expected_scheme is not None:
        assert scan_uri_scheme(href) == expected_scheme


@pytest.mark.parametrize("link_style", ["auto", "strict"])
@pytest.mark.parametrize(
    ("source_rel", "href", "expected_target_rel", "expected_query", "expected_frag"),
    [
        ("index.md", "?q=term", "index.md", "q=term", None),
        ("index.md", "?q=term#top", "index.md", "q=term", "top"),
        ("page.md", "?q=term", "page.md", "q=term", None),
        ("page.md", "?q=a&b=2#sec", "page.md", "q=a&b=2", "sec"),
        ("page.md", "#sec", "page.md", None, "sec"),
        ("page.md", "", "page.md", None, None),
        ("guide/setup.md", "?tab=cli", "guide/setup.md", "tab=cli", None),
        ("guide/setup.md", "?tab=cli#install", "guide/setup.md", "tab=cli", "install"),
        ("guide/setup.md", "/?q=root", "index.md", "q=root", None),
        ("guide/setup.md", "/?q=root#top", "index.md", "q=root", "top"),
    ],
)
def test_query_and_fragment_links_resolve_correctly(
    link_style: str,
    source_rel: str,
    href: str,
    expected_target_rel: str,
    expected_query: str | None,
    expected_frag: str | None,
) -> None:
    pages = {
        PurePosixPath("index.md"): _make_page("index.md"),
        PurePosixPath("page.md"): _make_page("page.md"),
        PurePosixPath("guide/setup.md"): _make_page("guide/setup.md"),
    }
    src_page = pages[PurePosixPath(source_rel)]
    res = resolve_relative(
        src_page,
        href,
        docs_dir=Path("/docs"),
        repo_root=Path("/repo"),
        pages_by_rel=pages,
        exists=lambda _p: False,
        link_style=link_style,
    )
    assert res.kind == "page"
    assert res.page is not None
    assert res.page.rel.as_posix() == expected_target_rel
    assert res.query == expected_query
    assert res.fragment == expected_frag


def test_hypothesis_query_or_hash_href_resolves_to_source_page() -> None:
    hypothesis = pytest.importorskip("hypothesis")
    st = pytest.importorskip("hypothesis.strategies")

    @hypothesis.given(
        prefix=st.sampled_from(["?", "#"]),
        body=st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789_=&%-", min_size=0, max_size=24),
        source_rel=st.sampled_from(["index.md", "page.md", "guide/setup.md"]),
        link_style=st.sampled_from(["auto", "strict"]),
    )
    @hypothesis.settings(max_examples=80, deadline=None)
    def _run(prefix: str, body: str, source_rel: str, link_style: str) -> None:
        pages = {
            PurePosixPath("index.md"): _make_page("index.md"),
            PurePosixPath("page.md"): _make_page("page.md"),
            PurePosixPath("guide/setup.md"): _make_page("guide/setup.md"),
        }
        src_page = pages[PurePosixPath(source_rel)]
        href = f"{prefix}{body}"
        res = resolve_relative(
            src_page,
            href,
            docs_dir=Path("/docs"),
            repo_root=Path("/repo"),
            pages_by_rel=pages,
            exists=lambda _p: False,
            link_style=link_style,
        )
        assert res.kind == "page"
        assert res.page is src_page

    _run()


def test_external_schemes_preserve_href_and_neutralize_dangerous(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    docs.mkdir()
    (docs / "index.md").write_text(
        "# Schemes\n\n"
        "- [HTTP](https://example.com/a?x=1&y=2)\n"
        "- [IRC](irc://irc.libera.chat/#jekyll)\n"
        "- [FTP](ftp://example.com/Archive%20File.zip)\n"
        "- [SSH](ssh://git@example.com/repo.git)\n"
        "- [Slack](slack://channel?team=T1)\n"
        "- [SMS](sms:+15551234567)\n"
        "- [VBS](vbscript:msgbox(1))\n",
        encoding="utf-8",
    )
    cfg = Config(docs_dir=docs, output_dir=out, repo_root=tmp_path)
    res = run_pipeline(cfg, write=True)
    assert res.diagnostics == []

    html = (out / "index.html").read_text(encoding="utf-8")
    assert 'href="https://example.com/a?x=1&amp;y=2" class="external" rel="noopener"' in html
    assert 'href="irc://irc.libera.chat/#jekyll" data-scheme="irc"' in html
    assert 'href="ftp://example.com/Archive%20File.zip" data-scheme="ftp"' in html
    assert 'href="ssh://git@example.com/repo.git" data-scheme="ssh"' in html
    assert 'href="slack://channel?team=T1" data-scheme="slack"' in html
    assert 'href="sms:+15551234567" data-scheme="sms"' in html
    assert 'data-scheme="irc" rel="noopener"' not in html
    assert 'href="vbscript:' not in html.lower()
    assert 'class="broken-link"' not in html


def test_excluded_directories_resolve_as_repo_files_without_copying(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    (docs / ".github" / "workflows").mkdir(parents=True)
    (docs / ".vscode").mkdir()
    (docs / "node_modules" / "pkg").mkdir(parents=True)
    (docs / "private").mkdir()
    (docs / ".github" / "ci.yml").write_text("name: CI\n", encoding="utf-8")
    (docs / ".github" / "workflows" / "test.yml").write_text("on: push\n", encoding="utf-8")
    (docs / ".vscode" / "settings.json").write_text("{}\n", encoding="utf-8")
    (docs / "node_modules" / "pkg" / "index.json").write_text("{}\n", encoding="utf-8")
    (docs / "private" / "notes.md").write_text("# Private\n", encoding="utf-8")

    outside = tmp_path / "outside.txt"
    outside.write_text("secret\n", encoding="utf-8")

    (docs / "index.md").write_text(
        "# Excluded Dir Links\n\n"
        "- [CI](.github/ci.yml)\n"
        "- [WF](.github/workflows/test.yml#L1)\n"
        "- [VS](.vscode/settings.json)\n"
        "- [NM](node_modules/pkg/index.json)\n"
        "- [Priv](private/notes.md)\n"
        "- [CaseBad](.github/CI.YML)\n"
        "- [Missing](.github/missing.yml)\n"
        "- [HiddenDir](.github/)\n"
        "- [Escape](../../outside.txt)\n",
        encoding="utf-8",
    )

    cfg = Config(docs_dir=docs, output_dir=out, repo_root=tmp_path, exclude=("private/**",))
    res = run_pipeline(cfg, write=True)

    codes_targets = [(d.code, d.target) for d in res.diagnostics]
    assert (MD2S006, ".github/CI.YML") in codes_targets
    assert (MD2S002, ".github/missing.yml") in codes_targets
    assert (MD2S001, ".github/") in codes_targets
    assert (MD2S007, "../../outside.txt") in codes_targets
    # Working excluded repo-file links emit no MD2S001/002/010 noise
    assert not any(d.target in (".github/ci.yml", ".vscode/settings.json") for d in res.diagnostics)

    # Excluded files are NEVER copied into the output directory
    assert not (out / ".github" / "ci.yml").exists()
    assert not (out / ".vscode" / "settings.json").exists()
    assert not (out / "node_modules").exists()
    assert not (out / "private").exists()

    html = (out / "index.html").read_text(encoding="utf-8")
    assert "../docs/.github/ci.yml" in html
    assert "../docs/.github/workflows/test.yml#L1" in html
    assert "../docs/.vscode/settings.json" in html
    assert "../docs/node_modules/pkg/index.json" in html
    assert "../docs/private/notes.md" in html


@pytest.mark.parametrize(
    ("html_snippet", "expected_ids"),
    [
        ('<a id="html-anchor"></a>', [("html-anchor", "html_id")]),
        ('<a name="old-name-anchor"></a>', [("old-name-anchor", "html_name")]),
        ('<h2 id="raw-h2">Raw</h2>', [("raw-h2", "html_id")]),
        (
            "<div ID='SingleQuote' NAME=BareId>x</div>",
            [("SingleQuote", "html_id"), ("BareId", "html_name")],
        ),
        ('<span id="a&amp;b">&#x2713;</span>', [("a&b", "html_id")]),
        ('<!-- <div id="in-comment"></div> -->', []),
        ('<![CDATA[<span id="in-cdata"></span>]]>', []),
        ('<script>var x = "<div id=fake>";</script>', []),
        ('<style>/* <div id="css-fake"> */</style>', []),
    ],
)
def test_extract_html_anchor_ids_scanner(
    html_snippet: str, expected_ids: list[tuple[str, str]]
) -> None:
    assert extract_html_anchor_ids(html_snippet) == expected_ids


def test_anchor_index_footnotes_html_case_sensitivity_and_md2s005_message(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    docs.mkdir()
    (docs / "page.md").write_text(
        "# Target Page\n\n"
        '<a id="MixedCaseId"></a>\n'
        '<a name="legacy-name"></a>\n'
        '<h2 id="raw-h2">Raw</h2>\n\n'
        "Text with <span id='single-span'>span</span> and footnote[^n1] "
        'and code ``<b id="code-span">``.\n\n'
        '```html\n<div id="in-fence"></div>\n```\n\n'
        "[^n1]: Footnote body.\n",
        encoding="utf-8",
    )
    (docs / "index.md").write_text(
        "# Home\n\n"
        "- [Exact](page.md#MixedCaseId)\n"
        "- [Name](page.md#legacy-name)\n"
        "- [RawH2](page.md#raw-h2)\n"
        "- [Span](page.md#single-span)\n"
        "- [Fn](page.md#fn1)\n"
        "- [FnRef](page.md#fnref1)\n"
        "- [WrongCase](page.md#mixedcaseid)\n"
        "- [CodeSpanFake](page.md#code-span)\n"
        "- [FenceFake](page.md#in-fence)\n",
        encoding="utf-8",
    )

    cfg = Config(docs_dir=docs, output_dir=out, repo_root=tmp_path)
    eng = make_engine(cfg)
    pages, _ = scan(cfg)
    for p in pages:
        parse(p, p.src.read_text(encoding="utf-8"), eng)
    site = Site(cfg, pages, build_nav(pages), {}, [], [])
    index = build_index(site)

    assert isinstance(index.anchors, AnchorIndex)
    page_rel = PurePosixPath("page.md")
    sources = index.anchors.sources_for(page_rel)
    assert sources["MixedCaseId"] == "html_id"
    assert sources["legacy-name"] == "html_name"
    assert sources["fn1"] == "footnote"
    assert sources["fnref1"] == "footnote"
    assert "code-span" not in sources
    assert "in-fence" not in sources

    resolve_site_index = resolve_site(site)
    _ = resolve_site_index
    md05 = [d for d in site.diagnostics if d.code == MD2S005]
    assert {d.target for d in md05} == {
        "page.md#mixedcaseid",
        "page.md#code-span",
        "page.md#in-fence",
    }
    wrong_case_diag = next(d for d in md05 if d.target == "page.md#mixedcaseid")
    assert "ids found on that page:" in wrong_case_diag.message
    assert wrong_case_diag.suggestion == "MixedCaseId"


def test_truthful_directory_diagnostic_and_skipped_extension_notices(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    (docs / "real_empty_dir").mkdir(parents=True)
    (docs / "skipped").mkdir()
    (docs / "excluded_dir").mkdir()
    (docs / "real_empty_dir" / "note.txt").write_text("hi\n", encoding="utf-8")
    (docs / "skipped" / "a.mdx").write_text("# MDX\n", encoding="utf-8")
    (docs / "skipped" / "b.mdx").write_text("# MDX 2\n", encoding="utf-8")
    (docs / "skipped" / "guide.rst").write_text("RST\n===\n", encoding="utf-8")
    (docs / "robots.txt").write_text("User-agent: *\n", encoding="utf-8")
    (docs / "excluded_dir" / "ignore.rst").write_text("Ignored\n", encoding="utf-8")
    (docs / "index.md").write_text(
        "# Home\n\n- [Real Dir](real_empty_dir/)\n- [Fake Dir](does_not_exist/)\n",
        encoding="utf-8",
    )

    cfg = Config(
        docs_dir=docs,
        output_dir=out,
        repo_root=tmp_path,
        exclude=("excluded_dir/**",),
        mdx=False,
    )
    res = run_pipeline(cfg, write=True)

    by_target = {d.target: d for d in res.diagnostics}
    assert by_target["real_empty_dir/"].code == MD2S001
    assert "directory has no index page" in by_target["real_empty_dir/"].message
    assert by_target["does_not_exist/"].code == MD2S001
    assert "directory has no index page" not in by_target["does_not_exist/"].message

    skipped_notices = [d for d in res.diagnostics if d.code == MD2S016]
    assert sorted((d.target, d.message) for d in skipped_notices) == [
        (".mdx", "2 .mdx files were not built"),
        (".rst", "1 .rst file was not built"),
        (".txt", "1 .txt file was not built"),
    ]
