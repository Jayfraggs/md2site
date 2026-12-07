"""Linear-time foreign-syntax detectors shared between build diagnostics and ``doctor``."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from md2site.diagnostics import MD2S016
from md2site.model import Diagnostic


@dataclass(frozen=True, slots=True)
class ForeignSyntaxDetector:
    """Line-level detector for unsupported foreign SSG / Markdown dialect syntax."""

    id: str
    label: str
    detect: Callable[[str], str | None]


_FOREIGN_DETECTORS: list[ForeignSyntaxDetector] = []


def register_foreign_detector(detector: ForeignSyntaxDetector) -> None:
    """Register or replace a foreign-syntax line detector by ``detector.id``."""
    for idx, existing in enumerate(_FOREIGN_DETECTORS):
        if existing.id == detector.id:
            _FOREIGN_DETECTORS[idx] = detector
            return
    _FOREIGN_DETECTORS.append(detector)


def get_foreign_detectors() -> tuple[ForeignSyntaxDetector, ...]:
    """Return registered foreign-syntax detectors in registration order."""
    return tuple(_FOREIGN_DETECTORS)


def _detect_liquid(line: str) -> str | None:
    if "{%" in line:
        return "{%"
    for marker in (
        "{{ site.",
        "{{ page.",
        "{{ layout.",
        "{{ content",
        "{{-",
        "| relative_url",
        "| absolute_url",
    ):
        if marker in line:
            return marker
    return None


def _detect_hugo(line: str) -> str | None:
    if "{{<" in line:
        return "{{<"
    if "{{%" in line:
        return "{{%"
    return None


def _detect_mdbook(line: str) -> str | None:
    if "{{#" in line:
        return "{{#"
    return None


def _has_self_closing_pascal_jsx(line: str) -> str | None:
    pos = 0
    n = len(line)
    while pos < n:
        lt = line.find("<", pos)
        if lt == -1 or lt + 2 >= n:
            return None
        nxt = line[lt + 1]
        if not ("A" <= nxt <= "Z"):
            pos = lt + 1
            continue
        cur = lt + 2
        has_lower = False
        while cur < n and (line[cur].isalnum() or line[cur] == "_"):
            if "a" <= line[cur] <= "z":
                has_lower = True
            cur += 1
        if not has_lower:
            pos = cur
            continue
        if cur < n and (line[cur].isspace() or line[cur] == "/"):
            close_sc = line.find("/>", cur)
            close_gt = line.find(">", cur)
            if close_sc != -1 and (close_gt == -1 or close_sc < close_gt):
                return f"<{line[lt + 1 : cur]} />"
        pos = cur
    return None


def _detect_mdx_jsx(line: str) -> str | None:
    stripped = line.lstrip()
    if stripped.startswith(("export default ", "export const ", "export function ")):
        return stripped.split()[0]
    if stripped.startswith("import "):
        rest = stripped[7:].lstrip()
        if rest.startswith(('"', "'", "{", "*")) or ' from "' in stripped or " from '" in stripped:
            return "import"
    if "{/*" in line:
        return "{/*"
    if "<Tabs" in line:
        return "<Tabs>"
    if "<TabItem" in line:
        return "<TabItem>"
    if "/>" in line and "<" in line:
        return _has_self_closing_pascal_jsx(line)
    return None


def _detect_docsify(line: str) -> str | None:
    if "<!-- {docsify-" in line:
        return "<!-- {docsify-"
    for kram in ("{::comment}", "{::options", "{::nomarkdown}"):
        if kram in line:
            return kram
    stripped = line.lstrip()
    if stripped.startswith(("?> ", "!> ")):
        return stripped[:2]
    return None


def _detect_myst_sphinx(line: str) -> str | None:
    stripped = line.lstrip()
    if stripped.startswith("```{") and "}" in stripped[4:]:
        return "```{"
    for role in (
        "{doc}`",
        "{ref}`",
        "{numref}`",
        "{term}`",
        "{func}`",
        "{class}`",
        "{mod}`",
        "{download}`",
    ):
        if role in line:
            return role
    return None


def _register_default_detectors() -> None:
    register_foreign_detector(
        ForeignSyntaxDetector(
            "liquid", "Liquid templates ({% %}, {{ site.|page. }})", _detect_liquid
        )
    )
    register_foreign_detector(
        ForeignSyntaxDetector("hugo_shortcode", "Hugo shortcodes ({{< >}}, {{% %}})", _detect_hugo)
    )
    register_foreign_detector(
        ForeignSyntaxDetector("mdbook_directive", "mdBook directives ({{#...}})", _detect_mdbook)
    )
    register_foreign_detector(
        ForeignSyntaxDetector(
            "mdx_jsx", "MDX ESM imports / JSX components (<Tabs>)", _detect_mdx_jsx
        )
    )
    register_foreign_detector(
        ForeignSyntaxDetector(
            "docsify",
            "Docsify callouts & Kramdown extensions (?>, !>, {::comment})",
            _detect_docsify,
        )
    )
    register_foreign_detector(
        ForeignSyntaxDetector("myst_sphinx", "MyST/Sphinx directives & roles", _detect_myst_sphinx)
    )


_register_default_detectors()


def _strip_inline_code_spans(line: str) -> str:
    """Fast linear removal of inline backtick spans for reduced false-positive scans."""
    if "`" not in line:
        return line
    out: list[str] = []
    i = 0
    n = len(line)
    while i < n:
        if line[i] != "`":
            j = line.find("`", i)
            if j == -1:
                out.append(line[i:])
                break
            out.append(line[i:j])
            i = j
            continue
        run = 1
        while i + run < n and line[i + run] == "`":
            run += 1
        tick = "`" * run
        close = line.find(tick, i + run)
        if close == -1:
            out.append(line[i:])
            break
        i = close + run
    return "".join(out)


def _has_fast_trigger(text: str) -> bool:
    return (
        "{" in text
        or "<Tabs" in text
        or "<TabItem" in text
        or "/>" in text
        or "import " in text
        or "export " in text
        or "?>" in text
        or "!>" in text
        or "| relative_url" in text
        or "| absolute_url" in text
    )


def scan_text_foreign_hits(
    text: str,
    detectors: Sequence[ForeignSyntaxDetector] | None = None,
    *,
    skip_ids: frozenset[str] = frozenset(),
    skip_custom_check: bool = True,
) -> dict[str, tuple[int, int, str, str]]:
    """Scan ``text`` outside fenced/inline code cleanly in ``O(N)``.

    Returns mapping ``det_id -> (hit_count, first_line_1based, first_marker, snippet)``.
    """
    active = list(get_foreign_detectors() if detectors is None else detectors)
    if skip_ids:
        active = [d for d in active if d.id not in skip_ids]
    if not active:
        return {}
    if skip_custom_check and not _has_fast_trigger(text):
        return {}

    counts: dict[str, int] = {}
    first: dict[str, tuple[int, str, str]] = {}

    in_fence = False
    fence_char = ""
    fence_len = 0
    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        s = raw_line.lstrip()
        if s.startswith(("```", "~~~")):
            ch = s[0]
            cnt = 0
            n_s = len(s)
            while cnt < n_s and s[cnt] == ch:
                cnt += 1
            if not in_fence:
                if s.startswith("```{") and "}" in s[4:]:
                    for det in active:
                        if det.id == "myst_sphinx":
                            hit = det.detect(raw_line)
                            if hit is not None:
                                counts[det.id] = counts.get(det.id, 0) + 1
                                first.setdefault(det.id, (line_no, hit, raw_line.strip()[:100]))
                in_fence = True
                fence_char = ch
                fence_len = cnt
                continue
            if ch == fence_char and cnt >= fence_len and not s[cnt:].strip():
                in_fence = False
                fence_char = ""
                fence_len = 0
                continue
        if in_fence:
            continue

        cleaned = _strip_inline_code_spans(raw_line)
        for det in active:
            hit = det.detect(cleaned)
            if hit is not None:
                counts[det.id] = counts.get(det.id, 0) + 1
                first.setdefault(det.id, (line_no, hit, raw_line.strip()[:100]))

    return {
        det_id: (cnt, first[det_id][0], first[det_id][1], first[det_id][2])
        for det_id, cnt in counts.items()
    }


def detect_foreign_syntax_diagnostics(
    body_text: str,
    *,
    page_rel: str,
    body_line_offset: int = 0,
    is_mdx_handled: bool = False,
    skip_mdbook_directive: bool = False,
) -> list[Diagnostic]:
    """Return at most one ``MD2S016`` info diagnostic per page per detected foreign family."""
    skip: set[str] = set()
    if is_mdx_handled:
        skip.add("mdx_jsx")
    if skip_mdbook_directive:
        skip.add("mdbook_directive")

    hits = scan_text_foreign_hits(
        body_text,
        skip_ids=frozenset(skip),
        skip_custom_check=True,
    )
    if not hits:
        return []

    by_id = {d.id: d for d in get_foreign_detectors()}
    out: list[Diagnostic] = []
    for det_id in sorted(hits):
        cnt, first_ln, first_marker, _snip = hits[det_id]
        label = by_id[det_id].label if det_id in by_id else det_id
        extra = f" ({cnt} occurrences)" if cnt > 1 else ""
        out.append(
            Diagnostic(
                level="info",
                code=MD2S016,
                file=page_rel,
                line=first_ln + body_line_offset,
                message=f"Unsupported foreign syntax detected ({label}: {first_marker}){extra}",
                target=det_id,
            )
        )
    return out
