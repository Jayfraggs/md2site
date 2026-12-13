"""Tests for site extension points: head_html, body_end_html, extra_css/js, templates_dir."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from md2site.build import run_pipeline
from md2site.cli import main
from md2site.config import ConfigError, load_config


def test_head_body_inline_and_file_plus_extra_css_js_ordering(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    docs = root / "docs"
    ext = root / "ext"
    docs.mkdir(parents=True)
    ext.mkdir(parents=True)
    (docs / "custom.css").write_text("body { margin: 0; }\n", encoding="utf-8")
    (docs / "index.md").write_text("# Home\n\nSee [Guide](sub/guide.md).\n", encoding="utf-8")
    (docs / "sub").mkdir()
    (docs / "sub" / "guide.md").write_text("# Guide\n\nContent.\n", encoding="utf-8")

    (ext / "head-snippet.html").write_text(
        '<meta name="custom-ext" content="from-file">\n', encoding="utf-8"
    )
    (ext / "theme-extra.css").write_text(".ext-marker { color: red; }\n", encoding="utf-8")
    (ext / "widget.js").write_text("window.__EXT_JS__ = true;\n", encoding="utf-8")

    cfg_path = root / "md2site.config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "docs_dir": "docs",
                "output_dir": "_site",
                "head_html": "@ext/head-snippet.html",
                "body_end_html": '<div id="inline-body-end">bye</div>',
                "extra_css": ["ext/theme-extra.css"],
                "extra_js": ["ext/widget.js"],
            }
        ),
        encoding="utf-8",
    )

    cfg = load_config(cfg_path)
    run_pipeline(cfg, write=True)

    out = root / "_site"
    assert (out / "assets/extra/ext/theme-extra.css").is_file()
    assert (out / "assets/extra/ext/widget.js").is_file()

    idx_html = (out / "index.html").read_text(encoding="utf-8")
    sub_html = (out / "sub/guide.html").read_text(encoding="utf-8")

    # extra_css links AFTER custom.css; head_html inside <head>
    pos_custom = idx_html.index('href="./custom.css"')
    pos_extra_css = idx_html.index('href="./assets/extra/ext/theme-extra.css"')
    pos_head_ext = idx_html.index('<meta name="custom-ext" content="from-file">')
    pos_head_close = idx_html.index("</head>")
    assert pos_custom < pos_extra_css < pos_head_ext < pos_head_close

    # extra_js classic defer script + body_end_html right before </body>
    pos_app_js = idx_html.index('src="./assets/app.js"')
    pos_extra_js = idx_html.index('<script defer src="./assets/extra/ext/widget.js"></script>')
    pos_body_end = idx_html.index('<div id="inline-body-end">bye</div>')
    pos_body_close = idx_html.index("</body>")
    assert pos_app_js < pos_extra_js < pos_body_end < pos_body_close
    assert 'type="module"' not in idx_html

    # Relative prefix on nested page uses ../
    assert 'href="../assets/extra/ext/theme-extra.css"' in sub_html
    assert 'src="../assets/extra/ext/widget.js"' in sub_html


def test_missing_extension_files_and_remote_url_rejection(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("# Home\n", encoding="utf-8")

    # Missing @file in head_html
    cfg_missing_head = tmp_path / "head_missing.json"
    cfg_missing_head.write_text(
        json.dumps({"docs_dir": "docs", "head_html": "@missing.html"}), encoding="utf-8"
    )
    with pytest.raises(ConfigError, match="head_html"):
        run_pipeline(load_config(cfg_missing_head), write=False)

    # Missing local extra_css
    cfg_missing_css = tmp_path / "css_missing.json"
    cfg_missing_css.write_text(
        json.dumps({"docs_dir": "docs", "extra_css": ["nope.css"]}), encoding="utf-8"
    )
    with pytest.raises(ConfigError, match="extra_css"):
        run_pipeline(load_config(cfg_missing_css), write=False)

    # Remote URL rejected by default
    cfg_remote_blocked = tmp_path / "remote_blocked.json"
    cfg_remote_blocked.write_text(
        json.dumps({"docs_dir": "docs", "extra_js": ["https://cdn.example/a.js"]}),
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="extension_allow_remote"):
        load_config(cfg_remote_blocked)

    # Remote URL allowed when extension_allow_remote=true, with explicit warning
    cfg_remote_ok = tmp_path / "remote_ok.json"
    cfg_remote_ok.write_text(
        json.dumps(
            {
                "docs_dir": "docs",
                "extra_css": ["https://cdn.example/a.css"],
                "extension_allow_remote": True,
            }
        ),
        encoding="utf-8",
    )
    res = run_pipeline(load_config(cfg_remote_ok), write=True)
    warns = [d for d in res.site.diagnostics if d.level == "warning"]
    assert any("offline principle" in w.message.lower() for w in warns)
    assert 'href="https://cdn.example/a.css"' in (tmp_path / "_site/index.html").read_text(
        encoding="utf-8"
    )


def test_templates_dir_override_validation_and_cache_invalidation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "proj"
    docs = root / "docs"
    tpls = root / "templates"
    (tpls / "partials").mkdir(parents=True)
    docs.mkdir(parents=True)
    (docs / "index.md").write_text("# Home\n\nHello.\n", encoding="utf-8")

    # Override partials/footer.html + partials/header.html
    (tpls / "partials" / "footer.html").write_text(
        '  <footer class="site-footer"><p>Custom Footer v1</p></footer>\n',
        encoding="utf-8",
    )
    (tpls / "partials" / "header.html").write_text(
        '  <header class="site-header"><a href="{{ root }}index.html">{{ site_title }}</a>'
        "</header>\n",
        encoding="utf-8",
    )
    ext_css = root / "brand.css"
    ext_css.write_text(".brand { color: blue; }\n", encoding="utf-8")
    head_file = root / "head.html"
    head_file.write_text('<meta name="v" content="1">\n', encoding="utf-8")

    cfg_file = root / "md2site.config.json"
    cfg_file.write_text(
        json.dumps(
            {
                "docs_dir": "docs",
                "output_dir": "_site",
                "templates_dir": "templates",
                "extra_css": ["brand.css"],
                "head_html": "@head.html",
            }
        ),
        encoding="utf-8",
    )

    cfg = load_config(cfg_file)
    r1 = run_pipeline(cfg, write=True)
    assert r1.cache_reused_count == 0
    html1 = (root / "_site/index.html").read_text(encoding="utf-8")
    assert "Custom Footer v1" in html1
    assert '<meta name="v" content="1">' in html1

    # Warm no-op build reuses cache
    r2 = run_pipeline(load_config(cfg_file), write=True)
    assert r2.cache_reused_count >= 1

    # Editing templates_dir override invalidates warm cache
    (tpls / "partials" / "footer.html").write_text(
        '  <footer class="site-footer"><p>Custom Footer v2</p></footer>\n',
        encoding="utf-8",
    )
    r3 = run_pipeline(load_config(cfg_file), write=True)
    assert r3.cache_reused_count == 0
    assert "Custom Footer v2" in (root / "_site/index.html").read_text(encoding="utf-8")

    # Editing @head.html invalidates warm cache
    head_file.write_text('<meta name="v" content="2">\n', encoding="utf-8")
    r4 = run_pipeline(load_config(cfg_file), write=True)
    assert r4.cache_reused_count == 0
    assert '<meta name="v" content="2">' in (root / "_site/index.html").read_text(encoding="utf-8")

    # Invalid page.html missing required 'content' block -> md2site check reports error naming block
    (tpls / "page.html").write_text("{% extends 'base.html' %}\n", encoding="utf-8")
    rc = main(["check", str(root / "docs"), "--config", str(cfg_file), "--json"])
    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    errs = [d for d in payload["diagnostics"] if d["level"] == "error"]
    assert len(errs) == 1
    assert "content" in errs[0]["message"]

    # StrictUndefined fails clearly when a custom template references an unknown var
    (tpls / "page.html").write_text(
        '{% extends "base.html" %}\n{% block content %}{{ no_such_var }}{% endblock %}\n',
        encoding="utf-8",
    )
    from jinja2 import UndefinedError

    with pytest.raises(UndefinedError):
        run_pipeline(load_config(cfg_file), write=True)
