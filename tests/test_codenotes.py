"""Tests for per-line code annotations: [!code ...] markers and numbered (N) notes."""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from md2site.build import run_pipeline
from md2site.config import CodeNotationConfig, Config
from md2site.diagnostics import MD2S025
from md2site.ext_codenotes import MAX_MARKED_LINES

_LANG_MATRIX = [
    ("js", "const a = 1; // [!code ++]"),
    ("ts", "const a: number = 1; // [!code ++]"),
    ("python", "x = 1  # [!code ++]"),
    ("sql", "SELECT 1; -- [!code ++]"),
    ("html", "<p>hi</p> <!-- [!code ++] -->"),
    ("css", "body { color: red; } /* [!code ++] */"),
    ("yaml", "key: value  # [!code ++]"),
    ("bash", "echo hi  # [!code ++]"),
    ("rust", "let x = 1; // [!code ++]"),
    ("go", "x := 1 // [!code ++]"),
    ("c", "int x = 1; // [!code ++]"),
    ("jsonc", '{"a": 1} // [!code ++]'),
]


@pytest.mark.parametrize(("lang", "line"), _LANG_MATRIX)
def test_language_matrix_markers(lang: str, line: str, tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text(f"# Lang {lang}\n\n```{lang}\n{line}\n```\n", encoding="utf-8")
    res = run_pipeline(Config(docs_dir=docs, output_dir=tmp_path / "_site", repo_root=tmp_path))
    assert res.diagnostics == []
    out = (tmp_path / "_site" / "index.html").read_text(encoding="utf-8")
    assert 'data-notation="true"' in out
    assert 'data-kind="add"' in out
    assert "[!code ++]" not in out


def test_strings_escapes_crlf_unicode_tabs_and_range_clamping(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    content = (
        "# Edge cases\r\n\r\n"
        "```js\r\n"
        'const s = "// [!code ++]";\r\n'
        "const t = `// [!code --]`;\r\n"
        "\tconst u = '🚀'; // [!code warning:5]  \r\n"
        "const last = 1"
    )
    # Append closing fence without trailing newline inside block
    content += "\r\n```\r\n\r\n```ts\r\n// escaped [\\!code error]\r\n```\r\n"
    (docs / "index.md").write_text(content, encoding="utf-8")

    res = run_pipeline(Config(docs_dir=docs, output_dir=tmp_path / "_site", repo_root=tmp_path))
    assert res.diagnostics == []
    out = (
        tmp_path / "_site" / "index.md.html" if False else (tmp_path / "_site" / "index.html")
    ).read_text(encoding="utf-8")
    assert out.count('data-kind="warning"') == 2
    assert 'data-kind="add"' not in out
    assert 'data-kind="remove"' not in out
    assert "[!code ++]" in out
    assert "[!code --]" in out
    assert "[!code error]" in out


def test_combinations_linenums_hll_title_and_nesting(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text(
        "# Combos\n\n"
        '```python title="demo.py" showLineNumbers {2}\n'
        "a = 1  # [!code ++]\n"
        "b = 2\n"
        "c = 3  # [!code highlight]\n"
        "```\n\n"
        "::: steps open\n"
        "1. **Step**\n"
        "   ```js\n"
        "   const x = 1; // (1)\n"
        "   ```\n\n"
        "   1. First note.\n"
        ":::\n",
        encoding="utf-8",
    )
    res = run_pipeline(Config(docs_dir=docs, output_dir=tmp_path / "_site", repo_root=tmp_path))
    assert res.diagnostics == []
    out = (tmp_path / "_site" / "index.html").read_text(encoding="utf-8")
    assert "demo.py" in out
    assert 'data-line-numbers="true"' in out
    assert out.count('class="hll"') == 2  # line 2 from {2} + line 3 from [!code highlight]
    assert 'class="code-annotated"' in out
    assert 'class="code-note-ref"' in out
    assert "components.js" in out


def test_numbered_notes_edge_cases_and_diagnostics(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text(
        "# Notes\n\n"
        "```js\n"
        "const a = 1; // (1)\n"
        "const b = 1; // (1)\n"
        "const c = 3; // (3)!\n"
        "const d = 0; // (0) (100)\n"
        "```\n\n"
        "1. Shared note.\n"
        "2. Unused middle note.\n"
        "3. Third note.\n\n"
        "```js\n"
        "const sep = 1; // (1)\n"
        "```\n\n"
        "Paragraph separates list from block.\n\n"
        "1. Not attached.\n\n"
        "```js\n"
        "const miss = 1; // (2)\n"
        "```\n\n"
        "1. Only one.\n",
        encoding="utf-8",
    )
    res = run_pipeline(Config(docs_dir=docs, output_dir=tmp_path / "_site", repo_root=tmp_path))
    assert len(res.diagnostics) == 1
    assert res.diagnostics[0].code == MD2S025
    assert "(2)" in res.diagnostics[0].message

    out = (tmp_path / "_site" / "index.html").read_text(encoding="utf-8")
    assert out.count('class="code-note-ref"') == 3  # two (1) refs + one (3) ref
    assert "(0) (100)" in out
    assert "// (1)" in out  # from the paragraph-separated block


def test_fallback_without_lexer_over_budget_and_diff_ignored(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text(
        "# Fallback\n\n"
        "```unknownlang\n"
        "val = 1 # [!code ++]\n"
        "```\n\n"
        "```diff\n"
        "+ added // [!code ++]\n"
        "```\n",
        encoding="utf-8",
    )
    res = run_pipeline(
        Config(
            docs_dir=docs,
            output_dir=tmp_path / "_site",
            repo_root=tmp_path,
            max_highlight_bytes=64,
        )
    )
    assert res.diagnostics == []
    out = (tmp_path / "_site" / "index.html").read_text(encoding="utf-8")
    assert 'data-kind="add"' in out
    assert "+ added // [!code ++]" in out


def test_zero_cost_plain_block_and_llms_keeps_markers(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "plain.md").write_text("# Plain\n\n```python\nx = 1\n```\n", encoding="utf-8")
    (docs / "marked.md").write_text(
        "# Marked\n\n```python\nx = 1  # [!code ++]\n```\n", encoding="utf-8"
    )
    res = run_pipeline(Config(docs_dir=docs, output_dir=tmp_path / "_site", repo_root=tmp_path))
    assert res.diagnostics == []
    plain_html = (tmp_path / "_site" / "plain.html").read_text(encoding="utf-8")
    assert "data-notation" not in plain_html
    assert "components.js" not in plain_html

    marked_html = (tmp_path / "_site" / "marked.html").read_text(encoding="utf-8")
    assert "components.js" not in marked_html  # markers-only needs no JS!

    llms_txt = (tmp_path / "_site" / "llms-full.txt").read_text(encoding="utf-8")
    assert "[!code ++]" in llms_txt


def test_disable_via_config_and_marked_lines_cap(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    lines = "\n".join(f"x_{i} = {i}  # [!code ++]" for i in range(MAX_MARKED_LINES + 5))
    (docs / "big.md").write_text(f"# Big\n\n```python\n{lines}\n```\n", encoding="utf-8")
    (docs / "off.md").write_text("# Off\n\n```python\nx = 1  # [!code ++]\n```\n", encoding="utf-8")

    t0 = time.perf_counter()
    res = run_pipeline(Config(docs_dir=docs, output_dir=tmp_path / "_site", repo_root=tmp_path))
    elapsed = time.perf_counter() - t0
    assert elapsed < 10.0
    assert any(d.code == MD2S025 and "5000" in d.message for d in res.diagnostics)

    res_off = run_pipeline(
        Config(
            docs_dir=docs,
            output_dir=tmp_path / "_site_off",
            repo_root=tmp_path,
            code_notation=CodeNotationConfig(markers=False, notes=False),
        )
    )
    assert res_off.diagnostics == []
    off_html = (tmp_path / "_site_off" / "off.html").read_text(encoding="utf-8")
    assert "data-notation" not in off_html
    assert "[!code ++]" in off_html


def test_hypothesis_markers_never_leak_outside_strings(tmp_path: Path) -> None:
    hypothesis = pytest.importorskip("hypothesis")
    st = pytest.importorskip("hypothesis.strategies")

    docs = tmp_path / "docs"
    docs.mkdir()
    counter = {"i": 0}

    @hypothesis.given(
        kind=st.sampled_from(["++", "--", "warning", "error", "focus", "highlight"]),
        var=st.from_regex(r"[a-z][a-z0-9_]{1,10}", fullmatch=True),
    )
    @hypothesis.settings(max_examples=25, deadline=None)
    def _check(kind: str, var: str) -> None:
        idx = counter["i"]
        counter["i"] += 1
        page = docs / f"h_{idx}.md"
        page.write_text(f"# H\n\n```python\n{var} = 1  # [!code {kind}]\n```\n", encoding="utf-8")
        res = run_pipeline(
            Config(docs_dir=docs, output_dir=tmp_path / f"_site_{idx}", repo_root=tmp_path)
        )
        assert res.diagnostics == []
        html_out = (tmp_path / f"_site_{idx}" / f"h_{idx}.html").read_text(encoding="utf-8")
        assert f"[!code {kind}]" not in html_out

    _check()


def test_copy_code_text_builder_via_node() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node not available")
    app_js = Path(__file__).resolve().parent.parent / "src" / "md2site" / "static" / "js" / "app.js"
    script = """
    const fs = require('fs');
    const code = fs.readFileSync(process.argv[1], 'utf8');
    // Minimal DOM shim for extractCodeCopyText
    function makeEl(tag, attrs, children, text) {
      return {
        tagName: tag,
        _attrs: attrs || {},
        _children: children || [],
        _text: text,
        getAttribute(k) { return this._attrs[k] ?? null; },
        querySelectorAll(sel) {
          const want = sel.split(',').map(s => s.trim().replace(/^\\./, ''));
          const out = [];
          function walk(n) {
            const cls = (n._attrs && n._attrs.class || '').split(/\\s+/);
            if (want.some(w => cls.includes(w))) out.push(n);
            for (const c of n._children || []) walk(c);
          }
          walk(this);
          return out;
        },
        querySelector() { return null; },
        cloneNode() {
          const kids = this._children.map(c => c.cloneNode());
          const copy = makeEl(this.tagName, {...this._attrs}, kids, this._text);
          for (const c of copy._children) c.parentNode = copy;
          return copy;
        },
        removeChild(ch) {
          this._children = this._children.filter(c => c !== ch);
        },
        get textContent() {
          if (this._children.length === 0) return this._text || '';
          return this._children.map(c => c.textContent).join('');
        }
      };
    }
    const window = {
      location: { href: '' },
      addEventListener() {},
      setTimeout() {},
      matchMedia() { return { matches: false, addEventListener() {} }; }
    };
    const document = {
      readyState: 'loading',
      documentElement: { setAttribute() {}, getAttribute() { return 'light'; } },
      querySelector() { return null; },
      querySelectorAll() { return []; },
      getElementById() { return null; },
      addEventListener() {},
      body: {}
    };
    eval(code);
    const l1 = makeEl('span', {class: 'code-line', 'data-kind': 'add'}, [
      makeEl('span', {}, [], 'const a = 1;'),
      makeEl('span', {class: 'code-note-ref'}, [], '1')
    ]);
    const l2 = makeEl('span', {class: 'code-line', 'data-kind': 'remove'}, [], 'const old = 2;');
    const l3 = makeEl('span', {class: 'code-line'}, [
      makeEl('span', {class: 'code-ln'}, [], '3'),
      makeEl('span', {}, [], 'const b = 3;')
    ]);
    const nl = () => makeEl('span', {}, [], '\\n');
    const pre = makeEl('pre', {}, [l1, nl(), l2, nl(), l3, nl()]);
    const block = makeEl('div', {'data-notation': 'true'}, [pre]);
    const got = window.md2site.extractCodeCopyText(block, pre);
    console.log(JSON.stringify({got}));
    """
    proc = subprocess.run(
        [node, "-e", script, str(app_js)], capture_output=True, text=True, check=True
    )
    data = json.loads(proc.stdout.strip())
    assert data["got"] == "const a = 1;\nconst b = 3;\n"
