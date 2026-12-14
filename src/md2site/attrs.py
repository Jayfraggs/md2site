"""Bounded, ReDoS-free attribute list parser and security allowlist sanitizer."""

from __future__ import annotations

from dataclasses import dataclass

MAX_ATTR_LIST_BYTES = 2048

# Always blocked regardless of user-configured attr_allowlist (PRD / Prompt 32 safety contract).
BLOCKED_ATTR_NAMES: frozenset[str] = frozenset(
    {
        "style",
        "srcdoc",
        "href",
        "src",
        "formaction",
        "action",
        "xmlns",
        "xlink:href",
        "form",
        "background",
        "poster",
    }
)

_ALIGN_VALUES = frozenset({"left", "right", "center", "justify"})
BADGE_VARIANTS: frozenset[str] = frozenset(
    {"neutral", "info", "success", "warning", "danger", "accent"}
)


def normalize_badge_classes(classes: tuple[str, ...]) -> tuple[str, ...]:
    """Normalize ``.badge`` + optional variant into ``('badge', 'badge-VARIANT', ...)``."""
    if "badge" not in classes:
        return classes
    variant: str | None = None
    for cls_name in classes:
        if cls_name in BADGE_VARIANTS:
            variant = cls_name
            break
        if cls_name.startswith("badge-") and cls_name[6:] in BADGE_VARIANTS:
            variant = cls_name[6:]
            break
    if variant is None:
        variant = "neutral"
    out: list[str] = ["badge", f"badge-{variant}"]
    for cls_name in classes:
        if cls_name in ("badge", variant, f"badge-{variant}"):
            continue
        if cls_name not in out:
            out.append(cls_name)
    return tuple(out)


@dataclass(frozen=True)
class ParsedAttrList:
    """Raw syntactically valid attribute list before allowlist filtering."""

    raw: str
    attr_id: str | None
    classes: tuple[str, ...]
    attrs: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class SanitizedAttrs:
    """Sanitized attributes ready to apply to HTML tokens plus dropped-attribute info."""

    attr_id: str | None
    classes: tuple[str, ...]
    attrs: tuple[tuple[str, str], ...]
    dropped: tuple[tuple[str, str], ...]


def is_valid_id(value: str) -> bool:
    """Return True if ``value`` matches ``[A-Za-z0-9_:.-]+``."""
    return bool(value) and all(
        ch.isascii() and (ch.isalnum() or ch in ("_", ":", ".", "-")) for ch in value
    )


def is_valid_class(value: str) -> bool:
    """Return True if ``value`` matches ``[A-Za-z0-9_-]+``."""
    return bool(value) and all(ch.isascii() and (ch.isalnum() or ch in ("_", "-")) for ch in value)


def _is_valid_attr_key(key: str) -> bool:
    if not key:
        return False
    first = key[0]
    if not (first.isascii() and (first.isalpha() or first in ("_", ":"))):
        return False
    return all(ch.isascii() and (ch.isalnum() or ch in ("_", ":", ".", "-")) for ch in key[1:])


def is_blocked_attr_name(name: str) -> bool:
    """Return True if ``name`` is unconditionally forbidden."""
    low = name.lower()
    return low in BLOCKED_ATTR_NAMES or low.startswith("on") or low.startswith("xmlns:")


def is_allowlisted(name: str, allowlist: tuple[str, ...] | frozenset[str]) -> bool:
    """Check whether ``name`` is permitted by ``allowlist`` and not unconditionally blocked."""
    low = name.lower()
    if is_blocked_attr_name(low):
        return False
    for raw_pat in allowlist:
        pat = raw_pat.lower()
        if not pat:
            continue
        if pat.endswith("*"):
            if low.startswith(pat[:-1]):
                return True
        elif low == pat:
            return True
    return False


def has_odd_trailing_backslashes(text: str, pos: int) -> bool:
    """Return True if ``text[:pos]`` ends with an odd number of backslashes."""
    count = 0
    idx = pos - 1
    while idx >= 0 and text[idx] == "\\":
        count += 1
        idx -= 1
    return (count % 2) == 1


def _find_matching_brace(text: str, start: int) -> int:
    """Find the closing ``}`` for an attr list opening at ``start``, bounded by 2 KB."""
    n = len(text)
    if start >= n or text[start] != "{":
        return -1
    limit = min(n, start + MAX_ATTR_LIST_BYTES)
    i = start + 1
    in_quote: str | None = None
    escaped = False
    while i < limit:
        ch = text[i]
        if in_quote is not None:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == in_quote:
                in_quote = None
            i += 1
            continue
        if ch in ('"', "'"):
            in_quote = ch
        elif ch == "}":
            return i
        elif ch == "{":
            # Nested unquoted '{' cannot appear inside an attr list token
            return -1
        i += 1
    return -1


