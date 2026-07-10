"""Tool extension contract.

To plug in a tool, subclass Tool and describe it. The metadata is what
lets the LLM discover and call the tool and the permission layer reason
about it — no tool-specific code lives anywhere central:

    from aegis.tools.base import Tool, ToolParam, ToolResult
    from aegis.tools.registry import register_tool

    @register_tool
    class MyTool(Tool):
        name = "my_tool"
        description = "What it does."
        capabilities = ("read",)          # write/filesystem/process/...
        returns = "What it produces."
        inputs = (
            ToolParam("target", required=True, aliases=("path",)),
            ToolParam("verbose", type="boolean", flag=True),
        )
        # requires_write_permission is implied by the "write" capability.

        def run(self, context, argument):
            return ToolResult(self.name, True, "did the thing")

`inputs` drive encode_arguments (dict -> the argument string run()
receives), so a new tool works with the planner and LLM immediately.
Override encode_arguments only for a bespoke wire format.

ToolContext.resolve_project_path is the SECURITY BOUNDARY: every path a
tool touches must go through it, and it refuses anything outside the
project root. Never bypass it.
"""

from dataclasses import dataclass
from pathlib import Path


# Capability tags a tool may declare. They describe what a tool can reach
# so the router/LLM and the permission layer can reason about it instead
# of hardcoding tool names. "write" implies requires_write_permission.
CAPABILITIES = {
    "read",        # observes state without changing it
    "write",       # changes files in the project
    "filesystem",  # touches the file tree
    "process",     # runs a subprocess
    "network",     # reaches the internet
    "memory",      # reads/searches Aegis' own memory
}


@dataclass(frozen=True)
class ToolParam:
    """One declared input to a tool.

    ``flag=True`` inputs encode as ``--name value`` (or bare ``--name``
    for booleans); positional inputs encode as space-separated values, in
    declaration order. ``aliases`` are alternate keys the LLM might use.
    """

    name: str
    type: str = "string"  # string | text | integer | boolean | path
    required: bool = False
    description: str = ""
    aliases: tuple = ()
    flag: bool = False

    def read(self, mapping):
        """First present value under this param's name or any alias."""
        for key in (self.name, *self.aliases):
            if key in mapping and mapping[key] not in (None, ""):
                return mapping[key]
        return None

    @property
    def flag_token(self):
        return "--" + self.name.replace("_", "-")

    def signature(self):
        mark = "" if self.required else "?"
        return f"{self.name}{mark}:{self.type}"


class ToolResult:

    def __init__(
        self,
        tool_name,
        success,
        summary,
        details=None,
        changed=False,
    ):
        self.tool_name = tool_name
        self.success = success
        self.summary = summary
        self.details = details or []
        self.changed = changed

    def as_text(self):
        lines = [
            f"Tool: {self.tool_name}",
            f"Status: {'success' if self.success else 'failed'}",
            f"Changed: {'yes' if self.changed else 'no'}",
            "",
            self.summary,
        ]

        if self.details:
            lines.append("")
            lines.extend(self.details)

        return "\n".join(lines)


class ToolContext:
    """The sandbox for tools. Two roots, deliberately distinct:

    - ``project_root`` is the fixed Aegis repo. Project and testing tools
      (git status, pytest, the venv) always operate here.
    - ``workspace_root`` is the ACTIVE working directory file tools
      operate in. It defaults to ``project_root`` (so nothing changes
      until a workspace is granted) but can be relocated to a user-chosen
      folder. The sandbox never disappears — it moves: every workspace
      path still resolves against ``workspace_root`` and cannot escape
      above it.
    """

    def __init__(self, project_root, mind=None, workspace_root=None):
        self.project_root = Path(project_root).resolve()
        self.workspace_root = (
            Path(workspace_root).resolve()
            if workspace_root
            else self.project_root
        )
        self.mind = mind

    def set_workspace(self, path):
        """Point file tools at a new active workspace root. Callers are
        responsible for validating the grant first (see
        interface/workspace.py)."""
        self.workspace_root = Path(path).resolve()

    # -- workspace-scoped (file tools list/read/write/find here) --------

    def resolve_path(self, path):
        requested = (self.workspace_root / path).resolve()

        if not self._inside(requested, self.workspace_root):
            raise ValueError(
                "Tool paths must stay inside the active workspace."
            )

        return requested

    # Backward-compatible name; every file tool calls this.
    def resolve_project_path(self, path):
        return self.resolve_path(path)

    def relative_path(self, path):
        return Path(path).resolve().relative_to(self.workspace_root)

    # -- Aegis-project-scoped (project/testing/self tools) --------------

    def relative_to_project(self, path):
        return Path(path).resolve().relative_to(self.project_root)

    def _inside(self, path, root):
        try:
            path.relative_to(root)
            return True
        except ValueError:
            return False


