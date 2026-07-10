"""Episodic memory: past sessions consolidate into daily summaries
that survive restarts and surface in conversation."""

import pytest

from aegis.core.episodes import EpisodeConsolidator
from aegis.interface.engine import AegisEngine

from test_chat_session import make_session
from test_curiosity import FakeConfig


def seed_experience(store, content, created_at, source="user"):
    with store._connect() as connection:
        connection.execute(
            "INSERT INTO experiences (content, source, created_at)"
            " VALUES (?, ?, ?)",
            (content, source, created_at),
        )


def test_consolidates_by_day(store):
    seed_experience(store, "we set up the project", "2026-07-06 10:00:00")
    seed_experience(store, "talked about guitars", "2026-07-06 11:00:00")
    seed_experience(store, "badminton chat", "2026-07-07 09:00:00")

    created = EpisodeConsolidator(store, FakeConfig()).consolidate()

    assert [episode["date"] for episode in created] == [
        "2026-07-06",
        "2026-07-07",
    ]

    episodes = store.load_episodes()
    assert episodes[0]["experience_count"] == 2
    assert "guitars" in episodes[0]["summary"]


def test_idempotent(store):
    seed_experience(store, "hello world", "2026-07-06 10:00:00")

    consolidator = EpisodeConsolidator(store, FakeConfig())
    assert len(consolidator.consolidate()) == 1
    assert consolidator.consolidate() == []
    assert len(store.load_episodes()) == 1


def test_only_new_experiences_after_coverage(store):
    seed_experience(store, "day one", "2026-07-06 10:00:00")
    consolidator = EpisodeConsolidator(store, FakeConfig())
    consolidator.consolidate()

    seed_experience(store, "day two", "2026-07-07 10:00:00")
    created = consolidator.consolidate()

    assert len(created) == 1
    assert created[0]["date"] == "2026-07-07"


def test_tool_and_reflection_experiences_excluded(store):
    seed_experience(store, "real chat", "2026-07-06 10:00:00")
    seed_experience(
        store, "Tool list_files ran.", "2026-07-06 10:01:00",
        source="tool",
    )
    seed_experience(
        store, "Reflection consolidated...", "2026-07-06 10:02:00",
        source="reflection",
    )

    created = EpisodeConsolidator(store, FakeConfig()).consolidate()

    assert created[0]["summary"].count(";") == 0  # only the real chat
    assert store.load_episodes()[0]["experience_count"] == 1


def test_retrieval_finds_episodes(knowledge):
    knowledge.episodic.episodes = [
        {
            "date": "2026-07-06",
            "summary": "Gavin and Aegis talked about woodworking plans",
            "experience_count": 4,
        }
    ]

    results = knowledge.retrieve("woodworking")

    assert any(result["type"] == "episode" for result in results)


def test_engine_startup_consolidates_and_contextualises(tmp_path):
    # Session one: talk, then 'close the app'.
    first = AegisEngine(make_session(tmp_path, provider_name="spy"))
    first.send("I spent today planning the woodworking bench")

    # Backdate so the experience reads as a previous day's session.
    with first.session.store._connect() as connection:
        connection.execute(
            "UPDATE experiences SET created_at = '2026-07-06 10:00:00'"
        )

    # Session two: startup consolidates, conversation sees the episode.
    second = AegisEngine(make_session(tmp_path, provider_name="spy"))
    reports = second.run_startup_reflection()

    kinds = [report["kind"] for report in reports]
    assert "episodes" in kinds

    second.send("what did we talk about last time?")
    context = second.session.provider.last_context

    assert context.recent_episodes
    assert "woodworking" in context.recent_episodes[-1]["summary"]


def test_memory_command_shows_episodes(tmp_path):
    engine = AegisEngine(make_session(tmp_path, provider_name="spy"))
    engine.session.mind.knowledge.episodic.episodes = [
        {
            "date": "2026-07-06",
            "summary": "Talked about the bench",
            "experience_count": 2,
        }
    ]

    result = engine.send("/memory")
    text = " ".join(t for k, t in result.events if k == "notice")

    assert "Episodes    : 1" in text
    assert "Recent sessions:" in text
    assert "Talked about the bench" in text


def test_working_memory_load_limit(store, matcher):
    from aegis.memory.knowledge_system import KnowledgeSystem

    for index in range(30):
        seed_experience(
            store, f"message {index}", f"2026-07-06 10:00:{index:02d}"
        )

    knowledge = KnowledgeSystem(matcher)
    store.load_into(knowledge, working_limit=10)

    assert len(knowledge.working.experiences) == 10
    assert knowledge.working.experiences[-1].content == "message 29"
