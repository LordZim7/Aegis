"""Output sink — the seam between cognition and presentation.

The chat and command layers never call print() directly. They emit
through an Output, so the same backend can drive a terminal (ConsoleOutput
prints), a desktop GUI (CaptureOutput records structured events), or any
future interface. This is what keeps the presentation layer thin: all
cognition stays in the backend and merely emits.

Semantic methods let a GUI distinguish message kinds:
- reply(text)     an Aegis conversational reply
- tool(result)    a ToolResult block
- activity(label) a tool/reflection activity marker (no console output)
- line(text)      a plain informational line (command output, notices)
"""


class Output:

    def line(self, text=""):
        raise NotImplementedError

    def reply(self, text):
        self.line()
        self.line(f"Aegis > {text}")
        self.line()

    def tool(self, result):
        self.line()
        self.line(result.as_text())
        self.line()

    def activity(self, label):
        """A tool or reflection step began. Metadata only — the console
        shows nothing so terminal output is unchanged."""


class ConsoleOutput(Output):
    """Prints exactly what the REPL always printed."""

    def line(self, text=""):
        print(text)


class CaptureOutput(Output):
    """Records a turn's output as an ordered list of typed events for a
    GUI to render. Consecutive plain lines are grouped into one notice."""

    def __init__(self):
        self.events = []
        self._pending = []

    def reset(self):
        self.events = []
        self._pending = []

    def _flush(self):
        if not self._pending:
            return

        text = "\n".join(self._pending).strip("\n")
        self._pending = []

        if text.strip():
            self.events.append(("notice", text))

    def line(self, text=""):
        self._pending.append(text)

    def reply(self, text):
        self._flush()
        self.events.append(("reply", text))

    def tool(self, result):
        self._flush()
        self.events.append(("tool", result))

    def activity(self, label):
        self.events.append(("activity", label))

    def drain(self):
        """Return this turn's events and clear the buffer."""
        self._flush()
        events = self.events
        self.events = []
        return events
