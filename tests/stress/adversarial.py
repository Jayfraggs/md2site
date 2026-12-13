"""Hostile and pathological input corpus builders for adversarial stress testing."""

from __future__ import annotations

import contextlib
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from tests.stress.corpus import (
    ambiguous_wikilinks,
    anchor_storm,
    big_page,
    link_storm,
)


@dataclass(frozen=True)
class AdversarialCase:
    """Definition of one adversarial test case."""

    key: str
    category: str
    builder: Callable[[Path], None]
    mode: str = "build"  # "build" | "invalid_utf8" | "diag_flood" | "nfc_nfd" | "windows_reserved"
    timeout: float = 35.0
    params: str = ""
    full_only: bool = False


def _write_index(docs: Path, text: str) -> None:
    (docs / "index.md").write_text(text, encoding="utf-8")


def _build_weird_filenames(docs: Path) -> None:
    _write_index(docs, "# Weird Names Home\n\nAll files scanned cleanly.\n")
    names = [
        "hash#tag.md",
        "pct%20name.md",
        "with spaces.md",
        "emoji_🚀_note.md",
        "\u200frtl_note.md",
        "-leading-dash.md",
        ("a" * 235) + ".md",
    ]
    if os.name != "nt":
        names.append("why?.md")
    for idx, fname in enumerate(names):
        (docs / fname).write_text(f"# File {idx}\n\ncontent\n", encoding="utf-8")


def _build_nfc_nfd(docs: Path) -> None:
    _write_index(docs, "# Unicode Normalization\n")
    (docs / "cafe\u0301.md").write_text("# NFD Cafe\n", encoding="utf-8")
    (docs / "caf\u00e9.md").write_text("# NFC Cafe\n", encoding="utf-8")


def _build_windows_reserved(docs: Path) -> None:
    _write_index(docs, "# Windows Reserved\n")
    for name in ("CON.md", "aux.md", "nul.md"):
        with contextlib.suppress(OSError):
            (docs / name).write_text(f"# {name}\n", encoding="utf-8")


def _build_table_wide(docs: Path, cols: int = 2000, rows: int = 200) -> None:
    header = "| " + " | ".join(f"c{c}" for c in range(cols)) + " |"
    sep = "| " + " | ".join("---" for _ in range(cols)) + " |"
    row = "| " + " | ".join("x" for _ in range(cols)) + " |"
    body = "\n".join([header, sep, *([row] * rows)])
    _write_index(docs, f"# Wide Table\n\n{body}\n")


def _build_table_tall(docs: Path, rows: int = 100_000) -> None:
    header = "| a | b | c |\n|---|---|---|"
    row = "| 1 | 2 | 3 |"
    _write_index(docs, "# Tall Table\n\n" + header + "\n" + ("\n".join([row] * rows)) + "\n")


def _build_diag_flood(docs: Path, count: int = 100_000) -> None:
    (docs / "target.md").write_text("# Target\n", encoding="utf-8")
    lines = ["# Flood\n"] + [f"- [dead {i}](./missing_{i}.md)" for i in range(count)]
    _write_index(docs, "\n".join(lines) + "\n")


