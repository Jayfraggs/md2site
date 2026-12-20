"""Unit and integration tests for sandboxed widgets (Prompt 58)."""

from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from md2site.build import run_pipeline
from md2site.config import Config, WidgetsConfig
from md2site.widgets import (
    WIDGET_ALLOW,
    WIDGET_CSP,
    build_widget_srcdoc,
    find_remote_resource_urls,
    load_widget_sdk,
    make_widget_id,
    parse_widget_info,
    validate_widget,
    widgets_policy_status,
)


def _cfg(tmp_path: Path, **kwargs: object) -> Config:
    return Config(
        docs_dir=tmp_path,
        output_dir=tmp_path / "_site",
        repo_root=tmp_path,
        **kwargs,  # type: ignore[arg-type]
    )


@pytest.mark.parametrize(
    ("info", "body", "expect_ok", "err_substr"),
    [
        ("", "<p>ok</p>", True, ""),
        ('title="Hello"', "<p>ok</p>", True, ""),
        ("title='Single'", "<p>ok</p>", True, ""),
        ('title="Quoted \\"hi\\""', "<p>ok</p>", True, ""),
        ('title="Backslash \\\\"', "<p>ok</p>", True, ""),
        ("height=120", "<p>ok</p>", True, ""),
        ("height=240", "<p>ok</p>", True, ""),
        ("height=1200", "<p>ok</p>", True, ""),
        ("height=119", "<p>ok</p>", False, "out of range"),
        ("height=1201", "<p>ok</p>", False, "out of range"),
        ("height=abc", "<p>ok</p>", False, "invalid height"),
        ("height=-10", "<p>ok</p>", False, "out of range"),
        ("state=true", "<p>ok</p>", True, ""),
        ("state=false", "<p>ok</p>", True, ""),
        ("state=TRUE", "<p>ok</p>", True, ""),
        ("state=yes", "<p>ok</p>", False, "invalid state"),
        ("export=none", "<p>ok</p>", True, ""),
        ("export=text", "<p>ok</p>", True, ""),
        ("export=markdown", "<p>ok</p>", True, ""),
        ("export=json", "<p>ok</p>", True, ""),
        ("export=csv", "<p>ok</p>", True, ""),
        ("export=xml", "<p>ok</p>", False, "invalid export"),
        ("permissions=forms", "<p>ok</p>", True, ""),
        ("permissions=forms,forms", "<p>ok</p>", True, ""),
        ("permissions=popups", "<p>ok</p>", False, "invalid permissions"),
        ("permissions=same-origin", "<p>ok</p>", False, "invalid permissions"),
        ("id=my-widget-1", "<p>ok</p>", True, ""),
        ("id=" + "a" * 40, "<p>ok</p>", True, ""),
        ("id=" + "a" * 41, "<p>ok</p>", False, "invalid id"),
        ("id=Bad_ID", "<p>ok</p>", False, "invalid id"),
        ("unknown=1", "<p>ok</p>", False, "unknown parameter"),
        ("title=a title=b", "<p>ok</p>", False, "duplicate parameter"),
        ("title", "<p>ok</p>", False, "missing '=value'"),
        ('title="unterminated', "<p>ok</p>", False, "unterminated quote"),
        ("title=", "<p>ok</p>", False, "empty value"),
        ('title="' + "x" * 201 + '"', "<p>ok</p>", False, "200 characters"),
        ('title="' + "x" * 2100 + '"', "<p>ok</p>", False, "2048 bytes"),
        ("", "<!doctype html><p>nope</p>", False, "whole-document"),
        ("", "  <!DOCTYPE html>", False, "whole-document"),
        ("", "<html><body>hi</body></html>", False, "whole-document"),
        ("", "<head><title>x</title></head>", False, "whole-document"),
        ("", "<body>hi</body>", False, "whole-document"),
        ("height=99999 foo=bar", "<p>bad</p>", False, "out of range"),
        (
            'title="All" height=320 state=true export=csv permissions=forms id=all-1',
            "<p>ok</p>",
            True,
            "",
        ),
    ],
)
def test_validate_widget_table(
    tmp_path: Path, info: str, body: str, expect_ok: bool, err_substr: str
) -> None:
    spec, _, errors = validate_widget(info, body, config=_cfg(tmp_path), page_src=tmp_path / "a.md")
    if expect_ok:
        assert spec is not None
        assert errors == []
    else:
        assert spec is None
        assert any(err_substr in e for e in errors), errors


