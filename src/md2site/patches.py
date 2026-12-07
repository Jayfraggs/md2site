"""High-confidence diagnostic patch proposals and safe ``md2site fix`` application."""

from __future__ import annotations

import difflib
import ipaddress
import os
import posixpath
import subprocess
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

from md2site.assets import write_if_changed
from md2site.config import Config
from md2site.diagnostics_catalog import MD2S001, MD2S002, MD2S005, MD2S006, MD2S018
from md2site.model import Diagnostic, Page, Site

PATCH_CONFIDENCE_THRESHOLD = 0.8
MAX_SUGGESTED_PATCHES = 500
FIXABLE_CODES: frozenset[str] = frozenset({MD2S001, MD2S002, MD2S005, MD2S006, MD2S018})

_NON_DOC_EXCLUDE_DIRS = frozenset({".git", "node_modules", ".venv", "__pycache__"})
_MD_EXTS = frozenset({".md", ".mdx", ".markdown"})


@dataclass(frozen=True, slots=True)
class PatchProposal:
    """Single high-confidence link-destination replacement proposal."""

    file: str
    line: int
    code: str
    old_dest: str
    new_dest: str
    diff: str


@dataclass(frozen=True)
class FixReport:
    """Outcome of running ``apply_patches``."""

    proposals: tuple[PatchProposal, ...]
    applied_files: tuple[Path, ...]
    unified_diff: str
    dirty_files: tuple[str, ...] = ()


def _split_href_suffix(href: str) -> tuple[str, str]:
    """Split ``href`` into ``(path_part, query_or_fragment_suffix)``."""
    q_idx = href.find("?")
    f_idx = href.find("#")
    cuts = [idx for idx in (q_idx, f_idx) if idx != -1]
    if not cuts:
        return href, ""
    cut = min(cuts)
    return href[:cut], href[cut:]


def _fenced_line_numbers(lines_no_nl: list[str]) -> set[int]:
    """Return 1-based line numbers occurring inside CommonMark fenced code blocks."""
    fenced: set[int] = set()
    fence_char: str | None = None
    fence_len = 0
    for idx, line in enumerate(lines_no_nl, start=1):
        stripped = line.lstrip(" ")
        indent = len(line) - len(stripped)
        if fence_char is None:
            if indent <= 3 and stripped.startswith(("```", "~~~")):
                ch = stripped[0]
                run = 0
                while run < len(stripped) and stripped[run] == ch:
                    run += 1
                if ch == "`" and "`" in stripped[run:]:
                    continue
                fence_char = ch
                fence_len = run
                fenced.add(idx)
        else:
            fenced.add(idx)
            if indent <= 3 and stripped.startswith(fence_char):
                run = 0
                while run < len(stripped) and stripped[run] == fence_char:
                    run += 1
                if run >= fence_len and stripped[run:].strip() == "":
                    fence_char = None
                    fence_len = 0
    return fenced


def _in_inline_code(line: str, pos: int) -> bool:
    """Return True if byte index ``pos`` sits inside a single-line backtick code span."""
    i = 0
    in_code = False
    open_ticks = 0
    n = len(line)
    while i < pos and i < n:
        if line[i] == "\\":
            i += 2
            continue
        if line[i] == "`":
            run = 0
            while i + run < n and line[i + run] == "`":
                run += 1
            if not in_code:
                in_code = True
                open_ticks = run
            elif run == open_ticks:
                in_code = False
                open_ticks = 0
            i += run
            continue
        i += 1
    return in_code


def _find_destination_span(line_text: str, raw_dest: str) -> tuple[int, int] | None:
    """Locate ``raw_dest`` on ``line_text`` only if unique and inside a link destination."""
    if not raw_dest or line_text.count(raw_dest) != 1:
        return None
    pos = line_text.find(raw_dest)
    end = pos + len(raw_dest)
    if _in_inline_code(line_text, pos):
        return None

    before = line_text[:pos]
    after = line_text[end:]

    # 1. Inline Markdown link/image destination: [...](raw_dest) or [...](<raw_dest> "t")
    if before.endswith(("](", "](<")) or (
        "](" in before
        and ")" not in before.rsplit("](", 1)[1]
        and after.lstrip().startswith((")", ">", '"', "'"))
    ):
        return pos, end

    # 2. Markdown reference link definition: [label]: raw_dest
    if before.lstrip().startswith("[") and "]:" in before:
        after_colon = before.split("]:", 1)[1]
        if after_colon.strip() in ("", "<"):
            return pos, end

    # 3. HTML href="..." / src="..." attribute
    lower_before = before.lower()
    for attr in ('href="', "href='", 'src="', "src='"):
        if lower_before.endswith(attr) and after.startswith(attr[-1]):
            return pos, end

    return None


