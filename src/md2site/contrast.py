"""WCAG 2.x contrast ratio engine, lightness-search suggestions, and MD2S028 theme linter."""

from __future__ import annotations

import colorsys
from dataclasses import dataclass

from md2site.config import Config
from md2site.diagnostics import MD2S028
from md2site.model import Diagnostic
from md2site.tokens import TokenBundle, parse_color


@dataclass(frozen=True)
class ContrastPair:
    """A foreground/background token pair and its required WCAG ratio."""

    name: str
    fg_token: str
    bg_token: str
    min_ratio: float


@dataclass(frozen=True)
class ContrastResult:
    """Evaluated contrast check for a pair in a single theme mode."""

    pair: ContrastPair
    mode: str
    fg_value: str
    bg_value: str
    ratio: float
    passed: bool
    suggestion: str | None = None


DEFAULT_CONTRAST_PAIRS: tuple[ContrastPair, ...] = (
    ContrastPair("text-primary/bg-primary", "--text-primary", "--bg-primary", 4.5),
    ContrastPair("text-muted/bg-primary", "--text-muted", "--bg-primary", 4.5),
    ContrastPair("text-primary/bg-sidebar", "--text-primary", "--bg-sidebar", 4.5),
    ContrastPair("accent/bg-primary", "--accent", "--bg-primary", 4.5),
    ContrastPair("accent/bg-sidebar", "--accent", "--bg-sidebar", 4.5),
    ContrastPair("code-text/bg-code", "--text-primary", "--bg-code", 4.5),
    ContrastPair("badge-neutral", "--badge-neutral-fg", "--badge-neutral-bg", 4.5),
    ContrastPair("badge-info", "--badge-info-fg", "--badge-info-bg", 4.5),
    ContrastPair("badge-success", "--badge-success-fg", "--badge-success-bg", 4.5),
    ContrastPair("badge-warning", "--badge-warning-fg", "--badge-warning-bg", 4.5),
    ContrastPair("badge-danger", "--badge-danger-fg", "--badge-danger-bg", 4.5),
    ContrastPair("badge-accent", "--badge-accent-fg", "--badge-accent-bg", 4.5),
    ContrastPair("callout-note", "--callout-note", "--bg-primary", 3.0),
    ContrastPair("callout-tip", "--callout-tip", "--bg-primary", 3.0),
    ContrastPair("callout-important", "--callout-important", "--bg-primary", 3.0),
    ContrastPair("callout-warning", "--callout-warning", "--bg-primary", 3.0),
    ContrastPair("callout-caution", "--callout-caution", "--bg-primary", 3.0),
    ContrastPair("tldr-text/tldr-bg", "--text-primary", "--tldr-bg", 4.5),
    ContrastPair("chart-1/bg-primary", "--chart-1", "--bg-primary", 3.0),
    ContrastPair("chart-2/bg-primary", "--chart-2", "--bg-primary", 3.0),
    ContrastPair("chart-3/bg-primary", "--chart-3", "--bg-primary", 3.0),
    ContrastPair("chart-4/bg-primary", "--chart-4", "--bg-primary", 3.0),
    ContrastPair("chart-5/bg-primary", "--chart-5", "--bg-primary", 3.0),
    ContrastPair("chart-6/bg-primary", "--chart-6", "--bg-primary", 3.0),
    ContrastPair("chart-7/bg-primary", "--chart-7", "--bg-primary", 3.0),
    ContrastPair("chart-8/bg-primary", "--chart-8", "--bg-primary", 3.0),
)


def _srgb_channel_to_linear(c: int) -> float:
    s = c / 255.0
    return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4


def relative_luminance(rgb: tuple[int, int, int]) -> float:
    """Compute WCAG 2.x relative luminance for an opaque ``(r, g, b)`` triple."""
    r, g, b = rgb
    return (
        0.2126 * _srgb_channel_to_linear(r)
        + 0.7152 * _srgb_channel_to_linear(g)
        + 0.0722 * _srgb_channel_to_linear(b)
    )


def alpha_composite(
    fg: tuple[int, int, int, float],
    bg: tuple[int, int, int],
) -> tuple[int, int, int]:
    """Composite translucent ``fg`` ``(r, g, b, a)`` over opaque ``bg`` ``(r, g, b)``."""
    fr, fg_c, fb, a = fg
    br, bg_c, bb = bg
    return (
        round(fr * a + br * (1.0 - a)),
        round(fg_c * a + bg_c * (1.0 - a)),
        round(fb * a + bb * (1.0 - a)),
    )


def contrast_ratio_rgba(
    fg: tuple[int, int, int, float],
    bg: tuple[int, int, int, float],
) -> float:
    """Return WCAG contrast ratio (>= 1.0) compositing against white if ``bg`` is translucent."""
    bg_opaque = alpha_composite(bg, (255, 255, 255)) if bg[3] < 1.0 else bg[:3]
    fg_opaque = alpha_composite(fg, bg_opaque) if fg[3] < 1.0 else fg[:3]
    l1 = relative_luminance(fg_opaque)
    l2 = relative_luminance(bg_opaque)
    hi, lo = (l1, l2) if l1 >= l2 else (l2, l1)
    return (hi + 0.05) / (lo + 0.05)


