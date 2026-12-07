"""Markdown engine, alerts, fences, headings, and text extraction."""

from __future__ import annotations

import html
import re
from collections.abc import Sequence
from html.parser import HTMLParser
from types import SimpleNamespace
from typing import Any

from markdown_it import MarkdownIt
from markdown_it.rules_core import StateCore
from markdown_it.token import Token
from mdit_py_plugins.deflist import deflist_plugin
from mdit_py_plugins.footnote import footnote_plugin
from mdit_py_plugins.front_matter import front_matter_plugin
from mdit_py_plugins.subscript import sub_plugin
from mdit_py_plugins.superscript import superscript_plugin
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexer import Lexer
from pygments.lexers import get_lexer_by_name
from pygments.styles import get_all_styles, get_style_by_name
from pygments.util import ClassNotFound

from md2site.config import Config, ConfigError
from md2site.diagnostics import MD2S013
from md2site.ext_blocks import admonitions_and_containers_plugin
from md2site.ext_inline import (
    build_inline_toc_html,
    clamped_line_set,
    emoji_core_rule,
    is_line_highlighted,
    linkify_core_rule,
    mark_plugin,
    parse_fence_info,
    strip_heading_custom_id,
    toc_marker_core_rule,
)
from md2site.ext_math import math_plugin
from md2site.frontmatter import split_front_matter
from md2site.model import Diagnostic, Heading, Page
from md2site.slug import Slugger
from md2site.wikilinks import wikilinks_plugin

_ALERT_RE = re.compile(r"^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\](?:[ \t]+(.*)|$)", re.IGNORECASE)
_ALERT_TITLES = {
    "note": "Note",
    "tip": "Tip",
    "important": "Important",
    "warning": "Warning",
    "caution": "Caution",
}
_TASKLIST_PREFIX_RE = re.compile(r"\[[ xX]\][ \t\n\v\f\r]+")


def _fast_tasklists_core_rule(state: StateCore) -> None:
    """O(N) replacement for mdit_py_plugins.tasklists without backward parent scans."""
    src = state.src
    if "[ ]" not in src and "[x]" not in src and "[X]" not in src:
        return
    tokens = state.tokens
    n = len(tokens)
    last_by_level: dict[int, int] = {}
    for i in range(n):
        tok = tokens[i]
        last_by_level[tok.level] = i
        if i >= 2 and tok.type == "inline" and _TASKLIST_PREFIX_RE.match(tok.content):
            p_tok = tokens[i - 1]
            li_tok = tokens[i - 2]
            if p_tok.type == "paragraph_open" and li_tok.type == "list_item_open":
                children = tok.children
                if children is None:
                    continue
                checkbox = Token("html_inline", "", 0)
                if tok.content.startswith("[ ] "):
                    checkbox.content = (
                        '<input class="task-list-item-checkbox" '
                        'disabled="disabled" type="checkbox">'
                    )
                else:
                    checkbox.content = (
                        '<input class="task-list-item-checkbox" checked="checked" '
                        'disabled="disabled" type="checkbox">'
                    )
                children.insert(0, checkbox)
                children[1].content = children[1].content[3:]
                tok.content = tok.content[3:]
                li_tok.attrSet("class", "task-list-item")
                parent_idx = last_by_level.get(li_tok.level - 1, -1)
                if parent_idx >= 0:
                    tokens[parent_idx].attrSet("class", "contains-task-list")


