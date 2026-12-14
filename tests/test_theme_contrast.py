"""WCAG 2.1 AA contrast verification for default light and dark CSS theme tokens."""

from __future__ import annotations

import re
from pathlib import Path

from md2site.config import ThemeConfig

_CSS_PATH = (
    Path(__file__).resolve().parent.parent / "src" / "md2site" / "static" / "css" / "md2site.css"
)
_HEX_RE = re.compile(r"#[0-9a-fA-F]{6}\b")
_VAR_RE = re.compile(r"^\s*(--[a-z0-9-]+)\s*:\s*([^;]+);", re.MULTILINE)


def _srgb_to_linear(channel: int) -> float:
    c = channel / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _relative_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return 0.2126 * _srgb_to_linear(r) + 0.7152 * _srgb_to_linear(g) + 0.0722 * _srgb_to_linear(b)


def contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    """Compute WCAG 2.1 relative contrast ratio between two ``#rrggbb`` hex colors."""
    l1 = _relative_luminance(fg_hex)
    l2 = _relative_luminance(bg_hex)
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def _mix_srgb(fg_hex: str, pct: float, bg_hex: str) -> str:
    h1, h2 = fg_hex.lstrip("#"), bg_hex.lstrip("#")
    r1, g1, b1 = int(h1[0:2], 16), int(h1[2:4], 16), int(h1[4:6], 16)
    r2, g2, b2 = int(h2[0:2], 16), int(h2[2:4], 16), int(h2[4:6], 16)
    a = pct / 100.0
    r = round(r1 * a + r2 * (1.0 - a))
    g = round(g1 * a + g2 * (1.0 - a))
    b = round(b1 * a + b2 * (1.0 - a))
    return f"#{r:02x}{g:02x}{b:02x}"


def _extract_block(css: str, selector: str) -> str:
    idx = css.find(selector)
    assert idx != -1, f"Selector {selector!r} not found in md2site.css"
    open_brace = css.find("{", idx)
    close_brace = css.find("}", open_brace)
    assert open_brace != -1 and close_brace != -1
    return css[open_brace + 1 : close_brace]


def _parse_hex_tokens(
    block: str,
) -> tuple[dict[str, str], dict[str, tuple[str, float, str | None]]]:
    hex_tokens: dict[str, str] = {}
    mix_tokens: dict[str, tuple[str, float, str | None]] = {}
    for var_name, raw_val in _VAR_RE.findall(block):
        hex_match = _HEX_RE.search(raw_val)
        if hex_match and "color-mix" not in raw_val:
            hex_tokens[var_name] = hex_match.group(0).lower()
        elif "color-mix" in raw_val:
            m = re.search(
                r"color-mix\(in srgb,\s*var\((--[a-z0-9-]+)\)\s*(\d+(?:\.\d+)?)%,"
                r"\s*(?:transparent|var\((--[a-z0-9-]+)\))\)",
                raw_val,
            )
            if m:
                mix_tokens[var_name] = (m.group(1), float(m.group(2)), m.group(3))
    return hex_tokens, mix_tokens


def _resolve_color(
    name: str,
    palette: dict[str, str],
    mix_map: dict[str, tuple[str, float, str | None]],
    surface_hex: str,
) -> str:
    if name in mix_map:
        fg_var, pct, bg_var = mix_map[name]
        base_bg = palette[bg_var] if bg_var else surface_hex
        return _mix_srgb(palette[fg_var], pct, base_bg)
    return palette[name]


