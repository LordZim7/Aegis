"""Tool plans and agent actions — how LLM proposals about tools are
represented before sanitization. A plan never executes itself."""


class ToolPlan:

    is_plan = True

    def __init__(self, name, steps, explanation=""):
        self.name = name
        self.steps = list(steps)
        self.explanation = explanation

    def display_lines(self):
        lines = [f"Tool plan: {self.name}"]

        if self.explanation:
            lines.append(f"  {self.explanation}")

        for index, step in enumerate(self.steps, start=1):
            write_marker = (
                " [write]" if step.get("allow_write") else ""
            )
            lines.append(
                f"  {index}. {step.get('tool', '?')} "
                f"{step.get('argument', '')}{write_marker}".rstrip()
            )

        return lines


class AgentAction:

    def __init__(
        self,
        action,
        response="",
        tool="",
        argument="",
        allow_write=False,
        plan=None,
    ):
        self.action = action
        self.response = response
        self.tool = tool
        self.argument = argument
        self.allow_write = allow_write
        self.plan = plan
