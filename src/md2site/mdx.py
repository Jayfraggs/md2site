"""Bounded, deterministic MDX-lite preprocessor (outside JS evaluation)."""

from __future__ import annotations

import html
import textwrap
from dataclasses import dataclass, field

from md2site.diagnostics_catalog import MD2S016
from md2site.model import Diagnostic

MAX_ESM_LINES = 10_000
MAX_JSX_TAG_CHARS = 8_192
MAX_COMPONENT_DEPTH = 20
MAX_PROP_LEN = 200
_SAFE_ATTR_BLOCKED = frozenset({"style", "href", "src", "srcdoc"})


@dataclass(frozen=True, slots=True)
class MdxPreprocessResult:
    """Output of MDX preprocessing plus summary diagnostics."""

    text: str
    components: tuple[str, ...]
    had_esm: bool
    first_line: int | None
    diagnostics: tuple[Diagnostic, ...]
    trusted_tags: tuple[str, ...] = ()


def _fence_opener(line: str) -> tuple[str, int] | None:
    s = line.lstrip()
    if len(s) < 3 or s[0] not in ("`", "~"):
        return None
    ch = s[0]
    n = 0
    while n < len(s) and s[n] == ch:
        n += 1
    if n >= 3:
        if ch == "`" and "`" in s[n:]:
            return None
        return ch, n
    return None


def _is_fence_closer(line: str, fence_char: str, fence_len: int) -> bool:
    s = line.lstrip()
    if not s or s[0] != fence_char:
        return False
    n = 0
    while n < len(s) and s[n] == fence_char:
        n += 1
    return n >= fence_len and not s[n:].strip()


def _looks_like_esm_start(line: str) -> bool:
    """Return True if a non-fenced line starts a top-level JS import or export."""
    if not line or line[0].isspace():
        return False
    if line.startswith("import"):
        if len(line) == 6 or line[6] not in (" ", "\t", "{", "*", "'", '"'):
            return False
        rest = line[6:].lstrip()
        if rest.startswith(('"', "'", "{", "*", "type ")):
            return True
        # Require JS import shape (`import X from '...'`) so English prose isn't dropped
        return " from " in line or "\tfrom " in line
    if line.startswith("export"):
        if len(line) == 6 or line[6] not in (" ", "\t", "{", "*"):
            return False
        rest = line[6:].lstrip()
        return rest.startswith(
            (
                "default",
                "const ",
                "let ",
                "var ",
                "function ",
                "async ",
                "class ",
                "type ",
                "interface ",
                "{",
                "*",
            )
        )
    return False


def _advance_js_balance(
    line: str,
    depth: int,
    in_block_comment: bool,
    quote_char: str,
) -> tuple[int, bool, str, bool]:
    """Scan one JS line linearly for bracket balance, quotes, comments, and trailing code."""
    i = 0
    n = len(line)
    last_non_ws = ""
    while i < n:
        ch = line[i]
        if in_block_comment:
            if ch == "*" and i + 1 < n and line[i + 1] == "/":
                in_block_comment = False
                i += 2
                continue
            i += 1
            continue

        if quote_char:
            if ch == "\\":
                i += 2
                continue
            if ch == quote_char:
                quote_char = ""
                last_non_ws = ch
            i += 1
            continue

        if ch in ("'", '"', "`"):
            quote_char = ch
            last_non_ws = ch
            i += 1
            continue

        if ch == "/" and i + 1 < n:
            nxt = line[i + 1]
            if nxt == "/":
                break
            if nxt == "*":
                in_block_comment = True
                i += 2
                continue

        if ch in ("{", "[", "("):
            depth += 1
            last_non_ws = ch
        elif ch in ("}", "]", ")"):
            depth -= 1
            last_non_ws = ch
        elif not ch.isspace():
            last_non_ws = ch
        i += 1

    ends_cleanly = (
        depth == 0
        and not in_block_comment
        and (not quote_char)
        and last_non_ws not in (",", "=", "+", "-", "*", "/", "(", "[", "{", ">", ":")
    )
    if last_non_ws == ";":
        ends_cleanly = depth == 0 and not in_block_comment and not quote_char
    return depth, in_block_comment, quote_char, ends_cleanly


