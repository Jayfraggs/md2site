"""Tests for token collection, WCAG contrast engine, ::: design-system, exports, and CLI."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from md2site.build import run_pipeline
from md2site.cli import main
from md2site.config import Config, DesignSystemConfig, ThemeConfig, ThemePaletteConfig
from md2site.contrast import (
    contrast_ratio,
    lint_theme_contrast,
    suggest_passing_color,
)
from md2site.diagnostics import MD2S028, MD2S030
from md2site.tokens import (
    MAX_CSS_SCAN_BYTES,
    classify_token,
    collect_tokens,
    export_tokens_css,
    export_tokens_dtcg_json,
    parse_color,
    scan_css_tokens,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("#000", (0, 0, 0, 1.0)),
        ("#fff", (255, 255, 255, 1.0)),
        ("#0e7490", (14, 116, 144, 1.0)),
        ("#00000080", (0, 0, 0, 128 / 255.0)),
        ("rgb(14, 116, 144)", (14, 116, 144, 1.0)),
        ("rgba(255, 0, 0, 0.5)", (255, 0, 0, 0.5)),
        ("hsl(0, 100%, 50%)", (255, 0, 0, 1.0)),
        ("rebeccapurple", (102, 51, 153, 1.0)),
        ("transparent", (0, 0, 0, 0.0)),
        ("color-mix(in srgb, red 50%, blue)", None),
        ("not-a-color", None),
    ],
)
def test_parse_color(raw: str, expected: tuple[int, int, int, float] | None) -> None:
    got = parse_color(raw)
    if expected is None:
        assert got is None
    else:
        assert got is not None
        assert got[:3] == expected[:3]
        assert abs(got[3] - expected[3]) < 1e-3


def test_contrast_known_values_and_suggestions() -> None:
    assert abs((contrast_ratio("#000000", "#ffffff") or 0) - 21.0) < 0.01
    assert abs((contrast_ratio("#777777", "#ffffff") or 0) - 4.48) < 0.05
    assert abs((contrast_ratio("#767676", "#ffffff") or 0) - 4.54) < 0.05
    # Symmetry
    r1 = contrast_ratio("#0e7490", "#f8fafc")
    r2 = contrast_ratio("#f8fafc", "#0e7490")
    assert r1 is not None and r2 is not None and abs(r1 - r2) < 1e-9

    # Translucent foreground compositing
    r_alpha = contrast_ratio("rgba(0, 0, 0, 0.5)", "#ffffff")
    assert r_alpha is not None and 3.5 < r_alpha < 5.0

    # Suggestion reaches required ratio
    sug = suggest_passing_color("#cccccc", "#ffffff", 4.5)
    assert sug is not None
    assert (contrast_ratio(sug, "#ffffff") or 0) >= 4.5


def test_default_theme_passes_contrast_lint(tmp_path: Path) -> None:
    cfg = Config(docs_dir=tmp_path, output_dir=tmp_path / "_site", repo_root=tmp_path)
    t0 = time.perf_counter()
    bundle = collect_tokens(cfg)
    diags = lint_theme_contrast(bundle, cfg)
    elapsed_ms = (time.perf_counter() - t0) * 1000
    assert elapsed_ms < 250.0
    assert diags == [], f"Default theme had contrast failures: {diags}"


def test_bad_contrast_emits_md2s028_with_suggestion(tmp_path: Path) -> None:
    cfg = Config(
        docs_dir=tmp_path,
        output_dir=tmp_path / "_site",
        repo_root=tmp_path,
        theme=ThemeConfig(
            light=ThemePaletteConfig(
                bg_primary="#ffffff",
                bg_sidebar="#f6f8fa",
                text_primary="#cccccc",
            )
        ),
        design_system=DesignSystemConfig(contrast_policy="warn"),
    )
    bundle = collect_tokens(cfg)
    diags = lint_theme_contrast(bundle, cfg)
    assert any(d.code == MD2S028 and d.level == "warning" and d.suggestion for d in diags)


def test_css_scanner_rules_var_cycles_and_cap() -> None:
    css = (
        "\ufeff/* top comment */\r\n"
        ':root, [data-theme="light"] {\r\n'
        "  --a: #112233 !important;\r\n"
        "  --b: var(--a);\r\n"
        "  --dup: #111111;\r\n"
        "  --dup: #222222;\r\n"
        "  --cycle: var(--cycle);\r\n"
        "  --bad: color-mix(in srgb, red 50%, blue);\r\n"
        "}\r\n"
        '[data-theme="dark"] { --a: #ddeeff; }\r\n'
        ".ignored { --nope: #000000; }\r\n"
    )
    light, dark, lo, do, diags = scan_css_tokens(css, source="custom.css")
    assert light["--a"] == "#112233"
    assert light["--dup"] == "#222222"
    assert "--nope" not in light
    assert dark["--a"] == "#ddeeff"
    assert lo["--a"].source == "custom.css" and lo["--a"].line == 3
    assert do["--a"].source == "custom.css"
    assert diags == []

    # 5 MB+ cap emits MD2S030 info and stays bounded
    huge_css = ":root { --x: #123456; }\n" + ("/* " + ("a" * 1000) + " */\n") * (
        (MAX_CSS_SCAN_BYTES // 1000) + 10
    )
    _, _, _, _, cap_diags = scan_css_tokens(huge_css, source="huge.css")
    assert any(d.code == MD2S030 for d in cap_diags)


def test_design_system_zero_cost_exports_and_cli(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("# Home\n\nPlain page.\n", encoding="utf-8")
    out_plain = tmp_path / "_site_plain"
    res = run_pipeline(Config(docs_dir=docs, output_dir=out_plain, repo_root=tmp_path))
    assert res.diagnostics == []
    assert not (out_plain / "assets" / "design-tokens.json").exists()
    assert not (out_plain / "assets" / "design-tokens.css").exists()

    # With design-system page, both token files are emitted and match CLI output.
    (docs / "design.md").write_text("# Design\n\n::: design-system all\n:::\n", encoding="utf-8")
    out_ds = tmp_path / "_site_ds"
    res_ds = run_pipeline(Config(docs_dir=docs, output_dir=out_ds, repo_root=tmp_path))
    assert res_ds.diagnostics == []
    json_bytes = (out_ds / "assets" / "design-tokens.json").read_text(encoding="utf-8")
    css_bytes = (out_ds / "assets" / "design-tokens.css").read_text(encoding="utf-8")

    # DTCG shape check
    parsed = json.loads(json_bytes)
    assert "color" in parsed and "font" in parsed and "dimension" in parsed
    accent_tok = parsed["color"]["accent"]
    assert accent_tok["$type"] == "color"
    assert "$value" in accent_tok
    assert accent_tok["$extensions"]["md2site"]["css"] == "--accent"

    # CLI parity
    assert main(["tokens", str(docs), "--format", "json"]) == 0
    assert capsys.readouterr().out == json_bytes
    assert main(["tokens", str(docs), "--format", "css"]) == 0
    assert capsys.readouterr().out == css_bytes
    assert main(["tokens", str(docs), "--format", "md"]) == 0
    md_out = capsys.readouterr().out
    assert "| `--accent` |" in md_out

    # --out file
    out_file = tmp_path / "exported.json"
    assert main(["tokens", str(docs), "--format", "json", "--out", str(out_file)]) == 0
    assert out_file.read_text(encoding="utf-8") == json_bytes


def test_classify_token_and_dtcg_determinism(tmp_path: Path) -> None:
    assert classify_token("--accent", "#7c3aed") == "color"
    assert classify_token("--font-sans", "system-ui, sans-serif") == "fontFamily"
    assert classify_token("--sidebar-width", "280px") == "dimension"

    cfg = Config(docs_dir=tmp_path, output_dir=tmp_path / "_site", repo_root=tmp_path)
    b1 = collect_tokens(cfg)
    b2 = collect_tokens(cfg)
    assert export_tokens_dtcg_json(b1) == export_tokens_dtcg_json(b2)
    assert export_tokens_css(b1) == export_tokens_css(b2)
