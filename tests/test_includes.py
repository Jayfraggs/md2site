"""Comprehensive unit, security, caching, diagnostic-remap, and watcher tests for includes."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from md2site.build import run_pipeline
from md2site.config import load_config
from md2site.diagnostics import MD2S001, MD2S016, MD2S017
from md2site.includes import IncludeCache, expand_includes
from md2site.watcher import WatchSession


def _write_site(
    tmp_path: Path,
    files: dict[str, str],
    *,
    docs_sub: str = ".",
    config: dict[str, object] | None = None,
) -> Path:
    repo = tmp_path
    docs = (repo / docs_sub).resolve()
    docs.mkdir(parents=True, exist_ok=True)
    for rel, content in files.items():
        dest = repo / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")
    if config is not None:
        (docs / "md2site.config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    return docs


def test_includes_fenced_rustdoc_playground_snippets_and_unsupported(tmp_path: Path) -> None:
    docs = _write_site(
        tmp_path,
        {
            "src/index.md": (
                "# Home\n\n"
                "```rust\n"
                "{{#rustdoc_include ../listings/demo.rs}}\n"
                "```\n\n"
                "```rust\n"
                "{{#playground ../listings/play.rs editable}}\n"
                "```\n\n"
                '--8<-- "snippets/tip.md"\n\n'
                "{{#title Ignored Title}}\n\n"
                "Inline `{{#include missing.txt}}` stays literal.\n"
            ),
            "src/snippets/tip.md": "Included **tip** text.\n",
            "listings/demo.rs": (
                "# fn hidden_setup() {}\n"
                "#[allow(dead_code)]\n"
                "#![allow(unused)]\n"
                "fn main() {\n"
                "    #\n"
                '    println!("visible");\n'
                "}\n"
            ),
            "listings/play.rs": 'fn play() { println!("playground_ok"); }\n',
        },
        docs_sub="src",
        config={"repo_root": ".."},
    )
    res = run_pipeline(load_config(docs), write=True)
    warnings = [d for d in res.diagnostics if d.level != "info"]
    assert warnings == []
    assert any(
        d.code == MD2S016 and d.level == "info" and "{{#title" in (d.target or "")
        for d in res.diagnostics
    )

    html_out = (docs / "_site" / "index.html").read_text(encoding="utf-8")
    assert "println!" in html_out and "visible" in html_out
    assert "playground_ok" in html_out
    assert "hidden_setup" not in html_out
    assert "#![allow(unused)]" in html_out
    assert "#[allow(dead_code)]" in html_out
    assert "<strong>tip</strong>" in html_out
    assert "{{#title Ignored Title}}" in html_out
    assert "<code>{{#include missing.txt}}</code>" in html_out


def test_includes_range_matrix_anchors_and_crlf(tmp_path: Path) -> None:
    docs = _write_site(
        tmp_path,
        {
            "index.md": (
                "# Ranges\n\n"
                "SINGLE:\n{{#include lines.txt:2}}\n"
                "RANGE:\n{{#include lines.txt:2:4}}\n"
                "FROM:\n{{#include lines.txt:4:}}\n"
                "TO:\n{{#include lines.txt::2}}\n"
                "ALL:\n{{#include lines.txt::}}\n"
                "ANCHOR:\n{{#include anchored.rs:outer}}\n"
            ),
        },
    )
    (docs / "lines.txt").write_bytes(b"L1\r\nL2\r\nL3\r\nL4\r\nL5\r\n")
    (docs / "anchored.rs").write_text(
        "outside1\n"
        "// ANCHOR: outer\n"
        "outer_a\n"
        "// ANCHOR: inner\n"
        "inner_x\n"
        "// ANCHOR_END: inner\n"
        "outer_b\n"
        "// ANCHOR_END: outer\n"
        "outside2\n",
        encoding="utf-8",
    )

    cfg = load_config(docs)
    inc = expand_includes(
        (docs / "index.md").read_text(encoding="utf-8"),
        source_path=docs / "index.md",
        page_rel="index.md",
        config=cfg,
    )
    assert inc.diagnostics == ()
    assert "SINGLE:\nL2\n" in inc.text
    assert "RANGE:\nL2\nL3\nL4\n" in inc.text
    assert "FROM:\nL4\nL5\n" in inc.text
    assert "TO:\nL1\nL2\n" in inc.text
    assert "ALL:\nL1\nL2\nL3\nL4\nL5\n" in inc.text
    assert "ANCHOR:\nouter_a\ninner_x\nouter_b\n" in inc.text
    assert "ANCHOR:" not in inc.text.split("ANCHOR:\n", 1)[1]
    assert "outside" not in inc.text
    assert "\r" not in inc.text


@pytest.mark.parametrize(
    "directive",
    [
        "{{#include lines.txt:0}}",
        "{{#include lines.txt:4:2}}",
        "{{#include lines.txt:99}}",
        "{{#include lines.txt:bad:2}}",
        "{{#include lines.txt:1:2:3}}",
        "{{#include anchored.rs:missing_anchor}}",
        "{{#include unclosed.rs:open_only}}",
    ],
)
def test_includes_invalid_ranges_and_anchors_emit_md2s017(tmp_path: Path, directive: str) -> None:
    docs = _write_site(
        tmp_path,
        {
            "index.md": f"# Err\n\n{directive}\n",
            "lines.txt": "a\nb\nc\n",
            "anchored.rs": "// ANCHOR: a\nx\n// ANCHOR_END: a\n",
            "unclosed.rs": "// ANCHOR: open_only\nx\n",
        },
    )
    res = run_pipeline(load_config(docs), write=False)
    assert any(d.code == MD2S017 and d.level == "warning" and d.line == 3 for d in res.diagnostics)


def test_includes_roots_traversal_and_symlink_escape(tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP_SECRET\n", encoding="utf-8")

    repo = tmp_path / "repo"
    docs = _write_site(
        repo,
        {
            "docs/sub/page.md": (
                "# Page\n\n"
                "{{#include shared.txt}}\n"
                "{{#include docs_only.txt}}\n"
                "{{#include repo_only.txt}}\n"
                "{{#include ../../secret.txt}}\n"
                "{{#include sym_secret.txt}}\n"
            ),
            "docs/sub/shared.txt": "FROM_FILE\n",
            "docs/shared.txt": "FROM_DOCS\n",
            "docs/docs_only.txt": "DOCS_ONLY\n",
            "repo_only.txt": "REPO_ONLY\n",
        },
        docs_sub="docs",
        config={"repo_root": ".."},
    )
    sym = docs / "sub" / "sym_secret.txt"
    try:
        os.symlink(secret, sym)
    except OSError:  # pragma: no cover
        pytest.skip("symlinks not supported on this platform")

    res = run_pipeline(load_config(docs), write=True)
    html_out = (docs / "_site" / "sub" / "page.html").read_text(encoding="utf-8")
    assert "FROM_FILE" in html_out
    assert "DOCS_ONLY" in html_out
    assert "REPO_ONLY" in html_out
    assert "TOP_SECRET" not in html_out
    md17 = [d for d in res.diagnostics if d.code == MD2S017]
    assert len(md17) == 2
    assert all(d.line in (6, 7) for d in md17)


def test_includes_cycles_diamond_depth_bytes_and_storm_caps(tmp_path: Path) -> None:
    docs = _write_site(
        tmp_path,
        {
            "cycle.md": "# Cycle\n\n{{#include a.md}}\n",
            "a.md": "LineA\n{{#include b.md}}\n",
            "b.md": "LineB\n{{#include a.md}}\n",
            "diamond.md": "# Diamond\n\n{{#include d1.md}}\n{{#include d2.md}}\n",
            "d1.md": "D1 {{#include leaf.md}}\n",
            "d2.md": "D2 {{#include leaf.md}}\n",
            "leaf.md": "LEAF\n",
            "depth.md": "# Depth\n\n{{#include c1.md}}\n",
            "c1.md": "{{#include c2.md}}\n",
            "c2.md": "{{#include c3.md}}\n",
            "c3.md": "{{#include c4.md}}\n",
            "c4.md": "TOO_DEEP\n",
            "big.txt": "x" * 600,
            "byte_cap.md": "# Bytes\n\n{{#include big.txt}}\n",
            "page_cap.md": (
                "# PageCap\n\n" + "\n".join(f"{{{{#include p{i}.txt}}}}" for i in range(7)) + "\n"
            ),
            **{f"p{i}.txt": "y" * 400 for i in range(7)},
            "storm.md": "# Storm\n\n" + "\n".join("{{#include leaf.md}}" for _ in range(10_050)),
        },
        config={"includes": {"enabled": True, "max_depth": 3, "max_bytes": 500}},
    )
    res = run_pipeline(load_config(docs), write=False)
    md17 = [d for d in res.diagnostics if d.code == MD2S017]
    assert any(d.file == "cycle.md" and "->" in d.message for d in md17)
    assert not any(d.file == "diamond.md" for d in md17)
    assert any(d.file == "depth.md" and "depth limit" in d.message.lower() for d in md17)
    assert any(d.file == "byte_cap.md" and "per-include byte limit" in d.message for d in md17)
    assert any(d.file == "page_cap.md" and "byte budget" in d.message for d in md17)
    assert any(d.file == "storm.md" and "directive cap" in d.message.lower() for d in md17)


def test_include_cache_reads_once_across_10k_includes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    docs = _write_site(
        tmp_path,
        {
            "main.md": "# Cache\n\n" + "\n".join("{{#include snippet.txt}}" for _ in range(10_000)),
            "snippet.txt": "hello\n",
        },
    )
    cfg = load_config(docs)
    cache = IncludeCache()
    read_calls = 0
    orig_read_bytes = Path.read_bytes

    def counting_read_bytes(self: Path) -> bytes:
        nonlocal read_calls
        if self.name == "snippet.txt":
            read_calls += 1
        return orig_read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", counting_read_bytes)
    inc = expand_includes(
        (docs / "main.md").read_text(encoding="utf-8"),
        source_path=docs / "main.md",
        page_rel="main.md",
        config=cfg,
        cache=cache,
        max_page_bytes=10_000_000,
    )
    assert inc.diagnostics == ()
    assert inc.stats.directives_expanded == 10_000
    assert read_calls == 1


def test_includes_remap_diagnostics_and_preserve_main_lines(tmp_path: Path) -> None:
    docs = _write_site(
        tmp_path,
        {
            "main.md": (
                "---\n"
                "title: Main\n"
                "---\n"
                "# Main\n\n"
                "{{#include part.md}}\n\n"
                "[Missing After Include](after_missing.md)\n"
            ),
            "part.md": "Part line 1.\n[Missing Inside Part](inside_missing.md)\nPart line 3.\n",
        },
    )
    res = run_pipeline(load_config(docs), write=False)
    broken = [d for d in res.diagnostics if d.code == MD2S001 and d.file == "main.md"]
    assert len(broken) == 2

    inside = next(d for d in broken if d.target == "inside_missing.md")
    after = next(d for d in broken if d.target == "after_missing.md")
    # Line 6 is `{{#include part.md}}` (3 lines front matter + 1 heading + 1 blank + 1 include)
    assert inside.line == 6
    assert "(via part.md:2)" in inside.message
    # Line 8 in main.md must stay 8 despite part.md expanding to 3 lines!
    assert after.line == 8
    assert "(via" not in after.message


def test_watcher_rebuilds_when_included_file_changes(tmp_path: Path) -> None:
    docs = _write_site(
        tmp_path,
        {
            "docs/index.md": "# Home\n\n{{#include ../snippets/shared.txt}}\n",
            "snippets/shared.txt": "VERSION_ONE\n",
        },
        docs_sub="docs",
        config={"repo_root": ".."},
    )
    cfg = load_config(docs)
    session = WatchSession(cfg, path_arg=docs)
    init_res = session.initial_build()
    assert "VERSION_ONE" in (docs / "_site" / "index.html").read_text(encoding="utf-8")
    snippet_path = (tmp_path / "snippets" / "shared.txt").resolve()
    assert snippet_path in init_res.site.include_dependents

    snippet_path.write_text("VERSION_TWO\n", encoding="utf-8")
    upd_res, was_inc, err = session.handle_changes({snippet_path})
    assert err is None
    assert upd_res is not None
    assert was_inc is False
    assert "VERSION_TWO" in (docs / "_site" / "index.html").read_text(encoding="utf-8")