def _strip_top_level_esm(
    text: str,
    file_rel: str,
) -> tuple[str, bool, int | None, list[Diagnostic]]:
    """Strip single- and multi-line top-level import/export blocks outside fences."""
    lines = text.splitlines(keepends=True)
    out: list[str] = []
    diags: list[Diagnostic] = []
    had_esm = False
    first_esm_line: int | None = None

    in_fence = False
    fence_char = ""
    fence_len = 0

    i = 0
    total = len(lines)
    while i < total:
        raw_line = lines[i]
        if in_fence:
            out.append(raw_line)
            if _is_fence_closer(raw_line, fence_char, fence_len):
                in_fence = False
                fence_char = ""
                fence_len = 0
            i += 1
            continue

        opener = _fence_opener(raw_line)
        if opener is not None:
            in_fence = True
            fence_char, fence_len = opener
            out.append(raw_line)
            i += 1
            continue

        stripped_no_nl = raw_line.rstrip("\r\n")
        if _looks_like_esm_start(stripped_no_nl):
            start_idx = i
            depth = 0
            in_comment = False
            quote_char = ""
            lines_consumed = 0
            terminated = False
            while i < total and lines_consumed < MAX_ESM_LINES:
                cur_line = lines[i].rstrip("\r\n")
                depth, in_comment, quote_char, ends_cleanly = _advance_js_balance(
                    cur_line, depth, in_comment, quote_char
                )
                lines_consumed += 1
                i += 1
                if ends_cleanly:
                    terminated = True
                    break

            if terminated:
                had_esm = True
                if first_esm_line is None:
                    first_esm_line = start_idx + 1
                for idx_k in range(start_idx, i):
                    nl = "\n" if lines[idx_k].endswith("\n") else ""
                    out.append(nl)
            else:
                # Unterminated/capped statement: keep original text verbatim and emit MD2S016
                for idx_k in range(start_idx, i):
                    out.append(lines[idx_k])
                diags.append(
                    Diagnostic(
                        level="info",
                        code=MD2S016,
                        file=file_rel,
                        line=start_idx + 1,
                        message="Unterminated top-level import/export in MDX file (kept literal)",
                    )
                )
            continue

        out.append(raw_line)
        i += 1

    return "".join(out), had_esm, first_esm_line, diags


def _is_ident_start(ch: str) -> bool:
    return "A" <= ch <= "Z"


def _is_ident_char(ch: str) -> bool:
    return ch.isalnum() or ch in ("_", ".", "-")


def _sanitize_component_name(name: str) -> str:
    cleaned = "".join(ch for ch in name if ch.isalnum() or ch in (".", "_", "-"))
    return cleaned or "Component"


def _sanitize_prop_name(raw_name: str) -> str | None:
    low = raw_name.lower()
    if not low or low.startswith("on") or low in _SAFE_ATTR_BLOCKED:
        return None
    if not all(ch.isalnum() or ch in ("-", "_") for ch in low):
        return None
    return low


@dataclass(frozen=True, slots=True)
class _ParsedTag:
    end_pos: int
    name: str
    is_closing: bool
    is_self_closing: bool
    props: tuple[tuple[str, str], ...]


