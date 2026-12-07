"""Filesystem and POSIX URL path utilities for md2site."""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Sequence
from functools import lru_cache
from pathlib import PurePosixPath
from urllib.parse import quote

from md2site.diagnostics_catalog import MD2S008
from md2site.model import Diagnostic

INDEX_STEMS = frozenset({"index", "README"})
_SAFE_SEG_RE = re.compile(r"^[A-Za-z0-9._~-]+$")


@lru_cache(maxsize=4096)
def _quote_seg(seg: str) -> str:
    if _SAFE_SEG_RE.match(seg):
        return seg
    return quote(seg, safe="")


def out_rel_for(rel_md: PurePosixPath) -> PurePosixPath:
    """Compute the default output HTML path for a source Markdown path."""
    if rel_md.stem in INDEX_STEMS:
        return rel_md.with_name("index.html")
    return rel_md.with_suffix(".html")


def assign_out_rels(
    rels: Sequence[PurePosixPath],
) -> tuple[dict[PurePosixPath, PurePosixPath], list[Diagnostic]]:
    """Assign output HTML paths for a collection of Markdown paths.

    If a directory contains both ``index.*`` and ``README.*``, ``index.*`` takes
    ``index.html``, ``README.*`` falls back to ``README.html``, and an
    ``MD2S008`` warning diagnostic is emitted. Any remaining output path or
    Unicode NFC/NFD collisions also emit ``MD2S008``.
    """
    by_dir: dict[str, list[tuple[str, str, PurePosixPath]]] = defaultdict(list)
    items: list[tuple[str, PurePosixPath]] = sorted(
        ((rel.as_posix(), rel) for rel in rels), key=lambda kv: kv[0]
    )
    for rel_str, rel in items:
        slash = rel_str.rfind("/")
        if slash != -1:
            dir_str = rel_str[:slash]
            name = rel_str[slash + 1 :]
        else:
            dir_str = "."
            name = rel_str
        by_dir[dir_str].append((rel_str, name, rel))

    mapping: dict[PurePosixPath, PurePosixPath] = {}
    diagnostics: list[Diagnostic] = []
    seen_out: dict[str, str] = {}
    seen_nfc: dict[str, str] = {}

    for dir_str in sorted(by_dir):
        files = by_dir[dir_str]
        first_index_rel: str | None = None
        first_index_name = ""
        for rel_str, name, _rel in files:
            dot = name.rfind(".")
            stem = name[:dot] if dot > 0 else name
            if stem == "index":
                first_index_rel = rel_str
                first_index_name = name
                break
        has_index = first_index_rel is not None

        for rel_str, name, rel in files:
            dot = name.rfind(".")
            stem = name[:dot] if dot > 0 else name
            prefix = "" if dir_str == "." else f"{dir_str}/"
            if has_index and stem == "README":
                assert first_index_rel is not None
                cand_str = f"{prefix}README.html"
                diagnostics.append(
                    Diagnostic(
                        level="warning",
                        code=MD2S008,
                        file=rel_str,
                        line=None,
                        message=(
                            f"Folder already has {first_index_name}; emitting {name} as {cand_str}"
                        ),
                        target=first_index_rel,
                        suggestion=cand_str,
                    )
                )
            elif stem in INDEX_STEMS:
                cand_str = f"{prefix}index.html"
            elif dot > 0:
                cand_str = f"{rel_str[: len(rel_str) - (len(name) - dot)]}.html"
            else:
                cand_str = f"{rel_str}.html"

            if cand_str in seen_out:
                first_str = seen_out[cand_str]
                diagnostics.append(
                    Diagnostic(
                        level="warning",
                        code=MD2S008,
                        file=rel_str,
                        line=None,
                        message=(
                            f"Output path collision at {cand_str} (already claimed by {first_str})"
                        ),
                        target=first_str,
                    )
                )
            else:
                seen_out[cand_str] = rel_str
                nfc_key = unicodedata.normalize("NFC", cand_str)
                if nfc_key in seen_nfc:
                    first_str = seen_nfc[nfc_key]
                    diagnostics.append(
                        Diagnostic(
                            level="warning",
                            code=MD2S008,
                            file=rel_str,
                            line=None,
                            message=(
                                f"Output path Unicode NFC/NFD collision at {cand_str} "
                                f"(conflicts with {first_str})"
                            ),
                            target=first_str,
                        )
                    )
                else:
                    seen_nfc[nfc_key] = rel_str
            mapping[rel] = PurePosixPath(cand_str)

    return mapping, diagnostics


