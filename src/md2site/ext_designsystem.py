"""Generated living design-system page container (`::: design-system [sections]`)."""

from __future__ import annotations

import html
from pathlib import PurePosixPath
from typing import Any

from md2site.config import Config
from md2site.contrast import ContrastResult, evaluate_contrast
from md2site.paths import rel_url
from md2site.tokens import TOKEN_DESCRIPTIONS, TokenBundle, classify_token, collect_tokens

ALL_SECTIONS = ("colors", "typography", "spacing", "components")

_CORE_SPECIMENS: tuple[tuple[str, str, str], ...] = (
    (
        "callouts",
        "Callouts",
        "> [!NOTE]\n> Helpful context for readers.\n\n> [!WARNING]\n> Check edge cases carefully.",
    ),
    (
        "tabs",
        "Tabs",
        '=== "Python"\n    ```python\n    print("hello")\n    ```\n\n'
        '=== "Bash"\n    ```bash\n    echo "hello"\n    ```',
    ),
    (
        "code-block",
        "Code block",
        '```python title="example.py"\n'
        "def greet(name: str) -> str:\n"
        '    return f"Hello, {name}"\n'
        "```",
    ),
    (
        "table",
        "Table",
        "| Token | Value |\n|---|---|\n| `--accent` | `#7c3aed` |\n| `--border` | `#e2e8f0` |",
    ),
    (
        "task-list",
        "Task list",
        "- [x] Design tokens collected\n- [ ] Contrast verified",
    ),
    (
        "details",
        "Disclosure",
        "<details><summary>More details</summary>\n\nExpanded content.\n\n</details>",
    ),
    (
        "blockquote",
        "Blockquote",
        "> Simple is better than complex.",
    ),
    (
        "badges",
        "Badges",
        "[Neutral]{.badge} [Info]{.badge .info} [Success]{.badge .success} "
        "[Warning]{.badge .warning} [Danger]{.badge .danger} [Accent]{.badge .accent}",
    ),
    (
        "tldr",
        "TL;DR",
        "::: tldr\nConcise summary of the key takeaway.\n:::",
    ),
)


def parse_design_system_sections(raw_args: str) -> tuple[str, ...]:
    """Parse ``::: design-system [sections...]`` arguments into an ordered tuple."""
    parts = [p.strip().lower() for p in raw_args.split() if p.strip()]
    if not parts or "all" in parts:
        return ALL_SECTIONS
    selected = [p for p in parts if p in ALL_SECTIONS]
    return tuple(dict.fromkeys(selected)) if selected else ALL_SECTIONS


def _group_color_tokens(keys: list[str]) -> list[tuple[str, list[str]]]:
    groups: dict[str, list[str]] = {
        "Surfaces": [],
        "Text & Borders": [],
        "Accent": [],
        "Badges & Status": [],
        "Callouts": [],
        "Charts": [],
        "Other": [],
    }
    for k in keys:
        if k.startswith(("--bg-", "--surface-")):
            groups["Surfaces"].append(k)
        elif k.startswith(("--text-", "--border", "--broken-")):
            groups["Text & Borders"].append(k)
        elif k.startswith("--accent"):
            groups["Accent"].append(k)
        elif k.startswith(("--badge-", "--tldr-")):
            groups["Badges & Status"].append(k)
        elif k.startswith("--callout-"):
            groups["Callouts"].append(k)
        elif k.startswith("--chart-"):
            groups["Charts"].append(k)
        else:
            groups["Other"].append(k)
    return [(g, items) for g, items in groups.items() if items]


