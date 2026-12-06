"""GitHub-compatible heading anchor slugification utilities."""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable


def _base_slug(text: str) -> str:
    """Convert heading text into a base GitHub-style anchor slug."""
    normalized = text.strip().lower().replace("\t", " ")
    chars: list[str] = []
    for ch in normalized:
        if ch in ("-", "_", " "):
            chars.append(ch)
            continue
        cat = unicodedata.category(ch)
        if cat and cat[0] in ("L", "N", "M"):
            chars.append(ch)
    slug = "".join(chars).strip().replace(" ", "-")
    return slug or "section"


class Slugger:
    """Stateful per-document slug generator ensuring unique heading IDs."""

    def __init__(self, reserved: Iterable[str] = ()) -> None:
        self._used: set[str] = set(reserved)
        self._counts: dict[str, int] = {}

    def slug(self, text: str) -> str:
        """Generate a unique GitHub-compatible slug for ``text``."""
        base = _base_slug(text)
        count = self._counts.get(base, 0)
        candidate = base if count == 0 else f"{base}-{count}"
        while candidate in self._used:
            count += 1
            candidate = f"{base}-{count}"
        self._counts[base] = count + 1
        self._used.add(candidate)
        return candidate
