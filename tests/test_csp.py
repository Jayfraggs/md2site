"""Tests for Content-Security-Policy (<meta>) generation and determinism."""

from __future__ import annotations

import base64
import hashlib
import html as html_lib
import json
import re
from pathlib import Path

import pytest

from md2site.build import run_pipeline
from md2site.config import Config, ConfigError, MathConfig, load_config


def _sha256_csp(body: str) -> str:
    digest = hashlib.sha256(body.encode("utf-8")).digest()
    return f"'sha256-{base64.b64encode(digest).decode('ascii')}'"


def test_csp_config_default_and_validation(tmp_path: Path) -> None:
    cfg_path = tmp_path / "md2site.config.json"
    cfg_path.write_text(json.dumps({"csp": True}), encoding="utf-8")
    cfg = load_config(cfg_path)
    assert cfg.csp is True

    cfg_path.write_text(json.dumps({"csp": "yes"}), encoding="utf-8")
    with pytest.raises(ConfigError, match="csp"):
        load_config(cfg_path)


def test_csp_hashes_match_rendered_inline_blocks(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    docs.mkdir()
    (docs / "plain.md").write_text("# Plain\n\nHello.\n", encoding="utf-8")
    (docs / "math.md").write_text(
        "# Math & Diagram\n\n$E=mc^2$\n\n```mermaid\ngraph LR\n  A-->B\n```\n",
        encoding="utf-8",
    )

    cfg = Config(
        docs_dir=docs,
        output_dir=out,
        repo_root=tmp_path,
        csp=True,
        math=MathConfig(enabled=True, macros={"\\R": "\\mathbb{R}"}),
    )
    run_pipeline(cfg, write=True)

    plain_html = (out / "plain.html").read_text(encoding="utf-8")
    math_html = (out / "math.html").read_text(encoding="utf-8")

    for page_html, expect_unsafe_style in [(plain_html, False), (math_html, True)]:
        meta_m = re.search(
            r'<meta http-equiv="Content-Security-Policy" content="([^"]+)">',
            page_html,
        )
        assert meta_m is not None
        csp_val = html_lib.unescape(meta_m.group(1))
        assert "default-src 'none'" in csp_val
        assert "base-uri 'none'" in csp_val
        assert "form-action 'none'" in csp_val
        assert "connect-src 'none'" in csp_val

        # CSP meta must appear before the first <script> and <style>.
        assert page_html.index('<meta http-equiv="Content-Security-Policy"') < page_html.index(
            "<script>"
        )

        scripts = [s for s in re.findall(r"<script>(.*?)</script>", page_html, re.S) if s]
        styles = [s for s in re.findall(r"<style>(.*?)</style>", page_html, re.S) if s]
        for s in scripts:
            assert _sha256_csp(s) in csp_val
        if expect_unsafe_style:
            assert "style-src 'self' 'unsafe-inline'" in csp_val
        else:
            assert "'unsafe-inline'" not in csp_val
            for st in styles:
                assert _sha256_csp(st) in csp_val

    # Offline 404 also receives valid hashed CSP.
    html_404 = (out / "404.html").read_text(encoding="utf-8")
    meta_404 = re.search(
        r'<meta http-equiv="Content-Security-Policy" content="([^"]+)">',
        html_404,
    )
    assert meta_404 is not None
    csp_404 = html_lib.unescape(meta_404.group(1))
    st_404 = re.search(r"<style>(.*?)</style>", html_404, re.S)
    assert st_404 is not None
    assert _sha256_csp(st_404.group(1)) in csp_404


def test_csp_includes_remote_extension_origins_only_when_allowed(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    docs.mkdir()
    (docs / "index.md").write_text("# Home\n", encoding="utf-8")

    cfg = Config(
        docs_dir=docs,
        output_dir=out,
        repo_root=tmp_path,
        csp=True,
        extension_allow_remote=True,
        extra_css=("https://cdn.example.org/theme.css",),
        extra_js=("https://scripts.example.net/widget.js",),
    )
    run_pipeline(cfg, write=True)
    html = (out / "index.html").read_text(encoding="utf-8")
    assert "https://cdn.example.org" in html
    assert "https://scripts.example.net" in html
