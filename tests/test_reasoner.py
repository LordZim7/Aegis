"""Phase 4 Reasoning Engine: conclusions from memory, conflicts
detected, every decision traced and auditable."""

import pytest

from aegis.core.models import Belief
from aegis.core.reasoner import Reasoner, is_deliberative_question
from aegis.interface.engine import AegisEngine
from aegis.memory.knowledge_system import KnowledgeSystem

from test_chat_session import make_session
from test_curiosity import FakeConfig


@pytest.fixture
def stocked(matcher, store):
    knowledge = KnowledgeSystem(matcher)
    belief = Belief(
        "Gavin's Interest: Badminton",
        "Gavin plays badminton twice a week and loves it",
        100,
    )
    knowledge.add_belief(belief)
    return knowledge, store


def test_reason_concludes_from_memory(stocked):
    knowledge, store = stocked
    reasoner = Reasoner(knowledge, store, FakeConfig())

    trace = reasoner.reason("do I play badminton?")

    assert "badminton" in trace.conclusion.lower()
    assert trace.confidence > 0
    assert trace.sources
    assert trace.steps


def test_no_memory_is_honest(matcher, store):
    knowledge = KnowledgeSystem(matcher)
    reasoner = Reasoner(knowledge, store, FakeConfig())

    trace = reasoner.reason("should I buy a boat?")

    assert trace.confidence == 0
    assert "don't have enough" in trace.conclusion


def test_conflicts_reduce_confidence(matcher, store):
    knowledge = KnowledgeSystem(matcher)
    knowledge.add_belief(
        Belief(
            "Gavin Gaming Preference",
            "Gavin loves fast competitive shooters",
            100,
        )
    )
    knowledge.add_belief(
        Belief(
            "Gaming Preference Gavin",
            "Gavin prefers slow strategy games",
            100,
        )
    )

    reasoner = Reasoner(knowledge, store, FakeConfig())
    trace = reasoner.reason("what gaming preference do I have?")

    assert trace.conflicts
    assert trace.confidence <= 80  # penalised


def test_trace_is_persisted(stocked):
    knowledge, store = stocked
    reasoner = Reasoner(knowledge, store, FakeConfig())

    reasoner.reason("do I play badminton?")

    entries = store.recent_reasoning()
    assert len(entries) == 1
    assert entries[0]["question"] == "do I play badminton?"
    assert entries[0]["trace"]["steps"]


def test_deliberative_detection():
    assert is_deliberative_question("what do you think about that?")
    assert is_deliberative_question("Should I learn piano?")
    assert not is_deliberative_question("I'm 32 years old")
    assert not is_deliberative_question("list files in the project")


# -- engine flow ----------------------------------------------------------


@pytest.fixture
def engine(tmp_path):
    return AegisEngine(make_session(tmp_path, provider_name="spy"))


def test_deliberative_question_gets_reasoning_context(engine):
    engine.send("I'm 32 years old.")
    result = engine.send("should I take up badminton do you think?")

    context = engine.session.provider.last_context
    assert context.reasoning_trace is not None
    assert any(
        "Reasoning from memory" in label
        for label in result.activities
    )

    # And it was logged as a decision.
    assert engine.session.store.recent_reasoning()


def test_reason_command(engine):
    engine.send("I'm 32 years old.")
    result = engine.send("/reason how old am I?")

    text = " ".join(t for k, t in result.events if k == "notice")
    assert "Conclusion:" in text
    assert "32" in text
    assert "Consulted:" in text


def test_decisions_command(engine):
    engine.send("/reason do I like anything?")
    result = engine.send("/decisions")

    text = " ".join(t for k, t in result.events if k == "notice")
    assert "Recent Reasoning" in text
    assert "do I like anything?" in text
