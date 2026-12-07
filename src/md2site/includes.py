"""Build-time Markdown and code-snippet include expansion (``O(N)`` linear scanner).

Supports mdBook ``{{#include}}``, ``{{#rustdoc_include}}``, ``{{#playground}}``,
and PyMdown Snippets ``--8<--`` directives before Markdown parsing so both fenced
code blocks and prose includes work deterministically.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath

from md2site.config import Config
from md2site.diagnostics import MD2S016, MD2S017
from md2site.model import Diagnostic

MAX_DIRECTIVES_PER_PAGE = 10_000
MAX_DIRECTIVE_LEN = 4_096
DEFAULT_MAX_PAGE_BYTES = 5_000_000


@dataclass(frozen=True, slots=True)
class _RangeSpec:
    kind: str  # "lines" | "anchor"
    start: int = 1
    end: int | None = None
    anchor: str = ""


@dataclass(frozen=True, slots=True)
class _ExpandedLine:
    text: str
    root_line: int  # 1-based line inside main page body
    via: tuple[str, int] | None  # (relative_included_path, 1-based line in included file)


@dataclass(frozen=True)
class LineOriginMap:
    """Maps expanded body line numbers back to main-page line + ``(via path:line)``."""

    body_line_offset: int
    origins: tuple[tuple[int, tuple[str, int] | None], ...]

    def remap(self, diag: Diagnostic) -> Diagnostic:
        """Remap a body diagnostic's line and append ``(via path:line)`` when included."""
        if diag.line is None or not self.origins:
            return diag
        rel_line = diag.line - self.body_line_offset
        if 1 <= rel_line <= len(self.origins):
            root_rel_line, via = self.origins[rel_line - 1]
        elif rel_line > len(self.origins):
            root_rel_line, via = self.origins[-1]
        else:
            return diag

        new_line = root_rel_line + self.body_line_offset
        msg = diag.message
        if via is not None:
            via_str = f"(via {via[0]}:{via[1]})"
            if via_str not in msg:
                msg = f"{msg} {via_str}"
        if new_line == diag.line and msg == diag.message:
            return diag
        return replace(diag, line=new_line, message=msg)


@dataclass
class IncludeStats:
    """Aggregate include expansion metrics for a single page."""

    directives_expanded: int = 0
    hidden_lines: int = 0
    total_included_bytes: int = 0


@dataclass(frozen=True)
class IncludeExpandResult:
    """Result of expanding all include directives for a single page body."""

    text: str
    line_map: LineOriginMap
    diagnostics: tuple[Diagnostic, ...]
    dependencies: tuple[Path, ...]
    stats: IncludeStats


class IncludeCache:
    """Per-build normalized file text cache so repeated includes read disk once."""

    def __init__(self) -> None:
        self._files: dict[Path, str] = {}
        self._sizes: dict[Path, int] = {}

    def stat_size(self, resolved: Path) -> int:
        cached = self._sizes.get(resolved)
        if cached is not None:
            return cached
        sz = resolved.stat().st_size
        self._sizes[resolved] = sz
        return sz

    def read_normalized(self, resolved: Path) -> str:
        cached = self._files.get(resolved)
        if cached is not None:
            return cached
        raw = resolved.read_bytes().decode("utf-8-sig", errors="replace")
        norm = raw.replace("\r\n", "\n").replace("\r", "\n")
        self._files[resolved] = norm
        self._sizes.setdefault(resolved, len(norm.encode("utf-8")))
        return norm


def _split_lines_preserving_empty(text: str) -> tuple[list[str], bool]:
    if not text:
        return [], False
    had_trailing_nl = text.endswith("\n")
    body = text[:-1] if had_trailing_nl else text
    return (body.split("\n") if body else [""]), had_trailing_nl


def _fence_marker(line: str) -> tuple[str, int, str] | None:
    stripped = line.lstrip(" ")
    if len(line) - len(stripped) > 3:
        return None
    if not stripped or stripped[0] not in ("`", "~"):
        return None
    ch = stripped[0]
    cnt = 0
    n = len(stripped)
    while cnt < n and stripped[cnt] == ch:
        cnt += 1
    if cnt < 3:
        return None
    rest = stripped[cnt:]
    if ch == "`" and "`" in rest:
        return None
    return ch, cnt, rest