def _wrap_fast_helpers(md: MarkdownIt) -> None:
    """Wrap md.helpers.parseLinkLabel so unclosed '[' spans memoize in O(N)."""
    orig_helpers = md.helpers

    def _fast_parse_link_label(state: Any, start: int, disableNested: bool = False) -> int:
        src: str = state.src
        max_pos: int = state.posMax
        env: dict[str, Any] = state.env
        if env.get("_md2s_lbl_src") is not src or env.get("_md2s_lbl_max") != max_pos:
            env["_md2s_lbl_src"] = src
            env["_md2s_lbl_max"] = max_pos
            env["_md2s_lbl_last_r"] = src.rfind("]", 0, max_pos)
            env["_md2s_lbl_unclosed_all"] = set()
            env["_md2s_lbl_unclosed_nested"] = set()

        last_r: int = env["_md2s_lbl_last_r"]
        if last_r == -1 or start >= last_r:
            return -1

        unclosed_all: set[int] = env["_md2s_lbl_unclosed_all"]
        if start in unclosed_all:
            return -1
        if disableNested and start in env["_md2s_lbl_unclosed_nested"]:
            return -1

        old_pos: int = state.pos
        state.pos = start + 1
        open_stack: list[int] = [start]
        aborted_nested = False

        while state.pos < max_pos:
            cur_pos = state.pos
            marker = src[cur_pos]
            if marker == "]":
                open_stack.pop()
                if not open_stack:
                    state.pos = old_pos
                    return cur_pos

            prev_pos = cur_pos
            state.md.inline.skipToken(state)
            if marker == "[":
                if prev_pos == state.pos - 1:
                    open_stack.append(prev_pos)
                elif disableNested:
                    aborted_nested = True
                    break

        if aborted_nested and state.pos <= last_r:
            env["_md2s_lbl_unclosed_nested"].update(open_stack)
        else:
            unclosed_all.update(open_stack)
        state.pos = old_pos
        return -1

    md.helpers = SimpleNamespace(
        parseLinkDestination=orig_helpers.parseLinkDestination,
        parseLinkTitle=orig_helpers.parseLinkTitle,
        parseLinkLabel=_fast_parse_link_label,
    )


def _extract_heading_text(inline_token: Token) -> str:
    """Extract clean plain text from a heading's inline token."""
    if not inline_token.children:
        return inline_token.content.strip()
    parts: list[str] = []
    for child in inline_token.children:
        if child.type in ("text", "code_inline", "math_inline"):
            parts.append(child.content)
        elif child.type in ("softbreak", "hardbreak"):
            parts.append(" ")
        elif child.type == "image" and child.content:
            parts.append(child.content)
    return "".join(parts).strip()


def _headings_core_rule(state: StateCore) -> None:
    """Assign heading IDs, honoring/reserving trailing ``{#id}`` before auto-slugs."""
    headings: list[Heading] = state.env.setdefault("headings", [])
    heading_diags: list[tuple[int, str]] = state.env.setdefault("heading_diagnostics", [])
    tokens = state.tokens

    reserved: set[str] = set()
    pending: list[tuple[Token, int, str, str | None]] = []

    for idx, token in enumerate(tokens):
        if token.type != "heading_open":
            continue
        level = int(token.tag[1:])
        explicit_id: str | None = None
        text = ""
        if idx + 1 < len(tokens) and tokens[idx + 1].type == "inline":
            inline_tok = tokens[idx + 1]
            candidate_id = strip_heading_custom_id(inline_tok)
            if candidate_id is not None:
                if candidate_id in reserved:
                    line_no = (token.map[0] + 1) if token.map is not None else 1
                    heading_diags.append((line_no, candidate_id))
                else:
                    reserved.add(candidate_id)
                    explicit_id = candidate_id
            text = _extract_heading_text(inline_tok)
        pending.append((token, level, text, explicit_id))

    slugger = Slugger(reserved=reserved)
    for token, level, text, explicit_id in pending:
        hid = explicit_id if explicit_id is not None else slugger.slug(text)
        token.attrSet("id", hid)
        headings.append(Heading(level=level, text=text, id=hid))


def _find_matching_blockquote_close(tokens: list[Token], open_idx: int) -> int:
    """Find the matching ``blockquote_close`` index for ``tokens[open_idx]``."""
    depth = 0
    for idx in range(open_idx, len(tokens)):
        tok = tokens[idx]
        if tok.type == "blockquote_open":
            depth += 1
        elif tok.type == "blockquote_close":
            depth -= 1
            if depth == 0:
                return idx
    return len(tokens) - 1


