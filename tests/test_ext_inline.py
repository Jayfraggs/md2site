"""Unit tests for Prompt 23 inline Markdown extensions."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from md2site.config import Config, load_config
from md2site.links import resolve_site
from md2site.markdown import make_engine, parse, render
from md2site.model import Page, Site


def _render_resolved(tmp_path: Path, body: str, *, linkify: bool = True) -> str:
    docs = tmp_path / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    src = docs / "page.md"
    src.write_text(body, encoding="utf-8")
    cfg = Config(docs_dir=docs, output_dir=docs / "_site", repo_root=tmp_path, linkify=linkify)
    engine = make_engine(cfg)
    page = Page(
        src=src,
        rel=PurePosixPath("page.md"),
        out_rel=PurePosixPath("page.html"),
        title="Page",
        order=None,
        hidden=False,
        draft=False,
        aliases=(),
        tags=(),
        meta={},
    )
    parse(page, body, engine)
    site = Site(
        config=cfg, pages=[page], nav=[], by_rel={page.rel: page}, assets=[], diagnostics=[]
    )
    resolve_site(site)
    return render(page, engine)


def test_bare_urls_and_emails_and_gfm_boundaries(tmp_path: Path) -> None:
    md = (
        "# Autolinks\r\n\r\n"
        "HTTP: http://example.com/a?x=1&y=2, HTTPS: https://example.com/in-parens) "
        "and (https://en.wikipedia.org/wiki/Foo_(bar)).\r\n\r\n"
        "Trailing: https://example.com/dot?!.,:*_~'\" and *https://example.com/emph*.\r\n\r\n"
        "WWW: www.example.org/page and not-boundary xwww.example.org/skip.\r\n\r\n"
        "Email: (someone+tag@sub.example.com). Bad boundary x/foo@bar.com and a@nodot.\r\n\r\n"
        "Protected: `https://code.example.com` and [text www.example.org](https://a.example) "
        "and <https://auto.example.com> and ![alt https://img.example.com](pic.png).\r\n\r\n"
        "```python\nurl = 'https://fence.example.com'\n```\r\n"
    )
    out = _render_resolved(tmp_path, md)
    assert '<a href="http://example.com/a?x=1&amp;y=2" class="external" rel="noopener">' in out
    assert '<a href="https://example.com/in-parens" class="external" rel="noopener">' in out
    assert (
        '<a href="https://en.wikipedia.org/wiki/Foo_(bar)" class="external" rel="noopener">' in out
    )
    assert '<a href="https://example.com/dot" class="external" rel="noopener">' in out
    assert '<a href="https://example.com/emph" class="external" rel="noopener">' in out
    assert (
        '<a href="https://www.example.org/page" class="external" rel="noopener">'
        "www.example.org/page</a>" in out
    )
    assert "xwww.example.org" in out
    assert 'href="https://xwww.example.org' not in out
    assert '<a href="mailto:someone+tag@sub.example.com">someone+tag@sub.example.com</a>' in out
    assert "mailto:foo@bar.com" not in out
    assert "mailto:a@nodot" not in out
    assert "<code>https://code.example.com</code>" in out
    assert 'href="https://fence.example.com"' not in out


def test_bare_url_candidate_cap_and_config_toggle(tmp_path: Path) -> None:
    huge_url = "https://example.com/" + ("a" * 2500)
    out = _render_resolved(tmp_path, f"Over cap {huge_url} and short https://ok.example/path")
    assert f'href="{huge_url}"' not in out
    assert huge_url in out
    assert '<a href="https://ok.example/path" class="external" rel="noopener">' in out

    disabled = _render_resolved(tmp_path, "https://ok.example/path www.example.org", linkify=False)
    assert "<a " not in disabled

    cfg_file = tmp_path / "md2site.config.json"
    cfg_file.write_text('{"linkify": false}', encoding="utf-8")
    loaded = load_config(tmp_path, config_file=cfg_file)
    assert loaded.linkify is False


def test_inline_extras_mark_sub_sup_escapes_and_toggle(tmp_path: Path) -> None:
    def _render_extras(body: str, *, enabled: bool = True) -> str:
        cfg = Config(
            docs_dir=tmp_path,
            output_dir=tmp_path / "_site",
            repo_root=tmp_path,
            inline_extras=enabled,
        )
        engine = make_engine(cfg)
        page = Page(
            src=tmp_path / "p.md",
            rel=PurePosixPath("p.md"),
            out_rel=PurePosixPath("p.html"),
            title="P",
            order=None,
            hidden=False,
            draft=False,
            aliases=(),
            tags=(),
            meta={},
        )
        parse(page, body, engine)
        return render(page, engine)

    md = (
        "Mark ==highlighted== and ==**bold mark**== and == spaced == and ===triple===.\n\n"
        "Escapes: \\==esc==, \\~sub~, \\^sup^, `==code==`, `~sub~`, `^sup^`.\n\n"
        "Chemistry: H~2~O, x^2^, ~~strike~~, ~~H~2~O~~, 2 ~ 3 ~ literal.\n\n"
        "> Quoted ==alert mark== and [link ==text==](a.md).\n\n"
        "- List item H~2~O\n\n"
        "| Col |\n|---|\n| x^n^ |\n"
    )
    out = _render_extras(md)
    assert "<mark>highlighted</mark>" in out
    assert "<mark><strong>bold mark</strong></mark>" in out
    assert "== spaced ==" in out
    assert "===triple===" in out
    assert "==esc==" in out
    assert "<mark>esc</mark>" not in out
    assert "~sub~" in out and "<sub>sub</sub>" not in out
    assert "^sup^" in out and "<sup>sup</sup>" not in out
    assert "<code>==code==</code>" in out
    assert "H<sub>2</sub>O" in out
    assert "x<sup>2</sup>" in out
    assert "<del>strike</del>" in out
    assert "<del>H<sub>2</sub>O</del>" in out
    assert "2 ~ 3 ~ literal" in out
    assert "<mark>alert mark</mark>" in out
    assert "<mark>text</mark>" in out
    assert "x<sup>n</sup>" in out

    # Disabled toggle keeps ==, ~, ^ literal while keeping ~~strike~~
    off = _render_extras("==m== H~2~O x^2^ ~~gone~~", enabled=False)
    assert "<mark>" not in off
    assert "<sub>" not in off
    assert "<sup>" not in off
    assert "<del>gone</del>" in off

    cfg_file = tmp_path / "extras.json"
    cfg_file.write_text('{"inline_extras": false}', encoding="utf-8")
    assert load_config(tmp_path, config_file=cfg_file).inline_extras is False


def test_emoji_shortcodes_and_toggle(tmp_path: Path) -> None:
    from md2site.emoji_data import EMOJI_SHORTCODES

    assert len(EMOJI_SHORTCODES) >= 140
    for required in (
        "warning",
        "tada",
        "rocket",
        "white_check_mark",
        "x",
        "bulb",
        "memo",
        "books",
        "construction",
        "fire",
        "eyes",
        "thumbsup",
        "+1",
        "-1",
        "heart",
        "star",
        "sparkles",
    ):
        assert required in EMOJI_SHORTCODES

    def _render_emoji(body: str, *, enabled: bool = True) -> tuple[str, str]:
        cfg = Config(
            docs_dir=tmp_path,
            output_dir=tmp_path / "_site",
            repo_root=tmp_path,
            emoji=enabled,
        )
        engine = make_engine(cfg)
        page = Page(
            src=tmp_path / "e.md",
            rel=PurePosixPath("e.md"),
            out_rel=PurePosixPath("e.html"),
            title="E",
            order=None,
            hidden=False,
            draft=False,
            aliases=(),
            tags=(),
            meta={},
        )
        parse(page, body, engine)
        return render(page, engine), page.text

    html_out, plain_text = _render_emoji(
        "# Release :rocket:\n\n"
        "Status: :tada: :warning: :+1: :-1: :unknown_xyz: `:fire:` "
        "[Go :sparkles:](next.md) https://example.com/:x:/path\n"
    )
    assert "🚀" in html_out
    assert "🎉" in html_out
    assert "⚠️" in html_out
    assert "👍" in html_out
    assert "👎" in html_out
    assert ":unknown_xyz:" in html_out
    assert "<code>:fire:</code>" in html_out
    assert "✨" in html_out
    assert 'href="https://example.com/:x:/path"' in html_out
    assert "🎉" in plain_text

    off_html, _ = _render_emoji(":tada: :rocket:", enabled=False)
    assert ":tada: :rocket:" in off_html
    assert "🎉" not in off_html

    cfg_file = tmp_path / "emoji.json"
    cfg_file.write_text('{"emoji": false}', encoding="utf-8")
    assert load_config(tmp_path, config_file=cfg_file).emoji is False


def test_deflist_rendering(tmp_path: Path) -> None:
    md = (
        "Term One\r\n"
        ":   Definition with ==mark== and :rocket:.\r\n"
        ":   Second definition.\r\n\r\n"
        "Term Two\r\n"
        ":   Another definition.\r\n"
    )
    out = _render_resolved(tmp_path, md)
    assert "<dl>" in out
    assert "<dt>Term One</dt>" in out
    assert "<dt>Term Two</dt>" in out
    assert out.count("<dd>") == 3
    assert "<mark>mark</mark>" in out
    assert "🚀" in out


def test_custom_heading_ids_reservation_escapes_and_md2s013(tmp_path: Path) -> None:
    from md2site.titles import page_title

    docs = tmp_path / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    src = docs / "ids.md"
    body = (
        "# Top Title {#top-title}\r\n\r\n"
        "## Install steps\r\n\r\n"
        "## Install steps {#install-steps}\r\n\r\n"
        "## Duplicate explicit {#dup:id_1.0}\r\n\r\n"
        "## Second explicit {#dup:id_1.0}\r\n\r\n"
        "## Escaped \\{#keep-literal}\r\n\r\n"
        "Setext Heading {#setext-id}\r\n"
        "--------------------------\r\n\r\n"
        "Links: [top](#top-title), [auto](#install-steps-1), [explicit](#install-steps), "
        "[setext](#setext-id), [wrongcase](#Top-Title).\r\n"
    )
    src.write_text(body, encoding="utf-8")
    cfg = Config(docs_dir=docs, output_dir=docs / "_site", repo_root=tmp_path)
    engine = make_engine(cfg)
    page = Page(
        src=src,
        rel=PurePosixPath("ids.md"),
        out_rel=PurePosixPath("ids.html"),
        title=page_title({}, body, "ids.md"),
        order=None,
        hidden=False,
        draft=False,
        aliases=(),
        tags=(),
        meta={},
    )
    parse(page, body, engine)
    site = Site(
        config=cfg, pages=[page], nav=[], by_rel={page.rel: page}, assets=[], diagnostics=[]
    )
    resolve_site(site)
    html_out = render(page, engine)

    assert page.title == "Top Title"
    assert [h.id for h in page.headings] == [
        "top-title",
        "install-steps-1",
        "install-steps",
        "dup:id_1.0",
        "second-explicit",
        "escaped-keep-literal",
        "setext-id",
    ]
    assert "{#top-title}" not in html_out
    assert "{#setext-id}" not in html_out
    assert "{#keep-literal}" in html_out
    assert "{#top-title}" not in page.text
    assert 'href="#top-title"' in html_out
    assert 'href="#install-steps-1"' in html_out
    assert 'href="#setext-id"' in html_out

    codes = [d.code for d in site.diagnostics]
    assert "MD2S013" in codes
    assert "MD2S005" in codes  # #Top-Title case-sensitive mismatch
    md2s013 = [d for d in site.diagnostics if d.code == "MD2S013"]
    assert len(md2s013) == 1
    assert md2s013[0].line == 9
    assert md2s013[0].target == "dup:id_1.0"

    # Second resolve_site(site) call must stay idempotent for MD2S013
    first_diags = list(site.diagnostics)
    resolve_site(site)
    assert site.diagnostics == first_diags


def test_toc_marker_wikilink_fallback_and_depth(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir(parents=True, exist_ok=True)

    # Page with [TOC], [[toc]] fallback (no toc.md exists), custom id, and code fence
    body = (
        "# Top\n\n"
        "[toc]\n\n"
        "[[TOC]]\n\n"
        "## Alpha {#alpha-id}\n\n"
        "### Alpha Sub\n\n"
        "## Beta\n\n"
        "```text\n[TOC]\n```\n\n"
        "`[TOC]`\n"
    )
    src = docs / "guide.md"
    src.write_text(body, encoding="utf-8")
    cfg = Config(docs_dir=docs, output_dir=docs / "_site", repo_root=tmp_path)
    engine = make_engine(cfg)
    page = Page(
        src=src,
        rel=PurePosixPath("guide.md"),
        out_rel=PurePosixPath("guide.html"),
        title="Guide",
        order=None,
        hidden=False,
        draft=False,
        aliases=(),
        tags=(),
        meta={},
    )
    parse(page, body, engine)
    site = Site(
        config=cfg, pages=[page], nav=[], by_rel={page.rel: page}, assets=[], diagnostics=[]
    )
    resolve_site(site)
    html_out = render(page, engine)

    assert not site.diagnostics  # No MD2S004 for [[TOC]]
    assert html_out.count('class="toc-inline"') == 2
    assert 'href="#alpha-id"' in html_out
    assert 'href="#alpha-sub"' in html_out
    assert 'href="#beta"' in html_out
    assert html_out.count("[TOC]") == 2  # fenced + inline code only

    # When a real toc.md page exists, [[toc]] resolves to toc.md instead of TOC marker
    toc_src = docs / "toc.md"
    toc_src.write_text("# Terms of Content\n", encoding="utf-8")
    toc_page = Page(
        src=toc_src,
        rel=PurePosixPath("toc.md"),
        out_rel=PurePosixPath("toc.html"),
        title="TOC Page",
        order=None,
        hidden=False,
        draft=False,
        aliases=(),
        tags=(),
        meta={},
    )
    parse(page, body, engine)
    parse(toc_page, "# Terms of Content\n", engine)
    site2 = Site(
        config=cfg,
        pages=[page, toc_page],
        nav=[],
        by_rel={page.rel: page, toc_page.rel: toc_page},
        assets=[],
        diagnostics=[],
    )
    resolve_site(site2)
    html_with_toc_page = render(page, engine)
    assert html_with_toc_page.count('class="toc-inline"') == 1
    assert 'href="./toc.html"' in html_with_toc_page

    # Custom toc_depth and empty headings -> no nav emitted
    cfg_d2 = Config(docs_dir=docs, output_dir=docs / "_site", repo_root=tmp_path, toc_depth=(2,))
    eng_d2 = make_engine(cfg_d2)
    parse(page, "# Top\n\n[TOC]\n\n## Section\n\n### Excluded\n", eng_d2)
    out_d2 = render(page, eng_d2)
    nav_part = out_d2.split("</nav>")[0]
    assert 'href="#section">Section' in nav_part
    assert "#excluded" not in nav_part

    parse(page, "# Only H1\n\n[TOC]\n", eng_d2)
    assert "toc-inline" not in render(page, eng_d2)

    cfg_file = tmp_path / "toc.json"
    cfg_file.write_text('{"toc_marker": false, "toc_depth": [2, 3, 4]}', encoding="utf-8")
    loaded = load_config(tmp_path, config_file=cfg_file)
    assert loaded.toc_marker is False
    assert loaded.toc_depth == (2, 3, 4)


def test_code_fence_meta_highlighting_line_numbers_and_copy_text(tmp_path: Path) -> None:
    import subprocess

    from md2site.ext_inline import parse_fence_info

    # Parser edge cases: attached braces, single/double quotes, hl_lines, linenums, unknown ignored
    m1 = parse_fence_info('python{1,3-4} title="my app.py" linenums="10" extra=ignored')
    assert m1.lang == "python"
    assert m1.title == "my app.py"
    assert m1.hl_intervals == ((1, 1), (3, 4))
    assert m1.line_numbers is True
    assert m1.line_start == 10

    m2 = parse_fence_info("js title='x.js' hl_lines=\"2 4-6\" showLineNumbers")
    assert m2.lang == "js"
    assert m2.title == "x.js"
    assert m2.hl_intervals == ((2, 2), (4, 6))
    assert m2.line_numbers is True
    assert m2.line_start is None

    # Huge 1M-char info string and {1-99999999} must stay bounded without huge allocations
    huge_meta = parse_fence_info("python " + ("k=v " * 250_000) + "{1-99999999}")
    assert huge_meta.lang == "python"

    md = (
        '```python{1,3} title="app.py" linenums="5" unknown=drop\n'
        "a = 1\n"
        "b = 2\n"
        "c = 3\n"
        "```\n\n"
        '```unknownlang title="plain.txt" {1-99999999} showLineNumbers\n'
        "one\n"
        "two\n"
        "```\n"
    )
    cfg = Config(docs_dir=tmp_path, output_dir=tmp_path / "_site", repo_root=tmp_path)
    engine = make_engine(cfg)
    page = Page(
        src=tmp_path / "c.md",
        rel=PurePosixPath("c.md"),
        out_rel=PurePosixPath("c.html"),
        title="Code",
        order=None,
        hidden=False,
        draft=False,
        aliases=(),
        tags=(),
        meta={},
    )
    parse(page, md, engine)
    out = render(page, engine)

    assert 'data-lang="python"' in out
    assert 'data-line-numbers="true"' in out
    assert 'data-line-start="5"' in out
    assert '<div class="code-title">app.py</div>' in out
    assert '<div class="code-title">plain.txt</div>' in out
    assert out.count('class="hll"') == 4  # lines 1 & 3 in python + lines 1 & 2 clamped in plain
    assert 'data-ln="5"' in out and 'data-ln="6"' in out and 'data-ln="7"' in out
    assert 'data-ln="1"' in out and 'data-ln="2"' in out
    assert "unknown=drop" not in out

    # Budget fallback still honors title and line numbers
    small_budget_cfg = Config(
        docs_dir=tmp_path, output_dir=tmp_path / "_site", repo_root=tmp_path, max_highlight_bytes=5
    )
    sb_engine = make_engine(small_budget_cfg)
    parse(page, '```python title="big.py" showLineNumbers {2}\nx = 1\ny = 2\n```\n', sb_engine)
    sb_out = render(page, sb_engine)
    assert '<div class="code-title">big.py</div>' in sb_out
    assert 'data-line-numbers="true"' in sb_out
    assert "<pre><code>" in sb_out
    assert sb_out.count('class="hll"') == 1

    # Verify Copy extraction matches raw code lines without line numbers or title
    node = subprocess.run(
        [
            "node",
            "-e",
            (
                "const html = process.argv[1];"
                "const pre = html.match(/<pre>([\\s\\S]*?)<\\/pre>/)[1];"
                "const stripped = pre.replace(/<[^>]+>/g, '');"
                "if (stripped !== 'a = 1\\nb = 2\\nc = 3\\n') {"
                "  console.error('UNEXPECTED:', JSON.stringify(stripped)); process.exit(1);"
                "}"
            ),
            out,
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert node.returncode == 0, node.stderr
