"""Warm incremental build cache with checksum verification and dependency fingerprints."""

from __future__ import annotations

import contextlib
import dataclasses
import functools
import hashlib
import json
import os
import sys
import threading
import time
import zlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import unquote

from markdown_it.token import Token

from md2site import __version__
from md2site.config import Config
from md2site.diagnostics import MD2S001, MD2S002, MD2S016
from md2site.globs import compile_glob
from md2site.links import (
    SiteIndex,
    _autolink_code_span,
    _match_link_ignore,
    _match_link_map,
    _resolve_heading_fragment,
    classify_with_scheme,
    resolve_relative,
)
from md2site.model import Diagnostic, Heading, NavNode, Page
from md2site.render import RenderSession
from md2site.site_files import resolve_page_social_asset
from md2site.slug import _base_slug
from md2site.suppress import InlineSuppressions
from md2site.wikilinks import resolve_wikilink_embed, resolve_wikilink_page

CACHE_SCHEMA_VERSION = 1
_INDEX_MAGIC = b"MD2SC1\x00\x01"
_PACKAGE_ROOT = Path(__file__).resolve().parent

StatTuple = tuple[int, int, int, int]  # (mtime_ns, ctime_ns, size, ino)


@dataclass(slots=True)
class CachedPageEntry:
    """Serialized per-source parse summary, dependency fingerprint, and output verification."""

    rel: str
    out_rel: str
    src_abs: str
    src_stat: StatTuple
    src_sha256: str
    inc_deps: list[tuple[str, StatTuple | None, str]]  # (abs_path, stat_or_None, sha_or_empty)
    title: str
    order: float | None
    hidden: bool
    draft: bool
    aliases: tuple[str, ...]
    tags: tuple[str, ...]
    meta_public: dict[str, Any]
    headings: list[Heading]
    anchors: list[tuple[str, str]]
    text: str
    llms_raw_body: str | None
    scan_diags: list[Diagnostic]
    parse_diags: list[Diagnostic]
    outgoing_refs: list[dict[str, Any]]
    resolve_fp: str = ""
    res_diags: list[Diagnostic] = field(default_factory=list)
    res_assets: list[tuple[str, str]] = field(default_factory=list)
    graph_targets: list[str] = field(default_factory=list)
    render_fp: str = ""
    out_stat: StatTuple | None = None
    out_sha256: str = ""
    llms_md_fp: str = ""
    llms_md: str | None = None
    search_sig: str = ""
    page_desc: str = ""
    index_sig: str = ""


@dataclass
class WarmCache:
    """In-memory handle for a loaded and verified ``<output_dir>/.md2site-cache``."""

    cache_dir: Path
    header_payload: dict[str, Any]
    header_mtime_ns: int
    header_sha256: str = ""
    pages: dict[str, CachedPageEntry] = field(default_factory=dict)
    site_fps: dict[str, str] = field(default_factory=dict)
    syn_dir_fps: dict[str, str] = field(default_factory=dict)
    tag_page_fps: dict[str, str] = field(default_factory=dict)
    file_stats: dict[str, tuple[StatTuple, str]] = field(default_factory=dict)