def _scan_jsx_tag(src: str, pos: int) -> _ParsedTag | None:
    """Linear-time JSX component/fragment tag scanner starting at ``src[pos] == '<'``."""
    n = len(src)
    if pos >= n or src[pos] != "<":
        return None
    limit = min(n, pos + MAX_JSX_TAG_CHARS)

    # Fragment opener <> or closer </>
    if pos + 1 < limit and src[pos + 1] == ">":
        return _ParsedTag(pos + 2, "", False, False, ())
    if pos + 2 < limit and src[pos + 1] == "/" and src[pos + 2] == ">":
        return _ParsedTag(pos + 3, "", True, False, ())

    cur = pos + 1
    if cur < limit and src[cur] == "/":
        cur += 1
        if cur >= limit or not _is_ident_start(src[cur]):
            return None
        name_start = cur
        while cur < limit and _is_ident_char(src[cur]):
            cur += 1
        name = src[name_start:cur]
        while cur < limit and src[cur].isspace():
            cur += 1
        if cur < limit and src[cur] == ">":
            return _ParsedTag(cur + 1, name, True, False, ())
        return None

    if cur >= limit or not _is_ident_start(src[cur]):
        return None
    name_start = cur
    while cur < limit and _is_ident_char(src[cur]):
        cur += 1
    name = src[name_start:cur]
    if cur < limit and not (src[cur].isspace() or src[cur] in (">", "/")):
        return None

    props: list[tuple[str, str]] = []
    while cur < limit:
        while cur < limit and src[cur].isspace():
            cur += 1
        if cur >= limit:
            return None
        if src[cur] == ">":
            return _ParsedTag(cur + 1, name, False, False, tuple(props))
        if src[cur] == "/" and cur + 1 < limit and src[cur + 1] == ">":
            return _ParsedTag(cur + 2, name, False, True, tuple(props))

        # Parse attribute name or spread {...expr}
        if src[cur] == "{":
            brace_depth = 1
            cur += 1
            q = ""
            while cur < limit and brace_depth > 0:
                c = src[cur]
                if q:
                    if c == "\\":
                        cur += 2
                        continue
                    if c == q:
                        q = ""
                else:
                    if c in ("'", '"', "`"):
                        q = c
                    elif c == "{":
                        brace_depth += 1
                    elif c == "}":
                        brace_depth -= 1
                cur += 1
            if brace_depth > 0:
                return None
            continue

        attr_start = cur
        while cur < limit and (src[cur].isalnum() or src[cur] in ("_", "-", ":", ".")):
            cur += 1
        if cur == attr_start:
            return None
        attr_name = src[attr_start:cur]

        while cur < limit and src[cur].isspace():
            cur += 1
        if cur < limit and src[cur] == "=":
            cur += 1
            while cur < limit and src[cur].isspace():
                cur += 1
            if cur >= limit:
                return None
            if src[cur] in ('"', "'"):
                qchar = src[cur]
                cur += 1
                val_start = cur
                while cur < limit and src[cur] != qchar:
                    if src[cur] == "\\":
                        cur += 2
                        continue
                    cur += 1
                if cur >= limit:
                    return None
                raw_val = src[val_start:cur]
                cur += 1
                safe_prop = _sanitize_prop_name(attr_name)
                if safe_prop is not None:
                    props.append((safe_prop, raw_val[:MAX_PROP_LEN]))
            elif src[cur] == "{":
                brace_depth = 1
                cur += 1
                q = ""
                while cur < limit and brace_depth > 0:
                    c = src[cur]
                    if q:
                        if c == "\\":
                            cur += 2
                            continue
                        if c == q:
                            q = ""
                    else:
                        if c in ("'", '"', "`"):
                            q = c
                        elif c == "{":
                            brace_depth += 1
                        elif c == "}":
                            brace_depth -= 1
                    cur += 1
                if brace_depth > 0:
                    return None
            else:
                val_start = cur
                while cur < limit and not src[cur].isspace() and src[cur] not in (">", "/"):
                    cur += 1

    return None


def _props_to_data_attrs(props: tuple[tuple[str, str], ...]) -> str:
    if not props:
        return ""
    seen: dict[str, str] = {}
    for pname, pval in props:
        seen[pname] = pval
    parts: list[str] = []
    for pname, pval in seen.items():
        escaped = html.escape(pval, quote=True)
        parts.append(f' data-prop-{pname}="{escaped}"')
    return "".join(parts)