def _alerts_core_rule(state: StateCore) -> None:
    """Convert GitHub-style ``> [!NOTE]`` blockquotes into callout tokens."""
    if "[!" not in state.src:
        return
    tokens = state.tokens
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        if tok.type != "blockquote_open":
            idx += 1
            continue

        close_idx = _find_matching_blockquote_close(tokens, idx)
        if (
            idx + 3 <= close_idx
            and tokens[idx + 1].type == "paragraph_open"
            and tokens[idx + 2].type == "inline"
            and tokens[idx + 3].type == "paragraph_close"
        ):
            inline_tok = tokens[idx + 2]
            children = inline_tok.children or []
            if children and children[0].type == "text":
                first_text = children[0]
                match = _ALERT_RE.match(first_text.content)
                has_line_break_next = len(children) > 1 and children[1].type in (
                    "softbreak",
                    "hardbreak",
                )
                valid_boundary = match is not None and (
                    match.group(2) is not None or len(children) == 1 or has_line_break_next
                )
                if match is not None and valid_boundary:
                    kind = match.group(1).lower()
                    remainder = match.group(2) or ""

                    tok.type = "callout_open"
                    tok.tag = "div"
                    tok.meta = {
                        **tok.meta,
                        "alert_type": kind,
                        "orig_type": kind,
                        "title": _ALERT_TITLES.get(kind, kind.capitalize()),
                    }

                    if close_idx < len(tokens) and tokens[close_idx].type == "blockquote_close":
                        tokens[close_idx].type = "callout_close"
                        tokens[close_idx].tag = "div"

                    if remainder:
                        first_text.content = remainder
                    elif has_line_break_next:
                        # Remove "[!KIND]" and the immediately following break.
                        del children[0:2]
                        if inline_tok.map is not None:
                            inline_tok.map = [inline_tok.map[0] + 1, inline_tok.map[1]]
                    else:
                        del children[0]

                    if not children:
                        # Strip the now-empty first paragraph inside the callout.
                        del tokens[idx + 1 : idx + 4]
                    else:
                        inline_tok.content = "".join(c.content for c in children)

        idx += 1


def _make_fence_renderer(
    *,
    mermaid_enabled: bool = True,
    math_enabled: bool = True,
    max_highlight_bytes: int = 262144,
) -> Any:
    """Build a stateful-per-engine fence renderer with a local lexer cache."""
    lexer_cache: dict[str, Lexer | None] = {}
    formatter = HtmlFormatter(nowrap=False, cssclass="highlight")

    def _get_lexer(lang: str) -> Lexer | None:
        key = lang.lower()
        if key not in lexer_cache:
            try:
                lexer_cache[key] = get_lexer_by_name(key, stripall=False)
            except ClassNotFound:
                lexer_cache[key] = None
        return lexer_cache[key]

    def _decorate_pygments_html(
        highlighted: str,
        hl_lines: set[int],
        *,
        line_numbers: bool,
        line_start: int,
    ) -> str:
        prefix = '<div class="highlight"><pre><span></span>'
        suffix = "</pre></div>\n"
        if not (highlighted.startswith(prefix) and highlighted.endswith(suffix)):
            return highlighted
        inner = highlighted[len(prefix) : -len(suffix)]
        if not inner:
            return highlighted

        has_trailing_nl = inner.endswith("\n")
        raw_lines = (inner[:-1] if has_trailing_nl else inner).split("\n")
        out_parts: list[str] = [prefix]
        for idx, line_html in enumerate(raw_lines, start=1):
            ln_span = (
                f'<span class="code-ln" aria-hidden="true" data-ln="{line_start + idx - 1}"></span>'
                if line_numbers
                else ""
            )
            nl = "\n" if (idx < len(raw_lines) or has_trailing_nl) else ""
            if idx in hl_lines:
                out_parts.append(f'<span class="hll">{ln_span}{line_html}{nl}</span>')
            else:
                out_parts.append(f"{ln_span}{line_html}{nl}")
        out_parts.append(suffix)
        return "".join(out_parts)

    def _render_plain_lines(
        content: str,
        hl_intervals: tuple[tuple[int, int], ...],
        *,
        line_numbers: bool,
        line_start: int,
    ) -> str:
        if not content:
            return "<pre><code></code></pre>"
        lines = content.splitlines(keepends=True)
        out_parts: list[str] = ["<pre><code>"]
        for idx, raw_line in enumerate(lines, start=1):
            esc_line = html.escape(raw_line, quote=False)
            ln_span = (
                f'<span class="code-ln" aria-hidden="true" data-ln="{line_start + idx - 1}"></span>'
                if line_numbers
                else ""
            )
            if is_line_highlighted(idx, hl_intervals):
                out_parts.append(f'<span class="hll">{ln_span}{esc_line}</span>')
            else:
                out_parts.append(f"{ln_span}{esc_line}")
        out_parts.append("</code></pre>")
        return "".join(out_parts)

    def _render_fence(
        self: Any,
        tokens: Sequence[Token],
        idx: int,
        options: Any,
        env: dict[str, Any],
    ) -> str:
        token = tokens[idx]
        meta = parse_fence_info(token.info)
        lang = meta.lang
        lang_lower = lang.lower()

        if mermaid_enabled and lang_lower == "mermaid":
            escaped = html.escape(token.content, quote=True)
            return f'<pre class="mermaid" data-src="{escaped}">{escaped}</pre>\n'

        if math_enabled and lang_lower == "math" and not (token.meta or {}).get("math_over_limit"):
            escaped_tex = html.escape(token.content.rstrip("\n"), quote=False)
            return f'<div class="math math-display">{escaped_tex}</div>\n'

        escaped_lang = html.escape(lang, quote=True)
        within_highlight_budget = (
            max_highlight_bytes == 0 or len(token.content.encode("utf-8")) <= max_highlight_bytes
        )
        lexer = (
            _get_lexer(lang)
            if (lang and within_highlight_budget and (mermaid_enabled or lang_lower != "mermaid"))
            else None
        )

        # Keep existing byte-identical output for plain fences with no extra metadata
        if not meta.title and not meta.hl_intervals and not meta.line_numbers:
            if lexer is not None:
                highlighted = highlight(token.content, lexer, formatter)
                return f'<div class="code-block" data-lang="{escaped_lang}">{highlighted}</div>\n'
            escaped_code = html.escape(token.content, quote=False)
            return (
                f'<div class="code-block" data-lang="{escaped_lang}">'
                f"<pre><code>{escaped_code}</code></pre></div>\n"
            )

        attrs = ['class="code-block"', f'data-lang="{escaped_lang}"']
        if meta.line_numbers:
            attrs.append('data-line-numbers="true"')
        if meta.line_start is not None:
            attrs.append(f'data-line-start="{meta.line_start}"')
        title_html = (
            f'<div class="code-title">{html.escape(meta.title)}</div>\n'
            if meta.title is not None
            else ""
        )
        line_start = meta.line_start if meta.line_start is not None else 1

        if lexer is not None:
            highlighted = highlight(token.content, lexer, formatter)
            if meta.hl_intervals or meta.line_numbers:
                num_lines = token.content.count("\n") + (
                    1 if token.content and not token.content.endswith("\n") else 0
                )
                hl_set = clamped_line_set(meta.hl_intervals, num_lines)
                highlighted = _decorate_pygments_html(
                    highlighted,
                    hl_set,
                    line_numbers=meta.line_numbers,
                    line_start=line_start,
                )
            body_html = highlighted
        else:
            body_html = _render_plain_lines(
                token.content,
                meta.hl_intervals,
                line_numbers=meta.line_numbers,
                line_start=line_start,
            )

        return f"<div {' '.join(attrs)}>{title_html}{body_html}</div>\n"

    return _render_fence


