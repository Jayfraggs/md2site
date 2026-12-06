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
    by_dir: dict[PurePosixPath, list[PurePosixPath]] = defaultdict(list)
    for rel in sorted(rels, key=lambda p: p.as_posix()):
        by_dir[rel.parent].append(rel)

    mapping: dict[PurePosixPath, PurePosixPath] = {}
    diagnostics: list[Diagnostic] = []
    seen_out: dict[PurePosixPath, PurePosixPath] = {}
    seen_nfc: dict[str, PurePosixPath] = {}

    for directory in sorted(by_dir, key=lambda p: p.as_posix()):
        files = by_dir[directory]
        index_files = [p for p in files if p.stem == "index"]
        readme_files = [p for p in files if p.stem == "README"]
        has_index = len(index_files) > 0

        for rel in files:
            if has_index and rel in readme_files:
                candidate = rel.with_name("README.html")
                diagnostics.append(
                    Diagnostic(
                        level="warning",
                        code=MD2S008,
                        file=rel.as_posix(),
                        line=None,
                        message=(
                            f"Folder already has {index_files[0].name}; "
                            f"emitting {rel.name} as {candidate.as_posix()}"
                        ),
                        target=index_files[0].as_posix(),
                        suggestion=candidate.as_posix(),
                    )
                )
            else:
                candidate = out_rel_for(rel)

            if candidate in seen_out:
                first = seen_out[candidate]
                diagnostics.append(
                    Diagnostic(
                        level="warning",
                        code=MD2S008,
                        file=rel.as_posix(),
                        line=None,
                        message=(
                            f"Output path collision at {candidate.as_posix()} "
                            f"(already claimed by {first.as_posix()})"
                        ),
                        target=first.as_posix(),
                    )
                )
            else:
                seen_out[candidate] = rel
                nfc_key = unicodedata.normalize("NFC", candidate.as_posix())
                if nfc_key in seen_nfc:
                    first = seen_nfc[nfc_key]
                    diagnostics.append(
                        Diagnostic(
                            level="warning",
                            code=MD2S008,
                            file=rel.as_posix(),
                            line=None,
                            message=(
                                f"Output path Unicode NFC/NFD collision at {candidate.as_posix()} "
                                f"(conflicts with {first.as_posix()})"
                            ),
                            target=first.as_posix(),
                        )
                    )
                else:
                    seen_nfc[nfc_key] = rel
            mapping[rel] = candidate

    return mapping, diagnostics


def root_prefix(out_rel: PurePosixPath) -> str:
    """Return the relative prefix from an output HTML file back to site root."""
    depth = len(out_rel.parts) - 1
    if depth <= 0:
        return "./"
    return "../" * depth


def quote_posix_path(path: PurePosixPath | str) -> str:
    """Percent-encode each segment of a POSIX path while preserving ``/``."""
    pure = PurePosixPath(path)
    return "/".join(_quote_seg(part) for part in pure.parts)


def rel_url(from_out: PurePosixPath, to_out: PurePosixPath) -> str:
    """Compute a relative, percent-encoded URL from one output file to another."""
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
