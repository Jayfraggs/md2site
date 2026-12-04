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
        "---\ntags: [a, b\n---\nBody\n",
        "---\nnested:\n  child: true\n---\nBody\n",
        "---\n- orphan list item\n---\nBody\n",
        "---\nnot a key value\n---\nBody\n",
    ]:
        meta, _body, _offset, err = split_front_matter(bad)
        assert meta == {}
        assert err is not None
