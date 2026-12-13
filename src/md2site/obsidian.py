"""Obsidian vault dialect support: block IDs, transclusion, and media embeds."""

from __future__ import annotations

import html
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote, unquote

from markdown_it import MarkdownIt
from markdown_it.rules_core import StateCore
from markdown_it.token import Token

from md2site.config import Config
from md2site.diagnostics import (
    MD2S003,
    MD2S006,
    MD2S013,
    MD2S016,
    MD2S017,
    Collector,
)
from md2site.ext_blocks import callout_kind_for
from md2site.frontmatter import split_front_matter
from md2site.includes import IncludeCache
from md2site.model import Diagnostic, Heading, Page
from md2site.paths import rel_url
from md2site.slug import _base_slug
from md2site.wikilinks import (
    EmbedIndex,
    WikilinkIndex,
    resolve_wikilink_embed,
    resolve_wikilink_page,
)

MAX_TRANSCLUSION_DEPTH = 5
_MAX_EMBED_DIM = 20_000

AUDIO_EXTS = frozenset({".mp3", ".ogg", ".wav", ".m4a", ".flac", ".aac", ".opus"})
VIDEO_EXTS = frozenset({".mp4", ".webm", ".ogv", ".mov"})
IMAGE_EXTS = frozenset(
    {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".avif", ".bmp", ".ico", ".tiff"}
)
PDF_EXT = ".pdf"
MEDIA_EXTS = AUDIO_EXTS | VIDEO_EXTS | IMAGE_EXTS | frozenset({PDF_EXT})


def _is_block_id_body(s: str) -> bool:
    return bool(s) and all(
        ("a" <= ch <= "z") or ("A" <= ch <= "Z") or ("0" <= ch <= "9") or ch == "-" for ch in s
    )


def strip_trailing_block_id_from_text(text: str) -> tuple[str, str] | None:
    """Split trailing ``^blockid`` from ``text``, returning ``(prefix, '^id')`` or ``None``."""
    if "^" not in text:
        return None
    trimmed = text.rstrip(" \t")
    if not trimmed:
        return None
    caret = trimmed.rfind("^")
    if caret == -1:
        return None
    bid = trimmed[caret + 1 :]
    if not _is_block_id_body(bid):
        return None
    if caret > 0 and trimmed[caret - 1] not in (" ", "\t", "\n"):
        return None
    prefix = trimmed[:caret].rstrip(" \t")
    return prefix, f"^{bid}"


def _strip_block_id_from_inline(inline_tok: Token) -> str | None:
    """Strip a trailing ``^blockid`` from ``inline_tok`` and return ``'^id'`` or ``None``."""
    children = inline_tok.children
    if not children:
        res = strip_trailing_block_id_from_text(inline_tok.content)
        if res is None:
            return None
        prefix, full_id = res
        inline_tok.content = prefix
        return full_id

    # Walk trailing empty text / softbreaks to inspect final text child.
    idx = len(children) - 1
    while idx >= 0 and children[idx].type == "text" and children[idx].content == "":
        idx -= 1
    if idx < 0 or children[idx].type != "text" or children[idx].markup != "":
        return None

    res = strip_trailing_block_id_from_text(children[idx].content)
    if res is None:
        return None
    prefix, full_id = res
    if prefix:
        children[idx].content = prefix
    else:
        del children[idx:]
        while children and children[-1].type in ("softbreak",):
            children.pop()
        if children and children[-1].type == "text":
            children[-1].content = children[-1].content.rstrip(" \t")
            if not children[-1].content:
                children.pop()

    # Keep inline.content synchronized for heading/plain-text consumers.
    c_res = strip_trailing_block_id_from_text(inline_tok.content)
    if c_res is not None:
        inline_tok.content = c_res[0].rstrip("\n")
    return full_id


def obsidian_heading_block_ids_rule(state: StateCore) -> None:
    """Extract trailing ``^blockid`` on headings before ``_headings_core_rule``."""
    tokens = state.tokens
    for idx, tok in enumerate(tokens):
        if tok.type != "heading_open":
            continue
        if idx + 1 < len(tokens) and tokens[idx + 1].type == "inline":
            bid = _strip_block_id_from_inline(tokens[idx + 1])
            if bid is not None and "_attr_id" not in tok.meta:
                tok.meta["_attr_id"] = bid


def _record_dup_block_diag(state: StateCore, tok: Token, bid: str) -> None:
    line_no = (tok.map[0] + 1) if tok.map is not None else 1
    diags: list[tuple[int, str, str, str | None]] = state.env.setdefault("block_diagnostics", [])
    diags.append(
        (
            line_no,
            MD2S013,
            f"Duplicate block id '#{bid}' (keeping first)",
            bid,
        )
    )


def _find_matching_close(tokens: list[Token], open_idx: int) -> int:
    open_type = tokens[open_idx].type
    if not open_type.endswith("_open"):
        return open_idx
    close_type = open_type[:-5] + "_close"
    depth = 0
    for idx in range(open_idx, len(tokens)):
        t = tokens[idx].type
        if t == open_type:
            depth += 1
        elif t == close_type:
            depth -= 1
            if depth == 0:
                return idx
    return len(tokens) - 1


