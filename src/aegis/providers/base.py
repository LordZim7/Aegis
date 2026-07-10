"""Provider extension contract.

A provider is a replaceable LLM backend. To plug one in:

    from aegis.providers.base import Provider
    from aegis.providers.registry import register_provider

    @register_provider("myprovider")
    class MyProvider(Provider):
        def _chat(self, prompt, role="default"):
            ...  # send prompt to your model, return its text reply

Only the transport (_chat) is provider-specific. Prompt text, JSON
parsing, and safe fallbacks all live here and in aegis.prompts — a
provider can never bypass the belief manager, reflection, or tool
permission rules.
"""

import json

from aegis import prompts
from aegis.core.models import ObservationAnalysis
from aegis.tools.plan import AgentAction, ToolPlan


class Provider:

    name = "base"

    def __init__(self, config):
        self.config = config

        # One class may be registered under several names (e.g. two
        # Ollama variants); report the name actually configured.
        # (create_provider overrides this with the exact requested name.)
        configured = getattr(config, "provider_name", None)

        if configured:
            self.name = configured

        # M6: an optional second provider that handles the structured
        # (JSON) calls — perception, agent actions, tool plans — so a
        # cheap local chat model can lean on a stronger model for
        # exactly the calls weak models fumble. None = self.
        self.structured = None

    # -- transport (the only thing a subclass must implement) ----------

    def _chat(self, prompt, role="default"):
        raise NotImplementedError

    # -- perception -----------------------------------------------------

    # Compact schema hints for the JSON self-repair nudge (see
    # _chat_json). Short on purpose to keep repair calls cheap.
    _PERCEPTION_SCHEMA = (
        '{"topic": str, "summary": str, "reason": str, '
        '"confidence": int, "importance": "Low|Medium|High", '
        '"possible_beliefs": [str]}'
    )
    _AGENT_ACTION_SCHEMA = (
        '{"action": "answer|tool|plan", "response": str, "tool": str, '
        '"argument": str, "allow_write": bool, "plan": null|{...}}'
    )
    _TOOL_PLAN_SCHEMA = (
        '{"name": str, "explanation": str, "steps": '
        '[{"tool": str, "argument": str, "allow_write": bool}]}'
    )

    def _carrier_tier(self):
        """The declared tier of the model that will actually carry a
        structured call — the delegate when one is wired (M6), else this
        provider. Defaults to weak on any doubt."""
        carrier = self.structured or self

        try:
            return self.config.model_tier(provider=carrier.name)
        except Exception:
            return "weak"

    def analyse(self, experience):
        prompt = prompts.build_perception_prompt(
            experience, tier=self._carrier_tier()
        )

        try:
            data = self._chat_json(
                prompt, schema=self._PERCEPTION_SCHEMA
            )
        except Exception as error:
            return ObservationAnalysis(
                topic="System",
                summary=(
                    f"Aegis could not reach the {self.name} provider."
                ),
                reason=str(error),
                confidence=0,
                importance="Low",
                possible_beliefs=[],
            )

        if data is None:
            return ObservationAnalysis(
                topic="Unstructured Input",
                summary=experience.content[:120],
                reason=(
                    "The perception model did not return valid JSON."
                ),
                confidence=0,
                importance="Low",
                possible_beliefs=[],
            )

        return ObservationAnalysis(
            topic=_as_text(data.get("topic"), "General"),
            summary=_as_text(data.get("summary"), ""),
            reason=_as_text(data.get("reason"), ""),
            confidence=_as_int(data.get("confidence"), 0),
            importance=_as_text(data.get("importance"), "Low"),
            possible_beliefs=_as_text_list(data.get("possible_beliefs")),
        )

    # -- conversation ----------------------------------------------------

    def reply(self, context):
        """Generate a reply from a ConversationContext. Providers are
        stateless: everything they may know arrives in the context."""
        prompt = prompts.build_reply_prompt(context)

        try:
            return self._chat(prompt)
        except Exception as error:
            return (
                "I heard you, but I could not reach the "
                f"{self.name} provider for a full reply yet. "
                f"Technical detail: {error}"
            )

    # -- agency ------------------------------------------------------------

    def propose_tool_plan(self, user_message, available_tools):
        prompt = prompts.build_tool_plan_prompt(
            user_message, available_tools, tier=self._carrier_tier()
        )

        try:
            data = self._chat_json(
                prompt, role="planner", schema=self._TOOL_PLAN_SCHEMA
            )
        except Exception:
            return None

        if data is None:
            return None

        return ToolPlan(
            name=data.get("name", "llm_tool_plan"),
            explanation=data.get("explanation", ""),
            steps=data.get("steps", []),
        )

    def propose_agent_action(
        self, user_message, available_tools, access_mode
    ):
        prompt = prompts.build_agent_action_prompt(
            user_message,
            available_tools,
            access_mode,
            tier=self._carrier_tier(),
        )

        try:
            data = self._chat_json(
                prompt, role="planner", schema=self._AGENT_ACTION_SCHEMA
            )
        except Exception:
            return None

        if data is None:
            return None

        plan = None
        plan_data = data.get("plan")

        if isinstance(plan_data, dict) and plan_data.get("steps"):
            plan = ToolPlan(
                name=plan_data.get("name", "agent_tool_plan"),
                explanation=plan_data.get("explanation", ""),
                steps=plan_data.get("steps", []),
            )

        return AgentAction(
            action=data.get("action", "answer"),
            response=data.get("response", ""),
            tool=data.get("tool", ""),
            argument=_agent_argument(data),
            allow_write=bool(data.get("allow_write", False)),
            plan=plan,
        )

    # -- helpers ------------------------------------------------------------

    def _chat_json(self, prompt, role="default", schema=None):
        """Send a prompt that must come back as JSON, with ONE cheap
        repair attempt when it doesn't. Weak models frequently wrap JSON
        in prose or drop a brace; a single 'that wasn't JSON, try again'
        recovers most of those without an unbounded retry loop.

        Transport errors from the FIRST call propagate (callers already
        turn those into their own fallbacks). A failed repair returns
        None. Returns a dict or None.

        When a structured delegate is wired (M6), it carries these calls
        instead of the conversational model."""
        target = self.structured or self

        content = target._chat(prompt, role=role)

        data = self._extract_json(content)

        if data is not None:
            return data

        repair = prompts.build_json_repair_prompt(content, schema)

        try:
            repaired = target._chat(repair, role=role)
        except Exception:
            return None

        return self._extract_json(repaired)

    @staticmethod
    def _extract_json(content):
        content = content.strip()

        if content.startswith("```"):
            lines = content.splitlines()

            if lines[0].startswith("```"):
                lines = lines[1:]

            if lines and lines[-1].startswith("```"):
                lines = lines[:-1]

            content = "\n".join(lines)

        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            return None

        return data if isinstance(data, dict) else None