def root_prefix(out_rel: PurePosixPath) -> str:
    """Return the relative prefix from an output HTML file back to site root."""
    s = out_rel.as_posix()
    depth = len(out_rel.parts) - 1 if not s or s == "." or s.startswith("/") else s.count("/")
    if depth <= 0:
        return "./"
    return "../" * depth


_SAFE_POSIX_PATH_RE = re.compile(r"^[A-Za-z0-9._~/-]+$")


@lru_cache(maxsize=16384)
def _quote_posix_str(s: str) -> str:
    if not s or s == ".":
        return ""
    if s.startswith("/"):
        parts = PurePosixPath(s).parts
        return "/".join(_quote_seg(part) for part in parts)
    if _SAFE_POSIX_PATH_RE.match(s):
        return s
    return "/".join(_quote_seg(part) for part in s.split("/"))


def quote_posix_path(path: PurePosixPath | str) -> str:
    """Percent-encode each segment of a POSIX path while preserving ``/``."""
    s = path if isinstance(path, str) else path.as_posix()
    if s and s != "." and not s.startswith("/") and _SAFE_POSIX_PATH_RE.match(s):
        return s
    return _quote_posix_str(s)


@lru_cache(maxsize=8192)
def _dir_rel_prefix(from_dir: str, to_dir: str) -> str:
    if from_dir == to_dir:
        return "./"
    from_parts = tuple(from_dir.split("/")) if from_dir else ()
    to_parts = tuple(to_dir.split("/")) if to_dir else ()
    common = 0
    for a, b in zip(from_parts, to_parts, strict=False):
        if a != b:
            break
        common += 1
    ups = len(from_parts) - common
    rem = to_parts[common:]
    quoted_rem = "/".join(_quote_seg(part) for part in rem)
    if ups == 0:
        return f"{quoted_rem}/" if quoted_rem else "./"
    prefix = "../" * ups
    return f"{prefix}{quoted_rem}/" if quoted_rem else prefix


def rel_url(from_out: PurePosixPath, to_out: PurePosixPath) -> str:
    """Compute a relative, percent-encoded URL from one output file to another."""
    from_s = from_out.as_posix()
    to_s = to_out.as_posix()

    if (
        not from_s
        or from_s == "."
        or from_s.startswith("/")
        or not to_s
        or to_s == "."
        or to_s.startswith("/")
    ):
        from_dir_parts = from_out.parts[:-1]
        to_dir_parts = to_out.parts[:-1]
        common = 0
        for a, b in zip(from_dir_parts, to_dir_parts, strict=False):
            if a != b:
                break
            common += 1
        ups = len(from_dir_parts) - common
        remainder = to_out.parts[common:]
        quoted_remainder = "/".join(_quote_seg(part) for part in remainder)
        if ups == 0:
            if len(remainder) == 1:
                return f"./{quoted_remainder}"
            return quoted_remainder
        return f"{'../' * ups}{quoted_remainder}"

    f_slash = from_s.rfind("/")
    from_dir = from_s[:f_slash] if f_slash != -1 else ""
    t_slash = to_s.rfind("/")
    to_dir = to_s[:t_slash] if t_slash != -1 else ""
    to_name = to_s[t_slash + 1 :] if t_slash != -1 else to_s
    return f"{_dir_rel_prefix(from_dir, to_dir)}{_quote_seg(to_name)}"