def obsidian_block_ids_rule(state: StateCore) -> None:
    """Attach trailing ``^blockid`` IDs on paragraphs, list items, quotes, tables, and blocks."""
    tokens = state.tokens
    if "^" not in state.src:
        return

    headings: Sequence[Heading] = state.env.get("headings", ())
    used_ids: set[str] = {h.id for h in headings if h.id}

    def _assign(target: Token, bid: str, diag_tok: Token) -> None:
        existing = target.attrGet("id")
        if existing is not None:
            if bid in used_ids:
                _record_dup_block_diag(state, diag_tok, bid)
            return
        if bid in used_ids:
            _record_dup_block_diag(state, diag_tok, bid)
            return
        used_ids.add(bid)
        target.attrSet("id", bid)

    open_stack: list[int] = []
    # Map close_idx -> open_idx for preceding standalone ^blockid attachment
    last_closed_open_idx: int | None = None
    last_fence_idx: int | None = None

    i = 0
    while i < len(tokens):
        tok = tokens[i]
        ttype = tok.type

        if ttype in ("blockquote_open", "callout_open", "list_item_open", "tr_open"):
            existing_id = tok.attrGet("id")
            if isinstance(existing_id, str) and existing_id:
                used_ids.add(existing_id)
            open_stack.append(i)
            last_closed_open_idx = None
            last_fence_idx = None
            i += 1
            continue

        if ttype in ("bullet_list_open", "ordered_list_open", "table_open"):
            open_stack.append(i)
            last_closed_open_idx = None
            last_fence_idx = None
            i += 1
            continue

        if ttype in ("fence", "code_block"):
            last_fence_idx = i
            last_closed_open_idx = None
            i += 1
            continue

        if ttype in (
            "blockquote_close",
            "callout_close",
            "list_item_close",
            "bullet_list_close",
            "ordered_list_close",
            "table_close",
        ):
            if open_stack:
                closed_open = open_stack.pop()
                if ttype in (
                    "blockquote_close",
                    "callout_close",
                    "bullet_list_close",
                    "ordered_list_close",
                    "table_close",
                ):
                    last_closed_open_idx = closed_open
                else:
                    last_closed_open_idx = None
            last_fence_idx = None
            i += 1
            continue

        if ttype == "tr_close":
            tr_open_idx = open_stack.pop() if open_stack else -1
            # Inspect the last table cell inline inside this row for trailing ^blockid
            if tr_open_idx >= 0:
                for k in range(i - 1, tr_open_idx, -1):
                    if tokens[k].type == "inline":
                        bid = _strip_block_id_from_inline(tokens[k])
                        if bid is not None:
                            _assign(tokens[tr_open_idx], bid, tokens[k])
                        break
                    if tokens[k].type in ("td_open", "th_open"):
                        continue
            last_closed_open_idx = None
            last_fence_idx = None
            i += 1
            continue

        if (
            ttype == "paragraph_open"
            and i + 2 < len(tokens)
            and tokens[i + 1].type == "inline"
            and tokens[i + 2].type == "paragraph_close"
        ):
            inl = tokens[i + 1]
            bid = _strip_block_id_from_inline(inl)
            if bid is not None:
                is_empty_after = not inl.children and not inl.content.strip()
                if is_empty_after and not tok.hidden:
                    prev_target_idx = (
                        last_closed_open_idx if last_closed_open_idx is not None else last_fence_idx
                    )
                    if prev_target_idx is not None:
                        _assign(tokens[prev_target_idx], bid, tok)
                        del tokens[i : i + 3]
                        last_closed_open_idx = None
                        last_fence_idx = None
                        continue

                # Determine target element: tight list item -> list_item_open;
                # sole paragraph inside a blockquote/callout -> blockquote_open/callout_open;
                # otherwise the paragraph_open itself.
                target_tok: Token = tok
                if open_stack:
                    parent_tok = tokens[open_stack[-1]]
                    if parent_tok.type == "list_item_open" and tok.hidden:
                        target_tok = parent_tok
                    elif parent_tok.type in ("blockquote_open", "callout_open"):
                        bclose = _find_matching_close(tokens, open_stack[-1])
                        if i == open_stack[-1] + 1 and bclose == i + 3:
                            target_tok = parent_tok
                _assign(target_tok, bid, tok)
            last_closed_open_idx = None
            last_fence_idx = None
            i += 3
            continue

        last_closed_open_idx = None
        last_fence_idx = None
        i += 1


def parse_embed_alias(label: str, raw_target_spec: str) -> tuple[str | None, str | None, str]:
    """Parse ``![[img.png|300]]``, ``![[img.png|300x200]]``, or ``![[img.png|alt|300x200]]``."""
    cleaned = label.strip()
    if not cleaned or cleaned == raw_target_spec:
        return None, None, ""

    parts = [p.strip() for p in cleaned.split("|")]
    tail = parts[-1]
    width: str | None = None
    height: str | None = None
    alt_parts = parts

    def _valid_dim(s: str) -> bool:
        return bool(s) and s.isascii() and s.isdigit() and 1 <= int(s) <= _MAX_EMBED_DIM

    if _valid_dim(tail):
        width = tail
        alt_parts = parts[:-1]
    elif "x" in tail:
        w_s, _, h_s = tail.partition("x")
        if _valid_dim(w_s) and _valid_dim(h_s):
            width, height = w_s, h_s
            alt_parts = parts[:-1]

    alt = " | ".join(p for p in alt_parts if p)
    return width, height, alt


