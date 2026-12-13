"""Rank local passages using exact provision matching and BM25."""

import re
from collections import Counter
from dataclasses import dataclass
from math import log1p
from unicodedata import normalize

from .models import Passage

STOP_WORDS = {"a", "an", "and", "the", "of", "to", "in", "from", "this", "for", "is"}
WORDS = re.compile(r"[^\W_]+")
PROVISIONS = re.compile(r"(?:\b(?:sections?|sec\.?|s\.)|§{1,2})\s*(\d+[a-z]?(?:\s*\(\s*[a-z0-9]+\s*\))*)")
PASSAGE_IDS = re.compile(r"\b[a-z]+(?:-[a-z0-9]+){2,}\b")
TERM_SATURATION = 1.5
LENGTH_WEIGHT = 0.75


def words(text: str) -> list[str]:
    normalized = normalize("NFKC", text).casefold()
    return [word for word in WORDS.findall(normalized) if word not in STOP_WORDS]


def tokens(text: str) -> set[str]:
    return set(words(text))


def provisions(text: str) -> set[str]:
    return {"".join(reference.split()) for reference in PROVISIONS.findall(normalize("NFKC", text).casefold())}


@dataclass(frozen=True, slots=True)
class IndexedPassage:
    passage: Passage
    terms: Counter[str]
    length: int
    provisions: set[str]


class PassageIndex:
    """Build a search index once for the evidence available to a chapter."""

    def __init__(self, passages: list[Passage]):
        self.passages = {passage.id: passage for passage in passages}
        self._entries = []
        document_frequency: Counter[str] = Counter()
        for passage in passages:
            terms = Counter(words(f"{passage.excerpt} {passage.locator}"))
            self._entries.append(IndexedPassage(passage, terms, terms.total(), provisions(passage.locator)))
            document_frequency.update(terms.keys())
        count = len(self._entries)
        self._average_length = sum(entry.length for entry in self._entries) / max(count, 1) or 1
        self._idf = {
            term: log1p((count - frequency + 0.5) / (frequency + 0.5))
            for term, frequency in document_frequency.items()
        }

    def search(self, query: str, limit: int = 3) -> list[Passage]:
        if limit <= 0:
            return []
        normalized = normalize("NFKC", query).strip().casefold()
        requested_provisions = provisions(normalized)
        requested_ids = set(PASSAGE_IDS.findall(normalized))
        # A standalone locator is a lookup. Its section number alone cannot
        # support a neighboring subsection when the requested one is absent.
        locator = normalized.rstrip(".").rstrip()
        provision_lookup = PROVISIONS.fullmatch(locator) is not None
        id_lookup = PASSAGE_IDS.fullmatch(locator) is not None and any(c.isdigit() for c in locator)
        query_terms = sorted(tokens(normalized))
        hits = []
        for entry in self._entries:
            exact_id = entry.passage.id.casefold() in requested_ids
            exact_provision = bool(requested_provisions & entry.provisions)
            if id_lookup and not exact_id:
                continue
            if provision_lookup and not exact_provision:
                # A parent section can be evidenced by its indexed subsections.
                if not any(ref.startswith(parent + "(") for ref in entry.provisions for parent in requested_provisions):
                    continue
            length_scale = TERM_SATURATION * (
                1 - LENGTH_WEIGHT + LENGTH_WEIGHT * entry.length / self._average_length
            )
            score = 0.0
            for term in query_terms:
                frequency = entry.terms[term]
                if frequency:
                    score += self._idf[term] * frequency * (TERM_SATURATION + 1) / (frequency + length_scale)
            if exact_id or exact_provision or score:
                key = (-int(exact_id), -int(exact_provision), -score, entry.passage.id)
                hits.append((key, entry.passage))
        hits.sort(key=lambda hit: hit[0])
        return [passage for _, passage in hits[:limit]]


def search(query: str, passages: list[Passage], limit: int = 3) -> list[Passage]:
    """Search a corpus directly when only one query is needed."""
    return PassageIndex(passages).search(query, limit)
