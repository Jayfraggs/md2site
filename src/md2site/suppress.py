"""Config and inline diagnostic suppressions (never silently dropping diagnostics)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace
from typing import Any

from md2site.config import Config, IgnoreRuleConfig
from md2site.diagnostics_catalog import MD2S022
from md2site.globs import CompiledGlob, compile_glob
from md2site.model import Diagnostic, Site

_GLOB_META = frozenset("*?[")
_COMMENT_PREFIX = "md2site-ignore"


@dataclass(frozen=True, slots=True)
class InlineSuppressions:
    """Extracted inline suppression directives for a single Markdown page."""

    file_codes: frozenset[str]
    block_ranges: tuple[tuple[int, int, frozenset[str]], ...]
    line_ranges: tuple[tuple[int, int, frozenset[str]], ...]
    diagnostics: tuple[Diagnostic, ...]


def _parse_directive(inner: str) -> tuple[str, tuple[str, ...]] | None:
    """Parse ``md2site-ignore[-kind] [codes...]`` inside an HTML comment."""
    stripped = inner.strip()
    if not stripped.startswith(_COMMENT_PREFIX):
        return None
    tail = stripped[len(_COMMENT_PREFIX) :]
    kind = "next"
    if tail == "" or tail[0].isspace():
        rest = tail.strip()
    elif tail.startswith("-file") and (len(tail) == 5 or tail[5].isspace()):
        kind = "file"
        rest = tail[5:].strip()
    elif tail.startswith("-start") and (len(tail) == 6 or tail[6].isspace()):
        kind = "start"
        rest = tail[6:].strip()
    elif tail.startswith("-end") and (len(tail) == 4 or tail[4].isspace()):
        kind = "end"
        rest = tail[4:].strip()
    else:
        return None

    codes = tuple("*" if tok == "*" else tok.upper() for tok in rest.split() if tok)
    return kind, codes


def _iter_html_comments(text: str, start_line: int) -> list[tuple[int, str]]:
    """Return ``(comment_start_line, inner_body)`` for ``<!-- ... -->`` spans in linear time."""
    out: list[tuple[int, str]] = []
    pos = 0
    cur_line = start_line
    n = len(text)
    while pos < n:
        c_start = text.find("<!--", pos)
        if c_start == -1:
            break
        cur_line += text.count("\n", pos, c_start)
        c_end = text.find("-->", c_start + 4)
        if c_end == -1:
            break
        inner = text[c_start + 4 : c_end]
        out.append((cur_line, inner))
        cur_line += text.count("\n", c_start, c_end + 3)
        pos = c_end + 3
    return out


def _only_ignore_comments_in_html(content: str) -> bool:
    """Return True if an ``html_block`` holds only ``md2site-ignore*`` comments/whitespace."""
    comments = _iter_html_comments(content, 1)
    if not comments:
        return False
    cleaned = content
    pos = 0
    parts: list[str] = []
    while True:
        s = cleaned.find("<!--", pos)
        if s == -1:
            parts.append(cleaned[pos:])
            break
        e = cleaned.find("-->", s + 4)
        if e == -1:
            parts.append(cleaned[pos:])
            break
        parts.append(cleaned[pos:s])
        if _parse_directive(cleaned[s + 4 : e]) is None:
            return False
        pos = e + 3
    return not "".join(parts).strip()


def extract_inline_suppressions(
    tokens: list[Any],
    page_rel_str: str,
) -> InlineSuppressions | None:
    """Extract inline ``<!-- md2site-ignore... -->`` directives from parsed markdown-it tokens.

    Tokens inside fenced/indented code blocks (``fence``, ``code_block``) and
    inline code spans (``code_inline``) are never visited as HTML comment tokens.
    """
    first_heading_line: int | None = None
    for tok in tokens:
        if tok.type == "heading_open" and tok.map is not None:
            first_heading_line = tok.map[0] + 1
            break

    file_codes: set[str] = set()
    block_ranges: list[tuple[int, int, frozenset[str]]] = []
    line_ranges: list[tuple[int, int, frozenset[str]]] = []
    region_stack: list[tuple[int, frozenset[str]]] = []
    diags: list[Diagnostic] = []

    def _next_block_span(from_idx: int) -> tuple[int, int] | None:
        j = from_idx + 1
        while j < len(tokens):
            ntok = tokens[j]
            if ntok.type == "html_block" and _only_ignore_comments_in_html(ntok.content):
                j += 1
                continue
            if ntok.map is not None:
                return ntok.map[0] + 1, max(ntok.map[0] + 1, ntok.map[1])
            j += 1
        return None

    for idx, tok in enumerate(tokens):
        ttype = tok.type
        if ttype in ("fence", "code_block"):
            continue

        if ttype == "html_block":
            start_ln = (tok.map[0] + 1) if tok.map is not None else 1
            for comment_ln, inner in _iter_html_comments(tok.content, start_ln):
                parsed = _parse_directive(inner)
                if parsed is None:
                    continue
                kind, codes = parsed
                if kind == "file":
                    if not codes:
                        diags.append(
                            Diagnostic(
                                level="info",
                                code=MD2S022,
                                file=page_rel_str,
                                line=comment_ln,
                                message="<!-- md2site-ignore-file --> requires a code or '*'",
                            )
                        )
                    elif first_heading_line is not None and comment_ln >= first_heading_line:
                        diags.append(
                            Diagnostic(
                                level="info",
                                code=MD2S022,
                                file=page_rel_str,
                                line=comment_ln,
                                message=(
                                    "<!-- md2site-ignore-file --> must appear before the first "
                                    "heading"
                                ),
                            )
                        )
                    else:
                        file_codes.update(codes)
                elif kind == "start":
                    if not codes:
                        diags.append(
                            Diagnostic(
                                level="info",
                                code=MD2S022,
                                file=page_rel_str,
                                line=comment_ln,
                                message="<!-- md2site-ignore-start --> requires a code or '*'",
                            )
                        )
                    else:
                        region_stack.append((comment_ln, frozenset(codes)))
                elif kind == "end":
                    if not region_stack:
                        diags.append(
                            Diagnostic(
                                level="info",
                                code=MD2S022,
                                file=page_rel_str,
                                line=comment_ln,
                                message="Unmatched <!-- md2site-ignore-end --> (no open -start)",
                            )
                        )
                    else:
                        s_ln, s_codes = region_stack.pop()
                        block_ranges.append((s_ln, comment_ln, s_codes))
                else:
                    if not codes:
                        diags.append(
                            Diagnostic(
                                level="info",
                                code=MD2S022,
                                file=page_rel_str,
                                line=comment_ln,
                                message="<!-- md2site-ignore --> requires at least one code or '*'",
                            )
                        )
                    else:
                        span = _next_block_span(idx)
                        cset = frozenset(codes)
                        if span is not None:
                            block_ranges.append((span[0], span[1], cset))
                        else:
                            line_ranges.append((comment_ln, comment_ln, cset))

        elif ttype == "inline" and tok.children:
            cur_ln = (tok.map[0] + 1) if tok.map is not None else 1
            for child in tok.children:
                ctype = child.type
                if ctype == "html_inline":
                    for comment_ln, inner in _iter_html_comments(child.content, cur_ln):
                        parsed = _parse_directive(inner)
                        if parsed is None:
                            continue
                        kind, codes = parsed
                        if kind == "file":
                            if not codes:
                                diags.append(
                                    Diagnostic(
                                        level="info",
                                        code=MD2S022,
                                        file=page_rel_str,
                                        line=comment_ln,
                                        message=(
                                            "<!-- md2site-ignore-file --> requires a code or '*'"
                                        ),
                                    )
                                )
                            elif (
                                first_heading_line is not None and comment_ln >= first_heading_line
                            ):
                                diags.append(
                                    Diagnostic(
                                        level="info",
                                        code=MD2S022,
                                        file=page_rel_str,
                                        line=comment_ln,
                                        message=(
                                            "<!-- md2site-ignore-file --> must appear before "
                                            "the first heading"
                                        ),
                                    )
                                )
                            else:
                                file_codes.update(codes)
                        elif kind == "start":
                            if not codes:
                                diags.append(
                                    Diagnostic(
                                        level="info",
                                        code=MD2S022,
                                        file=page_rel_str,
                                        line=comment_ln,
                                        message=(
                                            "<!-- md2site-ignore-start --> requires a code or '*'"
                                        ),
                                    )
                                )
                            else:
                                region_stack.append((comment_ln, frozenset(codes)))
                        elif kind == "end":
                            if not region_stack:
                                diags.append(
                                    Diagnostic(
                                        level="info",
                                        code=MD2S022,
                                        file=page_rel_str,
                                        line=comment_ln,
                                        message=(
                                            "Unmatched <!-- md2site-ignore-end --> (no open -start)"
                                        ),
                                    )
                                )
                            else:
                                s_ln, s_codes = region_stack.pop()
                                block_ranges.append((s_ln, comment_ln, s_codes))
                        else:
                            if not codes:
                                diags.append(
                                    Diagnostic(
                                        level="info",
                                        code=MD2S022,
                                        file=page_rel_str,
                                        line=comment_ln,
                                        message="<!-- md2site-ignore --> requires a code or '*'",
                                    )
                                )
                            else:
                                line_ranges.append((comment_ln, comment_ln, frozenset(codes)))
                if ctype in ("softbreak", "hardbreak"):
                    cur_ln += 1
                elif child.content and "\n" in child.content:
                    cur_ln += child.content.count("\n")

    while region_stack:
        s_ln, _ = region_stack.pop()
        diags.append(
            Diagnostic(
                level="info",
                code=MD2S022,
                file=page_rel_str,
                line=s_ln,
                message="Unclosed <!-- md2site-ignore-start --> (missing matching -end)",
            )
        )

    if not file_codes and not block_ranges and not line_ranges and not diags:
        return None

    return InlineSuppressions(
        file_codes=frozenset(file_codes),
        block_ranges=tuple(block_ranges),
        line_ranges=tuple(line_ranges),
        diagnostics=tuple(diags),
    )


def _has_glob_meta(pattern: str) -> bool:
    return any(ch in _GLOB_META for ch in pattern)


@dataclass(frozen=True, slots=True)
class _CompiledRule:
    index: int
    file_exact: str | None
    file_glob: CompiledGlob | None
    target_exact: str | None
    target_glob: CompiledGlob | None


class _CodeBucket:
    """O(1)-indexed + prefix-bucketed matcher for rules sharing one code."""

    def __init__(self) -> None:
        self.exact_both: dict[tuple[str, str], int] = {}
        self.exact_file: dict[str, int] = {}
        self.exact_target: dict[str, int] = {}
        self.match_all: int | None = None
        self.by_first_dir: dict[str, list[_CompiledRule]] = defaultdict(list)
        self.general: list[_CompiledRule] = []

    def add(self, rule_idx: int, file_pat: str | None, target_pat: str | None) -> None:
        f_exact: str | None = None
        f_glob: CompiledGlob | None = None
        if file_pat is not None:
            norm_f = file_pat.lstrip("/")
            if norm_f and not _has_glob_meta(norm_f):
                f_exact = norm_f
            elif norm_f:
                f_glob = compile_glob(norm_f)

        t_exact: str | None = None
        t_glob: CompiledGlob | None = None
        if target_pat is not None:
            if not _has_glob_meta(target_pat):
                t_exact = target_pat
            else:
                t_glob = compile_glob(target_pat)

        if f_glob is None and t_glob is None:
            if f_exact is not None and t_exact is not None:
                self.exact_both.setdefault((f_exact, t_exact), rule_idx)
                return
            if f_exact is not None:
                self.exact_file.setdefault(f_exact, rule_idx)
                return
            if t_exact is not None:
                self.exact_target.setdefault(t_exact, rule_idx)
                return
            if self.match_all is None:
                self.match_all = rule_idx
            return

        compiled = _CompiledRule(
            index=rule_idx,
            file_exact=f_exact,
            file_glob=f_glob,
            target_exact=t_exact,
            target_glob=t_glob,
        )
        if f_exact is not None:
            first_seg = f_exact.split("/", 1)[0]
            self.by_first_dir[first_seg].append(compiled)
            return
        if file_pat is not None:
            norm_f = file_pat.lstrip("/")
            first_seg = norm_f.split("/", 1)[0]
            if "/" in norm_f and first_seg and not _has_glob_meta(first_seg):
                self.by_first_dir[first_seg].append(compiled)
                return
        self.general.append(compiled)

    def match_all_indices(self, file_rel: str, target: str) -> list[int]:
        hits: list[int] = []
        if self.match_all is not None:
            hits.append(self.match_all)
        if (file_rel, target) in self.exact_both:
            hits.append(self.exact_both[(file_rel, target)])
        if file_rel in self.exact_file:
            hits.append(self.exact_file[file_rel])
        if target in self.exact_target:
            hits.append(self.exact_target[target])

        first_seg = file_rel.split("/", 1)[0] if "/" in file_rel else ""
        if first_seg and first_seg in self.by_first_dir:
            for r in self.by_first_dir[first_seg]:
                if _rule_matches(r, file_rel, target):
                    hits.append(r.index)
        for r in self.general:
            if _rule_matches(r, file_rel, target):
                hits.append(r.index)
        return hits


def _rule_matches(rule: _CompiledRule, file_rel: str, target: str) -> bool:
    if rule.file_exact is not None and file_rel != rule.file_exact:
        return False
    if rule.file_glob is not None and not rule.file_glob.match(file_rel):
        return False
    if rule.target_exact is not None and target != rule.target_exact:
        return False
    return rule.target_glob is None or rule.target_glob.match(target)


def _build_ignore_index(
    rules: tuple[IgnoreRuleConfig, ...],
    cfg_label: str,
) -> tuple[dict[str, _CodeBucket], list[Diagnostic]]:
    buckets: dict[str, _CodeBucket] = {}
    rule_diags: list[Diagnostic] = []
    for idx, rule in enumerate(rules):
        if not rule.reason or not rule.reason.strip():
            rule_diags.append(
                Diagnostic(
                    level="warning",
                    code=MD2S022,
                    file=cfg_label,
                    line=None,
                    message=(
                        f"Ignore rule for '{rule.code}' in {cfg_label} is missing required 'reason'"
                    ),
                    target=rule.target or rule.file or rule.code,
                )
            )
        code_key = "*" if rule.code.strip() == "*" else rule.code.strip().upper()
        bucket = buckets.get(code_key)
        if bucket is None:
            bucket = _CodeBucket()
            buckets[code_key] = bucket
        f_pat = rule.file.strip() if isinstance(rule.file, str) and rule.file.strip() else None
        t_pat = (
            rule.target.strip() if isinstance(rule.target, str) and rule.target.strip() else None
        )
        bucket.add(idx, f_pat, t_pat)
    return buckets, rule_diags


def _matches_inline(sup: InlineSuppressions, diag: Diagnostic) -> bool:
    code = diag.code.upper()
    if "*" in sup.file_codes or code in sup.file_codes:
        return True
    ln = diag.line
    if ln is None:
        return False
    for s_ln, e_ln, codes in sup.block_ranges:
        if s_ln <= ln <= e_ln and ("*" in codes or code in codes):
            return True
    for s_ln, e_ln, codes in sup.line_ranges:
        if s_ln <= ln <= e_ln and ("*" in codes or code in codes):
            return True
    return False


def apply_suppressions(
    site: Site,
    diagnostics: list[Diagnostic],
    config: Config,
) -> list[Diagnostic]:
    """Demote suppressed diagnostics to ``info`` with ``suppressed=True`` (never drop).

    Also emits ``MD2S022`` diagnostics for missing ignore reasons, unused config
    ``ignore`` rules, and unmatched/malformed inline directives.
    """
    inline_by_file: dict[str, InlineSuppressions] = {}
    extra_diags: list[Diagnostic] = []
    for page in site.pages:
        sup = page.meta.get("_inline_suppressions")
        if isinstance(sup, InlineSuppressions):
            inline_by_file[page.rel.as_posix()] = sup
            extra_diags.extend(sup.diagnostics)

    rules = config.ignore
    if not rules and not inline_by_file and not extra_diags:
        return list(diagnostics)

    cfg_label = config.config_path.name if config.config_path is not None else "md2site.config.json"
    buckets: dict[str, _CodeBucket] = {}
    if rules:
        buckets, rule_diags = _build_ignore_index(rules, cfg_label)
        extra_diags.extend(rule_diags)

    used_rule_indices: set[int] = set()
    wildcard_bucket = buckets.get("*")
    out: list[Diagnostic] = []

    for diag in diagnostics:
        # MD2S022 meta-diagnostics themselves are not self-suppressed here.
        if diag.code == MD2S022:
            out.append(diag)
            continue

        matched = False
        inline_sup = inline_by_file.get(diag.file)
        if inline_sup is not None and _matches_inline(inline_sup, diag):
            matched = True

        if buckets:
            target_str = diag.target or ""
            code_bucket = buckets.get(diag.code.upper())
            if code_bucket is not None:
                hits = code_bucket.match_all_indices(diag.file, target_str)
                if hits:
                    matched = True
                    used_rule_indices.update(hits)
            if wildcard_bucket is not None:
                hits_w = wildcard_bucket.match_all_indices(diag.file, target_str)
                if hits_w:
                    matched = True
                    used_rule_indices.update(hits_w)

        if matched:
            out.append(replace(diag, level="info", suppressed=True))
        else:
            out.append(diag)

    if rules:
        for idx, rule in enumerate(rules):
            if idx not in used_rule_indices:
                scope_desc = rule.target or rule.file or rule.code
                extra_diags.append(
                    Diagnostic(
                        level="info",
                        code=MD2S022,
                        file=cfg_label,
                        line=None,
                        message=(
                            f"Unused ignore rule for '{rule.code}' (matches nothing: {scope_desc})"
                        ),
                        target=rule.target or rule.file or rule.code,
                    )
                )

    out.extend(extra_diags)
    return out