def resolve_heading_chain(
    headings: Sequence[Heading],
    fragment: str,
) -> tuple[Heading | None, int | None]:
    """Resolve ``H1`` or nested ``H1#H2`` against ``headings``, returning ``(heading, index)``."""
    parts = [p.strip() for p in unquote(fragment).split("#") if p.strip()]
    if not parts or not headings:
        return None, None

    lo = 0
    hi = len(headings)
    matched: Heading | None = None
    matched_idx: int | None = None

    for part in parts:
        part_low = part.lower()
        part_slug = _base_slug(part)
        found_idx: int | None = None
        for idx in range(lo, hi):
            h = headings[idx]
            if (
                h.id == part
                or h.text.strip().lower() == part_low
                or (part_slug and h.id == part_slug)
                or (part_slug and _base_slug(h.text) == part_slug)
            ):
                found_idx = idx
                break
        if found_idx is None:
            return None, None
        matched = headings[found_idx]
        matched_idx = found_idx
        stop = hi
        for nxt in range(found_idx + 1, hi):
            if headings[nxt].level <= matched.level:
                stop = nxt
                break
        lo = found_idx + 1
        hi = stop

    return matched, matched_idx


def _extract_heading_bounds(
    text: str,
    target_heading: str,
    engine: MarkdownIt,
) -> tuple[int, int] | None:
    """Return ``(start_line_0, end_line_0_excl)`` for a heading section (ATX/Setext)."""
    env: dict[str, Any] = {
        "headings": [],
        "heading_diagnostics": [],
        "block_diagnostics": [],
        "page_rel": "<embed>",
    }
    tokens = engine.parse(text, env)
    headings: list[Heading] = env["headings"]
    heading_starts: list[int] = []
    for tok in tokens:
        if tok.type == "heading_open":
            heading_starts.append(tok.map[0] if tok.map is not None else 0)

    if len(heading_starts) != len(headings):
        return None

    matched, m_idx = resolve_heading_chain(headings, target_heading)
    if matched is None or m_idx is None:
        return None

    start_line = heading_starts[m_idx]
    total_lines = len(text.splitlines())
    stop_line = total_lines
    for nxt in range(m_idx + 1, len(headings)):
        if headings[nxt].level <= matched.level:
            stop_line = heading_starts[nxt]
            break
    return start_line, stop_line


def _extract_block_slice_lines(
    body_text: str,
    target_block_id: str,
    engine: MarkdownIt,
) -> tuple[str, int] | None:
    """Extract the Markdown snippet carrying ``target_block_id`` (``'^blk1'``)."""
    env: dict[str, Any] = {
        "headings": [],
        "heading_diagnostics": [],
        "block_diagnostics": [],
        "page_rel": "<embed>",
    }
    tokens = engine.parse(body_text, env)
    lines = body_text.splitlines()
    norm_id = target_block_id if target_block_id.startswith("^") else f"^{target_block_id}"

    for idx, tok in enumerate(tokens):
        if tok.attrGet("id") != norm_id:
            continue
        if tok.map is None:
            continue

        # Special-case table row ID: preserve table header + target row so it renders as a table.
        if tok.type == "tr_open":
            table_open_idx = -1
            for k in range(idx - 1, -1, -1):
                if tokens[k].type == "table_open":
                    table_open_idx = k
                    break
            row_start, row_end = tok.map
            row_lines = lines[row_start:row_end]
            if table_open_idx >= 0 and tokens[table_open_idx].map is not None:
                tbl_start = tokens[table_open_idx].map[0]
                if tbl_start + 2 <= row_start:
                    header_lines = lines[tbl_start : tbl_start + 2]
                    return "\n".join([*header_lines, *row_lines]), tbl_start
            return "\n".join(row_lines), row_start

        if tok.type == "heading_open":
            start, stop = tok.map
            return "\n".join(lines[start:stop]), start

        start, stop = tok.map
        snippet_lines = lines[start:stop]
        if tok.type == "list_item_open" and snippet_lines:
            # Keep list marker so markdown-it renders <ul><li>...</li></ul> cleanly.
            return "\n".join(snippet_lines), start
        return "\n".join(snippet_lines), start

    return None


@dataclass
class ObsidianEmbedContext:
    """Shared per-build helpers and caches for resolving Obsidian transclusions/media."""

    config: Config
    engine: MarkdownIt
    include_cache: IncludeCache
    wikilinks: WikilinkIndex
    embed_index: EmbedIndex
    docs_non_md_files: Sequence[PurePosixPath]
    docs_dir: Path
    note_body_cache: dict[str, tuple[str, int]]
    parsed_slice_cache: dict[tuple[str, str], tuple[list[Token], int]]


def _get_note_body(target_page: Page, ctx: ObsidianEmbedContext) -> tuple[str, int]:
    key = target_page.rel.as_posix()
    cached = ctx.note_body_cache.get(key)
    if cached is not None:
        return cached
    raw = ctx.include_cache.read_normalized(target_page.src)
    _, body, offset, _ = split_front_matter(
        raw,
        max_bytes=ctx.config.max_front_matter_bytes,
        parser=ctx.config.frontmatter.parser,
    )
    body, _ = strip_obsidian_comments(body, key, body_line_offset=offset)
    res = (body, offset)
    ctx.note_body_cache[key] = res
    return res


