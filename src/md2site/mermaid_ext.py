"""Build-time Mermaid click-through directive parser, node extractor, and notes linker."""

from __future__ import annotations

import hashlib
import html
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from md2site.diagnostics import MD2S025
from md2site.model import Diagnostic

MAX_CLICK_DIRECTIVES = 10_000
VALID_TARGETS = frozenset({"_self", "_blank", "_parent", "_top"})
_DANGEROUS_SCHEMES = ("javascript:", "data:", "vbscript:")

_CLICK_LINE_RE = re.compile(r"^[ \t]*click[ \t]+(.*)$")
_NODE_ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*")
_CONTROL_WS_RE = re.compile(r"[\x00-\x20\x7f]+")
_EDGE_SPLIT_RE = re.compile(r"(?:<-->|-->|---|-.->|-.-|==>|===|~~~|--x|--o|x--x|o--o)")
_IGNORE_KEYWORDS = frozenset(
    {
        "flowchart",
        "graph",
        "subgraph",
        "end",
        "direction",
        "classdef",
        "style",
        "linkstyle",
        "class",
        "acctitle",
        "accdescr",
        "click",
        "statediagram",
        "statediagram-v2",
        "classdiagram",
        "erdiagram",
    }
)


@dataclass(frozen=True)
class ClickEntry:
    """Validated build-time Mermaid ``click`` link directive awaiting href resolution."""

    node_id: str
    target: str
    tooltip: str
    link_target: str
    line: int


def is_dangerous_scheme(raw_target: str) -> bool:
    """Return True if ``raw_target`` decodes to a forbidden URI scheme."""
    unescaped = html.unescape(raw_target)
    collapsed = _CONTROL_WS_RE.sub("", unescaped).lower()
    return any(collapsed.startswith(scheme) for scheme in _DANGEROUS_SCHEMES)


def _read_quoted_token(text: str, pos: int) -> tuple[str | None, int]:
    """Read a double-quoted string starting at ``pos``; returns ``(value, next_pos)``."""
    n = len(text)
    if pos >= n or text[pos] != '"':
        return None, pos
    out: list[str] = []
    i = pos + 1
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n and text[i + 1] in ('"', "\\"):
            out.append(text[i + 1])
            i += 2
            continue
        if ch == '"':
            return "".join(out), i + 1
        out.append(ch)
        i += 1
    return None, pos


def _skip_ws(text: str, pos: int) -> int:
    n = len(text)
    while pos < n and text[pos] in (" ", "\t"):
        pos += 1
    return pos


def _read_bare_token(text: str, pos: int) -> tuple[str, int]:
    n = len(text)
    end = pos
    while end < n and text[end] not in (" ", "\t"):
        end += 1
    return text[pos:end], end


