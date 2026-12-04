"""Unit tests for POSIX path and relative URL helpers."""

from __future__ import annotations

from pathlib import PurePosixPath

import pytest

from md2site.paths import assign_out_rels, out_rel_for, rel_url, root_prefix


@pytest.mark.parametrize(
    ("rel_md", "expected"),
    [
        ("index.md", "index.html"),
        ("README.md", "index.html"),
        ("guide/README.markdown", "guide/index.html"),
        ("guide/setup.md", "guide/setup.html"),
        ("a/b/c.markdown", "a/b/c.html"),
    ],
)
def test_out_rel_for(rel_md: str, expected: str) -> None:
    assert out_rel_for(PurePosixPath(rel_md)) == PurePosixPath(expected)


@pytest.mark.parametrize(
    ("out_rel", "expected"),
    [
        ("index.html", "./"),
        ("about.html", "./"),
        ("a/b.html", "../"),
        ("a/index.html", "../"),
        ("a/b/c.html", "../../"),
    ],
)
def test_root_prefix(out_rel: str, expected: str) -> None:
    assert root_prefix(PurePosixPath(out_rel)) == expected


@pytest.mark.parametrize(
    ("from_out", "to_out", "expected"),
    [
        ("index.html", "about.html", "./about.html"),
        ("a/x.html", "a/y.html", "./y.html"),
        ("index.html", "a/b.html", "a/b.html"),
        ("a/b.html", "index.html", "../index.html"),
        ("a/b/c.html", "a/d/e.html", "../d/e.html"),
        ("a/b.html", "a/sub/page.html", "sub/page.html"),
        ("index.html", "my docs/café & tea.html", "my%20docs/caf%C3%A9%20%26%20tea.html"),
        ("my docs/a.html", "my docs/b page.html", "./b%20page.html"),
    ],
)
def test_rel_url(from_out: str, to_out: str, expected: str) -> None:
    url = rel_url(PurePosixPath(from_out), PurePosixPath(to_out))
    assert url == expected
    assert not url.startswith("/")


def test_assign_out_rels_index_beats_readme_and_detects_collision() -> None:
    rels = [
        PurePosixPath("guide/README.md"),
        PurePosixPath("guide/index.md"),
        PurePosixPath("a.md"),
        PurePosixPath("a.markdown"),
    ]
    mapping, diags = assign_out_rels(rels)
    assert mapping[PurePosixPath("guide/index.md")] == PurePosixPath("guide/index.html")
    assert mapping[PurePosixPath("guide/README.md")] == PurePosixPath("guide/README.html")
    assert len(diags) == 2
    assert all(d.code == "MD2S008" for d in diags)