def test_default_palettes_meet_wcag_aa_contrast() -> None:
    css = _CSS_PATH.read_text(encoding="utf-8")
    cfg = ThemeConfig()

    root_hex, root_mix = _parse_hex_tokens(_extract_block(css, ":root"))
    dark_hex, dark_mix = _parse_hex_tokens(_extract_block(css, '[data-theme="dark"]'))

    light_base = {
        **root_hex,
        "--bg-primary": cfg.light.bg_primary.lower(),
        "--bg-sidebar": cfg.light.bg_sidebar.lower(),
        "--text-primary": cfg.light.text_primary.lower(),
        "--accent": cfg.accent_color.lower(),
    }
    dark_base = {
        **root_hex,
        **dark_hex,
        "--bg-primary": cfg.dark.bg_primary.lower(),
        "--bg-sidebar": cfg.dark.bg_sidebar.lower(),
        "--text-primary": cfg.dark.text_primary.lower(),
        "--accent": cfg.accent_color_dark.lower(),
    }

    for mode_name, pal, mix_map in (
        ("light", light_base, root_mix),
        ("dark", dark_base, dark_mix),
    ):
        surfaces = {
            "bg-primary": pal["--bg-primary"],
            "bg-sidebar": pal["--bg-sidebar"],
            "bg-code": _resolve_color("--bg-code", pal, {}, pal["--bg-primary"]),
            "bg-code-mix": _resolve_color("--bg-code", pal, mix_map, pal["--bg-primary"]),
        }

        # Body & muted text on primary, sidebar, and code surfaces
        for surf_name, surf_hex in surfaces.items():
            r_prim = contrast_ratio(pal["--text-primary"], surf_hex)
            assert r_prim >= 4.5, f"{mode_name} --text-primary vs {surf_name}: {r_prim:.2f}"

            r_muted_fb = contrast_ratio(pal["--text-muted"], surf_hex)
            assert r_muted_fb >= 4.5, (
                f"{mode_name} --text-muted fallback vs {surf_name}: {r_muted_fb:.2f}"
            )
            muted_mix = _resolve_color("--text-muted", pal, mix_map, surf_hex)
            r_muted_mix = contrast_ratio(muted_mix, surf_hex)
            assert r_muted_mix >= 4.5, (
                f"{mode_name} --text-muted mix vs {surf_name}: {r_muted_mix:.2f}"
            )

            r_accent = contrast_ratio(pal["--accent"], surf_hex)
            assert r_accent >= 4.5, f"{mode_name} --accent vs {surf_name}: {r_accent:.2f}"

        # Accent on hover background (e.g. search highlight marks, active nav links)
        hover_bg = _resolve_color("--bg-hover", pal, mix_map, pal["--bg-primary"])
        assert contrast_ratio(pal["--accent"], hover_bg) >= 4.5

        # Callout titles render over --bg-sidebar (also verify --bg-primary)
        for kind in ("note", "tip", "important", "warning", "caution"):
            tok = f"--callout-{kind}"
            for surf_name in ("bg-sidebar", "bg-primary"):
                r_callout = contrast_ratio(pal[tok], surfaces[surf_name])
                assert r_callout >= 4.5, f"{mode_name} {tok} vs {surf_name}: {r_callout:.2f}"

        # Broken link diagnostic color
        r_broken = contrast_ratio(pal["--broken-color"], pal["--bg-primary"])
        assert r_broken >= 4.5, f"{mode_name} --broken-color vs bg-primary: {r_broken:.2f}"

        # Badge variants: fg vs bg >= 4.5, border vs bg-primary >= 3.0
        for variant in ("neutral", "info", "success", "warning", "danger", "accent"):
            fg = pal[f"--badge-{variant}-fg"]
            bg = pal[f"--badge-{variant}-bg"]
            bd = pal[f"--badge-{variant}-border"]
            r_fg = contrast_ratio(fg, bg)
            assert r_fg >= 4.5, f"{mode_name} badge-{variant} fg/bg: {r_fg:.2f}"
            r_bd = contrast_ratio(bd, pal["--bg-primary"])
            assert r_bd >= 3.0, f"{mode_name} badge-{variant} border/bg-primary: {r_bd:.2f}"

        # TL;DR box: text vs tldr-bg >= 4.5, tldr-border vs bg-primary >= 3.0
        r_tldr_fg = contrast_ratio(pal["--text-primary"], pal["--tldr-bg"])
        assert r_tldr_fg >= 4.5, f"{mode_name} --text-primary vs --tldr-bg: {r_tldr_fg:.2f}"
        r_tldr_bd = contrast_ratio(pal["--tldr-border"], pal["--bg-primary"])
        assert r_tldr_bd >= 3.0, f"{mode_name} --tldr-border vs --bg-primary: {r_tldr_bd:.2f}"

        # Chart palette: >= 3.0 against both --bg-primary and --surface-raised
        for idx in range(1, 9):
            c_hex = pal[f"--chart-{idx}"]
            for surf_name, surf_hex in (
                ("bg-primary", pal["--bg-primary"]),
                ("surface-raised", pal["--surface-raised"]),
            ):
                r_ch = contrast_ratio(c_hex, surf_hex)
                assert r_ch >= 3.0, f"{mode_name} --chart-{idx} vs {surf_name}: {r_ch:.2f}"

    # Skip link foregrounds on accent button backgrounds
    skip_block = _extract_block(css, ".skip-link")
    skip_m = re.search(r"(?:^|\s)color\s*:\s*(#[0-9a-fA-F]{6})", skip_block)
    assert skip_m is not None
    assert contrast_ratio(skip_m.group(1), light_base["--accent"]) >= 4.5

    dark_skip_block = _extract_block(css, '[data-theme="dark"] .skip-link')
    dark_skip_m = re.search(r"color\s*:\s*(#[0-9a-fA-F]{6})", dark_skip_block)
    assert dark_skip_m is not None
    assert contrast_ratio(dark_skip_m.group(1), dark_base["--accent"]) >= 4.5
