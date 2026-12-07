"""Deterministic recursive Markdown directory scanner."""

from __future__ import annotations

import os
import re
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import Any

from md2site.config import Config, ConfigError
from md2site.diagnostics_catalog import MD2S009, MD2S016
from md2site.frontmatter import split_front_matter
from md2site.model import Diagnostic, Page
from md2site.paths import assign_out_rels
from md2site.titles import page_title

DEFAULT_EXCLUDE_DIRS = frozenset({".git", "node_modules", ".venv", "__pycache__"})
MARKDOWN_EXTENSIONS = frozenset({".md", ".markdown"})
DOC_LIKE_SKIP_EXTENSIONS = frozenset({".mdx", ".rst", ".adoc", ".txt"})
_PASSTHROUGH_TXT_NAMES = frozenset({"robots.txt", "humans.txt", "ads.txt"})


def _glob_to_regex(pattern: str) -> re.Pattern[str]:
    """Compile a POSIX glob pattern supporting ``**``, ``*``, ``?``, and ``[...]``."""
    parts: list[str] = ["^"]
    i = 0
    n = len(pattern)
    while i < n:
        ch = pattern[i]
        if ch == "*":
            if i + 1 < n and pattern[i + 1] == "*":
                if i + 2 < n and pattern[i + 2] == "/":
                    parts.append("(?:.+/)?")
                    i += 3
                else:
                    parts.append(".*")
                    i += 2
            else:
                parts.append("[^/]*")
                i += 1
        elif ch == "?":
            parts.append("[^/]")
            i += 1
        elif ch == "[":
            end = pattern.find("]", i + 1)
            if end == -1:
                parts.append(re.escape(ch))
                i += 1
            else:
                parts.append(pattern[i : end + 1])
                i = end + 1
        else:
            parts.append(re.escape(ch))
            i += 1
    parts.append("$")
    return re.compile("".join(parts))


class ExcludeMatcher:
    """Compiled matcher for config exclude globs."""

    def __init__(self, patterns: tuple[str, ...]) -> None:
        self._dir_patterns: list[tuple[bool, re.Pattern[str]]] = []
        self._file_patterns: list[tuple[bool, re.Pattern[str]]] = []
        for raw in patterns:
            norm = raw.strip().replace("\\", "/")
            if not norm:
                continue
            is_dir_only = norm.endswith("/")
            pat = norm.rstrip("/")
            has_slash = "/" in pat
            compiled = _glob_to_regex(pat)
            if is_dir_only:
                self._dir_patterns.append((has_slash, compiled))
            else:
                self._file_patterns.append((has_slash, compiled))
                self._dir_patterns.append((has_slash, compiled))

    def matches_dir(self, rel: PurePosixPath) -> bool:
        posix = rel.as_posix()
        name = rel.name
        for has_slash, regex in self._dir_patterns:
            target = posix if has_slash else name
            if regex.match(target) or regex.match(posix):
                return True
        return False

    def matches_file(self, rel: PurePosixPath) -> bool:
        posix = rel.as_posix()
        name = rel.name
        for has_slash, regex in self._file_patterns:
            target = posix if has_slash else name
            if regex.match(target) or regex.match(posix):
                return True
        return False


_ExcludeMatcher = ExcludeMatcher


def _coerce_order(meta: dict[str, Any], rel_str: str, diags: list[Diagnostic]) -> float | None:
    if "order" not in meta or meta["order"] is None:
        return None
    val = meta["order"]
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return float(val)
    diags.append(
        Diagnostic(
            level="warning",
            code=MD2S009,
            file=rel_str,
            line=1,
            message=f"Invalid front matter 'order': expected number, got {type(val).__name__}",
        )
    )
    return None


def _coerce_bool(meta: dict[str, Any], key: str, rel_str: str, diags: list[Diagnostic]) -> bool:
    if key not in meta or meta[key] is None:
        return False
    val = meta[key]
    if isinstance(val, bool):
        return val
    diags.append(
        Diagnostic(
            level="warning",
            code=MD2S009,
            file=rel_str,
            line=1,
            message=f"Invalid front matter '{key}': expected boolean, got {type(val).__name__}",
        )
    )
    return False


def _coerce_str_tuple(
    meta: dict[str, Any], key: str, rel_str: str, diags: list[Diagnostic]
) -> tuple[str, ...]:
    if key not in meta or meta[key] is None:
        return ()
    val = meta[key]
    if isinstance(val, list):
        return tuple(str(item) for item in val if item is not None and str(item) != "")
    if isinstance(val, str):
        if key == "tags":
            return tuple(part.strip() for part in val.split(",") if part.strip())
        return (val,) if val else ()
    diags.append(
        Diagnostic(
            level="warning",
            code=MD2S009,
            file=rel_str,
            line=1,
            message=f"Invalid front matter '{key}': expected list of strings",
        )
    )
    return ()


def _is_inside_output(path: Path, output_dir: Path) -> bool:
    resolved = path.resolve()
    return resolved == output_dir or output_dir in resolved.parents


