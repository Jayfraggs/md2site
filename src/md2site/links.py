"""Link resolution and token rewriting across docs and repository sources."""

from __future__ import annotations

import heapq
import os
import posixpath
import re
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Literal
from urllib.parse import quote, unquote

from markdown_it.token import Token

from md2site.aliases import AliasTable, build_alias_table, parse_alias_declaration
from md2site.config import Config
from md2site.diagnostics import (
    MD2S001,
    MD2S002,
    MD2S003,
    MD2S004,
    MD2S005,
    MD2S006,
    MD2S007,
    MD2S008,
    MD2S010,
    MD2S011,
    MD2S012,
    MD2S021,
    MD2S023,
    MD2S027,
    Collector,
    suggest_match,
)
from md2site.globs import CompiledGlob, compile_glob
from md2site.graph import build_link_graph
from md2site.markdown import extract_page_anchors
from md2site.model import AssetCopy, Page, Site
from md2site.paths import quote_posix_path, rel_url
from md2site.scanner import DEFAULT_EXCLUDE_DIRS, ExcludeMatcher
from md2site.site_files import collect_meta_assets, read_image_dimensions
from md2site.slug import _base_slug
from md2site.wikilinks import (
    EmbedIndex,
    WikilinkIndex,
    build_embed_index,
    build_wikilink_index,
    resolve_wikilink_embed,
    resolve_wikilink_page,
)

Kind = Literal[
    "external",
    "external_scheme",
    "mailto_tel",
    "anchor",
    "absolute",
    "relative",
    "empty",
    "scheme_ignored",
]

_FRAG_LINE_RE = re.compile(r"^L(\d+)(?:-L?(\d+))?$")
_COLON_LINE_RE = re.compile(r":(\d+)(?:-(\d+))?$")
_WINDOWS_DRIVE_RE = re.compile(r"^([A-Za-z]:)/(.*)$")
_INDEX_CANDIDATES = (
    "index.md",
    "index.mdx",
    "index.markdown",
    "README.md",
    "README.mdx",
    "README.markdown",
)
_INDEX_PRECEDENCE = {name: idx for idx, name in enumerate(_INDEX_CANDIDATES)}
_MD_EXTENSIONS = frozenset({".md", ".mdx", ".markdown"})
_DOT_POSIX = PurePosixPath(".")
_MAX_SCHEME_LEN = 64
_DANGEROUS_SCHEMES = frozenset({"javascript", "data", "vbscript"})


@dataclass(frozen=True)
class Resolution:
    """Result of resolving a relative or root-relative link target."""

    kind: Literal["page", "doc_asset", "repo_file", "broken"]
    target: Path | None
    fragment: str | None
    line_spec: str | None
    page: Page | None = None
    case_mismatch_of: str | None = None
    escapes_repo: bool = False
    broken_code: str | None = None
    query: str | None = None
    ambiguous_dir_page: Page | None = None
    broken_message: str | None = None
    from_excluded_dir: bool = False


def scan_uri_scheme(href: str) -> str | None:
    """Scan an RFC 3986 URI scheme in O(min(N, 64)) time without regex backtracking.

    Matches ``^[A-Za-z][A-Za-z0-9+.-]*:``, excluding Windows drive paths
    (``^[A-Za-z]:[\\\\/]``) and dotted filenames with trailing line numbers
    (such as ``server.py:42``). Returns the lowercased scheme or ``None``.
    """
    stripped = href.strip()
    if not stripped:
        return None
    first = stripped[0]
    if not (("A" <= first <= "Z") or ("a" <= first <= "z")):
        return None
    limit = min(len(stripped), _MAX_SCHEME_LEN + 1)
    if ":" not in stripped[:limit]:
        return None

    for i in range(1, limit):
        ch = stripped[i]
        if ch == ":":
            if i == 1 and len(stripped) > 2 and stripped[2] in ("/", "\\"):
                return None
            prefix = stripped[:i]
            if "." in prefix and _COLON_LINE_RE.match(stripped[i:]):
                return None
            return prefix.lower()
        if not (("A" <= ch <= "Z") or ("a" <= ch <= "z") or ("0" <= ch <= "9") or ch in "+.-"):
            return None
    return None


def classify_with_scheme(href: str) -> tuple[Kind, str | None]:
    """Classify an ``href``/``src`` string and return ``(kind, lower_scheme)``."""
    stripped = href.strip()
    if not stripped:
        return "empty", None
    first = stripped[0]
    if first == "#":
        return "anchor", None
    if first == ".":
        return "relative", None
    if stripped.startswith("//"):
        return "external", None
    if first == "/":
        return "absolute", None
    scheme = scan_uri_scheme(stripped)
    if scheme is not None:
        if scheme in ("http", "https"):
            return "external", scheme
        if scheme in ("mailto", "tel"):
            return "mailto_tel", scheme
        if scheme in _DANGEROUS_SCHEMES:
            return "scheme_ignored", scheme
        return "external_scheme", scheme
    return "relative", None


def classify(href: str) -> Kind:
    """Classify an ``href``/``src`` string into its link category."""
    return classify_with_scheme(href)[0]


def _normalize_line_spec(start: str, end: str | None) -> str:
    if end is not None:
        return f"L{start}-L{end}"
    return f"L{start}"


def _extract_path_fragment_and_lines(
    href: str,
) -> tuple[str, str | None, str | None, str | None, str | None]:
    """Split ``href`` into ``(path, query, fragment, frag_line_spec, colon_line_spec)``."""
    if "#" in href:
        pre_frag, raw_frag = href.split("#", 1)
    else:
        pre_frag, raw_frag = href, None

    if "?" in pre_frag:
        path_part, raw_query = pre_frag.split("?", 1)
        if not raw_query:
            raw_query = None
    else:
        path_part, raw_query = pre_frag, None

    frag_line_spec: str | None = None
    if raw_frag is not None:
        frag_match = _FRAG_LINE_RE.match(raw_frag)
        if frag_match:
            frag_line_spec = _normalize_line_spec(frag_match.group(1), frag_match.group(2))

    colon_line_spec: str | None = None
    # Avoid stripping `:80` or Windows `C:` when there is no path before colon.
    if ":" in path_part:
        colon_match = _COLON_LINE_RE.search(path_part)
        if colon_match and colon_match.start() > 1:
            colon_line_spec = _normalize_line_spec(colon_match.group(1), colon_match.group(2))
            path_part = path_part[: colon_match.start()]

    return path_part, raw_query, raw_frag, frag_line_spec, colon_line_spec


def _norm_path(path: Path) -> Path:
    return Path(os.path.normpath(str(path)))


def _lexical_join(base: Path, rel_posix: str) -> Path:
    """Join ``base`` with a relative POSIX path lexically without touching disk."""
    combined = posixpath.normpath(posixpath.join(base.as_posix(), rel_posix))
    return Path(combined)


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _rel_posix(path: Path, root: Path) -> PurePosixPath:
    rel = path.relative_to(root).as_posix()
    return PurePosixPath(".") if rel == "." else PurePosixPath(rel)


@dataclass(frozen=True)
class CleanLinkTables:
    """Precomputed O(1) string-keyed lookup tables for strict and clean link resolution."""

    pages_by_str: dict[str, Page]
    pages_lower: dict[str, Page]
    by_out_path: dict[str, Page]
    by_out_path_lower: dict[str, Page]
    dir_index_map: dict[str, Page]
    dir_index_lower: dict[str, Page]
    by_clean_file: dict[str, Page]
    by_clean_file_lower: dict[str, Page]
    docs_non_md_set: frozenset[str]
    docs_non_md_lower: dict[str, str]
    docs_dirs: frozenset[str]
    docs_dirs_lower: dict[str, str]
    has_scan_sets: bool = False
    exclude_matcher: ExcludeMatcher | None = None


def _is_excluded_doc_rel(doc_rel_str: str, matcher: ExcludeMatcher | None) -> bool:
    """Return True when ``doc_rel_str`` lies inside an excluded or hidden directory/glob."""
    if not doc_rel_str or doc_rel_str == ".":
        return False
    if (
        matcher is None
        and doc_rel_str[0] != "."
        and "/." not in doc_rel_str
        and "node_modules" not in doc_rel_str
        and "__pycache__" not in doc_rel_str
    ):
        return False
    parts = doc_rel_str.split("/")
    for seg in parts:
        if seg in DEFAULT_EXCLUDE_DIRS or seg.startswith("."):
            return True
    if matcher is not None:
        rel_posix = PurePosixPath(doc_rel_str)
        if matcher.matches_file(rel_posix):
            return True
        for i in range(1, len(parts)):
            if matcher.matches_dir(PurePosixPath("/".join(parts[:i]))):
                return True
    return False


def build_clean_tables(
    pages_by_rel: Mapping[PurePosixPath, Page],
    docs_non_md_files: Sequence[PurePosixPath] = (),
    docs_dirs: frozenset[PurePosixPath] | set[PurePosixPath] = frozenset(),
    *,
    has_scan_sets: bool = False,
    exclude: tuple[str, ...] = (),
) -> CleanLinkTables:
    """Build deterministic precomputed lookup tables once per build/index."""
    pages_by_str: dict[str, Page] = {}
    pages_lower: dict[str, Page] = {}
    by_out_path: dict[str, Page] = {}
    by_out_path_lower: dict[str, Page] = {}
    dir_index_map: dict[str, Page] = {}
    dir_index_rank: dict[str, int] = {}
    dir_index_lower: dict[str, Page] = {}
    by_clean_file: dict[str, Page] = {}
    clean_file_rank: dict[str, int] = {}
    by_clean_file_lower: dict[str, Page] = {}
    known_dirs: set[str] = {d.as_posix() for d in docs_dirs}

    for rel, page in sorted(pages_by_rel.items(), key=lambda kv: kv[0].as_posix()):
        rel_str = rel.as_posix()
        pages_by_str[rel_str] = page
        pages_lower.setdefault(rel_str.lower(), page)

        out_str = page.out_rel.as_posix()
        by_out_path.setdefault(out_str, page)
        by_out_path_lower.setdefault(out_str.lower(), page)

        slash = rel_str.rfind("/")
        name = rel_str[slash + 1 :] if slash != -1 else rel_str
        dot = name.rfind(".")
        if dot > 0:
            clean_str = rel_str[: len(rel_str) - (len(name) - dot)]
            ext_lower = name[dot:].lower()
        else:
            clean_str = rel_str
            ext_lower = ""
        ext_rank = (
            0
            if ext_lower == ".md"
            else (1 if ext_lower == ".mdx" else (2 if ext_lower == ".markdown" else 3))
        )
        prev_rank = clean_file_rank.get(clean_str)
        if prev_rank is None or ext_rank < prev_rank:
            clean_file_rank[clean_str] = ext_rank
            by_clean_file[clean_str] = page
        by_clean_file_lower.setdefault(clean_str.lower(), page)

        parent_str = rel_str[:slash] if slash != -1 else "."
        idx_rank = _INDEX_PRECEDENCE.get(name)
        if idx_rank is not None:
            prev_dir_rank = dir_index_rank.get(parent_str)
            if prev_dir_rank is None or idx_rank < prev_dir_rank:
                dir_index_rank[parent_str] = idx_rank
                dir_index_map[parent_str] = page

        if parent_str != ".":
            cur = parent_str
            while cur:
                if cur in known_dirs:
                    break
                known_dirs.add(cur)
                p_slash = cur.rfind("/")
                cur = cur[:p_slash] if p_slash != -1 else ""

    for dir_str, idx_page in sorted(dir_index_map.items()):
        dir_index_lower.setdefault(dir_str.lower(), idx_page)

    non_md_list = sorted(p.as_posix() for p in docs_non_md_files)
    non_md_set = frozenset(non_md_list)
    non_md_lower: dict[str, str] = {}
    for asset_str in non_md_list:
        non_md_lower.setdefault(asset_str.lower(), asset_str)
        a_slash = asset_str.rfind("/")
        if a_slash != -1:
            cur = asset_str[:a_slash]
            while cur:
                if cur in known_dirs:
                    break
                known_dirs.add(cur)
                p_slash = cur.rfind("/")
                cur = cur[:p_slash] if p_slash != -1 else ""
    # Ensure deterministic lexicographical first-wins on case collisions
    non_md_lower_sorted: dict[str, str] = {}
    for asset_str in non_md_list:
        non_md_lower_sorted.setdefault(asset_str.lower(), asset_str)

    frozen_dirs = frozenset(known_dirs)
    dirs_lower: dict[str, str] = {}
    for d in sorted(frozen_dirs):
        dirs_lower.setdefault(d.lower(), d)

    return CleanLinkTables(
        pages_by_str=pages_by_str,
        pages_lower=pages_lower,
        by_out_path=by_out_path,
        by_out_path_lower=by_out_path_lower,
        dir_index_map=dir_index_map,
        dir_index_lower=dir_index_lower,
        by_clean_file=by_clean_file,
        by_clean_file_lower=by_clean_file_lower,
        docs_non_md_set=non_md_set,
        docs_non_md_lower=non_md_lower_sorted,
        docs_dirs=frozen_dirs,
        docs_dirs_lower=dirs_lower,
        has_scan_sets=has_scan_sets,
        exclude_matcher=ExcludeMatcher(exclude) if exclude else None,
    )


def _is_broken_page_like_str(doc_rel_str: str, ends_with_slash: bool, *, link_style: str) -> bool:
    _, suffix = posixpath.splitext(doc_rel_str)
    suffix_lower = suffix.lower()
    if suffix_lower in _MD_EXTENSIONS or ends_with_slash or suffix_lower == "":
        return True
    if link_style == "auto":
        if suffix_lower in (".html", ".htm"):
            return True
        if len(suffix_lower) > 1 and suffix_lower[1:].isdigit():
            return True
    return False


def _resolve_excluded_repo_file(
    doc_rel_str: str,
    docs_norm: Path,
    repo_root: Path,
    raw_frag: str | None,
    raw_query: str | None,
    colon_line_spec: str | None,
    frag_line_spec: str | None,
    exists: Callable[[Path], bool],
    is_dir: Callable[[Path], bool] | None,
    case_lookup: Callable[[Path], Path | None] | None,
) -> Resolution | None:
    repo_norm = _norm_path(repo_root)
    t_abs = docs_norm / doc_rel_str
    if not _is_within(t_abs, repo_norm):
        return Resolution(
            kind="broken",
            target=t_abs,
            fragment=raw_frag,
            line_spec=colon_line_spec or frag_line_spec,
            escapes_repo=True,
            broken_code=MD2S007,
            query=raw_query,
        )
    line_spec = colon_line_spec or frag_line_spec
    repo_frag = None if frag_line_spec else raw_frag
    target_is_dir = is_dir is not None and is_dir(t_abs)
    if not target_is_dir and exists(t_abs):
        mismatch_repo: str | None = None
        if case_lookup is not None:
            actual = case_lookup(t_abs)
            if actual is not None and _rel_posix(actual, repo_norm) != _rel_posix(t_abs, repo_norm):
                mismatch_repo = _rel_posix(actual, repo_norm).as_posix()
                t_abs = actual
        return Resolution(
            kind="repo_file",
            target=t_abs,
            fragment=repo_frag,
            line_spec=line_spec,
            case_mismatch_of=mismatch_repo,
            query=raw_query,
            from_excluded_dir=True,
        )
    if case_lookup is not None:
        actual = case_lookup(t_abs)
        if (
            actual is not None
            and _is_within(actual, repo_norm)
            and (is_dir is None or not is_dir(actual))
        ):
            return Resolution(
                kind="repo_file",
                target=actual,
                fragment=repo_frag,
                line_spec=line_spec,
                case_mismatch_of=_rel_posix(actual, repo_norm).as_posix(),
                query=raw_query,
                from_excluded_dir=True,
            )
    return None