def _render_colors_section(
    bundle: TokenBundle,
    contrast_results: list[ContrastResult],
    *,
    json_href: str,
    css_href: str,
) -> str:
    color_keys = sorted(
        k
        for k in (set(bundle.light) | set(bundle.dark))
        if classify_token(k, bundle.light.get(k, bundle.dark.get(k, ""))) == "color"
    )
    parts: list[str] = [
        '<section class="ds-section" id="ds-colors">',
        "<h2>Colors</h2>",
        '<p class="ds-downloads">'
        f'<a class="ds-download" href="{html.escape(json_href, quote=True)}">'
        "Download tokens (JSON)</a> · "
        f'<a class="ds-download" href="{html.escape(css_href, quote=True)}">'
        "Download tokens (CSS)</a></p>",
    ]
    for grp_name, items in _group_color_tokens(color_keys):
        parts.append(f"<h3>{html.escape(grp_name)}</h3>")
        parts.append('<div class="ds-swatches">')
        for tok in items:
            lv = bundle.light.get(tok, bundle.dark.get(tok, ""))
            dv = bundle.dark.get(tok, lv)
            esc_tok = html.escape(tok, quote=True)
            esc_lv = html.escape(lv, quote=True)
            esc_dv = html.escape(dv, quote=True)
            aria = html.escape(f"{tok} light {lv}, dark {dv}", quote=True)
            desc = html.escape(TOKEN_DESCRIPTIONS.get(tok, ""))
            desc_html = f'<span class="ds-desc">{desc}</span>' if desc else ""
            parts.append(
                f'<figure class="ds-swatch" data-token="{esc_tok}">'
                f'<div class="ds-chip" data-token="{esc_tok}" role="img" aria-label="{aria}">'
                f'<span class="ds-chip-half" style="background:{esc_lv}"></span>'
                f'<span class="ds-chip-half" style="background:{esc_dv}"></span>'
                "</div>"
                f"<figcaption><code>{esc_tok}</code>"
                f'<span class="ds-val">Light: <code>{esc_lv}</code></span>'
                f'<span class="ds-val">Dark: <code>{esc_dv}</code></span>'
                f"{desc_html}</figcaption></figure>"
            )
        parts.append("</div>")

    # Contrast table grouped by pair across light and dark.
    by_pair: dict[str, dict[str, ContrastResult]] = {}
    pair_order: list[str] = []
    for res in contrast_results:
        if res.pair.name not in by_pair:
            by_pair[res.pair.name] = {}
            pair_order.append(res.pair.name)
        by_pair[res.pair.name][res.mode] = res

    parts.append("<h3>Contrast Matrix</h3>")
    parts.append('<table class="ds-contrast"><caption>WCAG 2.x contrast ratios</caption>')
    parts.append(
        '<thead><tr><th scope="col">Pair</th><th scope="col">Light</th>'
        '<th scope="col">Dark</th><th scope="col">Min</th>'
        '<th scope="col">Status</th></tr></thead><tbody>'
    )
    for pname in pair_order:
        modes = by_pair[pname]
        lr = modes.get("light")
        dr = modes.get("dark")
        min_req = (lr or dr).pair.min_ratio if (lr or dr) else 4.5
        all_pass = all(r.passed for r in (lr, dr) if r is not None)
        l_cell = f"{lr.ratio:.2f}:1" if lr else "—"
        d_cell = f"{dr.ratio:.2f}:1" if dr else "—"
        status_txt = "Pass AA" if all_pass else "Fail"
        esc_pair = html.escape(pname, quote=True)
        parts.append(
            f'<tr data-pair="{esc_pair}" data-pass="{"true" if all_pass else "false"}">'
            f"<td><code>{esc_pair}</code></td>"
            f'<td class="ds-ratio" data-mode="light">{l_cell}</td>'
            f'<td class="ds-ratio" data-mode="dark">{d_cell}</td>'
            f"<td>{min_req:.1f}:1</td>"
            f"<td>{status_txt}</td></tr>"
        )
    parts.append("</tbody></table></section>")
    return "\n".join(parts)


def _render_typography_section(bundle: TokenBundle) -> str:
    font_sans = html.escape(bundle.light.get("--font-sans", "system-ui, sans-serif"))
    font_mono = html.escape(bundle.light.get("--font-mono", "ui-monospace, monospace"))
    samples = [
        ("h1", "h1", "Heading 1 — The quick brown fox"),
        ("h2", "h2", "Heading 2 — The quick brown fox"),
        ("h3", "h3", "Heading 3 — The quick brown fox"),
        ("h4", "h4", "Heading 4 — The quick brown fox"),
        ("h5", "h5", "Heading 5 — The quick brown fox"),
        ("h6", "h6", "Heading 6 — The quick brown fox"),
        ("body", "p", "Body text — Designed for offline documentation readability."),
        ("code", "code", "const result = compile(markdown, { offline: true });"),
    ]
    parts = [
        '<section class="ds-section" id="ds-typography">',
        "<h2>Typography</h2>",
        f"<p><strong>Sans:</strong> <code>{font_sans}</code><br>"
        f"<strong>Mono:</strong> <code>{font_mono}</code></p>",
    ]
    for level, tag, text in samples:
        parts.append(
            f'<div class="ds-type-sample" data-level="{level}">'
            f'<span class="ds-level">{level}</span>'
            f"<{tag}>{html.escape(text)}</{tag}></div>"
        )
    parts.append("</section>")
    return "\n".join(parts)


def _render_spacing_section(bundle: TokenBundle) -> str:
    dim_keys = sorted(
        k
        for k in (set(bundle.light) | set(bundle.dark))
        if classify_token(k, bundle.light.get(k, "")) == "dimension"
    )
    parts = [
        '<section class="ds-section" id="ds-spacing">',
        "<h2>Spacing &amp; Layout</h2>",
        '<div class="ds-scale">',
    ]
    for tok in dim_keys:
        val = html.escape(bundle.light.get(tok, ""))
        parts.append(
            f'<div class="ds-scale-item"><code>{html.escape(tok)}</code> '
            f'<span class="ds-scale-val">{val}</span></div>'
        )
    parts.append("</div></section>")
    return "\n".join(parts)


