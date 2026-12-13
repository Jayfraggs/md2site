"""Hypothesis strategies for generating adversarial Markdown, hrefs, filenames, and front matter."""

from __future__ import annotations

from hypothesis import strategies as st

_SAFE_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_- "
_WEIRD_CHARS = _SAFE_CHARS + "#?%[]()<>{}!@$&*=~^:`'\"\\/\n\t"

filenames = st.one_of(
    st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789_-", min_size=1, max_size=24),
    st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789_- .%#", min_size=1, max_size=24).filter(
        lambda s: s.strip(" .") != "" and not s.startswith(".")
    ),
    st.sampled_from(
        [
            "index",
            "README",
            "v1.2",
            "my guide",
            "café",
            "emoji-🚀",
            "-dash",
            "pct%20file",
        ]
    ),
)

hrefs = st.one_of(
    st.just(""),
    st.just("#"),
    st.just("/"),
    st.just("./"),
    st.just("../"),
    st.just("//cdn.example.com/a.js"),
    st.just("javascript:alert(1)"),
    st.just("vbscript:msgbox(1)"),
    st.just("data:text/plain;base64,SGVsbG8="),
    st.just("mailto:a@b.com"),
    st.just("https://example.com/docs"),
    st.just("irc://irc.libera.chat/#jekyll"),
    st.just("ftp://example.com/file"),
    st.just("slack://channel?team=T1"),
    st.just("sms:+15551234567"),
    st.just("?q=search"),
    st.just("?q=search#sec"),
    st.just("/?q=search"),
    st.just(".github/ci.yml"),
    st.builds(
        lambda p, q, f: p + (f"?{q}" if q else "") + (f"#{f}" if f else ""),
        p=st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789_/-.%\\ ", min_size=0, max_size=40),
        q=st.one_of(st.just(""), st.text(alphabet="abc=123&", min_size=1, max_size=12)),
        f=st.one_of(st.just(""), st.text(alphabet="abc-123 ", min_size=1, max_size=12)),
    ),
    st.text(alphabet=_WEIRD_CHARS, min_size=0, max_size=80),
)


def front_matter() -> st.SearchStrategy[str]:
    """Generate valid, edge-case, or intentionally malformed YAML/TOML front matter."""
    title_val = st.text(alphabet=_WEIRD_CHARS, min_size=0, max_size=40).map(
        lambda s: s.replace("\n", " ")
    )
    desc_val = st.text(alphabet=_WEIRD_CHARS, min_size=0, max_size=60).map(
        lambda s: s.replace("\n", " ").replace(chr(34), "")
    )
    valid_yaml = st.builds(
        lambda t, o, hidden, d, lang, noindex: (
            f'---\ntitle: "{t.replace(chr(34), "")}"\n'
            f'description: "{d}"\nlang: {lang}\nnoindex: {str(noindex).lower()}\n'
            f"date: 2026-01-15\norder: {o}\nhidden: {str(hidden).lower()}\ntags: [a, b]\n---\n\n"
        ),
        t=title_val,
        o=st.one_of(
            st.integers(-10, 100),
            st.floats(-5.0, 5.0, allow_nan=False, allow_infinity=False),
        ),
        hidden=st.booleans(),
        d=desc_val,
        lang=st.sampled_from(["en", "ar", "fr-FR", "invalid_lang"]),
        noindex=st.booleans(),
    )
    malformed_yaml = st.one_of(
        st.just("---\n: : :\nunclosed: [1, 2\n---\n\n"),
        st.just("---\ntitle: unclosed_fm\nkey: val\n"),
        st.just('+++\ntitle = "toml"\n+++\n\n'),
        st.just("---\npermalink: /alias/p/\nredirect_from: [/old/p.html]\nslug: /slug-p\n---\n\n"),
        st.text(alphabet=_WEIRD_CHARS, min_size=0, max_size=120).map(lambda s: f"---\n{s}\n---\n"),
    )
    return st.one_of(st.just(""), valid_yaml, malformed_yaml)