def _clone_token(tok: Token) -> Token:
    cloned = Token(
        tok.type,
        tok.tag,
        tok.nesting,
        attrs=dict(tok.attrs) if tok.attrs else {},
        map=list(tok.map) if tok.map is not None else None,
        level=tok.level,
        children=[_clone_token(c) for c in tok.children] if tok.children else None,
        content=tok.content,
        markup=tok.markup,
        info=tok.info,
        meta=dict(tok.meta) if tok.meta else {},
        block=tok.block,
        hidden=tok.hidden,
    )
    return cloned


def _tag_tokens_origin(tokens: Sequence[Token], origin_page: Page, line_offset: int) -> None:
    for tok in tokens:
        if tok.map is not None and line_offset:
            tok.map = [tok.map[0] + line_offset, tok.map[1] + line_offset]
        tok.meta["_obsidian_origin"] = origin_page
        # Strip ^blockid IDs inside embedded copies to prevent duplicate DOM ids on host pages.
        eid = tok.attrGet("id")
        if isinstance(eid, str) and eid.startswith("^"):
            tok.attrs.pop("id", None)
        if tok.type == "heading_open":
            tok.attrs.pop("id", None)
        if tok.children:
            _tag_tokens_origin(tok.children, origin_page, 0)


def _extract_and_parse_slice(
    target_page: Page,
    raw_frag: str | None,
    ctx: ObsidianEmbedContext,
) -> tuple[list[Token], int] | None:
    cache_key = (target_page.rel.as_posix(), raw_frag or "")
    cached = ctx.parsed_slice_cache.get(cache_key)
    if cached is not None:
        return [_clone_token(t) for t in cached[0]], cached[1]

    body_text, body_offset = _get_note_body(target_page, ctx)
    slice_offset = 0
    if raw_frag:
        frag_clean = unquote(raw_frag).strip()
        if frag_clean.startswith("^"):
            extracted = _extract_block_slice_lines(body_text, frag_clean, ctx.engine)
            if extracted is None:
                return None
            slice_text, slice_offset = extracted
        else:
            bounds = _extract_heading_bounds(body_text, frag_clean, ctx.engine)
            if bounds is None:
                return None
            lines = body_text.splitlines()
            slice_offset = bounds[0]
            slice_text = "\n".join(lines[bounds[0] : bounds[1]])
    else:
        slice_text = body_text

    env: dict[str, Any] = {
        "headings": [],
        "heading_diagnostics": [],
        "block_diagnostics": [],
        "page_rel": target_page.rel.as_posix(),
    }
    tokens = ctx.engine.parse(slice_text, env)
    total_offset = body_offset + slice_offset
    _tag_tokens_origin(tokens, target_page, total_offset)
    ctx.parsed_slice_cache[cache_key] = ([_clone_token(t) for t in tokens], total_offset)
    return tokens, total_offset


def _make_plain_link_tokens(href: str, label: str) -> list[Token]:
    open_t = Token("link_open", "a", 1)
    open_t.attrSet("href", href)
    open_t.meta["_resolved"] = True
    txt_t = Token("text", "", 0)
    txt_t.content = label
    close_t = Token("link_close", "a", -1)
    return [open_t, txt_t, close_t]


def _make_broken_span_tokens(label: str, *, title: str = "Unresolved embed") -> list[Token]:
    open_t = Token("link_open", "span", 1)
    open_t.attrs = {"class": "broken-link", "title": title}
    open_t.meta["_resolved"] = True
    txt_t = Token("text", "", 0)
    txt_t.content = label
    close_t = Token("link_close", "span", -1)
    return [open_t, txt_t, close_t]


def _make_transclusion_block_tokens(
    target_page: Page,
    raw_frag: str | None,
    host_page: Page,
    inner_tokens: list[Token],
) -> list[Token]:
    src_attr = html.escape(target_page.rel.as_posix(), quote=True)
    target_attr = (
        f' data-target="{html.escape(unquote(raw_frag).strip(), quote=True)}"' if raw_frag else ""
    )
    href = rel_url(host_page.out_rel, target_page.out_rel)
    if raw_frag:
        frag_clean = unquote(raw_frag).strip()
        resolved_h, _ = resolve_heading_chain(target_page.headings, frag_clean)
        if resolved_h is not None and resolved_h.id:
            href += f"#{quote(resolved_h.id, safe='^')}"
        else:
            href += f"#{quote(frag_clean, safe='^')}"
    src_label = target_page.title or target_page.rel.stem
    header_html = (
        f'<div class="transclusion" data-source="{src_attr}"{target_attr}>\n'
        f'<div class="transclusion-header">'
        f'<a class="transclusion-source" href="{html.escape(href, quote=True)}">'
        f"from {html.escape(src_label)}</a></div>\n"
    )
    open_html = Token("html_block", "", 0)
    open_html.content = header_html
    close_html = Token("html_block", "", 0)
    close_html.content = "</div>\n"
    return [open_html, *inner_tokens, close_html]