def _rel_candidate(target_rel_posix: str, source_dir: str, template_path: str) -> str:
    """Format ``target_rel_posix`` to match ``template_path``'s relative/root/dot-slash style."""
    if template_path.startswith("/"):
        return "/" + target_rel_posix
    rel = posixpath.relpath(target_rel_posix, start=source_dir)
    if template_path.startswith("./") and not rel.startswith(("./", "../")):
        return f"./{rel}"
    return rel


def _unique_best_candidate(
    query: str,
    candidates: Sequence[str],
    *,
    threshold: float = PATCH_CONFIDENCE_THRESHOLD,
) -> str | None:
    """Return unique nearest candidate scoring >= ``threshold``, else None."""
    if not query or not candidates:
        return None

    q_len = len(query)
    min_len = int((threshold * q_len) / (2.0 - threshold))
    max_len = int(((2.0 - threshold) * q_len) / threshold) + 1
    filtered = [c for c in candidates if min_len <= len(c) <= max_len]
    if not filtered:
        return None

    matcher = difflib.SequenceMatcher(None, "", query)
    scored: list[tuple[float, str]] = []
    for cand in filtered:
        if cand == query:
            continue
        matcher.set_seq1(cand)
        if matcher.real_quick_ratio() >= threshold and matcher.quick_ratio() >= threshold:
            score = matcher.ratio()
            if score >= threshold:
                scored.append((score, cand))

    if not scored:
        return None
    scored.sort(key=lambda item: (-item[0], item[1]))
    best_score, best_cand = scored[0]
    if len(scored) > 1 and scored[1][0] == best_score:
        return None
    return best_cand


def _collect_docs_asset_rels(config: Config) -> list[str]:
    """Deterministically collect non-Markdown relative POSIX paths under ``docs_dir``."""
    docs_dir = config.docs_dir.resolve()
    out_dir = config.output_dir.resolve()
    assets: list[str] = []
    if not docs_dir.is_dir():
        return assets

    for root_str, dirnames, filenames in os.walk(docs_dir, followlinks=False):
        dirnames[:] = sorted(
            d
            for d in dirnames
            if not d.startswith(".")
            and d not in _NON_DOC_EXCLUDE_DIRS
            and (Path(root_str) / d).resolve() != out_dir
        )
        root_path = Path(root_str)
        for fname in sorted(filenames):
            if os.path.splitext(fname)[1].lower() in _MD_EXTS:
                continue
            full = root_path / fname
            try:
                res = full.resolve()
            except OSError:
                continue
            if docs_dir not in res.parents and res != docs_dir:
                continue
            rel = PurePosixPath(os.path.relpath(full, docs_dir).replace(os.sep, "/")).as_posix()
            assets.append(rel)
    return sorted(assets)