def _build_diag_flood_baseline_ignore(docs: Path, count: int = 100_000) -> None:
    import json

    _build_diag_flood(docs, count=count)
    # Mix config ignore globs + 80k baseline entries over 100k diagnostics
    (docs / "md2site.config.json").write_text(
        json.dumps(
            {
                "baseline": "md2site-baseline.json",
                "ignore": [
                    {
                        "code": "MD2S001",
                        "file": "index.md",
                        "target": "./missing_0*",
                        "reason": "bench",
                    },
                    {
                        "code": "MD2S001",
                        "file": "index.md",
                        "target": "./missing_1*",
                        "reason": "bench",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    entries = [
        {
            "code": "MD2S001",
            "file": "index.md",
            "key": f"target:./missing_{i}.md",
            "count": 1,
        }
        for i in range(20_000, count)
    ]
    (docs / "md2site-baseline.json").write_text(
        json.dumps({"version": 1, "entries": entries}),
        encoding="utf-8",
    )


def _build_invalid_utf8(docs: Path) -> None:
    _write_index(docs, "# Home\n\n- [Bad](bad.md)\n")
    (docs / "bad.md").write_bytes(b"# Bad UTF-8\n\n\xff\xfe\xfd valid suffix\n")


def get_adversarial_catalog() -> list[AdversarialCase]:
    """Return the complete adversarial stress catalog (Prompt 20 Task 6)."""
    return [
        # --- Nesting / parser pumps ---
        AdversarialCase(
            "bq_depth3000", "pump", lambda d: _write_index(d, "# T\n\n" + "> " * 3000 + "deep\n")
        ),
        AdversarialCase(
            "list_depth1000",
            "pump",
            lambda d: _write_index(
                d, "# T\n\n" + "".join(" " * (2 * i) + "- item\n" for i in range(1000))
            ),
        ),
        AdversarialCase(
            "emph50k", "pump", lambda d: _write_index(d, "# T\n\n" + "*a " * 50_000 + "\n")
        ),
        AdversarialCase(
            "ticks100k", "pump", lambda d: _write_index(d, "# T\n\n" + "`" * 100_000 + "\n")
        ),
        AdversarialCase(
            "brackets200k", "pump", lambda d: _write_index(d, "# T\n\n" + "[" * 200_000 + "\n")
        ),
        AdversarialCase(
            "wikiopen50k", "pump", lambda d: _write_index(d, "# T\n\n" + "[[" * 50_000 + "\n")
        ),
        AdversarialCase(
            "embedopen30k",
            "pump",
            lambda d: _write_index(d, "# T\n\n" + "![[x" * 30_000 + "\n"),
            timeout=6.0,
        ),
        AdversarialCase(
            "lt100k", "pump", lambda d: _write_index(d, "# T\n\n" + "<" * 100_000 + "\n")
        ),
        AdversarialCase(
            "entity100k", "pump", lambda d: _write_index(d, "# T\n\n" + "&amp;&#x" * 50_000 + "\n")
        ),
        AdversarialCase(
            "tilde100k", "pump", lambda d: _write_index(d, "# T\n\n" + "~" * 100_000 + "\n")
        ),
        AdversarialCase(
            "eq100k", "pump", lambda d: _write_index(d, "# T\n\n" + "=" * 100_000 + "\n")
        ),
        AdversarialCase(
            "caret100k", "pump", lambda d: _write_index(d, "# T\n\n" + "^" * 100_000 + "\n")
        ),
        AdversarialCase(
            "dollar100k", "pump", lambda d: _write_index(d, "# T\n\n" + "$" * 100_000 + "\n")
        ),
        AdversarialCase(
            "colon100k", "pump", lambda d: _write_index(d, "# T\n\n" + ":" * 100_000 + "\n")
        ),
        AdversarialCase(
            "customid_open50k", "pump", lambda d: _write_index(d, "# T\n\n" + "{#" * 50_000 + "\n")
        ),
        AdversarialCase(
            "block_markers50k",
            "pump",
            lambda d: _write_index(d, "# T\n\n" + '!!! note\n:::\n=== "T"\n' * 17_000),
        ),
        # --- Size ---
        AdversarialCase("oneline5mb", "size", lambda d: big_page(d, "oneline", 5_000_000)),
        AdversarialCase(
            "lines50k", "size", lambda d: _write_index(d, "# T\n\n" + "line text\n" * 50_000)
        ),
        AdversarialCase(
            "dupheads20k", "size", lambda d: _write_index(d, "# T\n\n" + "## Same\n\n" * 20_000)
        ),
        AdversarialCase(
            "footnotes10k",
            "size",
            lambda d: _write_index(
                d,
                "# T\n\n"
                + " ".join(f"ref[^f{i}]" for i in range(10_000))
                + "\n\n"
                + "\n".join(f"[^f{i}]: note {i}" for i in range(10_000))
                + "\n",
            ),
        ),
        AdversarialCase(
            "table_wide_2kx200", "size", _build_table_wide, timeout=45.0, full_only=True
        ),
        AdversarialCase("table_tall_100k", "size", _build_table_tall, timeout=45.0, full_only=True),
        AdversarialCase(
            "tasklist10k",
            "size",
            lambda d: _write_index(
                d, "# Tasks\n\n" + "".join(f"- [x] item {i}\n" for i in range(10_000))
            ),
            timeout=8.0,
        ),
        AdversarialCase(
            "links50k_para",
            "size",
            lambda d: (
                _write_index(d, "# T\n\n" + " ".join(f"[{i}](t.md)" for i in range(50_000)) + "\n"),
                (d / "t.md").write_text("# Target\n", encoding="utf-8"),
            )[0],
        ),
        AdversarialCase(
            "fence_1m_lines",
            "size",
            lambda d: _write_index(d, "# Code\n\n```text\n" + ("x\n" * 1_000_000) + "```\n"),
        ),
        AdversarialCase("mermaid_2mb", "size", lambda d: big_page(d, "mermaid", 2_000_000)),
        AdversarialCase(
            "html_comment_5mb", "size", lambda d: big_page(d, "html_comment", 5_000_000)
        ),
        # --- Front matter ---
        AdversarialCase(
            "fm_unclosed5mb",
            "frontmatter",
            lambda d: _write_index(d, "---\n" + ("key: value\n" * 400_000)),
        ),
        AdversarialCase(
            "fm_keys100k",
            "frontmatter",
            lambda d: _write_index(
                d,
                "---\n" + "".join(f"k_{i}: v_{i}\n" for i in range(100_000)) + "---\n\n# Body\n",
            ),
        ),
        AdversarialCase(
            "fm_nested_flow",
            "frontmatter",
            lambda d: _write_index(
                d,
                "---\ntags: " + ("[" * 2000) + "a" + ("]" * 2000) + "\n---\n\n# Body\n",
            ),
        ),
        AdversarialCase(
            "fm_folded_5mb",
            "frontmatter",
            lambda d: _write_index(
                d,
                "---\ndesc: >\n" + ("  " + ("w" * 98) + "\n") * 50_000 + "---\n\n# Body\n",
            ),
        ),
        AdversarialCase(
            "fm_flow_500k",
            "frontmatter",
            lambda d: _write_index(d, "---\ntags: " + ("[" * 500_000) + "\n---\n\n# Body\n"),
        ),
        AdversarialCase(
            "attr_list_100k",
            "pump",
            lambda d: _write_index(d, "# T\n\nPara " + ("{ .a " * 100_000) + "}\n"),
        ),
        AdversarialCase(
            "attr_braces_1m",
            "pump",
            lambda d: _write_index(d, "# T\n\nPara " + ("{" * 1_000_000) + "}\n"),
        ),
        AdversarialCase(
            "attr_quotes_pump",
            "pump",
            lambda d: _write_index(d, '# T\n\nPara { title="' + ('\\"' * 50_000) + '" }\n'),
        ),
        AdversarialCase(
            "alias_collision_10k_storm",
            "links",
            lambda d: (
                _write_index(d, "# Home\n\n[Claim](/shared-target/)\n"),
                [
                    (d / f"p_{i}.md").write_text(
                        f"---\npermalink: /shared-target/\n---\n# Page {i}\n",
                        encoding="utf-8",
                    )
                    for i in range(2_000)
                ],
            )[0],
            timeout=15.0,
        ),
        AdversarialCase(
            "alias_50k_5k_pages",
            "size",
            lambda d: (
                _write_index(d, "# Home\n"),
                [
                    (d / f"p_{i}.md").write_text(
                        "---\naliases:\n"
                        + "".join(f"  - /a_{i}_{j}\n" for j in range(10))
                        + f"---\n# Page {i}\n",
                        encoding="utf-8",
                    )
                    for i in range(5_000)
                ],
            )[0],
            timeout=35.0,
            full_only=True,
        ),
        AdversarialCase(
            "bom_crlf",
            "frontmatter",
            lambda d: (d / "index.md").write_bytes(
                "\ufeff---\r\ntitle: BOM\norder: 1\r\n---\r\n\r\n# Hello\r\n\nWorld\r\n".encode(
                    "utf-8"
                )
            ),
        ),
        AdversarialCase(
            "nul_bytes",
            "frontmatter",
            lambda d: _write_index(d, "# Title\x00One\n\nBody\x00with\x00nuls\n"),
        ),
        AdversarialCase("invalid_utf8", "frontmatter", _build_invalid_utf8, mode="invalid_utf8"),
        # --- Link storms ---
        AdversarialCase(
            "links10k_tree3k",
            "links",
            lambda d: link_storm(d, files=3000, links=10_000, broken_ratio=0.5),
            timeout=13.0,
            params="files=3000,links=10000",
        ),
        AdversarialCase(
            "links250k_500pages",
            "links",
            lambda d: (
                [
                    (d / f"p{i}.md").write_text(
                        f"# Page {i}\n\n"
                        + " ".join(f"[{j}](./p{(i + j) % 500}.md)" for j in range(500))
                        + "\n",
                        encoding="utf-8",
                    )
                    for i in range(500)
                ],
            )[0],
            timeout=60.0,
            params="pages=500,links=250000",
            full_only=True,
        ),
        AdversarialCase(
            "anchor_storm_10k",
            "links",
            lambda d: anchor_storm(d, headings=10_000, links=10_000),
            params="headings=10000,links=10000",
        ),
        AdversarialCase(
            "wikilink_ambig",
            "links",
            lambda d: ambiguous_wikilinks(d, candidates=300, links=10_000),
            timeout=10.0,
            params="candidates=300,links=10000",
        ),
        # --- Diagnostics flood ---
        AdversarialCase(
            "diag_flood_100k",
            "diagnostics",
            _build_diag_flood,
            mode="diag_flood",
            timeout=25.0,
            params="warnings=100000",
        ),
        AdversarialCase(
            "diag_flood_baseline_ignore_100k",
            "diagnostics",
            _build_diag_flood_baseline_ignore,
            mode="diag_flood",
            timeout=25.0,
            params="warnings=100000,ignore+baseline",
        ),
        # --- Unusual filenames ---
        AdversarialCase("weird_filenames", "names", _build_weird_filenames),
        AdversarialCase("nfc_nfd_twins", "names", _build_nfc_nfd, mode="nfc_nfd"),
        AdversarialCase(
            "windows_reserved", "names", _build_windows_reserved, mode="windows_reserved"
        ),
        AdversarialCase(
            "scheme_long_pump",
            "pump",
            lambda d: _write_index(
                d,
                "# T\n\n" + " ".join(f"[l{i}]({'a+.-' * 20}:payload)" for i in range(1000)) + "\n",
            ),
        ),
        AdversarialCase(
            "html_attr_ids_huge",
            "size",
            lambda d: _write_index(
                d,
                "# T\n\n" + ('<span id="x1" name="y1">a</span>\n' * 10_000),
            ),
        ),
        # --- MDX & Includes ---
        AdversarialCase(
            "mdx_100k",
            "pump",
            lambda d: (d / "big.mdx").write_text(
                "import Tabs from '@theme/Tabs';\n\n# Big MDX\n\n"
                + ("<Card title='x' />\n" * 15_000)
                + ("<A>" * 20_000),
                encoding="utf-8",
            ),
            timeout=10.0,
        ),
        AdversarialCase(
            "include_storm",
            "size",
            lambda d: (
                (d / "leaf.txt").write_text("hi\n", encoding="utf-8"),
                _write_index(
                    d,
                    "# Storm\n\n" + ("\n".join("{{#include leaf.txt}}" for _ in range(10_050))),
                ),
            )[1],
            timeout=8.0,
        ),
        AdversarialCase(
            "include_depth_bomb",
            "size",
            lambda d: (
                _write_index(d, "# Depth\n\n{{#include d0.txt}}\n"),
                [
                    (d / f"d{i}.txt").write_text(
                        f"{{{{#include d{i + 1}.txt}}}}\n", encoding="utf-8"
                    )
                    for i in range(20)
                ],
                (d / "d20.txt").write_text("BOTTOM\n", encoding="utf-8"),
            )[0],
            timeout=6.0,
        ),
        AdversarialCase(
            "include_cycle_ring_1000",
            "size",
            lambda d: (
                _write_index(d, "# Ring\n\n{{#include n0.txt}}\n"),
                [
                    (d / f"n{i}.txt").write_text(
                        f"{{{{#include n{(i + 1) % 1000}.txt}}}}\n", encoding="utf-8"
                    )
                    for i in range(1000)
                ],
            )[0],
            timeout=8.0,
        ),
        AdversarialCase(
            "vault_embed_ring_1000",
            "size",
            lambda d: (
                (d / "md2site.config.json").write_text('{"obsidian": true}\n', encoding="utf-8"),
                _write_index(d, "# Ring\n\n![[n0]]\n"),
                [
                    (d / f"n{i}.md").write_text(
                        f"# N{i}\n\n![[n{(i + 1) % 1000}]]\n", encoding="utf-8"
                    )
                    for i in range(1000)
                ],
            )[1],
            timeout=15.0,
            params="pages=1001,obsidian=true",
        ),
        AdversarialCase(
            "vault_embed_fanout_5000",
            "size",
            lambda d: (
                (d / "md2site.config.json").write_text('{"obsidian": true}\n', encoding="utf-8"),
                (d / "leaf.md").write_text("# Leaf\n\nShared snippet ^blk\n", encoding="utf-8"),
                _write_index(
                    d,
                    "# Fanout\n\n" + "\n\n".join("![[leaf#^blk]]" for _ in range(5000)) + "\n",
                ),
            )[2],
            timeout=15.0,
            params="embeds=5000,obsidian=true",
        ),
        AdversarialCase(
            "sanitize_5mb",
            "size",
            lambda d: (
                (d / "md2site.config.json").write_text(
                    '{"html_policy": "sanitize"}\n', encoding="utf-8"
                ),
                _write_index(
                    d,
                    '# Sanitize 5MB\n\n<div title="'
                    + ("a" * 5_000_000)
                    + '">body</div>\n\n<script>alert(1)</script>\n',
                ),
            )[1],
            timeout=10.0,
            params="html_policy=sanitize,bytes=5MB",
        ),
    ]