def make_engine(config: Config) -> MarkdownIt:
    """Construct and configure a reusable ``MarkdownIt`` engine instance."""
    md = MarkdownIt(
        "commonmark",
        {
            "html": config.allow_html,
            "md2site_mermaid": config.mermaid,
            "md2site_math": config.math.enabled,
            "md2site_max_front_matter_bytes": config.max_front_matter_bytes,
            "md2site_frontmatter_parser": config.frontmatter.parser,
            "md2site_toc_depth": config.toc_depth,
        },
    ).enable(["table", "strikethrough"])
    md.use(front_matter_plugin)
    md.use(footnote_plugin)
    md.use(deflist_plugin)
    md.use(admonitions_and_containers_plugin)
    if config.math.enabled:
        md.use(math_plugin, max_length=config.math.max_length)
    md.core.ruler.after("inline", "github-tasklists", _fast_tasklists_core_rule)
    _wrap_fast_helpers(md)
    if config.wikilinks:
        md.use(wikilinks_plugin)
    if config.inline_extras:
        md.use(mark_plugin)
        md.use(sub_plugin)
        md.use(superscript_plugin)
    if config.linkify:
        md.core.ruler.after("inline", "md2site_linkify", linkify_core_rule)
    if config.emoji:
        anchor_rule = "md2site_linkify" if config.linkify else "inline"
        md.core.ruler.after(anchor_rule, "md2site_emoji", emoji_core_rule)
    if config.toc_marker:
        md.core.ruler.push("md2site_toc_marker", toc_marker_core_rule)

    md.core.ruler.push("md2site_alerts", _alerts_core_rule)
    md.core.ruler.push("md2site_headings", _headings_core_rule)

    orig_heading_open = md.renderer.rules.get("heading_open")
    orig_heading_close = md.renderer.rules.get("heading_close")
    orig_table_open = md.renderer.rules.get("table_open")
    orig_table_close = md.renderer.rules.get("table_close")

    def _render_heading_open(
        tokens: Sequence[Token], idx: int, options: Any, env: dict[str, Any]
    ) -> str:
        hid = tokens[idx].attrGet("id") or ""
        stack: list[str] = env.setdefault("_heading_stack", [])
        stack.append(str(hid))
        if orig_heading_open is not None:
            return str(orig_heading_open(tokens, idx, options, env))
        return md.renderer.renderToken(tokens, idx, options, env)

    def _render_heading_close(
        tokens: Sequence[Token], idx: int, options: Any, env: dict[str, Any]
    ) -> str:
        stack: list[str] = env.setdefault("_heading_stack", [])
        hid = stack.pop() if stack else ""
        anchor = (
            f'<a class="anchor" href="#{html.escape(hid, quote=True)}" '
            f'aria-label="Link to this section">#</a>'
            if hid
            else ""
        )
        if orig_heading_close is not None:
            close_html = str(orig_heading_close(tokens, idx, options, env))
        else:
            close_html = md.renderer.renderToken(tokens, idx, options, env)
        return f"{anchor}{close_html}"

    def _render_callout_open(
        tokens: Sequence[Token], idx: int, options: Any, env: dict[str, Any]
    ) -> str:
        meta = tokens[idx].meta
        kind = str(meta.get("alert_type", "note"))
        orig_type = str(meta.get("orig_type", kind))
        is_details = bool(meta.get("is_details"))
        is_open = bool(meta.get("open"))
        if "title" in meta:
            title = str(meta["title"])
        else:
            title = _ALERT_TITLES.get(kind, kind.capitalize())

        kind_esc = html.escape(kind, quote=True)
        orig_esc = html.escape(orig_type, quote=True)
        if is_details:
            open_attr = " open" if is_open else ""
            summary_html = (
                f'<summary class="callout-title">{html.escape(title)}</summary>\n' if title else ""
            )
            return (
                f'<details class="callout callout-{kind_esc}" '
                f'data-callout="{orig_esc}"{open_attr}>\n{summary_html}'
            )

        title_html = f'<p class="callout-title">{html.escape(title)}</p>\n' if title else ""
        return (
            f'<div class="callout callout-{kind_esc}" role="note" '
            f'data-callout="{orig_esc}">{title_html}'
        )

    def _render_callout_close(
        tokens: Sequence[Token], idx: int, options: Any, env: dict[str, Any]
    ) -> str:
        tag = tokens[idx].tag or "div"
        return f"</{tag}>\n"

    def _render_container_raw_open(
        tokens: Sequence[Token], idx: int, options: Any, env: dict[str, Any]
    ) -> str:
        return '<div class="container-raw">\n'

    def _render_container_raw_close(
        tokens: Sequence[Token], idx: int, options: Any, env: dict[str, Any]
    ) -> str:
        return "</div>\n"

    def _render_tabs_open(
        tokens: Sequence[Token], idx: int, options: Any, env: dict[str, Any]
    ) -> str:
        return '<div class="tabs" data-tabs>\n'

    def _render_tabs_close(
        tokens: Sequence[Token], idx: int, options: Any, env: dict[str, Any]
    ) -> str:
        return "</div>\n"

    def _render_tabs_list_open(
        tokens: Sequence[Token], idx: int, options: Any, env: dict[str, Any]
    ) -> str:
        return '<div class="tabs-list" role="tablist">\n'

    def _render_tabs_list_close(
        tokens: Sequence[Token], idx: int, options: Any, env: dict[str, Any]
    ) -> str:
        return "</div>\n"

    def _render_tab_button(
        tokens: Sequence[Token], idx: int, options: Any, env: dict[str, Any]
    ) -> str:
        meta = tokens[idx].meta or {}
        tab_id = html.escape(str(meta.get("tab_id", "")), quote=True)
        panel_id = html.escape(str(meta.get("panel_id", "")), quote=True)
        selected = "true" if meta.get("selected") else "false"
        tabindex = "0" if meta.get("selected") else "-1"
        label_html = html.escape(str(meta.get("label", "")))
        return (
            f'<button class="tab" type="button" role="tab" id="{tab_id}" '
            f'aria-controls="{panel_id}" aria-selected="{selected}" '
            f'tabindex="{tabindex}">{label_html}</button>\n'
        )

    def _render_tab_panel_open(
        tokens: Sequence[Token], idx: int, options: Any, env: dict[str, Any]
    ) -> str:
        meta = tokens[idx].meta or {}
        tab_id = html.escape(str(meta.get("tab_id", "")), quote=True)
        panel_id = html.escape(str(meta.get("panel_id", "")), quote=True)
        label_attr = html.escape(str(meta.get("label", "")), quote=True)
        return (
            f'<div class="tab-panel" role="tabpanel" id="{panel_id}" '
            f'aria-labelledby="{tab_id}" data-label="{label_attr}">\n'
        )

    def _render_tab_panel_close(
        tokens: Sequence[Token], idx: int, options: Any, env: dict[str, Any]
    ) -> str:
        return "</div>\n"

    def _render_table_open(
        tokens: Sequence[Token], idx: int, options: Any, env: dict[str, Any]
    ) -> str:
        inner = (
            str(orig_table_open(tokens, idx, options, env))
            if orig_table_open is not None
            else md.renderer.renderToken(tokens, idx, options, env)
        )
        return f'<div class="table-wrap">\n{inner}'

    def _render_table_close(
        tokens: Sequence[Token], idx: int, options: Any, env: dict[str, Any]
    ) -> str:
        inner = (
            str(orig_table_close(tokens, idx, options, env))
            if orig_table_close is not None
            else md.renderer.renderToken(tokens, idx, options, env)
        )
        return f"{inner}</div>\n"

    fence_renderer = _make_fence_renderer(
        mermaid_enabled=config.mermaid,
        math_enabled=config.math.enabled,
        max_highlight_bytes=config.max_highlight_bytes,
    )

    def _render_fence_rule(
        tokens: Sequence[Token], idx: int, options: Any, env: dict[str, Any]
    ) -> str:
        return str(fence_renderer(md.renderer, tokens, idx, options, env))

    def _render_toc_inline(
        _tokens: Sequence[Token], _idx: int, options: Any, env: dict[str, Any]
    ) -> str:
        return build_inline_toc_html(
            env.get("headings", ()),
            env.get("toc_depth", options.get("md2site_toc_depth", (2, 3))),
        )

    def _render_math_inline(
        tokens: Sequence[Token], idx: int, options: Any, env: dict[str, Any]
    ) -> str:
        return (
            f'<span class="math math-inline">{html.escape(tokens[idx].content, quote=False)}</span>'
        )

    def _render_math_display(
        tokens: Sequence[Token], idx: int, options: Any, env: dict[str, Any]
    ) -> str:
        tex_html = html.escape(tokens[idx].content, quote=False)
        return f'<div class="math math-display">{tex_html}</div>\n'

    md.renderer.rules["heading_open"] = _render_heading_open
    md.renderer.rules["heading_close"] = _render_heading_close
    md.renderer.rules["callout_open"] = _render_callout_open
    md.renderer.rules["callout_close"] = _render_callout_close
    md.renderer.rules["container_raw_open"] = _render_container_raw_open
    md.renderer.rules["container_raw_close"] = _render_container_raw_close
    md.renderer.rules["tabs_open"] = _render_tabs_open
    md.renderer.rules["tabs_close"] = _render_tabs_close
    md.renderer.rules["tabs_list_open"] = _render_tabs_list_open
    md.renderer.rules["tabs_list_close"] = _render_tabs_list_close
    md.renderer.rules["tab_button"] = _render_tab_button
    md.renderer.rules["tab_panel_open"] = _render_tab_panel_open
    md.renderer.rules["tab_panel_close"] = _render_tab_panel_close
    md.renderer.rules["table_open"] = _render_table_open
    md.renderer.rules["table_close"] = _render_table_close
    md.renderer.rules["fence"] = _render_fence_rule
    md.renderer.rules["toc_inline"] = _render_toc_inline
    md.renderer.rules["math_inline"] = _render_math_inline
    md.renderer.rules["math_display"] = _render_math_display
    md.renderer.rules["s_open"] = lambda _t, _i, _o, _e: "<del>"
    md.renderer.rules["s_close"] = lambda _t, _i, _o, _e: "</del>"

    return md