def _line_is_standalone(src: str, start: int, end: int) -> bool:
    line_start = src.rfind("\n", 0, start) + 1
    if src[line_start:start].strip():
        return False
    line_end = src.find("\n", end)
    tail = src[end:] if line_end == -1 else src[end:line_end]
    return not tail.strip()


def _preindex_jsx_and_braces(
    src: str,
) -> tuple[dict[int, tuple[int, int]], dict[int, int]]:
    """Pre-index matching ``(jsx_close_map, simple_brace_map)`` in one ``O(N)`` pass.

    Maps each opening JSX tag's ``end_pos`` to ``(close_start, close_end)``,
    and each unquoted ``{`` index to its matching ``}`` end index (within
    ``MAX_JSX_TAG_CHARS``). Eliminates quadratic scans on pathological unclosed
    tags or braces (e.g. ``"<A>" * N`` or ``"{" * N``).
    """
    n = len(src)
    jsx_closes: dict[int, tuple[int, int]] = {}
    brace_closes: dict[int, int] = {}
    tag_stacks: dict[str, list[int]] = {}
    brace_stack: list[int] = []

    pos = 0
    in_fence = False
    fence_char = ""
    fence_len = 0

    while pos < n:
        if pos == 0 or src[pos - 1] == "\n":
            line_end = src.find("\n", pos)
            line = src[pos:] if line_end == -1 else src[pos:line_end]
            if in_fence:
                if _is_fence_closer(line, fence_char, fence_len):
                    in_fence = False
                    fence_char = ""
                    fence_len = 0
                pos = n if line_end == -1 else line_end + 1
                continue
            opener = _fence_opener(line)
            if opener is not None:
                in_fence = True
                fence_char, fence_len = opener
                pos = n if line_end == -1 else line_end + 1
                continue

        if in_fence:
            pos += 1
            continue

        ch = src[pos]
        if ch == "`":
            tick_len = 1
            while pos + tick_len < n and src[pos + tick_len] == "`":
                tick_len += 1
            tick = "`" * tick_len
            close_tick = src.find(tick, pos + tick_len)
            if close_tick != -1 and "\n" not in src[pos + tick_len : close_tick]:
                pos = close_tick + tick_len
                continue
            pos += tick_len
            continue

        if ch == "{":
            if src.startswith("{/*", pos):
                c_end = src.find("*/}", pos + 3)
                if c_end != -1:
                    pos = c_end + 3
                    continue
            brace_stack.append(pos)
            pos += 1
            continue

        if ch == "}":
            if brace_stack:
                open_pos = brace_stack.pop()
                if pos + 1 - open_pos <= MAX_JSX_TAG_CHARS:
                    brace_closes[open_pos] = pos + 1
            pos += 1
            continue

        if ch == "<":
            parsed = _scan_jsx_tag(src, pos)
            if parsed is not None:
                if parsed.is_closing:
                    st = tag_stacks.get(parsed.name)
                    if st:
                        open_end = st.pop()
                        jsx_closes[open_end] = (pos, parsed.end_pos)
                elif not parsed.is_self_closing:
                    tag_stacks.setdefault(parsed.name, []).append(parsed.end_pos)
                pos = parsed.end_pos
                continue

        pos += 1

    return jsx_closes, brace_closes


@dataclass
class _MdxState:
    components: list[str]
    seen_comp: set[str]
    first_line: int | None
    tab_group_seq: int = 0
    trusted_tags: list[str] = field(default_factory=list)

    def record(self, name: str, line_no: int) -> None:
        if name and name not in self.seen_comp:
            self.seen_comp.add(name)
            self.components.append(name)
        if self.first_line is None or line_no < self.first_line:
            self.first_line = line_no