def expand_obsidian_embeds_in_tokens(
    tokens: list[Token],
    *,
    host_page: Page,
    origin_page: Page,
    ctx: ObsidianEmbedContext,
    collector: Collector,
    asset_map: dict[PurePosixPath, Path],
    page_assets: dict[PurePosixPath, Path],
    embed_edges: set[PurePosixPath],
    embed_deps: set[Path],
    active_stack: tuple[PurePosixPath, ...],
    depth: int = 0,
) -> list[Token]:
    """Expand ``![[...]]`` note transclusions and media/attachment embeds recursively."""
    out: list[Token] = []
    i = 0
    n = len(tokens)
    host_file = host_page.rel.as_posix()

    def _expand_media_child(
        child: Token,
        wl_meta: dict[str, Any],
        asset_rel: PurePosixPath,
        others: Sequence[str],
        case_rel: str | None,
        line: int,
    ) -> list[Token]:
        raw_target = str(wl_meta["target"])
        raw_frag = wl_meta.get("fragment")
        label = str(wl_meta.get("label") or raw_target)
        if case_rel is not None:
            collector.add(
                code=MD2S006,
                file=host_file,
                line=line,
                message=f"Case mismatch in wikilink embed '{raw_target}' (matches '{case_rel}')",
                target=raw_target,
                suggestion=case_rel,
            )
        if others:
            collector.add(
                code=MD2S003,
                file=host_file,
                line=line,
                message=(
                    f"Ambiguous wikilink embed '![[{raw_target}]]'; "
                    f"resolved to {asset_rel.as_posix()} "
                    f"(other candidates: {', '.join(others)})"
                ),
                target=raw_target,
                suggestion=asset_rel.as_posix(),
            )
        src_path = ctx.docs_dir / asset_rel
        if asset_rel not in page_assets:
            page_assets[asset_rel] = src_path
        if asset_rel not in asset_map:
            asset_map[asset_rel] = src_path

        url = rel_url(host_page.out_rel, asset_rel)
        if raw_frag:
            url += f"#{quote(unquote(str(raw_frag)).strip(), safe='=')}"
        esc_url = html.escape(url, quote=True)
        suffix = asset_rel.suffix.lower()

        width, height, alt_text = parse_embed_alias(
            label, str(wl_meta.get("raw", "").split("|")[0])
        )

        if suffix in AUDIO_EXTS:
            t = Token("html_inline", "", 0)
            t.content = f'<audio controls src="{esc_url}"></audio>'
            return [t]
        if suffix in VIDEO_EXTS:
            dim = ""
            if width:
                dim += f' width="{html.escape(width, quote=True)}"'
            if height:
                dim += f' height="{html.escape(height, quote=True)}"'
            t = Token("html_inline", "", 0)
            t.content = f'<video controls src="{esc_url}"{dim}></video>'
            return [t]
        if suffix == PDF_EXT:
            open_t = Token("link_open", "a", 1)
            open_t.attrSet("href", url)
            open_t.attrSet("class", "embed-pdf")
            open_t.meta["_resolved"] = True
            txt = Token("text", "", 0)
            txt.content = alt_text or asset_rel.name
            close_t = Token("link_close", "a", -1)
            return [open_t, txt, close_t]

        # Image embed
        child.attrSet("src", url)
        child.attrSet("alt", alt_text)
        child.content = alt_text
        if width:
            child.attrSet("width", width)
        if height:
            child.attrSet("height", height)
        child.meta["_resolved"] = True
        return [child]

    def _resolve_embed_target(
        raw_target: str, raw_frag: str | None
    ) -> tuple[str, Page | PurePosixPath | None, list[str], str | None]:
        """Return ``('page'|'media'|'missing', target_obj, others, case_rel)``."""
        if not raw_target and raw_frag:
            return "page", origin_page, [], None
        lower_t = raw_target.lower()
        has_media_ext = any(lower_t.endswith(ext) for ext in MEDIA_EXTS)
        if has_media_ext:
            asset_rel, others, case_rel = resolve_wikilink_embed(
                origin_page,
                raw_target,
                ctx.docs_non_md_files,
                embed_index=ctx.embed_index,
            )
            if asset_rel is not None:
                return "media", asset_rel, others, case_rel
            return "missing", None, [], None

        target_page, others, case_rel = resolve_wikilink_page(
            origin_page, raw_target, ctx.wikilinks
        )
        if target_page is not None:
            return "page", target_page, others, case_rel

        asset_rel, m_others, m_case = resolve_wikilink_embed(
            origin_page,
            raw_target,
            ctx.docs_non_md_files,
            embed_index=ctx.embed_index,
        )
        if asset_rel is not None:
            return "media", asset_rel, m_others, m_case
        return "missing", None, [], None

    def _process_note_transclusion(
        target_page: Page,
        others: Sequence[str],
        case_rel: str | None,
        wl_meta: dict[str, Any],
        line: int,
    ) -> tuple[bool, list[Token]]:
        """Return ``(is_block, replacement_tokens)``."""
        raw_target = str(wl_meta["target"])
        raw_frag = wl_meta.get("fragment")
        label = str(wl_meta.get("label") or raw_target or (raw_frag or ""))

        if origin_page.rel == host_page.rel:
            embed_edges.add(target_page.rel)
        embed_deps.add(target_page.src)

        if case_rel is not None:
            collector.add(
                code=MD2S006,
                file=host_file,
                line=line,
                message=f"Case mismatch in wikilink embed '{raw_target}' (matches '{case_rel}')",
                target=raw_target,
                suggestion=case_rel,
            )
        if others:
            collector.add(
                code=MD2S003,
                file=host_file,
                line=line,
                message=(
                    f"Ambiguous wikilink embed '![[{raw_target}]]'; "
                    f"resolved to {target_page.rel.as_posix()} "
                    f"(other candidates: {', '.join(others)})"
                ),
                target=raw_target,
                suggestion=target_page.rel.as_posix(),
            )

        target_href = rel_url(host_page.out_rel, target_page.out_rel)
        if raw_frag:
            target_href += f"#{quote(unquote(str(raw_frag)).strip(), safe='^')}"

        if target_page.rel in active_stack:
            chain = " -> ".join([*(p.as_posix() for p in active_stack), target_page.rel.as_posix()])
            collector.add(
                code=MD2S017,
                file=host_file,
                line=line,
                message=f"Circular transclusion detected: {chain}",
                target=raw_target,
            )
            return False, _make_plain_link_tokens(target_href, label)

        if depth >= MAX_TRANSCLUSION_DEPTH:
            chain = " -> ".join([*(p.as_posix() for p in active_stack), target_page.rel.as_posix()])
            collector.add(
                code=MD2S017,
                file=host_file,
                line=line,
                message=(
                    f"Maximum transclusion depth ({MAX_TRANSCLUSION_DEPTH}) exceeded: {chain}"
                ),
                target=raw_target,
            )
            return False, _make_plain_link_tokens(target_href, label)

        extracted = _extract_and_parse_slice(target_page, str(raw_frag) if raw_frag else None, ctx)
        if extracted is None:
            collector.add(
                code=MD2S017,
                file=host_file,
                line=line,
                message=f"Unresolved transclusion target: ![[{wl_meta['raw']}]]",
                target=str(wl_meta["raw"]),
            )
            return False, _make_broken_span_tokens(label)

        sub_tokens, _ = extracted
        expanded_sub = expand_obsidian_embeds_in_tokens(
            sub_tokens,
            host_page=host_page,
            origin_page=target_page,
            ctx=ctx,
            collector=collector,
            asset_map=asset_map,
            page_assets=page_assets,
            embed_edges=embed_edges,
            embed_deps=embed_deps,
            active_stack=(*active_stack, target_page.rel),
            depth=depth + 1,
        )
        return True, _make_transclusion_block_tokens(
            target_page,
            str(raw_frag) if raw_frag else None,
            host_page,
            expanded_sub,
        )

    while i < n:
        tok = tokens[i]
        # Handle paragraph blocks containing inline embeds so block transclusions hoist cleanly.
        if (
            tok.type == "paragraph_open"
            and i + 2 < n
            and tokens[i + 1].type == "inline"
            and tokens[i + 2].type == "paragraph_close"
        ):
            p_open = tok
            inl = tokens[i + 1]
            p_close = tokens[i + 2]
            children = inl.children or []
            if any(c.type == "image" and c.meta.get("wikilink") is not None for c in children):
                line_base = (inl.map[0] + 1) if inl.map is not None else 1
                segments: list[tuple[bool, list[Token]]] = []
                cur_inline: list[Token] = []

                def _flush_inline(
                    po: Token = p_open,
                    io: Token = inl,
                    pc: Token = p_close,
                    segs: list[tuple[bool, list[Token]]] = segments,
                ) -> None:
                    nonlocal cur_inline
                    # Trim empty whitespace-only text tokens if sandwiched around blocks
                    if any(
                        not (t.type == "text" and not t.content.strip())
                        and t.type != "softbreak"
                        and t.type != "hardbreak"
                        for t in cur_inline
                    ):
                        new_inl = Token("inline", "", 0)
                        new_inl.map = io.map
                        new_inl.meta = dict(io.meta)
                        new_inl.children = cur_inline
                        new_inl.content = "".join(c.content for c in cur_inline)
                        segs.append((False, [_clone_token(po), new_inl, _clone_token(pc)]))
                    cur_inline = []

                for child in children:
                    wl_meta = (
                        child.meta.get("wikilink")
                        if child.type == "image" and not child.meta.get("_resolved")
                        else None
                    )
                    if wl_meta is None:
                        cur_inline.append(child)
                        continue

                    raw_target = str(wl_meta["target"])
                    raw_frag = wl_meta.get("fragment")
                    kind, obj, others, case_rel = _resolve_embed_target(raw_target, raw_frag)
                    if kind == "media" and isinstance(obj, PurePosixPath):
                        cur_inline.extend(
                            _expand_media_child(child, wl_meta, obj, others, case_rel, line_base)
                        )
                    elif kind == "page" and isinstance(obj, Page):
                        is_block, repl = _process_note_transclusion(
                            obj, others, case_rel, wl_meta, line_base
                        )
                        if is_block:
                            _flush_inline()
                            segments.append((True, repl))
                        else:
                            cur_inline.extend(repl)
                    else:
                        collector.add(
                            code=MD2S017,
                            file=host_file,
                            line=line_base,
                            message=f"Unresolved embed: ![[{wl_meta['raw']}]]",
                            target=raw_target or str(wl_meta["raw"]),
                        )
                        cur_inline.extend(_make_broken_span_tokens(str(wl_meta["label"])))

                _flush_inline()
                for _is_blk, seg_toks in segments:
                    out.extend(seg_toks)
                i += 3
                continue

        elif (
            tok.type == "inline"
            and tok.children
            and any(c.type == "image" and c.meta.get("wikilink") is not None for c in tok.children)
        ):
            line_base = (tok.map[0] + 1) if tok.map is not None else 1
            new_kids: list[Token] = []
            for child in tok.children:
                wl_meta = (
                    child.meta.get("wikilink")
                    if child.type == "image" and not child.meta.get("_resolved")
                    else None
                )
                if wl_meta is None:
                    new_kids.append(child)
                    continue
                raw_target = str(wl_meta["target"])
                raw_frag = wl_meta.get("fragment")
                kind, obj, others, case_rel = _resolve_embed_target(raw_target, raw_frag)
                if kind == "media" and isinstance(obj, PurePosixPath):
                    new_kids.extend(
                        _expand_media_child(child, wl_meta, obj, others, case_rel, line_base)
                    )
                elif kind == "page" and isinstance(obj, Page):
                    # Inside headings/table cells/lists where paragraph isn't top-level:
                    is_block, repl = _process_note_transclusion(
                        obj, others, case_rel, wl_meta, line_base
                    )
                    new_kids.extend(repl)
                else:
                    collector.add(
                        code=MD2S017,
                        file=host_file,
                        line=line_base,
                        message=f"Unresolved embed: ![[{wl_meta['raw']}]]",
                        target=raw_target or str(wl_meta["raw"]),
                    )
                    new_kids.extend(_make_broken_span_tokens(str(wl_meta["label"])))
            tok.children = new_kids

        out.append(tok)
        i += 1

    return out


