"""Page-local abbreviations (``*[ABBR]: Expansion``), site glossary, and linear trie scanner."""

from __future__ import annotations

import html
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from markdown_it.token import Token

from md2site.diagnostics import MD2S021, MD2S025
from md2site.model import Diagnostic, Page

MAX_GLOSSARY_TERMS = 5000


def _is_word_char(ch: str) -> bool:
    return ch.isalnum() or ch == "_"


@dataclass(slots=True)
class _TrieNode:
    children: dict[str, _TrieNode]
    term: str | None = None
    expansion: str | None = None


class AbbrTrie:
    """Single-pass linear-time trie matcher for whole-word case-sensitive abbreviations."""

    def __init__(self, terms: dict[str, str]) -> None:
        self.root = _TrieNode(children={})
        self.first_chars: set[str] = set()
        for term, expansion in terms.items():
            if not term:
                continue
            self.first_chars.add(term[0])
            node = self.root
            for ch in term:
                nxt = node.children.get(ch)
                if nxt is None:
                    nxt = _TrieNode(children={})
                    node.children[ch] = nxt
                node = nxt
            node.term = term
            node.expansion = expansion

    def find_matches(self, text: str) -> list[tuple[int, int, str, str]]:
        """Return non-overlapping ``(start, end, term, expansion)`` matches in O(N) time."""
        if not text or not self.first_chars:
            return []
        matches: list[tuple[int, int, str, str]] = []
        n = len(text)
        i = 0
        root = self.root
        first_chars = self.first_chars

        while i < n:
            ch = text[i]
            if ch not in first_chars:
                i += 1
                continue
            if i > 0 and _is_word_char(text[i - 1]):
                i += 1
                continue

            node = root
            j = i
            best: tuple[int, str, str] | None = None
            while j < n:
                nxt = node.children.get(text[j])
                if nxt is None:
                    break
                node = nxt
                j += 1
                if (
                    node.term is not None
                    and node.expansion is not None
                    and (j == n or not _is_word_char(text[j]))
                ):
                    best = (j, node.term, node.expansion)

            if best is not None:
                end_pos, term, expansion = best
                matches.append((i, end_pos, term, expansion))
                i = end_pos
            else:
                i += 1
        return matches


def extract_abbr_definitions(
    body: str,
    page_rel: str,
    *,
    line_offset: int = 0,
) -> tuple[str, dict[str, str], list[Diagnostic]]:
    """Extract ``*[ABBR]: Expansion`` lines (outside code fences) and blank them out."""
    if "*[" not in body:
        return body, {}, []

    lines = body.splitlines(keepends=True)
    out_lines: list[str] = []
    defs: dict[str, str] = {}
    diags: list[Diagnostic] = []
    fence_char: str | None = None
    fence_len = 0

    for idx, raw_line in enumerate(lines):
        stripped = raw_line.lstrip(" ")
        indent = len(raw_line) - len(stripped)
        if fence_char is None:
            if indent <= 3 and stripped.startswith(("```", "~~~")):
                ch = stripped[0]
                run = 0
                while run < len(stripped) and stripped[run] == ch:
                    run += 1
                if not (ch == "`" and "`" in stripped[run:]):
                    fence_char = ch
                    fence_len = run
                out_lines.append(raw_line)
                continue
        else:
            if (
                stripped.startswith(fence_char * fence_len)
                and stripped.strip(fence_char + " \t\r\n") == ""
            ):
                fence_char = None
            out_lines.append(raw_line)
            continue

        s_trim = stripped.rstrip("\r\n")
        if s_trim.startswith("*[") and indent <= 3:
            close_br = s_trim.find("]", 2)
            if close_br == -1:
                out_lines.append(raw_line)
                continue
            rest = s_trim[close_br + 1 :]
            term = s_trim[2:close_br]
            if not rest.startswith(":"):
                diags.append(
                    Diagnostic(
                        level="info",
                        code=MD2S025,
                        file=page_rel,
                        line=idx + 1 + line_offset,
                        message=f"Malformed abbreviation definition {s_trim!r}: missing ':'",
                        target=s_trim,
                    )
                )
                out_lines.append(raw_line)
                continue
            if not term.strip():
                diags.append(
                    Diagnostic(
                        level="info",
                        code=MD2S025,
                        file=page_rel,
                        line=idx + 1 + line_offset,
                        message="Malformed abbreviation definition: empty term '*[]'",
                        target=s_trim,
                    )
                )
                out_lines.append(raw_line)
                continue

            expansion = rest[1:].strip()
            if term in defs and defs[term] != expansion:
                diags.append(
                    Diagnostic(
                        level="warning",
                        code=MD2S025,
                        file=page_rel,
                        line=idx + 1 + line_offset,
                        message=(
                            f"Duplicate abbreviation '*[{term}]' with different expansion "
                            "(last definition wins)"
                        ),
                        target=term,
                    )
                )
            defs[term] = expansion
            # Preserve exact line numbering by keeping the line ending
            eol = "\r\n" if raw_line.endswith("\r\n") else ("\n" if raw_line.endswith("\n") else "")
            out_lines.append(eol)
            continue

        out_lines.append(raw_line)

    return "".join(out_lines), defs, diags


