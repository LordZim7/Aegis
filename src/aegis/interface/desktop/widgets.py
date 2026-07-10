"""Reusable Tkinter widgets for the Aegis desktop UI.

Card-based panels instead of text dumps: scrollable lists of cards with
accent strips, confidence bars, and status pills. Pure presentation.
"""

import tkinter as tk

from aegis.interface.desktop import theme


class ScrollableList(tk.Frame):
    """A vertically scrollable column of widgets (cards)."""

    def __init__(self, master, bg=None, **kwargs):
        bg = bg or theme.COLORS["panel"]
        super().__init__(master, bg=bg, **kwargs)

        self.canvas = tk.Canvas(
            self, bg=bg, highlightthickness=0, borderwidth=0
        )
        self.scrollbar = tk.Scrollbar(
            self, orient="vertical", command=self.canvas.yview, width=10
        )
        self.body = tk.Frame(self.canvas, bg=bg)

        self.body.bind(
            "<Configure>",
            lambda e: self.canvas.configure(
                scrollregion=self.canvas.bbox("all")
            ),
        )
        self._window = self.canvas.create_window(
            (0, 0), window=self.body, anchor="nw"
        )
        self.canvas.bind(
            "<Configure>",
            lambda e: self.canvas.itemconfigure(
                self._window, width=e.width
            ),
        )
        self.canvas.configure(yscrollcommand=self.scrollbar.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")

        self._bind_wheel(self.canvas)
        self._bind_wheel(self.body)

    def _bind_wheel(self, widget):
        widget.bind(
            "<Enter>",
            lambda e: self.canvas.bind_all(
                "<MouseWheel>", self._on_wheel
            ),
        )
        widget.bind(
            "<Leave>",
            lambda e: self.canvas.unbind_all("<MouseWheel>"),
        )

    def _on_wheel(self, event):
        self.canvas.yview_scroll(int(-event.delta / 120), "units")

    def clear(self):
        for child in self.body.winfo_children():
            child.destroy()


class SectionHeader(tk.Label):
    def __init__(self, master, text, bg=None):
        super().__init__(
            master,
            text=text.upper(),
            bg=bg or theme.COLORS["panel"],
            fg=theme.COLORS["faint"],
            font=theme.FONT_SECTION,
            anchor="w",
        )


class ConfidenceBar(tk.Frame):
    """A thin proportional bar: filled portion colored by strength."""

    def __init__(self, master, value, bg=None, width=140):
        bg = bg or theme.COLORS["surface"]
        super().__init__(master, bg=bg)

        track = tk.Frame(
            self, bg=theme.COLORS["track"], height=5, width=width
        )
        track.pack(side="left")
        track.pack_propagate(False)

        filled = max(0, min(100, value))
        fill_width = max(2, int(width * filled / 100))
        fill = tk.Frame(
            track,
            bg=theme.confidence_color(value),
            height=5,
            width=fill_width,
        )
        fill.place(x=0, y=0)

        tk.Label(
            self,
            text=f"{value}%",
            bg=bg,
            fg=theme.COLORS["faint"],
            font=theme.FONT_SMALL,
        ).pack(side="left", padx=(8, 0))


class Pill(tk.Label):
    """A small status badge."""

    def __init__(self, master, text, color=None, bg=None):
        super().__init__(
            master,
            text=f" {text} ",
            bg=bg or theme.COLORS["surface"],
            fg=color or theme.COLORS["muted"],
            font=theme.FONT_SMALL,
        )


class Card(tk.Frame):
    """A titled card with an accent strip, body text, optional
    confidence bar and status pill; optionally clickable."""

    def __init__(
        self,
        master,
        title,
        body=None,
        accent=None,
        confidence=None,
        status=None,
        status_color=None,
        on_click=None,
    ):
        surface = theme.COLORS["surface"]
        super().__init__(
            master, bg=surface, highlightthickness=0
        )
        self._surface = surface
        self._on_click = on_click

        strip = tk.Frame(
            self, bg=accent or theme.COLORS["aegis_dim"], width=3
        )
        strip.pack(side="left", fill="y")

        inner = tk.Frame(self, bg=surface)
        inner.pack(side="left", fill="both", expand=True, padx=10, pady=8)

        header = tk.Frame(inner, bg=surface)
        header.pack(fill="x")

        tk.Label(
            header,
            text=title,
            bg=surface,
            fg=theme.COLORS["text"],
            font=theme.FONT_CARD_TITLE,
            anchor="w",
            justify="left",
            wraplength=210,
        ).pack(side="left", fill="x", expand=True)

        if status:
            Pill(
                header, status, color=status_color, bg=surface
            ).pack(side="right")

        if body:
            tk.Label(
                inner,
                text=body,
                bg=surface,
                fg=theme.COLORS["muted"],
                font=theme.FONT_CARD_BODY,
                anchor="w",
                justify="left",
                wraplength=240,
            ).pack(fill="x", pady=(3, 0))

        if confidence is not None:
            ConfidenceBar(inner, confidence, bg=surface).pack(
                fill="x", pady=(6, 0)
            )

        if on_click:
            self._make_clickable(self)

    def _make_clickable(self, widget):
        widget.bind("<Button-1>", lambda e: self._on_click())
        widget.configure(cursor="hand2")

        for child in widget.winfo_children():
            self._make_clickable(child)

        widget.bind("<Enter>", self._hover_on, add="+")
        widget.bind("<Leave>", self._hover_off, add="+")

    def _paint(self, color):
        self.configure(bg=color)

        def recurse(widget):
            for child in widget.winfo_children():
                if isinstance(child, tk.Frame) and child.cget(
                    "width"
                ) == 3:
                    continue  # keep the accent strip
                if child.cget("bg") in (
                    self._surface,
                    theme.COLORS["raised"],
                ):
                    child.configure(bg=color)
                recurse(child)

        recurse(self)

    def _hover_on(self, _event):
        self._paint(theme.COLORS["raised"])

    def _hover_off(self, _event):
        self._paint(self._surface)


class EmptyState(tk.Label):
    def __init__(self, master, text, bg=None):
        super().__init__(
            master,
            text=text,
            bg=bg or theme.COLORS["panel"],
            fg=theme.COLORS["faint"],
            font=theme.FONT_CARD_BODY,
            anchor="w",
            justify="left",
            wraplength=240,
        )


def hover_button(master, text, command, primary=False, **kwargs):
    """A flat button with a hover tint."""
    c = theme.COLORS
    base = c["aegis"] if primary else c["surface"]
    hover = c["accent"] if primary else c["raised"]
    fg = c["base"] if primary else c["text"]

    button = tk.Button(
        master,
        text=text,
        command=command,
        bg=base,
        fg=fg,
        activebackground=hover,
        activeforeground=fg,
        relief="flat",
        font=theme.FONT_LABEL if not primary else theme.FONT_BOLD,
        borderwidth=0,
        cursor="hand2",
        **kwargs,
    )
    button.bind("<Enter>", lambda e: button.configure(bg=hover))
    button.bind("<Leave>", lambda e: button.configure(bg=base))
    return button