def _render_tabs_block(
    inner: str,
    state: _MdxState,
    base_line: int,
    depth: int,
) -> str:
    """Convert a Docusaurus ``<Tabs>`` container into md2site's accessible tabs HTML."""
    items: list[tuple[str, str, int]] = []
    pos = 0
    n = len(inner)
    cur_line = base_line
    jsx_closes, _ = _preindex_jsx_and_braces(inner)

    while pos < n:
        ch = inner[pos]
        if ch == "<":
            parsed = _scan_jsx_tag(inner, pos)
            if parsed is not None and not parsed.is_closing and parsed.name == "TabItem":
                state.record("TabItem", cur_line)
                if parsed.is_self_closing:
                    props_dict = dict(parsed.props)
                    label = (
                        props_dict.get("label")
                        or props_dict.get("value")
                        or f"Tab {len(items) + 1}"
                    )
                    items.append((label, "", cur_line))
                    cur_line += inner[pos : parsed.end_pos].count("\n")
                    pos = parsed.end_pos
                    continue
                close_bounds = jsx_closes.get(parsed.end_pos)
                if close_bounds is not None:
                    c_start, c_end = close_bounds
                    props_dict = dict(parsed.props)
                    label = (
                        props_dict.get("label")
                        or props_dict.get("value")
                        or f"Tab {len(items) + 1}"
                    )
                    raw_body = inner[parsed.end_pos : c_start]
                    body_line = cur_line + inner[pos : parsed.end_pos].count("\n")
                    items.append((label, raw_body, body_line))
                    cur_line += inner[pos:c_end].count("\n")
                    pos = c_end
                    continue
        if ch == "\n":
            cur_line += 1
        pos += 1

    if not items:
        return inner

    group_idx = state.tab_group_seq
    state.tab_group_seq += 1

    buttons: list[str] = []
    panels: list[str] = []
    state.trusted_tags.append('<div class="tabs" data-tabs>')
    state.trusted_tags.append('<div class="tabs-list" role="tablist">')
    for idx, (label, raw_body, body_line) in enumerate(items):
        tab_id = f"mdx-tabs-{group_idx}-tab-{idx}"
        panel_id = f"mdx-tabs-{group_idx}-panel-{idx}"
        selected = "true" if idx == 0 else "false"
        tabindex = "0" if idx == 0 else "-1"
        esc_label_attr = html.escape(label, quote=True)
        esc_label_html = html.escape(label, quote=False)
        btn_html = (
            f'<button class="tab" type="button" role="tab" id="{tab_id}" '
            f'aria-controls="{panel_id}" aria-selected="{selected}" '
            f'tabindex="{tabindex}">{esc_label_html}</button>'
        )
        buttons.append(btn_html)
        state.trusted_tags.append(btn_html)
        dedented = textwrap.dedent(raw_body).strip("\n")
        processed_body = _transform_mdx_body(dedented, state, base_line=body_line, depth=depth + 1)
        panel_open = (
            f'<div class="tab-panel" role="tabpanel" id="{panel_id}" '
            f'aria-labelledby="{tab_id}" data-label="{esc_label_attr}">'
        )
        state.trusted_tags.append(panel_open)
        panels.append(f"{panel_open}\n\n{processed_body}\n\n</div>")

    return (
        '\n<div class="tabs" data-tabs>\n'
        '<div class="tabs-list" role="tablist">\n'
        + "\n".join(buttons)
        + "\n</div>\n"
        + "\n".join(panels)
        + "\n</div>\n"
    )


