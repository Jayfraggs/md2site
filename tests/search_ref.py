"""Python reference implementation of md2site client-side search scoring."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_WORD_RE = re.compile(r"\w+", re.UNICODE)


@dataclass(frozen=True, slots=True)
class _WordOffset:
    word: str
    index: int


@dataclass(frozen=True, slots=True)
class _PrefixHit:
    exact: bool
    word_index: int
    char_index: int


def tokenize(text: str) -> list[str]:
    """Tokenize ``text`` identically to ``search.js`` (lowercase Unicode word tokens)."""
    if not text:
        return []
    return _WORD_RE.findall(str(text).lower())


def _extract_words_with_offsets(text: str) -> list[_WordOffset]:
    if not text:
        return []
    return [
        _WordOffset(word=match.group(0).lower(), index=match.start())
        for match in _WORD_RE.finditer(text)
    ]


def _find_prefix_match(words: list[_WordOffset], token: str) -> _PrefixHit | None:
    best: _PrefixHit | None = None
    for idx, item in enumerate(words):
        w = item.word
        if w.startswith(token):
            exact = w == token
            if (
                best is None
                or (exact and not best.exact)
                or (exact == best.exact and idx == 0 and best.word_index > 0)
            ):
                best = _PrefixHit(exact=exact, word_index=idx, char_index=item.index)
    return best


def search_entries(
    entries: list[dict[str, Any]],
    query: str,
    *,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Score and rank search index entries identically to ``search.js``."""
    tokens = tokenize(query)
    if not tokens or not entries:
        return []

    results: list[dict[str, Any]] = []
    for entry in entries:
        title_words = _extract_words_with_offsets(entry.get("t") or "")
        body_words = _extract_words_with_offsets(entry.get("b") or "")
        heading_sets = [
            {
                "text": h[0] or "",
                "id": h[1] or "",
                "words": _extract_words_with_offsets(h[0] or ""),
            }
            for h in (entry.get("h") or [])
        ]

        all_matched = True
        score = 0.0
        title_score = 0.0
        best_heading: dict[str, Any] | None = None
        best_heading_score = 0.0
        first_body_char = -1

        for tok in tokens:
            matched_anywhere = False

            title_hit = _find_prefix_match(title_words, tok)
            if title_hit is not None:
                matched_anywhere = True
                t_pts = (
                    100 + (25 if title_hit.word_index == 0 else 10) + (15 if title_hit.exact else 0)
                )
                score += t_pts
                title_score += t_pts

            tok_best_heading: dict[str, Any] | None = None
            tok_best_heading_pts = 0.0
            for hset in heading_sets:
                h_hit = _find_prefix_match(hset["words"], tok)
                if h_hit is not None:
                    matched_anywhere = True
                    h_pts = 30 + (10 if h_hit.word_index == 0 else 5) + (5 if h_hit.exact else 0)
                    if h_pts > tok_best_heading_pts:
                        tok_best_heading_pts = h_pts
                        tok_best_heading = hset

            if tok_best_heading is not None:
                score += tok_best_heading_pts
                if tok_best_heading_pts > best_heading_score:
                    best_heading_score = tok_best_heading_pts
                    best_heading = tok_best_heading

            body_hit = _find_prefix_match(body_words, tok)
            if body_hit is not None:
                matched_anywhere = True
                score += 5 + (3 if body_hit.exact else 0)
                if first_body_char == -1 or body_hit.char_index < first_body_char:
                    first_body_char = body_hit.char_index

            tags = entry.get("k") or []
            if tags:
                tag_matched = False
                for tag in tags:
                    k_hit = _find_prefix_match(_extract_words_with_offsets(tag), tok)
                    if k_hit is not None:
                        tag_matched = True
                        score += 25 + (10 if k_hit.exact else 0)
                        break
                if tag_matched:
                    matched_anywhere = True

            if not matched_anywhere:
                all_matched = False
                break

        if not all_matched:
            continue

        url = entry.get("u") or ""
        score += 2.0 / (1.0 + len(url) / 20.0)
        target_url = url
        heading_label = None
        if best_heading is not None and best_heading["id"] and title_score == 0:
            target_url = f"{url}#{best_heading['id']}"
            heading_label = best_heading["text"]

        results.append(
            {
                "entry": entry,
                "url": target_url,
                "headingLabel": heading_label,
                "bodyOffset": first_body_char,
                "score": score,
                "tokens": tokens,
            }
        )

    results.sort(key=lambda item: (-item["score"], item["entry"].get("u") or ""))
    return results[:limit]