def _resolve_patch_dest(
    diag: Diagnostic,
    site: Site,
    page_by_rel: dict[str, Page],
    asset_rels_cache: list[str] | None,
) -> tuple[str, str, list[str] | None] | None:
    """Compute ``(old_dest, new_dest, updated_asset_cache)`` if high-confidence & unique."""
    if (
        diag.code not in FIXABLE_CODES
        or diag.line is None
        or not diag.target
        or not diag.suggestion
    ):
        return None

    page = page_by_rel.get(diag.file)
    if page is None:
        return None

    docs_dir = site.config.docs_dir.resolve()
    try:
        src_res = page.src.resolve()
    except OSError:
        return None
    if docs_dir not in src_res.parents and src_res != docs_dir:
        return None

    source_dir = "." if page.rel.parent == PurePosixPath(".") else page.rel.parent.as_posix()

    if diag.code == MD2S006:
        old_path, tail = _split_href_suffix(diag.target)
        if not old_path:
            return None
        new_path = _rel_candidate(diag.suggestion, source_dir, old_path)
        new_dest = f"{new_path}{tail}"
        if new_dest == diag.target:
            return None
        if old_path.lower() != new_path.lower():
            score = difflib.SequenceMatcher(None, old_path, new_path).ratio()
            if score < PATCH_CONFIDENCE_THRESHOLD:
                return None
        return diag.target, new_dest, asset_rels_cache

    if diag.code == MD2S005:
        page_part, _, old_frag = diag.target.partition("#")
        if not old_frag:
            return None
        target_page = page if not page_part else page_by_rel.get(page_part)
        if target_page is None:
            return None
        heading_ids = sorted({h.id for h in target_page.headings})
        best_id = _unique_best_candidate(unquote(old_frag), heading_ids)
        if best_id is None:
            return None
        old_dest = f"#{old_frag}"
        new_dest = f"#{best_id}"
        if old_dest == new_dest:
            return None
        return old_dest, new_dest, asset_rels_cache

    if diag.code == MD2S001:
        old_path, tail = _split_href_suffix(diag.target)
        if not old_path:
            return None
        cands: list[str] = []
        strip_ext = (
            site.config.link_style == "auto"
            and not old_path.endswith("/")
            and Path(old_path).suffix == ""
        )
        for p in site.pages:
            cand = _rel_candidate(p.rel.as_posix(), source_dir, old_path)
            if strip_ext:
                for ext in (".md", ".mdx", ".markdown"):
                    if cand.endswith(ext):
                        cand = cand[: -len(ext)]
                        break
            cands.append(cand)
        best_path = _unique_best_candidate(old_path, cands)
        if best_path is None:
            return None
        new_dest = f"{best_path}{tail}"
        if new_dest == diag.target:
            return None
        return diag.target, new_dest, asset_rels_cache

    if diag.code == MD2S002:
        old_path, tail = _split_href_suffix(diag.target)
        if not old_path:
            return None
        if asset_rels_cache is None:
            asset_rels_cache = _collect_docs_asset_rels(site.config)
        if not asset_rels_cache:
            return None
        cands = [_rel_candidate(rel, source_dir, old_path) for rel in asset_rels_cache]
        best_path = _unique_best_candidate(old_path, cands)
        if best_path is None:
            return None
        new_dest = f"{best_path}{tail}"
        if new_dest == diag.target:
            return None
        return diag.target, new_dest, asset_rels_cache

    if diag.code == MD2S018:
        if "moved permanently" not in diag.message:
            return None
        if not _is_safe_redirect_patch(diag.target, diag.suggestion):
            return None
        _, frag_sep, orig_frag = diag.target.partition("#")
        new_dest = diag.suggestion
        if frag_sep and orig_frag and "#" not in new_dest:
            new_dest = f"{new_dest}#{orig_frag}"
        if new_dest == diag.target:
            return None
        return diag.target, new_dest, asset_rels_cache

    return None


_TWO_PART_SLDS = frozenset({"co", "com", "org", "net", "edu", "gov", "ac", "ne", "or", "go", "me"})
_MULTI_TENANT_SUFFIXES = frozenset(
    {
        "github.io",
        "gitlab.io",
        "readthedocs.io",
        "readthedocs.org",
        "netlify.app",
        "vercel.app",
        "pages.dev",
        "herokuapp.com",
        "blogspot.com",
        "wordpress.com",
        "s3.amazonaws.com",
    }
)


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def _registrable_domain(host: str) -> str | None:
    """Best-effort eTLD+1 in stdlib for DNS names; returns None for IPs/single-label hosts."""
    if not host or _is_ip_literal(host):
        return None
    labels = [lbl for lbl in host.split(".") if lbl]
    if len(labels) < 2:
        return None
    if len(labels) >= 3 and ".".join(labels[-2:]) in _MULTI_TENANT_SUFFIXES:
        return ".".join(labels[-3:])
    if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in _TWO_PART_SLDS:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def _is_safe_redirect_patch(old_url: str, new_url: str) -> bool:
    """Return True only for same registrable domain or http->https upgrade of same host/path."""
    try:
        old = urlsplit(old_url.strip())
        new = urlsplit(new_url.strip())
        old_port = old.port
        new_port = new.port
    except ValueError:
        return False
    old_scheme = old.scheme.lower()
    new_scheme = new.scheme.lower()
    if old_scheme not in ("http", "https") or new_scheme not in ("http", "https"):
        return False
    if old_scheme == "https" and new_scheme == "http":
        return False
    old_host = (old.hostname or "").lower().rstrip(".")
    new_host = (new.hostname or "").lower().rstrip(".")
    if not old_host or not new_host:
        return False

    old_path = old.path or "/"
    new_path = new.path or "/"
    if (
        old_scheme == "http"
        and new_scheme == "https"
        and old_host == new_host
        and old_path == new_path
        and old.query == new.query
    ):
        return True

    old_eff_port = old_port or (443 if old_scheme == "https" else 80)
    new_eff_port = new_port or (443 if new_scheme == "https" else 80)
    ports_compatible = old_eff_port == new_eff_port or (
        old_scheme == "http"
        and new_scheme == "https"
        and old_eff_port == 80
        and new_eff_port == 443
    )
    if not ports_compatible:
        return False

    if old_host == new_host:
        return True

    reg_old = _registrable_domain(old_host)
    reg_new = _registrable_domain(new_host)
    return reg_old is not None and reg_old == reg_new