def _transform_mdx_body(
    src: str,
    state: _MdxState,
    *,
    base_line: int = 1,
    depth: int = 0,
) -> str:
    """Linearly rewrite JSX components and comments while preserving Markdown and code."""
    if not src or ("}" not in src and "/>" not in src and "</" not in src):
        return src
    out: list[str] = []
    pos = 0
    n = len(src)
    cur_line = base_line
    in_fence = False
    fence_char = ""
    fence_len = 0
    jsx_closes, brace_closes = _preindex_jsx_and_braces(src)

    while pos < n:
        at_line_start = pos == 0 or src[pos - 1] == "\n"
        if at_line_start:
            line_end = src.find("\n", pos)
            line = src[pos:] if line_end == -1 else src[pos:line_end]
            if in_fence:
                out.append(line if line_end == -1 else line + "\n")
                if _is_fence_closer(line, fence_char, fence_len):
                    in_fence = False
                    fence_char = ""
                    fence_len = 0
                cur_line += 1
                pos = n if line_end == -1 else line_end + 1
                continue
            opener = _fence_opener(line)
            if opener is not None:
                in_fence = True
                fence_char, fence_len = opener
                out.append(line if line_end == -1 else line + "\n")
                cur_line += 1
                pos = n if line_end == -1 else line_end + 1
                continue

        ch = src[pos]
        # Inline backtick spans untouched
        if ch == "`":
            tick_len = 1
            while pos + tick_len < n and src[pos + tick_len] == "`":
                tick_len += 1
            tick = "`" * tick_len
            close_tick = src.find(tick, pos + tick_len)
            if close_tick != -1 and "\n" not in src[pos + tick_len : close_tick]:
                span = src[pos : close_tick + tick_len]
                out.append(span)
                pos = close_tick + tick_len
                continue
            out.append(tick)
            pos += tick_len
            continue

        # MDX {/* ... */} comments removed preserving line count; {expr} stays literal
        if ch == "{":
            if src.startswith("{/*", pos):
                c_end = src.find("*/}", pos + 3)
                if c_end != -1:
                    nl_count = src[pos : c_end + 3].count("\n")
                    if nl_count:
                        out.append("\n" * nl_count)
                        cur_line += nl_count
                    pos = c_end + 3
                    continue
            brace_end = brace_closes.get(pos)
            if brace_end is not None:
                expr = src[pos:brace_end]
                if "<" in expr or ">" in expr:
                    expr = html.escape(expr, quote=False)
                out.append(expr)
                cur_line += expr.count("\n")
                pos = brace_end
                continue
            expr_limit = min(n, pos + MAX_JSX_TAG_CHARS)
            if src.find("}", pos + 1, expr_limit) != -1 and any(
                q_ch in src[pos + 1 : expr_limit] for q_ch in ("'", '"', "`")
            ):
                b_depth = 1
                j = pos + 1
                q = ""
                while j < expr_limit and b_depth > 0:
                    ec = src[j]
                    if q:
                        if ec == "\\":
                            j += 2
                            continue
                        if ec == q:
                            q = ""
                    else:
                        if ec in ("'", '"', "`"):
                            q = ec
                        elif ec == "{":
                            b_depth += 1
                        elif ec == "}":
                            b_depth -= 1
                    j += 1
                if b_depth == 0:
                    expr = src[pos:j]
                    if "<" in expr or ">" in expr:
                        expr = html.escape(expr, quote=False)
                    out.append(expr)
                    cur_line += expr.count("\n")
                    pos = j
                    continue
            out.append("{")
            pos += 1
            continue

        if ch == "<":
            parsed = _scan_jsx_tag(src, pos)
            if parsed is not None and not parsed.is_closing:
                if depth >= MAX_COMPONENT_DEPTH:
                    # Depth cap reached: escape opening bracket safely
                    out.append("&lt;")
                    pos += 1
                    continue

                if parsed.is_self_closing:
                    state.record(parsed.name, cur_line)
                    comp_attr = html.escape(_sanitize_component_name(parsed.name), quote=True)
                    props_str = _props_to_data_attrs(parsed.props)
                    tag = "div" if _line_is_standalone(src, pos, parsed.end_pos) else "span"
                    tag_html = (
                        f'<{tag} class="mdx-component" '
                        f'data-component="{comp_attr}"{props_str}></{tag}>'
                    )
                    state.trusted_tags.append(tag_html)
                    out.append(tag_html)
                    cur_line += src[pos : parsed.end_pos].count("\n")
                    pos = parsed.end_pos
                    continue

                close_bounds = jsx_closes.get(parsed.end_pos)
                if close_bounds is not None:
                    c_start, c_end = close_bounds
                    raw_inner = src[parsed.end_pos : c_start]
                    if parsed.name == "":
                        inner_proc = _transform_mdx_body(
                            textwrap.dedent(raw_inner).strip("\n"),
                            state,
                            base_line=cur_line,
                            depth=depth + 1,
                        )
                        if _line_is_standalone(src, pos, c_end) or "\n" in raw_inner:
                            state.trusted_tags.append('<div class="mdx-fragment">')
                            out.append(f'\n<div class="mdx-fragment">\n\n{inner_proc}\n\n</div>\n')
                        else:
                            state.trusted_tags.append('<span class="mdx-fragment">')
                            out.append(f'<span class="mdx-fragment">{inner_proc}</span>')
                    elif parsed.name == "Tabs":
                        state.record("Tabs", cur_line)
                        out.append(_render_tabs_block(raw_inner, state, cur_line, depth))
                    else:
                        state.record(parsed.name, cur_line)
                        comp_attr = html.escape(_sanitize_component_name(parsed.name), quote=True)
                        props_str = _props_to_data_attrs(parsed.props)
                        is_block = "\n" in src[pos:c_end] or _line_is_standalone(src, pos, c_end)
                        dedented = textwrap.dedent(raw_inner).strip("\n") if is_block else raw_inner
                        inner_proc = _transform_mdx_body(
                            dedented,
                            state,
                            base_line=cur_line + src[pos : parsed.end_pos].count("\n"),
                            depth=depth + 1,
                        )
                        if is_block:
                            open_tag = (
                                f'<div class="mdx-component" '
                                f'data-component="{comp_attr}"{props_str}>'
                            )
                            state.trusted_tags.append(open_tag)
                            out.append(f"\n{open_tag}\n\n{inner_proc}\n\n</div>\n")
                        else:
                            open_tag = (
                                f'<span class="mdx-component" '
                                f'data-component="{comp_attr}"{props_str}>'
                            )
                            state.trusted_tags.append(open_tag)
                            out.append(f"{open_tag}{inner_proc}</span>")
                    cur_line += src[pos:c_end].count("\n")
                    pos = c_end
                    continue

        if ch == "\n":
            cur_line += 1
        out.append(ch)
        pos += 1

    return "".join(out)