def _parse_click_rest(
    rest: str,
    *,
    file_rel: str,
    line_no: int,
) -> tuple[ClickEntry | None, Diagnostic | None]:
    """Parse the text following ``click `` on a single Mermaid line."""
    pos = _skip_ws(rest, 0)
    node_id, pos = _read_bare_token(rest, pos)
    if not node_id or not _NODE_ID_RE.fullmatch(node_id):
        return None, Diagnostic(
            level="warning",
            code=MD2S025,
            file=file_rel,
            line=line_no,
            message=f"Malformed Mermaid click directive: invalid node id {node_id!r}.",
        )
    pos = _skip_ws(rest, pos)
    if pos >= len(rest):
        return None, Diagnostic(
            level="warning",
            code=MD2S025,
            file=file_rel,
            line=line_no,
            message=f"Malformed Mermaid click directive for node {node_id!r}.",
        )

    # Reject explicit `call` callbacks.
    if rest.startswith("call", pos) and (pos + 4 == len(rest) or rest[pos + 4] in (" ", "\t", "(")):
        return None, Diagnostic(
            level="warning",
            code=MD2S025,
            file=file_rel,
            line=line_no,
            message=(
                f"Mermaid click callbacks are not supported for node {node_id!r}; "
                "use a link target or diagram notes instead."
            ),
        )

    # Optional `href` keyword.
    has_href_kw = False
    if rest.startswith("href", pos) and (pos + 4 == len(rest) or rest[pos + 4] in (" ", "\t")):
        has_href_kw = True
        pos = _skip_ws(rest, pos + 4)

    if pos >= len(rest):
        return None, Diagnostic(
            level="warning",
            code=MD2S025,
            file=file_rel,
            line=line_no,
            message=f"Malformed Mermaid click directive for node {node_id!r}: missing target.",
        )

    # Next token must be a quoted URL target (otherwise bare identifier is a callback function).
    if rest[pos] != '"':
        if has_href_kw:
            return None, Diagnostic(
                level="warning",
                code=MD2S025,
                file=file_rel,
                line=line_no,
                message=(
                    f"Malformed Mermaid click href for node {node_id!r}: target must be quoted."
                ),
            )
        return None, Diagnostic(
            level="warning",
            code=MD2S025,
            file=file_rel,
            line=line_no,
            message=(
                f"Mermaid click callbacks are not supported for node {node_id!r}; "
                "use a quoted link target or diagram notes instead."
            ),
        )

    target, pos = _read_quoted_token(rest, pos)
    if target is None:
        return None, Diagnostic(
            level="warning",
            code=MD2S025,
            file=file_rel,
            line=line_no,
            message=f"Malformed Mermaid click directive for node {node_id!r}: unterminated quote.",
        )

    if is_dangerous_scheme(target):
        return None, Diagnostic(
            level="warning",
            code=MD2S025,
            file=file_rel,
            line=line_no,
            message=f"Rejected unsafe Mermaid click target scheme for node {node_id!r}.",
            target=target,
        )

    tooltip = ""
    link_target = "_self"
    pos = _skip_ws(rest, pos)

    if pos < len(rest) and rest[pos] == '"':
        parsed_tip, pos = _read_quoted_token(rest, pos)
        if parsed_tip is None:
            return None, Diagnostic(
                level="warning",
                code=MD2S025,
                file=file_rel,
                line=line_no,
                message=(
                    f"Malformed Mermaid click directive for node {node_id!r}: "
                    "unterminated tooltip quote."
                ),
            )
        tooltip = parsed_tip
        pos = _skip_ws(rest, pos)

    if pos < len(rest):
        tok, pos = _read_bare_token(rest, pos)
        if tok in VALID_TARGETS:
            link_target = tok
        else:
            return None, Diagnostic(
                level="warning",
                code=MD2S025,
                file=file_rel,
                line=line_no,
                message=f"Malformed Mermaid click target option {tok!r} for node {node_id!r}.",
            )
        pos = _skip_ws(rest, pos)

    if pos < len(rest):
        return None, Diagnostic(
            level="warning",
            code=MD2S025,
            file=file_rel,
            line=line_no,
            message=f"Malformed Mermaid click directive for node {node_id!r}: trailing tokens.",
        )

    return ClickEntry(
        node_id=node_id,
        target=target,
        tooltip=tooltip,
        link_target=link_target,
        line=line_no,
    ), None


def parse_mermaid_clicks(
    source: str,
    *,
    fence_start_line_1based: int,
    file_rel: str,
) -> tuple[str, list[ClickEntry], list[Diagnostic]]:
    """Strip all ``click`` directives from ``source`` and return parsed link entries + diags."""
    has_trailing_nl = source.endswith("\n")
    raw_lines = (source[:-1] if has_trailing_nl else source).split("\n")

    cleaned_lines: list[str] = []
    entries_by_id: dict[str, ClickEntry] = {}
    order: list[str] = []
    diags: list[Diagnostic] = []
    seen_directives = 0
    cap_warned = False

    for idx, line in enumerate(raw_lines):
        stripped = line.lstrip(" \t")
        if stripped.startswith("%%"):
            cleaned_lines.append(line)
            continue
        m = _CLICK_LINE_RE.match(line)
        if m is None:
            cleaned_lines.append(line)
            continue

        line_no = fence_start_line_1based + 1 + idx
        if seen_directives >= MAX_CLICK_DIRECTIVES:
            if not cap_warned:
                cap_warned = True
                diags.append(
                    Diagnostic(
                        level="warning",
                        code=MD2S025,
                        file=file_rel,
                        line=line_no,
                        message=(
                            f"Mermaid diagram exceeds {MAX_CLICK_DIRECTIVES} click directives."
                        ),
                    )
                )
            continue
        seen_directives += 1

        entry, diag = _parse_click_rest(m.group(1), file_rel=file_rel, line_no=line_no)
        if diag is not None:
            diags.append(diag)
        elif entry is not None:
            if entry.node_id in entries_by_id:
                diags.append(
                    Diagnostic(
                        level="info",
                        code=MD2S025,
                        file=file_rel,
                        line=line_no,
                        message=(
                            f"Duplicate Mermaid click directive for node {entry.node_id!r}; "
                            "last directive wins."
                        ),
                    )
                )
            else:
                order.append(entry.node_id)
            entries_by_id[entry.node_id] = entry

    cleaned_source = "\n".join(cleaned_lines) + ("\n" if has_trailing_nl else "")
    return cleaned_source, [entries_by_id[nid] for nid in order], diags