class Tool:

    name = ""
    description = ""
    requires_write_permission = False

    # -- self-description (Phase 6) ---------------------------------------
    # Declarative metadata. Safe defaults keep older tools valid; new
    # tools should fill these in so the LLM and permission layer can
    # reason about a tool without any tool-specific code elsewhere.
    inputs = ()          # sequence of ToolParam
    returns = ""         # one line: what the tool produces
    capabilities = ()    # sequence of CAPABILITIES tags

    def run(self, context, argument):
        raise NotImplementedError("Tools must implement run().")

    def blocked(self):
        return ToolResult(
            tool_name=self.name,
            success=False,
            summary=(
                "Blocked: write permission not granted. This tool can "
                "change the project, so it needs explicit permission."
            ),
            details=[
                "Grant it by adding --allow-write to your message, or "
                "turn on full access with /full_access on.",
            ],
        )

    # -- argument encoding -------------------------------------------------

    def encode_arguments(self, mapping):
        """Turn a ``{name: value}`` mapping (as the LLM proposes) into
        this tool's single argument string, driven by its declared
        ``inputs``. Positional params first, in order, then flags. Tools
        with a bespoke wire format (e.g. ``path :: content``) override
        this — the encoding lives with the tool, not in a central planner.
        """
        positional, flags = [], []

        for param in self.inputs:
            value = param.read(mapping)

            if value is None:
                continue

            if param.flag:
                if param.type == "boolean":
                    if _truthy(value):
                        flags.append(param.flag_token)
                else:
                    flags.append(f"{param.flag_token} {value}")
            else:
                positional.append(str(value))

        return " ".join([*positional, *flags]).strip()

    # -- validation ----------------------------------------------------------

    def missing_inputs(self, argument):
        """Names of required inputs absent from a proposed argument —
        the check that lets Aegis ask a clarifying question instead of
        dispatching a call that is guaranteed to fail. Mappings are
        checked against the declared ``inputs``; strings are only
        flagged when empty (a non-empty wire format is the tool's own
        business — tools with a bespoke format override this alongside
        ``encode_arguments``)."""
        required = [param for param in self.inputs if param.required]

        if isinstance(argument, dict):
            return [
                param.name
                for param in required
                if param.read(argument) is None
            ]

        if not str(argument or "").strip():
            return [param.name for param in required]

        return []

    # -- introspection -----------------------------------------------------

    @classmethod
    def side_effects(cls):
        caps = set(cls.capabilities)

        if "write" in caps:
            return "Writes to the project (needs permission)."
        if "process" in caps:
            return "Runs a subprocess."
        if "network" in caps:
            return "Reaches the internet."

        return "None - read-only."

    @classmethod
    def spec(cls):
        """A structured, serialisable description of the tool."""
        return {
            "name": cls.name,
            "description": cls.description,
            "inputs": [
                {
                    "name": param.name,
                    "type": param.type,
                    "required": param.required,
                    "description": param.description,
                }
                for param in cls.inputs
            ],
            "returns": cls.returns,
            "capabilities": list(cls.capabilities),
            "side_effects": cls.side_effects(),
            "requires_write_permission": cls.requires_write_permission,
        }

    @classmethod
    def describe(cls):
        """Compact human/LLM-facing text for one tool."""
        if cls.inputs:
            args = ", ".join(param.signature() for param in cls.inputs)
        else:
            args = "none"

        lines = [
            f"{cls.name}: {cls.description}",
            f"  inputs: {args}",
        ]

        if cls.returns:
            lines.append(f"  returns: {cls.returns}")

        lines.append(f"  effects: {cls.side_effects()}")

        return "\n".join(lines)


def _truthy(value):
    if isinstance(value, str):
        return value.strip().lower() not in ("", "false", "no", "0")

    return bool(value)