def _make_single_line_diff(
    rel_file: str,
    orig_lines: list[str],
    line_num: int,
    new_line_no_nl: str,
) -> str:
    patched = list(orig_lines)
    patched[line_num - 1] = new_line_no_nl
    diff_lines = difflib.unified_diff(
        orig_lines,
        patched,
        fromfile=f"a/{rel_file}",
        tofile=f"b/{rel_file}",
        lineterm="",
    )
    return "\n".join(diff_lines) + "\n"


def generate_patches(
    site: Site,
    diagnostics: Sequence[Diagnostic] | None = None,
    *,
    max_patches: int = MAX_SUGGESTED_PATCHES,
) -> list[PatchProposal]:
    """Generate deterministic high-confidence link patches capped at ``max_patches``."""
    items = site.diagnostics if diagnostics is None else diagnostics
    page_by_rel = {p.rel.as_posix(): p for p in site.pages}
    asset_cache: list[str] | None = None
    file_lines_cache: dict[str, tuple[list[str], set[int]]] = {}
    seen_file_line: set[tuple[str, int]] = set()
    proposals: list[PatchProposal] = []

    for diag in items:
        if len(proposals) >= max_patches:
            break
        if diag.suppressed or diag.code not in FIXABLE_CODES or diag.line is None:
            continue
        key = (diag.file, diag.line)
        if key in seen_file_line:
            continue

        resolved = _resolve_patch_dest(diag, site, page_by_rel, asset_cache)
        if resolved is None:
            continue
        old_dest, new_dest, asset_cache = resolved

        page = page_by_rel[diag.file]
        if diag.file not in file_lines_cache:
            try:
                raw_text = page.src.read_bytes().decode("utf-8-sig")
            except (OSError, UnicodeDecodeError):
                file_lines_cache[diag.file] = ([], set())
                continue
            lines_no_nl = raw_text.splitlines()
            file_lines_cache[diag.file] = (lines_no_nl, _fenced_line_numbers(lines_no_nl))

        lines_no_nl, fenced_lines = file_lines_cache[diag.file]
        if diag.line < 1 or diag.line > len(lines_no_nl) or diag.line in fenced_lines:
            continue

        orig_line = lines_no_nl[diag.line - 1]
        span = _find_destination_span(orig_line, old_dest)
        if span is None:
            continue

        start, end = span
        new_line = orig_line[:start] + new_dest + orig_line[end:]
        diff_text = _make_single_line_diff(diag.file, lines_no_nl, diag.line, new_line)
        seen_file_line.add(key)
        proposals.append(
            PatchProposal(
                file=diag.file,
                line=diag.line,
                code=diag.code,
                old_dest=old_dest,
                new_dest=new_dest,
                diff=diff_text,
            )
        )

    return proposals


def format_unified_diffs(config: Config, proposals: Sequence[PatchProposal]) -> str:
    """Format grouped per-file unified diffs cleanly applicable by ``git apply``."""
    if not proposals:
        return ""
    by_file: dict[str, list[PatchProposal]] = defaultdict(list)
    for prop in proposals:
        by_file[prop.file].append(prop)

    chunks: list[str] = []
    docs_dir = config.docs_dir.resolve()
    for rel_file in sorted(by_file):
        target_path = (docs_dir / rel_file).resolve()
        if docs_dir not in target_path.parents and target_path != docs_dir:
            continue
        try:
            raw_text = target_path.read_bytes().decode("utf-8-sig")
        except (OSError, UnicodeDecodeError):
            continue
        orig_lines = raw_text.splitlines()
        patched_lines = list(orig_lines)
        for prop in by_file[rel_file]:
            idx = prop.line - 1
            if 0 <= idx < len(patched_lines):
                line_val = patched_lines[idx]
                span = _find_destination_span(line_val, prop.old_dest)
                if span is not None:
                    start, end = span
                    patched_lines[idx] = line_val[:start] + prop.new_dest + line_val[end:]
        if patched_lines != orig_lines:
            diff_str = "\n".join(
                difflib.unified_diff(
                    orig_lines,
                    patched_lines,
                    fromfile=f"a/{rel_file}",
                    tofile=f"b/{rel_file}",
                    lineterm="",
                )
            )
            chunks.append(diff_str + "\n")
    return "".join(chunks)