def resolve_relative(
    page: Page,
    href: str,
    *,
    docs_dir: Path,
    repo_root: Path,
    pages_by_rel: Mapping[PurePosixPath, Page],
    exists: Callable[[Path], bool],
    is_dir: Callable[[Path], bool] | None = None,
    case_lookup: Callable[[Path], Path | None] | None = None,
    link_style: str = "auto",
    tables: CleanLinkTables | None = None,
    include_broken_target: bool = True,
    url_prefix: str = "",
    alias_table: AliasTable | None = None,
    _base_dir_override: PurePosixPath | None = None,
    _allow_permalink_base: bool = True,
) -> Resolution:
    """Resolve a relative or docs-root-absolute target via precomputed tables / predicates."""
    stripped = href.strip()
    path_part, raw_query, raw_frag, frag_line_spec, colon_line_spec = (
        _extract_path_fragment_and_lines(stripped)
    )

    is_root_abs = path_part.startswith("/")
    if not is_root_abs and path_part == "":
        return Resolution(
            kind="page",
            target=page.src,
            fragment=raw_frag,
            line_spec=None,
            page=page,
            query=raw_query,
        )

    clean_raw = path_part if "\\" not in path_part else path_part.replace("\\", "/")
    ends_with_slash = clean_raw.endswith("/")
    decoded = unquote(clean_raw) if "%" in clean_raw else clean_raw
    if is_root_abs:
        decoded = "/" + decoded.lstrip("/")
        if url_prefix and (decoded == url_prefix or decoded.startswith(f"{url_prefix}/")):
            decoded = decoded[len(url_prefix) :]
        decoded = decoded.lstrip("/")

    if tables is None:
        tables = build_clean_tables(pages_by_rel)

    if is_root_abs:
        doc_rel_str = "." if not decoded else posixpath.normpath(decoded)
    else:
        if _base_dir_override is not None:
            page_dir_str = _base_dir_override.as_posix()
        else:
            rel_s = page.rel.as_posix()
            slash_idx = rel_s.rfind("/")
            page_dir_str = "." if slash_idx == -1 else rel_s[:slash_idx]
        if page_dir_str == ".":
            if decoded in ("", "."):
                doc_rel_str = "."
            elif (
                decoded.startswith("./")
                and "/" not in decoded[2:]
                and decoded[2:] not in ("", ".", "..")
            ):
                doc_rel_str = decoded[2:]
            elif "/" not in decoded and decoded not in (".", ".."):
                doc_rel_str = decoded
            else:
                doc_rel_str = posixpath.normpath(decoded)
        else:
            joined = f"{page_dir_str}/{decoded}" if decoded not in ("", ".") else page_dir_str
            doc_rel_str = posixpath.normpath(joined)

    escapes_docs = (
        doc_rel_str == ".."
        or doc_rel_str.startswith(("../", "/"))
        or (":" in doc_rel_str and bool(_WINDOWS_DRIVE_RE.match(doc_rel_str)))
    )

    if not escapes_docs:
        _docs_norm_cache: Path | None = docs_dir if tables.has_scan_sets else None

        def _docs_norm() -> Path:
            nonlocal _docs_norm_cache
            if _docs_norm_cache is None:
                _docs_norm_cache = _norm_path(docs_dir)
            return _docs_norm_cache

        def _target_abs() -> Path:
            dn = _docs_norm()
            return dn if doc_rel_str == "." else dn / doc_rel_str

        def _exact_doc_asset() -> bool:
            if ends_with_slash:
                return False
            if tables.has_scan_sets:
                return doc_rel_str in tables.docs_non_md_set
            t_abs = _target_abs()
            target_is_dir = is_dir is not None and is_dir(t_abs)
            return not target_is_dir and exists(t_abs)

        def _is_known_doc_dir() -> bool:
            if doc_rel_str in tables.dir_index_map or doc_rel_str in tables.docs_dirs:
                return True
            if tables.has_scan_sets:
                return False
            return is_dir is not None and is_dir(_target_abs())

        if link_style == "strict":
            # 1. Exact page match
            if doc_rel_str != "." and doc_rel_str in tables.pages_by_str:
                matched_page = tables.pages_by_str[doc_rel_str]
                return Resolution(
                    kind="page",
                    target=matched_page.src,
                    fragment=raw_frag,
                    line_spec=None,
                    page=matched_page,
                    query=raw_query,
                )

            # 2. Directory index match (e.g. "dir/", "dir", "./", "/")
            _, suffix = posixpath.splitext(doc_rel_str)
            check_as_dir = (
                ends_with_slash or doc_rel_str == "." or suffix == "" or _is_known_doc_dir()
            )
            if check_as_dir:
                matched_dir = tables.dir_index_map.get(doc_rel_str)
                if matched_dir is not None:
                    return Resolution(
                        kind="page",
                        target=matched_dir.src,
                        fragment=raw_frag,
                        line_spec=None,
                        page=matched_dir,
                        query=raw_query,
                    )
                ci_dir = tables.dir_index_lower.get(doc_rel_str.lower())
                if ci_dir is not None:
                    return Resolution(
                        kind="page",
                        target=ci_dir.src,
                        fragment=raw_frag,
                        line_spec=None,
                        page=ci_dir,
                        case_mismatch_of=ci_dir.rel.as_posix(),
                        query=raw_query,
                    )
                if ends_with_slash or _is_known_doc_dir():
                    return Resolution(
                        kind="broken",
                        target=_target_abs(),
                        fragment=raw_frag,
                        line_spec=None,
                        broken_code=MD2S001,
                        query=raw_query,
                    )

            # 3. Case-insensitive fallback for pages
            if doc_rel_str != ".":
                ci_page = tables.pages_lower.get(doc_rel_str.lower())
                if ci_page is not None:
                    return Resolution(
                        kind="page",
                        target=ci_page.src,
                        fragment=raw_frag,
                        line_spec=None,
                        page=ci_page,
                        case_mismatch_of=ci_page.rel.as_posix(),
                        query=raw_query,
                    )

            # 4. Excluded repo-file or non-Markdown doc asset (exact first, then case fallback)
            if (
                doc_rel_str != "."
                and not ends_with_slash
                and _is_excluded_doc_rel(doc_rel_str, tables.exclude_matcher)
            ):
                excluded_res = _resolve_excluded_repo_file(
                    doc_rel_str,
                    _docs_norm(),
                    repo_root,
                    raw_frag,
                    raw_query,
                    colon_line_spec,
                    frag_line_spec,
                    exists,
                    is_dir,
                    case_lookup,
                )
                if excluded_res is not None:
                    return excluded_res
            if doc_rel_str != "." and _exact_doc_asset():
                t_abs = _target_abs()
                mismatch_rel: str | None = None
                if not tables.has_scan_sets and case_lookup is not None:
                    actual = case_lookup(t_abs)
                    if (
                        actual is not None
                        and _rel_posix(actual, _docs_norm()).as_posix() != doc_rel_str
                    ):
                        mismatch_rel = _rel_posix(actual, _docs_norm()).as_posix()
                        t_abs = actual
                return Resolution(
                    kind="doc_asset",
                    target=t_abs,
                    fragment=raw_frag,
                    line_spec=colon_line_spec or frag_line_spec,
                    case_mismatch_of=mismatch_rel,
                    query=raw_query,
                )

            if doc_rel_str != ".":
                if tables.has_scan_sets:
                    actual_asset = tables.docs_non_md_lower.get(doc_rel_str.lower())
                    if actual_asset is not None:
                        return Resolution(
                            kind="doc_asset",
                            target=_docs_norm() / actual_asset,
                            fragment=raw_frag,
                            line_spec=colon_line_spec or frag_line_spec,
                            case_mismatch_of=actual_asset,
                            query=raw_query,
                        )
                    if tables.exclude_matcher is not None and case_lookup is not None:
                        actual = case_lookup(_target_abs())
                        if actual is not None and (is_dir is None or not is_dir(actual)):
                            actual_rel = _rel_posix(actual, _docs_norm()).as_posix()
                            if _is_excluded_doc_rel(actual_rel, tables.exclude_matcher):
                                repo_norm = _norm_path(repo_root)
                                if _is_within(actual, repo_norm):
                                    line_spec = colon_line_spec or frag_line_spec
                                    return Resolution(
                                        kind="repo_file",
                                        target=actual,
                                        fragment=None if frag_line_spec else raw_frag,
                                        line_spec=line_spec,
                                        case_mismatch_of=_rel_posix(actual, repo_norm).as_posix(),
                                        query=raw_query,
                                        from_excluded_dir=True,
                                    )
                elif case_lookup is not None:
                    actual = case_lookup(_target_abs())
                    if actual is not None and (is_dir is None or not is_dir(actual)):
                        actual_rel = _rel_posix(actual, _docs_norm()).as_posix()
                        return Resolution(
                            kind="doc_asset",
                            target=actual,
                            fragment=raw_frag,
                            line_spec=colon_line_spec or frag_line_spec,
                            case_mismatch_of=actual_rel,
                            query=raw_query,
                        )

            if alias_table is not None:
                alias_page, alias_case = alias_table.lookup(
                    doc_rel_str, ends_with_slash=ends_with_slash
                )
                if alias_page is not None:
                    return Resolution(
                        kind="page",
                        target=alias_page.src,
                        fragment=raw_frag,
                        line_spec=None,
                        page=alias_page,
                        case_mismatch_of=alias_case,
                        query=raw_query,
                    )

            is_md_like = _is_broken_page_like_str(doc_rel_str, ends_with_slash, link_style="strict")
            return Resolution(
                kind="broken",
                target=_target_abs(),
                fragment=raw_frag,
                line_spec=colon_line_spec or frag_line_spec,
                broken_code=MD2S001 if is_md_like else MD2S002,
                query=raw_query,
            )

        # link_style == "auto"
        if doc_rel_str == ".":
            root_idx = tables.dir_index_map.get(".")
            if root_idx is not None:
                return Resolution(
                    kind="page",
                    target=root_idx.src,
                    fragment=raw_frag,
                    line_spec=None,
                    page=root_idx,
                    query=raw_query,
                )
            ci_root_idx = tables.dir_index_lower.get(".")
            if ci_root_idx is not None:
                return Resolution(
                    kind="page",
                    target=ci_root_idx.src,
                    fragment=raw_frag,
                    line_spec=None,
                    page=ci_root_idx,
                    case_mismatch_of=ci_root_idx.rel.as_posix(),
                    query=raw_query,
                )
            if alias_table is not None:
                alias_page, alias_case = alias_table.lookup(".", ends_with_slash=ends_with_slash)
                if alias_page is not None:
                    return Resolution(
                        kind="page",
                        target=alias_page.src,
                        fragment=raw_frag,
                        line_spec=None,
                        page=alias_page,
                        case_mismatch_of=alias_case,
                        query=raw_query,
                    )
            root_is_dir = is_dir is None or is_dir(_docs_norm())
            return Resolution(
                kind="broken",
                target=_docs_norm(),
                fragment=raw_frag,
                line_spec=None,
                broken_code=MD2S001,
                query=raw_query,
                broken_message=f"directory has no index page: {href}" if root_is_dir else None,
            )

        # Step 1: Exact file exists (page, excluded repo file, or non-Markdown asset)
        _, suffix = posixpath.splitext(doc_rel_str)
        suffix_lower = suffix.lower()
        if not ends_with_slash:
            matched_page = tables.pages_by_str.get(doc_rel_str)
            if matched_page is not None:
                return Resolution(
                    kind="page",
                    target=matched_page.src,
                    fragment=raw_frag,
                    line_spec=None,
                    page=matched_page,
                    query=raw_query,
                )
            if suffix_lower in _MD_EXTENSIONS:
                ci_page = tables.pages_lower.get(doc_rel_str.lower())
                if ci_page is not None:
                    return Resolution(
                        kind="page",
                        target=ci_page.src,
                        fragment=raw_frag,
                        line_spec=None,
                        page=ci_page,
                        case_mismatch_of=ci_page.rel.as_posix(),
                        query=raw_query,
                    )
            if _is_excluded_doc_rel(doc_rel_str, tables.exclude_matcher):
                excluded_res = _resolve_excluded_repo_file(
                    doc_rel_str,
                    _docs_norm(),
                    repo_root,
                    raw_frag,
                    raw_query,
                    colon_line_spec,
                    frag_line_spec,
                    exists,
                    is_dir,
                    case_lookup,
                )
                if excluded_res is not None:
                    return excluded_res
            if _exact_doc_asset():
                t_abs = _target_abs()
                mismatch_rel = None
                if not tables.has_scan_sets and case_lookup is not None:
                    actual = case_lookup(t_abs)
                    if (
                        actual is not None
                        and _rel_posix(actual, _docs_norm()).as_posix() != doc_rel_str
                    ):
                        mismatch_rel = _rel_posix(actual, _docs_norm()).as_posix()
                        t_abs = actual
                return Resolution(
                    kind="doc_asset",
                    target=t_abs,
                    fragment=raw_frag,
                    line_spec=colon_line_spec or frag_line_spec,
                    case_mismatch_of=mismatch_rel,
                    query=raw_query,
                )

        # Step 2: Ends with .html / .htm -> lookup by output path
        if not ends_with_slash and suffix_lower in (".html", ".htm"):
            out_lookup = f"{doc_rel_str[:-4]}.html" if suffix_lower == ".htm" else doc_rel_str
            matched_out = tables.by_out_path.get(out_lookup)
            if matched_out is not None:
                return Resolution(
                    kind="page",
                    target=matched_out.src,
                    fragment=raw_frag,
                    line_spec=None,
                    page=matched_out,
                    query=raw_query,
                )
            ci_out = tables.by_out_path_lower.get(out_lookup.lower())
            if ci_out is not None:
                return Resolution(
                    kind="page",
                    target=ci_out.src,
                    fragment=raw_frag,
                    line_spec=None,
                    page=ci_out,
                    case_mismatch_of=ci_out.rel.as_posix(),
                    query=raw_query,
                )
            if alias_table is not None:
                # Normalize .htm -> .html for alias lookup too
                alias_page, alias_case = alias_table.lookup(out_lookup, ends_with_slash=False)
                if alias_page is not None:
                    return Resolution(
                        kind="page",
                        target=alias_page.src,
                        fragment=raw_frag,
                        line_spec=None,
                        page=alias_page,
                        case_mismatch_of=alias_case,
                        query=raw_query,
                    )
            return Resolution(
                kind="broken",
                target=_target_abs(),
                fragment=raw_frag,
                line_spec=None,
                broken_code=MD2S001,
                query=raw_query,
            )

        # Step 3: Explicit trailing slash -> directory index only
        if ends_with_slash:
            matched_dir = tables.dir_index_map.get(doc_rel_str)
            if matched_dir is not None:
                return Resolution(
                    kind="page",
                    target=matched_dir.src,
                    fragment=raw_frag,
                    line_spec=None,
                    page=matched_dir,
                    query=raw_query,
                )
            ci_dir = tables.dir_index_lower.get(doc_rel_str.lower())
            if ci_dir is not None:
                return Resolution(
                    kind="page",
                    target=ci_dir.src,
                    fragment=raw_frag,
                    line_spec=None,
                    page=ci_dir,
                    case_mismatch_of=ci_dir.rel.as_posix(),
                    query=raw_query,
                )
            dir_exists = (
                _is_known_doc_dir()
                or doc_rel_str.lower() in tables.docs_dirs_lower
                or (
                    _is_excluded_doc_rel(doc_rel_str, tables.exclude_matcher)
                    and is_dir is not None
                    and is_dir(_target_abs())
                )
            )
            if not dir_exists:
                clean_slash_match = tables.by_clean_file.get(doc_rel_str)
                if clean_slash_match is not None:
                    return Resolution(
                        kind="page",
                        target=clean_slash_match.src,
                        fragment=raw_frag,
                        line_spec=None,
                        page=clean_slash_match,
                        query=raw_query,
                    )
                ci_slash_match = tables.by_clean_file_lower.get(doc_rel_str.lower())
                if ci_slash_match is not None:
                    return Resolution(
                        kind="page",
                        target=ci_slash_match.src,
                        fragment=raw_frag,
                        line_spec=None,
                        page=ci_slash_match,
                        case_mismatch_of=ci_slash_match.rel.as_posix(),
                        query=raw_query,
                    )
            if alias_table is not None:
                alias_page, alias_case = alias_table.lookup(doc_rel_str, ends_with_slash=True)
                if alias_page is not None:
                    return Resolution(
                        kind="page",
                        target=alias_page.src,
                        fragment=raw_frag,
                        line_spec=None,
                        page=alias_page,
                        case_mismatch_of=alias_case,
                        query=raw_query,
                    )
            if _allow_permalink_base and not is_root_abs and page.meta:
                for fm_k in ("permalink", "url", "slug"):
                    fm_v = page.meta.get(fm_k)
                    if isinstance(fm_v, str) and fm_v.strip():
                        p_decl = parse_alias_declaration(fm_v.strip(), url_prefix=url_prefix)
                        if p_decl is not None and p_decl[1].parent != page.rel.parent:
                            alt_res = resolve_relative(
                                page,
                                href,
                                docs_dir=docs_dir,
                                repo_root=repo_root,
                                pages_by_rel=pages_by_rel,
                                exists=exists,
                                is_dir=is_dir,
                                case_lookup=case_lookup,
                                link_style=link_style,
                                tables=tables,
                                include_broken_target=include_broken_target,
                                url_prefix=url_prefix,
                                alias_table=alias_table,
                                _base_dir_override=p_decl[1].parent,
                                _allow_permalink_base=False,
                            )
                            if alt_res.kind != "broken":
                                return alt_res
            return Resolution(
                kind="broken",
                target=_target_abs(),
                fragment=raw_frag,
                line_spec=None,
                broken_code=MD2S001,
                query=raw_query,
                broken_message=f"directory has no index page: {href}" if dir_exists else None,
            )

        # Step 4: Extensionless probe (including dotted segments like v1.2)
        clean_match = tables.by_clean_file.get(doc_rel_str)
        if clean_match is not None:
            ambig_dir = tables.dir_index_map.get(doc_rel_str)
            return Resolution(
                kind="page",
                target=clean_match.src,
                fragment=raw_frag,
                line_spec=None,
                page=clean_match,
                query=raw_query,
                ambiguous_dir_page=ambig_dir,
            )
        doc_rel_lower = doc_rel_str.lower()
        ci_clean = tables.by_clean_file_lower.get(doc_rel_lower)
        if ci_clean is not None:
            ambig_dir = tables.dir_index_map.get(ci_clean.rel.with_suffix("").as_posix())
            if ambig_dir is None:
                ambig_dir = tables.dir_index_lower.get(doc_rel_lower)
            return Resolution(
                kind="page",
                target=ci_clean.src,
                fragment=raw_frag,
                line_spec=None,
                page=ci_clean,
                case_mismatch_of=ci_clean.rel.as_posix(),
                query=raw_query,
                ambiguous_dir_page=ambig_dir,
            )

        matched_dir = tables.dir_index_map.get(doc_rel_str)
        if matched_dir is not None:
            return Resolution(
                kind="page",
                target=matched_dir.src,
                fragment=raw_frag,
                line_spec=None,
                page=matched_dir,
                query=raw_query,
            )
        ci_dir = tables.dir_index_lower.get(doc_rel_lower)
        if ci_dir is not None:
            return Resolution(
                kind="page",
                target=ci_dir.src,
                fragment=raw_frag,
                line_spec=None,
                page=ci_dir,
                case_mismatch_of=ci_dir.rel.as_posix(),
                query=raw_query,
            )

        if (
            _is_known_doc_dir()
            or doc_rel_lower in tables.docs_dirs_lower
            or (
                _is_excluded_doc_rel(doc_rel_str, tables.exclude_matcher)
                and is_dir is not None
                and is_dir(_target_abs())
            )
        ):
            return Resolution(
                kind="broken",
                target=_target_abs(),
                fragment=raw_frag,
                line_spec=None,
                broken_code=MD2S001,
                query=raw_query,
                broken_message=f"directory has no index page: {href}",
            )

        # Case-insensitive doc asset or excluded repo-file fallback
        if tables.has_scan_sets:
            actual_asset = tables.docs_non_md_lower.get(doc_rel_lower)
            if actual_asset is not None:
                return Resolution(
                    kind="doc_asset",
                    target=_docs_norm() / actual_asset,
                    fragment=raw_frag,
                    line_spec=colon_line_spec or frag_line_spec,
                    case_mismatch_of=actual_asset,
                    query=raw_query,
                )
            if tables.exclude_matcher is not None and case_lookup is not None:
                actual = case_lookup(_target_abs())
                if actual is not None and (is_dir is None or not is_dir(actual)):
                    actual_rel = _rel_posix(actual, _docs_norm()).as_posix()
                    if _is_excluded_doc_rel(actual_rel, tables.exclude_matcher):
                        repo_norm = _norm_path(repo_root)
                        if _is_within(actual, repo_norm):
                            line_spec = colon_line_spec or frag_line_spec
                            return Resolution(
                                kind="repo_file",
                                target=actual,
                                fragment=None if frag_line_spec else raw_frag,
                                line_spec=line_spec,
                                case_mismatch_of=_rel_posix(actual, repo_norm).as_posix(),
                                query=raw_query,
                                from_excluded_dir=True,
                            )
        elif case_lookup is not None:
            actual = case_lookup(_target_abs())
            if actual is not None and (is_dir is None or not is_dir(actual)):
                actual_rel = _rel_posix(actual, _docs_norm()).as_posix()
                return Resolution(
                    kind="doc_asset",
                    target=actual,
                    fragment=raw_frag,
                    line_spec=colon_line_spec or frag_line_spec,
                    case_mismatch_of=actual_rel,
                    query=raw_query,
                )

        # Step 4.5: Alias table fallback (after exact/.html/dir/extensionless)
        if alias_table is not None:
            alias_page, alias_case = alias_table.lookup(
                doc_rel_str, ends_with_slash=ends_with_slash
            )
            if alias_page is not None:
                return Resolution(
                    kind="page",
                    target=alias_page.src,
                    fragment=raw_frag,
                    line_spec=None,
                    page=alias_page,
                    case_mismatch_of=alias_case,
                    query=raw_query,
                )

        # Step 5: Otherwise broken (try permalink/url/slug base once for relative links)
        if _allow_permalink_base and not is_root_abs and page.meta:
            for fm_k in ("permalink", "url", "slug"):
                fm_v = page.meta.get(fm_k)
                if isinstance(fm_v, str) and fm_v.strip():
                    p_decl = parse_alias_declaration(fm_v.strip(), url_prefix=url_prefix)
                    if p_decl is not None and p_decl[1].parent != page.rel.parent:
                        alt_res = resolve_relative(
                            page,
                            href,
                            docs_dir=docs_dir,
                            repo_root=repo_root,
                            pages_by_rel=pages_by_rel,
                            exists=exists,
                            is_dir=is_dir,
                            case_lookup=case_lookup,
                            link_style=link_style,
                            tables=tables,
                            include_broken_target=include_broken_target,
                            url_prefix=url_prefix,
                            alias_table=alias_table,
                            _base_dir_override=p_decl[1].parent,
                            _allow_permalink_base=False,
                        )
                        if alt_res.kind != "broken":
                            return alt_res

        is_md_like = _is_broken_page_like_str(doc_rel_str, ends_with_slash, link_style="auto")
        return Resolution(
            kind="broken",
            target=_target_abs() if (include_broken_target or not is_md_like) else None,
            fragment=raw_frag,
            line_spec=colon_line_spec or frag_line_spec,
            broken_code=MD2S001 if is_md_like else MD2S002,
            query=raw_query,
        )

    # Target escapes docs_dir (or uses absolute path / Windows drive): resolve against repo_root
    docs_norm = _norm_path(docs_dir)
    repo_norm = _norm_path(repo_root)
    if is_root_abs:
        base_dir = docs_norm
    else:
        page_dir = page.rel.parent
        base_dir = docs_norm if page_dir == PurePosixPath(".") else docs_norm / page_dir

    rel_norm = decoded.lstrip("/") if is_root_abs else decoded
    target_abs = (
        docs_norm
        if (is_root_abs and not rel_norm) or rel_norm in ("", ".")
        else _lexical_join(base_dir, rel_norm)
    )

    if not _is_within(target_abs, repo_norm):
        return Resolution(
            kind="broken",
            target=target_abs,
            fragment=raw_frag,
            line_spec=colon_line_spec or frag_line_spec,
            escapes_repo=True,
            broken_code=MD2S007,
            query=raw_query,
        )

    # Outside docs_dir, inside repo_root -> repo_file
    line_spec = colon_line_spec or frag_line_spec
    repo_frag = None if frag_line_spec else raw_frag
    target_is_dir = is_dir is not None and is_dir(target_abs)
    if not target_is_dir and exists(target_abs):
        mismatch_repo: str | None = None
        if case_lookup is not None:
            actual = case_lookup(target_abs)
            if actual is not None and _rel_posix(actual, repo_norm) != _rel_posix(
                target_abs, repo_norm
            ):
                mismatch_repo = _rel_posix(actual, repo_norm).as_posix()
                target_abs = actual
        return Resolution(
            kind="repo_file",
            target=target_abs,
            fragment=repo_frag,
            line_spec=line_spec,
            case_mismatch_of=mismatch_repo,
            query=raw_query,
        )

    if case_lookup is not None:
        actual = case_lookup(target_abs)
        if actual is not None and (is_dir is None or not is_dir(actual)):
            return Resolution(
                kind="repo_file",
                target=actual,
                fragment=repo_frag,
                line_spec=line_spec,
                case_mismatch_of=_rel_posix(actual, repo_norm).as_posix(),
                query=raw_query,
            )

    return Resolution(
        kind="broken",
        target=target_abs,
        fragment=repo_frag,
        line_spec=line_spec,
        broken_code=MD2S002,
        query=raw_query,
    )


