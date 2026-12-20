"""Tests for build-time Mermaid click-through directives, node extractor, notes, and runtime JS."""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from md2site.build import run_pipeline
from md2site.config import Config
from md2site.diagnostics import MD2S001, MD2S005, MD2S025
from md2site.mermaid_ext import (
    MAX_CLICK_DIRECTIVES,
    extract_mermaid_nodes,
    is_dangerous_scheme,
    parse_mermaid_clicks,
)

_REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize(
    ("line", "expect_ok", "expect_target", "expect_tip", "expect_link_target"),
    [
        ('click A "page.md"', True, "page.md", "", "_self"),
        ('click A "page.md#sec" "Go there"', True, "page.md#sec", "Go there", "_self"),
        ('click A "page.md" "Tip" _blank', True, "page.md", "Tip", "_blank"),
        (
            'click A href "https://example.com" "Ext" _blank',
            True,
            "https://example.com",
            "Ext",
            "_blank",
        ),
        ('click A href "mailto:hi@example.com"', True, "mailto:hi@example.com", "", "_self"),
        ('click A "#local-anchor"', True, "#local-anchor", "", "_self"),
        ('  \tclick   Node_1   "a.md"  "Hi"  _top', True, "a.md", "Hi", "_top"),
        ('click A "a.md" "Quote \\"here\\""', True, "a.md", 'Quote "here"', "_self"),
        ('%% click A "ignored.md"', True, None, "", "_self"),
        ("click A call alert(1)", False, None, "", "_self"),
        ('click A call myFn(a, b(c)) "tip"', False, None, "", "_self"),
        ('click A someCallback "tip"', False, None, "", "_self"),
        ('click A "javascript:alert(1)"', False, None, "", "_self"),
        ('click A "JaVaScRiPt:alert(1)"', False, None, "", "_self"),
        ('click A "java&#x09;script:alert(1)"', False, None, "", "_self"),
        ('click A "data:text/html,<script>alert(1)</script>"', False, None, "", "_self"),
        ('click A "vbscript:msgbox(1)"', False, None, "", "_self"),
        ("click A href unquoted.md", False, None, "", "_self"),
        ('click A "unterminated', False, None, "", "_self"),
        ('click A "a.md" "tip" _invalid', False, None, "", "_self"),
        ('click 123bad "a.md"', False, None, "", "_self"),
        ("click", True, None, "", "_self"),
    ],
)
def test_directive_grammar(
    line: str,
    expect_ok: bool,
    expect_target: str | None,
    expect_tip: str,
    expect_link_target: str,
) -> None:
    cleaned, entries, diags = parse_mermaid_clicks(
        f"flowchart LR\n{line}\n", fence_start_line_1based=1, file_rel="d.md"
    )
    if line.strip().startswith("%%"):
        assert entries == [] and diags == []
        assert line in cleaned
        return
    if line.strip() == "click":
        assert entries == [] and diags == []
        return
    assert "click " not in cleaned
    if expect_ok:
        assert diags == []
        assert len(entries) == 1
        assert entries[0].target == expect_target
        assert entries[0].tooltip == expect_tip
        assert entries[0].link_target == expect_link_target
    else:
        assert entries == []
        assert len(diags) == 1
        assert diags[0].code == MD2S025
        assert diags[0].line == 3


@pytest.mark.parametrize(
    "scheme",
    [
        "javascript:alert(1)",
        "  JaVa\nScRiPt:alert(1)",
        "&#106;avascript:alert(1)",
        "data:text/html,hi",
        "vbscript:foo",
    ],
)
def test_is_dangerous_scheme(scheme: str) -> None:
    assert is_dangerous_scheme(scheme)


def test_duplicate_clicks_last_wins_with_info() -> None:
    src = 'flowchart LR\nclick A "first.md"\nclick A "second.md"\n'
    cleaned, entries, diags = parse_mermaid_clicks(src, fence_start_line_1based=1, file_rel="d.md")
    assert "click " not in cleaned
    assert len(entries) == 1
    assert entries[0].target == "second.md"
    assert len(diags) == 1
    assert diags[0].level == "info"
    assert diags[0].code == MD2S025


def test_extract_mermaid_nodes_corpus() -> None:
    flow = """
    flowchart LR
      %% comment with Fake[No]
      classDef cool fill:#fff
      style A stroke:#000
      subgraph grp [Group Label]
        A[Start]:::cool --> B{Check?}
        B -->|yes| C((Done)) & D([Also])
        E[/Input/] -.-> F{{Hex}}
        G>Flag] ==> H[(DB)]
      end
      linkStyle 0 stroke:red
    """
    nodes = extract_mermaid_nodes(flow)
    assert nodes is not None
    assert set(nodes.keys()) >= {"grp", "A", "B", "C", "D", "E", "F", "G", "H"}
    assert nodes["A"] == "Start"
    assert nodes["B"] == "Check?"
    assert nodes["C"] == "Done"
    assert "Fake" not in nodes
    assert "cool" not in nodes

    assert extract_mermaid_nodes('pie\n  "A" : 1\n') is None
    assert extract_mermaid_nodes("gantt\n  title X\n") is None
    assert extract_mermaid_nodes("flowchart LR\n  A@{ shape: rect }\n") is None