def _offset_token_maps(tokens: Sequence[Token], offset: int) -> bool:
    """Shift top-level token ``.map`` line ranges by ``offset`` and detect Mermaid fences."""
    has_mermaid = False
    for token in tokens:
        if offset and token.map is not None:
            token.map = [token.map[0] + offset, token.map[1] + offset]
        if token.type == "fence" and parse_fence_info(token.info).lang.lower() == "mermaid":
            has_mermaid = True
    return has_mermaid


def _extract_plain_text(tokens: Sequence[Token]) -> str:
    """Extract collapsed plain text for search, dropping code fences and HTML."""
    chunks: list[str] = []
    for token in tokens:
        if token.type == "callout_open":
            callout_title = token.meta.get("title")
            if callout_title:
                cleaned_title = " ".join(str(callout_title).split())
                if cleaned_title:
                    chunks.append(cleaned_title)
            continue
        if token.type == "tabs_open":
            for tab_lbl in token.meta.get("labels", ()):
                cleaned_lbl = " ".join(str(tab_lbl).split())
                if cleaned_lbl:
                    chunks.append(cleaned_lbl)
            continue
        if token.type != "inline":
            continue
        if token.children:
            inline_parts: list[str] = []
            for child in token.children:
                ctype = child.type
                if ctype in ("text", "code_inline"):
                    inline_parts.append(child.content)
                elif ctype in ("softbreak", "hardbreak"):
                    inline_parts.append(" ")
                elif ctype == "image" and child.content:
                    inline_parts.append(child.content)
            text = " ".join("".join(inline_parts).split())
            if text:
                chunks.append(text)
        else:
            text = " ".join(token.content.split())
            if text:
                chunks.append(text)
    return " ".join(chunks)