def format_editor_url(
    scheme: str,
    target_abs: Path | str,
    line_spec: str | None = None,
) -> str:
    """Format an editor deep-link URI such as ``vscode://file/...[:line]``."""
    raw = str(target_abs).replace("\\", "/")
    win_match = _WINDOWS_DRIVE_RE.match(raw)
    if win_match:
        drive = win_match.group(1)
        rest = win_match.group(2).lstrip("/")
        encoded_rest = "/".join(quote(seg, safe="") for seg in rest.split("/") if seg)
        uri = f"{scheme}://file/{drive}/{encoded_rest}"
    else:
        trimmed = raw.lstrip("/")
        encoded = "/".join(quote(seg, safe="") for seg in trimmed.split("/") if seg)
        uri = f"{scheme}://file/{encoded}"

    if line_spec:
        start_line = line_spec.lstrip("L").split("-", 1)[0]
        if start_line.isdigit():
            uri += f":{start_line}"
    return uri


def format_remote_url(
    remote_repo_url: str,
    remote_branch: str,
    repo_rel: PurePosixPath,
    line_spec: str | None = None,
    query: str | None = None,
) -> str:
    """Format a remote repository blob URL with optional query and ``#L..`` line anchor."""
    base = remote_repo_url.rstrip("/")
    branch = quote(remote_branch, safe="/")
    encoded_rel = quote_posix_path(repo_rel)
    url = f"{base}/blob/{branch}/{encoded_rel}"
    if query:
        url += f"?{query}"
    if line_spec:
        url += f"#{line_spec}"
    return url


def _format_file_uri(
    target_abs: Path,
    *,
    line_spec: str | None = None,
    fragment: str | None = None,
    query: str | None = None,
) -> str:
    url = target_abs.resolve().as_uri()
    if query:
        url += f"?{query}"
    if line_spec:
        url += f"#{line_spec}"
    elif fragment:
        url += f"#{quote(fragment, safe='')}"
    return url


def _format_relative_fs_url_checked(
    from_dir: Path,
    target_abs: Path,
    *,
    line_spec: str | None = None,
    fragment: str | None = None,
    query: str | None = None,
) -> tuple[str, bool]:
    """Format a relative FS URL and report ``(url, cross_drive_fallback_used)``."""
    # Note: relative repo-file links assume output_dir stays on a reachable mount.
    try:
        rel_raw = os.path.relpath(str(target_abs), start=str(from_dir)).replace(os.sep, "/")
    except ValueError:
        return (
            _format_file_uri(
                target_abs,
                line_spec=line_spec,
                fragment=fragment,
                query=query,
            ),
            True,
        )
    encoded_parts = [
        part if part in (".", "..") else quote(part, safe="") for part in rel_raw.split("/")
    ]
    url = "/".join(encoded_parts)
    if not url.startswith(("./", "../")):
        url = f"./{url}"
    if query:
        url += f"?{query}"
    if line_spec:
        url += f"#{line_spec}"
    elif fragment:
        url += f"#{quote(fragment, safe='')}"
    return url, False


def _format_relative_fs_url(
    from_dir: Path,
    target_abs: Path,
    *,
    line_spec: str | None = None,
    fragment: str | None = None,
    query: str | None = None,
) -> str:
    url, _ = _format_relative_fs_url_checked(
        from_dir,
        target_abs,
        line_spec=line_spec,
        fragment=fragment,
        query=query,
    )
    return url