def _render_components_section(engine: Any) -> str:
    parts = [
        '<section class="ds-section" id="ds-components">',
        "<h2>Components</h2>",
    ]
    for comp_id, label, example_md in _CORE_SPECIMENS:
        rendered = engine.render(example_md)
        esc_id = html.escape(comp_id, quote=True)
        esc_lbl = html.escape(label, quote=True)
        parts.append(
            f'<div class="ds-specimen" data-component="{esc_id}">'
            f"<h3>{esc_lbl}</h3>"
            '<div class="ds-specimen-grid">'
            f'<div class="ds-specimen-pane" data-theme="light" role="group" '
            f'aria-label="{esc_lbl}, light">'
            f'<span class="ds-pane-label">Light</span>{rendered}</div>'
            f'<div class="ds-specimen-pane" data-theme="dark" role="group" '
            f'aria-label="{esc_lbl}, dark">'
            f'<span class="ds-pane-label">Dark</span>{rendered}</div>'
            "</div></div>"
        )
    parts.append("</section>")
    return "\n".join(parts)


def render_design_system_html(
    sections: tuple[str, ...],
    *,
    config: Config,
    page_out_rel: PurePosixPath,
    engine: Any,
    bundle: TokenBundle | None = None,
) -> str:
    """Render the full ``<div class="design-system">`` block for ``page_out_rel``."""
    tok_bundle = bundle if bundle is not None else collect_tokens(config)
    contrast_results = evaluate_contrast(tok_bundle, config)
    json_href = rel_url(page_out_rel, PurePosixPath("assets/design-tokens.json"))
    css_href = rel_url(page_out_rel, PurePosixPath("assets/design-tokens.css"))

    sec_attr = ",".join(sections)
    parts = [f'<div class="design-system" data-sections="{sec_attr}">']
    for sec in sections:
        if sec == "colors":
            parts.append(
                _render_colors_section(
                    tok_bundle, contrast_results, json_href=json_href, css_href=css_href
                )
            )
        elif sec == "typography":
            parts.append(_render_typography_section(tok_bundle))
        elif sec == "spacing":
            parts.append(_render_spacing_section(tok_bundle))
        elif sec == "components":
            parts.append(_render_components_section(engine))
    parts.append("</div>\n")
    return "\n".join(parts)


def transform_design_system_tokens(
    tokens: list[Any],
    *,
    config: Config,
    page_out_rel: PurePosixPath,
    engine: Any,
) -> bool:
    """Replace ``::: design-system`` container tokens with rendered HTML; returns True if found."""
    from markdown_it.token import Token as MdToken

    found = False
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.type == "container_design-system_open" or (
            tok.type.startswith("container_")
            and tok.type.endswith("_open")
            and str(tok.info or "").strip().lower().startswith("design-system")
        ):
            raw_info = str(tok.info or "").strip()
            args_str = raw_info[len("design-system") :].strip()
            sections = parse_design_system_sections(args_str)
            # Find matching close token.
            close_idx = i + 1
            depth = 1
            while close_idx < len(tokens) and depth > 0:
                if tokens[close_idx].type == tok.type:
                    depth += 1
                elif tokens[close_idx].type == tok.type.replace("_open", "_close"):
                    depth -= 1
                    if depth == 0:
                        break
                close_idx += 1

            html_block = MdToken("html_block", "", 0)
            html_block.content = render_design_system_html(
                sections,
                config=config,
                page_out_rel=page_out_rel,
                engine=engine,
            )
            tokens[i : close_idx + 1] = [html_block]
            found = True
            i += 1
            continue
        i += 1
    return found


def expand_design_systems(site: Any, engine: Any) -> bool:
    """Expand all ``design_system_block`` tokens across ``site.pages``."""
    from markdown_it.token import Token as MdToken

    from md2site.tokens import collect_tokens

    has_any = any(
        any(t.type == "design_system_block" for t in p.tokens)
        for p in site.pages
        if getattr(p, "kind", "md") != "artifact"
    )
    if not has_any:
        return False

    bundle = collect_tokens(site.config)
    site.diagnostics.extend(bundle.diagnostics)

    for page in site.pages:
        if getattr(page, "kind", "md") == "artifact":
            continue
        if not any(t.type == "design_system_block" for t in page.tokens):
            continue
        new_tokens: list[Any] = []
        for tok in page.tokens:
            if tok.type == "design_system_block":
                params = str((tok.meta or {}).get("params", "")).strip()
                sections = parse_design_system_sections(params)
                html_block = MdToken("html_block", "", 0)
                html_block.content = render_design_system_html(
                    sections,
                    config=site.config,
                    page_out_rel=page.out_rel,
                    engine=engine,
                    bundle=bundle,
                )
                new_tokens.append(html_block)
            else:
                new_tokens.append(tok)
        page.tokens = new_tokens
    return True
