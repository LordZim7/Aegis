"""ChatSession: handles one conversational message end to end.

Order matters and is deliberate:
1. Explicit personal facts are stored as stable beliefs FIRST — by the
   architecture, never the provider — and reported to the provider as
   memory actions so it can acknowledge only what really happened.
2. Confirmed-belief fast path (explicit "save the belief that ...").
3. Deterministic special answers (access guidance, tool access,
   contextual file edits, identity questions).
4. Memory questions skip tools entirely — they are answered from
   beliefs, never from project files.
5. Rule-based tool router, then LLM agent controller ONLY when the
   router found nothing.
6. Cognitive cycle processes the message as an experience.
7. The ContextBuilder assembles everything the provider may know
   (beliefs, memories, history, tool results, memory actions) and the
   stateless provider generates the reply from that context alone.
"""

import re

from aegis.core.belief_revision import BeliefReviser
from aegis.core.context import ContextBuilder, is_memory_question
from aegis.core.goal_planner import (
    parse_blocked_statement,
    parse_done_statement,
    parse_goal_request,
    parse_plan_request,
)
from aegis.core.reasoner import is_deliberative_question
from aegis.core.curiosity import CuriosityEngine
from aegis.core.evidence import Evidence, EvidenceExtractor
from aegis.core.facts import FactExtractor
from aegis.core.models import (
    Belief,
    CandidateBelief,
    Experience,
    Observation,
    ObservationAnalysis,
)
from aegis.interface import access
from aegis.interface.output import ConsoleOutput


