"""Semantic retrieval: memories found by meaning, not just keywords.

"What sports do I play?" finds the Badminton belief even though the
word "sports" never appeared. An embed function (Ollama's
nomic-embed-text by default) turns texts into vectors; ranking is
cosine similarity plus the same type bias as keyword retrieval
(beliefs > candidates > observations/episodes > experiences).

Resilient by design: vectors are cached in the store so each text is
embedded once, keyword results are always merged in (exact words still
win), and ANY embedding failure falls back to pure keyword retrieval —
if the embedding model isn't installed, Aegis simply works as before.
"""

import hashlib
import json
import math

from aegis.memory.retrieval import KeywordRetriever, Retriever

MIN_SIMILARITY = 0.35
SEMANTIC_SCALE = 10


def cosine(left, right):
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))

    if not left_norm or not right_norm:
        return 0.0

    return dot / (left_norm * right_norm)


class EmbeddingRetriever(Retriever):

    TYPE_BIAS = {
        "stable_belief": 3,
        "candidate_belief": 2,
        "observation": 1,
        "episode": 1,
        "experience": 0,
    }

    def __init__(self, embed_fn, store=None, fallback=None):
        self.embed_fn = embed_fn
        self.store = store
        self.fallback = fallback or KeywordRetriever()
        self._down = False  # circuit breaker: one failure per session

    def retrieve(self, query, knowledge, limit=6):
        keyword_results = self.fallback.retrieve(
            query, knowledge, limit
        )

        if self._down:
            return keyword_results

        try:
            semantic_results = self._semantic(query, knowledge, limit)
        except Exception:
            # Embedding server unreachable — don't retry every turn.
            self._down = True
            return keyword_results

        return self._merge(
            keyword_results, semantic_results, limit
        )

    # -- semantic ranking ---------------------------------------------------

    def _semantic(self, query, knowledge, limit):
        entries = self._entries(knowledge)

        if not entries:
            return []

        query_vector = self._embed_one(query)
        results = []

        for entry, text in entries:
            vector = self._embed_one(text)
            similarity = cosine(query_vector, vector)

            if similarity < MIN_SIMILARITY:
                continue

            entry = dict(entry)
            entry["score"] = round(
                similarity * SEMANTIC_SCALE
                + self.TYPE_BIAS.get(entry["type"], 0),
                2,
            )
            results.append(entry)

        results.sort(key=lambda item: item["score"], reverse=True)
        return results[:limit]

    def _entries(self, knowledge):
        """(result-dict, embeddable-text) pairs for every memory."""
        entries = []

        for belief in knowledge.semantic.beliefs:
            if belief.status == "retracted":
                continue

            entries.append(
                (
                    {
                        "type": "stable_belief",
                        "title": belief.title,
                        "summary": belief.understanding,
                        "confidence": belief.confidence,
                        "evidence_count": len(belief.evidence),
                    },
                    f"{belief.title}. {belief.understanding}",
                )
            )

        for candidate in knowledge.active_candidates():
            entries.append(
                (
                    {
                        "type": "candidate_belief",
                        "title": candidate.title,
                        "summary": candidate.understanding,
                        "confidence": candidate.confidence,
                        "evidence_count": len(candidate.evidence),
                    },
                    f"{candidate.title}. {candidate.understanding}",
                )
            )

        for observation in knowledge.working.observations[-30:]:
            entries.append(
                (
                    {
                        "type": "observation",
                        "title": observation.analysis.topic,
                        "summary": observation.analysis.summary,
                        "confidence": observation.analysis.confidence,
                        "evidence_count": 1,
                    },
                    f"{observation.analysis.topic}. "
                    f"{observation.analysis.summary}",
                )
            )

        for episode in knowledge.episodic.episodes:
            entries.append(
                (
                    {
                        "type": "episode",
                        "title": f"Session on {episode['date']}",
                        "summary": episode["summary"],
                        "confidence": 0,
                        "evidence_count": episode.get(
                            "experience_count", 1
                        ),
                    },
                    episode["summary"],
                )
            )

        for experience in knowledge.working.experiences[-30:]:
            entries.append(
                (
                    {
                        "type": "experience",
                        "title": experience.source,
                        "summary": experience.content,
                        "confidence": 0,
                        "evidence_count": 1,
                    },
                    experience.content,
                )
            )

        return entries

    # -- embedding with cache ---------------------------------------------------

    def _embed_one(self, text):
        cached = self._cache_get(text)

        if cached is not None:
            return cached

        vector = self.embed_fn(text)
        self._cache_put(text, vector)
        return vector

    def _cache_get(self, text):
        if self.store is None:
            return None

        return self.store.get_embedding(self._hash(text))

    def _cache_put(self, text, vector):
        if self.store is not None:
            self.store.put_embedding(self._hash(text), vector)

    @staticmethod
    def _hash(text):
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    # -- merging ----------------------------------------------------------------

    def _merge(self, keyword_results, semantic_results, limit):
        """Union by (type, title); a memory found both ways keeps its
        higher score."""
        merged = {}

        for result in keyword_results + semantic_results:
            marker = (result["type"], result["title"])

            if (
                marker not in merged
                or result["score"] > merged[marker]["score"]
            ):
                merged[marker] = result

        results = sorted(
            merged.values(),
            key=lambda item: item["score"],
            reverse=True,
        )
        return results[:limit]


def make_ollama_embedder(model="nomic-embed-text"):
    """Returns an embed function backed by the local Ollama server.
    Raises on call when the server or model is unavailable — the
    retriever catches that and falls back to keywords."""
    import ollama

    client = ollama.Client()

    def embed(text):
        response = client.embed(model=model, input=text)
        return response["embeddings"][0]

    return embed
