"""Cognitive Rhythm (Master Plan Phase 11): Awake, Idle, Sleeping.

Aegis is not only reactive. While the app is open but the conversation
is quiet, it keeps thinking — small, safe, mechanical steps:

- AWAKE    conversation is active; the rhythm stays out of the way.
- IDLE     (no input for idle_after seconds) one light maintenance step
           per tick: attach stray evidence, merge similar candidates,
           promote ready ones, consolidate episodes, warm the
           embedding cache.
- SLEEPING (no input for sleep_after seconds) one deep reflection per
           sleep: the due daily/weekly passes, or a contradiction
           sweep when nothing is due.

Every step is the same audited machinery reflection already uses — the
rhythm only decides WHEN. A cognition lock keeps background thinking
from ever racing a live conversation: if the lock is busy, the tick is
skipped, never queued.
"""

import threading
import time
from collections import deque
from datetime import datetime, timezone

from aegis.core.reasoner import Reasoner


class CognitiveRhythm:

    AWAKE = "awake"
    IDLE = "idle"
    SLEEPING = "sleeping"

    def __init__(
        self,
        store,
        knowledge,
        matcher,
        scheduler,
        config,
        lock=None,
        clock=None,
    ):
        self.store = store
        self.knowledge = knowledge
        self.matcher = matcher
        self.scheduler = scheduler
        self.config = config
        self.lock = lock or threading.Lock()
        self.clock = clock or time.monotonic

        self.state = self.AWAKE
        self.last_activity = self.clock()
        self.recent = deque(maxlen=30)
        self._did_deep = False
        self._work_index = 0
        self._thread = None
        self._stop = threading.Event()

    # -- configuration ---------------------------------------------------

    @property
    def idle_after(self):
        return self._setting("idle_after", 120)

    @property
    def sleep_after(self):
        return self._setting("sleep_after", 900)

    @property
    def tick_seconds(self):
        return self._setting("tick_seconds", 30)

    @property
    def enabled(self):
        return self._setting("enabled", True)

    def _setting(self, name, default):
        return self.config.data.get("rhythm", {}).get(name, default)

    # -- activity --------------------------------------------------------

    def notice_activity(self):
        """The user spoke — wake up."""
        self.last_activity = self.clock()

        if self.state != self.AWAKE:
            self._log("Woke up — conversation resumed.")

        self.state = self.AWAKE
        self._did_deep = False

    # -- the tick ----------------------------------------------------------

    def tick(self, now=None):
        """One heartbeat. Returns a short description of what happened
        (for tests and logs), or None when there was nothing to do."""
        now = now if now is not None else self.clock()
        quiet = now - self.last_activity

        if quiet < self.idle_after:
            self.state = self.AWAKE
            return None

        # Never think over the top of a live turn.
        if not self.lock.acquire(blocking=False):
            return "skipped (conversation in progress)"

        try:
            if quiet >= self.sleep_after:
                if self.state != self.SLEEPING:
                    self.state = self.SLEEPING
                    self._log("Fell asleep — deep reflection ahead.")

                return self._sleep_work()

            if self.state != self.IDLE:
                self.state = self.IDLE
                self._log("Went idle — light maintenance begins.")

            return self._idle_work()
        finally:
            self.lock.release()

    # -- idle: one small step per tick ------------------------------------------

    def _idle_work(self):
        steps = [
            self._step_stray_evidence,
            self._step_merge,
            self._step_promote,
            self._step_episodes,
            self._step_warm_embeddings,
        ]

        step = steps[self._work_index % len(steps)]
        self._work_index += 1

        outcome = step()

        if outcome:
            self._log(f"Idle: {outcome}")

        return outcome

    def _step_stray_evidence(self):
        attached = self.scheduler._attach_stray_evidence()
        return (
            f"attached {attached} stray evidence item(s)"
            if attached
            else None
        )

    def _step_merge(self):
        merged = self.scheduler._merge_candidates()

        if merged:
            self.store.save_candidates(
                self.knowledge.semantic.candidate_beliefs
            )
            return f"merged candidates: {merged}"

        return None

    def _step_promote(self):
        promoted = self.scheduler._promote_candidates()

        if promoted:
            self.store.save_beliefs(self.knowledge.semantic.beliefs)
            self.store.save_candidates(
                self.knowledge.semantic.candidate_beliefs
            )
            return f"promoted beliefs: {promoted}"

        return None

    def _step_episodes(self):
        created = self.scheduler._consolidate_episodes()
        return (
            f"consolidated {len(created)} episode(s)"
            if created
            else None
        )

    def _step_warm_embeddings(self, budget=10):
        retriever = self.knowledge.retriever

        embed = getattr(retriever, "_embed_one", None)

        if embed is None or getattr(retriever, "_down", False):
            return None

        warmed = 0

        try:
            for _, text in retriever._entries(self.knowledge):
                if warmed >= budget:
                    break

                if retriever._cache_get(text) is None:
                    embed(text)
                    warmed += 1
        except Exception:
            return None

        return f"warmed {warmed} embedding(s)" if warmed else None

    # -- sleeping: one deep pass per sleep -----------------------------------------

    def _sleep_work(self):
        if self._did_deep:
            return None

        self._did_deep = True

        reports = self.scheduler.run_due(
            datetime.now(timezone.utc)
        )

        if reports:
            kinds = ", ".join(report["kind"] for report in reports)
            self._log(f"Deep reflection: ran {kinds}.")
            return f"deep reflection ({kinds})"

        flagged = Reasoner.detect_contradictions(
            self.knowledge, self.matcher
        )

        if flagged:
            self.store.save_beliefs(self.knowledge.semantic.beliefs)
            self._log(
                f"Deep reflection: flagged contradictions {flagged}."
            )
            return f"contradiction sweep flagged {flagged}"

        self._log("Deep reflection: everything already consolidated.")
        return "deep reflection (nothing to do)"

    # -- background thread ---------------------------------------------------------

    def start(self):
        """Start the heartbeat thread (daemon). Safe to call once per
        session; a no-op when disabled or already running."""
        if not self.enabled or self._thread:
            return

        def beat():
            while not self._stop.wait(self.tick_seconds):
                try:
                    self.tick()
                except Exception:
                    pass  # the heartbeat must never die

        self._thread = threading.Thread(target=beat, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    # -- introspection ----------------------------------------------------------------

    def _log(self, text):
        self.recent.append(
            {
                "at": datetime.now(timezone.utc).isoformat(),
                "state": self.state,
                "text": text,
            }
        )

    def status(self):
        return {
            "state": self.state,
            "quiet_seconds": int(self.clock() - self.last_activity),
            "recent": list(self.recent),
        }
