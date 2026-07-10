"""Belief identity: decides when two belief titles mean the same thing.

Prevents belief fragmentation. The canonical synonym map lives in
config/canonical_titles.json so it can grow without code changes.
"""

import json
import re


DEFAULT_MERGE_SIMILARITY = 0.67


class BeliefMatcher:

    STOPWORDS = {
        "a",
        "an",
        "and",
        "for",
        "in",
        "of",
        "the",
        "to",
        "with",
    }

    def __init__(self, canonical_titles=None, merge_similarity=None):
        self.canonical_titles = canonical_titles or {}
        self.merge_similarity = merge_similarity or DEFAULT_MERGE_SIMILARITY

    @classmethod
    def from_file(cls, path, merge_similarity=None):
        try:
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, json.JSONDecodeError):
            data = {}

        canonical = {
            title: set(aliases)
            for title, aliases in data.items()
        }

        return cls(canonical, merge_similarity)

    def canonical_title(self, title):
        normalized = self.normalize(title)

        for canonical, aliases in self.canonical_titles.items():
            if normalized == self.normalize(canonical):
                return canonical

            if normalized in {
                self.normalize(alias)
                for alias in aliases
            }:
                return canonical

        return title.strip()

    def matches(self, candidate, title):
        titles = [candidate.title]
        titles.extend(getattr(candidate, "aliases", []))
        titles.append(self.canonical_title(candidate.title))

        incoming = self.canonical_title(title)

        for existing in titles:
            if self.normalize(existing) == self.normalize(incoming):
                return True

            if self._token_similarity(existing, incoming) >= (
                self.merge_similarity
            ):
                return True

        return False

    def similarity(self, left, right):
        """Public similarity check used by daily reflection merging."""
        if self.normalize(left) == self.normalize(right):
            return 1.0

        return self._token_similarity(left, right)

    def normalize(self, title):
        words = re.findall(r"[a-z0-9]+", title.lower())

        return " ".join(
            word
            for word in words
            if word not in self.STOPWORDS
        )

    def _token_similarity(self, left, right):
        left_tokens = set(self.normalize(left).split())
        right_tokens = set(self.normalize(right).split())

        if len(left_tokens) < 2 or len(right_tokens) < 2:
            return 0

        overlap = left_tokens.intersection(right_tokens)
        union = left_tokens.union(right_tokens)

        if not union:
            return 0

        return len(overlap) / len(union)
