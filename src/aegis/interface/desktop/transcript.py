"""The chat transcript: a read-only Text widget with markdown-lite
rendering (headers, bullets, bold, inline code, fenced code blocks).

Rendering only — it never touches cognition, just displays what the
engine returns.
"""

import re
import tkinter as tk

from aegis.interface.desktop import theme

_BOLD = re.compile(r"\*\*(.+?)\*\*")
_INLINE_CODE = re.compile(r"`([^`]+)`")


class Transcript(tk.Text):

    def __init__(self, master, **kwargs):
        super().__init__(
            master,
            wrap="word",
            bg=theme.COLORS["base"],
            fg=theme.COLORS["text"],
            insertbackground=theme.COLORS["text"],
            relief="flat",
            padx=18,
            pady=14,
            spacing1=2,
            spacing3=4,
            font=theme.FONT_MAIN,
            borderwidth=0,
            highlightthickness=0,
            **kwargs,
        )
        self._configure_tags()
        self._build_menu()
        self.configure(state="disabled")

    def _configure_tags(self):
        c = theme.COLORS
        self.tag_configure(
            "speaker_user",
            foreground=c["user"],
            font=theme.FONT_BOLD,
            spacing1=12,
        )
        self.tag_configure(
            "speaker_aegis",
            foreground=c["aegis"],
            font=theme.FONT_BOLD,
            spacing1=12,
        )
        self.tag_configure(
            "speaker_system",
            foreground=c["faint"],
            font=theme.FONT_LABEL,
            spacing1=12,
        )
        self.tag_configure("body", foreground=c["text"])
        self.tag_configure("muted", foreground=c["muted"])
        self.tag_configure(
            "bold", font=theme.FONT_BOLD, foreground=c["text"]
        )
        self.tag_configure(
            "header",
            font=theme.FONT_HEADER,
            foreground=c["accent"],
            spacing1=6,
            spacing3=2,
        )
        self.tag_configure("bullet", lmargin1=24, lmargin2=38)
        self.tag_configure(
            "inline_code",
            font=theme.FONT_MONO_SMALL,
            foreground=c["code_fg"],
            background=c["code_bg"],
        )
        self.tag_configure(
            "code_block",
            font=theme.FONT_MONO,
            foreground=c["code_fg"],
            background=c["code_bg"],
            lmargin1=18,
            lmargin2=18,
            spacing1=2,
            spacing3=2,
        )
        self.tag_configure(
            "tool",
            font=theme.FONT_MONO_SMALL,
            foreground=c["tool"],
            background=c["panel"],
            lmargin1=18,
            lmargin2=18,
        )

    def _build_menu(self):
        self._menu = tk.Menu(self, tearoff=0)
        self._menu.add_command(label="Copy", command=self._copy)
        self._menu.add_command(
            label="Select all", command=self._select_all
        )
        self.bind("<Button-3>", self._show_menu)

    def _show_menu(self, event):
        self._menu.tk_popup(event.x_root, event.y_root)

    def _copy(self):
        try:
            text = self.get("sel.first", "sel.last")
        except tk.TclError:
            return
        self.clipboard_clear()
        self.clipboard_append(text)

    def _select_all(self):
        self.tag_add("sel", "1.0", "end")

    # -- public rendering API ---------------------------------------------

    def add_user(self, text):
        self._write("You", "speaker_user")
        self._write_plain(text)

    def add_aegis(self, text):
        self._write("Aegis", "speaker_aegis")
        self._write_markdown(text)

    def add_system(self, text):
        self._write("System", "speaker_system")
        self._write_mono(text, "tool")

    def add_tool(self, result):
        label = f"Tool · {result.tool_name}"
        self._write(label, "speaker_system")
        self._write_mono(result.as_text(), "tool")

    def add_info(self, text):
        with self._editable():
            self.insert("end", text + "\n", ("muted",))
        self.see("end")

    # -- internals ---------------------------------------------------------

    def _editable(self):
        transcript = self

        class _Ctx:
            def __enter__(self):
                transcript.configure(state="normal")

            def __exit__(self, *args):
                transcript.configure(state="disabled")
                transcript.see("end")

        return _Ctx()

    def _write(self, speaker, tag):
        with self._editable():
            self.insert("end", f"\n{speaker}\n", (tag,))

    def _write_plain(self, text):
        with self._editable():
            self.insert("end", text + "\n", ("body",))

    def _write_mono(self, text, tag):
        with self._editable():
            self.insert("end", text + "\n", (tag,))

    def _write_markdown(self, text):
        with self._editable():
            in_code = False

            for line in text.split("\n"):
                fence = line.strip().startswith("```")

                if fence:
                    in_code = not in_code
                    continue

                if in_code:
                    self.insert("end", line + "\n", ("code_block",))
                    continue

                self._render_line(line)

    def _render_line(self, line):
        stripped = line.strip()

        if not stripped:
            self.insert("end", "\n", ("body",))
            return

        if stripped.startswith("#"):
            heading = stripped.lstrip("#").strip()
            self.insert("end", heading + "\n", ("header",))
            return

        if stripped.startswith(("- ", "* ")):
            self.insert("end", "•  ", ("bullet", "body"))
            self._render_inline(stripped[2:], extra=("bullet",))
            self.insert("end", "\n", ("body",))
            return

        self._render_inline(line, extra=())
        self.insert("end", "\n", ("body",))

    def _render_inline(self, text, extra=()):
        # Interleave bold and inline-code spans with plain runs.
        index = 0
        pattern = re.compile(r"\*\*(.+?)\*\*|`([^`]+)`")

        for match in pattern.finditer(text):
            if match.start() > index:
                self.insert(
                    "end",
                    text[index:match.start()],
                    ("body",) + extra,
                )

            if match.group(1) is not None:
                self.insert(
                    "end", match.group(1), ("bold",) + extra
                )
            else:
                self.insert(
                    "end", match.group(2), ("inline_code",) + extra
                )

            index = match.end()

        if index < len(text):
            self.insert("end", text[index:], ("body",) + extra)