def _extract_label_from_rest(rest: str) -> str:
    """Extract a simple node label inside ``[...]``, ``(...)``, ``{...}``, or ``>...``."""
    if not rest:
        return ""
    opener = rest[0]
    closer_map = {"[": "]", "(": ")", "{": "}", ">": "]"}
    if opener not in closer_map:
        return ""
    # Handle double delimiters like ((...)), [[...]], ([...]), {{...}}.
    if rest.startswith("((") and "))" in rest[2:]:
        inner = rest[2 : rest.index("))", 2)]
    elif rest.startswith("[[") and "]]" in rest[2:]:
        inner = rest[2 : rest.index("]]", 2)]
    elif rest.startswith("([") and "])" in rest[2:]:
        inner = rest[2 : rest.index("])", 2)]
    elif rest.startswith("{{") and "}}" in rest[2:]:
        inner = rest[2 : rest.index("}}", 2)]
    elif rest.startswith("[(") and ")]" in rest[2:]:
        inner = rest[2 : rest.index(")]", 2)]
    else:
        closer = closer_map[opener]
        end = rest.find(closer, 1)
        if end == -1:
            return ""
        inner = rest[1:end]
    inner = inner.strip()
    if len(inner) >= 2 and inner[0] == '"' and inner[-1] == '"':
        inner = inner[1:-1]
    return inner.strip()


def extract_mermaid_nodes(source: str) -> dict[str, str] | None:
    """Conservatively extract ``{node_id: label}`` for flowchart/graph diagrams, or ``None``."""
    lines = source.splitlines()
    diagram_type = ""
    for line in lines:
        s = line.strip()
        if not s or s.startswith("%%"):
            continue
        first_word = s.split(None, 1)[0].lower()
        diagram_type = first_word
        break

    if diagram_type not in ("flowchart", "graph"):
        return None

    nodes: dict[str, str] = {}
    for raw_line in lines:
        s = raw_line.strip()
        if not s or s.startswith("%%"):
            continue
        if "@{" in s:
            return None
        low_first = s.split(None, 1)[0].lower()
        if low_first == "subgraph":
            rest_sub = s[len("subgraph") :].strip()
            m_sub = _NODE_ID_RE.match(rest_sub)
            if m_sub:
                sub_id = m_sub.group(0)
                sub_lbl = _extract_label_from_rest(rest_sub[m_sub.end() :].strip())
                nodes.setdefault(sub_id, sub_lbl)
            continue
        if low_first in _IGNORE_KEYWORDS:
            continue
        # Strip inline comment.
        comment_idx = s.find("%%")
        if comment_idx != -1:
            s = s[:comment_idx].strip()
        if not s:
            continue

        # Remove pipe edge labels like `-->|yes|` safely.
        s = re.sub(r"\|[^|]*\|", "", s)
        segments = _EDGE_SPLIT_RE.split(s)
        for seg in segments:
            for part in seg.split("&"):
                p = part.strip()
                if not p:
                    continue
                # Strip :::className suffix.
                m_id = _NODE_ID_RE.match(p)
                if m_id is None:
                    continue
                nid = m_id.group(0)
                after = p[m_id.end() :].strip()
                if after.startswith(":::"):
                    after = after[3:].split(None, 1)[1] if " " in after[3:] else ""
                label = _extract_label_from_rest(after)
                if nid not in nodes or (label and not nodes[nid]):
                    nodes[nid] = label
    return nodes


