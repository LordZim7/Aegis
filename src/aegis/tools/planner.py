"""Tool planner: sanitizes LLM-proposed tool requests and plans.

Unknown tools are dropped. allow_write is forced False for read-only
tools and requires BOTH the LLM asking AND the user granting for write
tools — the model can never grant itself write access.
"""

from aegis.tools.plan import ToolPlan


class ToolPlanner:

    def __init__(self, registry):
        self.registry = registry

    def available_tools(self):
        """Full self-descriptions for every tool — name, inputs,
        outputs, side effects, capabilities. The LLM reads these to pick
        and call tools; nothing here is tool-specific."""
        return [tool.spec() for tool in self.registry.list()]

    def validate(self, tool_name, argument):
        """Names of the tool's required inputs missing from a proposed
        argument (mapping or encoded string). An unknown tool validates
        clean — sanitize drops it anyway. Lets the chat layer ask a
        clarifying question instead of dispatching a doomed call."""
        tool = self.registry.get(tool_name)

        if not tool:
            return []

        return tool.missing_inputs(argument)

    def sanitize_plan(self, plan, user_allowed_write=False):
        steps = []

        for step in plan.steps:
            sanitized = self.sanitize_tool_request(
                step, user_allowed_write
            )

            if sanitized:
                steps.append(sanitized)

        return ToolPlan(
            name=plan.name, steps=steps, explanation=plan.explanation
        )

    def sanitize_tool_request(self, request, user_allowed_write=False):
        tool_name = request.get("tool", "")
        tool = self.registry.get(tool_name)

        if not tool:
            return None

        allow_write = bool(request.get("allow_write", False))

        if tool.requires_write_permission:
            allow_write = allow_write and user_allowed_write
        else:
            allow_write = False

        return {
            "tool": tool_name,
            "argument": self._resolve_argument(tool, request),
            "allow_write": allow_write,
        }

    # Keys that are part of the request envelope, never tool inputs.
    _ENVELOPE_KEYS = {"tool", "argument", "allow_write"}

    def _resolve_argument(self, tool, request):
        """Get the argument string for a tool. Prefer an explicit
        ``argument``; otherwise fall back to any top-level keys that look
        like the tool's own inputs — the LLM frequently emits
        ``{"tool": "write_file", "path": ..., "content": ...}`` with no
        ``argument`` field, and without this the write silently encodes
        to an empty string and fails."""
        raw = request.get("argument", "")

        if raw not in (None, "", {}):
            return self._normalize_argument(tool, raw)

        mapping = {
            key: value
            for key, value in request.items()
            if key not in self._ENVELOPE_KEYS and value not in (None, "")
        }

        if mapping:
            return tool.encode_arguments(mapping)

        return ""

    def _normalize_argument(self, tool, argument):
        """Coerce whatever the LLM proposed into the tool's argument
        string. Dict arguments are handed to the tool itself to encode —
        each tool owns its own wire format, so the planner stays
        tool-agnostic."""
        if argument is None:
            return ""

        if isinstance(argument, str):
            return argument

        if isinstance(argument, dict):
            return tool.encode_arguments(argument)

        if isinstance(argument, list):
            return " ".join(str(item) for item in argument)

        return str(argument)
