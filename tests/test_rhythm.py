"""Phase 11 Cognitive Rhythm: awake -> idle -> sleeping, one deep
reflection per sleep, and background thinking never races a live turn."""

import pytest

from aegis.core.curiosity import Investigation
from aegis.core.evidence import Evidence
from aegis.core.rhythm import CognitiveRhythm
from aegis.interface.engine import AegisEngine

from test_chat_session import make_session


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def setup(tmp_path):
    session = make_session(tmp_path, provider_name="spy")
    clock = FakeClock()
    rhythm = CognitiveRhythm(
        store=session.store,
        knowledge=session.mind.knowledge,
        matcher=session.mind.knowledge.matcher,
        scheduler=session.scheduler,
        config=session.config,
        lock=session.cognition_lock,
        clock=clock,
    )
    return session, rhythm, clock


def test_awake_while_active(setup):
    _, rhythm, clock = setup

    clock.now += 30  # under idle_after (120s)
    assert rhythm.tick() is None
    assert rhythm.state == CognitiveRhythm.AWAKE


def test_goes_idle_after_quiet(setup):
    _, rhythm, clock = setup

    clock.now += 200
    rhythm.tick()

    assert rhythm.state == CognitiveRhythm.IDLE
    assert any(
        "Went idle" in entry["text"] for entry in rhythm.recent
    )


def test_idle_does_real_work(setup):
    session, rhythm, clock = setup

    # A stray mention with an open investigation to attach it to.
    investigation = Investigation(topic="Guitar", open_questions=["q"])
    session.store.save_investigation(investigation)
    session.store.save_evidence(
        Evidence(
            key="learning_mention",
            value="guitar",
            kind="mention",
            speaker="Gavin",
            supporting_text="I'm learning guitar",
        )
    )

    clock.now += 200
    outcome = rhythm.tick()  # first idle step = stray evidence

    assert outcome == "attached 1 stray evidence item(s)"
    assert session.store.load_evidence(investigation.id)


def test_sleep_runs_deep_reflection_once(setup):
    session, rhythm, clock = setup

    clock.now += 1000  # past sleep_after (900s)
    first = rhythm.tick()

    assert rhythm.state == CognitiveRhythm.SLEEPING
    assert first is not None
    assert "deep reflection" in first

    # Daily + weekly ran (fresh DB -> both were due).
    assert session.store.last_reflection_run("daily") is not None

    second = rhythm.tick()
    assert second is None  # one deep pass per sleep


def test_activity_wakes_up(setup):
    _, rhythm, clock = setup

    clock.now += 1000
    rhythm.tick()
    assert rhythm.state == CognitiveRhythm.SLEEPING

    rhythm.notice_activity()

    assert rhythm.state == CognitiveRhythm.AWAKE
    assert rhythm._did_deep is False

    clock.now += 30
    assert rhythm.tick() is None  # awake again


def test_lock_contention_skips_tick(setup):
    session, rhythm, clock = setup

    clock.now += 200
    session.cognition_lock.acquire()

    try:
        outcome = rhythm.tick()
    finally:
        session.cognition_lock.release()

    assert outcome == "skipped (conversation in progress)"


def test_engine_send_registers_activity(tmp_path):
    engine = AegisEngine(make_session(tmp_path, provider_name="spy"))
    rhythm = engine.session.rhythm

    before = rhythm.last_activity
    engine.send("hello")

    assert rhythm.last_activity >= before
    assert rhythm.state == CognitiveRhythm.AWAKE


def test_rhythm_command(tmp_path):
    engine = AegisEngine(make_session(tmp_path, provider_name="spy"))

    result = engine.send("/rhythm")
    text = " ".join(t for k, t in result.events if k == "notice")

    assert "Cognitive Rhythm" in text
    assert "State : awake" in text


def test_disabled_rhythm_does_not_start(tmp_path):
    session = make_session(tmp_path, provider_name="spy")
    session.config.data["rhythm"] = {"enabled": False}

    session.rhythm.start()

    assert session.rhythm._thread is None