def encode_data_links(links_map: dict[str, dict[str, str]]) -> str:
    """Serialize resolved Mermaid click links as compact sorted-key JSON."""
    return json.dumps(links_map, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _find_matching_dl_close(tokens: Sequence[Any], dl_open_idx: int) -> int:
    depth = 0
    for j in range(dl_open_idx, len(tokens)):
        t = tokens[j].type
        if t == "dl_open":
            depth += 1
        elif t == "dl_close":
            depth -= 1
            if depth == 0:
                return j
    return -1


def transform_mermaid_tokens(
    tokens: list[Any],
    *,
    file_rel: str,
    mermaid_enabled: bool,
    mermaid_interactive: bool,
    parse_fence_info: Any,
) -> list[Diagnostic]:
    """Process Mermaid fences for ``click`` directives and ``notes`` definition lists."""
    if not mermaid_enabled or not mermaid_interactive:
        return []

    diags: list[Diagnostic] = []
    fence_idx = 0

    for i, tok in enumerate(tokens):
        if tok.type != "fence":
            continue
        info_meta = parse_fence_info(tok.info)
        if info_meta.lang.lower() != "mermaid":
            continue

        fence_line = (tok.map[0] + 1) if tok.map else 1
        raw_info_tokens = tok.info.strip().split()
        has_notes_flag = "notes" in [w.lower() for w in raw_info_tokens[1:]]

        cleaned_src, clicks, click_diags = parse_mermaid_clicks(
            tok.content,
            fence_start_line_1based=fence_line,
            file_rel=file_rel,
        )
        diags.extend(click_diags)
        if clicks or click_diags:
            tok.content = cleaned_src
            tok.meta = dict(tok.meta or {})
            tok.meta["mermaid_click_entries"] = clicks

        nodes_map = extract_mermaid_nodes(cleaned_src) if (clicks or has_notes_flag) else None

        if has_notes_flag:
            dl_open_idx = i + 1 if (i + 1 < len(tokens) and tokens[i + 1].type == "dl_open") else -1
            dl_close_idx = _find_matching_dl_close(tokens, dl_open_idx) if dl_open_idx != -1 else -1
            if dl_open_idx == -1 or dl_close_idx == -1:
                diags.append(
                    Diagnostic(
                        level="warning",
                        code=MD2S025,
                        file=file_rel,
                        line=fence_line,
                        message="Mermaid 'notes' fence must be followed by a definition list.",
                    )
                )
            else:
                notes_id = (
                    "mn-" + hashlib.sha256(f"{file_rel}:{fence_idx}".encode()).hexdigest()[:8]
                )
                tok.meta = dict(tok.meta or {})
                tok.meta["mermaid_notes_id"] = notes_id

                dl_tok = tokens[dl_open_idx]
                existing_cls = dl_tok.attrGet("class")
                dl_tok.attrSet(
                    "class", f"{existing_cls} diagram-notes" if existing_cls else "diagram-notes"
                )
                dl_tok.attrSet("id", notes_id)

                if nodes_map is not None:
                    label_set = {lbl for lbl in nodes_map.values() if lbl}
                    depth = 0
                    for j in range(dl_open_idx + 1, dl_close_idx):
                        t = tokens[j]
                        if t.type == "dl_open":
                            depth += 1
                        elif t.type == "dl_close":
                            depth -= 1
                        elif t.type == "dt_open" and depth == 0:
                            term_line = (t.map[0] + 1) if t.map else fence_line
                            # Next inline token holds the <dt> text.
                            term_text = ""
                            for k in range(j + 1, dl_close_idx):
                                if tokens[k].type == "dt_close":
                                    break
                                if tokens[k].type == "inline":
                                    term_text += tokens[k].content
                            term_clean = term_text.strip()
                            if (
                                term_clean
                                and term_clean not in nodes_map
                                and term_clean not in label_set
                            ):
                                diags.append(
                                    Diagnostic(
                                        level="warning",
                                        code=MD2S025,
                                        file=file_rel,
                                        line=term_line,
                                        message=(
                                            f"Mermaid note term {term_clean!r} does not match "
                                            "any diagram node id or label."
                                        ),
                                    )
                                )

        fence_idx += 1

    return diags
