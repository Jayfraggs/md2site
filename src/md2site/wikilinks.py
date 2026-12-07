"""Wikilink parsing and candidate resolution for md2site."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from markdown_it import MarkdownIt
from markdown_it.rules_inline import StateInline
from markdown_it.token import Token

from md2site.model import Page

_INDEX_NAMES = (
    "index.md",
    "index.mdx",
    "index.markdown",
    "README.md",
    "README.mdx",
    "README.markdown",
)


def _parent_parts(path: PurePosixPath) -> tuple[str, ...]:
    parent = path.parent
    return () if parent == PurePosixPath(".") else parent.parts


def _shared_parts_len(a_parts: tuple[str, ...], b_parts: tuple[str, ...]) -> int:
    limit = min(len(a_parts), len(b_parts))
    idx = 0
    while idx < limit and a_parts[idx] == b_parts[idx]:
        idx += 1
    return idx


def _shared_dir_prefix_len(a: PurePosixPath, b: PurePosixPath) -> int:
    """Return number of leading directory segments shared by ``a`` and ``b``."""
    a_parts = () if a == PurePosixPath(".") else a.parts
    b_parts = () if b == PurePosixPath(".") else b.parts
    return _shared_parts_len(a_parts, b_parts)


def _nearest_sort_key(
    source_dir: PurePosixPath,
    candidate_rel: PurePosixPath,
) -> tuple[int, int, str]:
    """Tie-breaker: longest shared dir prefix, then shallowest, then alphabetical."""
    shared = _shared_dir_prefix_len(source_dir, candidate_rel.parent)
    depth = len(candidate_rel.parts)
    return (-shared, depth, candidate_rel.as_posix())


@dataclass
class WikilinkIndex:
    """Lookup tables for resolving wikilink targets against scanned pages."""

    by_rel: dict[str, Page]
    by_rel_no_ext: dict[str, Page]
    by_rel_lower: dict[str, list[Page]]
    by_rel_no_ext_lower: dict[str, list[Page]]
    by_stem_lower: dict[str, list[Page]]
    by_title_lower: dict[str, list[Page]]
    by_alias_lower: dict[str, list[Page]]
    page_meta: dict[PurePosixPath, tuple[tuple[str, ...], int, str, str]] = field(
        default_factory=dict
    )
    resolve_cache: dict[tuple[str, str], tuple[Page | None, tuple[str, ...], str | None]] = field(
        default_factory=dict, init=False, repr=False
    )


@dataclass
class EmbedIndex:
    """Precomputed lookup tables for embedded asset wikilinks ``![[file.png]]``."""

    file_set: dict[str, PurePosixPath]
    by_lower: dict[str, list[PurePosixPath]]
    by_name_lower: dict[str, list[PurePosixPath]]
    file_meta: dict[PurePosixPath, tuple[tuple[str, ...], int, str]]
    resolve_cache: dict[
        tuple[str, str], tuple[PurePosixPath | None, tuple[str, ...], str | None]
    ] = field(default_factory=dict, init=False, repr=False)


def build_wikilink_index(pages: Sequence[Page]) -> WikilinkIndex:
    """Construct lookup tables for wikilink resolution in deterministic order."""
    by_rel: dict[str, Page] = {}
    by_rel_no_ext: dict[str, Page] = {}
    by_rel_lower: dict[str, list[Page]] = defaultdict(list)
    by_rel_no_ext_lower: dict[str, list[Page]] = defaultdict(list)
    by_stem_lower: dict[str, list[Page]] = defaultdict(list)
    by_title_lower: dict[str, list[Page]] = defaultdict(list)
    by_alias_lower: dict[str, list[Page]] = defaultdict(list)
    page_meta: dict[PurePosixPath, tuple[tuple[str, ...], int, str, str]] = {}

    for page in sorted(pages, key=lambda p: p.rel.as_posix()):
        rel_str = page.rel.as_posix()
        parts = rel_str.split("/")
        name = parts[-1]
        dot = name.rfind(".")
        if dot > 0:
            no_ext = rel_str[: len(rel_str) - (len(name) - dot)]
            stem_lower = name[:dot].lower()
        else:
            no_ext = rel_str
            stem_lower = name.lower()
        page_meta[page.rel] = (tuple(parts[:-1]), len(parts), rel_str, no_ext)

        by_rel[rel_str] = page
        by_rel_no_ext.setdefault(no_ext, page)
        by_rel_lower[rel_str.lower()].append(page)
        by_rel_no_ext_lower[no_ext.lower()].append(page)
        by_stem_lower[stem_lower].append(page)

        title_stripped = page.title.strip()
        if title_stripped:
            by_title_lower[title_stripped.lower()].append(page)

        for alias in page.aliases:
            cleaned = alias.strip().lower()
            if cleaned:
                by_alias_lower[cleaned].append(page)

    return WikilinkIndex(
        by_rel=by_rel,
        by_rel_no_ext=by_rel_no_ext,
        by_rel_lower=dict(by_rel_lower),
        by_rel_no_ext_lower=dict(by_rel_no_ext_lower),
        by_stem_lower=dict(by_stem_lower),
        by_title_lower=dict(by_title_lower),
        by_alias_lower=dict(by_alias_lower),
        page_meta=page_meta,
    )


def build_embed_index(docs_files: Sequence[PurePosixPath]) -> EmbedIndex:
    """Construct precomputed lookup tables for embedded asset wikilinks."""
    file_set: dict[str, PurePosixPath] = {}
    by_lower: dict[str, list[PurePosixPath]] = defaultdict(list)
    by_name_lower: dict[str, list[PurePosixPath]] = defaultdict(list)
    file_meta: dict[PurePosixPath, tuple[tuple[str, ...], int, str]] = {}
    for f in sorted(docs_files, key=lambda p: p.as_posix()):
        f_str = f.as_posix()
        file_set[f_str] = f
        file_meta[f] = (_parent_parts(f), len(f.parts), f_str)
        by_lower[f_str.lower()].append(f)
        by_name_lower[f.name.lower()].append(f)
    return EmbedIndex(
        file_set=file_set,
        by_lower=dict(by_lower),
        by_name_lower=dict(by_name_lower),
        file_meta=file_meta,
    )


def _dedupe_and_pick(
    source_dir_parts: tuple[str, ...],
    candidates: Sequence[Page],
    page_meta: dict[PurePosixPath, tuple[tuple[str, ...], int, str, str]],
) -> tuple[Page, tuple[str, ...]]:
    if len(candidates) == 1:
        return candidates[0], ()
    unique: dict[PurePosixPath, Page] = {}
    for cand in candidates:
        unique[cand.rel] = cand
    if len(unique) == 1:
        return next(iter(unique.values())), ()

    def _key(cand: Page) -> tuple[int, int, str]:
        meta = page_meta.get(cand.rel)
        if meta is None:
            c_parts = _parent_parts(cand.rel)
            c_depth = len(cand.rel.parts)
            c_rel = cand.rel.as_posix()
        else:
            c_parts, c_depth, c_rel, _ = meta
        return (-_shared_parts_len(source_dir_parts, c_parts), c_depth, c_rel)

    ordered = sorted(unique.values(), key=_key)
    winner = ordered[0]
    others = tuple(
        page_meta[c.rel][2] if c.rel in page_meta else c.rel.as_posix() for c in ordered[1:]
    )
    return winner, others


def resolve_wikilink_page(
    source_page: Page,
    raw_target: str,
    index: WikilinkIndex,
) -> tuple[Page | None, list[str], str | None]:
    """Resolve a page wikilink target per PRD §6.3 precedence.

    Returns ``(winner_page, other_candidate_rels, case_mismatch_actual_rel)``.
    """
    norm = raw_target.strip().replace("\\", "/").lstrip("/")
    if norm.startswith("./"):
        norm = norm[2:]
    if not norm:
        return None, [], None

    src_meta = index.page_meta.get(source_page.rel)
    if src_meta is not None:
        src_parts = src_meta[0]
        src_dir_str = "/".join(src_parts) if src_parts else "."
    else:
        src_parts = _parent_parts(source_page.rel)
        src_dir_str = "/".join(src_parts) if src_parts else "."

    cache_key = (src_dir_str, norm)
    cached = index.resolve_cache.get(cache_key)
    if cached is not None:
        w, oth, mis = cached
        return w, list(oth), mis

    result: tuple[Page | None, tuple[str, ...], str | None] = (None, (), None)
    lower = norm.lower()
    has_slash = "/" in norm
    has_md_ext = lower.endswith((".md", ".mdx", ".markdown"))
    page_meta = index.page_meta

    # 1. Exact path (when folder path or explicit .md/.markdown extension is given)
    resolved = False
    if has_slash or has_md_ext:
        if has_md_ext:
            if norm in index.by_rel:
                result = (index.by_rel[norm], (), None)
                resolved = True
            else:
                ci_matches = index.by_rel_lower.get(lower, ())
                if ci_matches:
                    winner, others = _dedupe_and_pick(src_parts, ci_matches, page_meta)
                    w_rel = (
                        page_meta[winner.rel][2]
                        if winner.rel in page_meta
                        else winner.rel.as_posix()
                    )
                    result = (winner, others, w_rel)
                    resolved = True
        else:
            if norm in index.by_rel_no_ext:
                result = (index.by_rel_no_ext[norm], (), None)
                resolved = True
            else:
                ci_matches = index.by_rel_no_ext_lower.get(lower, ())
                if ci_matches:
                    winner, others = _dedupe_and_pick(src_parts, ci_matches, page_meta)
                    w_noext = (
                        page_meta[winner.rel][3]
                        if winner.rel in page_meta
                        else winner.rel.with_suffix("").as_posix()
                    )
                    result = (winner, others, w_noext)
                    resolved = True

        # Also check directory/index when folder path is given (e.g. [[guide/]] or [[guide]])
        if not resolved:
            dir_norm = norm.rstrip("/")
            for idx_name in _INDEX_NAMES:
                cand_rel = f"{dir_norm}/{idx_name}"
                if cand_rel in index.by_rel:
                    result = (index.by_rel[cand_rel], (), None)
                    resolved = True
                    break
                ci_dir = index.by_rel_lower.get(cand_rel.lower(), ())
                if ci_dir:
                    winner, others = _dedupe_and_pick(src_parts, ci_dir, page_meta)
                    w_rel = (
                        page_meta[winner.rel][2]
                        if winner.rel in page_meta
                        else winner.rel.as_posix()
                    )
                    result = (winner, others, w_rel)
                    resolved = True
                    break

    # 2. Filename stem (case-insensitive)
    if not resolved and not has_slash:
        stem_key = PurePosixPath(norm).stem.lower() if has_md_ext else lower
        stem_matches = index.by_stem_lower.get(stem_key, ())
        if stem_matches:
            winner, others = _dedupe_and_pick(src_parts, stem_matches, page_meta)
            result = (winner, others, None)
            resolved = True

    # 3. Page title (case-insensitive)
    if not resolved:
        title_matches = index.by_title_lower.get(lower, ())
        if title_matches:
            winner, others = _dedupe_and_pick(src_parts, title_matches, page_meta)
            result = (winner, others, None)
            resolved = True

    # 4. Front-matter alias (case-insensitive)
    if not resolved:
        alias_matches = index.by_alias_lower.get(lower, ())
        if alias_matches:
            winner, others = _dedupe_and_pick(src_parts, alias_matches, page_meta)
            result = (winner, others, None)

    index.resolve_cache[cache_key] = result
    return result[0], list(result[1]), result[2]


def resolve_wikilink_embed(
    source_page: Page,
    raw_target: str,
    docs_files: Sequence[PurePosixPath],
    *,
    embed_index: EmbedIndex | None = None,
) -> tuple[PurePosixPath | None, list[str], str | None]:
    """Resolve an embedded asset wikilink ``![[file.png]]`` within ``docs_dir``.

    Returns ``(winner_rel, other_candidate_rels, case_mismatch_actual_rel)``.
    """
    norm = raw_target.strip().replace("\\", "/").lstrip("/")
    if norm.startswith("./"):
        norm = norm[2:]
    if not norm:
        return None, [], None

    idx = embed_index if embed_index is not None else build_embed_index(docs_files)
    src_parts = _parent_parts(source_page.rel)
    src_dir_str = "/".join(src_parts) if src_parts else "."
    cache_key = (src_dir_str, norm)
    cached = idx.resolve_cache.get(cache_key)
    if cached is not None:
        w, oth, mis = cached
        return w, list(oth), mis

    file_meta = idx.file_meta

    def _pick(cands: Sequence[PurePosixPath]) -> tuple[PurePosixPath, tuple[str, ...]]:
        if len(cands) == 1:
            return cands[0], ()
        ordered = sorted(
            cands,
            key=lambda p: (
                -_shared_parts_len(src_parts, file_meta[p][0]),
                file_meta[p][1],
                file_meta[p][2],
            ),
        )
        return ordered[0], tuple(file_meta[p][2] for p in ordered[1:])

    result: tuple[PurePosixPath | None, tuple[str, ...], str | None] = (None, (), None)
    if "/" in norm:
        rel_from_page = norm if src_dir_str == "." else f"{src_dir_str}/{norm}"
        for cand in (rel_from_page, norm):
            if cand in idx.file_set:
                result = (idx.file_set[cand], (), None)
                break
            ci = idx.by_lower.get(cand.lower(), ())
            if ci:
                winner, others = _pick(ci)
                result = (winner, others, file_meta[winner][2])
                break
    else:
        matches = idx.by_name_lower.get(norm.lower(), ())
        if matches:
            winner, others = _pick(matches)
            mismatch = file_meta[winner][2] if winner.name != norm else None
            result = (winner, others, mismatch)

    idx.resolve_cache[cache_key] = result
    return result[0], list(result[1]), result[2]


def _wikilink_inline_rule(state: StateInline, silent: bool) -> bool:
    """Parse ``[[...]]`` and ``![[...]]`` wikilink syntax into markdown-it tokens."""
    pos = state.pos
    src = state.src
    max_pos = state.posMax

    is_embed = False
    if pos + 4 <= max_pos and src[pos : pos + 3] == "![[":
        is_embed = True
        start = pos + 3
    elif pos + 3 <= max_pos and src[pos : pos + 2] == "[[":
        start = pos + 2
    else:
        return False

    # Avoid matching triple brackets like [[[x]]].
    if start < max_pos and src[start] == "[":
        return False

    env = state.env
    if env.get("_md2s_wl_src") is not src:
        env["_md2s_wl_src"] = src
        env["_md2s_wl_last_close"] = src.rfind("]]")
        env["_md2s_wl_fail_lo"] = -1
        env["_md2s_wl_fail_hi"] = -1

    last_close: int = env["_md2s_wl_last_close"]
    if last_close == -1 or start > last_close:
        return False
    if env["_md2s_wl_fail_lo"] <= start < env["_md2s_wl_fail_hi"]:
        return False

    scan_limit = min(max_pos, last_close + 2)
    nl_pos = src.find("\n", start, scan_limit)
    end_pos = nl_pos if nl_pos != -1 else scan_limit
    close_pos = src.find("]]", start, end_pos)
    if close_pos == -1:
        env["_md2s_wl_fail_lo"] = start
        env["_md2s_wl_fail_hi"] = end_pos
        return False

    raw_inner = src[start:close_pos]
    if not raw_inner:
        return False
    if "[[" in raw_inner:
        inner_last = raw_inner.rfind("[[")
        env["_md2s_wl_fail_lo"] = start
        env["_md2s_wl_fail_hi"] = start + inner_last
        return False

    if "|" in raw_inner:
        target_spec, custom_label = raw_inner.split("|", 1)
        label = custom_label.strip()
    else:
        target_spec = raw_inner
        label = ""

    target_spec = target_spec.strip()
    if not target_spec:
        return False

    if "#" in target_spec:
        target_part, frag_part = target_spec.split("#", 1)
        target_part = target_part.strip()
        frag_part = frag_part.strip() or None
    else:
        target_part = target_spec
        frag_part = None

    if not target_part and frag_part is None:
        return False

    state.pos = close_pos + 2
    if silent:
        return True

    display_label = label or target_spec
    meta_payload = {
        "raw": raw_inner,
        "target": target_part,
        "fragment": frag_part,
        "label": display_label,
        "embed": is_embed,
    }

    if is_embed:
        tok = state.push("image", "img", 0)
        tok.attrSet("src", target_spec)
        tok.attrSet("alt", "")
        tok.content = display_label
        child = Token("text", "", 0)
        child.content = display_label
        tok.children = [child]
        tok.meta["wikilink"] = meta_payload
    else:
        open_tok = state.push("link_open", "a", 1)
        open_tok.attrSet("href", target_spec)
        open_tok.meta["wikilink"] = meta_payload

        text_tok = state.push("text", "", 0)
        text_tok.content = display_label

        close_tok = state.push("link_close", "a", -1)
        close_tok.meta["wikilink_close"] = True

    return True


def wikilinks_plugin(md: MarkdownIt) -> None:
    """Register the wikilink inline rule before standard Markdown ``link``."""
    md.inline.ruler.before("link", "wikilink", _wikilink_inline_rule)