def _fast_relpath(target: str, source_dir: str) -> str:
    """Fast POSIX relative path without posixpath.abspath calls."""
    if source_dir == ".":
        return target
    t_parts = target.split("/")
    s_parts = source_dir.split("/")
    common = 0
    limit = min(len(t_parts) - 1, len(s_parts))
    while common < limit and t_parts[common] == s_parts[common]:
        common += 1
    ups = len(s_parts) - common
    tail = "/".join(t_parts[common:])
    if ups == 0:
        return tail
    return ("../" * ups) + tail


class TrigramSuggestionIndex:
    """Bounded trigram + basename/dir shortlister for fast O(1)-amortized suggestions."""

    def __init__(self, items: Sequence[str]) -> None:
        self.items: tuple[str, ...] = tuple(sorted(set(items)))
        self._trigrams: dict[str, list[int]] = defaultdict(list)
        self._by_basename: dict[str, list[int]] = defaultdict(list)
        self._by_stem: dict[str, list[int]] = defaultdict(list)
        self._by_dir: dict[str, list[int]] = defaultdict(list)
        self._lengths: tuple[int, ...] = tuple(len(s) for s in self.items)

        for idx, item in enumerate(self.items):
            parent_str, _, base = item.rpartition("/")
            dir_key = parent_str if parent_str else "."
            stem = base.rsplit(".", 1)[0] if "." in base else base
            self._by_basename[base.lower()].append(idx)
            self._by_stem[stem.lower()].append(idx)
            self._by_dir[dir_key].append(idx)
            padded = f"  {item.lower()}  "
            seen_tri: set[str] = set()
            for j in range(len(padded) - 2):
                tri = padded[j : j + 3]
                if tri not in seen_tri:
                    seen_tri.add(tri)
                    self._trigrams[tri].append(idx)

    def shortlist(self, query: str, *, source_dir: str = ".", limit: int = 20) -> list[str]:
        n_items = len(self.items)
        if n_items <= limit or not query:
            return list(self.items)

        q_clean = query.strip().replace("\\", "/")
        q_no_dot = q_clean[2:] if q_clean.startswith("./") else q_clean.lstrip("/")
        if source_dir != "." and not q_clean.startswith("/"):
            q_joined = posixpath.normpath(posixpath.join(source_dir, q_no_dot))
        else:
            q_joined = q_no_dot

        scores: dict[int, int] = {}
        _, _, q_base = q_no_dot.rpartition("/")
        q_stem = q_base.rsplit(".", 1)[0] if "." in q_base else q_base
        if q_base:
            for idx in self._by_basename.get(q_base.lower(), ()):
                scores[idx] = scores.get(idx, 0) + 40
        if q_stem:
            for idx in self._by_stem.get(q_stem.lower(), ()):
                scores[idx] = scores.get(idx, 0) + 30
        dir_bucket = self._by_dir.get(source_dir, ())
        if 0 < len(dir_bucket) <= 50:
            for idx in dir_bucket:
                scores[idx] = scores.get(idx, 0) + 2
        target_dir, _, _ = q_joined.rpartition("/")
        target_dir = target_dir if target_dir else "."
        if target_dir != source_dir:
            t_bucket = self._by_dir.get(target_dir, ())
            if 0 < len(t_bucket) <= 50:
                for idx in t_bucket:
                    scores[idx] = scores.get(idx, 0) + 4

        q_tris: set[str] = set()
        for variant in (q_no_dot, q_joined, q_base):
            if not variant:
                continue
            padded = f"  {variant.lower()}  "
            for j in range(len(padded) - 2):
                q_tris.add(padded[j : j + 3])

        max_postings = max(120, n_items // 6)
        postings: list[tuple[int, list[int]]] = []
        trigrams = self._trigrams
        for tri in q_tris:
            bucket = trigrams.get(tri)
            if bucket and len(bucket) <= max_postings:
                postings.append((len(bucket), bucket))
        if not postings:
            for tri in q_tris:
                bucket = trigrams.get(tri)
                if bucket:
                    postings.append((len(bucket), bucket))

        postings.sort(key=lambda pair: pair[0])
        scores_get = scores.get
        for _plen, bucket in postings[:14]:
            for idx in bucket:
                scores[idx] = scores_get(idx, 0) + 3

        if not scores:
            return list(self.items[:limit])

        target_len = len(q_joined)
        lengths = self._lengths
        if n_items < (1 << 20):
            top_packed = heapq.nlargest(
                limit,
                (
                    ((sc << 34) - (abs(lengths[idx] - target_len) << 20) - idx)
                    for idx, sc in scores.items()
                ),
            )
            items = self.items
            return [items[(-val) & 0xFFFFF] for val in top_packed]
        top = heapq.nlargest(
            limit,
            scores.items(),
            key=lambda kv: (kv[1], -abs(lengths[kv[0]] - target_len), -kv[0]),
        )
        return [self.items[idx] for idx, _ in top]


class AnchorIndex:
    """Per-page registry of valid anchor targets and their provenance."""

    def __init__(self) -> None:
        self._by_page: dict[PurePosixPath, dict[str, str]] = {}

    def add(self, page: Page | PurePosixPath, anchor_id: str, source: str) -> None:
        """Record an anchor ID and its origin (``heading``, ``footnote``, ``html_id``, etc.)."""
        if not anchor_id:
            return
        rel = page.rel if isinstance(page, Page) else page
        bucket = self._by_page.setdefault(rel, {})
        bucket.setdefault(anchor_id, source)

    def ids_for(self, page_rel: PurePosixPath) -> set[str]:
        """Return all valid case-sensitive anchor IDs for ``page_rel``."""
        return set(self._by_page.get(page_rel, ()))

    def sources_for(self, page_rel: PurePosixPath) -> dict[str, str]:
        """Return mapping ``{anchor_id: source}`` for ``page_rel``."""
        return dict(self._by_page.get(page_rel, ()))

    def contains(self, page_rel: PurePosixPath, anchor_id: str) -> bool:
        """Return True iff exact case-sensitive ``anchor_id`` exists on ``page_rel``."""
        return anchor_id in self._by_page.get(page_rel, ())

    def format_missing_message(
        self,
        page_rel: PurePosixPath,
        raw_frag: str,
        *,
        same_page: bool,
        max_examples: int = 6,
    ) -> str:
        """Build an actionable ``MD2S005`` message citing IDs actually present on the page."""
        prefix = (
            f"Heading anchor not found: #{raw_frag}"
            if same_page
            else f"Heading anchor '#{raw_frag}' not found in {page_rel.as_posix()}"
        )
        known = sorted(self._by_page.get(page_rel, ()))
        if not known:
            return f"{prefix} (no ids found on that page)"
        sample = ", ".join(known[:max_examples])
        if len(known) > max_examples:
            sample += ", ..."
        return f"{prefix} (ids found on that page: {sample})"


@dataclass
class SiteIndex:
    """Precomputed index of pages, heading IDs, wikilink tables, and cached dir scans."""

    docs_dir: Path
    repo_root: Path
    pages_by_rel: dict[PurePosixPath, Page]
    heading_ids: dict[PurePosixPath, set[str]]
    heading_text_map: dict[PurePosixPath, dict[str, str]]
    wikilinks: WikilinkIndex
    docs_non_md_files: list[PurePosixPath]
    dir_cache: dict[Path, dict[str, tuple[str, bool]]]
    clean_tables: CleanLinkTables
    embed_index: EmbedIndex | None = None
    anchors: AnchorIndex | None = None
    aliases: AliasTable | None = None
    _page_tri: TrigramSuggestionIndex | None = field(default=None, init=False, repr=False)
    _asset_tri: TrigramSuggestionIndex | None = field(default=None, init=False, repr=False)
    _wiki_tri: TrigramSuggestionIndex | None = field(default=None, init=False, repr=False)
    _heading_ids_sorted: dict[PurePosixPath, list[str]] = field(
        default_factory=dict, init=False, repr=False
    )
    _page_sug_cache: dict[tuple[str, str], str | None] = field(
        default_factory=dict, init=False, repr=False
    )
    _small_page_cands: dict[tuple[str, bool], list[str]] = field(
        default_factory=dict, init=False, repr=False
    )
    _asset_sug_cache: dict[tuple[str, str, str], str | None] = field(
        default_factory=dict, init=False, repr=False
    )
    _wiki_sug_cache: dict[str, str | None] = field(default_factory=dict, init=False, repr=False)
    _embed_sug_cache: dict[str, str | None] = field(default_factory=dict, init=False, repr=False)
    _heading_sug_cache: dict[tuple[PurePosixPath, str], str | None] = field(
        default_factory=dict, init=False, repr=False
    )

    def _get_page_trigram(self) -> TrigramSuggestionIndex:
        if self._page_tri is None:
            self._page_tri = TrigramSuggestionIndex([p.as_posix() for p in self.pages_by_rel])
        return self._page_tri

    def _get_asset_trigram(self) -> TrigramSuggestionIndex:
        if self._asset_tri is None:
            self._asset_tri = TrigramSuggestionIndex([p.as_posix() for p in self.docs_non_md_files])
        return self._asset_tri

    def _get_wiki_trigram(self) -> TrigramSuggestionIndex:
        if self._wiki_tri is None:
            cands: set[str] = set()
            for page in self.pages_by_rel.values():
                cands.add(page.rel.stem)
                cands.add(page.rel.with_suffix("").as_posix())
                if page.title:
                    cands.add(page.title)
                cands.update(a for a in page.aliases if a)
            self._wiki_tri = TrigramSuggestionIndex(sorted(cands))
        return self._wiki_tri

    def suggest_page(self, source_page: Page, query: str) -> str | None:
        if not query:
            return None
        rel_s = source_page.rel.as_posix()
        slash_idx = rel_s.rfind("/")
        source_dir = "." if slash_idx == -1 else rel_s[:slash_idx]
        key = (source_dir, query)
        if key in self._page_sug_cache:
            return self._page_sug_cache[key]
        if len(self._page_sug_cache) >= 6000:
            return None

        tri = self._get_page_trigram()
        prefer_dot = query.startswith("./")
        if len(tri.items) <= 20:
            small_key = (source_dir, prefer_dot)
            expanded = self._small_page_cands.get(small_key)
            if expanded is None:
                expanded = []
                seen: set[str] = set()
                for p_str in tri.items:
                    if p_str not in seen:
                        seen.add(p_str)
                        expanded.append(p_str)
                    rel_str = _fast_relpath(p_str, source_dir)
                    cand = f"./{rel_str}" if "/" not in rel_str and prefer_dot else rel_str
                    if cand not in seen:
                        seen.add(cand)
                        expanded.append(cand)
                    if "/" not in rel_str and not prefer_dot:
                        dot_rel = f"./{rel_str}"
                        if dot_rel not in seen:
                            seen.add(dot_rel)
                            expanded.append(dot_rel)
                self._small_page_cands[small_key] = expanded
        else:
            shortlisted = tri.shortlist(query, source_dir=source_dir, limit=16)
            expanded = []
            seen = set()
            for p_str in shortlisted:
                rel_str = _fast_relpath(p_str, source_dir)
                cand = f"./{rel_str}" if "/" not in rel_str and prefer_dot else rel_str
                if cand not in seen:
                    seen.add(cand)
                    expanded.append(cand)
        res = suggest_match(query, expanded)
        self._page_sug_cache[key] = res
        return res

    def suggest_asset(self, source_page: Page, target_abs: Path | None, query: str) -> str | None:
        if not query:
            return None
        source_dir = (
            "."
            if source_page.rel.parent == PurePosixPath(".")
            else source_page.rel.parent.as_posix()
        )
        parent_str = str(_norm_path(target_abs).parent) if target_abs is not None else ""
        key = (source_dir, parent_str, query)
        if key in self._asset_sug_cache:
            return self._asset_sug_cache[key]

        tri = self._get_asset_trigram()
        shortlisted = tri.shortlist(query, source_dir=source_dir, limit=8)
        expanded: set[str] = set()
        for f_str in shortlisted:
            expanded.add(f_str)
            rel_str = _fast_relpath(f_str, source_dir)
            expanded.add(rel_str)
            if "/" not in rel_str:
                expanded.add(f"./{rel_str}")
        if target_abs is not None:
            parent = _norm_path(target_abs).parent
            entries = self.list_dir(parent)
            page_fs_dir = (
                self.docs_dir
                if source_page.rel.parent == PurePosixPath(".")
                else self.docs_dir / source_page.rel.parent
            )
            for actual_name, entry_is_dir in entries.values():
                if entry_is_dir:
                    continue
                cand_path = parent / actual_name
                rel_str = os.path.relpath(str(cand_path), start=str(page_fs_dir)).replace(
                    os.sep, "/"
                )
                expanded.add(rel_str)
        res = suggest_match(query, sorted(expanded))
        self._asset_sug_cache[key] = res
        return res

    def suggest_wikilink(self, query: str) -> str | None:
        if not query:
            return None
        if query in self._wiki_sug_cache:
            return self._wiki_sug_cache[query]
        tri = self._get_wiki_trigram()
        shortlisted = tri.shortlist(query, limit=20)
        res = suggest_match(query, shortlisted)
        self._wiki_sug_cache[query] = res
        return res

    def suggest_embed(self, query: str) -> str | None:
        if not query:
            return None
        if query in self._embed_sug_cache:
            return self._embed_sug_cache[query]
        tri = self._get_asset_trigram()
        shortlisted = tri.shortlist(query, limit=20)
        res = suggest_match(query, shortlisted)
        self._embed_sug_cache[query] = res
        return res

    def suggest_heading(self, page_rel: PurePosixPath, query: str) -> str | None:
        if not query:
            return None
        key = (page_rel, query)
        if key in self._heading_sug_cache:
            return self._heading_sug_cache[key]
        cands = self._heading_ids_sorted.get(page_rel)
        if cands is None:
            cands = sorted(self.heading_ids.get(page_rel, set()))
            self._heading_ids_sorted[page_rel] = cands
        res = suggest_match(query, cands)
        self._heading_sug_cache[key] = res
        return res

    def list_dir(self, directory: Path) -> dict[str, tuple[str, bool]]:
        """Return cached ``{name_lower: (actual_name, is_dir)}`` for ``directory``."""
        norm_dir = _norm_path(directory)
        if norm_dir not in self.dir_cache:
            entries: dict[str, tuple[str, bool]] = {}
            if norm_dir.is_dir():
                try:
                    with os.scandir(norm_dir) as it:
                        for entry in sorted(it, key=lambda e: e.name):
                            entries.setdefault(
                                entry.name.lower(),
                                (entry.name, entry.is_dir(follow_symlinks=False)),
                            )
                except OSError:
                    pass
            self.dir_cache[norm_dir] = entries
        return self.dir_cache[norm_dir]

    def exists(self, path: Path) -> bool:
        norm = _norm_path(path)
        entries = self.list_dir(norm.parent)
        exact = entries.get(norm.name.lower())
        if exact is not None and exact[0] == norm.name:
            return True
        return norm.exists()

    def is_dir(self, path: Path) -> bool:
        norm = _norm_path(path)
        entries = self.list_dir(norm.parent)
        exact = entries.get(norm.name.lower())
        if exact is not None and exact[0] == norm.name:
            return exact[1]
        return norm.is_dir()

    def case_lookup(self, path: Path) -> Path | None:
        """Walk from ``repo_root`` using exact directory entries to match case-insensitively."""
        norm = _norm_path(path)
        repo_norm = _norm_path(self.repo_root)
        if not _is_within(norm, repo_norm):
            return None
        rel = norm.relative_to(repo_norm)
        curr = repo_norm
        for idx, part in enumerate(rel.parts):
            entries = self.list_dir(curr)
            found = entries.get(part.lower())
            if found is None:
                return None
            actual_name, entry_is_dir = found
            is_last = idx == len(rel.parts) - 1
            if not is_last and not entry_is_dir:
                return None
            curr = curr / actual_name
        return curr


def _scan_docs_non_md_and_dirs(
    docs_dir: Path,
    output_dir: Path,
    *,
    exclude: tuple[str, ...] = (),
    include_mdx: bool = True,
) -> tuple[list[PurePosixPath], set[PurePosixPath]]:
    """List non-Markdown files and subdirectories under ``docs_dir`` in one pass."""
    files_result: list[PurePosixPath] = []
    dirs_result: set[PurePosixPath] = set()
    docs_norm = docs_dir.resolve()
    out_norm = output_dir.resolve()
    out_inside_docs = out_norm == docs_norm or _is_within(out_norm, docs_norm)
    matcher = ExcludeMatcher(exclude) if exclude else None
    page_exts = _MD_EXTENSIONS if include_mdx else frozenset({".md", ".markdown"})

    def _walk(curr: Path, rel: PurePosixPath | None) -> None:
        if out_inside_docs and curr == out_norm:
            return
        try:
            with os.scandir(curr) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError:
            return
        for entry in entries:
            name = entry.name
            entry_rel = PurePosixPath(name) if rel is None else rel / name
            if entry.is_dir(follow_symlinks=False):
                if name in DEFAULT_EXCLUDE_DIRS or name.startswith("."):
                    continue
                entry_path = Path(entry.path)
                if out_inside_docs and entry_path == out_norm:
                    continue
                if matcher is not None and matcher.matches_dir(entry_rel):
                    continue
                dirs_result.add(entry_rel)
                _walk(entry_path, entry_rel)
            elif entry.is_file(follow_symlinks=True):
                if matcher is not None and matcher.matches_file(entry_rel):
                    continue
                if Path(name).suffix.lower() in page_exts:
                    continue
                files_result.append(entry_rel)

    if docs_norm.is_dir():
        _walk(docs_norm, None)
    return sorted(files_result, key=lambda p: p.as_posix()), dirs_result


def _scan_docs_non_md_files(
    docs_dir: Path,
    output_dir: Path,
    *,
    exclude: tuple[str, ...] = (),
    include_mdx: bool = True,
) -> list[PurePosixPath]:
    """List non-Markdown files under ``docs_dir`` (skipping output_dir and excluded dirs)."""
    files, _dirs = _scan_docs_non_md_and_dirs(
        docs_dir,
        output_dir,
        exclude=exclude,
        include_mdx=include_mdx,
    )
    return files


def build_index(
    site: Site,
    *,
    docs_non_md: Sequence[PurePosixPath] | None = None,
    docs_dirs: frozenset[PurePosixPath] | set[PurePosixPath] | None = None,
) -> SiteIndex:
    """Build lookup tables for pages, headings, anchors, wikilinks, and doc assets."""
    docs_dir = _norm_path(site.config.docs_dir.resolve())
    repo_root = _norm_path(site.config.repo_root.resolve())
    pages_by_rel: dict[PurePosixPath, Page] = {}
    heading_ids: dict[PurePosixPath, set[str]] = {}
    heading_text_map: dict[PurePosixPath, dict[str, str]] = {}
    anchor_index = AnchorIndex()

    for page in sorted(site.pages, key=lambda p: p.rel.as_posix()):
        pages_by_rel[page.rel] = page
        if page.kind == "artifact":
            anchors_list = [
                (aid, "html_id") for aid in sorted(page.meta.get("_artifact_anchors", ()))
            ]
        else:
            cached_anchors = page.meta.get("_cached_anchors") if not page.tokens else None
            anchors_list = (
                cached_anchors
                if isinstance(cached_anchors, (list, tuple))
                else extract_page_anchors(page, allow_html=site.config.allow_html)
            )
        for anchor_id, source in anchors_list:
            anchor_index.add(page.rel, anchor_id, source)
        heading_ids[page.rel] = anchor_index.ids_for(page.rel)
        text_map: dict[str, str] = {}
        for h in page.headings:
            text_map.setdefault(h.text.strip().lower(), h.id)
        heading_text_map[page.rel] = text_map

    site.by_rel = pages_by_rel
    if docs_non_md is None or docs_dirs is None:
        scanned_non_md, scanned_dirs = _scan_docs_non_md_and_dirs(
            docs_dir,
            site.config.output_dir,
            exclude=site.config.exclude,
            include_mdx=site.config.mdx,
        )
    else:
        scanned_non_md = list(docs_non_md)
        scanned_dirs = set(docs_dirs)
    clean_tables = build_clean_tables(
        pages_by_rel,
        scanned_non_md,
        scanned_dirs,
        has_scan_sets=True,
        exclude=site.config.exclude,
    )
    alias_table = build_alias_table(
        site.pages,
        site.nav,
        url_prefix=site.config.url_prefix,
        diagnostics=site.diagnostics,
    )

    return SiteIndex(
        docs_dir=docs_dir,
        repo_root=repo_root,
        pages_by_rel=pages_by_rel,
        heading_ids=heading_ids,
        heading_text_map=heading_text_map,
        wikilinks=build_wikilink_index(site.pages),
        docs_non_md_files=scanned_non_md,
        dir_cache={},
        clean_tables=clean_tables,
        embed_index=build_embed_index(scanned_non_md),
        anchors=anchor_index,
        aliases=alias_table,
    )


def _add_token_attr_word(token: Token, attr_name: str, word: str) -> None:
    existing = token.attrGet(attr_name)
    words = str(existing).split() if existing else []
    if word not in words:
        words.append(word)
    token.attrSet(attr_name, " ".join(words))


def _page_suggestion_candidates(source_page: Page, index: SiteIndex) -> list[str]:
    source_dir = (
        "." if source_page.rel.parent == PurePosixPath(".") else source_page.rel.parent.as_posix()
    )
    cands: set[str] = set()
    for p_rel in index.pages_by_rel:
        cands.add(p_rel.as_posix())
        rel_str = posixpath.relpath(p_rel.as_posix(), start=source_dir)
        cands.add(rel_str)
        if "/" not in rel_str:
            cands.add(f"./{rel_str}")
    return sorted(cands)


def _asset_suggestion_candidates(
    source_page: Page,
    target_abs: Path | None,
    index: SiteIndex,
) -> list[str]:
    source_dir = (
        "." if source_page.rel.parent == PurePosixPath(".") else source_page.rel.parent.as_posix()
    )
    cands: set[str] = set()
    for f_rel in index.docs_non_md_files:
        cands.add(f_rel.as_posix())
        rel_str = posixpath.relpath(f_rel.as_posix(), start=source_dir)
        cands.add(rel_str)
        if "/" not in rel_str:
            cands.add(f"./{rel_str}")

    if target_abs is not None:
        parent = _norm_path(target_abs).parent
        entries = index.list_dir(parent)
        page_fs_dir = (
            index.docs_dir
            if source_page.rel.parent == PurePosixPath(".")
            else index.docs_dir / source_page.rel.parent
        )
        for actual_name, entry_is_dir in entries.values():
            if entry_is_dir:
                continue
            cand_path = parent / actual_name
            rel_str = os.path.relpath(str(cand_path), start=str(page_fs_dir)).replace(os.sep, "/")
            cands.add(rel_str)
    return sorted(cands)


def _wikilink_suggestion_candidates(index: SiteIndex) -> list[str]:
    cands: set[str] = set()
    for page in index.pages_by_rel.values():
        cands.add(page.rel.stem)
        cands.add(page.rel.with_suffix("").as_posix())
        if page.title:
            cands.add(page.title)
        cands.update(a for a in page.aliases if a)
    return sorted(cands)


def _resolve_heading_fragment(
    target_page: Page,
    raw_fragment: str,
    index: SiteIndex,
    *,
    is_wikilink: bool,
) -> tuple[str | None, bool]:
    """Return ``(resolved_id, is_valid)`` for a heading or HTML/footnote anchor."""
    decoded = unquote(raw_fragment).strip()
    if index.anchors is not None:
        if index.anchors.contains(target_page.rel, decoded):
            return decoded, True
        ids = index.anchors.ids_for(target_page.rel)
    else:
        ids = index.heading_ids.get(target_page.rel, set())
        if decoded in ids:
            return decoded, True

    if is_wikilink:
        if "#" in decoded:
            from md2site.obsidian import resolve_heading_chain

            matched, _ = resolve_heading_chain(target_page.headings, decoded)
            if matched is not None and matched.id:
                return matched.id, True
        by_text = index.heading_text_map.get(target_page.rel, {})
        if decoded.lower() in by_text:
            return by_text[decoded.lower()], True
        slugged = _base_slug(decoded)
        if slugged in ids:
            return slugged, True

    return None, False


def _format_anchor_missing_msg(
    index: SiteIndex,
    page_rel: PurePosixPath,
    raw_frag: str,
    *,
    same_page: bool,
) -> str:
    if index.anchors is not None:
        return index.anchors.format_missing_message(page_rel, raw_frag, same_page=same_page)
    prefix = (
        f"Heading anchor not found: #{raw_frag}"
        if same_page
        else f"Heading anchor '#{raw_frag}' not found in {page_rel.as_posix()}"
    )
    known = sorted(index.heading_ids.get(page_rel, ()))
    if not known:
        return f"{prefix} (no ids found on that page)"
    sample = ", ".join(known[:6])
    if len(known) > 6:
        sample += ", ..."
    return f"{prefix} (ids found on that page: {sample})"


def _register_asset(
    src: Path,
    dest_rel: PurePosixPath,
    asset_map: dict[PurePosixPath, Path],
    collector: Collector,
    source_file: str,
    line: int | None,
    page_assets: dict[PurePosixPath, Path] | None = None,
) -> None:
    resolved_src = src.resolve() if src.exists() else src
    if page_assets is not None and dest_rel not in page_assets:
        page_assets[dest_rel] = resolved_src
    existing = asset_map.get(dest_rel)
    if existing is None:
        asset_map[dest_rel] = resolved_src
    elif existing != resolved_src:
        collector.add(
            code=MD2S008,
            file=source_file,
            line=line,
            message=(
                f"Asset output collision at {dest_rel.as_posix()} (already claimed by {existing})"
            ),
            target=dest_rel.as_posix(),
        )


def _find_matching_link_close(children: Sequence[Token], open_idx: int) -> int | None:
    depth = 0
    for idx in range(open_idx, len(children)):
        if children[idx].type == "link_open":
            depth += 1
        elif children[idx].type == "link_close":
            depth -= 1
            if depth == 0:
                return idx
    return None


def _autolink_code_span(
    code_text: str,
    source_page: Page,
    index: SiteIndex,
) -> Resolution | None:
    """Resolve an inline code path (e.g. ``src/server.py:42``) if it exists on disk."""
    stripped = code_text.strip()
    if not stripped or any(ch.isspace() for ch in stripped) or "://" in stripped:
        return None
    if stripped.startswith(("-", "<", ">", "#")):
        return None

    path_part, _raw_query, _raw_frag, _frag_line, colon_line = _extract_path_fragment_and_lines(
        stripped
    )
    if "/" not in path_part and "." not in path_part:
        return None

    clean_path = path_part.replace("\\", "/").lstrip("./")
    if not clean_path:
        return None

    # 1. Check relative to repo_root (e.g. `src/server.py`)
    cand_repo = _lexical_join(index.repo_root, clean_path)
    if (
        _is_within(cand_repo, index.repo_root)
        and index.exists(cand_repo)
        and not index.is_dir(cand_repo)
    ):
        if _is_within(cand_repo, index.docs_dir):
            doc_rel = _rel_posix(cand_repo, index.docs_dir)
            if doc_rel in index.pages_by_rel:
                return Resolution(
                    kind="page",
                    target=cand_repo,
                    fragment=None,
                    line_spec=None,
                    page=index.pages_by_rel[doc_rel],
                )
            return Resolution(
                kind="doc_asset",
                target=cand_repo,
                fragment=None,
                line_spec=colon_line,
            )
        return Resolution(
            kind="repo_file",
            target=cand_repo,
            fragment=None,
            line_spec=colon_line,
        )

    # 2. Check relative to page dir, then docs_dir
    page_fs_dir = (
        index.docs_dir
        if source_page.rel.parent == PurePosixPath(".")
        else index.docs_dir / source_page.rel.parent
    )
    for base in (page_fs_dir, index.docs_dir):
        cand = _lexical_join(base, clean_path)
        if _is_within(cand, index.repo_root) and index.exists(cand) and not index.is_dir(cand):
            if _is_within(cand, index.docs_dir):
                doc_rel = _rel_posix(cand, index.docs_dir)
                if doc_rel in index.pages_by_rel:
                    return Resolution(
                        kind="page",
                        target=cand,
                        fragment=None,
                        line_spec=None,
                        page=index.pages_by_rel[doc_rel],
                    )
                return Resolution(
                    kind="doc_asset",
                    target=cand,
                    fragment=None,
                    line_spec=colon_line,
                )
            return Resolution(
                kind="repo_file",
                target=cand,
                fragment=None,
                line_spec=colon_line,
            )

    return None


def _token_line_advance(token: Token) -> int:
    """Return the number of source line breaks spanned by an inline child token."""
    advance = 1 if token.type in ("softbreak", "hardbreak") else token.content.count("\n")
    if token.children:
        advance += sum(_token_line_advance(child) for child in token.children)
    return advance


def _split_qf(href: str) -> tuple[str, str]:
    """Split raw ``href`` into ``(path_part, query_and_fragment_suffix)``."""
    q_idx = href.find("?")
    h_idx = href.find("#")
    if q_idx == -1 and h_idx == -1:
        return href, ""
    if q_idx == -1:
        cut = h_idx
    elif h_idx == -1:
        cut = q_idx
    else:
        cut = min(q_idx, h_idx)
    return href[:cut], href[cut:]


def _docs_normalized_href(page: Page, path_part: str) -> str:
    """Compute a docs-relative normalized path form for ``link_map`` / ``link_ignore``."""
    clean = path_part.replace("\\", "/")
    if "%" in clean:
        clean = unquote(clean)
    ends_slash = clean.endswith("/")
    if clean.startswith("/"):
        joined = clean.lstrip("/")
    else:
        page_dir = page.rel.parent.as_posix()
        joined = f"{page_dir}/{clean}" if page_dir != "." else clean
    norm = posixpath.normpath(joined) if joined else "."
    if norm == ".":
        return "/" if clean.startswith("/") else ""
    if ends_slash and not norm.endswith("/"):
        return f"{norm}/"
    return norm


def _match_link_map(
    href: str,
    page: Page,
    link_map: tuple[tuple[str, str], ...],
) -> str | None:
    """Return mapped URL if any ``link_map`` prefix matches raw or normalized href."""
    stripped = href.strip()
    if not stripped or not link_map:
        return None
    path_part, suffix = _split_qf(stripped)
    norm_path = _docs_normalized_href(page, path_part)
    norm_full = f"{norm_path}{suffix}"

    best_len = -1
    best_result: str | None = None
    # link_map is pre-sorted longest-prefix-first; iterate to compare raw vs normalized.
    for prefix, repl in link_map:
        if len(prefix) < best_len:
            break
        if stripped.startswith(prefix):
            best_len = len(prefix)
            best_result = repl + stripped[len(prefix) :]
            break
        if norm_full.startswith(prefix):
            best_len = len(prefix)
            best_result = repl + norm_full[len(prefix) :]
            break
    return best_result


def _match_link_ignore(
    href: str,
    page: Page,
    ignore_globs: tuple[CompiledGlob, ...],
) -> bool:
    """Return True if a local href (raw or docs-normalized) matches any ``link_ignore`` glob."""
    if not ignore_globs:
        return False
    stripped = href.strip()
    path_part, _ = _split_qf(stripped)
    clean_raw = path_part.replace("\\", "/")
    if "%" in clean_raw:
        clean_raw = unquote(clean_raw)
    norm_rel = _docs_normalized_href(page, path_part)
    candidates = [clean_raw]
    if clean_raw.startswith("/"):
        candidates.append(clean_raw.lstrip("/"))
    if norm_rel and norm_rel not in candidates:
        candidates.append(norm_rel)
    if norm_rel.endswith("/") and norm_rel != "/":
        trimmed = norm_rel.rstrip("/")
        if trimmed not in candidates:
            candidates.append(trimmed)
    return any(g.match(c) for g in ignore_globs for c in candidates)


def resolve_site(site: Site) -> None:
    """Resolve and rewrite all page links, wikilinks, and assets on ``site``."""
    resolve_site_with_index(site)


def resolve_site_with_index(
    site: Site,
    *,
    index: SiteIndex | None = None,
    pages: Sequence[Page] | None = None,
    collect_page_targets: bool | None = None,
    engine: object | None = None,
    include_cache: object | None = None,
    tag_index: object | None = None,
) -> SiteIndex:
    """Resolve links on ``pages`` (all ``site.pages`` if omitted) reusing ``index``."""
    from md2site.ext_designsystem import expand_design_systems
    from md2site.ext_gallery import expand_galleries

    expand_galleries(site)
    if engine is not None and expand_design_systems(site, engine):
        site._has_design_system = True  # type: ignore[attr-defined]
    if engine is not None:
        from md2site.widgets import expand_widgets

        expand_widgets(site, engine)
    if pages is None and site.config.design_system.contrast_policy != "off":
        from md2site.contrast import lint_theme_contrast
        from md2site.tokens import collect_tokens

        ds_bundle = collect_tokens(site.config)
        site.diagnostics.extend(lint_theme_contrast(ds_bundle, site.config))
    if index is None:
        index = build_index(site)
    collector = Collector(site.diagnostics)
    asset_map: dict[PurePosixPath, Path] = {a.dest_rel: a.src for a in site.assets}
    emitted_md2s010 = any(d.code == MD2S010 for d in site.diagnostics)
    emitted_md2s011 = any(d.code == MD2S011 for d in site.diagnostics)
    seen_md2s012: set[tuple[str, str]] = set()
    graph_edges: list[tuple[PurePosixPath, PurePosixPath]] = []
    graph_embed_edges: list[tuple[PurePosixPath, PurePosixPath]] = []
    config: Config = site.config
    ignore_globs: tuple[CompiledGlob, ...] = tuple(compile_glob(pat) for pat in config.link_ignore)
    target_pages = (
        sorted(site.pages, key=lambda p: p.rel.as_posix()) if pages is None else list(pages)
    )

    obsidian_ctx = None
    obsidian_tag_index = tag_index
    if config.obsidian:
        from md2site.includes import IncludeCache
        from md2site.markdown import make_engine
        from md2site.obsidian import ObsidianEmbedContext
        from md2site.tags import build_tag_index

        obs_engine = engine if engine is not None else make_engine(config)
        obs_cache = include_cache if isinstance(include_cache, IncludeCache) else IncludeCache()
        if obsidian_tag_index is None:
            obsidian_tag_index = build_tag_index(site.pages, config, [])
        obsidian_ctx = ObsidianEmbedContext(
            config=config,
            engine=obs_engine,  # type: ignore[arg-type]
            include_cache=obs_cache,
            wikilinks=index.wikilinks,
            embed_index=index.embed_index,
            docs_non_md_files=index.docs_non_md_files,
            docs_dir=index.docs_dir,
            note_body_cache={},
            parsed_slice_cache={},
        )

    def _emit_md2s010_once(file_rel: str, line: int | None) -> None:
        nonlocal emitted_md2s010
        if not emitted_md2s010:
            collector.add(
                code=MD2S010,
                file=file_rel,
                line=line,
                message=(
                    f"source_link_mode '{config.source_link_mode}' requires remote_repo_url; "
                    "falling back to 'relative'"
                ),
            )
            emitted_md2s010 = True

    def _emit_md2s011_once(file_rel: str, line: int | None, target_ref: str) -> None:
        nonlocal emitted_md2s011
        if not emitted_md2s011:
            collector.add(
                code=MD2S011,
                file=file_rel,
                line=line,
                message=(
                    "output_dir is on a different filesystem from repo_root in "
                    f"'{config.source_link_mode}' mode; falling back to file:// URI "
                    "(pass --mode remote or --mode editor for portable links)"
                ),
                target=target_ref,
            )
            emitted_md2s011 = True

    def _apply_repo_file_href(
        token: Token,
        source_page: Page,
        target_abs: Path,
        line_spec: str | None,
        fragment: str | None,
        line: int | None,
        query: str | None = None,
        *,
        from_excluded_dir: bool = False,
    ) -> None:
        mode = config.source_link_mode
        if mode == "editor":
            token.attrSet(
                "href",
                format_editor_url(config.editor_scheme, target_abs, line_spec),
            )
            return

        has_remote = bool(config.remote_repo_url.strip())
        remote_url = (
            format_remote_url(
                config.remote_repo_url,
                config.remote_branch,
                _rel_posix(target_abs, index.repo_root),
                line_spec,
                query=query,
            )
            if has_remote
            else None
        )

        if mode == "remote":
            if remote_url is not None:
                token.attrSet("href", remote_url)
                return
            _emit_md2s010_once(source_page.rel.as_posix(), line)

        html_dir = (config.output_dir / source_page.out_rel).parent
        rel_href, cross_drive = _format_relative_fs_url_checked(
            html_dir,
            target_abs,
            line_spec=line_spec,
            fragment=fragment,
            query=query,
        )
        if cross_drive:
            if remote_url is not None:
                rel_href = remote_url
            else:
                _emit_md2s011_once(source_page.rel.as_posix(), line, rel_href)

        token.attrSet("href", rel_href)
        if mode == "auto":
            if remote_url is None:
                if not from_excluded_dir:
                    _emit_md2s010_once(source_page.rel.as_posix(), line)
            else:
                token.attrSet("data-remote", remote_url)

    dim_cache: dict[Path, tuple[int, int] | None] = {}

    def _try_inline_svg_figure(
        child: Token,
        svg_path: Path,
        *,
        config: Config,
        page: Page,
        page_file: str,
        line: int,
        collector: Collector,
    ) -> Token | None:
        """Inline a local ``.svg`` image with ``{ .inline }`` as ``<figure class="svg-figure">``."""
        import html as _html

        from md2site.diagnostics_catalog import MD2S021
        from md2site.svgsafe import sanitize_svg_fragment

        max_bytes = config.inline_svg.max_kb * 1024
        try:
            size = svg_path.stat().st_size
        except OSError:
            return None

        if size > max_bytes:
            collector.add(
                code=MD2S021,
                file=page_file,
                line=line,
                message=(
                    f"Inline SVG exceeds inline_svg.max_kb ({config.inline_svg.max_kb} KB); "
                    "rendered as <img>"
                ),
                target=svg_path.name,
            )
            return None

        try:
            raw_svg = svg_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            collector.add(
                code=MD2S021,
                file=page_file,
                line=line,
                message=f"Could not read inline SVG {svg_path.name}; rendered as <img>",
                target=svg_path.name,
            )
            return None

        if config.inline_svg.trust:
            svg_html = raw_svg.strip()
            if not svg_html.lower().startswith("<svg"):
                return None
        else:
            svg_res = sanitize_svg_fragment(
                raw_svg,
                max_bytes=max_bytes,
                title_fallback=child.content,
            )
            if (
                svg_res.dropped_tags
                or svg_res.dropped_attrs
                or svg_res.decorative_svgs
                or svg_res.capped
            ):
                collector.add(
                    code=MD2S021,
                    file=page_file,
                    line=line,
                    message=(
                        f"Inline SVG {svg_path.name} sanitized "
                        f"({svg_res.dropped_tags} dropped tag(s), {svg_res.dropped_attrs} attr(s))"
                    ),
                    target=svg_path.name,
                )
            if not svg_res.html:
                return None
            svg_html = svg_res.html

        title_attr = str(child.attrGet("title") or "").strip()
        figcaption = f"<figcaption>{_html.escape(title_attr)}</figcaption>" if title_attr else ""
        fig_html = (
            f'<figure class="svg-figure">{svg_html}{figcaption}'
            '<button class="copy-svg" type="button" hidden>Copy SVG</button></figure>'
        )
        page.needs.add("components-js")
        page.meta["_needs"] = sorted(page.needs)
        tok = Token("html_inline", "", 0)
        tok.content = fig_html
        tok.meta = {"md2s_trusted_html": True}
        return tok

    def _apply_image_attrs(img_tok: Token, local_path: Path | None, is_first: bool) -> None:
        if not is_first and img_tok.attrGet("data-eager") is None:
            if img_tok.attrGet("loading") is None:
                img_tok.attrSet("loading", "lazy")
            if img_tok.attrGet("decoding") is None:
                img_tok.attrSet("decoding", "async")
        if (
            local_path is not None
            and img_tok.attrGet("width") is None
            and img_tok.attrGet("height") is None
        ):
            if local_path not in dim_cache:
                dim_cache[local_path] = read_image_dimensions(local_path)
            dims = dim_cache[local_path]
            if dims is not None:
                img_tok.attrSet("width", str(dims[0]))
                img_tok.attrSet("height", str(dims[1]))

    existing_diags = set(site.diagnostics)
    collect_graph = (pages is None) if collect_page_targets is None else bool(collect_page_targets)
    for page in target_pages:
        page_file = page.rel.as_posix()
        page_assets: dict[PurePosixPath, Path] = {}
        page_targets: set[PurePosixPath] = (
            set(page.meta.get("_graph_targets", ())) if collect_graph else set()
        )
        page_img_idx = 0
        parse_diags = page.meta.get("_parse_diagnostics")
        if parse_diags:
            for diag in parse_diags:
                if diag not in existing_diags:
                    collector.append(diag)
                    existing_diags.add(diag)

        if page.kind == "artifact":
            from urllib.parse import urlsplit as _urlsplit

            from md2site.artifacts import artifact_raw_out_rel, effective_artifact_mode

            if effective_artifact_mode(page.meta, config) == "embed":
                raw_out = page.meta.get("_artifact_raw_out_rel") or artifact_raw_out_rel(
                    page.out_rel
                )
                if raw_out not in {p.out_rel for p in site.pages}:
                    asset_map[raw_out] = page.src
                    page_assets[raw_out] = page.src
                page.needs.add("components-js")
                page.meta["_needs"] = sorted(page.needs)

            if config.artifacts.trust or page.meta.get("_artifact_trust"):
                collector.add(
                    code=MD2S021,
                    file=page_file,
                    line=None,
                    message="Artifact sandbox includes allow-same-origin; isolation is reduced",
                    target="artifacts.trust",
                )

            if page.meta.get("_artifact_has_base"):
                collector.add(
                    code=MD2S027,
                    file=page_file,
                    line=page.meta.get("_artifact_base_line"),
                    message="Artifact contains <base>; local link checks resolve relative to file",
                    target="base",
                )

            remote_hosts: set[str] = set(page.meta.get("_artifact_remote_refresh_hosts", ()))
            for alink in page.meta.get("_artifact_links", ()):
                raw_t = alink.target.strip()
                if not raw_t:
                    continue
                low_t = raw_t.lower()
                if low_t.startswith(("javascript:", "data:", "mailto:", "tel:", "blob:", "about:")):
                    continue
                if low_t.startswith(("http://", "https://", "//")):
                    if alink.kind == "resource":
                        parsed_u = _urlsplit(
                            raw_t if not raw_t.startswith("//") else f"https:{raw_t}"
                        )
                        if parsed_u.netloc:
                            remote_hosts.add(parsed_u.netloc.lower())
                    continue

                if alink.kind == "nav":
                    if raw_t.startswith("#"):
                        frag = unquote(raw_t[1:])
                        if frag and frag not in page.meta.get("_artifact_anchors", set()):
                            collector.add(
                                code=MD2S005,
                                file=page_file,
                                line=alink.line,
                                message=f"Heading or anchor '#{frag}' not found in {page_file}",
                                target=frag,
                            )
                        continue

                    res = resolve_relative(
                        page,
                        raw_t,
                        docs_dir=index.docs_dir,
                        repo_root=index.repo_root,
                        pages_by_rel=index.pages_by_rel,
                        exists=index.exists,
                        is_dir=index.is_dir,
                        case_lookup=index.case_lookup,
                        link_style=config.link_style,
                        tables=index.clean_tables,
                        include_broken_target=False,
                        url_prefix=config.url_prefix,
                        alias_table=index.aliases,
                    )
                    if res.kind == "page" and res.page is not None:
                        if collect_graph:
                            page_targets.add(res.page.rel)
                        if res.fragment:
                            _, valid_frag = _resolve_heading_fragment(
                                res.page, res.fragment, index, is_wikilink=False
                            )
                            if not valid_frag:
                                frag_dec = unquote(res.fragment)
                                collector.add(
                                    code=MD2S005,
                                    file=page_file,
                                    line=alink.line,
                                    message=(
                                        f"Heading or anchor '#{frag_dec}' not found in "
                                        f"{res.page.rel.as_posix()}"
                                    ),
                                    target=frag_dec,
                                )
                    elif res.kind == "doc_asset" and res.target is not None:
                        dest_rel = _rel_posix(res.target, index.docs_dir)
                        _register_asset(
                            res.target,
                            dest_rel,
                            asset_map,
                            collector,
                            page_file,
                            alink.line,
                            page_assets=page_assets,
                        )
                    elif res.kind == "repo_file" and res.target is not None:
                        repo_rel = _rel_posix(res.target, index.repo_root)
                        dest_rel = PurePosixPath("_external") / repo_rel
                        _register_asset(
                            res.target,
                            dest_rel,
                            asset_map,
                            collector,
                            page_file,
                            alink.line,
                            page_assets=page_assets,
                        )
                    elif res.kind == "broken":
                        collector.add(
                            code=res.broken_code or MD2S001,
                            file=page_file,
                            line=alink.line,
                            message=f"Broken link target '{raw_t}'",
                            target=raw_t,
                        )
                else:
                    res = resolve_relative(
                        page,
                        raw_t,
                        docs_dir=index.docs_dir,
                        repo_root=index.repo_root,
                        pages_by_rel=index.pages_by_rel,
                        exists=index.exists,
                        is_dir=index.is_dir,
                        case_lookup=index.case_lookup,
                        link_style=config.link_style,
                        tables=index.clean_tables,
                        include_broken_target=False,
                        url_prefix=config.url_prefix,
                        alias_table=index.aliases,
                    )
                    if res.kind == "doc_asset" and res.target is not None:
                        dest_rel = _rel_posix(res.target, index.docs_dir)
                        _register_asset(
                            res.target,
                            dest_rel,
                            asset_map,
                            collector,
                            page_file,
                            alink.line,
                            page_assets=page_assets,
                        )
                    elif res.kind == "repo_file" and res.target is not None:
                        repo_rel = _rel_posix(res.target, index.repo_root)
                        dest_rel = PurePosixPath("_external") / repo_rel
                        _register_asset(
                            res.target,
                            dest_rel,
                            asset_map,
                            collector,
                            page_file,
                            alink.line,
                            page_assets=page_assets,
                        )
                    elif res.kind == "broken":
                        collector.add(
                            code=res.broken_code or MD2S002,
                            file=page_file,
                            line=alink.line,
                            message=f"Missing artifact resource '{raw_t}'",
                            target=raw_t,
                        )

            if remote_hosts:
                hosts_sorted = sorted(remote_hosts)[:10]
                collector.add(
                    code=MD2S023,
                    file=page_file,
                    line=None,
                    message=(f"Artifact references remote host(s): {', '.join(hosts_sorted)}"),
                    target=hosts_sorted[0],
                )

            if collect_graph and page_targets:
                for tgt in sorted(page_targets, key=lambda p: p.as_posix()):
                    graph_edges.append((page.rel, tgt))
            continue

        if obsidian_ctx is not None:
            from md2site.obsidian import expand_obsidian_embeds_in_tokens

            embed_edges: set[PurePosixPath] = set()
            embed_deps: set[Path] = set()
            page.tokens = expand_obsidian_embeds_in_tokens(
                page.tokens,
                host_page=page,
                origin_page=page,
                ctx=obsidian_ctx,
                collector=collector,
                asset_map=asset_map,
                page_assets=page_assets,
                embed_edges=embed_edges,
                embed_deps=embed_deps,
                active_stack=(page.rel,),
                depth=0,
            )
            if embed_deps:
                page.meta["_obsidian_deps"] = tuple(sorted(str(p) for p in embed_deps))
            else:
                page.meta.pop("_obsidian_deps", None)
            if collect_graph and embed_edges:
                page_targets.update(embed_edges)
                page.meta["_embed_targets"] = tuple(sorted(p.as_posix() for p in embed_edges))
                graph_embed_edges.extend(
                    (page.rel, dst) for dst in sorted(embed_edges, key=lambda p: p.as_posix())
                )
            else:
                page.meta.pop("_embed_targets", None)

        if config.toc_marker and len(page.tokens) >= 3:
            replaced_tokens: list[Token] | None = None
            t_idx = 0
            t_total = len(page.tokens)
            while t_idx < t_total:
                if (
                    t_idx + 2 < t_total
                    and page.tokens[t_idx].type == "paragraph_open"
                    and page.tokens[t_idx + 1].type == "inline"
                    and page.tokens[t_idx + 2].type == "paragraph_close"
                ):
                    kids = page.tokens[t_idx + 1].children or []
                    if (
                        len(kids) == 3
                        and kids[0].type == "link_open"
                        and kids[1].type == "text"
                        and kids[2].type == "link_close"
                    ):
                        wl = kids[0].meta.get("wikilink")
                        if wl is not None and str(wl.get("raw", "")).strip().lower() == "toc":
                            target_p, _, _ = resolve_wikilink_page(
                                page, str(wl.get("target", "")), index.wikilinks
                            )
                            if target_p is None:
                                if replaced_tokens is None:
                                    replaced_tokens = list(page.tokens[:t_idx])
                                toc_tok = Token("toc_inline", "nav", 0)
                                toc_tok.map = page.tokens[t_idx].map
                                replaced_tokens.append(toc_tok)
                                t_idx += 3
                                continue
                if replaced_tokens is not None:
                    replaced_tokens.append(page.tokens[t_idx])
                t_idx += 1
            if replaced_tokens is not None:
                page.tokens = replaced_tokens

        fallback_line = 1
        frag_safe = "^" if config.obsidian else ""

        for token in page.tokens:
            if token.map is not None:
                fallback_line = token.map[0] + 1
            if token.type == "fence" and token.meta and token.meta.get("mermaid_click_entries"):
                from md2site.mermaid_ext import encode_data_links

                resolved_links: dict[str, dict[str, str]] = {}
                for entry in token.meta["mermaid_click_entries"]:
                    raw_href = entry.target
                    mapped_href = (
                        _match_link_map(raw_href, page, config.link_map)
                        if config.link_map
                        else None
                    )
                    if mapped_href is not None:
                        resolved_links[entry.node_id] = {
                            "href": mapped_href,
                            "title": entry.tooltip,
                            "target": entry.link_target,
                        }
                        continue
                    rkind, _rscheme = classify_with_scheme(raw_href)
                    if rkind in ("external", "external_scheme", "mailto_tel"):
                        resolved_links[entry.node_id] = {
                            "href": raw_href,
                            "title": entry.tooltip,
                            "target": entry.link_target,
                        }
                    elif rkind == "scheme_ignored":
                        continue
                    elif rkind == "anchor":
                        raw_frag = raw_href.strip()[1:]
                        if not raw_frag:
                            resolved_links[entry.node_id] = {
                                "href": "#",
                                "title": entry.tooltip,
                                "target": entry.link_target,
                            }
                        else:
                            rid, valid = _resolve_heading_fragment(
                                page, raw_frag, index, is_wikilink=False
                            )
                            if valid and rid is not None:
                                resolved_links[entry.node_id] = {
                                    "href": f"#{quote(rid, safe=frag_safe)}",
                                    "title": entry.tooltip,
                                    "target": entry.link_target,
                                }
                            else:
                                collector.add(
                                    code=MD2S005,
                                    file=page_file,
                                    line=entry.line,
                                    message=_format_anchor_missing_msg(
                                        index, page.rel, raw_frag, same_page=True
                                    ),
                                    target=f"#{raw_frag}",
                                    suggestion=index.suggest_heading(page.rel, unquote(raw_frag)),
                                )
                    elif ignore_globs and _match_link_ignore(raw_href, page, ignore_globs):
                        resolved_links[entry.node_id] = {
                            "href": raw_href,
                            "title": entry.tooltip,
                            "target": entry.link_target,
                        }
                    else:
                        res = resolve_relative(
                            page,
                            raw_href,
                            docs_dir=index.docs_dir,
                            repo_root=index.repo_root,
                            pages_by_rel=index.pages_by_rel,
                            exists=index.exists,
                            is_dir=index.is_dir,
                            case_lookup=index.case_lookup,
                            link_style=config.link_style,
                            tables=index.clean_tables,
                            include_broken_target=False,
                            url_prefix=config.url_prefix,
                            alias_table=index.aliases,
                        )
                        if res.kind == "page" and res.page is not None:
                            url = rel_url(page.out_rel, res.page.out_rel)
                            if collect_graph:
                                page_targets.add(res.page.rel)
                            if res.query:
                                url += f"?{res.query}"
                            if res.fragment:
                                rid, valid = _resolve_heading_fragment(
                                    res.page, res.fragment, index, is_wikilink=False
                                )
                                if valid and rid is not None:
                                    url += f"#{quote(rid, safe=frag_safe)}"
                                else:
                                    collector.add(
                                        code=MD2S005,
                                        file=page_file,
                                        line=entry.line,
                                        message=_format_anchor_missing_msg(
                                            index, res.page.rel, res.fragment, same_page=False
                                        ),
                                        target=raw_href,
                                        suggestion=index.suggest_heading(
                                            res.page.rel, unquote(res.fragment)
                                        ),
                                    )
                                    url = ""
                            if url:
                                resolved_links[entry.node_id] = {
                                    "href": url,
                                    "title": entry.tooltip,
                                    "target": entry.link_target,
                                }
                        elif res.kind == "asset" and res.dest_rel is not None and res.abs_path:
                            page_assets[res.dest_rel] = res.abs_path
                            asset_map[res.dest_rel] = res.abs_path
                            resolved_links[entry.node_id] = {
                                "href": rel_url(page.out_rel, res.dest_rel),
                                "title": entry.tooltip,
                                "target": entry.link_target,
                            }
                        else:
                            is_md = (
                                raw_href.split("#", 1)[0]
                                .split("?", 1)[0]
                                .lower()
                                .endswith((".md", ".markdown", ".mdx"))
                            )
                            collector.add(
                                code=MD2S001 if is_md else MD2S002,
                                file=page_file,
                                line=entry.line,
                                message=(
                                    f"Broken Mermaid click target '{raw_href}' "
                                    f"for node {entry.node_id!r}"
                                ),
                                target=raw_href,
                                suggestion=(
                                    index.suggest_path(page, raw_href)
                                    if hasattr(index, "suggest_path")
                                    else None
                                ),
                            )
                if resolved_links:
                    token.meta["mermaid_data_links"] = encode_data_links(resolved_links)
                continue
            if token.type != "inline" or not token.children:
                continue

            token_origin: Page = token.meta.get("_obsidian_origin") or page
            current_line = (token.map[0] + 1) if token.map is not None else fallback_line

            children = token.children
            check_code = config.autolink_code_paths
            if not any(
                c.type == "link_open"
                or c.type == "image"
                or (check_code and c.type == "code_inline")
                for c in children
            ):
                continue

            new_children: list[Token] = []
            link_depth = 0
            idx = 0

            while idx < len(children):
                child = children[idx]
                line = current_line
                current_line += _token_line_advance(child)
                origin_page: Page = child.meta.get("_obsidian_origin") or token_origin
                is_local_link = origin_page is page

                if child.type == "link_open":
                    link_depth += 1
                    obs_tag = child.meta.get("obsidian_tag")
                    if obs_tag is not None:
                        tag_name = str(obs_tag)
                        by_name = getattr(obsidian_tag_index, "by_name", {})
                        tinfo = by_name.get(tag_name)
                        if tinfo is not None:
                            tag_out = tinfo.out_rel
                        else:
                            slug = _base_slug(tag_name.replace("/", "-")) or "tag"
                            tag_out = PurePosixPath(f"tags/{slug}.html")
                        child.attrSet("href", rel_url(page.out_rel, tag_out))
                        new_children.append(child)
                        idx += 1
                        continue
                    if child.meta.get("_resolved"):
                        new_children.append(child)
                        idx += 1
                        continue

                    child.meta["_resolved"] = True
                    wl_meta = child.meta.get("wikilink")

                    if wl_meta is not None:
                        raw_target = str(wl_meta["target"])
                        raw_frag = wl_meta["fragment"]
                        if not raw_target and raw_frag:
                            # Same-page wikilink [[#Heading]] or [[#^blockid]]
                            resolved_id, valid = _resolve_heading_fragment(
                                origin_page, raw_frag, index, is_wikilink=True
                            )
                            base_url = (
                                ""
                                if origin_page is page
                                else rel_url(page.out_rel, origin_page.out_rel)
                            )
                            if valid and resolved_id is not None:
                                child.attrSet(
                                    "href", f"{base_url}#{quote(resolved_id, safe=frag_safe)}"
                                )
                            else:
                                child.attrSet(
                                    "href", f"{base_url}#{quote(raw_frag, safe=frag_safe)}"
                                )
                                _add_token_attr_word(child, "class", "broken-link")
                                child.attrSet("data-broken", "true")
                                collector.add(
                                    code=MD2S005,
                                    file=page_file,
                                    line=line,
                                    message=_format_anchor_missing_msg(
                                        index, origin_page.rel, raw_frag, same_page=True
                                    ),
                                    target=f"#{raw_frag}",
                                    suggestion=index.suggest_heading(
                                        origin_page.rel, _base_slug(raw_frag)
                                    ),
                                )
                            new_children.append(child)
                            idx += 1
                            continue

                        target_page, others, case_rel = resolve_wikilink_page(
                            origin_page, raw_target, index.wikilinks
                        )
                        if target_page is None:
                            close_idx = _find_matching_link_close(children, idx)
                            child.tag = "span"
                            child.attrs = {
                                "class": "broken-link",
                                "title": "Unresolved wikilink",
                            }
                            if close_idx is not None:
                                children[close_idx].tag = "span"
                            collector.add(
                                code=MD2S004,
                                file=page_file,
                                line=line,
                                message=f"Unresolved wikilink: [[{wl_meta['raw']}]]",
                                target=raw_target,
                                suggestion=index.suggest_wikilink(raw_target),
                            )
                            new_children.append(child)
                            idx += 1
                            continue

                        if case_rel is not None:
                            collector.add(
                                code=MD2S006,
                                file=page_file,
                                line=line,
                                message=(
                                    f"Case mismatch in wikilink '{raw_target}' "
                                    f"(matches '{case_rel}')"
                                ),
                                target=raw_target,
                                suggestion=case_rel,
                            )
                        if others:
                            collector.add(
                                code=MD2S003,
                                file=page_file,
                                line=line,
                                message=(
                                    f"Ambiguous wikilink '[[{raw_target}]]'; "
                                    f"resolved to {target_page.rel.as_posix()} "
                                    f"(other candidates: {', '.join(others)})"
                                ),
                                target=raw_target,
                                suggestion=target_page.rel.as_posix(),
                            )

                        url = rel_url(page.out_rel, target_page.out_rel)
                        if collect_graph and is_local_link:
                            page_targets.add(target_page.rel)
                        if raw_frag:
                            resolved_id, valid = _resolve_heading_fragment(
                                target_page, raw_frag, index, is_wikilink=True
                            )
                            if valid and resolved_id is not None:
                                url += f"#{quote(resolved_id, safe=frag_safe)}"
                            else:
                                url += f"#{quote(raw_frag, safe=frag_safe)}"
                                collector.add(
                                    code=MD2S005,
                                    file=page_file,
                                    line=line,
                                    message=_format_anchor_missing_msg(
                                        index, target_page.rel, raw_frag, same_page=False
                                    ),
                                    target=f"{target_page.rel.as_posix()}#{raw_frag}",
                                    suggestion=index.suggest_heading(
                                        target_page.rel, _base_slug(raw_frag)
                                    ),
                                )
                        child.attrSet("href", url)
                        new_children.append(child)
                        idx += 1
                        continue

                    # Standard Markdown link_open
                    href = str(child.attrGet("href") or "")
                    if config.link_map:
                        mapped_href = _match_link_map(href, origin_page, config.link_map)
                        if mapped_href is not None:
                            child.attrSet("href", mapped_href)
                            if mapped_href.lower().startswith(("http://", "https://")):
                                _add_token_attr_word(child, "class", "external")
                                _add_token_attr_word(child, "rel", "noopener")
                            new_children.append(child)
                            idx += 1
                            continue

                    kind, uri_scheme = classify_with_scheme(href)

                    if kind == "external":
                        _add_token_attr_word(child, "class", "external")
                        _add_token_attr_word(child, "rel", "noopener")
                    elif kind == "external_scheme":
                        if uri_scheme:
                            child.attrSet("data-scheme", uri_scheme)
                    elif kind == "scheme_ignored":
                        child.attrSet("href", "#")
                    elif kind in ("mailto_tel", "empty"):
                        pass
                    elif kind == "anchor":
                        raw_frag = href.strip()[1:]
                        if not raw_frag:
                            child.attrSet("href", "#")
                        else:
                            resolved_id, valid = _resolve_heading_fragment(
                                origin_page, raw_frag, index, is_wikilink=False
                            )
                            base_url = (
                                ""
                                if origin_page is page
                                else rel_url(page.out_rel, origin_page.out_rel)
                            )
                            if valid and resolved_id is not None:
                                child.attrSet(
                                    "href", f"{base_url}#{quote(resolved_id, safe=frag_safe)}"
                                )
                            else:
                                _add_token_attr_word(child, "class", "broken-link")
                                child.attrSet("data-broken", "true")
                                collector.add(
                                    code=MD2S005,
                                    file=page_file,
                                    line=line,
                                    message=_format_anchor_missing_msg(
                                        index, origin_page.rel, raw_frag, same_page=True
                                    ),
                                    target=f"#{raw_frag}",
                                    suggestion=index.suggest_heading(
                                        origin_page.rel, unquote(raw_frag)
                                    ),
                                )
                    elif ignore_globs and _match_link_ignore(href, origin_page, ignore_globs):
                        pass
                    else:
                        res = resolve_relative(
                            origin_page,
                            href,
                            docs_dir=index.docs_dir,
                            repo_root=index.repo_root,
                            pages_by_rel=index.pages_by_rel,
                            exists=index.exists,
                            is_dir=index.is_dir,
                            case_lookup=index.case_lookup,
                            link_style=config.link_style,
                            tables=index.clean_tables,
                            include_broken_target=False,
                            url_prefix=config.url_prefix,
                            alias_table=index.aliases,
                        )
                        if res.case_mismatch_of is not None:
                            collector.add(
                                code=MD2S006,
                                file=page_file,
                                line=line,
                                message=(
                                    f"Case mismatch for '{href}' (matches '{res.case_mismatch_of}')"
                                ),
                                target=href,
                                suggestion=res.case_mismatch_of,
                            )
                        if res.ambiguous_dir_page is not None and res.page is not None:
                            ambig_key = (page_file, res.page.rel.as_posix())
                            if ambig_key not in seen_md2s012:
                                seen_md2s012.add(ambig_key)
                                collector.add(
                                    code=MD2S012,
                                    file=page_file,
                                    line=line,
                                    message=(
                                        f"Ambiguous clean link '{href}'; "
                                        f"resolved to {res.page.rel.as_posix()} "
                                        "(directory index "
                                        f"'{res.ambiguous_dir_page.rel.as_posix()}' also exists)"
                                    ),
                                    target=href,
                                    suggestion=res.page.rel.as_posix(),
                                )
                        if res.kind == "page" and res.page is not None:
                            url = rel_url(page.out_rel, res.page.out_rel)
                            if collect_graph and is_local_link:
                                page_targets.add(res.page.rel)
                            if res.query:
                                url += f"?{res.query}"
                            if res.fragment:
                                resolved_id, valid = _resolve_heading_fragment(
                                    res.page, res.fragment, index, is_wikilink=False
                                )
                                if valid and resolved_id is not None:
                                    url += f"#{quote(resolved_id, safe=frag_safe)}"
                                else:
                                    url += f"#{quote(unquote(res.fragment), safe=frag_safe)}"
                                    collector.add(
                                        code=MD2S005,
                                        file=page_file,
                                        line=line,
                                        message=_format_anchor_missing_msg(
                                            index, res.page.rel, res.fragment, same_page=False
                                        ),
                                        target=f"{res.page.rel.as_posix()}#{res.fragment}",
                                        suggestion=index.suggest_heading(
                                            res.page.rel, unquote(res.fragment)
                                        ),
                                    )
                            child.attrSet("href", url)
                        elif res.kind == "doc_asset" and res.target is not None:
                            dest_rel = _rel_posix(res.target, index.docs_dir)
                            _register_asset(
                                res.target,
                                dest_rel,
                                asset_map,
                                collector,
                                page_file,
                                line,
                                page_assets=page_assets,
                            )
                            url = rel_url(page.out_rel, dest_rel)
                            if res.query:
                                url += f"?{res.query}"
                            if res.fragment:
                                url += f"#{quote(unquote(res.fragment), safe='')}"
                            child.attrSet("href", url)
                        elif res.kind == "repo_file" and res.target is not None:
                            _apply_repo_file_href(
                                child,
                                origin_page,
                                res.target,
                                res.line_spec,
                                res.fragment,
                                line,
                                query=res.query,
                                from_excluded_dir=res.from_excluded_dir,
                            )
                        else:
                            code = res.broken_code or MD2S002
                            raw_sug_target = href.split("#", 1)[0].split("?", 1)[0]
                            sug_query = (
                                raw_sug_target.lstrip("/")
                                if raw_sug_target.startswith("/")
                                else raw_sug_target
                            )
                            if code == MD2S007:
                                msg = f"Link target escapes repo_root: {href}"
                                sug = None
                            elif code == MD2S001:
                                msg = res.broken_message or f"Link target not found: {href}"
                                sug = index.suggest_page(origin_page, sug_query)
                            else:
                                msg = f"File or asset not found: {href}"
                                sug = index.suggest_asset(origin_page, res.target, sug_query)
                            if code != MD2S007:
                                _add_token_attr_word(child, "class", "broken-link")
                                child.attrSet("data-broken", "true")
                            collector.add(
                                code=code,
                                file=page_file,
                                line=line,
                                message=msg,
                                target=href,
                                suggestion=sug,
                            )

                    new_children.append(child)
                    idx += 1
                    continue

                if child.type == "link_close":
                    if link_depth > 0:
                        link_depth -= 1
                    new_children.append(child)
                    idx += 1
                    continue

                if child.type == "image":
                    if child.meta.get("_resolved"):
                        _apply_image_attrs(child, None, page_img_idx == 0)
                        page_img_idx += 1
                        new_children.append(child)
                        idx += 1
                        continue
                    child.meta["_resolved"] = True
                    wl_meta = child.meta.get("wikilink")

                    if wl_meta is not None:
                        raw_target = str(wl_meta["target"])
                        asset_rel, others, case_rel = resolve_wikilink_embed(
                            page,
                            raw_target,
                            index.docs_non_md_files,
                            embed_index=index.embed_index,
                        )
                        if asset_rel is None:
                            label = str(wl_meta["label"])
                            span_open = Token("link_open", "span", 1)
                            span_open.attrs = {
                                "class": "broken-link",
                                "title": "Unresolved wikilink",
                            }
                            span_open.meta["_resolved"] = True
                            span_text = Token("text", "", 0)
                            span_text.content = label
                            span_close = Token("link_close", "span", -1)
                            collector.add(
                                code=MD2S004,
                                file=page_file,
                                line=line,
                                message=f"Unresolved wikilink embed: ![[{wl_meta['raw']}]]",
                                target=raw_target,
                                suggestion=index.suggest_embed(raw_target),
                            )
                            new_children.extend([span_open, span_text, span_close])
                            idx += 1
                            continue
                        if case_rel is not None:
                            collector.add(
                                code=MD2S006,
                                file=page_file,
                                line=line,
                                message=(
                                    f"Case mismatch in wikilink embed '{raw_target}' "
                                    f"(matches '{case_rel}')"
                                ),
                                target=raw_target,
                                suggestion=case_rel,
                            )
                        if others:
                            collector.add(
                                code=MD2S003,
                                file=page_file,
                                line=line,
                                message=(
                                    f"Ambiguous wikilink embed '![[{raw_target}]]'; "
                                    f"resolved to {asset_rel.as_posix()} "
                                    f"(other candidates: {', '.join(others)})"
                                ),
                                target=raw_target,
                                suggestion=asset_rel.as_posix(),
                            )
                        src_img_path = index.docs_dir / asset_rel
                        _register_asset(
                            src_img_path,
                            asset_rel,
                            asset_map,
                            collector,
                            page_file,
                            line,
                            page_assets=page_assets,
                        )
                        child.attrSet("src", rel_url(page.out_rel, asset_rel))
                        _apply_image_attrs(child, src_img_path, page_img_idx == 0)
                        page_img_idx += 1
                        new_children.append(child)
                        idx += 1
                        continue

                    src_val = str(child.attrGet("src") or "")
                    kind, uri_scheme = classify_with_scheme(src_val)
                    local_img_path: Path | None = None
                    if kind == "external":
                        _add_token_attr_word(child, "class", "external")
                    elif kind == "external_scheme":
                        if uri_scheme:
                            child.attrSet("data-scheme", uri_scheme)
                    elif kind in ("mailto_tel", "empty", "anchor", "scheme_ignored"):
                        pass
                    else:
                        res = resolve_relative(
                            origin_page,
                            src_val,
                            docs_dir=index.docs_dir,
                            repo_root=index.repo_root,
                            pages_by_rel=index.pages_by_rel,
                            exists=index.exists,
                            is_dir=index.is_dir,
                            case_lookup=index.case_lookup,
                            link_style="strict",
                            tables=index.clean_tables,
                        )
                        if res.case_mismatch_of is not None:
                            collector.add(
                                code=MD2S006,
                                file=page_file,
                                line=line,
                                message=(
                                    f"Case mismatch for image '{src_val}' "
                                    f"(matches '{res.case_mismatch_of}')"
                                ),
                                target=src_val,
                                suggestion=res.case_mismatch_of,
                            )
                        if res.kind == "doc_asset" and res.target is not None:
                            dest_rel = _rel_posix(res.target, index.docs_dir)
                            _register_asset(
                                res.target,
                                dest_rel,
                                asset_map,
                                collector,
                                page_file,
                                line,
                                page_assets=page_assets,
                            )
                            url = rel_url(page.out_rel, dest_rel)
                            if res.query:
                                url += f"?{res.query}"
                            if res.fragment:
                                url += f"#{quote(unquote(res.fragment), safe='')}"
                            child.attrSet("src", url)
                            local_img_path = res.target
                        elif res.kind == "repo_file" and res.target is not None:
                            repo_rel = _rel_posix(res.target, index.repo_root)
                            dest_rel = PurePosixPath("_external") / repo_rel
                            _register_asset(
                                res.target,
                                dest_rel,
                                asset_map,
                                collector,
                                page_file,
                                line,
                                page_assets=page_assets,
                            )
                            url = rel_url(page.out_rel, dest_rel)
                            if res.query:
                                url += f"?{res.query}"
                            if res.fragment:
                                url += f"#{quote(unquote(res.fragment), safe='')}"
                            child.attrSet("src", url)
                            local_img_path = res.target
                        else:
                            code = res.broken_code or MD2S002
                            raw_sug_target = src_val.split("#", 1)[0].split("?", 1)[0]
                            if code == MD2S007:
                                msg = f"Image target escapes repo_root: {src_val}"
                                sug = None
                            else:
                                msg = f"Image or asset not found: {src_val}"
                                sug = index.suggest_asset(origin_page, res.target, raw_sug_target)
                                _add_token_attr_word(child, "class", "broken-link")
                                child.attrSet("data-broken", "true")
                            collector.add(
                                code=code,
                                file=page_file,
                                line=line,
                                message=msg,
                                target=src_val,
                                suggestion=sug,
                            )

                    if (
                        local_img_path is not None
                        and config.inline_svg.enabled
                        and local_img_path.suffix.lower() == ".svg"
                        and "inline" in str(child.attrGet("class") or "").split()
                    ):
                        fig_tok = _try_inline_svg_figure(
                            child,
                            local_img_path,
                            config=config,
                            page=page,
                            page_file=page_file,
                            line=line,
                            collector=collector,
                        )
                        if fig_tok is not None:
                            new_children.append(fig_tok)
                            idx += 1
                            continue

                    _apply_image_attrs(child, local_img_path, page_img_idx == 0)
                    page_img_idx += 1
                    new_children.append(child)
                    idx += 1
                    continue

                if child.type == "code_inline" and config.autolink_code_paths and link_depth == 0:
                    res = _autolink_code_span(child.content, origin_page, index)
                    if res is not None:
                        open_tok = Token("link_open", "a", 1)
                        open_tok.meta["_resolved"] = True
                        if res.kind == "page" and res.page is not None:
                            open_tok.attrSet("href", rel_url(page.out_rel, res.page.out_rel))
                            if collect_graph and is_local_link:
                                page_targets.add(res.page.rel)
                        elif res.kind == "doc_asset" and res.target is not None:
                            dest_rel = _rel_posix(res.target, index.docs_dir)
                            _register_asset(
                                res.target,
                                dest_rel,
                                asset_map,
                                collector,
                                page_file,
                                line,
                                page_assets=page_assets,
                            )
                            open_tok.attrSet("href", rel_url(page.out_rel, dest_rel))
                        elif res.kind == "repo_file" and res.target is not None:
                            _apply_repo_file_href(
                                open_tok, page, res.target, res.line_spec, None, line
                            )
                        close_tok = Token("link_close", "a", -1)
                        new_children.extend([open_tok, child, close_tok])
                        idx += 1
                        continue

                new_children.append(child)
                idx += 1

            token.children = new_children

        if page_assets:
            page.meta["_resolved_assets"] = [
                (str(src_p), d_rel.as_posix())
                for d_rel, src_p in sorted(page_assets.items(), key=lambda kv: kv[0].as_posix())
            ]
        else:
            page.meta.pop("_resolved_assets", None)

        if collect_graph and page_targets:
            sorted_targets = tuple(sorted(page_targets, key=lambda p: p.as_posix()))
            page.meta["_graph_targets"] = sorted_targets
            src_rel = page.rel
            graph_edges.extend((src_rel, dst) for dst in sorted_targets)

    meta_extras, meta_warnings = collect_meta_assets(config, target_pages)
    for dest_rel, extra_asset in meta_extras.items():
        if dest_rel not in asset_map:
            asset_map[dest_rel] = extra_asset.src
    cfg_label = config.config_path.name if config.config_path is not None else "md2site.config.json"
    for warn_msg in meta_warnings:
        collector.add(
            code=MD2S002,
            file=cfg_label,
            line=None,
            message=warn_msg,
            target=config.favicon,
        )

    site.assets = [
        AssetCopy(src=asset_map[dest], dest_rel=dest)
        for dest in sorted(asset_map, key=lambda p: p.as_posix())
    ]
    site.diagnostics = collector.sorted_items()
    if pages is None:
        site.graph = build_link_graph(site.pages, graph_edges, embed_edges=graph_embed_edges)
    return index
