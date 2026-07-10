"""Memory search tool."""

from aegis.tools.base import Tool, ToolParam, ToolResult
from aegis.tools.registry import register_tool


@register_tool
class MemorySearchTool(Tool):

    name = "memory_search"
    description = (
        "Search Aegis memory for relevant experiences and beliefs."
    )
    capabilities = ("read", "memory")
    returns = "Matching memories with their type and summary."
    inputs = (
        ToolParam(
            "query",
            required=True,
            description="What to look for in memory.",
            aliases=("q", "text"),
        ),
    )

    def run(self, context, argument):
        if not context.mind:
            return ToolResult(
                self.name,
                False,
                "No mind was available for memory search.",
            )

        memories = context.mind.knowledge.retrieve(argument)

        if not memories:
            return ToolResult(
                self.name, True, "No relevant memories found."
            )

        details = [
            f"[{memory['type']}] {memory['title']}: {memory['summary']}"
            for memory in memories
        ]

        return ToolResult(
            self.name,
            True,
            f"Found {len(memories)} relevant memories.",
            details=details,
        )