UNSUPPORTED_QUERY_LANGS = frozenset({"dataview", "dataviewjs", "tasks", "query"})


def expand_tag_hierarchy(raw_tags: Sequence[str]) -> tuple[str, ...]:
    """Expand nested tags like ``project/alpha`` into ``('project/alpha', 'project')``."""
    out: list[str] = []
    seen: set[str] = set()
    for raw in raw_tags:
        clean = raw.strip().lstrip("#").strip("/")
        if not clean:
            continue
        parts = [p for p in clean.split("/") if p]
        if not parts:
            continue
        for end in range(len(parts), 0, -1):
            candidate = "/".join(parts[:end])
            if candidate not in seen:
                seen.add(candidate)
                out.append(candidate)
    return tuple(out)


def strip_obsidian_comments(
    body: str,
    page_rel: str,
    *,
    body_line_offset: int = 0,
) -> tuple[str, list[Diagnostic]]:
    """Remove inline/multi-line ``%%...%%`` comments outside code spans and fences in O(N) time."""
    if "%%" not in body:
        return body, []

    n = len(body)
    out: list[str] = []
    diags: list[Diagnostic] = []

    i = 0
    line_num = 1
    at_line_start = True
    fence_char: str | None = None
    fence_len = 0

    while i < n:
        if at_line_start:
            # Check fenced code block open/close (up to 3 leading spaces).
            sp = 0
            while i + sp < n and body[i + sp] == " " and sp < 4:
                sp += 1
            if sp <= 3 and i + sp < n and body[i + sp] in ("`", "~"):
                mch = body[i + sp]
                mlen = 0
                j = i + sp
                while j < n and body[j] == mch:
                    mlen += 1
                    j += 1
                if mlen >= 3:
                    nl = body.find("\n", j)
                    line_end = nl if nl != -1 else n
                    rest = body[j:line_end]
                    if fence_char is not None:
                        if mch == fence_char and mlen >= fence_len and not rest.strip(" \t"):
                            fence_char = None
                            fence_len = 0
                    elif mch == "~" or "`" not in rest:
                        fence_char = mch
                        fence_len = mlen

        if fence_char is not None:
            nl = body.find("\n", i)
            if nl == -1:
                out.append(body[i:])
                break
            out.append(body[i : nl + 1])
            line_num += 1
            i = nl + 1
            at_line_start = True
            continue

        ch = body[i]
        if ch == "\n":
            out.append(ch)
            line_num += 1
            i += 1
            at_line_start = True
            continue

        at_line_start = False

        # Skip escaped \%%
        if ch == "\\" and i + 2 < n and body[i + 1 : i + 3] == "%%":
            out.append("\\%%")
            i += 3
            continue

        # Skip inline backtick spans `...` (on single line / non-blank span)
        if ch == "`":
            run = 1
            while i + run < n and body[i + run] == "`":
                run += 1
            ticks = "`" * run
            close = body.find(ticks, i + run)
            if close != -1 and "\n\n" not in body[i + run : close]:
                span = body[i : close + run]
                out.append(span)
                line_num += span.count("\n")
                i = close + run
                continue
            out.append(ticks)
            i += run
            continue

        if ch == "%" and i + 1 < n and body[i + 1] == "%":
            close = body.find("%%", i + 2)
            if close == -1:
                diags.append(
                    Diagnostic(
                        level="info",
                        code=MD2S016,
                        file=page_rel,
                        line=line_num + body_line_offset,
                        message="Unterminated Obsidian comment '%%'; left literal",
                        target="%%",
                    )
                )
                out.append(body[i:])
                break
            inner = body[i + 2 : close]
            nl_count = inner.count("\n")
            if nl_count:
                out.append("\n" * nl_count)
                line_num += nl_count
            i = close + 2
            continue

        nxt_pct = body.find("%", i + 1)
        nxt_tick = body.find("`", i + 1)
        nxt_nl = body.find("\n", i + 1)
        nxt_bs = body.find("\\", i + 1)
        stops = [p for p in (nxt_pct, nxt_tick, nxt_nl, nxt_bs) if p != -1]
        end = min(stops) if stops else n
        out.append(body[i:end])
        i = end

    return "".join(out), diags