find_matching_brace = _find_matching_brace


def parse_attr_list(raw: str) -> ParsedAttrList | None:
    """Parse ``{ ... }`` or ``{: ... }`` into ``ParsedAttrList``, or ``None`` if invalid."""
    if not raw or not (raw.startswith("{") and raw.endswith("}")):
        return None
    if len(raw.encode("utf-8")) > MAX_ATTR_LIST_BYTES:
        return None

    inner = raw[1:-1]
    if inner.startswith(":"):
        inner = inner[1:]

    n = len(inner)
    i = 0
    attr_id: str | None = None
    classes: list[str] = []
    attrs: list[tuple[str, str]] = []
    seen_token = False

    while i < n:
        while i < n and inner[i] in (" ", "\t", "\r", "\n"):
            i += 1
        if i >= n:
            break
        seen_token = True
        ch = inner[i]

        if ch == "#":
            i += 1
            start = i
            while i < n and inner[i] not in (" ", "\t", "\r", "\n"):
                i += 1
            ident = inner[start:i]
            if not is_valid_id(ident):
                return None
            attr_id = ident
            continue

        if ch == ".":
            i += 1
            start = i
            while i < n and inner[i] not in (" ", "\t", "\r", "\n"):
                i += 1
            cls_name = inner[start:i]
            if not is_valid_class(cls_name):
                return None
            classes.append(cls_name)
            continue

        # Key or key=value token
        key_start = i
        while i < n and inner[i] not in (" ", "\t", "\r", "\n", "="):
            i += 1
        key = inner[key_start:i]
        if not _is_valid_attr_key(key):
            return None

        if i >= n or inner[i] in (" ", "\t", "\r", "\n"):
            if key.lower() in ("id", "class"):
                return None
            attrs.append((key, ""))
            continue

        # Must be '='
        i += 1
        if i >= n or inner[i] in (" ", "\t", "\r", "\n"):
            return None

        if inner[i] in ('"', "'"):
            quote = inner[i]
            i += 1
            val_chars: list[str] = []
            closed = False
            while i < n:
                vc = inner[i]
                if vc == "\\" and i + 1 < n:
                    nxt = inner[i + 1]
                    if nxt == "n":
                        val_chars.append("\n")
                    elif nxt == "t":
                        val_chars.append("\t")
                    else:
                        val_chars.append(nxt)
                    i += 2
                    continue
                if vc == quote:
                    i += 1
                    closed = True
                    break
                val_chars.append(vc)
                i += 1
            if not closed:
                return None
            if i < n and inner[i] not in (" ", "\t", "\r", "\n"):
                return None
            val = "".join(val_chars)
        else:
            val_start = i
            while i < n and inner[i] not in (" ", "\t", "\r", "\n"):
                if inner[i] in ('"', "'", "{", "}"):
                    return None
                i += 1
            val = inner[val_start:i]
            if not val:
                return None

        low_key = key.lower()
        if low_key == "id":
            attr_id = val
        elif low_key == "class":
            for part in val.split():
                classes.append(part)
        else:
            attrs.append((key, val))

    if not seen_token:
        return None

    return ParsedAttrList(
        raw=raw,
        attr_id=attr_id,
        classes=tuple(classes),
        attrs=tuple(attrs),
    )


def parse_leading_attr_list(text: str) -> tuple[ParsedAttrList, int] | None:
    """Parse an attr list at index 0 of ``text``. Returns ``(parsed, end_idx)`` or ``None``."""
    if not text.startswith("{"):
        return None
    end_brace = _find_matching_brace(text, 0)
    if end_brace == -1:
        return None
    parsed = parse_attr_list(text[: end_brace + 1])
    if parsed is None:
        return None
    return parsed, end_brace + 1