def _inline_backtick_ranges(line: str) -> list[tuple[int, int]]:
    """Return ``(start, end_exclusive)`` intervals of inline backtick code spans."""
    if "`" not in line:
        return []
    ranges: list[tuple[int, int]] = []
    i = 0
    n = len(line)
    while i < n:
        if line[i] != "`":
            nxt = line.find("`", i)
            if nxt == -1:
                break
            i = nxt
            continue
        run = 1
        while i + run < n and line[i + run] == "`":
            run += 1
        tick = "`" * run
        close = line.find(tick, i + run)
        if close == -1:
            i += run
            continue
        ranges.append((i, close + run))
        i = close + run
    return ranges


def _in_ranges(idx: int, ranges: list[tuple[int, int]]) -> bool:
    for a, b in ranges:
        if a <= idx < b:
            return True
        if idx < a:
            break
    return False


def _rel_display(path: Path, docs_dir: Path, repo_root: Path) -> str:
    """Return deterministic POSIX display path inside repo_root/docs_dir."""
    res = path.resolve()
    for base in (docs_dir.resolve(), repo_root.resolve()):
        try:
            return res.relative_to(base).as_posix()
        except ValueError:
            continue
    return res.name


def _is_within(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def _strip_matching_quotes(s: str) -> str:
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'"):
        return s[1:-1].strip()
    return s


def _split_target_and_spec(
    raw_arg: str, directive_kind: str
) -> tuple[str, _RangeSpec | None, str | None]:
    """Parse ``path[:range|anchor]`` returning ``(path_str, range_spec, error_msg)``."""
    arg = raw_arg.strip()
    if not arg:
        return "", None, "Empty include target"

    if arg[0] in ('"', "'"):
        q = arg[0]
        end_q = arg.find(q, 1)
        arg = arg[1:end_q].strip() if end_q != -1 else arg.strip()
    elif directive_kind == "playground":
        arg = arg.split(None, 1)[0].strip()

    arg = _strip_matching_quotes(arg)
    if not arg:
        return "", None, "Empty include target"

    slash_idx = max(arg.rfind("/"), arg.rfind("\\"))
    tail = arg[slash_idx + 1 :]
    if ":" not in tail:
        return arg, None, None

    parts = tail.split(":")
    prefix = arg[: slash_idx + 1]
    fname = parts[0]
    if not fname:
        return "", None, f"Empty include file name in {arg!r}"
    file_part = prefix + fname

    if len(parts) == 2:
        spec_str = parts[1].strip()
        if not spec_str:
            return file_part, None, None
        if spec_str.isdigit():
            ln = int(spec_str)
            if ln < 1:
                return file_part, None, f"Invalid 1-based line number {ln} in {arg!r}"
            return file_part, _RangeSpec(kind="lines", start=ln, end=ln), None
        if spec_str.startswith("-") and spec_str[1:].isdigit():
            return file_part, None, f"Invalid negative line number in {arg!r}"
        return file_part, _RangeSpec(kind="anchor", anchor=spec_str), None

    if len(parts) == 3:
        s1 = parts[1].strip()
        s2 = parts[2].strip()
        if (s1 == "" or s1.isdigit()) and (s2 == "" or s2.isdigit()):
            start = int(s1) if s1 else 1
            end = int(s2) if s2 else None
            if start < 1:
                return file_part, None, f"Invalid start line {start} in {arg!r}"
            if end is not None and end < start:
                return file_part, None, f"Invalid line range {start}:{end} in {arg!r}"
            return file_part, _RangeSpec(kind="lines", start=start, end=end), None
        return file_part, None, f"Malformed include range specification in {arg!r}"

    return file_part, None, f"Too many ':' segments in include target {arg!r}"


def _find_anchor_marker(line: str) -> tuple[str, str] | None:
    """Detect ``ANCHOR: name`` or ``ANCHOR_END: name`` in a line without backtracking regex."""
    for token, kind in (("ANCHOR_END:", "end"), ("ANCHOR:", "start")):
        idx = 0
        while True:
            pos = line.find(token, idx)
            if pos == -1:
                break
            if pos > 0 and (line[pos - 1].isalnum() or line[pos - 1] == "_"):
                idx = pos + len(token)
                continue
            rest = line[pos + len(token) :].lstrip(" \t")
            end = 0
            rlen = len(rest)
            while end < rlen and (rest[end].isalnum() or rest[end] in ("_", "-")):
                end += 1
            if end > 0:
                return kind, rest[:end]
            idx = pos + len(token)
    return None


def _slice_content(
    content: str,
    spec: _RangeSpec | None,
    *,
    is_rustdoc: bool,
    display_rel: str,
    stats: IncludeStats,
) -> tuple[list[tuple[int, str]], str | None]:
    """Extract selected ``(1-based line, text)`` pairs and apply rustdoc hidden filtering."""
    raw_lines, _ = _split_lines_preserving_empty(content)

    if spec is None:
        selected = [(i, ln) for i, ln in enumerate(raw_lines, start=1)]
    elif spec.kind == "lines":
        total = len(raw_lines)
        if total == 0:
            return [], f"Cannot slice line range from empty file {display_rel}"
        if spec.start > total:
            return [], (f"Start line {spec.start} exceeds length ({total} lines) of {display_rel}")
        stop = min(spec.end, total) if spec.end is not None else total
        selected = [(i, raw_lines[i - 1]) for i in range(spec.start, stop + 1)]
    else:
        target = spec.anchor
        in_block = False
        found = False
        selected = []
        for idx, ln in enumerate(raw_lines, start=1):
            marker = _find_anchor_marker(ln)
            if marker is not None:
                mkind, mname = marker
                if mname == target:
                    if mkind == "start":
                        in_block = True
                        found = True
                    elif mkind == "end":
                        in_block = False
                continue
            if in_block:
                selected.append((idx, ln))
        if not found:
            return [], f"Anchor '{target}' not found in {display_rel}"
        if in_block:
            return [], f"Missing 'ANCHOR_END: {target}' in {display_rel}"

    if not is_rustdoc:
        return selected, None

    filtered: list[tuple[int, str]] = []
    for lineno, ln in selected:
        s = ln.lstrip(" \t")
        if s == "#" or s.startswith("# ") or s.startswith("#\t"):
            stats.hidden_lines += 1
            continue
        filtered.append((lineno, ln))
    return filtered, None


def _resolve_include_path(
    target_path: str,
    *,
    current_src: Path,
    config: Config,
) -> tuple[Path | None, Path | None, bool]:
    """Resolve ``target_path`` across ``config.includes.roots``.

    Returns ``(resolved_existing_file, attempted_confined_path, escaped_root)``.
    """
    posix_target = target_path.replace("\\", "/").strip()
    if not posix_target or "\x00" in posix_target:
        return None, None, False
    # Reject OS absolute paths on POSIX or drive letters outside root
    pure = PurePosixPath(posix_target)
    if posix_target.startswith("/") or (
        len(posix_target) >= 2 and posix_target[0].isalpha() and posix_target[1] == ":"
    ):
        return None, None, True

    docs_res = config.docs_dir.resolve()
    repo_res = config.repo_root.resolve()
    allow_repo_boundary = "repo" in config.includes.roots

    def _allowed(cand: Path, root_kind: str) -> bool:
        if root_kind == "repo":
            return _is_within(cand, repo_res)
        if allow_repo_boundary:
            return _is_within(cand, repo_res) or _is_within(cand, docs_res)
        return _is_within(cand, docs_res)

    saw_escape = False
    first_confined: Path | None = None

    for root_kind in config.includes.roots:
        if root_kind == "file":
            base = current_src.parent.resolve()
        elif root_kind == "docs":
            base = docs_res
        elif root_kind == "repo":
            base = repo_res
        else:
            continue

        try:
            candidate = (base / PurePosixPath(*pure.parts)).resolve()
        except OSError:
            continue

        if not _allowed(candidate, root_kind):
            saw_escape = True
            continue

        if first_confined is None:
            first_confined = candidate

        if candidate.is_file():
            return candidate, candidate, False

    return None, first_confined, saw_escape


def _parse_snippets_directive(line: str) -> str | None:
    """Match standalone ``--8<-- "path[:range]"`` or ``--8<-- path[:range]``."""
    s = line.strip()
    if not s.startswith("--8<--"):
        return None
    rest = s[6:].strip()
    if not rest:
        return None
    if rest[0] in ('"', "'"):
        q = rest[0]
        end_q = rest.find(q, 1)
        if end_q != -1 and not rest[end_q + 1 :].strip():
            return rest[1:end_q].strip()
        return None
    if any(ch.isspace() for ch in rest):
        return None
    return rest


def expand_includes(
    text: str,
    *,
    source_path: Path,
    page_rel: str,
    config: Config,
    body_line_offset: int = 0,
    cache: IncludeCache | None = None,
    max_page_bytes: int | None = None,
) -> IncludeExpandResult:
    """Expand include directives in ``text`` and build a deterministic ``LineOriginMap``."""
    raw_lines, had_trailing_nl = _split_lines_preserving_empty(text)

    if not config.includes.enabled or ("{{" not in text and "--8<--" not in text):
        identity = tuple((i, None) for i in range(1, len(raw_lines) + 1))
        return IncludeExpandResult(
            text=text,
            line_map=LineOriginMap(body_line_offset=body_line_offset, origins=identity),
            diagnostics=(),
            dependencies=(),
            stats=IncludeStats(),
        )

    inc_cache = cache if cache is not None else IncludeCache()
    page_byte_cap = (
        max_page_bytes
        if max_page_bytes is not None
        else (config.includes.max_bytes * 5 if config.includes.max_bytes > 0 else 0)
    )
    max_file_bytes = config.includes.max_bytes
    max_depth = config.includes.max_depth
    stats = IncludeStats()
    diags: list[Diagnostic] = []
    deps: set[Path] = set()
    docs_res = config.docs_dir.resolve()
    repo_res = config.repo_root.resolve()
    cap_warned = False

    def _emit_diag(
        *,
        level: str,
        code: str,
        root_line: int,
        message: str,
        target: str | None,
        via_ctx: tuple[str, int] | None,
    ) -> None:
        full_msg = f"{message} (via {via_ctx[0]}:{via_ctx[1]})" if via_ctx else message
        diags.append(
            Diagnostic(
                level=level,
                code=code,
                file=page_rel,
                line=root_line + body_line_offset,
                message=full_msg,
                target=target,
            )
        )

    def _expand_file(
        file_lines: list[str],
        *,
        current_src: Path,
        depth: int,
        stack: tuple[Path, ...],
        stack_labels: tuple[str, ...],
        root_line_override: int | None,
        via_label: str | None,
        orig_line_numbers: list[int] | None = None,
    ) -> list[_ExpandedLine]:
        nonlocal cap_warned
        out: list[_ExpandedLine] = []
        in_fence = False
        fence_char = ""
        fence_len = 0

        for idx_ln, line in enumerate(file_lines):
            cur_lineno = orig_line_numbers[idx_ln] if orig_line_numbers is not None else idx_ln + 1
            eff_root_line = cur_lineno if root_line_override is None else root_line_override
            cur_via = (via_label, cur_lineno) if via_label is not None else None

            fm = _fence_marker(line)
            if fm is not None:
                ch, cnt, rest = fm
                if not in_fence:
                    in_fence = True
                    fence_char = ch
                    fence_len = cnt
                elif ch == fence_char and cnt >= fence_len and not rest.strip():
                    in_fence = False
                    fence_char = ""
                    fence_len = 0
                out.append(_ExpandedLine(line, eff_root_line, cur_via))
                continue

            if "{{" not in line and "--8<--" not in line:
                out.append(_ExpandedLine(line, eff_root_line, cur_via))
                continue

            bt_ranges = [] if in_fence else _inline_backtick_ranges(line)

            # Check standalone --8<-- "path[:range]"
            snip_arg = _parse_snippets_directive(line)
            if snip_arg is not None and not _in_ranges(line.find("--8<--"), bt_ranges):
                repl_lines = _resolve_and_expand_directive(
                    directive_kind="snippets",
                    raw_arg=snip_arg,
                    raw_directive=line.strip(),
                    current_src=current_src,
                    depth=depth,
                    stack=stack,
                    stack_labels=stack_labels,
                    eff_root_line=eff_root_line,
                    cur_via=cur_via,
                )
                indent_end = len(line) - len(line.lstrip(" \t"))
                if indent_end > 0 and repl_lines:
                    indent = line[:indent_end]
                    for rl in repl_lines:
                        out.append(
                            _ExpandedLine(
                                f"{indent}{rl.text}" if rl.text else "",
                                rl.root_line,
                                rl.via,
                            )
                        )
                else:
                    out.extend(repl_lines)
                continue

            if "{{#" not in line:
                out.append(_ExpandedLine(line, eff_root_line, cur_via))
                continue

            # Scan {{#...}} directives linearly across this single line
            pos = 0
            n_len = len(line)
            fragments: list[tuple[str, list[_ExpandedLine] | None]] = []
            modified = False
            while pos < n_len:
                d_start = line.find("{{#", pos)
                if d_start == -1:
                    if pos < n_len:
                        fragments.append((line[pos:], None))
                    break
                if (d_start > 0 and line[d_start - 1] == "\\") or _in_ranges(d_start, bt_ranges):
                    fragments.append((line[pos : d_start + 3], None))
                    pos = d_start + 3
                    continue
                d_end = line.find("}}", d_start + 3, min(n_len, d_start + MAX_DIRECTIVE_LEN))
                if d_end == -1:
                    fragments.append((line[pos:], None))
                    break

                inner = line[d_start + 3 : d_end].strip()
                parts = inner.split(None, 1)
                keyword = parts[0] if parts else ""
                arg = parts[1].strip() if len(parts) > 1 else ""
                raw_dir = line[d_start : d_end + 2]

                if keyword not in ("include", "rustdoc_include", "playground"):
                    if keyword.isidentifier():
                        _emit_diag(
                            level="info",
                            code=MD2S016,
                            root_line=eff_root_line,
                            message=(
                                f"Unsupported directive '{{{{#{keyword}}}}}' "
                                "rendered as literal text"
                            ),
                            target=raw_dir,
                            via_ctx=cur_via,
                        )
                    fragments.append((line[pos : d_end + 2], None))
                    pos = d_end + 2
                    continue

                if d_start > pos:
                    fragments.append((line[pos:d_start], None))
                modified = True
                repl = _resolve_and_expand_directive(
                    directive_kind=keyword,
                    raw_arg=arg,
                    raw_directive=raw_dir,
                    current_src=current_src,
                    depth=depth,
                    stack=stack,
                    stack_labels=stack_labels,
                    eff_root_line=eff_root_line,
                    cur_via=cur_via,
                )
                fragments.append(("", repl))
                pos = d_end + 2

            if not modified:
                out.append(_ExpandedLine(line, eff_root_line, cur_via))
                continue

            # Splice fragments into expanded line(s)
            if len(fragments) == 1 and fragments[0][1] is not None:
                out.extend(fragments[0][1])
                continue

            cur_buf = ""
            last_via = cur_via
            emitted_any = False
            for lit, repl in fragments:
                if repl is None:
                    cur_buf += lit
                elif not repl:
                    continue
                elif len(repl) == 1:
                    cur_buf += repl[0].text
                    last_via = repl[0].via
                else:
                    out.append(_ExpandedLine(cur_buf + repl[0].text, eff_root_line, repl[0].via))
                    emitted_any = True
                    for mid in repl[1:-1]:
                        out.append(mid)
                    cur_buf = repl[-1].text
                    last_via = repl[-1].via
            if cur_buf or not emitted_any:
                out.append(_ExpandedLine(cur_buf, eff_root_line, last_via))

        return out

    def _resolve_and_expand_directive(
        *,
        directive_kind: str,
        raw_arg: str,
        raw_directive: str,
        current_src: Path,
        depth: int,
        stack: tuple[Path, ...],
        stack_labels: tuple[str, ...],
        eff_root_line: int,
        cur_via: tuple[str, int] | None,
    ) -> list[_ExpandedLine]:
        nonlocal cap_warned
        if stats.directives_expanded >= MAX_DIRECTIVES_PER_PAGE:
            if not cap_warned:
                cap_warned = True
                _emit_diag(
                    level="warning",
                    code=MD2S017,
                    root_line=eff_root_line,
                    message=(
                        f"Include directive cap ({MAX_DIRECTIVES_PER_PAGE}) exceeded; "
                        "ignoring remaining includes on page"
                    ),
                    target=raw_arg or raw_directive,
                    via_ctx=cur_via,
                )
            return []

        stats.directives_expanded += 1

        if depth + 1 > max_depth:
            _emit_diag(
                level="warning",
                code=MD2S017,
                root_line=eff_root_line,
                message=f"Include depth limit ({max_depth}) exceeded for '{raw_arg}'",
                target=raw_arg,
                via_ctx=cur_via,
            )
            return []

        target_path, spec, parse_err = _split_target_and_spec(raw_arg, directive_kind)
        if parse_err is not None:
            _emit_diag(
                level="warning",
                code=MD2S017,
                root_line=eff_root_line,
                message=parse_err,
                target=raw_arg,
                via_ctx=cur_via,
            )
            return []

        resolved, confined_attempt, escaped = _resolve_include_path(
            target_path,
            current_src=current_src,
            config=config,
        )
        if confined_attempt is not None:
            deps.add(confined_attempt)

        if escaped and resolved is None:
            _emit_diag(
                level="warning",
                code=MD2S017,
                root_line=eff_root_line,
                message=f"Include target '{target_path}' escapes allowed roots",
                target=target_path,
                via_ctx=cur_via,
            )
            return []

        if resolved is None:
            _emit_diag(
                level="warning",
                code=MD2S017,
                root_line=eff_root_line,
                message=f"Include target '{target_path}' not found",
                target=target_path,
                via_ctx=cur_via,
            )
            return []

        target_rel = _rel_display(resolved, docs_res, repo_res)

        if resolved in stack:
            c_idx = stack.index(resolved)
            chain = " -> ".join([*stack_labels[c_idx:], target_rel])
            _emit_diag(
                level="warning",
                code=MD2S017,
                root_line=eff_root_line,
                message=f"Include cycle detected: {chain}",
                target=target_path,
                via_ctx=cur_via,
            )
            return []

        hard_stat_cap = max(max_file_bytes * 20, 20_000_000) if max_file_bytes > 0 else 0
        if hard_stat_cap > 0:
            try:
                disk_sz = inc_cache.stat_size(resolved)
            except OSError:
                _emit_diag(
                    level="warning",
                    code=MD2S017,
                    root_line=eff_root_line,
                    message=f"Unable to read include target '{target_path}'",
                    target=target_path,
                    via_ctx=cur_via,
                )
                return []
            if disk_sz > hard_stat_cap:
                _emit_diag(
                    level="warning",
                    code=MD2S017,
                    root_line=eff_root_line,
                    message=(
                        f"Include target '{target_rel}' ({disk_sz} bytes) exceeds "
                        f"byte limit ({max_file_bytes} bytes)"
                    ),
                    target=target_path,
                    via_ctx=cur_via,
                )
                return []

        try:
            content = inc_cache.read_normalized(resolved)
        except OSError:
            _emit_diag(
                level="warning",
                code=MD2S017,
                root_line=eff_root_line,
                message=f"Unable to read include target '{target_path}'",
                target=target_path,
                via_ctx=cur_via,
            )
            return []

        selected, slice_err = _slice_content(
            content,
            spec,
            is_rustdoc=(directive_kind == "rustdoc_include"),
            display_rel=target_rel,
            stats=stats,
        )
        if slice_err is not None:
            _emit_diag(
                level="warning",
                code=MD2S017,
                root_line=eff_root_line,
                message=slice_err,
                target=raw_arg,
                via_ctx=cur_via,
            )
            return []

        sliced_bytes = sum(len(ln.encode("utf-8")) + 1 for _, ln in selected)
        if max_file_bytes > 0 and sliced_bytes > max_file_bytes:
            _emit_diag(
                level="warning",
                code=MD2S017,
                root_line=eff_root_line,
                message=(
                    f"Included content from '{target_rel}' ({sliced_bytes} bytes) exceeds "
                    f"per-include byte limit ({max_file_bytes})"
                ),
                target=target_path,
                via_ctx=cur_via,
            )
            return []

        if page_byte_cap > 0 and stats.total_included_bytes + sliced_bytes > page_byte_cap:
            _emit_diag(
                level="warning",
                code=MD2S017,
                root_line=eff_root_line,
                message=(f"Expanded includes on page exceed byte budget ({page_byte_cap} bytes)"),
                target=target_path,
                via_ctx=cur_via,
            )
            return []

        stats.total_included_bytes += sliced_bytes

        child_lines = [ln for _, ln in selected]
        child_orig_lines = [lineno for lineno, _ in selected]

        if not child_lines:
            return []

        if any("{{" in ln or "--8<--" in ln for ln in child_lines):
            return _expand_file(
                child_lines,
                current_src=resolved,
                depth=depth + 1,
                stack=(*stack, resolved),
                stack_labels=(*stack_labels, target_rel),
                root_line_override=eff_root_line,
                via_label=target_rel,
                orig_line_numbers=child_orig_lines,
            )

        return [_ExpandedLine(ln, eff_root_line, (target_rel, orig_ln)) for orig_ln, ln in selected]

    src_resolved = source_path.resolve()
    src_rel = _rel_display(src_resolved, docs_res, repo_res)
    expanded = _expand_file(
        raw_lines,
        current_src=src_resolved,
        depth=0,
        stack=(src_resolved,),
        stack_labels=(src_rel,),
        root_line_override=None,
        via_label=None,
    )

    out_text = "\n".join(el.text for el in expanded)
    if had_trailing_nl and out_text:
        out_text += "\n"
    elif had_trailing_nl and not raw_lines:
        out_text = ""

    origins = tuple((el.root_line, el.via) for el in expanded)
    return IncludeExpandResult(
        text=out_text,
        line_map=LineOriginMap(body_line_offset=body_line_offset, origins=origins),
        diagnostics=tuple(diags),
        dependencies=tuple(sorted(deps)),
        stats=stats,
    )