def _is_callout_type_char(ch: str) -> bool:
    return ("a" <= ch <= "z") or ("A" <= ch <= "Z") or ("0" <= ch <= "9") or ch in ("_", "-")


def parse_obsidian_alert_header(
    first_text: str,
) -> tuple[str, str, bool, bool, str] | None:
    """Parse ``[!type][+-]?[ title]`` -> ``(orig_type, kind, is_details, is_open, title)``."""
    if not first_text.startswith("[!"):
        return None
    rb = first_text.find("]", 2)
    if rb == -1 or rb > 66:
        return None
    raw_type = first_text[2:rb]
    if not raw_type or not all(_is_callout_type_char(c) for c in raw_type):
        return None

    pos = rb + 1
    is_details = False
    is_open = False
    if pos < len(first_text) and first_text[pos] in ("-", "+"):
        is_details = True
        is_open = first_text[pos] == "+"
        pos += 1

    rest = first_text[pos:]
    if rest and rest[0] not in (" ", "\t"):
        return None
    title_rest = rest.lstrip(" \t")
    orig_low = raw_type.lower()
    kind = callout_kind_for(orig_low)
    title = title_rest if title_rest else orig_low.capitalize()
    return orig_low, kind, is_details, is_open, title


def _is_obsidian_tag_char(ch: str) -> bool:
    return ch.isalpha() or ch.isdigit() or ch in ("_", "-", "/")