def contrast_ratio(fg_css: str, bg_css: str) -> float | None:
    """Parse two CSS colour strings and return their WCAG contrast ratio, or ``None``."""
    fg = parse_color(fg_css)
    bg = parse_color(bg_css)
    if fg is None or bg is None:
        return None
    return contrast_ratio_rgba(fg, bg)


def suggest_passing_color(
    fg_css: str,
    bg_css: str,
    min_ratio: float,
) -> str | None:
    """Search HSL lightness preserving hue/saturation to find the nearest passing ``#rrggbb``."""
    fg = parse_color(fg_css)
    bg = parse_color(bg_css)
    if fg is None or bg is None:
        return None
    bg_opaque = alpha_composite(bg, (255, 255, 255)) if bg[3] < 1.0 else bg[:3]
    fg_opaque = alpha_composite(fg, bg_opaque) if fg[3] < 1.0 else fg[:3]
    if contrast_ratio_rgba((*fg_opaque, 1.0), (*bg_opaque, 1.0)) >= min_ratio:
        return f"#{fg_opaque[0]:02x}{fg_opaque[1]:02x}{fg_opaque[2]:02x}"

    h, l_orig, s = colorsys.rgb_to_hls(
        fg_opaque[0] / 255.0, fg_opaque[1] / 255.0, fg_opaque[2] / 255.0
    )

    def _at_l(l_val: float) -> tuple[int, int, int]:
        r, g, b = colorsys.hls_to_rgb(h, max(0.0, min(1.0, l_val)), s)
        return (round(r * 255), round(g * 255), round(b * 255))

    candidates: list[tuple[float, str]] = []
    # Search darker and lighter directions in fine 1/200 steps.
    for direction in (-1, 1):
        steps = 200
        for step in range(1, steps + 1):
            l_cand = l_orig + direction * (step / steps)
            if l_cand < 0.0 or l_cand > 1.0:
                break
            rgb = _at_l(l_cand)
            if contrast_ratio_rgba((*rgb, 1.0), (*bg_opaque, 1.0)) >= min_ratio:
                hex_c = f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"
                candidates.append((abs(l_cand - l_orig), hex_c))
                break

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    return candidates[0][1]


def evaluate_contrast(bundle: TokenBundle, config: Config) -> list[ContrastResult]:
    """Evaluate default + ``design_system.pairs`` contrast ratios across light and dark modes."""
    pairs = list(DEFAULT_CONTRAST_PAIRS)
    for fg_tok, bg_tok, min_r in config.design_system.pairs:
        pairs.append(ContrastPair(f"{fg_tok}/{bg_tok}", fg_tok, bg_tok, min_r))

    results: list[ContrastResult] = []
    for mode, tok_map in (("light", bundle.light), ("dark", bundle.dark)):
        for pair in pairs:
            fg_val = tok_map.get(pair.fg_token)
            bg_val = tok_map.get(pair.bg_token)
            if not fg_val or not bg_val:
                continue
            ratio = contrast_ratio(fg_val, bg_val)
            if ratio is None:
                continue
            passed = ratio >= pair.min_ratio
            sug = None if passed else suggest_passing_color(fg_val, bg_val, pair.min_ratio)
            results.append(
                ContrastResult(
                    pair=pair,
                    mode=mode,
                    fg_value=fg_val,
                    bg_value=bg_val,
                    ratio=ratio,
                    passed=passed,
                    suggestion=sug,
                )
            )
    return results


def lint_theme_contrast(bundle: TokenBundle, config: Config) -> list[Diagnostic]:
    """Return ``MD2S028`` diagnostics for failing contrast pairs per ``contrast_policy``."""
    policy = config.design_system.contrast_policy
    if policy == "off":
        return []
    level = "warning" if policy == "warn" else "info"
    diags: list[Diagnostic] = []
    for res in evaluate_contrast(bundle, config):
        if res.passed:
            continue
        origins = bundle.light_origins if res.mode == "light" else bundle.dark_origins
        orig = origins.get(res.pair.fg_token)
        src_file = orig.source if orig is not None else "md2site.config.json"
        src_line = orig.line if orig is not None else None
        sug_note = (
            f" Try {res.suggestion}."
            if res.suggestion
            else " Make the background lighter or darker."
        )
        diags.append(
            Diagnostic(
                level=level,
                code=MD2S028,
                file=src_file,
                line=src_line,
                message=(
                    f"Low contrast for {res.pair.name} in {res.mode} mode: "
                    f"{res.ratio:.2f}:1 < {res.pair.min_ratio:.1f}:1 "
                    f"({res.fg_value} on {res.bg_value}).{sug_note}"
                ),
                target=res.pair.fg_token,
                suggestion=res.suggestion,
            )
        )
    return diags
