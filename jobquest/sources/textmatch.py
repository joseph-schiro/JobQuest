"""Lightweight title/keyword matching shared by sources and the prefilter."""

from __future__ import annotations

import re

STOPWORDS = {
    "and", "the", "for", "with", "of", "in", "to", "a", "an", "or", "at", "on",
    "sr", "jr", "senior", "junior", "lead", "principal", "staff", "mid", "level",
    "i", "ii", "iii", "iv", "remote", "hybrid", "contract", "full", "time", "part",
}  # fmt: skip

_WORD_RE = re.compile(r"[a-z0-9][a-z0-9+#.\-/]*")


def words(text: str) -> list[str]:
    """The meaningful words, in order: lowercased, crudely singular, without levels and filler."""
    out = []
    for word in _WORD_RE.findall(text.lower()):
        word = word.strip(".-/")
        if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]  # crude singular: systems→system, engineers→engineer
        if word and word not in STOPWORDS:
            out.append(word)
    return out


def tokens(text: str) -> set[str]:
    return set(words(text))


def title_similarity(title: str, term: str) -> float:
    """Fraction of the search term's meaningful words present in the title (0..1)."""
    want = tokens(re.sub(r"\(.*?\)", " ", term))  # "Systems Engineer (DoD)" → "Systems Engineer"
    if not want:
        return 0.0
    return len(want & tokens(title)) / len(want)


def best_title_match(title: str, terms: list[str]) -> float:
    return max((title_similarity(title, t) for t in terms), default=0.0)


def contains_phrase(text: str, phrase: str) -> bool:
    phrase = phrase.strip().lower()
    if not phrase:
        return False
    return re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", text.lower()) is not None


def relevant(title: str, terms: list[str], threshold: float = 0.5) -> bool:
    """Loose relevance gate for sources that return everything (RemoteOK, company boards)."""
    return best_title_match(title, terms) >= threshold