def _is_valid_tag_body(body: str) -> bool:
    if not body or body.startswith("/") or body.endswith("/") or "//" in body:
        return False
    return any(ch.isalpha() or ch == "_" for ch in body)


def obsidian_inline_tags_rule(state: StateCore) -> None:
    """Convert inline ``#tag`` and ``#nested/tag`` outside code/links/HTML to tag link tokens."""
    if "#" not in state.src:
        return

    found_tags: list[str] = state.env.setdefault("obsidian_tags", [])
    for tok in state.tokens:
        if tok.type != "inline" or not tok.children:
            continue

        new_children: list[Token] = []
        link_depth = 0
        prev_allows_start = True

        for child in tok.children:
            if child.type == "link_open":
                link_depth += 1
                new_children.append(child)
                prev_allows_start = False
                continue
            if child.type == "link_close":
                if link_depth > 0:
                    link_depth -= 1
                new_children.append(child)
                prev_allows_start = False
                continue
            if child.type in ("softbreak", "hardbreak"):
                new_children.append(child)
                prev_allows_start = True
                continue
            if child.type != "text" or link_depth > 0 or "#" not in child.content:
                new_children.append(child)
                if child.type == "text" and child.content:
                    prev_allows_start = child.content[-1].isspace() or child.content[-1] == "("
                else:
                    prev_allows_start = False
                continue

            txt = child.content
            n = len(txt)
            pos = 0
            last = 0
            while pos < n:
                hash_idx = txt.find("#", pos)
                if hash_idx == -1:
                    break
                at_valid_boundary = (hash_idx == 0 and prev_allows_start) or (
                    hash_idx > 0 and (txt[hash_idx - 1].isspace() or txt[hash_idx - 1] == "(")
                )
                if not at_valid_boundary:
                    pos = hash_idx + 1
                    continue

                end = hash_idx + 1
                while end < n and _is_obsidian_tag_char(txt[end]):
                    end += 1
                raw_body = txt[hash_idx + 1 : end].rstrip("/")
                real_end = hash_idx + 1 + len(raw_body)
                if not _is_valid_tag_body(raw_body):
                    pos = hash_idx + 1
                    continue

                if hash_idx > last:
                    pre = Token("text", "", 0)
                    pre.content = txt[last:hash_idx]
                    new_children.append(pre)

                found_tags.append(raw_body)
                open_t = Token("link_open", "a", 1)
                open_t.attrSet("class", "tag")
                open_t.meta["obsidian_tag"] = raw_body
                open_t.meta["_resolved"] = True

                label_t = Token("text", "", 0)
                label_t.content = f"#{raw_body}"

                close_t = Token("link_close", "a", -1)
                new_children.extend([open_t, label_t, close_t])

                last = real_end
                pos = real_end

            if last < n:
                tail = Token("text", "", 0)
                tail.content = txt[last:]
                new_children.append(tail)
                prev_allows_start = txt[-1].isspace() or txt[-1] == "("
            else:
                prev_allows_start = False

        tok.children = new_children