def extract_glossary_terms_from_tokens(
    tokens: Sequence[Token],
    page_rel: str,
) -> tuple[dict[str, str], list[Diagnostic]]:
    """Extract ``<dt>`` + first ``<dd>`` plain-text pairs from a glossary page's tokens."""
    terms: dict[str, str] = {}
    diags: list[Diagnostic] = []
    i = 0
    n = len(tokens)
    current_term: str | None = None
    capped_warned = False

    while i < n:
        tok = tokens[i]
        if tok.type == "dt_open":
            parts: list[str] = []
            j = i + 1
            while j < n and tokens[j].type != "dt_close":
                if tokens[j].type == "inline":
                    parts.append(tokens[j].content)
                j += 1
            current_term = " ".join("".join(parts).split()).strip()
            i = j + 1
            continue

        if tok.type == "dd_open" and current_term:
            dd_parts: list[str] = []
            j = i + 1
            while j < n and tokens[j].type != "dd_close":
                if tokens[j].type == "inline":
                    for ch in tokens[j].children or ():
                        if ch.type in ("text", "code_inline"):
                            dd_parts.append(ch.content)
                        elif ch.type in ("softbreak", "hardbreak"):
                            dd_parts.append(" ")
                    if not tokens[j].children:
                        dd_parts.append(tokens[j].content)
                j += 1
            expansion = " ".join("".join(dd_parts).split()).strip()
            if expansion:
                if current_term not in terms and len(terms) >= MAX_GLOSSARY_TERMS:
                    if not capped_warned:
                        capped_warned = True
                        diags.append(
                            Diagnostic(
                                level="info",
                                code=MD2S021,
                                file=page_rel,
                                line=1,
                                message=(
                                    f"Glossary exceeds {MAX_GLOSSARY_TERMS} terms; "
                                    "extra terms ignored"
                                ),
                                target="glossary",
                            )
                        )
                else:
                    terms[current_term] = expansion
            current_term = None
            i = j + 1
            continue

        i += 1

    return terms, diags


