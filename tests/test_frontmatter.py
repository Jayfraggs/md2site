"""Unit tests for the built-in YAML-subset front matter parser."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from md2site.config import load_config
from md2site.frontmatter import split_front_matter
from md2site.scanner import scan
from md2site.site_files import extract_page_updated


def test_no_front_matter() -> None:
    meta, body, offset, err = split_front_matter("# Hello\n\nWorld\n")
    assert meta == {}
    assert body == "# Hello\n\nWorld\n"
    assert offset == 0
    assert err is None


def test_supported_yaml_subset_with_bom_and_crlf() -> None:
    raw = (
        "\ufeff---\r\n"
        'title: "My: Document"\r\n'
        "subtitle: 'It''s great'\r\n"
        "order: 1.5\r\n"
        "count: 42\r\n"
        "hidden: false\r\n"
        "draft: true\r\n"
        "tags: [api, \"v1, beta\", 'cli']\r\n"
        "# comment ignored\r\n"
        "aliases:\r\n"
        "  - Overview\r\n"
        '  - "Start Here"\r\n'
        "---\r\n"
        "# Body Heading\r\n"
    )
    meta, body, offset, err = split_front_matter(raw)
    assert err is None
    assert meta == {
        "title": "My: Document",
        "subtitle": "It's great",
        "order": 1.5,
        "count": 42,
        "hidden": False,
        "draft": True,
        "tags": ["api", "v1, beta", "cli"],
        "aliases": ["Overview", "Start Here"],
    }
    assert body == "# Body Heading\n"
    assert offset == 13


def test_empty_inline_list_and_null_value() -> None:
    raw = "---\ntags: []\norder:\n---\nBody\n"
    meta, body, offset, err = split_front_matter(raw)
    assert err is None
    assert meta == {"tags": [], "order": None}
    assert body == "Body\n"
    assert offset == 4


def test_malformed_front_matter_returns_error_not_exception() -> None:
    for bad in [
        "---\ntitle: Unterminated\n# body\n",
        '---\ntitle: "unclosed quote\n---\nBody\n',
        '---\ntitle: "bad\\qescape"\n---\nBody\n',
        '---\ntitle: "trailing\\\n---\nBody\n',
        "---\ntags: [a, b\n---\nBody\n",
        '---\ntags: ["unterminated]\n---\nBody\n',
        "---\n- orphan list item\n---\nBody\n",
        "---\nnot a key value\n---\nBody\n",
        "---\nkey: &anc val\n---\nBody\n",
        "---\nkey: *alias\n---\nBody\n",
        "---\nkey: !!str 123\n---\nBody\n",
        "---\n<<: *base\n---\nBody\n",
        "---\n? complex_key\n---\nBody\n",
        "---\nnested:\n\tchild: true\n---\nBody\n",
    ]:
        meta, _body, _offset, err = split_front_matter(bad)
        assert meta == {}
        assert err is not None

    # Constructs newly valid in the v0.4 YAML subset
    for good, expected in [
        ('---\ntitle: unquoted"quote\n---\nBody\n', {"title": 'unquoted"quote'}),
        ("---\ntitle: {nested: 1}\n---\nBody\n", {"title": {"nested": 1}}),
        ("---\ntags: [a, ]\n---\nBody\n", {"tags": ["a"]}),
        ("---\ntags: [a, [b]]\n---\nBody\n", {"tags": ["a", ["b"]]}),
        ("---\nnested:\n  child: true\n---\nBody\n", {"nested": {"child": True}}),
        ("---\naliases:\n  -\n---\nBody\n", {"aliases": [None]}),
        ("---\naliases:\n  - {bad: 1}\n---\nBody\n", {"aliases": [{"bad": 1}]}),
    ]:
        meta, _body, _offset, err = split_front_matter(good)
        assert err is None
        assert meta == expected


def test_escapes_null_tilde_and_ellipsis_terminator() -> None:
    raw = (
        "---\n"
        'escaped: "line1\\n\\t\\"quote\\"\\\\slash\\/"\n'
        'empty_q: ""\n'
        "nothing: null\n"
        "tilde: ~\n"
        "inline_esc: [\"a\\\\b\", 'c']\n"
        "...\n"
        "Body text\n"
    )
    meta, body, offset, err = split_front_matter(raw)
    assert err is None
    assert meta == {
        "escaped": 'line1\n\t"quote"\\slash/',
        "empty_q": "",
        "nothing": None,
        "tilde": None,
        "inline_esc": ["a\\b", "c"],
    }
    assert body == "Body text\n"
    assert offset == 7


def test_bounded_front_matter_max_bytes() -> None:
    small_unclosed = "---\ntitle: Oops\n# Body keeps working\n"
    meta, body, offset, err = split_front_matter(small_unclosed, max_bytes=1024)
    assert meta == {}
    assert "Oops" in body
    assert offset == 0
    assert err is not None and "missing closing" in err

    big_unclosed = "---\n" + ("key: value\n" * 50_000)
    meta, body, offset, err = split_front_matter(big_unclosed, max_bytes=4096)
    assert meta == {}
    assert body == ""
    assert offset == 0
    assert err is not None and "4096" in err

    huge_single_line = "---\n" + ("x" * 10_000)
    meta2, body2, offset2, err2 = split_front_matter(huge_single_line, max_bytes=256)
    assert meta2 == {}
    assert body2 == ""
    assert offset2 == 0
    assert err2 is not None and "256" in err2

    closed_over_cap = "---\ntitle: " + ("a" * 500) + "\n---\n# Real Body\n"
    meta3, _b3, _o3, err3 = split_front_matter(closed_over_cap, max_bytes=128)
    assert meta3 == {}
    assert err3 is not None and "128" in err3

    meta4, body4, offset4, err4 = split_front_matter(closed_over_cap, max_bytes=0)
    assert err4 is None
    assert meta4 == {"title": "a" * 500}
    assert body4 == "# Real Body\n"
    assert offset4 == 3


def test_toml_front_matter_and_errors() -> None:
    raw = (
        "+++\n"
        'title = "TOML Page"\n'
        "order = 3\n"
        "draft = false\n"
        'tags = ["toml", "v04"]\n'
        "date = 2026-03-15\n"
        "updated = 2026-03-16T09:30:00Z\n"
        "[nested]\n"
        "boost = 1.5\n"
        "+++\n"
        "# Heading\n"
    )
    meta, body, offset, err = split_front_matter(raw)
    assert err is None
    assert meta == {
        "title": "TOML Page",
        "order": 3,
        "draft": False,
        "tags": ["toml", "v04"],
        "date": "2026-03-15",
        "updated": "2026-03-16T09:30:00+00:00",
        "nested": {"boost": 1.5},
    }
    assert body == "# Heading\n"
    assert offset == 10

    bad_toml = "+++\ntitle = [unclosed\n+++\n# Heading\n"
    meta_bad, _, _, err_bad = split_front_matter(bad_toml)
    assert meta_bad == {}
    assert err_bad is not None and "line 2:" in err_bad


def test_yaml_block_scalars_comments_nested_and_flow() -> None:
    raw = (
        "---\n"
        "# leading comment\n"
        "title: Overview # inline comment\n"
        "url: https://example.com/#frag # comment after url\n"
        'hash_quoted: "keep # inside quotes"\n'
        "lit: |\n"
        "  line 1\n"
        "  line 2\n"
        "lit_strip: |-\n"
        "  trimmed\n"
        "lit_keep: |+\n"
        "  kept\n"
        "\n"
        "fold: >\n"
        "  first line\n"
        "  second line\n"
        "\n"
        "  second para\n"
        "fold_indent: |2\n"
        "    indented two extra\n"
        "plain_ml: first part\n"
        "  second part\n"
        "yes_str: yes\n"
        "no_str: no\n"
        "date_iso: 2026-01-15\n"
        "team:\n"
        "  - name: Alice\n"
        "    roles:\n"
        "      - admin\n"
        "      - editor\n"
        "  - name: Bob\n"
        "    roles: [viewer]\n"
        "flow_ml: [\n"
        '  "one",\n'
        "  # comment in flow\n"
        "  two,\n"
        "]\n"
        "flow_map: {\n"
        "  a: 1,\n"
        "  b: {c: true},\n"
        "}\n"
        "---\n"
        "# Body\n"
    )
    meta, body, _, err = split_front_matter(raw)
    assert err is None
    assert meta["title"] == "Overview"
    assert meta["url"] == "https://example.com/#frag"
    assert meta["hash_quoted"] == "keep # inside quotes"
    assert meta["lit"] == "line 1\nline 2\n"
    assert meta["lit_strip"] == "trimmed"
    assert meta["lit_keep"] == "kept\n\n"
    assert meta["fold"] == "first line second line\nsecond para\n"
    assert meta["fold_indent"] == "  indented two extra\n"
    assert meta["plain_ml"] == "first part second part"
    assert meta["yes_str"] == "yes"
    assert meta["no_str"] == "no"
    assert meta["date_iso"] == "2026-01-15"
    assert meta["team"] == [
        {"name": "Alice", "roles": ["admin", "editor"]},
        {"name": "Bob", "roles": ["viewer"]},
    ]
    assert meta["flow_ml"] == ["one", "two"]
    assert meta["flow_map"] == {"a": 1, "b": {"c": True}}
    assert body == "# Body\n"


def test_duplicate_keys_last_wins_and_scanner_field_mapping(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text(
        (
            "---\n"
            "title: First\n"
            "title: Second\n"
            "tags: alpha, beta , gamma\n"
            "date:\n"
            "  created: 2025-01-01\n"
            "  updated: 2026-02-02\n"
            "search:\n"
            "  boost: 1.5\n"
            "---\n"
            "\n"
            "Body\n"
        ),
        encoding="utf-8",
    )
    cfg = load_config(docs)
    pages, diags = scan(cfg)
    assert len(pages) == 1
    page = pages[0]
    assert page.title == "Second"
    assert page.tags == ("alpha", "beta", "gamma")
    assert page.meta["search"] == {"boost": 1.5}
    assert extract_page_updated(page.meta) == ("2026-02-02", "2026-02-02")
    assert any(d.code == "MD2S009" and "Duplicate YAML key 'title'" in d.message for d in diags)
    assert any("line 3:" in d.message for d in diags if d.code == "MD2S009")


def test_optional_pyyaml_parser_and_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    yaml_mod = pytest.importorskip("yaml")
    assert yaml_mod is not None
    raw = "---\ntitle: Auto Parsed\ncount: 7\ndate: 2026-05-01\n---\n# Hi\n"
    meta_auto, _, _, err_auto = split_front_matter(raw, parser="auto")
    assert err_auto is None
    assert meta_auto == {"title": "Auto Parsed", "count": 7, "date": "2026-05-01"}

    monkeypatch.setitem(sys.modules, "yaml", None)
    meta_fb, _, _, err_fb = split_front_matter(raw, parser="auto")
    assert err_fb is None
    assert meta_fb == {"title": "Auto Parsed", "count": 7, "date": "2026-05-01"}


_DIFFERENTIAL_YAML_SAMPLES: list[str] = [
    "",
    "# only a comment",
    "title: Simple",
    "title: 'Single quoted'",
    "title: 'It''s escaped'",
    'title: "Double quoted"',
    'title: "Escaped \\n\\t\\"quote\\" \\/ \\\\"',
    'unicode: "Star \\u2605 hex \\x41 wide \\U0001F680"',
    "empty_val:",
    "explicit_null: null",
    "tilde_null: ~",
    "bool_true: true",
    "bool_false: false",
    "int_pos: 42",
    "int_neg: -17",
    "int_zero: 0",
    "float_pos: 3.14",
    "float_neg: -0.25",
    "float_exp: 1.5e+2",
    "semver_stays_str: 1.2.3",
    "date_stays_str: 2026-12-07",
    "url_colons: https://example.com:8443/path#sec",
    "comment_trail: value # ignored trailing comment",
    "comment_nospace: foo#bar",
    "list_empty: []",
    "map_empty: {}",
    "list_inline: [1, two, true, false, null, 'a,b', \"c:d\"]",
    "list_nested: [[1, 2], [3, [4, 5]]]",
    "map_inline: {a: 1, b: two, c: {d: true}}",
    "list_block:\n  - alpha\n  - beta\n  - 10\n  - true\n",
    "list_block_zero_indent:\n- one\n- two\n",
    "list_of_maps:\n  - name: Ada\n    score: 100\n  - name: Alan\n    score: 99\n",
    "deep_nest:\n  l1:\n    l2:\n      l3:\n        k: v\n",
    (
        "mixed_nest:\n  items:\n    - id: 1\n      tags: [x, y]\n"
        "    - id: 2\n      tags:\n        - z\n"
    ),
    "literal_basic: |\n  line one\n  line two\n",
    "literal_strip: |-\n  line one\n  line two\n",
    "literal_keep: |+\n  line one\n\n",
    "literal_blank: |\n  para 1\n\n  para 2\n",
    "folded_basic: >\n  line one\n  line two\n",
    "folded_strip: >-\n  line one\n  line two\n",
    "folded_keep: >+\n  line one\n\n",
    "folded_para: >\n  para 1 line a\n  para 1 line b\n\n  para 2 line a\n",
    "folded_indented: >\n  normal\n\n    indented code\n  back\n",
    "literal_explicit_indent: |2\n    kept space\n  plain\n",
    "folded_explicit_indent: >2-\n    kept\n  joined\n",
    "multiline_plain: hello world\n  continued here\n",
    'multiline_double: "first\n  second\n\n  third"\n',
    "multiline_single: 'first\n  second\n\n  third'\n",
    'double_cont: "hello \\\n  world"\n',
    "multiline_flow_list: [\n  a,\n  b, # inline\n  c,\n]\n",
    "multiline_flow_map: {\n  x: 10,\n  y: [1, 2],\n}\n",
    "trailing_comma_flow: [a, b, ]",
    "trailing_comma_map: {a: 1, b: 2, }",
    '"a: b": 123',
    "'x y': 456",
    "empty_in_seq:\n  -\n  - val\n",
    "nested_seq_in_seq:\n  -\n    - sub1\n    - sub2\n",
    "description_block_in_map:\n  meta:\n    summary: >\n      Nested folded text.\n",
    "social:\n  cards: true\n  cards_layout_options:\n    title: Documentation\n",
    "search:\n  boost: 1.05\n  exclude: false\n",
    "date:\n  created: 2025-01-01\n  updated: 2025-02-02\n",
    "authors:\n  - alice\n  - bob\n",
    "space_after_colon_only:   \nnext: 1\n",
]


@pytest.mark.parametrize("yaml_body", _DIFFERENTIAL_YAML_SAMPLES)
def test_differential_builtin_vs_pyyaml(yaml_body: str) -> None:
    pytest.importorskip("yaml")
    doc = f"---\n{yaml_body}\n---\n# Body\n" if yaml_body else "---\n---\n# Body\n"
    meta_builtin, body_b, off_b, err_b = split_front_matter(doc, parser="builtin")
    meta_auto, body_a, off_a, err_a = split_front_matter(doc, parser="auto")
    assert err_b is None
    assert err_a is None
    assert body_b == body_a
    assert off_b == off_a
    assert meta_builtin == meta_auto


def test_differential_cached_realworld_yaml_if_present() -> None:
    pytest.importorskip("yaml")
    cache_root = Path(
        os.environ.get("MD2SITE_STRESS_CACHE_DIR", Path.home() / ".cache" / "md2site-stress")
    )
    if not cache_root.is_dir():
        pytest.skip("realworld cache not populated")

    tested = 0
    for md_path in sorted(cache_root.rglob("*.md")):
        if not md_path.is_file():
            continue
        raw = md_path.read_bytes().decode("utf-8-sig", errors="replace")
        meta_b, _, _, err_b = split_front_matter(raw, parser="builtin")
        meta_a, _, _, err_a = split_front_matter(raw, parser="auto")
        if not meta_b and not meta_a and not err_b and not err_a:
            continue
        tested += 1
        # Broken fixture in upstream test suite stays erroring in both parsers
        if "bad_post.md" in md_path.as_posix():
            assert err_b is not None and err_a is not None
            continue
        assert err_b is None, f"Unexpected builtin error in {md_path}: {err_b}"
        if err_a is None and meta_b != meta_a:
            # Known YAML 1.1 (PyYAML) vs YAML 1.2 (md2site) scalar differences:
            # bare yes/no booleans and bare space-separated timestamps
            assert set(meta_b.keys()) == set(meta_a.keys()), f"Key diff in {md_path}"
    assert tested > 0