def test_end_to_end_links_line_numbers_notes_and_zero_cost(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "target.md").write_text("# Target\n\n## Intro\n\nHello.\n", encoding="utf-8")
    (docs / "plain.md").write_text(
        "# Plain\n\n```mermaid\nflowchart LR\n  A --> B\n```\n", encoding="utf-8"
    )
    (docs / "interactive.md").write_text(
        "# Interactive\n\n"
        "```mermaid\n"
        "flowchart LR\n"
        "  A[One] --> B[Two]\n"
        '  click A "target.md#intro" "Go intro"\n'
        '  click B "target.md#missing"\n'
        '  click C "nope.md"\n'
        "```\n\n"
        "```mermaid notes\n"
        "flowchart LR\n"
        "  X[Alpha] --> Y[Beta]\n"
        "```\n\n"
        "X\n:   Alpha desc.\n\n"
        "```mermaid notes\n"
        "flowchart LR\n"
        "  P --> Q\n"
        "```\n",
        encoding="utf-8",
    )
    res = run_pipeline(Config(docs_dir=docs, output_dir=tmp_path / "_site", repo_root=tmp_path))
    codes_lines = [(d.code, d.line) for d in res.diagnostics]
    assert (MD2S005, 7) in codes_lines
    assert (MD2S001, 8) in codes_lines
    assert (MD2S025, 19) in codes_lines  # notes fence without deflist

    plain_html = (tmp_path / "_site" / "plain.html").read_text(encoding="utf-8")
    assert "data-links=" not in plain_html
    assert "data-notes=" not in plain_html

    inter_html = (tmp_path / "_site" / "interactive.html").read_text(encoding="utf-8")
    assert "data-links=" in inter_html
    assert "target.html#intro" in inter_html
    assert "click A" not in inter_html
    assert 'class="diagram-notes"' in inter_html


def test_mermaid_init_js_safety_invariants_and_node_id_mapper() -> None:
    js_path = _REPO_ROOT / "src" / "md2site" / "static" / "js" / "mermaid-init.js"
    js_text = js_path.read_text(encoding="utf-8")
    assert 'securityLevel: "strict"' in js_text
    assert '"loose"' not in js_text
    assert "htmlLabels: true" not in js_text
    assert "eval(" not in js_text
    assert "new Function" not in js_text

    node = shutil.which("node")
    if node is None:
        pytest.skip("node not available")
    script = """
    const fs = require('fs');
    const code = fs.readFileSync(process.argv[1], 'utf8');
    const window = {};
    const document = { readyState: 'loading', addEventListener() {} };
    eval(code);
    const fakeSvg = {
      querySelectorAll(sel) {
        if (sel === '[data-id]') return [{ getAttribute: () => 'DATA1' }];
        return [
          { getAttribute: () => 'flowchart-A-0' },
          { getAttribute: () => 'state-S1-2' },
          { getAttribute: () => 'classId-Cls-1' },
          { getAttribute: () => 'entity-User-0' },
          { getAttribute: () => 'PLAIN' },
        ];
      }
    };
    const out = {
      safeRel: window.md2site.mermaidIsSafeHref('steps.html#build'),
      safeHttps: window.md2site.mermaidIsSafeHref('https://example.com'),
      blockJs: window.md2site.mermaidIsSafeHref('javascript:alert(1)'),
      blockData: window.md2site.mermaidIsSafeHref('data:text/html,x'),
      mFlow: !!window.md2site.mapMermaidNode(fakeSvg, 'A'),
      mState: !!window.md2site.mapMermaidNode(fakeSvg, 'S1'),
      mClass: !!window.md2site.mapMermaidNode(fakeSvg, 'Cls'),
      mEntity: !!window.md2site.mapMermaidNode(fakeSvg, 'User'),
      mData: !!window.md2site.mapMermaidNode(fakeSvg, 'DATA1'),
      mPlain: !!window.md2site.mapMermaidNode(fakeSvg, 'PLAIN'),
      mMiss: !!window.md2site.mapMermaidNode(fakeSvg, 'MISSING'),
    };
    console.log(JSON.stringify(out));
    """
    proc = subprocess.run(
        [node, "-e", script, str(js_path)], capture_output=True, text=True, check=True
    )
    data = json.loads(proc.stdout.strip())
    assert data == {
        "safeRel": True,
        "safeHttps": True,
        "blockJs": False,
        "blockData": False,
        "mFlow": True,
        "mState": True,
        "mClass": True,
        "mEntity": True,
        "mData": True,
        "mPlain": True,
        "mMiss": False,
    }


def test_mermaid_click_cap_perf() -> None:
    lines = "\n".join(f'click N{i} "a.md"' for i in range(MAX_CLICK_DIRECTIVES + 5))
    t0 = time.perf_counter()
    _, entries, diags = parse_mermaid_clicks(
        f"flowchart LR\n{lines}\n", fence_start_line_1based=1, file_rel="perf.md"
    )
    elapsed = time.perf_counter() - t0
    assert elapsed < 1.0
    assert len(entries) == MAX_CLICK_DIRECTIVES
    assert any(d.code == MD2S025 and "10000" in d.message for d in diags)
