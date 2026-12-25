"""Find where a call really talks about a topic, by reading its sentences (no AI).

The AI lists each call's main topics separately, so a topic missing from one list may still have been
discussed on that call. These helpers check the transcript itself before anything is called new or dropped,
and measure airtime from the sentences about a topic rather than whole speeches that touch on it.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from ei.transcripts import Turn

# Words that say nothing about which topic it is.
_GENERIC = frozenset(
    [
        "a",
        "an",
        "and",
        "as",
        "at",
        "by",
        "for",
        "from",
        "in",
        "into",
        "its",
        "of",
        "on",
        "or",
        "our",
        "the",
        "their",
        "to",
        "vs",
        "with",
        "adoption",
        "business",
        "commentary",
        "company",
        "companies",
        "cost",
        "costs",
        "demand",
        "discussion",
        "drivers",
        "environment",
        "expansion",
        "features",
        "growth",
        "health",
        "impact",
        "initiatives",
        "investment",
        "investments",
        "launch",
        "launches",
        "lineup",
        "momentum",
        "new",
        "outlook",
        "overall",
        "overview",
        "performance",
        "plans",
        "product",
        "products",
        "progress",
        "quarter",
        "record",
        "results",
        "revenue",
        "revenues",
        "sales",
        "strategy",
        "strength",
        "strong",
        "trend",
        "trends",
        "update",
        "updates",
        "weak",
        "weakness",
        "year",
    ]
)

Chunk = tuple[str, ...]


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", re.sub(r"['’]s\b", "", text.lower()))


def topic_chunks(label: str, company: str = "") -> list[Chunk]:
    """'Memory costs and gross margin' -> [('memory',), ('gross', 'margin')]."""
    skip = set(_words(company))
    out: list[Chunk] = []
    for part in re.split(r"\band\b|[,&/;:()]", label.lower()):
        words = tuple(w for w in _words(part) if w not in _GENERIC and w not in skip)
        if words and words not in out:
            out.append(words)
    return out


def _same(term: str, word: str) -> bool:
    """Same word allowing for endings: constraint/constrained, memory/memories. Short words must match exactly."""
    if term == word or term + "s" == word or term == word + "s":
        return True
    return len(term) > 5 and len(word) > 5 and word.startswith(term[: max(5, len(term) - 3)])


def _has(term: str, words: Iterable[str]) -> bool:
    return any(_same(term, w) for w in words)


def sentences(turns: list[Turn], parsed_turns: list[dict[str, Any]]) -> list[tuple[int, str]]:
    """(turn number, sentence) for everyone except the operator."""
    return [
        (i, s.strip())
        for i, (t, row) in enumerate(zip(turns, parsed_turns, strict=True))
        if row.get("role") != "operator"
        for s in re.split(r"(?<=[.!?])\s+", t.content)
        if s.strip()
    ]


def about(chunks: list[Chunk], sents: list[tuple[int, str]], loose: bool = False) -> list[tuple[int, str]]:
    """Sentences on the topic: all the words of any one chunk, or with `loose` any single word."""
    test = any if loose else all
    hits = []
    for i, s in sents:
        words = set(_words(s))
        if any(test(_has(t, words) for t in c) for c in chunks):
            hits.append((i, s))
    return hits


def share(hits: list[tuple[int, str]], sents: list[tuple[int, str]]) -> float:
    total = sum(len(_words(s)) for _, s in sents) or 1
    return sum(len(_words(s)) for _, s in hits) / total


def mention_item(
    label: str, chunks: list[Chunk], hits: list[tuple[int, str]], parsed_turns: list[dict[str, Any]]
) -> dict[str, Any]:
    """The clearest sentence (an executive's, with a figure if there is one), word for word, shaped like a topic so the app can show it in context."""

    def score(hit: tuple[int, str]) -> tuple[bool, int, bool, int]:
        words = set(_words(hit[1]))
        matched = sum(_has(t, words) for c in chunks for t in c)
        return (
            parsed_turns[hit[0]].get("role") != "analyst",
            matched,
            bool(re.search(r"\d", hit[1])),
            -abs(len(words) - 18),
        )

    turn, quote = max(hits, key=score)
    row = parsed_turns[turn]
    return {
        "label": label,
        "summary": "Mentioned on this call, but not one of its main topics.",
        "quote": quote,
        "turn": turn,
        "turns": sorted({i for i, _ in hits}),
        "speaker": row.get("speaker", ""),
        "role": row.get("role", "unknown"),
        "section": row.get("section", "prepared"),
        "mention_only": True,
    }
