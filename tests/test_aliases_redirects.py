"""Unit, crawler, security, and property tests for aliases, prefixes, link_map, and redirects."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from md2site.aliases import normalize_alias_key, parse_alias_declaration
from md2site.build import run_pipeline
from md2site.config import ConfigError, load_config
from md2site.globs import compile_glob


def _write_site(
    tmp_path: Path, files: dict[str, str], config: dict[str, Any] | None = None
) -> Path:
    docs = tmp_path / "docs"
    docs.mkdir()
    if config is not None:
        (docs / "md2site.config.json").write_text(json.dumps(config), encoding="utf-8")
    for rel, content in files.items():
        dest = docs / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")
    return docs


@pytest.mark.parametrize(
    ("raw", "url_prefix", "expected"),
    [
        ("/docs/config/", "/docs", "config"),
        ("/docs/config", "/docs", "config"),
        ("/docs", "/docs", ""),
        ("/docs/", "/docs", ""),
        ("/docsx/page", "/docs", "docsx/page"),
        ("/docs/docs/nested/", "/docs", "docs/nested"),
        ("https://example.com/docs/a/b.html?x=1#top", "/docs", "a/b.html"),
        ("//cdn.example.com/docs/old#h", "/docs", "old"),
        ("guide//sub///item/", "", "guide/sub/item"),
        ("no-leading-slash/", "", "no-leading-slash"),
        ("/%67%75%69%64%65/intro", "", "guide/intro"),
        ("/caf%C3%A9/men%C3%BC/", "", "café/menü"),
        ("/Guide/UpperCase/", "", "Guide/UpperCase"),
        ("/docs/a/../b/./c", "/docs", "b/c"),
        ("/../../etc/passwd", "", "etc/passwd"),
        ("", "", ""),
    ],
)
def test_normalize_alias_key_table(raw: str, url_prefix: str, expected: str) -> None:
    norm = normalize_alias_key(raw, url_prefix=url_prefix)
    assert norm == expected
    assert not norm.startswith("/")
    # Idempotence check
    assert normalize_alias_key(norm, url_prefix=url_prefix) == norm


def test_parse_alias_declaration_stub_shapes() -> None:
    assert (
        parse_alias_declaration("/docs/old/", url_prefix="/docs")[1].as_posix() == "old/index.html"
    )  # type: ignore[index]
    assert (
        parse_alias_declaration("/docs/old", url_prefix="/docs")[1].as_posix() == "old/index.html"
    )  # type: ignore[index]
    assert parse_alias_declaration("/docs/old.html", url_prefix="/docs")[1].as_posix() == "old.html"  # type: ignore[index]
    assert (
        parse_alias_declaration("/docs/sub/old.htm", url_prefix="/docs")[1].as_posix()
        == "sub/old.html"
    )  # type: ignore[index]


@pytest.mark.parametrize(
    ("fm_field", "fm_val", "href", "expected_target"),
    [
        ("permalink", "/docs/configuration/", "/docs/configuration/", "target.html"),
        ("permalink", "/docs/configuration/", "/docs/configuration", "target.html"),
        ("permalink", "/docs/configuration/", "/docs/configuration/index.html", "target.html"),
        ("permalink", "/docs/configuration/", "/docs/configuration.html", "target.html"),
        ("permalink", "relative-perma/", "/relative-perma/", "target.html"),
        ("url", "/custom-url.html", "/custom-url.html", "target.html"),
        ("url", "/custom-url.html", "/custom-url", "target.html"),
        ("slug", "/by-slug", "/docs/by-slug", "target.html"),
        ("aliases", ["alt-one", "/docs/alt-two.html"], "/docs/alt-one", "target.html"),
        ("aliases", ["alt-one", "/docs/alt-two.html"], "/docs/alt-two", "target.html"),
        (
            "redirect_from",
            ["/old/a/", "https://old.example/docs/b.html?k=1#z"],
            "/old/a/",
            "target.html",
        ),
        (
            "redirect_from",
            ["/old/a/", "https://old.example/docs/b.html?k=1#z"],
            "/docs/b.html",
            "target.html",
        ),
        ("aliases", ["/Guides/Upper/"], "/docs/Guides/Upper/", "target.html"),
        ("aliases", ["/my%20space/"], "/docs/my space/", "target.html"),
        ("aliases", ["/café/"], "/docs/caf%C3%A9/", "target.html"),
        ("aliases", ["/old?foo=1#bar"], "/docs/old#sec", "target.html"),
    ],
)
def test_alias_resolution_matrix(
    tmp_path: Path, fm_field: str, fm_val: Any, href: str, expected_target: str
) -> None:
    fm_json = json.dumps(fm_val)
    docs = _write_site(
        tmp_path,
        {
            "index.md": f"# Home\n\n[Link]({href})\n",
            "target.md": f"---\n{fm_field}: {fm_json}\n---\n# Target\n\n## Sec {{#sec}}\n",
        },
        config={"url_prefix": "/docs"},
    )
    res = run_pipeline(load_config(docs), write=True)
    assert not [d for d in res.diagnostics if d.code in ("MD2S001", "MD2S019")]
    idx_html = (docs / "_site" / "index.html").read_text(encoding="utf-8")
    assert f'href="./{expected_target}' in idx_html


def test_url_prefix_boundary_and_outside_prefix(tmp_path: Path) -> None:
    docs = _write_site(
        tmp_path,
        {
            "index.md": (
                "# Home\n\n"
                "- [Root](/docs)\n"
                "- [Guide](/docs/guide)\n"
                "- [Docsx](/docsx/page)\n"
                "- [Outside](/other/page)\n"
            ),
            "guide.md": "# Guide\n",
            "docsx/page.md": "# DocsX Page\n",
        },
        config={"url_prefix": "/docs"},
    )
    res = run_pipeline(load_config(docs), write=True)
    broken = [d for d in res.diagnostics if d.code == "MD2S001"]
    assert len(broken) == 1 and broken[0].target == "/other/page"
    html = (docs / "_site" / "index.html").read_text(encoding="utf-8")
    assert 'href="./index.html"' in html
    assert 'href="./guide.html"' in html
    assert 'href="docsx/page.html"' in html


def test_collisions_real_page_and_nav_order(tmp_path: Path) -> None:
    docs = _write_site(
        tmp_path,
        {
            "index.md": "---\norder: 0\n---\n# Home\n\n[Claimed](/shared/)\n",
            "alpha.md": (
                "---\norder: 1\npermalink: /shared/\nredirect_from: [/index.html]\n---\n# Alpha\n"
            ),
            "beta.md": "---\norder: 2\npermalink: /shared/\n---\n# Beta\n",
            "real.md": "---\norder: 3\naliases: [/alpha.html]\n---\n# Real\n",
        },
    )
    res = run_pipeline(load_config(docs), write=True)
    collisions = [d for d in res.diagnostics if d.code == "MD2S019"]
    # alpha.md -> index.html + beta.md -> alpha's /shared/ + real.md -> alpha.html
    assert len(collisions) == 3
    msgs = "\n".join(d.message for d in collisions)
    assert "index.md" in msgs
    assert "alpha.md" in msgs
    # Nav-order first (alpha.md) wins /shared/
    idx_html = (docs / "_site" / "index.html").read_text(encoding="utf-8")
    assert 'href="./alpha.html"' in idx_html
    # Real pages must never be overwritten by redirect stubs
    assert "<title>Alpha" in (docs / "_site" / "alpha.html").read_text(encoding="utf-8")
    assert "<title>Home" in (docs / "_site" / "index.html").read_text(encoding="utf-8")


def test_hidden_and_draft_page_aliases(tmp_path: Path) -> None:
    docs = _write_site(
        tmp_path,
        {
            "index.md": "# Home\n\n[H](/hidden-alias) [D](/draft-alias)\n",
            "secret.md": "---\nhidden: true\nslug: /hidden-alias\n---\n# Secret\n",
            "wip.md": "---\ndraft: true\nslug: /draft-alias\n---\n# WIP\n",
        },
    )
    res_no_draft = run_pipeline(load_config(docs), write=True)
    html_no = (docs / "_site" / "index.html").read_text(encoding="utf-8")
    assert 'href="./secret.html"' in html_no
    assert any(d.code == "MD2S001" and d.target == "/draft-alias" for d in res_no_draft.diagnostics)

    res_with_draft = run_pipeline(load_config(docs), drafts=True, write=True)
    html_yes = (docs / "_site" / "index.html").read_text(encoding="utf-8")
    assert 'href="./wip.html"' in html_yes
    assert not any(d.code == "MD2S001" for d in res_with_draft.diagnostics)


def test_obsidian_phrase_alias_keeps_wikilink_without_stub(tmp_path: Path) -> None:
    docs = _write_site(
        tmp_path,
        {
            "index.md": "# Home\n\nSee [[Install Alias]]\n",
            "setup.md": "---\naliases: [Install Alias]\n---\n# Setup\n",
        },
    )
    res = run_pipeline(load_config(docs), write=True)
    assert not res.diagnostics
    html = (docs / "_site" / "index.html").read_text(encoding="utf-8")
    assert 'href="./setup.html"' in html
    assert not (docs / "_site" / "Install Alias").exists()


def test_link_map_longest_prefix_and_interaction_order(tmp_path: Path) -> None:
    docs = _write_site(
        tmp_path,
        {
            "index.md": (
                "# Home\n\n"
                "- [Sub](sub/inner.md)\n"
                "- [StdRoot](../std/vec/index.html#push)\n"
                "- [LegacyIgnored](legacy/old.html)\n"
                "- [External](https://example.com/a)\n"
            ),
            "sub/inner.md": (
                "# Inner\n\n"
                "- [DeepStd](../../std/option.html?v=1#top)\n"
                "- [NormApi](../api/v2/users)\n"
            ),
        },
        config={
            "link_map": {
                "../std/": "https://doc.rust-lang.org/std/",
                "../std/vec/": "https://doc.rust-lang.org/std/vec/special/",
                "api/": "/internal-api/",
            },
            "link_ignore": ["legacy/**", "https://example.com/**"],
        },
    )
    res = run_pipeline(load_config(docs), write=True)
    assert not res.diagnostics
    idx_html = (docs / "_site" / "index.html").read_text(encoding="utf-8")
    # Longest prefix ../std/vec/ beats ../std/
    assert (
        'href="https://doc.rust-lang.org/std/vec/special/index.html#push" '
        'class="external" rel="noopener"' in idx_html
    )
    assert '<a href="legacy/old.html">LegacyIgnored</a>' in idx_html

    inner_html = (docs / "_site" / "sub" / "inner.html").read_text(encoding="utf-8")
    # Normalized sub/../api/v2/users matches api/ -> /internal-api/v2/users (site-abs, not external)
    assert '<a href="/internal-api/v2/users">NormApi</a>' in inner_html
    assert 'class="external"' not in '<a href="/internal-api/v2/users">NormApi</a>'


def test_link_ignore_globs_never_affect_external_urls(tmp_path: Path) -> None:
    docs = _write_site(
        tmp_path,
        {
            "index.md": (
                "# Home\n\n"
                "- [Deep](a/b/c/item.html#sec)\n"
                "- [QMark](v1/doc.html)\n"
                "- [Class](chap2/ref.md)\n"
                "- [Ext](https://example.com/doc.md)\n"
            )
        },
        config={"link_ignore": ["**/item.html", "v?/doc.html", "chap[12]/*"]},
    )
    res = run_pipeline(load_config(docs), write=True)
    assert not res.diagnostics
    html = (docs / "_site" / "index.html").read_text(encoding="utf-8")
    assert '<a href="a/b/c/item.html#sec">Deep</a>' in html
    assert '<a href="v1/doc.html">QMark</a>' in html
    assert '<a href="chap2/ref.md">Class</a>' in html
    assert 'href="https://example.com/doc.md" class="external" rel="noopener"' in html


def test_mdbook_like_legacy_link_has_no_broken_link_class(tmp_path: Path) -> None:
    # Verifies the ignored link in tests/fixtures/mdbook_like specifically renders clean
    import dataclasses
    import shutil

    src_docs = Path(__file__).parent / "fixtures" / "mdbook_like" / "docs"
    docs = tmp_path / "docs"
    shutil.copytree(src_docs, docs)
    cfg = dataclasses.replace(
        load_config(docs),
        output_dir=docs / "_site",
        link_map=(("../std/", "https://doc.rust-lang.org/std/"),),
        link_ignore=("legacy/**",),
    )
    run_pipeline(cfg, write=True)
    intro_html = (docs / "_site" / "intro.html").read_text(encoding="utf-8")
    assert '<a href="legacy/old.html">legacy</a>' in intro_html


def test_redirects_crawler_exclusions_canonical_netlify_and_determinism(tmp_path: Path) -> None:
    docs = _write_site(
        tmp_path,
        {
            "index.md": "# Home\n\n[Setup](guide/setup.md)\n",
            "guide/setup.md": (
                "---\n"
                "title: Setup Guide\n"
                "tags: [install]\n"
                "permalink: /old/setup/\n"
                "aliases: [/legacy-setup.html, /extless]\n"
                "redirect_from:\n"
                "  - /guide/setup.html\n"  # own out_rel -> no self-stub!
                "---\n"
                "# Setup Guide\n"
            ),
        },
        config={
            "site_url": "https://docs.example.org/proj/",
            "redirects": {"enabled": True, "formats": ["html", "netlify"]},
        },
    )
    res1 = run_pipeline(load_config(docs), write=True)
    out = docs / "_site"

    # Expected stub outputs exist & their meta-refresh targets exist cleanly on disk
    stubs = [
        (out / "old" / "setup" / "index.html", "../../guide/setup.html"),
        (out / "legacy-setup.html", "guide/setup.html"),
        (out / "extless" / "index.html", "../guide/setup.html"),
    ]
    for stub_path, expected_rel in stubs:
        assert stub_path.is_file(), f"Missing stub {stub_path}"
        stub_html = stub_path.read_text(encoding="utf-8")
        assert f'content="0; url={expected_rel}"' in stub_html
        assert '<meta name="robots" content="noindex" />' in stub_html
        assert (
            '<link rel="canonical" href="https://docs.example.org/proj/guide/setup.html" />'
            in stub_html
        )
        assert f'<a href="{expected_rel}">Setup Guide</a>' in stub_html
        # Target resolves relative to stub directory
        assert (stub_path.parent / expected_rel).resolve().is_file()

    # Self-stub not generated; guide/setup.html remains real page
    assert "Generated landing" not in (out / "guide" / "setup.html").read_text(encoding="utf-8")
    assert "<article" in (out / "guide" / "setup.html").read_text(encoding="utf-8")

    # Netlify _redirects emitted cleanly sorted
    redirects_txt = (out / "_redirects").read_text(encoding="utf-8")
    assert redirects_txt == (
        "/extless/ /guide/setup.html 301\n"
        "/legacy-setup.html /guide/setup.html 301\n"
        "/old/setup/ /guide/setup.html 301\n"
    )

    # Excluded from sitemap, llms, search, nav, tags, graph, backlinks
    sitemap = (out / "sitemap.xml").read_text(encoding="utf-8")
    for excluded in ("old/setup", "legacy-setup.html", "extless"):
        assert excluded not in sitemap
    llms = (out / "llms.txt").read_text(encoding="utf-8")
    for excluded in ("old/setup", "legacy-setup.html", "extless"):
        assert excluded not in llms
    search_js = (out / "assets" / "search-index.js").read_text(encoding="utf-8")
    # Stub pages are never entries; aliases are searchable terms ("a") on the real page.
    for excluded in ("old/setup", "legacy-setup.html", "extless"):
        assert f'"u":"{excluded}' not in search_js
        assert f'"u":"{excluded}/' not in search_js
    assert res1.site.graph is not None
    assert len(res1.site.pages) == 2

    # Determinism check
    bytes_run1 = {
        p.relative_to(out).as_posix(): p.read_bytes()
        for p in sorted(out.rglob("*"))
        if p.is_file() and ".md2site-cache" not in p.relative_to(out).parts
    }
    res2 = run_pipeline(load_config(docs), write=True)
    assert res2.written_files == []
    assert res2.removed_files == []
    bytes_run2 = {
        p.relative_to(out).as_posix(): p.read_bytes()
        for p in sorted(out.rglob("*"))
        if p.is_file() and ".md2site-cache" not in p.relative_to(out).parts
    }
    assert bytes_run1 == bytes_run2

    # Disabling redirects removes stubs cleanly on rebuild
    (docs / "md2site.config.json").write_text(
        json.dumps({"site_url": "https://docs.example.org/proj/", "redirects": {"enabled": False}}),
        encoding="utf-8",
    )
    run_pipeline(load_config(docs), write=True)
    assert not (out / "legacy-setup.html").exists()
    assert not (out / "_redirects").exists()


def test_config_validation_for_prefix_link_map_and_redirects(tmp_path: Path) -> None:
    for bad_cfg in [
        {"url_prefix": "docs"},
        {"url_prefix": "/docs/"},
        {"url_prefix": "/docs?x=1"},
        {"url_prefix": "/docs#frag"},
        {"link_map": {"": "https://example.com"}},
        {"link_map": {"x/": "relative/path"}},
        {"link_map": {"x/": "javascript:alert(1)"}},
        {"redirects": {"formats": ["apache"]}},
    ]:
        d = tmp_path / f"case_{abs(hash(json.dumps(bad_cfg, sort_keys=True)))}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "md2site.config.json").write_text(json.dumps(bad_cfg), encoding="utf-8")
        with pytest.raises(ConfigError):
            load_config(d)


def test_glob_nfa_handles_10k_repeated_stars() -> None:
    pat = compile_glob(("**/" * 10_000) + "*.html")
    assert pat.match("a/b/c/index.html")
    assert not pat.match("a/b/c/index.md")
    assert not pat.match(("x/" * 2000) + "nope.txt")


def test_hypothesis_alias_normalization_idempotent() -> None:
    hypothesis = pytest.importorskip("hypothesis")
    st = pytest.importorskip("hypothesis.strategies")

    @hypothesis.given(
        raw=st.text(
            alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/_-.%?&#= ",
            min_size=0,
            max_size=80,
        ),
        pref=st.sampled_from(["", "/docs", "/v1/api"]),
    )
    def _prop(raw: str, pref: str) -> None:
        key = normalize_alias_key(raw, url_prefix=pref)
        assert not key.startswith("/")
        assert normalize_alias_key(key, url_prefix=pref) == key
        # Also verify no regex warnings / crashes in parse_alias_declaration
        parsed = parse_alias_declaration(raw, url_prefix=pref)
        if parsed is not None:
            canon, stub_rel, _variants = parsed
            assert not canon.startswith("/")
            assert not stub_rel.as_posix().startswith("/")
            assert re.search(r"[\n\r]", canon) is None

    _prop()