def _fragment_strategy() -> st.SearchStrategy[str]:
    word = st.text(alphabet=_WEIRD_CHARS, min_size=0, max_size=40)
    heading = st.builds(
        lambda lvl, txt, cid: (
            f"{'#' * lvl} {txt.replace(chr(10), ' ')}" + (f" {{#{cid}}}" if cid else "") + "\n"
        ),
        lvl=st.integers(1, 6),
        txt=word,
        cid=st.one_of(st.just(""), st.text(alphabet="abc-123_", min_size=1, max_size=10)),
    )
    std_link = st.builds(
        lambda txt, tgt: (
            f"[{txt.replace(']', '').replace(chr(10), ' ')}]"
            f"({tgt.replace(')', '').replace(chr(10), '')})\n"
        ),
        txt=word,
        tgt=hrefs,
    )
    img_link = st.builds(
        lambda alt, src: (
            f"![{alt.replace(']', '').replace(chr(10), ' ')}]"
            f"({src.replace(')', '').replace(chr(10), '')})\n"
        ),
        alt=word,
        src=hrefs,
    )
    wikilink = st.builds(
        lambda inner: f"[[{inner.replace(chr(10), ' ')}]]\n",
        inner=st.text(alphabet="abcABC012_/#|[] ", min_size=0, max_size=30),
    )
    fence = st.builds(
        lambda lang, body: f"```{lang}\n{body.replace('```', '')}\n```\n",
        lang=st.sampled_from(["", "python", "json", "mermaid", "unknownlang", "<script>"]),
        body=st.text(alphabet=_WEIRD_CHARS, min_size=0, max_size=80),
    )
    table = st.just("| A | B |\n|---|---|\n| 1 | `code` |\n")
    callout = st.sampled_from(["> [!NOTE]\n> note line\n", "> [!WARNING] warn\n"])
    footnote = st.just("Text[^1]\n\n[^1]: footnote\n")
    task = st.just("- [x] done\n- [ ] todo\n")
    raw_html = st.sampled_from(
        ["<div>ok</div>\n", "<span title='a'>b</span>\n", "<!-- comment -->\n"]
    )
    prose = st.text(alphabet=_WEIRD_CHARS, min_size=0, max_size=80).map(lambda s: s + "\n")
    bare_url = st.sampled_from(
        [
            "Visit https://example.com/a?x=1&y=2 and www.example.org/p or me@example.com.\n",
            "Over cap https://" + ("a" * 2100) + "\n",
        ]
    )
    inline_ext = st.sampled_from(
        [
            "Text ==marked== H~2~O x^2^ ~~old~~ :rocket: :unknown_xyz:\n",
            "== spaced == 2 ~ 3 ~ literal \\==esc==\n",
        ]
    )
    deflist = st.just("Term\n:   Definition one\n:   Definition two\n")
    toc_marker = st.sampled_from(["[TOC]\n", "[[toc]]\n"])
    fence_meta = st.sampled_from(
        [
            '```python{1} title="app.py" showLineNumbers\nx = 1\ny = 2\n```\n',
            '```unknown hl_lines="1-99999999" linenums="10"\none\n```\n',
        ]
    )
    admon = st.sampled_from(
        [
            '!!! note "Admon"\n    body line\n',
            '???+ tip ""\n    untitled toggle\n',
            "??? info\n    collapsed info\n",
        ]
    )
    container_blk = st.sampled_from(
        [
            "::: warning Watch Out\nBody text.\n:::\n",
            "::: danger Unclosed\nTrailing body.\n",
            "::: v-pre\n{{ raw }}\n:::\n",
        ]
    )
    tabs_blk = st.sampled_from(
        [
            '=== "One"\n    first\n=== "Two"\n    second\n',
            "::: code-group\n```sh [npm]\nnpm i\n```\n```sh [pnpm]\npnpm i\n```\n:::\n",
        ]
    )
    math_blk = st.sampled_from(
        [
            "Energy $E = mc^2$ and $5 price.\n",
            "$$\n\\int_0^1 x\\,dx\n$$\n",
            "Inline \\(x + y\\) and $|x|$ norm.\n",
        ]
    )
    attr_blk = st.sampled_from(
        [
            "## Attr Heading { #hid .cls data-k=v }\n",
            '[Ext](other.md){ .btn target="_blank" onclick=alert(1) }\n',
            "Quote body\n> line 2\n{: .qcls style=color:red }\n",
            "| A | B |\n|---|---|\n| 1 | 2 |\n{: .tbl }\n",
        ]
    )

    mdx_blk = st.sampled_from(
        [
            "import Tabs from '@theme/Tabs';\n<Tabs><TabItem value='a'>A</TabItem></Tabs>\n",
            '<Card title="T">body</Card>\n{/* comment */}\n{1 + 1}\n',
        ]
    )
    include_blk = st.sampled_from(
        [
            "{{#include missing.rs:1:3}}\n",
            '--8<-- "snippets/x.md"\n',
        ]
    )
    foreign_blk = st.sampled_from(
        [
            "{% if site.flag %}{{ page.title }}{% endif %}\n",
            "{{< figure src='a.png' >}}\n",
            "```{note}\nMyST note\n```\n",
        ]
    )

    obsidian_blk = st.sampled_from(
        [
            "![[MissingNote#^blk1]]\n",
            "![[Alpha#Goals|320]]\n",
            "Paragraph with inline #vault/tag and block id ^blk1\n",
            "Inline %%hidden comment%% visible.\n",
            "> [!tip]+ Open Callout\n> Body line.\n",
            "```dataview\nTABLE file.name\n```\n",
        ]
    )

    return st.one_of(
        heading,
        std_link,
        img_link,
        wikilink,
        fence,
        fence_meta,
        table,
        callout,
        admon,
        container_blk,
        tabs_blk,
        math_blk,
        attr_blk,
        mdx_blk,
        include_blk,
        foreign_blk,
        obsidian_blk,
        footnote,
        task,
        deflist,
        toc_marker,
        bare_url,
        inline_ext,
        raw_html,
        prose,
    )


def markdown_text() -> st.SearchStrategy[str]:
    """Compose realistic and adversarial Markdown documents up to ~2 KB."""
    return st.builds(
        lambda fm, frags: (fm + "\n".join(frags))[:2048],
        fm=front_matter(),
        frags=st.lists(_fragment_strategy(), min_size=0, max_size=12),
    )
