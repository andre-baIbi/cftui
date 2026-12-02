"""Local fuzzy filtering (no network). Subsequence matches rank first, like fzf."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from rapidfuzz import fuzz


def _subsequence_score(query: str, text: str) -> float | None:
    """Score a subsequence match; contiguous and early matches score higher."""
    pos = -1
    gaps = 0
    first = -1
    for ch in query:
        nxt = text.find(ch, pos + 1)
        if nxt < 0:
            return None
        if first < 0:
            first = nxt
        elif nxt != pos + 1:
            gaps += 1
        pos = nxt
    return 1000.0 - gaps * 20 - first * 2 - (len(text) - len(query)) * 0.5


def fuzzy_filter[T](query: str, items: Sequence[T], key: Callable[[T], str]) -> list[T]:
    """Exact substring matches first; fuzzy matching only when no item contains *query*."""
    query = query.strip().lower()
    if not query:
        return list(items)
    texts = [key(item).lower() for item in items]
    exact = [(text.find(query), len(text), i) for i, text in enumerate(texts) if query in text]
    if exact:
        return [items[i] for _, _, i in sorted(exact)]
    scored: list[tuple[float, int, T]] = []
    for index, item in enumerate(items):
        text = key(item).lower()
        sub = _subsequence_score(query, text)
        if sub is not None:
            scored.append((sub, index, item))
            continue
        ratio = fuzz.partial_ratio(query, text)
        if ratio >= 80:
            scored.append((ratio, index, item))
    scored.sort(key=lambda entry: (-entry[0], entry[1]))
    return [item for _, _, item in scored]


def closest(word: str, candidates: Sequence[str]) -> str | None:
    best: tuple[float, str] | None = None
    for candidate in candidates:
        score = fuzz.ratio(word, candidate)
        if best is None or score > best[0]:
            best = (score, candidate)
    return best[1] if best and best[0] >= 50 else None
