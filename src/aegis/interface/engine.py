"""AegisEngine — the headless, UI-independent conversation API.

Every interface (terminal, desktop, future web/voice) talks to an
AegisEngine. It wraps an AegisSession, runs a turn through the same chat
and command layers the REPL uses, and returns structured results instead
of printing. All cognition stays in the backend; the UI only renders what
comes back.
"""

from aegis.core.identity import IdentityGenerator
from aegis.interface.chat import ChatSession
from aegis.interface.commands import CommandHandler
from aegis.interface.output import CaptureOutput


class TurnResult:
    """Everything produced by one user message, ready to render.

    events is an ordered list of typed tuples:
      ("reply", text)     — an Aegis conversational reply
      ("tool", result)    — a ToolResult
      ("notice", text)    — a block of informational text
      ("activity", label) — a tool/reflection step (for an activity panel)
    """

    def __init__(self, events, is_command=False, quit=False):
        self.events = events
        self.is_command = is_command
        self.quit = quit

    @property
    def replies(self):
        return [text for kind, text in self.events if kind == "reply"]

    @property
    def activities(self):
        return [
            label for kind, label in self.events if kind == "activity"
        ]


class AegisEngine:

    def __init__(self, session):
        self.session = session
        self.out = CaptureOutput()
        self.chat = ChatSession(session, output=self.out)
        self.commands = CommandHandler(
            session, self.chat, output=self.out
        )

    # -- lifecycle -----------------------------------------------------

    def run_startup_reflection(self):
        """Run any due daily/weekly reflection. Returns the summaries so
        the UI can surface them."""
        return self.session.scheduler.run_due()

    def greeting(self):
        config = self.session.config
        return (
            f"Good to see you, {config.owner}.\n"
            f"Mission: {config.mission}"
        )

    # -- conversation --------------------------------------------------

    def send(self, message):
        """Process one user message. Commands are handled first (exactly
        like the REPL); anything else is a conversational turn. The
        cognition lock keeps background rhythm thinking out of the way."""
        self.out.reset()
        self.session.rhythm.notice_activity()

        with self.session.cognition_lock:
            outcome = self.commands.handle(message)

            if outcome == "quit":
                return TurnResult(events=[], quit=True)

            if outcome:
                return TurnResult(
                    events=self.out.drain(), is_command=True
                )

            self.chat.handle(message)
            return TurnResult(events=self.out.drain())

    def workspace(self):
        """The active working directory file tools operate in."""
        return str(self.session.tool_context.workspace_root)

    def set_workspace(self, path):
        """Validate and switch the active workspace. Returns the resolved
        path; raises workspace.WorkspaceError if the folder can't be
        granted. Held under the cognition lock so a background tick can't
        run a tool against a half-changed root."""
        from aegis.interface import workspace as workspace_grants

        resolved = workspace_grants.validate(
            workspace_grants.resolve_request(str(path))
        )

        with self.session.cognition_lock:
            return self.session.set_workspace(resolved)

    def start_rhythm(self):
        """Begin the cognitive rhythm heartbeat (idle/sleep thinking)."""
        self.session.rhythm.start()

    def rhythm_status(self):
        return self.session.rhythm.status()

    def goals(self):
        return self.session.store.load_goals()

    def decisions(self, limit=8):
        return self.session.store.recent_reasoning(limit=limit)

    def episodes(self, limit=8):
        return self.session.mind.knowledge.episodic.episodes[-limit:]

    # -- introspection (for the sidebar / dashboards) ------------------

    def explain_belief(self, title):
        return self.session.explain_belief(title)

    def snapshot(self):
        """A read-only view of Aegis' current cognitive state.

        Taken under the cognition lock so a background rhythm tick can't
        mutate memory (merge/promote candidates, edit beliefs) mid-read
        and hand back a torn snapshot."""
        with self.session.cognition_lock:
            knowledge = self.session.mind.knowledge
            config = self.session.config

            investigations = [
                {
                    "topic": row["topic"],
                    "confidence": row["confidence"],
                    "asked": row["asked_count"],
                }
                for row in self.session.store.load_investigations(
                    status="open"
                )
            ]

            return {
                "investigations": investigations,
                "beliefs": [
                    {
                        "title": belief.title,
                        "understanding": belief.understanding,
                        "confidence": belief.confidence,
                        "status": belief.status,
                        "evidence": len(belief.evidence),
                    }
                    for belief in knowledge.semantic.beliefs
                    if belief.status != "retracted"
                ],
                "candidates": [
                    {
                        "title": candidate.title,
                        "confidence": candidate.confidence,
                        "evidence": len(candidate.evidence),
                    }
                    for candidate in knowledge.active_candidates()
                ],
                "counts": {
                    "experiences": len(knowledge.working.experiences),
                    "observations": len(
                        knowledge.working.observations
                    ),
                    "candidates": len(
                        knowledge.semantic.candidate_beliefs
                    ),
                    "beliefs": len(knowledge.semantic.beliefs),
                },
                "identity": IdentityGenerator(
                    getattr(self.session, "identity_traits", {})
                ).generate(self.session.mind),
                "provider": config.provider_name,
                "model": config.model_for("default"),
                "access_mode": self.session.access_mode,
                "workspace": str(
                    self.session.tool_context.workspace_root
                ),
                "database": str(self.session.store.database_path),
            }

    def providers(self):
        from aegis.providers.registry import list_providers

        return list_providers(self.session.config)

    def set_provider(self, name):
        self.session.set_provider(name)

    def reflect(self):
        """Run an immediate reflection pass; returns a short summary.

        Held under the cognition lock so a user-triggered reflection
        (e.g. the web Settings button) can never run concurrently with
        the background rhythm's own deep reflection — two writers into
        the same beliefs would corrupt them."""
        with self.session.cognition_lock:
            self.out.reset()
            self.commands._reflect()
            return self.out.drain()