def parse_trailing_attr_list(
    text: str, *, raw_check_text: str | None = None
) -> tuple[str, ParsedAttrList] | None:
    """Parse a trailing unescaped attr list from ``text``. Returns ``(prefix, parsed)``."""
    trimmed = text.rstrip(" \t")
    if not trimmed.endswith("}"):
        return None
    end_pos = len(trimmed) - 1
    window_start = max(0, end_pos + 1 - MAX_ATTR_LIST_BYTES)

    # Scan candidate '{' positions in the bounded trailing window (O(1) <= 2048 chars).
    for idx in range(window_start, end_pos):
        if trimmed[idx] != "{":
            continue
        if trimmed[idx + 1] == "{":
            continue
        if has_odd_trailing_backslashes(trimmed, idx):
            continue
        candidate = trimmed[idx : end_pos + 1]
        if raw_check_text is not None:
            raw_trim = raw_check_text.rstrip(" \t")
            pos_in_raw = len(raw_trim) - len(candidate)
            if (
                pos_in_raw >= 0
                and raw_trim.endswith(candidate)
                and has_odd_trailing_backslashes(raw_trim, pos_in_raw)
            ):
                continue
        parsed = parse_attr_list(candidate)
        if parsed is not None:
            return trimmed[:idx], parsed
    return None


def sanitize_attr_list(
    parsed: ParsedAttrList,
    allowlist: tuple[str, ...] | frozenset[str],
) -> SanitizedAttrs:
    """Filter ``parsed`` attributes against safety blocks and ``allowlist``."""
    dropped: list[tuple[str, str]] = []
    out_id: str | None = None
    out_classes: list[str] = []
    out_attrs: list[tuple[str, str]] = []

    if parsed.attr_id is not None:
        if not is_allowlisted("id", allowlist):
            dropped.append(("id", "Attribute 'id' is not in attr_allowlist"))
        elif not is_valid_id(parsed.attr_id):
            dropped.append(("id", f"Invalid attribute id {parsed.attr_id!r}"))
        else:
            out_id = parsed.attr_id

    if parsed.classes:
        if not is_allowlisted("class", allowlist):
            dropped.append(("class", "Attribute 'class' is not in attr_allowlist"))
        else:
            for cls_name in parsed.classes:
                if is_valid_class(cls_name):
                    if cls_name not in out_classes:
                        out_classes.append(cls_name)
                else:
                    dropped.append(("class", f"Invalid CSS class token {cls_name!r}"))

    attr_map: dict[str, str] = {}
    attr_order: list[str] = []
    for raw_key, raw_val in parsed.attrs:
        low = raw_key.lower()
        if is_blocked_attr_name(low):
            dropped.append((raw_key, f"Blocked unsafe attribute '{raw_key}'"))
            continue
        if not is_allowlisted(low, allowlist):
            dropped.append((raw_key, f"Attribute '{raw_key}' is not in attr_allowlist"))
            continue
        if low == "align":
            align_val = raw_val.lower()
            if align_val in _ALIGN_VALUES:
                align_cls = f"md-align-{align_val}"
                if align_cls not in out_classes:
                    out_classes.append(align_cls)
            else:
                dropped.append((raw_key, f"Unsupported align value {raw_val!r}"))
            continue
        if low not in attr_map:
            attr_order.append(low)
        attr_map[low] = raw_val

    if attr_map.get("target", "").lower() == "_blank":
        existing_rel = attr_map.get("rel", "")
        rel_tokens = [tok for tok in existing_rel.split() if tok]
        if "noopener" not in rel_tokens:
            rel_tokens.append("noopener")
        if "rel" not in attr_map:
            attr_order.append("rel")
        attr_map["rel"] = " ".join(rel_tokens)

    for key in attr_order:
        out_attrs.append((key, attr_map[key]))

    return SanitizedAttrs(
        attr_id=out_id,
        classes=tuple(out_classes),
        attrs=tuple(out_attrs),
        dropped=tuple(dropped),
    )


def apply_sanitized_attrs(
    token: object,
    sanitized: SanitizedAttrs,
    *,
    set_id: bool = True,
    classes_only: bool = False,
) -> None:
    """Apply sanitized attributes cleanly onto a markdown-it ``Token``."""
    # token is markdown_it.token.Token; kept duck-typed to avoid extra import weight.
    if sanitized.classes:
        for cls_name in sanitized.classes:
            token.attrJoin("class", cls_name)  # type: ignore[attr-defined]
    if classes_only:
        return
    if set_id and sanitized.attr_id is not None:
        token.attrSet("id", sanitized.attr_id)  # type: ignore[attr-defined]
    for key, val in sanitized.attrs:
        if key == "class":
            for part in val.split():
                token.attrJoin("class", part)  # type: ignore[attr-defined]
        else:
            token.attrSet(key, val)  # type: ignore[attr-defined]