class ChatSession:

    def __init__(self, session, output=None):
        self.session = session
        self.out = output or ConsoleOutput()
        self.history = []
        self.context_builder = ContextBuilder(
            session.mind, owner=session.config.owner
        )
        self.fact_extractor = FactExtractor(
            owner=session.config.owner
        )
        self.evidence_extractor = EvidenceExtractor(
            owner=session.config.owner
        )
        self.curiosity = CuriosityEngine(
            session.store,
            session.config,
            owner=session.config.owner,
        )
        self.reviser = BeliefReviser(
            session.mind.knowledge,
            session.store,
            session.config,
            owner=session.config.owner,
        )
        self.last_context = None

    # -- main entry ------------------------------------------------------

    def handle(self, message):
        """Process one turn behind an error boundary.

        A crash anywhere in the pipeline (perception, storage, retrieval)
        must never abort the turn invisibly — per vision.md Principle 5,
        a swallowed failure is the opposite of explainable. On failure we
        surface the technical detail AND still give the user a reply, so
        no interface (REPL, desktop, web) can silently carry on as if
        nothing happened."""
        try:
            self._handle(message)
        except Exception as error:  # noqa: BLE001
            self._degrade_gracefully(message, error)

    def _degrade_gracefully(self, message, error):
        detail = f"{type(error).__name__}: {error}"

        self.out.activity(f"Turn failed: {detail}")

        reply = (
            "Sorry — something went wrong on my side while processing "
            "that, so I might not have taken it all in. Mind saying it "
            f"again? (technical detail: {detail})"
        )
        self.history.append(("Aegis", reply))
        self.out.reply(reply)

    def _handle(self, message):
        session = self.session
        self.history.append((session.config.owner, message))

        # Workspace switching is deterministic and runs first: an
        # explicit "set working directory to X" (or the yes/no answer to
        # a pending grant) must never fall through to fact extraction or
        # an LLM guess.
        if self._try_workspace_confirmation(message):
            return

        # Same one-shot rule for a destructive tool request (B2): the
        # very next message answers it or clears it.
        if self._try_tool_confirmation(message):
            return

        # The answer to "what should the file say?" completes the
        # remembered request instead of vanishing into conversation.
        if self._try_clarification_answer(message):
            return

        if self._try_workspace_switch(message):
            return

        # The architecture writes memory before the provider speaks.
        memory_actions = self._store_explicit_facts(message)

        if self._try_forget(message):
            return

        if self._try_plan_request(message):
            return

        # Progress statements update goals; the turn still flows on to
        # a natural reply with the update reported honestly.
        memory_actions = memory_actions + self._track_goal_progress(
            message
        )

        if self._try_confirmed_belief(message):
            return

        if self._try_access_mode_guidance(message):
            return

        if self._try_tool_access_answer(message):
            return

        if self._try_folder_access_answer(message):
            return

        if self._try_tool_failure_explanation(message):
            return

        if self._try_contextual_file_edit(message):
            return

        if self._try_show_last_file(message):
            return

        if self._try_identity_belief_answer(message):
            return

        memory_question = is_memory_question(message)

        # Evidence + curiosity run FIRST: understanding the person is
        # primary, whatever else the turn does. The curiosity engine
        # notices thin topics, captures answers to its questions, and
        # picks at most one natural follow-up.
        evidence = [
            item
            for item in self.evidence_extractor.extract(message)
            if item.kind != "fact"  # facts already fast-pathed above
        ]

        # Belief revision: denials weaken or retract, mentions
        # reinforce — before anything else sees the beliefs.
        revision_actions = self.reviser.apply(evidence)

        for action in revision_actions:
            self.out.activity(action)

        memory_actions = memory_actions + revision_actions

        # A denial also ends any open investigation into that topic.
        for item in evidence:
            if item.polarity == "negative":
                self.curiosity.close_topic(item.topic())

        curiosity_question = None

        if not memory_question:
            curiosity_question = self.curiosity.process(
                message, evidence
            )

            if curiosity_question:
                self.out.activity(
                    f"Curious about: {self.curiosity.pending_topic}"
                )

        tool_result = None
        memory_query = None

        # Memory questions are answered from beliefs, never from
        # project tools.
        if not memory_question:
            tool_request = session.tool_router.parse(message)

            if tool_request is not None:
                if hasattr(tool_request, "is_plan"):
                    plan = session.tool_planner.sanitize_plan(
                        tool_request,
                        user_allowed_write=access.write_allowed(
                            message, session.access_mode
                        ),
                    )
                    self._persist_evidence(evidence, None)
                    self.run_tool_plan(plan)
                    return

                tool_result = self._run_tool_request(
                    tool_request, message
                )

                if tool_result == "handled":
                    # A confirmation question was asked; the turn is over.
                    self._persist_evidence(evidence, None)
                    return

                if tool_request["tool"] == "memory_search":
                    memory_query = tool_request["argument"] or message
            elif not memory_actions and curiosity_question is None:
                # The agent shortcut never swallows a curious turn —
                # curiosity needs the full reply path.
                agent_outcome = self._try_agent_action(message)

                if agent_outcome == "handled":
                    self._persist_evidence(evidence, None)
                    return

                if agent_outcome is not None:
                    tool_result = agent_outcome

                    if getattr(
                        agent_outcome, "tool_name", ""
                    ) == "memory_search":
                        memory_query = message

        # Deliberative questions go through the reasoning engine:
        # the architecture concludes from memory, the provider phrases.
        reasoning_trace = None

        if is_deliberative_question(message) and not memory_question:
            self.out.activity("Reasoning from memory")
            reasoning_trace = session.reasoner.reason(message)

        retrieved = session.mind.knowledge.retrieve(message)

        # A memory_search result must actually reach the reply, not just
        # sit in the tool panel with a "don't dump" note (Problem 5). The
        # searched-for hits go into the strong "answer from this first"
        # block so the model reasons over what it found.
        if memory_query:
            retrieved = self._merge_memory_hits(
                session.mind.knowledge.retrieve(memory_query), retrieved
            )

        report = session.cycle.process(Experience(message))
        report["retrieved_memories"] = retrieved
        session.last_report = report

        self._persist_evidence(evidence, report)

        context = self.context_builder.build(
            message,
            report,
            conversation_history=self.history[:-1],
            tool_result=tool_result,
            stale_beliefs=session.stale_beliefs(),
            memory_actions=memory_actions,
            curiosity_prompt=curiosity_question,
        )
        context.reasoning_trace = reasoning_trace
        context.active_goals = [
            {
                "title": goal["title"],
                "done": sum(
                    1
                    for task in goal["tasks"]
                    if task["status"] == "done"
                ),
                "total": len(goal["tasks"]),
                "next": next(
                    (
                        task["description"]
                        for task in goal["tasks"]
                        if task["status"] in ("todo", "in_progress")
                    ),
                    None,
                ),
            }
            for goal in session.goal_planner.active_goals()
        ]

        self.last_context = context

        reply = session.provider.reply(context)
        self.history.append(("Aegis", reply))

        self.out.reply(reply)

    def _merge_memory_hits(self, hits, retrieved):
        """Put memory_search hits first (the user explicitly asked for
        them), then the rest of the message's retrieved memories, deduped
        by title."""
        merged = []
        seen = set()

        for item in [*hits, *retrieved]:
            title = item.get("title", "")

            if title in seen:
                continue

            seen.add(title)
            merged.append(item)

        return merged

    def _persist_evidence(self, evidence, report):
        """Store this turn's evidence; when the turn produced an
        observation, cite it (provenance)."""
        if not evidence:
            return

        session = self.session
        observation = report["observation"] if report else None
        experience_id = (
            getattr(observation.experience, "id", None)
            if observation
            else None
        )
        evidence_ids = []

        for item in evidence:
            item.experience_id = experience_id
            session.store.save_evidence(item)
            evidence_ids.append(item.id)

        observation_id = getattr(observation, "id", None) if (
            observation
        ) else None

        if observation_id and evidence_ids:
            session.store.link_observation_evidence(
                observation_id, evidence_ids
            )

    # -- explicit personal facts ------------------------------------------

    def _store_explicit_facts(self, message):
        """Fast path: explicit user facts become stable beliefs
        immediately, no inference. Returns descriptions of what was
        actually written so the provider may acknowledge it."""
        session = self.session
        actions = []

        for fact in self.fact_extractor.extract(message):
            action = self._store_fact(fact, message)

            if action:
                actions.append(action)

        return actions

    def _store_fact(self, fact, message):
        session = self.session
        knowledge = session.mind.knowledge

        experience = Experience(
            content=message, source="explicit_user_fact"
        )
        analysis = ObservationAnalysis(
            topic="Explicit User Fact",
            summary=fact.statement,
            reason=(
                f"{session.config.owner} stated this directly; no "
                "inference required."
            ),
            confidence=100,
            importance="High",
            possible_beliefs=[fact.title],
        )
        observation = Observation(experience, analysis)

        knowledge.add_experience(experience)
        knowledge.add_observation(observation)

        existing = knowledge.find_belief(fact.title)

        if existing:
            if existing.status == Belief.RETRACTED:
                # An explicit re-statement revives a retracted belief.
                existing.status = Belief.STABLE
                existing.understanding = fact.statement
                existing.confidence = 100
                existing.add_history(
                    "Restored from explicit user statement after "
                    "retraction."
                )
                action = f"Restored belief: {fact.statement}"
            elif existing.understanding != fact.statement:
                existing.add_history(
                    "Revised from explicit user statement "
                    f"(was: {existing.understanding})"
                )
                existing.understanding = fact.statement
                existing.confidence = 100
                action = f"Updated belief: {fact.statement}"
            else:
                action = f"Reinforced belief: {fact.statement}"

            existing.add_evidence(observation)
        else:
            belief = Belief(
                title=fact.title,
                understanding=fact.statement,
                confidence=100,
            )
            belief.add_evidence(observation)
            belief.add_history(
                "Stored directly from an explicit user statement."
            )
            knowledge.add_belief(belief)
            action = f"Stored stable belief: {fact.statement}"

        session.store.save_cycle(
            experience=experience,
            observation=observation,
            proposals=[],
            candidates=knowledge.semantic.candidate_beliefs,
            beliefs=knowledge.semantic.beliefs,
        )

        # Provenance: the fact is also raw evidence, and the belief's
        # confidence trail is recorded.
        fact_evidence = Evidence(
            key=fact.key,
            value=fact.statement,
            kind="fact",
            speaker=session.config.owner,
            supporting_text=message,
            confidence=100,
            experience_id=getattr(experience, "id", None),
        )
        session.store.save_evidence(fact_evidence)

        observation_id = getattr(observation, "id", None)

        if observation_id:
            session.store.link_observation_evidence(
                observation_id, [fact_evidence.id]
            )

        session.store.record_belief_confidence(
            fact.title, 100, action
        )

        return action

    # -- tool execution -------------------------------------------------

    def _run_tool_request(self, request, message):
        """Dispatch one tool request under the act-don't-ask policy
        (B2): reads and new files run immediately; anything that
        DESTROYS existing content (overwrite, replace) states what will
        change and waits for a yes — even in full access. Returns the
        ToolResult, or "handled" when a confirmation question was asked
        instead."""
        request = self._apply_access_to_request(request)

        preview = self._confirmation_preview(request)

        if preview is not None:
            self.session.pending_tool_request = request
            self.out.activity(
                f"Awaiting confirmation: {request['tool']}"
            )
            self._reply_now(preview)
            return "handled"

        return self._execute_tool_request(request)

    def _execute_tool_request(self, request):
        session = self.session

        self.out.activity(f"Running tool: {request['tool']}")

        result = session.tools.run(
            request["tool"],
            session.tool_context,
            argument=request["argument"],
            allow_write=request["allow_write"],
        )

        self.out.tool(result)

        self._record_tool_outcome(result)
        self._track_tool_context(request, result)
        self.remember_tool_result(result)

        return result

    def _confirmation_preview(self, request):
        """The confirmation question for a destructive request, or None
        when it may run immediately. Friction scales with consequence:
        creating a new file is free, destroying existing content asks
        first. Requests without write permission return None — the
        registry's honest Blocked message already covers those."""
        if not request.get("allow_write"):
            return None

        tool_name = request.get("tool", "")
        argument = str(request.get("argument", "") or "")

        if tool_name == "replace_text":
            path, _, replacement = argument.partition("::")
            old_text, _, new_text = replacement.partition("=>")
            path = path.strip() or "that file"

            return (
                f"This edits {path}: replace \"{old_text.strip()}\" "
                f"with \"{new_text.strip()}\". Go ahead? (yes / no)"
            )

        if tool_name == "move_file":
            source, _, destination = argument.partition("::")

            return (
                f"Move {source.strip() or 'that file'} to "
                f"{destination.strip() or '?'}? (yes / no)"
            )

        if tool_name == "delete_file":
            return (
                f"Move {argument.strip() or 'that file'} to the trash? "
                "It goes to .aegis_trash, so it's recoverable. "
                "(yes / no)"
            )

        if tool_name == "write_file":
            path = argument.partition("::")[0].strip()

            if not path:
                return None

            try:
                resolved = self.session.tool_context.resolve_path(path)
            except (ValueError, OSError):
                return None  # the tool reports the sandbox error itself

            if resolved.exists() and resolved.is_file():
                lines = len(
                    resolved.read_text(
                        encoding="utf-8", errors="replace"
                    ).splitlines()
                )

                return (
                    f"{path} already exists ({lines} lines). This will "
                    "overwrite it — go ahead? (yes / no)"
                )

        return None

    def _try_tool_confirmation(self, message):
        """The yes/no answer to a pending destructive tool request.
        One-shot, like the workspace grant: any other message clears it,
        so it can never run later by surprise."""
        pending = self.session.pending_tool_request

        if pending is None:
            return False

        self.session.pending_tool_request = None
        lowered = message.strip().lower().rstrip("?.! ")

        if lowered in self._AFFIRMATIVES:
            result = self._execute_tool_request(pending)

            if result.success:
                self._reply_now(f"Done — {result.summary}")
            else:
                self._reply_now(
                    f"That didn't work: {result.summary}"
                )

            return True

        if lowered in self._NEGATIVES:
            self._reply_now("Okay — I've left it untouched.")
            return True

        return False

    def _record_tool_outcome(self, result):
        """Remember the latest tool outcome only while it failed, so a
        follow-up 'why couldn't you do that?' can be answered from fact
        rather than guessed at."""
        self.session.last_tool_failure = (
            result if not result.success else None
        )

    def run_tool_plan(self, plan):
        session = self.session

        self.out.activity(f"Running tool plan: {plan.name}")
        self.out.line()
        for line in plan.display_lines()[:2]:
            self.out.line(line)

        results = []

        for index, request in enumerate(plan.steps, start=1):
            self.out.activity(
                f"Step {index}: {request.get('tool', '?')}"
            )

            result = session.tools.run(
                request["tool"],
                session.tool_context,
                argument=request.get("argument", ""),
                allow_write=request.get("allow_write", False),
            )
            results.append(result)

            self.out.line()
            self.out.line(f"Step {index}:")
            self.out.line(result.as_text())

            self._record_tool_outcome(result)
            self.remember_tool_result(result)

        succeeded = sum(1 for result in results if result.success)

        self.out.line()
        self.out.line("Plan Summary")
        self.out.line("------------")
        self.out.line(f"Steps succeeded: {succeeded}")
        self.out.line(f"Steps failed   : {len(results) - succeeded}")
        self.out.line()

    def _plan_is_mutating(self, plan):
        """True if any step's tool can change project state. Read-only
        plans need no /run_plan confirmation (structural fix: gate the
        ceremony on Phase 6 mutating capability, not on 'is it a plan')."""
        for step in plan.steps:
            tool = self.session.tools.get(step.get("tool", ""))

            if tool is None:
                continue

            if tool.requires_write_permission or (
                "write" in getattr(tool, "capabilities", ())
            ):
                return True

        return False

    def _apply_access_to_request(self, request):
        session = self.session
        tool = session.tools.get(request["tool"])

        if tool and tool.requires_write_permission:
            request = dict(request)
            request["allow_write"] = (
                bool(request.get("allow_write", False))
                or session.access_mode == "full_access"
            )

        return request

    def _track_tool_context(self, request, result):
        if not result.success:
            return

        if request["tool"] == "read_file":
            prefix = "Read "

            if result.summary.startswith(prefix):
                path = result.summary[len(prefix):].rstrip(".")
                self.session.last_read_file_path = path.replace(
                    "\\", "/"
                )
            return

        if request["tool"] in ("write_file", "append_file"):
            match = re.match(
                r"^(?:Wrote|Appended to)\s+(.+)\.$", result.summary
            )

            if match:
                self.session.last_written_file_path = (
                    match.group(1).replace("\\", "/")
                )

    def remember_tool_result(self, result):
        """Tool runs become memories too — synthetic experiences."""
        session = self.session

        experience = Experience(
            content=(
                f"Tool {result.tool_name} ran. "
                f"Success: {result.success}. "
                f"Changed project: {result.changed}. "
                f"Summary: {result.summary}"
            ),
            source="tool",
        )

        analysis = ObservationAnalysis(
            topic="Tool Use",
            summary=result.summary,
            reason=(
                f"Tool {result.tool_name} "
                f"{'succeeded' if result.success else 'failed'}."
            ),
            confidence=100 if result.success else 60,
            importance="Medium" if result.changed else "Low",
            possible_beliefs=[],
        )

        observation = Observation(experience, analysis)

        session.mind.knowledge.add_experience(experience)
        session.mind.knowledge.add_observation(observation)

        session.store.save_cycle(
            experience=experience,
            observation=observation,
            proposals=[],
            candidates=session.mind.knowledge.semantic.candidate_beliefs,
            beliefs=session.mind.knowledge.semantic.beliefs,
        )

        session.last_report = {
            "observation": observation,
            "accepted": [],
            "rejected": [],
            "reflection_accepted": [],
            "reflection_rejected": [],
        }

    # -- LLM agent fallback ------------------------------------------------

    def _try_agent_action(self, message):
        """Returns "handled" (nothing more to do), a ToolResult (feed it
        into the reply), or None (fall through to plain conversation)."""
        session = self.session

        action = session.provider.propose_agent_action(
            message,
            session.tool_planner.available_tools(),
            session.access_mode,
        )

        if not action:
            return None

        if action.action == "tool":
            if action.tool == "memory_search" and not (
                self._is_explicit_memory_search(message)
            ):
                return None

            if action.tool == "run_tests" and not (
                self._is_explicit_test_run(message)
            ):
                return None

            # "I'm starting a project called X" is about the USER's
            # project, not the Aegis codebase — inspecting Aegis' own
            # files needs explicit phrasing.
            if action.tool in ("project_summary", "project_status") and (
                not self._is_explicit_project_inspection(message)
            ):
                return None

            request = session.tool_planner.sanitize_tool_request(
                {
                    "tool": action.tool,
                    "argument": action.argument,
                    "allow_write": action.allow_write,
                },
                user_allowed_write=access.write_allowed(
                    message, session.access_mode
                ),
            )

            if not request:
                return None

            # M5: a call missing required inputs is guaranteed to fail —
            # one clarifying question beats a doomed dispatch, whatever
            # the model tier.
            missing = session.tool_planner.validate(
                request["tool"], request["argument"]
            )

            if missing:
                self._ask_for_missing_inputs(request, missing)
                return "handled"

            return self._run_tool_request(request, message)

        if action.action == "plan" and action.plan:
            plan = session.tool_planner.sanitize_plan(
                action.plan,
                user_allowed_write=access.write_allowed(
                    message, session.access_mode
                ),
            )

            if not plan.steps:
                return None

            # Same gate for plans: codebase-inspection steps are
            # dropped unless the user actually asked about the Aegis
            # project — the rest of the plan still runs.
            if not self._is_explicit_project_inspection(message):
                plan.steps = [
                    step
                    for step in plan.steps
                    if step.get("tool")
                    not in ("project_summary", "project_status")
                ]

                if not plan.steps:
                    return None

            # M4: capability-aware latitude. A weak-tier model's plan
            # with a doomed step becomes a clarifying question; a
            # strong-tier model keeps today's latitude (its rare misses
            # surface as honest tool failures instead).
            if session.config.model_tier() == "weak":
                for step in plan.steps:
                    missing = session.tool_planner.validate(
                        step.get("tool", ""), step.get("argument", "")
                    )

                    if missing:
                        self._ask_for_missing_inputs(step, missing)
                        return "handled"

            # Confirmation is a safety gate, not ceremony: only plans
            # that can CHANGE something wait for /run_plan. Read-only
            # lookups (memory_search, project_status, list_files) run
            # immediately — the whole point of Phase 6 capability tags.
            if not self._plan_is_mutating(plan):
                self.run_tool_plan(plan)
                return "handled"

            session.pending_plan = plan

            self.out.line()
            for line in plan.display_lines():
                self.out.line(line)
            self.out.line()
            self.out.line(
                "This plan has not run yet. Use /run_plan to execute it."
            )
            self.out.line()
            return "handled"

        if action.action == "answer" and action.response:
            # M4: a weak-tier model's direct "answer" is discarded — in
            # live testing it parroted prompt-example text and invented
            # topics. Falling through sends the turn down the full reply
            # pipeline, where the provider sees beliefs, history, and
            # the anti-narration guardrails. Strong tiers keep the
            # shortcut.
            if self.session.config.model_tier() == "weak":
                return None

            self.history.append(("Aegis", action.response))
            self.out.reply(action.response)
            return "handled"

        return None

    def _ask_for_missing_inputs(self, request, missing):
        """M5: turn a tool call with missing required inputs into one
        clarifying question — and REMEMBER the request, so the user's
        answer actually completes it instead of vanishing. The file
        cases get natural phrasing; the generic case names what's
        needed."""
        missing = list(missing)
        tool_name = request.get("tool", "")

        self.session.pending_clarification = {
            "request": dict(request),
            "missing": missing,
        }

        if "path" in missing and "content" in missing:
            reply = (
                "Happy to do that — what should the file be called, "
                "and what should go in it?"
            )
        elif missing == ["content"]:
            reply = "Almost there — what should the file say?"
        elif missing == ["path"]:
            reply = "Sure — which file should I use? A name or path works."
        else:
            needs = ", ".join(missing)
            reply = (
                f"I can run {tool_name}, but I still need: {needs}. "
                "Give me that and I'll do it."
            )

        self.out.activity(
            f"Asked for missing inputs: {tool_name} "
            f"({', '.join(missing)})"
        )
        self.history.append(("Aegis", reply))
        self.out.reply(reply)

    _CANCEL_PHRASES = (
        "forget it", "never mind", "nevermind", "don't bother",
        "dont bother", "it's fine", "its fine", "leave it", "drop it",
        "cancel",
    )

    def _try_clarification_answer(self, message):
        """The reply to a clarifying ask fills the missing inputs and
        runs the completed request. One-shot; a cancel phrase drops it,
        and a message that reads as a fresh command is treated as one."""
        pending = self.session.pending_clarification

        if pending is None:
            return False

        self.session.pending_clarification = None
        lowered = message.strip().lower()

        if any(
            phrase in lowered for phrase in self._CANCEL_PHRASES
        ) or lowered.rstrip("?.! ") in self._NEGATIVES:
            self._reply_now("No problem — consider it dropped.")
            return True

        # A recognisable new command supersedes the old ask.
        if self.session.tool_router.parse(message) is not None:
            return False

        request = self._fill_missing_inputs(
            pending["request"], pending["missing"], message
        )

        if request is None:
            return False

        still_missing = self.session.tool_planner.validate(
            request["tool"], request["argument"]
        )

        if still_missing:
            # Partial answer (e.g. just the filename): keep asking.
            self._ask_for_missing_inputs(request, still_missing)
            return True

        result = self._run_tool_request(request, message)

        if result == "handled":
            return True  # the overwrite confirmation took over

        if result is not None:
            if result.success:
                self._reply_now(f"Done — {result.summary}")
            else:
                self._reply_now(f"That didn't work: {result.summary}")

        return True

    def _fill_missing_inputs(self, request, missing, message):
        """Merge the user's answer into the stored request. Returns the
        completed request, or None when the answer can't be applied."""
        tool_name = request.get("tool", "")
        answer = access.strip_permission_flags(message).strip()
        quoted = re.findall(r'"([^"]+)"', message) or re.findall(
            r"'([^']+)'", message
        )

        if tool_name in ("write_file", "append_file"):
            argument = str(request.get("argument", "") or "")
            path = argument.partition("::")[0].strip()
            content = argument.partition("::")[2].strip()
            filled_path = False

            if "path" in missing:
                found = self.session.tool_router._find_path(message)

                if found:
                    path = found
                    filled_path = True
                    answer = answer.replace(found, "").strip(" :,-")

            if "content" in missing:
                quoted_contents = [
                    text for text in quoted
                    if text.strip() and text != path
                ]

                if quoted_contents:
                    content = quoted_contents[-1].strip()
                elif filled_path:
                    # The message named the file; only marker-introduced
                    # text counts as content ("gavin.txt with hello") —
                    # naming filler like "call it" must not end up
                    # inside the file.
                    marker = re.search(
                        r"\b(?:with|saying|containing|that says)\s+(.+)",
                        answer,
                        re.IGNORECASE | re.DOTALL,
                    )
                    content = marker.group(1).strip() if marker else ""
                else:
                    content = answer.strip()

            completed = dict(request)
            completed["argument"] = f"{path} :: {content}".strip()
            return completed

        if len(missing) == 1:
            tool = self.session.tools.get(tool_name)
            value = (quoted[0] if quoted else answer).strip()

            if tool is None or not value:
                return None

            completed = dict(request)
            completed["argument"] = tool.encode_arguments(
                {missing[0]: value}
            )
            return completed

        return None

    def _is_explicit_memory_search(self, message):
        lowered = message.lower()

        return (
            "search memory" in lowered
            or "search memories" in lowered
            or "recall" in lowered
            or "look in memory" in lowered
            or "find memories" in lowered
            or "find memory" in lowered
        )

    def _is_explicit_project_inspection(self, message):
        """True when the user is genuinely asking about the Aegis
        project itself — not merely using the word "project" for their
        own venture."""
        lowered = message.lower()

        return any(
            phrase in lowered
            for phrase in (
                "project status",
                "project summary",
                "project overview",
                "project health",
                "project files",
                "summarize the project",
                "summarise the project",
                "the codebase",
                "your code",
                "your project",
                "your source",
                "your files",
                "git",
                "repo",
                "repository",
            )
        )

    def _is_explicit_test_run(self, message):
        lowered = message.lower()

        return (
            "run tests" in lowered
            or "run the tests" in lowered
            or "run pytest" in lowered
            or "pytest" in lowered
            or "test suite" in lowered
            or "project health" in lowered
        )

    # -- goals -----------------------------------------------------------------

    def _try_plan_request(self, message):
        """"help me plan X" / "make a plan for X" / "set this as a
        goal" — the planning engine breaks the goal into tracked
        tasks. Handled by the architecture, never left to the model:
        a reply may only claim a goal was set when one actually was."""
        title = parse_plan_request(message)

        if not title:
            goal_title = parse_goal_request(message)

            if goal_title is None:
                return False

            # "set this as a goal": the subject is what we were just
            # talking about.
            title = goal_title or self._recent_topic()

            if not title:
                self._reply_now(
                    "Happy to set a goal — what should it be?"
                )
                return True

        self.out.activity(f"Planning goal: {title}")
        goal = self.session.goal_planner.create_goal(title)

        self.out.line()
        self.out.line(f"Goal: {goal['title']}")
        self.out.line("-" * (len(goal["title"]) + 6))

        for index, task in enumerate(goal["tasks"], start=1):
            self.out.line(f"  {index}. {task['description']}")

        self.out.line()
        self.out.line(
            "I'll track this. Tell me when you finish a step "
            "('I finished ...') or hit a wall ('I'm stuck on ...'). "
            "/goals shows progress."
        )
        self.out.line()

        reply = f"Plan created for: {goal['title']}"
        self.history.append(("Aegis", reply))
        return True

    def _recent_topic(self, max_words=14):
        """What we were just talking about: the user's most recent
        substantive message, trimmed to a workable title."""
        owner = self.session.config.owner

        for speaker, text in reversed(self.history[:-1]):
            if speaker != owner:
                continue

            words = text.strip().split()

            if len(words) >= 5:
                return " ".join(words[:max_words])

        return ""

    def _track_goal_progress(self, message):
        """Mechanical progress tracking from conversation."""
        session = self.session
        actions = []

        done_text = parse_done_statement(message)

        if done_text:
            match = session.goal_planner.match_task(done_text)

            if match:
                task, goal = match
                outcome = session.goal_planner.complete_task(
                    task, goal
                )
                self.out.activity(
                    f"Task done: {task['description']}"
                )
                actions.append(
                    f"Marked task done: {task['description']} "
                    f"(goal: {goal['title']})"
                )

                if outcome == "completed":
                    self.out.activity(
                        f"Goal completed: {goal['title']}"
                    )
                    actions.append(
                        f"Goal COMPLETED: {goal['title']}"
                    )

        blocked_text = parse_blocked_statement(message)

        if blocked_text:
            match = session.goal_planner.match_task(blocked_text)

            if match:
                task, goal = match
                session.goal_planner.block_task(task, message)
                self.out.activity(
                    f"Task blocked: {task['description']}"
                )
                actions.append(
                    f"Marked task blocked: {task['description']}"
                )

                added = session.goal_planner.replan_blocked(
                    session.goal_planner.get_goal(goal["id"])
                )

                for step in added:
                    self.out.activity(f"Replanned: {step}")
                    actions.append(
                        f"Added alternative step: {step}"
                    )

        return actions

    # -- forgetting ----------------------------------------------------------

    def _try_forget(self, message):
        """Natural retraction: "forget about my dog", "please forget
        that I said X". ("don't forget" means the opposite.)"""
        lowered = message.lower()

        if "forget" not in lowered:
            return False

        if "don't forget" in lowered or "never forget" in lowered or (
            "dont forget" in lowered
        ):
            return False

        match = re.search(
            r"\bforget\s+(?:about\s+)?(?:my\s+|the\s+|that\s+)?"
            r"([\w][\w' -]{2,40})",
            message,
            re.IGNORECASE,
        )

        if not match:
            return False

        target = match.group(1).strip().rstrip(".!?,")
        belief = self.session.retract_belief(
            target,
            f"{self.session.config.owner} asked me to forget it: "
            f"\"{message}\"",
        )

        if belief is None:
            return False  # nothing matched — let conversation handle it

        self.out.activity(f"Retracted belief: {belief.title}")

        reply = (
            f"Done — I've let go of \"{belief.title}\". It won't "
            "shape my replies anymore, and you can re-state it "
            "anytime if that changes."
        )
        self.history.append(("Aegis", reply))
        self.out.reply(reply)
        return True

    # -- confirmed beliefs ---------------------------------------------------

    def _try_confirmed_belief(self, message):
        session = self.session
        belief_text = self._confirmed_belief_text(message)

        if not belief_text:
            return False

        title = self._belief_title_from_text(belief_text)

        experience = Experience(
            content=message, source="user_confirmed_belief"
        )
        observation = self._confirmed_observation(
            experience,
            title,
            belief_text,
            "Gavin explicitly asked Aegis to save this as a belief.",
        )
        confirmation = self._confirmed_observation(
            experience,
            title,
            belief_text,
            "Gavin explicitly confirmed this belief should be "
            "remembered.",
        )

        knowledge = session.mind.knowledge
        knowledge.add_experience(experience)
        knowledge.add_observation(observation)
        knowledge.add_observation(confirmation)

        existing = knowledge.find_belief(title)

        if existing:
            existing.add_evidence(observation)
            existing.add_evidence(confirmation)
            existing.add_history(
                "Updated from explicit user confirmation."
            )
            accepted, rejected = [], []
        else:
            candidate = CandidateBelief(
                title=title, understanding=belief_text, confidence=90
            )
            candidate.add_evidence(observation)
            candidate.add_evidence(confirmation)
            knowledge.add_candidate(candidate)
            accepted, rejected = session.cycle.reflect()

        session.store.save_cycle(
            experience=experience,
            observation=observation,
            proposals=[],
            candidates=knowledge.semantic.candidate_beliefs,
            beliefs=knowledge.semantic.beliefs,
        )
        session.store.save_cycle(
            experience=experience,
            observation=confirmation,
            proposals=accepted + rejected,
            candidates=knowledge.semantic.candidate_beliefs,
            beliefs=knowledge.semantic.beliefs,
        )

        reply = f"I saved that as a user-confirmed belief: {title}."
        self.history.append(("Aegis", reply))

        self.out.activity(f"Wrote belief: {title}")
        self.out.reply(reply)
        return True

    def _confirmed_observation(
        self, experience, title, belief_text, reason
    ):
        analysis = ObservationAnalysis(
            topic="User Confirmed Belief",
            summary=belief_text,
            reason=reason,
            confidence=100,
            importance="High",
            possible_beliefs=[title],
        )

        return Observation(experience, analysis)

    def _confirmed_belief_text(self, message):
        lowered = message.lower()

        if "belief" not in lowered:
            return ""

        markers = [
            "belief that",
            "belief:",
            "remember that",
            "save that",
        ]

        for marker in markers:
            index = lowered.find(marker)

            if index >= 0:
                text = message[index + len(marker):].strip()

                if text:
                    return text

        return ""

    def _belief_title_from_text(self, text):
        lowered = text.lower()

        if (
            "gavin" in lowered
            and "aegis" in lowered
            and "team" in lowered
        ):
            return "Gavin and Aegis are a team"

        if "gavin" in lowered and "best for you" in lowered:
            return "Gavin wants the best for Aegis"

        words = [
            word.strip(".,!?;:()[]{}\"'") for word in text.split()
        ]
        words = [word for word in words if word]

        title_words = words[:8] or ["User", "Confirmed", "Belief"]
        return " ".join(title_words).capitalize()

    # -- deterministic special answers ---------------------------------------

    def _try_access_mode_guidance(self, message):
        lowered = message.lower()

        if not (
            "permission" in lowered
            or "permissions" in lowered
            or "full access" in lowered
        ):
            return False

        if not (
            "everything" in lowered
            or "do everything" in lowered
            or "full access" in lowered
        ):
            return False

        self.out.reply(
            "I hear you. To deliberately enable that, use "
            "/full_access on. I will not switch into full access from "
            "casual wording."
        )
        return True

    def _try_tool_access_answer(self, message):
        session = self.session
        lowered = message.lower()

        if not (
            "do you have access" in lowered
            or "have access now" in lowered
            or "can you access" in lowered
            or "can you use tools" in lowered
        ):
            return False

        read_tools = [
            tool.name
            for tool in session.tools.list()
            if not tool.requires_write_permission
        ]
        write_tools = [
            tool.name
            for tool in session.tools.list()
            if tool.requires_write_permission
        ]

        self.out.line()
        self.out.line(
            "Aegis > Yes. I have registered project tools available."
        )
        self.out.line(f"Access mode: {session.access_mode}")
        self.out.line(f"Read tools : {', '.join(read_tools)}")
        self.out.line(f"Write tools: {', '.join(write_tools)}")

        if session.access_mode == "full_access":
            self.out.line("Writes may run through registered write tools.")
        else:
            self.out.line("Writes still need explicit permission.")

        self.out.line()
        return True

    def _try_tool_failure_explanation(self, message):
        """When the user asks why the last tool didn't work, answer from
        the actual recorded failure (permission vs argument vs other) —
        don't let the model guess, which is what produced the vague 'I
        can't tell for sure' reply in testing."""
        failure = self.session.last_tool_failure

        if failure is None:
            return False

        lowered = message.lower()

        inquiries = (
            "why couldn't you",
            "why couldnt you",
            "why did that fail",
            "why did it fail",
            "why didn't that work",
            "why didnt that work",
            "why did that not work",
            "what went wrong",
            "is it a permission",
            "was it a permission",
            "permission error",
            "permission issue",
        )

        if not any(phrase in lowered for phrase in inquiries):
            return False

        summary = failure.summary
        tool = failure.tool_name

        if summary.startswith("Blocked:"):
            reply = (
                f"Yes — that was a permission issue. The {tool} tool can "
                "change the project, so it needs explicit write "
                "permission. Grant it by saying so in your message (e.g. "
                "\"you have my permission\") or turn on /full_access, and "
                "I'll be able to run it."
            )
        else:
            reply = (
                f"It wasn't a permission problem — the {tool} tool "
                f"couldn't use what I gave it. It reported: \"{summary}\" "
                "If you give me the specifics (for a file: a path and the "
                "content), I can run it cleanly."
            )

        # Answered — don't keep re-explaining a now-discussed failure.
        self.session.last_tool_failure = None

        self.history.append(("Aegis", reply))
        self.out.reply(reply)
        return True

    # -- workspace switching (A3) ---------------------------------------------

    _WORKSPACE_PATTERNS = (
        r"set (?:your |the |my )?"
        r"work(?:ing)? (?:directory|folder|dir) to\s+(.+)",
        r"set (?:your |the )?workspace to\s+(.+)",
        r"change (?:your |the |my )?"
        r"work(?:ing)? (?:directory|folder|dir) to\s+(.+)",
        r"switch (?:your |the )?workspace to\s+(.+)",
        r"your workspace is\s+(.+)",
        r"make\s+(.+?)\s+your (?:workspace|working (?:directory|folder))",
    )

    _AFFIRMATIVES = {
        "yes", "yes please", "yep", "yeah", "sure", "ok", "okay",
        "confirm", "confirmed", "go ahead", "do it", "please do",
    }

    _NEGATIVES = {
        "no", "no thanks", "nope", "cancel", "stop", "don't", "dont",
    }

    def _try_workspace_switch(self, message):
        """A3: explicit natural phrasing switches the working directory
        deterministically. Already-granted roots switch immediately; a
        new root states the resolved path and asks for a yes/no first —
        a grant is never inferred from casual chat."""
        target = self._workspace_target(message)

        if target is None:
            return False

        from aegis.interface import workspace as workspace_grants

        try:
            resolved = workspace_grants.validate(
                workspace_grants.resolve_request(target)
            )
        except workspace_grants.WorkspaceError as error:
            self._reply_now(str(error))
            return True

        session = self.session
        granted = str(resolved) in session.config.granted_roots or (
            resolved == session.config.project_root
        )

        if granted:
            session.set_workspace(resolved)
            self.out.activity(f"Workspace switched: {resolved}")
            self._reply_now(f"Done — I'm now working in {resolved}.")
            return True

        session.pending_workspace = resolved
        self._reply_now(
            f"That resolves to {resolved}. I haven't been granted that "
            "folder before — shall I make it my working directory? "
            "(yes / no)"
        )
        return True

    def _try_workspace_confirmation(self, message):
        """The yes/no answer to a pending workspace grant. One-shot:
        whatever the user says next, the pending grant is cleared, so it
        can never fire later by surprise."""
        pending = self.session.pending_workspace

        if pending is None:
            return False

        self.session.pending_workspace = None
        lowered = message.strip().lower().rstrip("?.! ")

        if lowered in self._AFFIRMATIVES:
            self.session.set_workspace(pending)
            self.out.activity(f"Workspace granted: {pending}")
            self._reply_now(
                f"Granted — I'm now working in {pending}. Say \"set "
                "working directory to <folder>\" anytime to move again."
            )
            return True

        if lowered in self._NEGATIVES:
            current = self.session.tool_context.workspace_root
            self._reply_now(
                f"No problem — I'll stay in {current}."
            )
            return True

        # Anything else: drop the pending grant and let the message be
        # handled normally.
        return False

    def _workspace_target(self, message):
        for pattern in self._WORKSPACE_PATTERNS:
            match = re.search(pattern, message, re.IGNORECASE)

            if match:
                return self._clean_folder_phrase(match.group(1))

        # "work in <X>" only when X is clearly a place on disk — a named
        # folder or something path-shaped. "work in peace" stays chat.
        match = re.search(r"\bwork in\s+(.+?)\s*[?.!]*$", message,
                          re.IGNORECASE)

        if match:
            candidate = self._clean_folder_phrase(match.group(1))

            from aegis.interface import workspace as workspace_grants

            if candidate.lower() in workspace_grants.NAMED_FOLDERS or (
                self._looks_like_path(candidate)
            ):
                return candidate

        return None

    @staticmethod
    def _clean_folder_phrase(text):
        """Normalise "my documents folder" → "my documents": people
        append folder-words that aren't part of the name."""
        cleaned = text.strip().rstrip("?.!").strip("\"'").strip()
        lowered = cleaned.lower()

        for suffix in (" folder", " directory", " dir"):
            if lowered.endswith(suffix):
                cleaned = cleaned[: -len(suffix)].strip()
                lowered = cleaned.lower()

        return cleaned

    @staticmethod
    def _looks_like_path(text):
        return (
            "/" in text
            or "\\" in text
            or text.startswith("~")
            or bool(re.match(r"^[A-Za-z]:", text))
        )

    def _reply_now(self, reply):
        self.history.append(("Aegis", reply))
        self.out.reply(reply)

    def _try_folder_access_answer(self, message):
        """A request to be granted a folder is answered with the real
        mechanism: workspaces exist (A1-A3), but a grant must be asked
        for explicitly — never inferred from casual phrasing like "you
        can have access to my stuff"."""
        lowered = message.lower()

        mentions_workspace = any(
            word in lowered
            for word in ("folder", "directory", "workspace")
        )

        if not mentions_workspace:
            return False

        grants_access = any(
            phrase in lowered
            for phrase in (
                "access to",
                "give you access",
                "you access",
                "prototype",
                "work inside",
                "work in there",
                "your own",
            )
        )

        if not grants_access:
            return False

        self.out.reply(
            "Thanks — I can work in a folder you choose, but I only "
            "take a grant when it's explicit. Say \"set working "
            "directory to <folder>\" (e.g. \"set working directory to "
            "my documents folder\") or use /workspace set <folder>, "
            "and I'll confirm the exact path with you before I treat "
            "it as my workspace."
        )
        return True

    def _try_contextual_file_edit(self, message):
        session = self.session

        if not session.last_read_file_path:
            return False

        replacement = self._contextual_replacement(message)

        if not replacement:
            return False

        old_text, new_text = replacement
        request = {
            "tool": "replace_text",
            "argument": (
                f"{session.last_read_file_path} :: "
                f"{old_text} => {new_text}"
            ),
            "allow_write": access.write_allowed(
                message, session.access_mode
            ),
        }

        self._run_tool_request(request, message)
        return True

    def _contextual_replacement(self, message):
        lowered = message.lower()

        if "that file" not in lowered and "this file" not in lowered:
            return None

        quoted = re.findall(r'"([^"]+)"', message)

        if len(quoted) >= 2:
            return quoted[0], quoted[1]

        single_quoted = re.findall(r"'([^']+)'", message)

        if len(single_quoted) >= 2:
            return single_quoted[0], single_quoted[1]

        match = re.search(
            r"(?:where it says|replace|change)\s+(.+?)\s+"
            r"(?:change that to|change it to|to|with)\s+(.+)",
            message,
            re.IGNORECASE,
        )

        if not match:
            return None

        return (
            match.group(1).strip(),
            access.strip_permission_flags(match.group(2)).strip(),
        )

    def _try_show_last_file(self, message):
        """"show me the file you just made" reads the file that was
        actually written — deterministically, so a weak model can't
        mis-map it to list_files or hallucinate the contents."""
        path = self.session.last_written_file_path

        if not path:
            return False

        lowered = message.lower()

        phrases = (
            "file you just made",
            "file you just created",
            "file you just wrote",
            "file you just saved",
            "show me what you wrote",
            "show me what's inside",
            "show me whats inside",
            "read it back",
            "what's in the file",
            "whats in the file",
        )

        if not any(phrase in lowered for phrase in phrases):
            return False

        # A message naming a concrete file goes through normal routing.
        if re.search(r"[\w-]+\.[A-Za-z0-9]+", message):
            return False

        self._run_tool_request(
            {"tool": "read_file", "argument": path, "allow_write": False},
            message,
        )
        return True

    def _try_identity_belief_answer(self, message):
        session = self.session
        lowered = message.lower()

        if self._asks_team_identity_question(lowered):
            belief = session.mind.knowledge.find_belief(
                "Gavin and Aegis are a team"
            )

            if belief:
                self.out.reply(
                    "Yes. We are a team. I have that saved as a stable "
                    "belief, and I should use it when I answer you."
                )
                return True

        if self._asks_aegis_identity_question(lowered):
            model = session.config.model_for("default")

            self.out.reply(
                "I am Aegis, the system you are building. "
                f"{model or 'The current model'} is just the LLM "
                "provider running part of me."
            )
            return True

        return False

    def _asks_team_identity_question(self, lowered):
        return (
            "are we a team" in lowered
            or "we a team" in lowered
            or "are you and me a team" in lowered
            or "are me and you a team" in lowered
        )

    def _asks_aegis_identity_question(self, lowered):
        return (
            "you are project aegis" in lowered
            or "you are aegis" in lowered
            or "you are the thing" in lowered
            or "you are qwen" in lowered
            or "just the llm" in lowered
        )
