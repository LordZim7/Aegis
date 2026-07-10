"""Tool registry: the plug point for tools.

Write-permission gating happens here at run time — a write tool without
allow_write is blocked no matter who asked for it.
"""

_TOOL_CLASSES = []


def register_tool(cls):
    _TOOL_CLASSES.append(cls)
    return cls


class ToolRegistry:

    def __init__(self):
        self.tools = {}

    def register(self, tool):
        self.tools[tool.name] = tool

    def get(self, name):
        return self.tools.get(name)

    def list(self):
        return [self.tools[name] for name in sorted(self.tools)]

    def run(self, name, context, argument="", allow_write=False):
        tool = self.get(name)

        if not tool:
            available = ", ".join(sorted(self.tools))
            raise ValueError(
                f"Unknown tool '{name}'. Available tools: {available}"
            )

        if tool.requires_write_permission and not allow_write:
            return tool.blocked()

        return tool.run(context, argument)


def build_default_registry():
    """Instantiate every registered tool class into a fresh registry."""
    import aegis.tools.builtin  # noqa: F401 — triggers registration

    registry = ToolRegistry()

    for cls in _TOOL_CLASSES:
        registry.register(cls())

    return registry