def stat_file_tuple(path: Path | str) -> StatTuple | None:
    """Return ``(mtime_ns, ctime_ns, size, ino)`` for ``path``, or ``None``."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (int(st.st_mtime_ns), int(st.st_ctime_ns), int(st.st_size), int(st.st_ino))


def sha256_bytes(data: bytes) -> str:
    """Return hex SHA-256 digest of ``data``."""
    return hashlib.sha256(data).hexdigest()


def _repr_sha256(obj: Any) -> str:
    return hashlib.sha256(repr(obj).encode()).hexdigest()


def _canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def _atomic_write_bytes(dest: Path, data: bytes) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.parent / f".tmp.{dest.name}.{os.getpid()}.{threading.get_ident()}"
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
        for attempt in range(10):
            try:
                os.replace(tmp, dest)
                break
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.01 * (attempt + 1))
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise


def _to_json_safe(val: Any) -> Any:
    if val is None or isinstance(val, (bool, int, float, str)):
        return val
    if isinstance(val, PurePosixPath):
        return val.as_posix()
    if isinstance(val, Path):
        return str(val)
    if isinstance(val, (list, tuple)):
        return [_to_json_safe(x) for x in val]
    if isinstance(val, dict):
        return {str(k): _to_json_safe(v) for k, v in sorted(val.items(), key=lambda kv: str(kv[0]))}
    if dataclasses.is_dataclass(val) and not isinstance(val, type):
        return _to_json_safe(dataclasses.asdict(val))
    return str(val)


@functools.lru_cache(maxsize=1)
def compute_template_static_hash() -> str:
    """Return deterministic SHA-256 over all packaged templates and static assets."""
    hasher = hashlib.sha256()
    for sub in ("templates", "static"):
        base = _PACKAGE_ROOT / sub
        if not base.exists():
            continue
        files = sorted(
            (p for p in base.rglob("*") if p.is_file()),
            key=lambda p: p.relative_to(base).as_posix(),
        )
        for fp in files:
            hasher.update(sub.encode("utf-8"))
            hasher.update(b"/")
            hasher.update(fp.relative_to(base).as_posix().encode("utf-8"))
            hasher.update(b"\x00")
            hasher.update(fp.read_bytes())
            hasher.update(b"\x00")
    return hasher.hexdigest()


def compute_config_hash(config: Config, *, include_drafts: bool) -> str:
    """Hash every ``Config`` field except ``jobs`` and ``warnings``."""
    raw = dataclasses.asdict(config)
    raw.pop("jobs", None)
    raw.pop("warnings", None)
    raw["docs_dir"] = config.docs_dir.resolve().as_posix()
    raw["output_dir"] = config.output_dir.resolve().as_posix()
    raw["repo_root"] = config.repo_root.resolve().as_posix()
    raw["config_path"] = config.config_path.name if config.config_path is not None else ""
    raw["include_drafts"] = bool(include_drafts)
    return sha256_bytes(_canonical_json_bytes(_to_json_safe(raw)))


def compute_header_payload(config: Config, *, drafts: bool) -> dict[str, Any]:
    """Return cache header metadata governing cache compatibility."""
    from md2site.extensions import compute_extensions_fingerprint

    custom_css = config.docs_dir / "custom.css"
    custom_css_hash = ""
    if custom_css.is_file():
        with contextlib.suppress(OSError):
            custom_css_hash = sha256_bytes(custom_css.read_bytes())
    return {
        "schema_version": CACHE_SCHEMA_VERSION,
        "md2site_version": __version__,
        "python_minor": f"{sys.version_info.major}.{sys.version_info.minor}",
        "config_hash": compute_config_hash(config, include_drafts=drafts),
        "template_static_hash": compute_template_static_hash(),
        "custom_css_hash": custom_css_hash,
        "extensions_hash": compute_extensions_fingerprint(config),
        "drafts": bool(drafts),
    }


def _diag_to_dict(d: Diagnostic) -> dict[str, Any]:
    return {
        "level": d.level,
        "code": d.code,
        "file": d.file,
        "line": d.line,
        "message": d.message,
        "target": d.target,
        "suggestion": d.suggestion,
    }


def _dict_to_diag(raw: Any) -> Diagnostic:
    if not isinstance(raw, dict):
        raise ValueError("Invalid cached diagnostic entry")
    return Diagnostic(
        level=str(raw["level"]),
        code=str(raw["code"]),
        file=str(raw["file"]),
        line=int(raw["line"]) if raw.get("line") is not None else None,
        message=str(raw["message"]),
        target=str(raw["target"]) if raw.get("target") is not None else None,
        suggestion=str(raw["suggestion"]) if raw.get("suggestion") is not None else None,
    )


def _serialize_inline_sup(sup: InlineSuppressions) -> dict[str, Any]:
    return {
        "file_codes": sorted(sup.file_codes),
        "block_ranges": [[s, e, sorted(cs)] for s, e, cs in sup.block_ranges],
        "line_ranges": [[s, e, sorted(cs)] for s, e, cs in sup.line_ranges],
        "diagnostics": [_diag_to_dict(d) for d in sup.diagnostics],
    }


def _deserialize_inline_sup(raw: Any) -> InlineSuppressions:
    if not isinstance(raw, dict):
        raise ValueError("Invalid cached inline suppressions")
    return InlineSuppressions(
        file_codes=frozenset(str(x) for x in raw["file_codes"]),
        block_ranges=tuple(
            (int(s), int(e), frozenset(str(c) for c in cs)) for s, e, cs in raw["block_ranges"]
        ),
        line_ranges=tuple(
            (int(s), int(e), frozenset(str(c) for c in cs)) for s, e, cs in raw["line_ranges"]
        ),
        diagnostics=tuple(_dict_to_diag(d) for d in raw["diagnostics"]),
    )


def sanitize_meta_for_cache(meta: dict[str, Any]) -> dict[str, Any]:
    """Keep user front matter plus deterministic parse metadata (omitting transient objects)."""
    out: dict[str, Any] = {}
    for k, v in sorted(meta.items(), key=lambda kv: str(kv[0])):
        ks = str(k)
        if ks in (
            "_parse_diagnostics",
            "_obsidian_deps",
            "_graph_targets",
            "_resolved_social_image",
            "_cached_anchors",
            "_cached_desc",
            "_page_index_sig",
            "_warm_scan_diags",
            "_warm_src_info",
            "_warm_cached_parse",
            "_warm_parse_cache_info",
            "_git_updated",
        ):
            continue
        if ks == "_inline_suppressions":
            if isinstance(v, InlineSuppressions):
                out[ks] = _serialize_inline_sup(v)
            continue
        out[ks] = _to_json_safe(v)
    return out


def restore_page_meta(meta_public: dict[str, Any]) -> dict[str, Any]:
    """Restore ``Page.meta`` from cached JSON-safe dictionary."""
    if not meta_public:
        return {}
    out = dict(meta_public)
    raw_sup = out.get("_inline_suppressions")
    if isinstance(raw_sup, dict):
        out["_inline_suppressions"] = _deserialize_inline_sup(raw_sup)
    return out


def _entry_to_dict(entry: CachedPageEntry) -> dict[str, Any]:
    out: dict[str, Any] = {
        "rel": entry.rel,
        "out_rel": entry.out_rel,
        "src_abs": entry.src_abs,
        "src_stat": list(entry.src_stat),
        "src_sha256": entry.src_sha256,
        "title": entry.title,
        "headings": [[h.level, h.text, h.id] for h in entry.headings],
        "anchors": [[aid, src] for aid, src in entry.anchors],
        "text": entry.text,
        "outgoing_refs": entry.outgoing_refs,
        "resolve_fp": entry.resolve_fp,
        "render_fp": entry.render_fp,
        "out_sha256": entry.out_sha256,
    }
    if entry.inc_deps:
        out["inc_deps"] = [
            [p, list(st) if st is not None else None, sh] for p, st, sh in entry.inc_deps
        ]
    if entry.order is not None:
        out["order"] = entry.order
    if entry.hidden:
        out["hidden"] = True
    if entry.draft:
        out["draft"] = True
    if entry.aliases:
        out["aliases"] = list(entry.aliases)
    if entry.tags:
        out["tags"] = list(entry.tags)
    if entry.meta_public:
        out["meta_public"] = entry.meta_public
    if entry.llms_raw_body is not None:
        out["llms_raw_body"] = entry.llms_raw_body
    if entry.scan_diags:
        out["scan_diags"] = [_diag_to_dict(d) for d in entry.scan_diags]
    if entry.parse_diags:
        out["parse_diags"] = [_diag_to_dict(d) for d in entry.parse_diags]
    if entry.res_diags:
        out["res_diags"] = [_diag_to_dict(d) for d in entry.res_diags]
    if entry.res_assets:
        out["res_assets"] = [[s, d] for s, d in entry.res_assets]
    if entry.graph_targets:
        out["graph_targets"] = entry.graph_targets
    if entry.out_stat is not None:
        out["out_stat"] = list(entry.out_stat)
    if entry.llms_md_fp:
        out["llms_md_fp"] = entry.llms_md_fp
    if entry.llms_md is not None:
        out["llms_md"] = entry.llms_md
    if entry.search_sig:
        out["search_sig"] = entry.search_sig
    if entry.page_desc:
        out["page_desc"] = entry.page_desc
    if entry.index_sig:
        out["index_sig"] = entry.index_sig
    return out


def _dict_to_entry(raw: Any) -> CachedPageEntry:
    if not isinstance(raw, dict):
        raise ValueError("Invalid cached page entry")
    raw_get = raw.get
    raw_s_stat = raw["src_stat"]
    if len(raw_s_stat) != 4:
        raise ValueError("Invalid src_stat")
    src_stat: StatTuple = (raw_s_stat[0], raw_s_stat[1], raw_s_stat[2], raw_s_stat[3])
    raw_inc = raw_get("inc_deps")
    if raw_inc:
        inc_deps: list[tuple[str, StatTuple | None, str]] = [
            (
                p_str,
                (st_list[0], st_list[1], st_list[2], st_list[3]) if st_list is not None else None,
                sh,
            )
            for p_str, st_list, sh in raw_inc
        ]
    else:
        inc_deps = []
    raw_out_stat = raw_get("out_stat")
    out_stat: StatTuple | None = (
        (raw_out_stat[0], raw_out_stat[1], raw_out_stat[2], raw_out_stat[3])
        if raw_out_stat is not None
        else None
    )
    raw_meta = raw_get("meta_public")
    raw_aliases = raw_get("aliases")
    raw_tags = raw_get("tags")
    raw_scan_diags = raw_get("scan_diags")
    raw_parse_diags = raw_get("parse_diags")
    raw_res_diags = raw_get("res_diags")
    raw_res_assets = raw_get("res_assets")
    raw_order = raw_get("order")
    heading_cls = Heading
    return CachedPageEntry(
        rel=raw["rel"],
        out_rel=raw["out_rel"],
        src_abs=raw["src_abs"],
        src_stat=src_stat,
        src_sha256=raw["src_sha256"],
        inc_deps=inc_deps,
        title=raw["title"],
        order=float(raw_order) if raw_order is not None else None,
        hidden=bool(raw_get("hidden", False)),
        draft=bool(raw_get("draft", False)),
        aliases=tuple(raw_aliases) if raw_aliases else (),
        tags=tuple(raw_tags) if raw_tags else (),
        meta_public=dict(raw_meta) if raw_meta else {},
        headings=[heading_cls(lvl, t, hid) for lvl, t, hid in raw["headings"]],
        anchors=[(a, s) for a, s in raw["anchors"]],
        text=raw["text"],
        llms_raw_body=raw_get("llms_raw_body"),
        scan_diags=[_dict_to_diag(d) for d in raw_scan_diags] if raw_scan_diags else [],
        parse_diags=[_dict_to_diag(d) for d in raw_parse_diags] if raw_parse_diags else [],
        outgoing_refs=raw["outgoing_refs"],
        resolve_fp=raw_get("resolve_fp", ""),
        res_diags=[_dict_to_diag(d) for d in raw_res_diags] if raw_res_diags else [],
        res_assets=[(s, d) for s, d in raw_res_assets] if raw_res_assets else [],
        graph_targets=raw_get("graph_targets") or [],
        render_fp=raw_get("render_fp", ""),
        out_stat=out_stat,
        out_sha256=raw_get("out_sha256", ""),
        llms_md_fp=raw_get("llms_md_fp", ""),
        llms_md=raw_get("llms_md"),
        search_sig=raw_get("search_sig", ""),
        page_desc=raw_get("page_desc", ""),
        index_sig=raw_get("index_sig", ""),
    )


def _corruption_diag(config: Config, msg: str) -> Diagnostic:
    return Diagnostic(
        level="info",
        code=MD2S016,
        file=config.cache.dir,
        line=None,
        message=msg,
        target=config.cache.dir,
    )


def load_warm_cache(
    config: Config,
    header_expected: dict[str, Any],
    *,
    in_memory_cache: WarmCache | None = None,
) -> tuple[WarmCache | None, list[Diagnostic]]:
    """Load and validate ``header.json`` + ``index.bin`` under ``<output_dir>/<cache.dir>``.

    Returns ``(WarmCache, [])`` on clean hit, ``(None, [])`` on absent or config-mismatched
    cache, and ``(None, [info_diag])`` if any cache file is corrupted, truncated, or unreadable.
    """
    cache_dir = config.output_dir / config.cache.dir
    header_path = cache_dir / "header.json"
    index_path = cache_dir / "index.bin"

    if cache_dir.is_symlink() or (cache_dir.exists() and not cache_dir.is_dir()):
        return None, [
            _corruption_diag(
                config,
                f"Unsafe or non-directory cache path '{config.cache.dir}'; ignoring warm cache",
            )
        ]
    if not cache_dir.exists():
        return None, []
    if not header_path.is_file() or not index_path.is_file():
        return None, [
            _corruption_diag(config, "Incomplete warm cache detected; discarding for clean rebuild")
        ]

    try:
        header_raw = header_path.read_bytes()
        header_st = header_path.stat()
        header_sha = sha256_bytes(header_raw)
        if (
            in_memory_cache is not None
            and in_memory_cache.cache_dir == cache_dir
            and in_memory_cache.header_sha256 == header_sha
            and in_memory_cache.header_mtime_ns == int(header_st.st_mtime_ns)
            and in_memory_cache.header_payload == header_expected
        ):
            return in_memory_cache, []
        header_obj = json.loads(header_raw.decode("utf-8"))
        if not isinstance(header_obj, dict):
            raise ValueError("Invalid cache header root")
        payload = header_obj.get("payload")
        digest = header_obj.get("sha256")
        if not isinstance(payload, dict) or not isinstance(digest, str):
            raise ValueError("Missing payload or sha256 in cache header")
        if sha256_bytes(_canonical_json_bytes(payload)) != digest:
            raise ValueError("Cache header checksum mismatch")
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return None, [
            _corruption_diag(
                config,
                f"Discarded corrupted or unreadable warm cache header ({exc}); rebuilding",
            )
        ]

    if payload != header_expected:
        return None, []

    try:
        idx_raw = index_path.read_bytes()
        if len(idx_raw) < len(_INDEX_MAGIC) + 32:
            raise ValueError("Truncated cache index")
        if not idx_raw.startswith(_INDEX_MAGIC):
            raise ValueError("Invalid cache index magic")
        body_end = len(idx_raw) - 32
        if hashlib.sha256(idx_raw[:body_end]).digest() != idx_raw[body_end:]:
            raise ValueError("Cache index checksum mismatch")
        decompressed = zlib.decompress(idx_raw[len(_INDEX_MAGIC) : body_end])
        data = json.loads(decompressed.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Invalid cache index payload")

        pages: dict[str, CachedPageEntry] = {}
        for rel_k, raw_entry in data.get("pages", {}).items():
            pages[str(rel_k)] = _dict_to_entry(raw_entry)

        file_stats: dict[str, tuple[StatTuple, str]] = {}
        for frel, item in data.get("file_stats", {}).items():
            st_list, fsha = item
            file_stats[str(frel)] = (
                (int(st_list[0]), int(st_list[1]), int(st_list[2]), int(st_list[3])),
                str(fsha),
            )

        return (
            WarmCache(
                cache_dir=cache_dir,
                header_payload=header_expected,
                header_mtime_ns=int(header_st.st_mtime_ns),
                header_sha256=header_sha,
                pages=pages,
                site_fps={str(k): str(v) for k, v in data.get("site_fps", {}).items()},
                syn_dir_fps={str(k): str(v) for k, v in data.get("syn_dir_fps", {}).items()},
                tag_page_fps={str(k): str(v) for k, v in data.get("tag_page_fps", {}).items()},
                file_stats=file_stats,
            ),
            [],
        )
    except (OSError, zlib.error, UnicodeDecodeError, KeyError, TypeError, ValueError) as exc:
        return None, [
            _corruption_diag(
                config,
                f"Discarded corrupted or unreadable warm cache index ({exc}); rebuilding",
            )
        ]


def save_warm_cache(
    cache_dir: Path,
    header_payload: dict[str, Any],
    *,
    pages: dict[str, CachedPageEntry],
    site_fps: dict[str, str],
    syn_dir_fps: dict[str, str],
    tag_page_fps: dict[str, str],
    file_stats: dict[str, tuple[StatTuple, str]],
    compress_level: int = 1,
) -> WarmCache:
    """Persist ``header.json`` and ``index.bin`` atomically with SHA-256 trailers."""
    header_doc = {
        "payload": header_payload,
        "sha256": sha256_bytes(_canonical_json_bytes(header_payload)),
    }
    header_bytes = (json.dumps(header_doc, sort_keys=True, indent=2) + "\n").encode("utf-8")

    index_obj = {
        "pages": {k: _entry_to_dict(v) for k, v in sorted(pages.items())},
        "site_fps": dict(sorted(site_fps.items())),
        "syn_dir_fps": dict(sorted(syn_dir_fps.items())),
        "tag_page_fps": dict(sorted(tag_page_fps.items())),
        "file_stats": {k: [list(st), sh] for k, (st, sh) in sorted(file_stats.items())},
    }
    raw_json = json.dumps(index_obj, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    compressed = zlib.compress(raw_json, level=compress_level)
    framed = bytearray(_INDEX_MAGIC)
    framed.extend(compressed)
    framed.extend(hashlib.sha256(framed).digest())

    if cache_dir.is_symlink() or (cache_dir.exists() and not cache_dir.is_dir()):
        raise OSError(f"Refusing to write cache to unsafe or non-directory path: {cache_dir}")
    header_path = cache_dir / "header.json"
    _atomic_write_bytes(header_path, header_bytes)
    _atomic_write_bytes(cache_dir / "index.bin", bytes(framed))
    try:
        hst_mtime_ns = int(os.stat(header_path).st_mtime_ns)
    except OSError:
        hst_mtime_ns = 0
    return WarmCache(
        cache_dir=cache_dir,
        header_payload=header_payload,
        header_mtime_ns=hst_mtime_ns,
        header_sha256=sha256_bytes(header_bytes),
        pages=pages,
        site_fps=site_fps,
        syn_dir_fps=syn_dir_fps,
        tag_page_fps=tag_page_fps,
        file_stats=file_stats,
    )


def extract_outgoing_refs(
    tokens: Sequence[Token],
    *,
    toc_marker: bool,
    autolink_code_paths: bool,
) -> list[dict[str, Any]]:
    """Extract compact pre-resolution target refs from parsed tokens for fingerprinting."""
    refs: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, ...]] = set()
    t_total = len(tokens)
    t_idx = 0
    while t_idx < t_total:
        tok = tokens[t_idx]
        if (
            toc_marker
            and t_idx + 2 < t_total
            and tok.type == "paragraph_open"
            and tokens[t_idx + 1].type == "inline"
            and tokens[t_idx + 2].type == "paragraph_close"
        ):
            kids = tokens[t_idx + 1].children or []
            if (
                len(kids) == 3
                and kids[0].type == "link_open"
                and kids[1].type == "text"
                and kids[2].type == "link_close"
            ):
                wl = kids[0].meta.get("wikilink")
                if wl is not None and str(wl.get("raw", "")).strip().lower() == "toc":
                    tgt = str(wl.get("target", ""))
                    rkey = ("toc", tgt)
                    if rkey not in seen_keys:
                        seen_keys.add(rkey)
                        refs.append({"k": "toc", "tgt": tgt})
                    t_idx += 3
                    continue
        if tok.type == "inline" and tok.children:
            link_depth = 0
            for child in tok.children:
                ctype = child.type
                if ctype == "link_open":
                    link_depth += 1
                    wl = child.meta.get("wikilink")
                    if wl is not None:
                        tgt = str(wl["target"])
                        frag = str(wl["fragment"]) if wl.get("fragment") else ""
                        raw = str(wl.get("raw", ""))
                        rkey = ("wl", tgt, frag, raw)
                        if rkey not in seen_keys:
                            seen_keys.add(rkey)
                            refs.append({"k": "wl", "tgt": tgt, "frag": frag, "raw": raw})
                    else:
                        hv = str(child.attrGet("href") or "")
                        rkey = ("href", hv)
                        if rkey not in seen_keys:
                            seen_keys.add(rkey)
                            refs.append({"k": "href", "v": hv})
                elif ctype == "link_close":
                    if link_depth > 0:
                        link_depth -= 1
                elif ctype == "image":
                    wl = child.meta.get("wikilink")
                    if wl is not None:
                        tgt = str(wl["target"])
                        rkey = ("wlembed", tgt)
                        if rkey not in seen_keys:
                            seen_keys.add(rkey)
                            refs.append({"k": "wlembed", "tgt": tgt})
                    else:
                        sv = str(child.attrGet("src") or "")
                        rkey = ("img", sv)
                        if rkey not in seen_keys:
                            seen_keys.add(rkey)
                            refs.append({"k": "img", "v": sv})
                elif ctype == "code_inline" and autolink_code_paths and link_depth == 0:
                    cv = child.content
                    rkey = ("code", cv)
                    if rkey not in seen_keys:
                        seen_keys.add(rkey)
                        refs.append({"k": "code", "v": cv})
        t_idx += 1
    return refs


def _page_anchors_digest(index: SiteIndex, rel: PurePosixPath) -> str:
    ids = sorted(index.heading_ids.get(rel, ()))
    hmap = sorted(index.heading_text_map.get(rel, {}).items())
    return sha256_bytes(_canonical_json_bytes([ids, hmap]))


def compute_resolve_fp(
    page: Page,
    *,
    outgoing_refs: Sequence[dict[str, Any]],
    inc_deps: Sequence[tuple[str, StatTuple | None, str]],
    src_sha256: str,
    config_hash: str,
    site_index: SiteIndex,
    config: Config,
    disk_stat_cache: dict[Path, StatTuple | None],
    ignore_globs_compiled: tuple[Any, ...] | None = None,
) -> tuple[str, list[PurePosixPath]]:
    """Compute dependency fingerprint and resolved graph targets for ``page``."""
    if ignore_globs_compiled is None:
        ignore_globs_compiled = tuple(compile_glob(g) for g in config.link_ignore)

    def _dstat(path: Path | None) -> list[int] | None:
        if path is None:
            return None
        if path not in disk_stat_cache:
            disk_stat_cache[path] = stat_file_tuple(path)
        st = disk_stat_cache[path]
        return list(st) if st is not None else None

    anchor_digests: dict[PurePosixPath, str] = {}

    def _adig(rel: PurePosixPath) -> str:
        d = anchor_digests.get(rel)
        if d is None:
            d = _page_anchors_digest(site_index, rel)
            anchor_digests[rel] = d
        return d

    ref_sigs: list[Any] = []
    graph_targets: set[PurePosixPath] = set()
    for ref in outgoing_refs:
        k = ref["k"]
        if k == "toc":
            tp, _, _ = resolve_wikilink_page(page, ref["tgt"], site_index.wikilinks)
            ref_sigs.append(["toc", tp.rel.as_posix() if tp is not None else None])
            continue

        if k == "wl":
            raw_target = ref["tgt"]
            raw_frag = ref["frag"]
            if not raw_target and raw_frag:
                rid, valid = _resolve_heading_fragment(page, raw_frag, site_index, is_wikilink=True)
                sug = None if valid else site_index.suggest_heading(page.rel, _base_slug(raw_frag))
                ref_sigs.append(["wl_self", rid, valid, sug])
                continue
            target_page, others, case_rel = resolve_wikilink_page(
                page, raw_target, site_index.wikilinks
            )
            if target_page is None:
                ref_sigs.append(["wl_miss", raw_target, site_index.suggest_wikilink(raw_target)])
                continue
            graph_targets.add(target_page.rel)
            frag_sig: Any = None
            if raw_frag:
                rid, valid = _resolve_heading_fragment(
                    target_page, raw_frag, site_index, is_wikilink=True
                )
                sug_h = (
                    None
                    if valid
                    else site_index.suggest_heading(target_page.rel, _base_slug(raw_frag))
                )
                frag_sig = [rid, valid, sug_h, _adig(target_page.rel) if not valid else None]
            ref_sigs.append(
                [
                    "wl_ok",
                    target_page.rel.as_posix(),
                    target_page.out_rel.as_posix(),
                    others,
                    case_rel,
                    frag_sig,
                ]
            )
            continue

        if k == "wlembed":
            raw_target = ref["tgt"]
            asset_rel, others, case_rel = resolve_wikilink_embed(
                page,
                raw_target,
                site_index.docs_non_md_files,
                embed_index=site_index.embed_index,
            )
            if asset_rel is None:
                ref_sigs.append(["wlembed_miss", raw_target, site_index.suggest_embed(raw_target)])
            else:
                ref_sigs.append(
                    [
                        "wlembed_ok",
                        asset_rel.as_posix(),
                        _dstat(site_index.docs_dir / asset_rel),
                        others,
                        case_rel,
                    ]
                )
            continue

        if k == "href":
            href = ref["v"]
            if config.link_map:
                mapped = _match_link_map(href, page, config.link_map)
                if mapped is not None:
                    ref_sigs.append(["href_map", mapped])
                    continue
            kind, scheme = classify_with_scheme(href)
            if kind in ("external", "external_scheme", "scheme_ignored", "mailto_tel", "empty"):
                ref_sigs.append(["href_ext", kind, scheme])
                continue
            if kind == "anchor":
                raw_frag = href.strip()[1:]
                if not raw_frag:
                    ref_sigs.append(["href_anchor_empty"])
                else:
                    rid, valid = _resolve_heading_fragment(
                        page, raw_frag, site_index, is_wikilink=False
                    )
                    sug = None if valid else site_index.suggest_heading(page.rel, unquote(raw_frag))
                    ref_sigs.append(["href_anchor", rid, valid, sug])
                continue
            if ignore_globs_compiled and _match_link_ignore(href, page, ignore_globs_compiled):
                ref_sigs.append(["href_ignored"])
                continue
            res = resolve_relative(
                page,
                href,
                docs_dir=site_index.docs_dir,
                repo_root=site_index.repo_root,
                pages_by_rel=site_index.pages_by_rel,
                exists=site_index.exists,
                is_dir=site_index.is_dir,
                case_lookup=site_index.case_lookup,
                link_style=config.link_style,
                tables=site_index.clean_tables,
                include_broken_target=False,
                url_prefix=config.url_prefix,
                alias_table=site_index.aliases,
            )
            ambig = res.ambiguous_dir_page.rel.as_posix() if res.ambiguous_dir_page else None
            if res.kind == "page" and res.page is not None:
                graph_targets.add(res.page.rel)
                frag_s: Any = None
                if res.fragment:
                    rid, valid = _resolve_heading_fragment(
                        res.page, res.fragment, site_index, is_wikilink=False
                    )
                    sug_h = (
                        None
                        if valid
                        else site_index.suggest_heading(res.page.rel, unquote(res.fragment))
                    )
                    frag_s = [rid, valid, sug_h, _adig(res.page.rel) if not valid else None]
                ref_sigs.append(
                    [
                        "href_page",
                        res.page.rel.as_posix(),
                        res.page.out_rel.as_posix(),
                        res.case_mismatch_of,
                        ambig,
                        frag_s,
                    ]
                )
            elif res.kind in ("doc_asset", "repo_file"):
                ref_sigs.append(
                    [
                        "href_file",
                        res.kind,
                        str(res.target) if res.target else "",
                        _dstat(res.target),
                        res.case_mismatch_of,
                        res.from_excluded_dir,
                    ]
                )
            else:
                code = res.broken_code or MD2S002
                raw_sug = href.split("#", 1)[0].split("?", 1)[0]
                sug_q = raw_sug.lstrip("/") if raw_sug.startswith("/") else raw_sug
                if code == MD2S001:
                    sug = site_index.suggest_page(page, sug_q)
                elif code == MD2S002:
                    sug = site_index.suggest_asset(page, res.target, sug_q)
                else:
                    sug = None
                ref_sigs.append(["href_broken", code, res.broken_message or "", sug])
            continue

        if k == "img":
            src_val = ref["v"]
            kind, scheme = classify_with_scheme(src_val)
            if kind in (
                "external",
                "external_scheme",
                "mailto_tel",
                "empty",
                "anchor",
                "scheme_ignored",
            ):
                ref_sigs.append(["img_ext", kind, scheme])
                continue
            res = resolve_relative(
                page,
                src_val,
                docs_dir=site_index.docs_dir,
                repo_root=site_index.repo_root,
                pages_by_rel=site_index.pages_by_rel,
                exists=site_index.exists,
                is_dir=site_index.is_dir,
                case_lookup=site_index.case_lookup,
                link_style="strict",
                tables=site_index.clean_tables,
            )
            if res.kind in ("doc_asset", "repo_file"):
                ref_sigs.append(
                    [
                        "img_file",
                        res.kind,
                        str(res.target) if res.target else "",
                        _dstat(res.target),
                        res.case_mismatch_of,
                    ]
                )
            else:
                raw_sug = src_val.split("#", 1)[0].split("?", 1)[0]
                code = res.broken_code or MD2S002
                sug = (
                    site_index.suggest_asset(page, res.target, raw_sug) if code == MD2S002 else None
                )
                ref_sigs.append(["img_broken", code, sug])
            continue

        if k == "code":
            res = _autolink_code_span(ref["v"], page, site_index)
            if res is None:
                ref_sigs.append(["code_none"])
            elif res.kind == "page" and res.page is not None:
                graph_targets.add(res.page.rel)
                ref_sigs.append(["code_page", res.page.out_rel.as_posix()])
            else:
                ref_sigs.append(
                    [
                        "code_file",
                        res.kind,
                        str(res.target) if res.target else "",
                        _dstat(res.target),
                    ]
                )

    raw_img = page.meta.get("image")
    social_sig: Any = None
    if isinstance(raw_img, str) and raw_img.strip():
        found_social = resolve_page_social_asset(raw_img, page, config.docs_dir)
        social_sig = (
            [str(found_social[0]), found_social[1].as_posix(), _dstat(found_social[0])]
            if found_social is not None
            else raw_img.strip()
        )

    payload = (
        src_sha256,
        tuple((p, sh) for p, _st, sh in inc_deps),
        config_hash,
        page.out_rel.as_posix(),
        social_sig,
        ref_sigs,
    )
    return (
        _repr_sha256(payload),
        sorted(graph_targets, key=lambda p: p.as_posix()),
    )


def _nav_node_shallow_sig(node: NavNode) -> tuple[Any, ...]:
    return (
        node.label,
        node.page.out_rel.as_posix() if node.page is not None else None,
        node.external_href,
        node.section_out_rel.as_posix() if node.section_out_rel is not None else None,
        node.is_dir,
        node.is_separator,
        node.is_header,
        bool(node.children),
    )


def nav_tree_full_hash(nav: Sequence[NavNode]) -> str:
    """Compute canonical SHA-256 over the entire navigation tree (``full`` mode)."""

    def _ser(nodes: Sequence[NavNode]) -> tuple[Any, ...]:
        return tuple((*_nav_node_shallow_sig(n), _ser(n.children)) for n in nodes)

    return _repr_sha256(_ser(nav))


def _window_items_sig(
    children: Sequence[NavNode],
    active_idx: int | None,
    limit: int,
    node_cache: dict[int, tuple[Any, ...]] | None = None,
    nav_ids: dict[int, str] | None = None,
) -> tuple[Any, ...]:
    def _nsig(n: NavNode) -> tuple[Any, ...]:
        nid = id(n)
        if node_cache is None:
            return (*_nav_node_shallow_sig(n), nav_ids.get(nid) if nav_ids is not None else None)
        cached = node_cache.get(nid)
        if cached is None:
            cached = (*_nav_node_shallow_sig(n), nav_ids.get(nid) if nav_ids is not None else None)
            node_cache[nid] = cached
        return cached

    total = len(children)
    if limit <= 0 or total <= limit:
        return tuple(_nsig(c) for c in children)
    if active_idx is None:
        return ("trunc_head", total, tuple(_nsig(c) for c in children[:limit]))
    half = limit // 2
    start = max(0, active_idx - half)
    end = min(total, start + limit)
    if end - start < limit:
        start = max(0, end - limit)
    return (
        "trunc_win",
        total,
        start,
        end,
        tuple(_nsig(children[i]) for i in range(start, end)),
    )


def nav_fragment_hash(
    page: Page,
    session: RenderSession,
    *,
    full_nav_hash: str,
    hash_cache: dict[str, Any] | None = None,
) -> str:
    """Return nav dependency hash for ``page`` (full nav tree or windowed ancestor slices)."""
    if not session.nav_windowed:
        return full_nav_hash

    root_nodes = session.site.nav
    chain = session.ancestor_chains.get(page.rel)
    if not chain:
        chain = session.dir_to_chain.get(page.out_rel, ())

    limit = session.site.config.nav_sibling_limit
    if hash_cache is not None:
        node_cache: dict[int, tuple[Any, ...]] | None = hash_cache.setdefault("nodes", {})
        win_cache: dict[tuple[int, int | None], str] | None = hash_cache.setdefault("wins", {})
    else:
        node_cache = None
        win_cache = None

    def _cached_win(children: Sequence[NavNode], active_idx: int | None) -> str:
        if win_cache is not None:
            wkey = (id(children), active_idx)
            hit = win_cache.get(wkey)
            if hit is not None:
                return hit
            sig = _repr_sha256(
                _window_items_sig(children, active_idx, limit, node_cache, session.nav_ids)
            )
            win_cache[wkey] = sig
            return sig
        return _repr_sha256(
            _window_items_sig(children, active_idx, limit, node_cache, session.nav_ids)
        )

    top_active = chain[0] if chain else None
    slices: list[Any] = [_cached_win(root_nodes, top_active)]
    cur_list = root_nodes
    for pos, idx in enumerate(chain):
        if not (0 <= idx < len(cur_list)):
            break
        node = cur_list[idx]
        if node.children:
            next_active = chain[pos + 1] if pos + 1 < len(chain) else None
            slices.append(
                (idx, session.nav_ids.get(id(node)), _cached_win(node.children, next_active))
            )
        cur_list = node.children

    extra = session.large_index_children.get(page.out_rel)
    extra_sig = tuple(_nav_node_shallow_sig(c) for c in extra) if extra else None
    return _repr_sha256((tuple(slices), extra_sig))


def compute_render_fp(
    *,
    resolve_fp: str,
    nav_fp: str,
    header_payload: dict[str, Any],
    site_render_flags: Sequence[Any],
    prev_next: Any,
    breadcrumbs: Sequence[Any],
    edit_href: str | None,
    last_updated: Any,
    tag_chips: Sequence[Any],
    backlinks_sig: Any,
    has_mermaid: bool,
    has_math: bool,
) -> str:
    """Compute final per-page dependency fingerprint governing HTML reuse."""
    payload = (
        resolve_fp,
        nav_fp,
        header_payload["config_hash"],
        header_payload["template_static_hash"],
        header_payload["custom_css_hash"],
        tuple(site_render_flags),
        prev_next,
        tuple(breadcrumbs),
        edit_href,
        last_updated,
        tuple(tag_chips),
        backlinks_sig,
        has_mermaid,
        has_math,
    )
    return _repr_sha256(payload)


def verify_cached_output_file(
    dest_path: Path | str,
    *,
    cached_stat: StatTuple | None,
    cached_sha256: str,
    header_mtime_ns: int,
) -> bool:
    """Return ``True`` if ``dest_path`` exists cleanly and matches the cached output."""
    if not cached_sha256:
        return False
    cur_stat = stat_file_tuple(dest_path)
    if cur_stat is None:
        return False
    if (
        cached_stat is not None
        and cur_stat == cached_stat
        and (header_mtime_ns <= 0 or cur_stat[0] < header_mtime_ns)
    ):
        return True
    try:
        with open(dest_path, "rb") as fh:
            return sha256_bytes(fh.read()) == cached_sha256
    except OSError:
        return False


def iter_site_render_flags(
    session: RenderSession,
    config: Config,
) -> list[Any]:
    """Return global render flags embedded into every page HTML wrapper."""
    fav_sig: Any = None
    if session.favicon_spec is not None:
        fav_sig = (
            session.favicon_spec.data_or_url,
            session.favicon_spec.asset_dest.as_posix() if session.favicon_spec.asset_dest else None,
            session.favicon_spec.mime_type,
        )
    social_sig = (
        session.site_social_dest.as_posix() if session.site_social_dest is not None else None
    )
    return [
        session.nav_windowed,
        session.search_sharded,
        session.has_custom_css,
        fav_sig,
        social_sig,
        session.has_edit_config,
        __version__,
    ]


def collect_page_search_entry_sig(page: Page) -> str:
    """Hash everything ``search.py`` indexes for a single page."""
    raw_search = page.meta.get("search")
    search_val = (
        tuple(sorted((str(k), repr(v)) for k, v in raw_search.items()))
        if isinstance(raw_search, dict)
        else raw_search
    )
    raw_kw = page.meta.get("keywords")
    kw_val = (
        tuple(str(x).strip() for x in raw_kw)
        if isinstance(raw_kw, (list, tuple))
        else str(raw_kw or "").strip()
    )
    payload = (
        page.out_rel.as_posix(),
        page.title,
        page.text,
        tuple((h.level, h.text, h.id) for h in page.headings),
        page.tags,
        page.aliases,
        kw_val,
        search_val,
        page.draft,
        page.hidden,
    )
    return _repr_sha256(payload)


def filter_resolved_diags_for_page(
    diags: Iterable[Diagnostic],
    *,
    page_rel: str,
    parse_diag_set: set[Diagnostic],
    scan_diag_set: set[Diagnostic],
) -> list[Diagnostic]:
    """Return post-resolve diagnostics owned by ``page_rel`` excluding scan/parse diags."""
    return [
        d
        for d in diags
        if d.file == page_rel and d not in parse_diag_set and d not in scan_diag_set
    ]