def preprocess_mdx(
    body: str,
    file_rel: str,
    *,
    body_line_offset: int = 0,
) -> MdxPreprocessResult:
    """Preprocess an MDX document body into Markdown-ready text + ``MD2S016`` notice."""
    after_esm, had_esm, first_esm_line, esm_diags = _strip_top_level_esm(body, file_rel)
    state = _MdxState(components=[], seen_comp=set(), first_line=first_esm_line)
    transformed = _transform_mdx_body(after_esm, state, base_line=1, depth=0)

    diags = [
        Diagnostic(
            level=d.level,
            code=d.code,
            file=d.file,
            line=(d.line + body_line_offset) if d.line is not None else None,
            message=d.message,
            target=d.target,
        )
        for d in esm_diags
    ]
    if had_esm or state.components:
        parts: list[str] = []
        if had_esm:
            parts.append("ESM import/export")
        if state.components:
            parts.append("JSX components: " + ", ".join(state.components))
        notice_line = (state.first_line + body_line_offset) if state.first_line is not None else 1
        diags.append(
            Diagnostic(
                level="info",
                code=MD2S016,
                file=file_rel,
                line=notice_line,
                message=f"MDX preprocessing applied ({'; '.join(parts)})",
                target=", ".join(state.components) if state.components else "esm",
            )
        )

    return MdxPreprocessResult(
        text=transformed,
        components=tuple(state.components),
        had_esm=had_esm,
        first_line=(state.first_line + body_line_offset) if state.first_line else None,
        diagnostics=tuple(diags),
        trusted_tags=tuple(state.trusted_tags),
    )