# -- LLM output coercion -------------------------------------------------
# The perception JSON is untrusted: a model may return a scalar field
# (topic/summary/reason/importance) as an array, or nest lists inside
# possible_beliefs. The architecture — not the model — decides the shape,
# so we coerce here before any of it reaches SQL binds or str.join.


def _as_text(value, default=""):
    if value is None:
        return default

    if isinstance(value, str):
        return value

    if isinstance(value, (list, tuple)):
        return " ".join(_as_text(item) for item in value)

    return str(value)


def _as_text_list(value):
    if value is None:
        return []

    if isinstance(value, (list, tuple)):
        return [_as_text(item) for item in value]

    return [_as_text(value)]


def _as_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


# Keys that belong to the agent-action envelope, never to a tool's inputs.
_AGENT_ENVELOPE = {"action", "response", "tool", "argument", "allow_write",
                   "plan"}


def _agent_argument(data):
    """The tool argument for a single-tool agent action. Prefer an
    explicit ``argument``; otherwise fall back to any top-level keys that
    look like tool inputs — models routinely emit
    ``{"action": "tool", "tool": "write_file", "path": ..., "content": ...}``
    with no ``argument`` field, and dropping those keys silently dooms the
    call (the file never gets its path/content). The tool encodes the dict
    via its own contract downstream."""
    argument = data.get("argument", "")

    if argument not in (None, "", {}):
        return argument

    extra = {
        key: value
        for key, value in data.items()
        if key not in _AGENT_ENVELOPE and value not in (None, "")
    }

    return extra or ""
