"""Slash command handling. Each command is one small method; dispatch is
a dict lookup so /help stays honest about what exists.

Commands emit through an Output sink (not print) so the REPL and the
desktop GUI share the same command surface.
"""

import subprocess

from aegis.core.identity import IdentityGenerator
from aegis.interface import access
from aegis.interface.output import ConsoleOutput
from aegis.tools.plan import ToolPlan


class CommandHandler:

    def __init__(self, session, chat, output=None):
        self.session = session
        self.chat = chat
        self.out = output or chat.out

    def handle(self, message):
        """Returns True if the message was a command (handled), False
        to fall through to conversation. "quit" means shut down."""
        command = message.lower()

        if command in {"/quit", "quit", "exit"}:
            return "quit"

        exact = {
            "/context": self._show_context,
            "/help": self._show_help,
            "/mode": self._show_mode,
            "/model": self._show_model,
            "/models": self._show_available_models,
            "/provider": self._show_provider,
            "/identity": self._show_identity,
            "/candidates": self._show_candidates,
            "/beliefs": self._show_beliefs,
            "/memory": self._show_memory,
            "/reflect": self._reflect,
            "/report": self._show_report,
            "/tools": self._show_tools,
            "/run_plan": self._run_pending_plan,
            "/clear_plan": self._clear_plan,
            "/decisions": self._show_decisions,
            "/goals": self._show_goals,
            "/rhythm": self._show_rhythm,
            "/workspace": self._show_workspace,
            "/full_access on": lambda: self._set_mode("full_access"),
            "/full_access off": lambda: self._set_mode("safe"),
        }

        if command in exact:
            exact[command]()
            return True

        prefixed = {
            "/mode ": self._set_mode,
            "/model ": self._set_model,
            "/provider ": self._set_provider,
            "/recall ": self._show_recall,
            "/reflect ": self._reflect_kind,
            "/tool ": self._run_tool_command,
            "/plan ": self._propose_tool_plan,
            "/why ": self._show_why,
            "/forget ": self._forget,
            "/reason ": self._reason,
            "/goal ": self._add_goal,
            "/workspace ": self._set_workspace,
        }

        for prefix, handler in prefixed.items():
            if command.startswith(prefix):
                handler(message[len(prefix):].strip())
                return True

        if command.startswith("/"):
            self.out.line(f"Unknown command: {message}. Try /help.")
            return True

        return False

    # -- workspace -------------------------------------------------------

    def _show_workspace(self):
        context = self.session.tool_context

        self.out.line()
        self.out.line(f"Active workspace: {context.workspace_root}")

        if context.workspace_root == context.project_root:
            self.out.line(
                "(the Aegis project folder — the default environment)"
            )

        granted = self.session.config.granted_roots

        if granted:
            self.out.line("Previously granted folders:")
            for root in granted:
                self.out.line(f"  - {root}")

        self.out.line(
            "Change it with: /workspace set <folder>  "
            "(e.g. /workspace set documents)"
        )
        self.out.line()

    def _set_workspace(self, argument):
        from aegis.interface import workspace as workspace_grants

        if argument.lower().startswith("set "):
            argument = argument[4:].strip()

        if not argument:
            self.out.line("Usage: /workspace set <folder>")
            return

        try:
            resolved = self.session.set_workspace(
                workspace_grants.validate(
                    workspace_grants.resolve_request(argument)
                )
            )
        except workspace_grants.WorkspaceError as error:
            self.out.line(str(error))
            return

        self.out.line(f"Working directory set to: {resolved}")
        self.out.line(
            "File tools (list, read, find, and — with permission — "
            "create/edit) now operate here."
        )

    # -- info commands ---------------------------------------------------

    def _show_help(self):
        self.out.line()
        self.out.line("Commands")
        self.out.line("--------")
        self.out.line("/beliefs     Show stable beliefs")
        self.out.line("/candidates  Show candidate beliefs")
        self.out.line("/context     Show what Aegis saw last turn")
        self.out.line("/forget      Retract a belief, example: /forget Gavin's Dog")
        self.out.line("/reason      Reason from memory, example: /reason what do I enjoy?")
        self.out.line("/decisions   Show recent reasoning traces")
        self.out.line("/goals       Show tracked goals and progress")
        self.out.line("/goal        Add a goal, example: /goal learn piano")
        self.out.line("/rhythm      Show cognitive rhythm state and recent thinking")
        self.out.line("/help        Show this help")
        self.out.line("/identity    Show Aegis' current identity report")
        self.out.line("/memory      Show memory counts")
        self.out.line("/mode        Show or change access mode")
        self.out.line("/full_access on|off  Toggle full access mode")
        self.out.line("/model       Show or change model")
        self.out.line("/models      Show installed Ollama models")
        self.out.line("/provider    Show or change provider")
        self.out.line("/plan        Propose a tool plan without running it")
        self.out.line("/run_plan    Run the last proposed tool plan")
        self.out.line("/clear_plan  Clear the pending tool plan")
        self.out.line("/recall      Search memory, example: /recall learning")
        self.out.line("/reflect     Run reflection (also: /reflect daily|weekly)")
        self.out.line("/report      Show the latest cognitive report")
        self.out.line("/tool        Run a tool, example: /tool project_status")
        self.out.line("/tools       List available tools")
        self.out.line("/workspace   Show or set the working directory, e.g. /workspace set documents")
        self.out.line("/why         Explain a belief, example: /why Gavin's Age")
        self.out.line("/quit        Close Aegis")
        self.out.line()

    def _show_mode(self):
        self.out.line()
        self.out.line("Access Mode")
        self.out.line("-----------")
        self.out.line(f"Current: {self.session.access_mode}")
        self.out.line()
        self.out.line("Available:")
        self.out.line("- safe: read tools run, writes require permission")
        self.out.line("- builder: read tools run, writes require permission")
        self.out.line("- full_access: registered write tools may run")
        self.out.line()

    def _set_mode(self, mode):
        if mode not in access.VALID_MODES:
            self.out.line(f"Unknown mode: {mode}")
            self._show_mode()
            return

        self.session.set_access_mode(mode)
        self.out.line()
        self.out.line(f"Access mode changed to: {mode}")
        self.out.line()

    def _show_model(self):
        config = self.session.config

        self.out.line()
        self.out.line("Model")
        self.out.line("-----")
        self.out.line(f"Provider: {config.provider_name}")

        for role, model in config.provider_models().items():
            self.out.line(f"{role:<10}: {model}")

        self.out.line()
        self.out.line("Change it with: /model <name>")
        self.out.line()

    def _set_model(self, model):
        if not model:
            self._show_model()
            return

        self.session.set_model(model)
        self.out.line()
        self.out.line(f"Model changed to: {model}")
        self.out.line("Aegis will use it for new perception and replies.")
        self.out.line()

    def _show_available_models(self):
        self.out.line()
        self.out.line("Available Models")
        self.out.line("----------------")

        try:
            result = subprocess.run(
                ["ollama", "list"],
                capture_output=True,
                text=True,
                check=False,
            )
            output = result.stdout.strip() or result.stderr.strip()
        except FileNotFoundError:
            output = "Ollama is not installed or not on PATH."

        self.out.line(output or "No model information returned.")
        self.out.line()

    def _show_provider(self):
        from aegis.providers.registry import list_providers

        self.out.line()
        self.out.line("Provider")
        self.out.line("--------")
        self.out.line(f"Current: {self.session.config.provider_name}")
        self.out.line()
        self.out.line("Available:")

        for name in list_providers(self.session.config):
            self.out.line(f"- {name}")

        self.out.line()
        self.out.line("Change it with: /provider <name>")
        self.out.line()

    def _set_provider(self, provider_name):
        if not provider_name:
            self._show_provider()
            return

        try:
            self.session.set_provider(provider_name)
        except Exception as error:
            self.out.line()
            self.out.line(str(error))
            self.out.line()
            return

        self.out.line()
        self.out.line(f"Provider changed to: {provider_name}")
        self.out.line()

    def _show_identity(self):
        generator = IdentityGenerator(
            getattr(self.session, "identity_traits", {})
        )
        self.out.line()
        self.out.line(generator.generate(self.session.mind))
        self.out.line()

    def _show_context(self):
        """Observability: exactly what the provider was given on the
        last conversational turn."""
        context = getattr(self.chat, "last_context", None)

        if context is None:
            self.out.line(
                "No conversational turn yet — chat first, then"
                " /context."
            )
            return

        self.out.line()
        self.out.line("Last Turn Context")
        self.out.line("-----------------")
        self.out.line(f"Message        : {context.user_message}")
        self.out.line(
            "Memory question: "
            + ("yes" if context.is_memory_question else "no")
        )

        self.out.line()
        self.out.line(
            f"Stable beliefs given ({len(context.stable_beliefs)}):"
        )

        for belief in context.stable_beliefs:
            self.out.line(
                f"- {belief['title']}: {belief['understanding']}"
            )

        self.out.line()
        self.out.line(
            "Candidate beliefs given: "
            f"{len(context.candidate_beliefs)}"
        )

        self.out.line()
        self.out.line(
            f"Retrieved memories ({len(context.retrieved_memories)}):"
        )

        for memory in context.retrieved_memories:
            self.out.line(
                f"- [{memory['type']}] {memory['title']} "
                f"(score {memory['score']})"
            )

        self.out.line()
        self.out.line(
            "Conversation history turns: "
            f"{len(context.conversation_history)}"
        )

        if context.memory_actions:
            self.out.line()
            self.out.line("Memory actions this turn:")

            for action in context.memory_actions:
                self.out.line(f"- {action}")

        if context.curiosity_prompt:
            self.out.line()
            self.out.line(
                f"Curiosity question: {context.curiosity_prompt}"
            )

        if context.tool_result:
            self.out.line()
            self.out.line(
                f"Tool result: {context.tool_result.tool_name} — "
                f"{context.tool_result.summary}"
            )

        if context.stale_beliefs:
            self.out.line()
            self.out.line(
                "Beliefs awaiting confirmation: "
                + ", ".join(b.title for b in context.stale_beliefs)
            )

        self.out.line()

    def _reason(self, question):
        if not question:
            self.out.line(
                "Reason about what? Example: /reason what do I enjoy?"
            )
            return

        self.out.activity("Reasoning from memory")
        trace = self.session.reasoner.reason(question)

        self.out.line()
        self.out.line("Reasoning")
        self.out.line("---------")
        self.out.line(f"Question  : {trace.question}")
        self.out.line(f"Conclusion: {trace.conclusion}")
        self.out.line(f"Confidence: {trace.confidence}%")

        if trace.sources:
            self.out.line()
            self.out.line("Consulted:")

            for source in trace.sources:
                self.out.line(
                    f"- [{source['type']}] {source['title']}"
                )

        if trace.conflicts:
            self.out.line()
            self.out.line("Conflicts:")

            for conflict in trace.conflicts:
                self.out.line(f"- {conflict['detail']}")

        if trace.steps:
            self.out.line()
            self.out.line("Steps:")

            for step in trace.steps:
                self.out.line(f"- {step}")

        self.out.line()

    def _show_decisions(self):
        entries = self.session.store.recent_reasoning()

        self.out.line()
        self.out.line("Recent Reasoning")
        self.out.line("----------------")

        if not entries:
            self.out.line("No reasoning recorded yet. Try /reason.")
            self.out.line()
            return

        for entry in entries:
            self.out.line(f"- Q: {entry['question']}")
            self.out.line(
                f"  A: {entry['conclusion']} "
                f"[{entry['confidence']}%] ({entry['created_at']})"
            )

        self.out.line()

    def _show_goals(self):
        goals = self.session.store.load_goals()

        self.out.line()
        self.out.line("Goals")
        self.out.line("-----")

        if not goals:
            self.out.line(
                "No goals yet. Say 'help me plan ...' or /goal <title>."
            )
            self.out.line()
            return

        for goal in goals:
            done = sum(
                1 for task in goal["tasks"] if task["status"] == "done"
            )
            total = len(goal["tasks"])
            marker = (
                " [COMPLETED]"
                if goal["status"] == "completed"
                else f" [{done}/{total}]"
            )
            self.out.line(f"{goal['title']}{marker}")

            for task in goal["tasks"]:
                symbol = {
                    "done": "x",
                    "blocked": "!",
                    "in_progress": ">",
                }.get(task["status"], " ")
                line = f"  [{symbol}] {task['description']}"

                if task["status"] == "blocked" and task["blocker"]:
                    line += f" (blocked: {task['blocker'][:60]})"

                self.out.line(line)

            self.out.line()

    def _add_goal(self, title):
        if not title:
            self.out.line("Give the goal a title: /goal learn piano")
            return

        self.out.activity(f"Planning goal: {title}")
        goal = self.session.goal_planner.create_goal(title)

        self.out.line()
        self.out.line(f"Goal created: {goal['title']}")

        for index, task in enumerate(goal["tasks"], start=1):
            self.out.line(f"  {index}. {task['description']}")

        self.out.line()

    def _show_rhythm(self):
        status = self.session.rhythm.status()

        self.out.line()
        self.out.line("Cognitive Rhythm")
        self.out.line("----------------")
        self.out.line(f"State : {status['state']}")
        self.out.line(
            f"Quiet : {status['quiet_seconds']}s since last activity"
        )

        if status["recent"]:
            self.out.line()
            self.out.line("Recent background thinking:")

            for entry in status["recent"][-10:]:
                self.out.line(
                    f"- [{entry['state']}] {entry['text']}"
                )
        else:
            self.out.line()
            self.out.line(
                "No background thinking yet this session."
            )

        self.out.line()

    def _show_why(self, title):
        if not title:
            self.out.line("Which belief? Example: /why Gavin's Age")
            return

        explanation = self.session.explain_belief(title)

        if explanation is None:
            self.out.line(
                f"I don't hold a stable belief matching '{title}'."
            )
            return

        self.out.line()
        self.out.line(f"Why I believe: {explanation['title']}")
        self.out.line("-" * 40)
        self.out.line(
            f"Understanding : {explanation['understanding']}"
        )
        self.out.line(
            f"Confidence    : {explanation['confidence']}%"
        )
        self.out.line(f"Status        : {explanation['status']}")
        self.out.line(
            f"Last reinforced: {explanation['last_reinforced']}"
        )

        if explanation["evidence"]:
            self.out.line()
            self.out.line("Supporting evidence:")

            for row in explanation["evidence"]:
                self.out.line(
                    f"- [{row['kind']}] {row['value']} "
                    f"({row['created_at']})"
                )
                self.out.line(f"    \"{row['supporting_text']}\"")

        if explanation["observations"]:
            self.out.line()
            self.out.line("Supporting observations:")

            for observation in explanation["observations"]:
                self.out.line(
                    f"- {observation['summary']} "
                    f"[{observation['topic']}]"
                )

        if explanation["confidence_history"]:
            self.out.line()
            self.out.line("Confidence history:")

            for row in explanation["confidence_history"]:
                self.out.line(
                    f"- {row['confidence']}% — {row['reason']} "
                    f"({row['created_at']})"
                )

        if explanation["history"]:
            self.out.line()
            self.out.line("Belief history:")

            for entry in explanation["history"]:
                self.out.line(f"- {entry}")

        self.out.line()

    def _show_candidates(self):
        candidates = self.session.mind.knowledge.active_candidates()

        self.out.line()
        self.out.line("Candidate Beliefs")
        self.out.line("-----------------")

        if not candidates:
            self.out.line("No candidate beliefs yet.")
        else:
            for candidate in candidates:
                self.out.line(
                    f"- {candidate.title} [{candidate.confidence}%, "
                    f"{len(candidate.evidence)} evidence]"
                )

        self.out.line()

    def _show_beliefs(self):
        beliefs = self.session.mind.knowledge.semantic.beliefs
        active = [b for b in beliefs if b.status != "retracted"]
        retracted = [b for b in beliefs if b.status == "retracted"]

        self.out.line()
        self.out.line("Stable Beliefs")
        self.out.line("--------------")

        if not active:
            self.out.line("No stable beliefs yet.")
        else:
            for belief in active:
                marker = (
                    " (awaiting confirmation)"
                    if belief.status == "needs_confirmation"
                    else ""
                )
                self.out.line(
                    f"- {belief.title}: {belief.understanding} "
                    f"[{belief.confidence}%]{marker}"
                )

        if retracted:
            self.out.line()
            self.out.line("Retracted (kept for the record):")

            for belief in retracted:
                self.out.line(f"- {belief.title}")

        self.out.line()

    def _forget(self, title):
        if not title:
            self.out.line("Which belief? Example: /forget Gavin's Dog")
            return

        belief = self.session.retract_belief(
            title, f"{self.session.config.owner} asked me to forget it."
        )

        if belief is None:
            self.out.line(
                f"I don't hold an active belief matching '{title}'."
            )
            return

        self.out.activity(f"Retracted belief: {belief.title}")
        self.out.line()
        self.out.line(
            f"Forgotten: {belief.title}. It will no longer shape my "
            "replies (the record is kept, and you can re-state it "
            "anytime)."
        )
        self.out.line()

    def _show_memory(self):
        knowledge = self.session.mind.knowledge

        self.out.line()
        self.out.line("Memory")
        self.out.line("------")
        self.out.line(f"Database    : {self.session.store.database_path}")
        self.out.line(
            f"Experiences : {len(knowledge.working.experiences)}"
        )
        self.out.line(
            f"Observations: {len(knowledge.working.observations)}"
        )
        self.out.line(
            "Candidates  : "
            f"{len(knowledge.semantic.candidate_beliefs)}"
        )
        self.out.line(f"Beliefs     : {len(knowledge.semantic.beliefs)}")
        self.out.line(
            f"Episodes    : {len(knowledge.episodic.episodes)}"
        )
        self.out.line(
            "Evidence    : "
            f"{len(self.session.store.load_evidence())}"
        )

        episodes = knowledge.episodic.episodes[-3:]

        if episodes:
            self.out.line()
            self.out.line("Recent sessions:")

            for episode in episodes:
                self.out.line(
                    f"- {episode['date']}: {episode['summary']}"
                )

        self.out.line()

    def _show_recall(self, query):
        memories = self.session.mind.knowledge.retrieve(query)

        self.out.line()
        self.out.line("Recall")
        self.out.line("------")

        if not memories:
            self.out.line("No relevant memories found.")
            self.out.line()
            return

        for memory in memories:
            self.out.line(
                f"- [{memory['type']}] {memory['title']} "
                f"(score {memory['score']})"
            )
            self.out.line(f"  {memory['summary']}")

        self.out.line()

    def _show_report(self):
        report = self.session.last_report

        if not report:
            self.out.line("No cognitive report exists yet.")
            return

        observation = report["observation"]

        self.out.line()
        self.out.line("Cognitive Report")
        self.out.line("----------------")
        self.out.line(f"Topic     : {observation.analysis.topic}")
        self.out.line(f"Summary   : {observation.analysis.summary}")
        self.out.line(f"Confidence: {observation.analysis.confidence}")
        self.out.line(
            "Accepted  : "
            + ", ".join(
                proposal.target_belief
                for proposal in report["accepted"]
            )
        )
        self.out.line(
            "Rejected  : "
            + ", ".join(
                proposal.target_belief
                for proposal in report["rejected"]
            )
        )
        self.out.line()

    # -- reflection -------------------------------------------------------

    def _reflect(self):
        self.out.activity("Running reflection")
        accepted, rejected = self.session.cycle.reflect()
        self.session.store.save_beliefs(
            self.session.mind.knowledge.semantic.beliefs
        )

        self.out.line()
        self.out.line("Reflection")
        self.out.line("----------")
        self.out.line(f"Promotions accepted: {len(accepted)}")
        self.out.line(f"Promotions rejected: {len(rejected)}")
        self.out.line()

    def _reflect_kind(self, kind):
        if kind == "daily":
            self.out.activity("Running daily reflection")
            summary = self.session.scheduler.run_daily()
            self._print_reflection_report(summary)
        elif kind == "weekly":
            self.out.activity("Running weekly reflection")
            summary = self.session.scheduler.run_weekly()
            self.out.line()
            self.out.line("Weekly Reflection")
            self.out.line("-----------------")
            self.out.line(
                "Beliefs flagged for confirmation: "
                f"{len(summary.get('flagged', []))}"
            )

            for title in summary.get("flagged", []):
                self.out.line(f"- {title}")

            self.out.line()
        else:
            self._reflect()

    def _print_reflection_report(self, summary):
        """The vision's reflection report: meaningful work, visible."""
        self.out.line()
        self.out.line("Reflection Report")
        self.out.line("-----------------")
        self.out.line(
            "Evidence processed:            "
            f"{summary.get('evidence_processed', 0)}"
        )
        self.out.line(
            "Curiosity investigations completed: "
            f"{len(summary.get('investigations_completed', []))}"
        )
        self.out.line(
            "Observations created:          "
            f"{len(summary.get('observations_created', []))}"
        )
        self.out.line(
            "Candidates merged:             "
            f"{len(summary.get('merged', []))}"
        )
        self.out.line(
            "Beliefs promoted:              "
            f"{len(summary.get('beliefs_promoted', []))}"
        )
        self.out.line(
            "Beliefs updated:               "
            f"{len(summary.get('beliefs_updated', []))}"
        )
        self.out.line(
            "Contradictions found:          "
            f"{len(summary.get('contradictions_found', []))}"
        )
        self.out.line(
            "Identity changed:              "
            + ("Yes" if summary.get("identity_changed") else "No")
        )

        for label, key in [
            ("Promoted", "beliefs_promoted"),
            ("Investigations", "investigations_completed"),
            ("Contradictions", "contradictions_found"),
        ]:
            items = summary.get(key, [])

            if items:
                self.out.line()
                self.out.line(f"{label}:")

                for item in items:
                    self.out.line(f"- {item}")

        self.out.line()

    # -- tools ---------------------------------------------------------------

    def _show_tools(self):
        self.out.line()
        self.out.line("Tools")
        self.out.line("-----")

        for tool in self.session.tools.list():
            for line in tool.describe().splitlines():
                self.out.line(line if line.startswith(" ") else f"- {line}")

        self.out.line()
        self.out.line("Write tools require explicit permission:")
        self.out.line(
            "/tool append_file notes/example.txt :: hello --allow-write"
        )
        self.out.line()

    def _run_tool_command(self, raw):
        if not raw:
            self._show_tools()
            return

        allow_write = access.has_write_permission(raw)
        raw = access.strip_permission_flags(raw).strip()

        parts = raw.split(maxsplit=1)
        tool_name = parts[0]
        argument = parts[1] if len(parts) > 1 else ""

        request = {
            "tool": tool_name,
            "argument": argument,
            "allow_write": allow_write,
        }

        try:
            self.chat._run_tool_request(request, raw)
        except ValueError as error:
            self.out.line(str(error))

    def _propose_tool_plan(self, request):
        session = self.session

        if not request:
            self.out.line("Tell me what you want planned.")
            return

        tool_request = session.tool_router.parse(request)

        if tool_request is not None and hasattr(
            tool_request, "is_plan"
        ):
            plan = tool_request
        elif tool_request is not None:
            plan = ToolPlan(
                name="single_step_tool_plan",
                steps=[tool_request],
                explanation=(
                    "Aegis matched this request to one tool."
                ),
            )
        else:
            plan = session.provider.propose_tool_plan(
                request, session.tool_planner.available_tools()
            )

        if not plan:
            self.out.line("I could not form a tool plan for that yet.")
            return

        plan = session.tool_planner.sanitize_plan(
            plan,
            user_allowed_write=access.has_write_permission(request),
        )

        if not plan.steps:
            self.out.line("The proposed plan had no valid tool steps.")
            return

        session.pending_plan = plan

        self.out.line()
        for line in plan.display_lines():
            self.out.line(line)
        self.out.line()
        self.out.line(
            "This plan has not run yet. Use /run_plan to execute it."
        )
        self.out.line()

    def _run_pending_plan(self):
        if not self.session.pending_plan:
            self.out.line("No pending plan. Use /plan <request> first.")
            return

        plan = self.session.pending_plan
        self.session.pending_plan = None
        self.chat.run_tool_plan(plan)

    def _clear_plan(self):
        self.session.pending_plan = None
        self.out.line("Pending plan cleared.")