def apply_abbreviations_to_tokens(
    tokens: list[Token],
    *,
    local_defs: dict[str, str],
    glossary_trie: AbbrTrie | None = None,
    glossary_terms: dict[str, str] | None = None,
    glossary_all: bool = False,
) -> bool:
    """Wrap abbreviations in ``tokens`` using ``local_defs`` and optional ``glossary_trie``.

    Returns ``True`` if at least one ``<abbr>`` tag was emitted.
    """
    if not local_defs and (glossary_trie is None or not glossary_terms):
        return False

    combined: dict[str, str] = {}
    if glossary_terms:
        combined.update(glossary_terms)
    combined.update(local_defs)  # local definitions override glossary entries
    trie = AbbrTrie(combined) if local_defs or glossary_trie is None else glossary_trie

    seen_glossary_terms: set[str] = set()
    wrapped_any = False

    skip_heading = 0
    skip_dt = 0

    for tok in tokens:
        ttype = tok.type
        if ttype == "heading_open":
            skip_heading += 1
            continue
        if ttype == "heading_close":
            skip_heading = max(0, skip_heading - 1)
            continue
        if ttype == "dt_open":
            skip_dt += 1
            continue
        if ttype == "dt_close":
            skip_dt = max(0, skip_dt - 1)
            continue

        if skip_heading > 0 or skip_dt > 0 or ttype != "inline" or not tok.children:
            continue

        new_children: list[Token] = []
        link_depth = 0
        abbr_depth = 0
        kbd_depth = 0

        for child in tok.children:
            ctype = child.type
            if ctype == "link_open":
                link_depth += 1
                new_children.append(child)
                continue
            if ctype == "link_close":
                link_depth = max(0, link_depth - 1)
                new_children.append(child)
                continue
            if ctype == "abbr_open":
                abbr_depth += 1
                new_children.append(child)
                continue
            if ctype == "abbr_close":
                abbr_depth = max(0, abbr_depth - 1)
                new_children.append(child)
                continue
            if ctype == "html_inline":
                low_h = child.content.lower()
                if low_h.startswith("<abbr"):
                    abbr_depth += 1
                elif low_h.startswith("</abbr"):
                    abbr_depth = max(0, abbr_depth - 1)
                elif low_h.startswith("<kbd"):
                    kbd_depth += 1
                elif low_h.startswith("</kbd"):
                    kbd_depth = max(0, kbd_depth - 1)
                new_children.append(child)
                continue

            if (
                ctype != "text"
                or link_depth > 0
                or abbr_depth > 0
                or kbd_depth > 0
                or not child.content
            ):
                new_children.append(child)
                continue

            matches = trie.find_matches(child.content)
            if not matches:
                new_children.append(child)
                continue

            pos = 0
            text = child.content
            for start, end, term, expansion in matches:
                is_local = term in local_defs
                if not is_local and not glossary_all and term in seen_glossary_terms:
                    continue
                if start > pos:
                    t_seg = Token("text", "", 0)
                    t_seg.content = text[pos:start]
                    new_children.append(t_seg)

                if not is_local:
                    seen_glossary_terms.add(term)
                a_open = Token("abbr_open", "abbr", 1)
                a_open.attrSet("title", expansion)
                t_term = Token("text", "", 0)
                t_term.content = term
                a_close = Token("abbr_close", "abbr", -1)
                new_children.extend((a_open, t_term, a_close))
                wrapped_any = True
                pos = end

            if pos < len(text):
                t_tail = Token("text", "", 0)
                t_tail.content = text[pos:]
                new_children.append(t_tail)

        tok.children = new_children

    return wrapped_any


def apply_glossary_to_site(
    pages: Sequence[Page],
    glossary_rel_str: str,
    diagnostics: list[Diagnostic],
) -> None:
    """Apply site-wide glossary terms from ``glossary_rel_str`` to eligible pages."""
    if not glossary_rel_str:
        return
    norm_glossary = glossary_rel_str.replace("\\", "/").lstrip("./")
    glossary_page: Page | None = None
    for p in pages:
        if p.rel.as_posix() == norm_glossary:
            glossary_page = p
            break
    if glossary_page is None:
        return

    glossary_terms, g_diags = extract_glossary_terms_from_tokens(
        glossary_page.tokens, glossary_page.rel.as_posix()
    )
    diagnostics.extend(g_diags)
    if not glossary_terms:
        return

    glossary_trie = AbbrTrie(glossary_terms)
    for p in pages:
        if p.rel.as_posix() == norm_glossary:
            continue
        if p.meta.get("glossary") is False:
            continue
        local_defs = p.meta.get("_abbr_defs") or {}
        glossary_all = bool(p.meta.get("glossary_all", False))
        if apply_abbreviations_to_tokens(
            p.tokens,
            local_defs=local_defs,
            glossary_trie=glossary_trie,
            glossary_terms=glossary_terms,
            glossary_all=glossary_all,
        ):
            p.needs.add("components-js")
            p.meta["_needs"] = sorted(p.needs)


def register_abbr_renderer(md: Any) -> None:
    """Register ``abbr_open`` and ``abbr_close`` renderers."""

    def _r_abbr_open(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        title = str(tokens[idx].attrGet("title") or "")
        return f'<abbr title="{html.escape(title, quote=True)}">'

    def _r_abbr_close(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return "</abbr>"

    md.renderer.rules["abbr_open"] = _r_abbr_open
    md.renderer.rules["abbr_close"] = _r_abbr_close
