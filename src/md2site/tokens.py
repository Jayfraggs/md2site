"""Effective theme token collector, CSS declaration scanner, var() resolver, and exporter."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from md2site.config import Config
from md2site.diagnostics import MD2S030
from md2site.model import Diagnostic

MAX_CSS_SCAN_BYTES = 5 * 1024 * 1024

_COLOR_FUNC_RE = re.compile(r"^(rgba?|hsla?)\(([^()]*)\)$", re.IGNORECASE)
_HEX_RE = re.compile(r"^#([0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_VAR_CALL_RE = re.compile(r"var\(\s*(--[A-Za-z0-9_-]+)\s*(?:,\s*([^)]*))?\)")
_DIMENSION_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:px|rem|em|%|vh|vw|ch|ex|pt|s|ms)$")
_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_RULE_RE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_DECL_RE = re.compile(r"(--[A-Za-z0-9_-]+)\s*:\s*([^;]+)")

_UNRESOLVED_FUNCS = ("color-mix(", "calc(", "light-dark(")

# Full subset of common CSS named colours (lowercase -> #rrggbb).
_NAMED_COLORS: dict[str, str] = {
    "black": "#000000",
    "white": "#ffffff",
    "red": "#ff0000",
    "green": "#008000",
    "blue": "#0000ff",
    "yellow": "#ffff00",
    "cyan": "#00ffff",
    "magenta": "#ff00ff",
    "gray": "#808080",
    "grey": "#808080",
    "silver": "#c0c0c0",
    "maroon": "#800000",
    "olive": "#808000",
    "purple": "#800080",
    "teal": "#008080",
    "navy": "#000080",
    "orange": "#ffa500",
    "aqua": "#00ffff",
    "fuchsia": "#ff00ff",
    "lime": "#00ff00",
    "aliceblue": "#f0f8ff",
    "antiquewhite": "#faebd7",
    "aquamarine": "#7fffd4",
    "azure": "#f0ffff",
    "beige": "#f5f5dc",
    "bisque": "#ffe4c4",
    "blanchedalmond": "#ffebcd",
    "blueviolet": "#8a2be2",
    "brown": "#a52a2a",
    "burlywood": "#deb887",
    "cadetblue": "#5f9ea0",
    "chartreuse": "#7fff00",
    "chocolate": "#d2691e",
    "coral": "#ff7f50",
    "cornflowerblue": "#6495ed",
    "cornsilk": "#fff8dc",
    "crimson": "#dc143c",
    "darkblue": "#00008b",
    "darkcyan": "#008b8b",
    "darkgoldenrod": "#b8860b",
    "darkgray": "#a9a9a9",
    "darkgreen": "#006400",
    "darkgrey": "#a9a9a9",
    "darkkhaki": "#bdb76b",
    "darkmagenta": "#8b008b",
    "darkolivegreen": "#556b2f",
    "darkorange": "#ff8c00",
    "darkorchid": "#9932cc",
    "darkred": "#8b0000",
    "darksalmon": "#e9967a",
    "darkseagreen": "#8fbc8f",
    "darkslateblue": "#483d8b",
    "darkslategray": "#2f4f4f",
    "darkslategrey": "#2f4f4f",
    "darkturquoise": "#00ced1",
    "darkviolet": "#9400d3",
    "deeppink": "#ff1493",
    "deepskyblue": "#00bfff",
    "dimgray": "#696969",
    "dimgrey": "#696969",
    "dodgerblue": "#1e90ff",
    "firebrick": "#b22222",
    "floralwhite": "#fffaf0",
    "forestgreen": "#228b22",
    "gainsboro": "#dcdcdc",
    "ghostwhite": "#f8f8ff",
    "gold": "#ffd700",
    "goldenrod": "#daa520",
    "greenyellow": "#adff2f",
    "honeydew": "#f0fff0",
    "hotpink": "#ff69b4",
    "indianred": "#cd5c5c",
    "indigo": "#4b0082",
    "ivory": "#fffff0",
    "khaki": "#f0e68c",
    "lavender": "#e6e6fa",
    "lavenderblush": "#fff0f5",
    "lawngreen": "#7cfc00",
    "lemonchiffon": "#fffacd",
    "lightblue": "#add8e6",
    "lightcoral": "#f08080",
    "lightcyan": "#e0ffff",
    "lightgoldenrodyellow": "#fafad2",
    "lightgray": "#d3d3d3",
    "lightgreen": "#90ee90",
    "lightgrey": "#d3d3d3",
    "lightpink": "#ffb6c1",
    "lightsalmon": "#ffa07a",
    "lightseagreen": "#20b2aa",
    "lightskyblue": "#87cefa",
    "lightslategray": "#778899",
    "lightslategrey": "#778899",
    "lightsteelblue": "#b0c4de",
    "lightyellow": "#ffffe0",
    "limegreen": "#32cd32",
    "linen": "#faf0e6",
    "mediumaquamarine": "#66cdaa",
    "mediumblue": "#0000cd",
    "mediumorchid": "#ba55d3",
    "mediumpurple": "#9370db",
    "mediumseagreen": "#3cb371",
    "mediumslateblue": "#7b68ee",
    "mediumspringgreen": "#00fa9a",
    "mediumturquoise": "#48d1cc",
    "mediumvioletred": "#c71585",
    "midnightblue": "#191970",
    "mintcream": "#f5fffa",
    "mistyrose": "#ffe4e1",
    "moccasin": "#ffe4b5",
    "navajowhite": "#ffdead",
    "oldlace": "#fdf5e6",
    "olivedrab": "#6b8e23",
    "orangered": "#ff4500",
    "orchid": "#da70d6",
    "palegoldenrod": "#eee8aa",
    "palegreen": "#98fb98",
    "paleturquoise": "#afeeee",
    "palevioletred": "#db7093",
    "papayawhip": "#ffefd5",
    "peachpuff": "#ffdab9",
    "peru": "#cd853f",
    "pink": "#ffc0cb",
    "plum": "#dda0dd",
    "powderblue": "#b0e0e6",
    "rebeccapurple": "#663399",
    "rosybrown": "#bc8f8f",
    "royalblue": "#4169e1",
    "saddlebrown": "#8b4513",
    "salmon": "#fa8072",
    "sandybrown": "#f4a460",
    "seagreen": "#2e8b57",
    "seashell": "#fff5ee",
    "sienna": "#a0522d",
    "skyblue": "#87ceeb",
    "slateblue": "#6a5acd",
    "slategray": "#708090",
    "slategrey": "#708090",
    "snow": "#fffafa",
    "springgreen": "#00ff7f",
    "steelblue": "#4682b4",
    "tan": "#d2b48c",
    "thistle": "#d8bfd8",
    "tomato": "#ff6347",
    "turquoise": "#40e0d0",
    "violet": "#ee82ee",
    "wheat": "#f5deb3",
    "whitesmoke": "#f5f5f5",
    "yellowgreen": "#9acd32",
}

TOKEN_DESCRIPTIONS: dict[str, str] = {
    "--bg-primary": "Primary page background surface.",
    "--bg-sidebar": "Sidebar navigation background surface.",
    "--bg-code": "Inline and fenced code block background.",
    "--bg-hover": "Interactive hover background.",
    "--surface-raised": "Raised card/panel surface.",
    "--text-primary": "Primary body and heading text.",
    "--text-muted": "Secondary/muted metadata text.",
    "--accent": "Primary brand accent color.",
    "--border": "Subtle hairline border color.",
    "--broken-color": "Broken link diagnostic color.",
    "--tldr-bg": "TL;DR callout background.",
    "--tldr-border": "TL;DR callout border accent.",
    "--font-sans": "Primary UI and body sans-serif font stack.",
    "--font-mono": "Code and terminal monospace font stack.",
    "--header-height": "Top sticky header height.",
    "--sidebar-width": "Desktop sidebar width.",
    "--toc-width": "Desktop table-of-contents column width.",
}


@dataclass(frozen=True)
class TokenOrigin:
    """Where a CSS custom property was defined."""

    source: str
    line: int | None = None


@dataclass
class TokenBundle:
    """Effective light/dark theme tokens plus origins, unresolved tokens, and diagnostics."""

    light: dict[str, str] = field(default_factory=dict)
    dark: dict[str, str] = field(default_factory=dict)
    light_origins: dict[str, TokenOrigin] = field(default_factory=dict)
    dark_origins: dict[str, TokenOrigin] = field(default_factory=dict)
    unresolved: list[str] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)


def _hsl_to_rgb(h: float, s: float, l_val: float) -> tuple[int, int, int]:
    h = h % 360.0
    s = max(0.0, min(1.0, s))
    l_val = max(0.0, min(1.0, l_val))
    c = (1.0 - abs(2.0 * l_val - 1.0)) * s
    x = c * (1.0 - abs((h / 60.0) % 2.0 - 1.0))
    m = l_val - c / 2.0
    if h < 60:
        r1, g1, b1 = c, x, 0.0
    elif h < 120:
        r1, g1, b1 = x, c, 0.0
    elif h < 180:
        r1, g1, b1 = 0.0, c, x
    elif h < 240:
        r1, g1, b1 = 0.0, x, c
    elif h < 300:
        r1, g1, b1 = x, 0.0, c
    else:
        r1, g1, b1 = c, 0.0, x
    return (
        max(0, min(255, round((r1 + m) * 255))),
        max(0, min(255, round((g1 + m) * 255))),
        max(0, min(255, round((b1 + m) * 255))),
    )


def parse_color(value: str) -> tuple[int, int, int, float] | None:
    """Parse a CSS colour string into ``(r, g, b, alpha)`` or ``None``."""
    raw = value.strip()
    if not raw:
        return None
    low = raw.lower()
    if low == "transparent":
        return (0, 0, 0, 0.0)
    if low in _NAMED_COLORS:
        raw = _NAMED_COLORS[low]
        low = raw
    m_hex = _HEX_RE.match(raw)
    if m_hex is not None:
        hx = m_hex.group(1)
        if len(hx) == 3:
            r, g, b = (int(hx[i] * 2, 16) for i in range(3))
            return (r, g, b, 1.0)
        if len(hx) == 4:
            r, g, b, a = (int(hx[i] * 2, 16) for i in range(4))
            return (r, g, b, a / 255.0)
        if len(hx) == 6:
            return (int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16), 1.0)
        if len(hx) == 8:
            return (
                int(hx[0:2], 16),
                int(hx[2:4], 16),
                int(hx[4:6], 16),
                int(hx[6:8], 16) / 255.0,
            )

    m_fn = _COLOR_FUNC_RE.match(low)
    if m_fn is None:
        return None
    fn = m_fn.group(1)
    body = m_fn.group(2).strip()
    alpha = 1.0
    if "/" in body:
        rgb_part, a_part = body.split("/", 1)
        parts = [p for p in re.split(r"[\s,]+", rgb_part.strip()) if p]
        a_str = a_part.strip()
        try:
            alpha = float(a_str[:-1]) / 100.0 if a_str.endswith("%") else float(a_str)
        except ValueError:
            return None
    else:
        parts = [p for p in re.split(r"[\s,]+", body) if p]
        if len(parts) == 4:
            a_str = parts.pop()
            try:
                alpha = float(a_str[:-1]) / 100.0 if a_str.endswith("%") else float(a_str)
            except ValueError:
                return None
    if len(parts) != 3:
        return None
    alpha = max(0.0, min(1.0, alpha))

    if fn in ("rgb", "rgba"):
        channels: list[int] = []
        for p in parts:
            try:
                v = round(float(p[:-1]) * 2.55) if p.endswith("%") else round(float(p))
            except ValueError:
                return None
            channels.append(max(0, min(255, v)))
        return (channels[0], channels[1], channels[2], alpha)

    if fn in ("hsl", "hsla"):
        try:
            h_s = parts[0]
            if h_s.endswith("deg"):
                h_val = float(h_s[:-3])
            elif h_s.endswith("turn"):
                h_val = float(h_s[:-4]) * 360.0
            else:
                h_val = float(h_s)
            s_val = float(parts[1].rstrip("%")) / 100.0
            l_val = float(parts[2].rstrip("%")) / 100.0
        except ValueError:
            return None
        r, g, b = _hsl_to_rgb(h_val, s_val, l_val)
        return (r, g, b, alpha)
    return None


def classify_token(name: str, value: str) -> str:
    """Classify a CSS custom property as ``color``, ``fontFamily``, ``dimension``, or ``other``."""
    low_name = name.lower()
    if "font" in low_name:
        return "fontFamily"
    if parse_color(value) is not None:
        return "color"
    if _DIMENSION_RE.match(value.strip()):
        return "dimension"
    return "other"


def _strip_comments_preserve_lines(css_text: str) -> str:
    return _BLOCK_COMMENT_RE.sub(lambda m: "\n" * m.group(0).count("\n"), css_text)


def scan_css_tokens(
    css_text: str,
    *,
    source: str,
) -> tuple[
    dict[str, str], dict[str, str], dict[str, TokenOrigin], dict[str, TokenOrigin], list[Diagnostic]
]:
    """Bounded scanner extracting custom properties from ``:root`` / ``[data-theme=...]`` rules."""
    diags: list[Diagnostic] = []
    if len(css_text.encode("utf-8", errors="ignore")) > MAX_CSS_SCAN_BYTES:
        css_text = css_text[:MAX_CSS_SCAN_BYTES]
        diags.append(
            Diagnostic(
                level="info",
                code=MD2S030,
                file=source,
                line=1,
                message=f"CSS token scan capped at {MAX_CSS_SCAN_BYTES} bytes.",
            )
        )

    cleaned = _strip_comments_preserve_lines(css_text.lstrip("\ufeff").replace("\r\n", "\n"))
    light: dict[str, str] = {}
    dark: dict[str, str] = {}
    light_origins: dict[str, TokenOrigin] = {}
    dark_origins: dict[str, TokenOrigin] = {}

    for m in _RULE_RE.finditer(cleaned):
        selector_raw = m.group(1).strip()
        body = m.group(2)
        selectors = [s.strip().lower() for s in selector_raw.split(",")]
        target_light = any(
            s in (":root", '[data-theme="light"]', "[data-theme='light']") for s in selectors
        )
        target_dark = any(s in ('[data-theme="dark"]', "[data-theme='dark']") for s in selectors)
        if not target_light and not target_dark:
            continue

        body_start_line = cleaned.count("\n", 0, m.start(2)) + 1
        for dm in _DECL_RE.finditer(body):
            prop = dm.group(1).strip()
            val = dm.group(2).strip()
            # Strip trailing !important safely.
            if val.lower().endswith("!important"):
                val = val[: -len("!important")].strip()
            val = val.replace("{", "").replace("}", "").replace(";", "").strip()
            if not val:
                continue
            # Keep concrete fallback if an unresolved CSS function follows a concrete one.
            line_no = body_start_line + body.count("\n", 0, dm.start(1))
            is_unres = any(fn in val.lower() for fn in _UNRESOLVED_FUNCS)
            if target_light and not (
                is_unres and prop in light and parse_color(light[prop]) is not None
            ):
                light[prop] = val
                light_origins[prop] = TokenOrigin(source=source, line=line_no)
            if target_dark and not (
                is_unres and prop in dark and parse_color(dark[prop]) is not None
            ):
                dark[prop] = val
                dark_origins[prop] = TokenOrigin(source=source, line=line_no)

    return light, dark, light_origins, dark_origins, diags


def _resolve_var_map(values: dict[str, str]) -> tuple[dict[str, str], list[str]]:
    resolved: dict[str, str] = {}
    unresolved: set[str] = set()

    def _resolve(name: str, stack: set[str]) -> str:
        if name in resolved:
            return resolved[name]
        raw = values.get(name, "")
        if not raw:
            return ""
        if name in stack:
            unresolved.add(name)
            return raw
        if "var(" not in raw:
            if any(fn in raw.lower() for fn in _UNRESOLVED_FUNCS):
                unresolved.add(name)
            resolved[name] = raw
            return raw

        stack.add(name)

        def _repl(m: re.Match[str]) -> str:
            ref = m.group(1)
            fb = m.group(2)
            if ref in values and ref not in stack:
                return _resolve(ref, stack)
            if fb is not None:
                return fb.strip()
            unresolved.add(name)
            return m.group(0)

        out = _VAR_CALL_RE.sub(_repl, raw)
        stack.discard(name)
        if any(fn in out.lower() for fn in _UNRESOLVED_FUNCS):
            unresolved.add(name)
        resolved[name] = out
        return out

    for key in sorted(values):
        _resolve(key, set())
    return resolved, sorted(unresolved)


def _builtin_md2site_css_text() -> str:
    css_path = Path(__file__).resolve().parent / "static" / "css" / "md2site.css"
    return css_path.read_text(encoding="utf-8") if css_path.is_file() else ""


def collect_tokens(config: Config) -> TokenBundle:
    """Collect effective light/dark tokens from CSS, ``theme.*``, and ``extra_css``."""
    bundle = TokenBundle()
    base_l, base_d, base_lo, base_do, base_diags = scan_css_tokens(
        _builtin_md2site_css_text(), source="md2site.css"
    )
    bundle.light.update(base_l)
    bundle.dark.update(base_d)
    bundle.light_origins.update(base_lo)
    bundle.dark_origins.update(base_do)
    bundle.diagnostics.extend(base_diags)

    # Layer theme.* config tokens.
    cfg_origin = TokenOrigin(source="md2site.config.json", line=None)
    theme = config.theme
    light_cfg = {
        "--bg-primary": theme.light.bg_primary,
        "--bg-sidebar": theme.light.bg_sidebar,
        "--text-primary": theme.light.text_primary,
        "--accent": theme.accent_color,
        "--font-sans": theme.font_sans,
        "--font-mono": theme.font_mono,
    }
    dark_cfg = {
        "--bg-primary": theme.dark.bg_primary,
        "--bg-sidebar": theme.dark.bg_sidebar,
        "--text-primary": theme.dark.text_primary,
        "--accent": theme.accent_color_dark,
        "--font-sans": theme.font_sans,
        "--font-mono": theme.font_mono,
    }
    for k, v in light_cfg.items():
        bundle.light[k] = v
        bundle.light_origins[k] = cfg_origin
    for k, v in dark_cfg.items():
        bundle.dark[k] = v
        bundle.dark_origins[k] = cfg_origin

    # Layer custom.css + local extra_css files.
    css_candidates: list[Path] = []
    if config.docs_dir is not None:
        custom_css = config.docs_dir / "custom.css"
        if custom_css.is_file():
            css_candidates.append(custom_css)
    for extra in getattr(config, "extra_css", ()):
        extra_str = str(extra).strip()
        if not extra_str or extra_str.startswith(("http://", "https://")):
            continue
        p = Path(extra_str)
        if not p.is_absolute() and config.docs_dir is not None:
            p = config.docs_dir / p
        if p.is_file():
            css_candidates.append(p)

    for css_path in css_candidates:
        try:
            text = css_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        rel_name = css_path.name
        if config.docs_dir is not None:
            try:
                rel_name = css_path.resolve().relative_to(config.docs_dir.resolve()).as_posix()
            except ValueError:
                rel_name = css_path.name
        cl, cd, clo, cdo, c_diags = scan_css_tokens(text, source=rel_name)
        bundle.light.update(cl)
        bundle.dark.update(cd)
        bundle.light_origins.update(clo)
        bundle.dark_origins.update(cdo)
        bundle.diagnostics.extend(c_diags)

    res_l, unres_l = _resolve_var_map(bundle.light)
    res_d, unres_d = _resolve_var_map(bundle.dark)
    bundle.light = res_l
    bundle.dark = res_d
    bundle.unresolved = sorted(set(unres_l) | set(unres_d))
    return bundle


def export_tokens_dtcg_json(bundle: TokenBundle) -> str:
    """Export effective tokens in W3C Design Tokens (DTCG) JSON shape."""
    groups: dict[str, dict[str, Any]] = {"color": {}, "font": {}, "dimension": {}}
    all_keys = sorted(set(bundle.light) | set(bundle.dark))
    for css_name in all_keys:
        val_l = bundle.light.get(css_name, bundle.dark.get(css_name, ""))
        val_d = bundle.dark.get(css_name, val_l)
        t_type = classify_token(css_name, val_l)
        if t_type == "color":
            grp = "color"
        elif t_type == "fontFamily":
            grp = "font"
        elif t_type == "dimension":
            grp = "dimension"
        else:
            continue
        short_name = css_name.lstrip("-")
        groups[grp][short_name] = {
            "$type": t_type,
            "$value": val_l,
            "$description": TOKEN_DESCRIPTIONS.get(css_name, f"CSS custom property {css_name}."),
            "$extensions": {
                "md2site": {
                    "css": css_name,
                    "dark": val_d,
                }
            },
        }
    return json.dumps(groups, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def export_tokens_css(bundle: TokenBundle) -> str:
    """Export effective ``:root`` and ``[data-theme="dark"]`` CSS blocks."""
    lines: list[str] = [":root {"]
    for k in sorted(bundle.light):
        lines.append(f"  {k}: {bundle.light[k]};")
    lines.append("}")
    lines.append("")
    lines.append('[data-theme="dark"] {')
    for k in sorted(bundle.dark):
        lines.append(f"  {k}: {bundle.dark[k]};")
    lines.append("}")
    return "\n".join(lines) + "\n"


def export_tokens_markdown(bundle: TokenBundle) -> str:
    """Export effective tokens as a Markdown reference table."""
    lines = [
        "| Token | Type | Light | Dark |",
        "|---|---|---|---|",
    ]
    for k in sorted(set(bundle.light) | set(bundle.dark)):
        vl = bundle.light.get(k, "")
        vd = bundle.dark.get(k, vl)
        t_type = classify_token(k, vl)
        lines.append(f"| `{k}` | `{t_type}` | `{vl}` | `{vd}` |")
    return "\n".join(lines) + "\n"