def _check_dirty_git_files(repo_root: Path, paths: Sequence[Path]) -> list[str]:
    """Return paths having uncommitted git changes relative to ``repo_root``."""
    if not (repo_root / ".git").exists() or not paths:
        return []
    rel_args: list[str] = []
    resolved_root = repo_root.resolve()
    for path in paths:
        try:
            rel_args.append(path.resolve().relative_to(resolved_root).as_posix())
        except ValueError:
            rel_args.append(str(path))
    try:
        proc = subprocess.run(
            ["git", "status", "--porcelain", "--", *rel_args],
            cwd=resolved_root,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return []
    if proc.returncode != 0:
        return []
    dirty: list[str] = []
    for raw_line in proc.stdout.splitlines():
        if len(raw_line) >= 4:
            dirty.append(raw_line[3:].strip())
    return dirty


def apply_patches(
    config: Config,
    proposals: Sequence[PatchProposal],
    *,
    force: bool = False,
) -> FixReport:
    """Apply ``proposals`` atomically inside ``docs_dir``, preserving BOM and CRLF/LF."""
    unified = format_unified_diffs(config, proposals)
    if not proposals:
        return FixReport(proposals=(), applied_files=(), unified_diff="")

    by_file: dict[str, list[PatchProposal]] = defaultdict(list)
    for prop in proposals:
        by_file[prop.file].append(prop)

    docs_dir = config.docs_dir.resolve()
    target_paths: list[Path] = []
    for rel_file in sorted(by_file):
        cand = (docs_dir / rel_file).resolve()
        if docs_dir not in cand.parents and cand != docs_dir:
            continue
        target_paths.append(cand)

    if not force:
        dirty = _check_dirty_git_files(config.repo_root, target_paths)
        if dirty:
            return FixReport(
                proposals=tuple(proposals),
                applied_files=(),
                unified_diff=unified,
                dirty_files=tuple(sorted(dirty)),
            )

    for target_path in target_paths:
        if target_path.exists() and not os.access(target_path, os.W_OK):
            raise PermissionError(f"Target file is read-only: {target_path}")

    applied: list[Path] = []
    for rel_file in sorted(by_file):
        target_path = (docs_dir / rel_file).resolve()
        if docs_dir not in target_path.parents and target_path != docs_dir:
            continue
        raw_bytes = target_path.read_bytes()
        has_bom = raw_bytes.startswith(b"\xef\xbb\xbf")
        body_bytes = raw_bytes[3:] if has_bom else raw_bytes
        text = body_bytes.decode("utf-8")
        lines_keep = text.splitlines(keepends=True)

        changed = False
        for prop in by_file[rel_file]:
            idx = prop.line - 1
            if not (0 <= idx < len(lines_keep)):
                continue
            raw_line = lines_keep[idx]
            nl = ""
            if raw_line.endswith("\r\n"):
                nl = "\r\n"
                core = raw_line[:-2]
            elif raw_line.endswith(("\n", "\r")):
                nl = raw_line[-1]
                core = raw_line[:-1]
            else:
                core = raw_line

            span = _find_destination_span(core, prop.old_dest)
            if span is None:
                continue
            start, end = span
            updated_core = core[:start] + prop.new_dest + core[end:]
            if updated_core != core:
                lines_keep[idx] = updated_core + nl
                changed = True

        if changed:
            out_bytes = "".join(lines_keep).encode("utf-8")
            if has_bom:
                out_bytes = b"\xef\xbb\xbf" + out_bytes
            if write_if_changed(target_path, out_bytes):
                applied.append(target_path)

    return FixReport(
        proposals=tuple(proposals),
        applied_files=tuple(applied),
        unified_diff=unified,
    )
