"""Semantic retrieval: meaning matches, caching, and the keyword
fallback that keeps Aegis working when embeddings are unavailable."""

import pytest

from aegis.core.models import Belief
from aegis.memory.embedding_retriever import EmbeddingRetriever

SPORT_WORDS = {"sports", "sport", "badminton", "tennis", "active"}
MUSIC_WORDS = {"music", "guitar", "instrument", "songs"}


def fake_embed(text):
    """Deterministic 'semantic' vectors: cluster by topic words."""
    lowered = text.lower()
    sport = sum(word in lowered for word in SPORT_WORDS)
    music = sum(word in lowered for word in MUSIC_WORDS)
    other = 1 if not sport and not music else 0
    return [float(sport), float(music), float(other)]


class CountingEmbedder:
    def __init__(self):
        self.calls = 0

    def __call__(self, text):
        self.calls += 1
        return fake_embed(text)


def failing_embed(text):
    raise ConnectionError("no embedding server")


@pytest.fixture
def stocked(knowledge):
    badminton = Belief(
        "Gavin's Interest: Badminton",
        "Gavin plays badminton twice a week and loves it",
        100,
    )
    guitar = Belief(
        "Gavin's Interest: Guitar",
        "Gavin plays guitar and writes songs",
        100,
    )
    knowledge.add_belief(badminton)
    knowledge.add_belief(guitar)
    return knowledge


def test_semantic_match_without_keyword_overlap(stocked):
    retriever = EmbeddingRetriever(fake_embed)

    results = retriever.retrieve("what sports do I play?", stocked)

    assert results
    assert results[0]["title"] == "Gavin's Interest: Badminton"


def test_music_query_finds_guitar(stocked):
    retriever = EmbeddingRetriever(fake_embed)

    results = retriever.retrieve(
        "tell me about my music hobby", stocked
    )

    assert results[0]["title"] == "Gavin's Interest: Guitar"


def test_fallback_on_embedding_failure(stocked):
    retriever = EmbeddingRetriever(failing_embed)

    results = retriever.retrieve("badminton", stocked)

    # Keyword retrieval still finds the exact word.
    assert any("Badminton" in r["title"] for r in results)


def test_retracted_beliefs_excluded(stocked):
    for belief in stocked.semantic.beliefs:
        if "Badminton" in belief.title:
            belief.status = "retracted"

    retriever = EmbeddingRetriever(fake_embed)
    results = retriever.retrieve("what sports do I play?", stocked)

    assert all("Badminton" not in r["title"] for r in results)


def test_vector_cache_prevents_reembedding(stocked, store):
    embedder = CountingEmbedder()
    retriever = EmbeddingRetriever(embedder, store=store)

    retriever.retrieve("what sports do I play?", stocked)
    first_pass = embedder.calls

    retriever.retrieve("what sports do I play?", stocked)

    # Second pass: everything comes from the cache.
    assert embedder.calls == first_pass


def test_episodes_are_semantically_searchable(knowledge):
    knowledge.episodic.episodes = [
        {
            "date": "2026-07-06",
            "summary": "Gavin talked about playing badminton doubles",
            "experience_count": 3,
        }
    ]

    retriever = EmbeddingRetriever(fake_embed)
    results = retriever.retrieve("my sport activities", knowledge)

    assert any(r["type"] == "episode" for r in results)


def test_merge_keeps_higher_score(stocked):
    retriever = EmbeddingRetriever(fake_embed)

    # 'badminton' hits by keyword AND semantics — one result, not two.
    results = retriever.retrieve("badminton sports", stocked)

    titles = [r["title"] for r in results]
    assert titles.count("Gavin's Interest: Badminton") == 1