def test_src_traversal_symlink_and_oversize(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, widgets=WidgetsConfig(max_source_kb=1))
    outside = tmp_path.parent / "secret_widget.html"
    outside.write_text("<p>secret</p>", encoding="utf-8")
    try:
        _, _, errs = validate_widget(
            f"src=../{outside.name}", "", config=cfg, page_src=tmp_path / "a.md"
        )
        assert any("escapes" in e for e in errs)
    finally:
        outside.unlink(missing_ok=True)

    big = tmp_path / "big.html"
    big.write_text("x" * 2048, encoding="utf-8")
    _, _, errs = validate_widget("src=big.html", "", config=cfg, page_src=tmp_path / "a.md")
    assert any("exceeds limit" in e for e in errs)

    target = tmp_path / "real.html"
    target.write_text("<p>hi</p>", encoding="utf-8")
    link = tmp_path / "link.html"
    link.symlink_to(target)
    _, _, errs = validate_widget("src=link.html", "", config=cfg, page_src=tmp_path / "a.md")
    assert any("symlink" in e for e in errs)

    spec, body, errs = validate_widget("src=real.html", "", config=cfg, page_src=tmp_path / "a.md")
    assert spec is not None and errs == [] and body == "<p>hi</p>"


def test_duplicate_id_rejected(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    seen: set[str] = set()
    spec1, _, errs1 = validate_widget("id=dup", "<p>1</p>", config=cfg, seen_ids=seen)
    spec2, _, errs2 = validate_widget("id=dup", "<p>2</p>", config=cfg, seen_ids=seen)
    assert spec1 is not None and not errs1
    assert spec2 is None and any("duplicate" in e for e in errs2)


def test_policy_matrix(tmp_path: Path) -> None:
    assert widgets_policy_status(_cfg(tmp_path, html_policy="allow"))[0] is True
    assert widgets_policy_status(_cfg(tmp_path, html_policy="sanitize"))[0] is False
    assert widgets_policy_status(_cfg(tmp_path, html_policy="escape"))[0] is False
    assert widgets_policy_status(_cfg(tmp_path, csp=True))[0] is False
    assert widgets_policy_status(_cfg(tmp_path, widgets=WidgetsConfig(enabled=False)))[0] is False
    assert (
        widgets_policy_status(
            _cfg(tmp_path, html_policy="sanitize", widgets=WidgetsConfig(enabled=True))
        )[0]
        is True
    )


def test_srcdoc_escaping_and_contract() -> None:
    hostile = '</iframe><script>alert("x")</script>&<>\x00café' + ("a" * 1000)
    wid = make_widget_id("guide.md", 0, "Test")
    assert re.match(r"^w-[0-9a-f]{8}$", wid)
    raw = build_widget_srcdoc(hostile, wid)
    assert WIDGET_CSP in raw
    assert raw.index('id="md2site-widget-sdk"') < raw.index(hostile)
    escaped = html.escape(raw, quote=True)
    assert '"' not in escaped
    assert "<" not in escaped
    assert html.unescape(escaped) == raw
    assert "allow-same-origin" not in WIDGET_ALLOW


def test_remote_url_detection() -> None:
    urls = find_remote_resource_urls(
        '<script src="https://evil.example/x.js"></script><img src="//cdn.example/a.png">'
    )
    assert urls == ["https://evil.example/x.js", "//cdn.example/a.png"]


def test_js_size_budgets() -> None:
    sdk_bytes = len(load_widget_sdk().encode("utf-8"))
    host_path = (
        Path(__file__).resolve().parent.parent / "src" / "md2site" / "static" / "js" / "widgets.js"
    )
    host_bytes = len(host_path.read_bytes())
    assert sdk_bytes <= 4096, f"widget-sdk.js exceeds 4 KB: {sdk_bytes}"
    assert host_bytes <= 8192, f"widgets.js exceeds 8 KB: {host_bytes}"


def test_zero_cost_and_cap_and_search(tmp_path: Path) -> None:
    # Page without widgets -> no widgets.js emitted or referenced
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("# Home\n\nPlain page.\n", encoding="utf-8")
    out = tmp_path / "_site"
    cfg = Config(docs_dir=docs, output_dir=out, repo_root=tmp_path)
    run_pipeline(cfg)
    assert not (out / "assets" / "widgets.js").exists()
    assert "widgets.js" not in (out / "index.html").read_text(encoding="utf-8")

    # Page with 21 widgets -> 20 live + 1 fallback + MD2S030; title indexed, body excluded
    fences = [f'```widget title="Widget {i}"\n<p>SECRET_TOKEN_{i}</p>\n```\n' for i in range(21)]
    (docs / "many.md").write_text("# Many\n\n" + "\n".join(fences), encoding="utf-8")
    result = run_pipeline(cfg)
    assert (out / "assets" / "widgets.js").exists()
    many_html = (out / "many.html").read_text(encoding="utf-8")
    assert many_html.count('<iframe class="widget-frame"') == 20
    assert "allow-same-origin" not in many_html
    assert any(d.code == "MD2S030" and "max_per_page" in d.message for d in result.diagnostics)
    many_page = next(p for p in result.site.pages if p.rel.as_posix() == "many.md")
    assert "Widget 0" in many_page.text
    assert "SECRET_TOKEN_0" not in many_page.text


def test_widgets_js_pure_functions_via_node() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node not installed")
    js_path = (
        Path(__file__).resolve().parent.parent / "src" / "md2site" / "static" / "js" / "widgets.js"
    )
    script = f"""
global.window = {{ addEventListener() {{}} }};
global.document = {{
  readyState: 'loading',
  addEventListener() {{}},
  querySelectorAll() {{ return []; }}
}};
require({json.dumps(str(js_path))});
const w = window.md2siteWidgets;
const ve = (t, p, id = 'w-1', v = 1) =>
  w.validateEnvelope({{ __md2site: v, id, type: t, payload: p }}, 'w-1');
const assert = (c, m) => {{ if (!c) {{ console.error('FAIL:', m); process.exit(1); }} }};
assert(w.sanitizeFilename('../../etc/passwd') === '.._.._etc_passwd', 'filename');
assert(w.sanitizeFilename('..') === 'export.txt', 'dotdot');
assert(w.sanitizeMime('text/csv') === 'text/csv', 'csv mime');
assert(w.sanitizeMime('text/html') === 'text/plain', 'bad mime');
assert(w.checkSafeJson({{ a: [1, true, 'x'] }}, 0) === true, 'safe json');
assert(w.checkSafeJson(JSON.parse('{{"__proto__":{{}}}}'), 0) === false, 'proto');
assert(w.checkSafeJson({{ constructor: {{}} }}, 0) === false, 'ctor');
assert(ve('hello', {{}}) !== null, 'hello');
assert(ve('hello', {{}}, 'w-1', 2) === null, 'ver');
assert(ve('hello', {{}}, 'w-2') === null, 'id');
assert(ve('eval', {{}}) === null, 'type');
assert(ve('resize', {{ height: 300 }}) !== null, 'resize');
assert(ve('resize', {{ height: NaN }}) === null, 'nan');
assert(ve('export', {{ text: 'hi' }}) !== null, 'export');
assert(ve('export', {{ text: 'x'.repeat(300000) }}) === null, 'export max');
assert(ve('announce', {{ text: 'ok' }}) !== null, 'announce');
assert(ve('announce', {{ text: 'x'.repeat(600) }}) === null, 'announce max');
const rl = w.createRateLimiter(20, 2);
assert(rl(0) === true && rl(0) === true && rl(0) === false, 'rate limit');
assert(rl(100) === true, 'refill');
console.log('OK');
"""
    proc = subprocess.run([node, "-e", script], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert "OK" in proc.stdout


def test_parse_widget_info_empty() -> None:
    params, errors = parse_widget_info("   ")
    assert params == {} and errors == []


def test_widget_lint_hints() -> None:
    from md2site.widgets import WidgetSpec, find_widget_lint_hints

    spec = WidgetSpec()
    body = (
        "<form><base href='/'><link rel='stylesheet' href='x.css'>"
        "<script src='https://evil.example/a.js'></script>"
        "<script>localStorage.setItem('a','1');fetch('https://e.test');"
        "window.open('https://e.test');</script>"
        "<style>body{background:url(https://e.test/a.png)}</style></form>"
    )
    hints = find_widget_lint_hints(body, spec)
    joined = "\n".join(hints)
    assert "md2site.setState()" in joined
    assert "connect-src 'none'" in joined
    assert "CSS url()" in joined
    assert "permissions=forms" in joined
    assert "popup/modal" in joined
    assert "<link>" in joined
    assert "<base>" in joined
    assert "<script src=...>" in joined

    # With permissions=forms, <form> hint is suppressed.
    spec_forms = WidgetSpec(permissions=("forms",))
    assert not any("permissions=forms" in h for h in find_widget_lint_hints("<form>", spec_forms))


def test_parse_stored_state_hardening_via_node() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node not installed")
    js_path = (
        Path(__file__).resolve().parent.parent / "src" / "md2site" / "static" / "js" / "widgets.js"
    )
    script = f"""
global.window = {{ addEventListener() {{}} }};
global.document = {{
  readyState: 'loading',
  addEventListener() {{}},
  querySelectorAll() {{ return []; }}
}};
require({json.dumps(str(js_path))});
const w = window.md2siteWidgets;
const assert = (c, m) => {{ if (!c) {{ console.error('FAIL:', m); process.exit(1); }} }};
const ok = w.parseStoredState('{{"a":1,"nested":{{"b":"hi"}}}}', 1024);
assert(ok.ok === true && ok.value.a === 1, 'valid stored state');
assert(Object.getPrototypeOf(ok.value) === null, 'null proto');
assert(Object.getPrototypeOf(ok.value.nested) === null, 'nested null proto');
assert(w.parseStoredState('not json', 1024).ok === false, 'corrupt json');
assert(w.parseStoredState('x'.repeat(2000), 1024).ok === false, 'oversized');
assert(w.parseStoredState('{{"__proto__":{{"polluted":1}}}}', 1024).ok === false, 'proto key');
console.log('OK');
"""
    proc = subprocess.run([node, "-e", script], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert "OK" in proc.stdout
