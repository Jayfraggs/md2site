"""Unit tests for the built-in YAML-subset front matter parser."""

from __future__ import annotations

from md2site.frontmatter import split_front_matter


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
        '---\ntitle: unquoted"quote\n---\nBody\n',
        "---\ntitle: {nested: 1}\n---\nBody\n",
        "---\ntags: [a, b\n---\nBody\n",
        "---\ntags: [a, ]\n---\nBody\n",
        "---\ntags: [a, [b]]\n---\nBody\n",
        '---\ntags: ["unterminated]\n---\nBody\n',
        "---\nnested:\n  child: true\n---\nBody\n",
        "---\n- orphan list item\n---\nBody\n",
        "---\naliases:\n  -\n---\nBody\n",
        "---\naliases:\n  - {bad: 1}\n---\nBody\n",
        "---\nnot a key value\n---\nBody\n",
    ]:
        meta, _body, _offset, err = split_front_matter(bad)
        assert meta == {}
        assert err is not None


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
