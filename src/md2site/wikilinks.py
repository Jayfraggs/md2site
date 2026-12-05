"""Wikilink parsing and candidate resolution for md2site."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath

from markdown_it import MarkdownIt
from markdown_it.rules_inline import StateInline
from markdown_it.token import Token

from md2site.model import Page


def _shared_dir_prefix_len(a: PurePosixPath, b: PurePosixPath) -> int:
    """Return number of leading directory segments shared by ``a`` and ``b``."""
    a_parts = () if a == PurePosixPath(".") else a.parts
    b_parts = () if b == PurePosixPath(".") else b.parts
    count = 0
    for pa, pb in zip(a_parts, b_parts, strict=False):
        if pa != pb:
            break
        count += 1
    return count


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


def build_wikilink_index(pages: Sequence[Page]) -> WikilinkIndex:
    """Construct lookup tables for wikilink resolution in deterministic order."""
    by_rel: dict[str, Page] = {}
    by_rel_no_ext: dict[str, Page] = {}
    by_rel_lower: dict[str, list[Page]] = defaultdict(list)
    by_rel_no_ext_lower: dict[str, list[Page]] = defaultdict(list)
    by_stem_lower: dict[str, list[Page]] = defaultdict(list)
    by_title_lower: dict[str, list[Page]] = defaultdict(list)
    by_alias_lower: dict[str, list[Page]] = defaultdict(list)

    for page in sorted(pages, key=lambda p: p.rel.as_posix()):
        rel_str = page.rel.as_posix()
        no_ext = page.rel.with_suffix("").as_posix()

        by_rel[rel_str] = page
        by_rel_no_ext.setdefault(no_ext, page)
        by_rel_lower[rel_str.lower()].append(page)
        by_rel_no_ext_lower[no_ext.lower()].append(page)
        by_stem_lower[page.rel.stem.lower()].append(page)

        if page.title.strip():
            by_title_lower[page.title.strip().lower()].append(page)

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
    )


def _dedupe_and_pick(
    source_page: Page,
    candidates: Sequence[Page],
) -> tuple[Page, list[str]]:
    unique: dict[PurePosixPath, Page] = {}
    for cand in candidates:
        unique[cand.rel] = cand
    ordered = sorted(
        unique.values(),
        key=lambda c: _nearest_sort_key(source_page.rel.parent, c.rel),
    )
    winner = ordered[0]
    others = [c.rel.as_posix() for c in ordered[1:]]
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

    lower = norm.lower()
    has_slash = "/" in norm
    has_md_ext = lower.endswith((".md", ".markdown"))

    # 1. Exact path (when folder path or explicit .md/.markdown extension is given)
    if has_slash or has_md_ext:
        if has_md_ext:
            if norm in index.by_rel:
                return index.by_rel[norm], [], None
            ci_matches = index.by_rel_lower.get(lower, [])
            if ci_matches:
                winner, others = _dedupe_and_pick(source_page, ci_matches)
                return winner, others, winner.rel.as_posix()
        else:
            if norm in index.by_rel_no_ext:
                return index.by_rel_no_ext[norm], [], None
            ci_matches = index.by_rel_no_ext_lower.get(lower, [])
            if ci_matches:
                winner, others = _dedupe_and_pick(source_page, ci_matches)
                return winner, others, winner.rel.with_suffix("").as_posix()

        # Also check directory/index when folder path is given (e.g. [[guide/]] or [[guide]])
        dir_norm = norm.rstrip("/")
        for idx_name in ("index.md", "index.markdown", "README.md", "README.markdown"):
            cand_rel = f"{dir_norm}/{idx_name}"
            if cand_rel in index.by_rel:
                return index.by_rel[cand_rel], [], None
            ci_dir = index.by_rel_lower.get(cand_rel.lower(), [])
            if ci_dir:
                winner, others = _dedupe_and_pick(source_page, ci_dir)
                return winner, others, winner.rel.as_posix()

    # 2. Filename stem (case-insensitive)
    stem_key = PurePosixPath(norm).stem.lower() if has_md_ext else lower
    if not has_slash:
        stem_matches = index.by_stem_lower.get(stem_key, [])
        if stem_matches:
            winner, others = _dedupe_and_pick(source_page, stem_matches)
            return winner, others, None

    # 3. Page title (case-insensitive)
    title_matches = index.by_title_lower.get(lower, [])
    if title_matches:
        winner, others = _dedupe_and_pick(source_page, title_matches)
        return winner, others, None

    # 4. Front-matter alias (case-insensitive)
    alias_matches = index.by_alias_lower.get(lower, [])
    if alias_matches:
        winner, others = _dedupe_and_pick(source_page, alias_matches)
        return winner, others, None

    return None, [], None


def resolve_wikilink_embed(
    source_page: Page,
    raw_target: str,
    docs_files: Sequence[PurePosixPath],
) -> tuple[PurePosixPath | None, list[str], str | None]:
    """Resolve an embedded asset wikilink ``![[file.png]]`` within ``docs_dir``.

    Returns ``(winner_rel, other_candidate_rels, case_mismatch_actual_rel)``.
    """
    norm = raw_target.strip().replace("\\", "/").lstrip("/")
    if norm.startswith("./"):
        norm = norm[2:]
    if not norm:
        return None, [], None

    file_set = {f.as_posix(): f for f in docs_files}
    by_lower: dict[str, list[PurePosixPath]] = defaultdict(list)
    by_name_lower: dict[str, list[PurePosixPath]] = defaultdict(list)
    for f in sorted(docs_files, key=lambda p: p.as_posix()):
        by_lower[f.as_posix().lower()].append(f)
        by_name_lower[f.name.lower()].append(f)

    if "/" in norm:
        # Check relative to current page directory first, then docs root.
        rel_from_page = (
            norm
            if source_page.rel.parent == PurePosixPath(".")
            else (source_page.rel.parent / norm).as_posix()
        )
        for cand in (rel_from_page, norm):
            if cand in file_set:
                return file_set[cand], [], None
            ci = by_lower.get(cand.lower(), [])
            if ci:
                ordered = sorted(ci, key=lambda p: _nearest_sort_key(source_page.rel.parent, p))
                winner = ordered[0]
                return winner, [p.as_posix() for p in ordered[1:]], winner.as_posix()
        return None, [], None

    matches = by_name_lower.get(norm.lower(), [])
    if not matches:
        return None, [], None

    ordered = sorted(matches, key=lambda p: _nearest_sort_key(source_page.rel.parent, p))
    winner = ordered[0]
    others = [p.as_posix() for p in ordered[1:]]
    mismatch = winner.as_posix() if winner.name != norm else None
    return winner, others, mismatch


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

    close_pos = src.find("]]", start, max_pos)
    if close_pos == -1:
        return False

    raw_inner = src[start:close_pos]
    if not raw_inner or "\n" in raw_inner or "[[" in raw_inner:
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

    state.pos = close_pos + 2
    return True


def wikilinks_plugin(md: MarkdownIt) -> None:
    """Register the wikilink inline rule before standard Markdown ``link``."""
    md.inline.ruler.before("link", "wikilink", _wikilink_inline_rule)