def scan(config: Config, *, include_drafts: bool = False) -> tuple[list[Page], list[Diagnostic]]:
    """Deterministically scan ``config.docs_dir`` for Markdown pages."""
    docs_dir = config.docs_dir.resolve()
    if not docs_dir.is_dir():
        raise ConfigError(f"docs_dir does not exist or is not a directory: {docs_dir}")

    output_dir = config.output_dir.resolve()
    matcher = ExcludeMatcher(config.exclude)
    diagnostics: list[Diagnostic] = []

    raw_entries: list[tuple[PurePosixPath, Path, bool]] = []
    skipped_doc_exts: Counter[str] = Counter()

    def _walk(current_dir: Path, rel_dir: PurePosixPath | None) -> None:
        with os.scandir(current_dir) as it:
            entries = sorted(it, key=lambda e: e.name)

        for entry in entries:
            name = entry.name
            entry_rel = PurePosixPath(name) if rel_dir is None else rel_dir / name
            entry_path = Path(entry.path)

            if entry.is_dir(follow_symlinks=False):
                if name in DEFAULT_EXCLUDE_DIRS or name.startswith("."):
                    continue
                if entry_path == output_dir or (
                    entry.is_symlink() and _is_inside_output(entry_path, output_dir)
                ):
                    continue
                if os.path.exists(os.path.join(entry.path, ".md2site-manifest.json")):
                    continue
                if matcher.matches_dir(entry_rel):
                    continue
                _walk(entry_path, entry_rel)
            elif entry.is_file(follow_symlinks=True):
                is_sym = entry.is_symlink()
                if entry_path == output_dir or (
                    is_sym and _is_inside_output(entry_path, output_dir)
                ):
                    continue
                if matcher.matches_file(entry_rel):
                    continue
                suffix = os.path.splitext(name)[1].lower()
                if suffix not in MARKDOWN_EXTENSIONS:
                    if (
                        suffix in DOC_LIKE_SKIP_EXTENSIONS
                        and name.lower() not in _PASSTHROUGH_TXT_NAMES
                    ):
                        skipped_doc_exts[suffix] += 1
                    continue
                raw_entries.append((entry_rel, entry_path, is_sym))

    if not _is_inside_output(docs_dir, output_dir):
        _walk(docs_dir, None)

    for ext in sorted(skipped_doc_exts):
        count = skipped_doc_exts[ext]
        noun = "file was" if count == 1 else "files were"
        diagnostics.append(
            Diagnostic(
                level="warning",
                code=MD2S016,
                file=".",
                line=None,
                message=f"{count} {ext} {noun} not built",
                target=ext,
            )
        )

    candidates: list[dict[str, Any]] = []
    for rel, src_path, is_sym in raw_entries:
        rel_str = rel.as_posix()
        raw_bytes = src_path.read_bytes()
        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw_bytes.decode("utf-8-sig", errors="replace")
            diagnostics.append(
                Diagnostic(
                    level="warning",
                    code=MD2S009,
                    file=rel_str,
                    line=None,
                    message="File is not valid UTF-8; invalid byte sequences were replaced",
                )
            )

        meta, body, body_offset, fm_err = split_front_matter(
            text,
            max_bytes=config.max_front_matter_bytes,
            parser=config.frontmatter.parser,
        )
        if fm_err is not None:
            diagnostics.append(
                Diagnostic(
                    level="warning",
                    code=MD2S009,
                    file=rel_str,
                    line=1,
                    message=fm_err,
                )
            )

        draft = _coerce_bool(meta, "draft", rel_str, diagnostics)
        if draft and not include_drafts:
            continue

        hidden = _coerce_bool(meta, "hidden", rel_str, diagnostics)
        order = _coerce_order(meta, rel_str, diagnostics)
        aliases = _coerce_str_tuple(meta, "aliases", rel_str, diagnostics)
        tags = _coerce_str_tuple(meta, "tags", rel_str, diagnostics)
        title = page_title(meta, body, rel.name)

        candidates.append(
            {
                "src": src_path.resolve() if is_sym else src_path,
                "rel": rel,
                "title": title,
                "order": order,
                "hidden": hidden,
                "draft": draft,
                "aliases": aliases,
                "tags": tags,
                "meta": meta,
                "body": body,
                "body_offset": body_offset,
            }
        )

    out_map, path_diags = assign_out_rels([c["rel"] for c in candidates])
    diagnostics.extend(path_diags)

    pages: list[Page] = []
    for c in candidates:
        page = Page(
            src=c["src"],
            rel=c["rel"],
            out_rel=out_map[c["rel"]],
            title=c["title"],
            order=c["order"],
            hidden=c["hidden"],
            draft=c["draft"],
            aliases=c["aliases"],
            tags=c["tags"],
            meta=c["meta"],
        )
        page._body = c["body"]
        page._body_line_offset = c["body_offset"]
        pages.append(page)
    pages.sort(key=lambda p: p.rel.as_posix())
    return pages, diagnostics