class _AnchorHTMLParser(HTMLParser):
    """Linear single-pass extractor for ``id`` and ``name`` attributes on HTML start tags."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        _ = tag
        for attr_name, attr_val in attrs:
            if attr_val and attr_name in ("id", "name"):
                source = "html_id" if attr_name == "id" else "html_name"
                self.found.append((attr_val, source))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)


def extract_html_anchor_ids(raw_html: str, *, max_bytes: int = 262_144) -> list[tuple[str, str]]:
    """Extract ``(id_value, source)`` pairs from raw HTML in bounded O(N) time.

    Handles double/single/unquoted attributes, HTML entities, and case-insensitive
    attribute names (``id``, ``name``) while preserving anchor ID casing and skipping
    comments, CDATA sections, and script/style bodies.
    """
    if not raw_html:
        return []
    lower = raw_html.lower()
    if "id" not in lower and "name" not in lower:
        return []
    bounded = raw_html[:max_bytes] if len(raw_html) > max_bytes else raw_html
    parser = _AnchorHTMLParser()
    parser.feed(bounded)
    parser.close()
    return parser.found


def extract_page_anchors(
    page: Page,
    *,
    allow_html: bool = True,
    max_html_bytes: int = 262_144,
) -> list[tuple[str, str]]:
    """Collect all ``(anchor_id, source)`` pairs defined on a parsed page."""
    anchors: list[tuple[str, str]] = [(h.id, "heading") for h in page.headings if h.id]
    remaining_html = max_html_bytes

    def _consume_html(snippet: str) -> None:
        nonlocal remaining_html
        if not allow_html or remaining_html <= 0 or not snippet:
            return
        chunk = snippet[:remaining_html] if len(snippet) > remaining_html else snippet
        remaining_html -= len(chunk)
        anchors.extend(extract_html_anchor_ids(chunk, max_bytes=len(chunk)))

    for tok in page.tokens:
        ttype = tok.type
        if ttype == "footnote_open":
            fn_idx = tok.meta.get("id")
            if isinstance(fn_idx, int):
                anchors.append((f"fn{fn_idx + 1}", "footnote"))
        elif ttype == "html_block":
            _consume_html(tok.content)
        elif ttype not in ("heading_open", "fence", "code_block") and tok.attrs:
            explicit_id = tok.attrs.get("id")
            if isinstance(explicit_id, str) and explicit_id:
                anchors.append((explicit_id, "attr_id"))

        if ttype == "inline" and tok.children:
            for child in tok.children:
                ctype = child.type
                if ctype == "footnote_ref":
                    fn_idx = child.meta.get("id")
                    sub_idx = child.meta.get("subId", 0)
                    if isinstance(fn_idx, int) and isinstance(sub_idx, int):
                        suffix = "" if sub_idx == 0 else f":{sub_idx}"
                        anchors.append((f"fnref{fn_idx + 1}{suffix}", "footnote"))
                elif ctype == "html_inline":
                    _consume_html(child.content)
                elif child.attrs and ctype not in ("code_inline", "text"):
                    explicit_id = child.attrs.get("id")
                    if isinstance(explicit_id, str) and explicit_id:
                        anchors.append((explicit_id, "attr_id"))

    return anchors


def parse(
    page: Page,
    text: str,
    engine: MarkdownIt,
    *,
    body_line_offset: int | None = None,
) -> None:
    """Parse ``text`` into ``page.tokens``, ``page.headings``, and ``page.text``."""
    if body_line_offset is None:
        max_fm_bytes = int(engine.options.get("md2site_max_front_matter_bytes", 262144))
        fm_parser = str(engine.options.get("md2site_frontmatter_parser", "builtin"))
        _, body, offset, _ = split_front_matter(text, max_bytes=max_fm_bytes, parser=fm_parser)
    else:
        body = text
        offset = body_line_offset

    page_rel_str = page.rel.as_posix()
    env: dict[str, Any] = {
        "headings": [],
        "heading_diagnostics": [],
        "block_diagnostics": [],
        "page_rel": page_rel_str,
    }
    tokens = engine.parse(body, env)
    has_mermaid = _offset_token_maps(tokens, offset) and bool(
        engine.options.get("md2site_mermaid", True)
    )

    page.tokens = tokens
    page.headings = env["headings"]
    page.text = _extract_plain_text(tokens)

    parse_diags: list[Diagnostic] = []
    for line_no, hid in env.get("heading_diagnostics", []):
        parse_diags.append(
            Diagnostic(
                level="warning",
                code=MD2S013,
                file=page_rel_str,
                line=line_no + offset,
                message=(
                    f"Duplicate explicit heading id '#{hid}' (keeping first; assigned auto slug)"
                ),
                target=hid,
            )
        )
    for line_no, code, message, target in env.get("block_diagnostics", []):
        parse_diags.append(
            Diagnostic(
                level="warning",
                code=code,
                file=page_rel_str,
                line=line_no + offset,
                message=message,
                target=target,
            )
        )
    if parse_diags:
        page.meta["_parse_diagnostics"] = parse_diags
    else:
        page.meta.pop("_parse_diagnostics", None)
    if has_mermaid:
        page.meta["_has_mermaid"] = True
    else:
        page.meta.pop("_has_mermaid", None)
    if env.get("_md2s_has_valid_math") and bool(engine.options.get("md2site_math", True)):
        page.meta["_has_math"] = True
    else:
        page.meta.pop("_has_math", None)


def render(page: Page, engine: MarkdownIt) -> str:
    """Render ``page.tokens`` to HTML without mutating tokens or page state."""
    env: dict[str, Any] = {
        "headings": page.headings,
        "toc_depth": engine.options.get("md2site_toc_depth", (2, 3)),
    }
    return str(engine.renderer.render(page.tokens, engine.options, env))


def _validate_pygments_style(name: str, role: str) -> None:
    try:
        get_style_by_name(name)
    except ClassNotFound as exc:
        valid_sample = ", ".join(sorted(get_all_styles())[:8])
        raise ConfigError(
            f"Invalid Pygments style {name!r} for '{role}'. "
            f"Valid styles include: {valid_sample}, ..."
        ) from exc


def pygments_css(light: str, dark: str) -> str:
    """Return scoped Pygments CSS rules for light and dark themes."""
    _validate_pygments_style(light, "theme.code_theme_light")
    _validate_pygments_style(dark, "theme.code_theme_dark")

    light_defs = HtmlFormatter(style=light).get_style_defs('[data-theme="light"] .highlight')
    dark_defs = HtmlFormatter(style=dark).get_style_defs('[data-theme="dark"] .highlight')

    light_lines = [line for line in light_defs.splitlines() if line.startswith("[data-theme=")]
    dark_lines = [line for line in dark_defs.splitlines() if line.startswith("[data-theme=")]

    return "\n".join(
        [
            "pre { line-height: 125%; }",
            *light_lines,
            *dark_lines,
            "",
        ]
    )
