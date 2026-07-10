"""The Aegis desktop window.

A thin presentation layer over AegisEngine: it sends messages on a
background thread, renders the structured results, and mirrors Aegis'
live cognitive state — beliefs, goals, curiosity, episodes, reasoning,
and the cognitive rhythm. No cognition lives here.
"""

import threading
import tkinter as tk
from tkinter import ttk

from aegis.interface.desktop import theme
from aegis.interface.desktop.transcript import Transcript
from aegis.interface.desktop.widgets import (
    Card,
    EmptyState,
    ScrollableList,
    SectionHeader,
    hover_button,
)

TABS = ["Mind", "Goals", "History"]


class AegisApp:

    def __init__(self, root, engine):
        self.root = root
        self.engine = engine
        self._busy = False
        self.active_tab = "Mind"
        self._rhythm_last_seen = None

        root.title("Aegis")
        root.geometry("1240x800")
        root.minsize(940, 580)
        root.configure(bg=theme.COLORS["base"])

        self._init_styles()
        self._build_header()
        self._build_body()
        self._build_statusbar()

        self._greet()

    # -- styling -------------------------------------------------------

    def _init_styles(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        c = theme.COLORS
        style.configure(
            "Aegis.TCombobox",
            fieldbackground=c["surface"],
            background=c["surface"],
            foreground=c["text"],
            arrowcolor=c["muted"],
            bordercolor=c["surface"],
            borderwidth=0,
            padding=4,
        )
        self.root.option_add("*TCombobox*Listbox.background", c["surface"])
        self.root.option_add("*TCombobox*Listbox.foreground", c["text"])
        self.root.option_add(
            "*TCombobox*Listbox.selectBackground", c["aegis_dim"]
        )

    # -- header --------------------------------------------------------

    def _build_header(self):
        c = theme.COLORS
        bar = tk.Frame(self.root, bg=c["panel"], height=54)
        bar.pack(side="top", fill="x")
        bar.pack_propagate(False)

        left = tk.Frame(bar, bg=c["panel"])
        left.pack(side="left", padx=16)

        tk.Label(
            left,
            text="◆",
            bg=c["panel"],
            fg=c["aegis"],
            font=(theme.FONT_SEMI, 14),
        ).pack(side="left", padx=(0, 6))
        tk.Label(
            left,
            text="Aegis",
            bg=c["panel"],
            fg=c["text"],
            font=theme.FONT_WORDMARK,
        ).pack(side="left")

        # Rhythm indicator
        rhythm = tk.Frame(bar, bg=c["panel"])
        rhythm.pack(side="left", padx=20)
        self.rhythm_dot = tk.Label(
            rhythm,
            text="●",
            bg=c["panel"],
            fg=c["ok"],
            font=(theme.FONT_FAMILY, 11),
        )
        self.rhythm_dot.pack(side="left", padx=(0, 5))
        self.rhythm_label = tk.Label(
            rhythm,
            text="awake",
            bg=c["panel"],
            fg=c["muted"],
            font=theme.FONT_LABEL,
        )
        self.rhythm_label.pack(side="left")

        # Right: provider controls
        right = tk.Frame(bar, bg=c["panel"])
        right.pack(side="right", padx=14)

        hover_button(
            right, "Reflect", self._on_reflect, padx=14, pady=6
        ).pack(side="right", padx=(8, 0))

        self.model_label = tk.Label(
            right,
            text="",
            bg=c["panel"],
            fg=c["faint"],
            font=theme.FONT_LABEL,
        )
        self.model_label.pack(side="right", padx=12)

        self.provider_var = tk.StringVar()
        self.provider_box = ttk.Combobox(
            right,
            textvariable=self.provider_var,
            values=self.engine.providers(),
            state="readonly",
            width=12,
            style="Aegis.TCombobox",
        )
        self.provider_box.pack(side="right")
        self.provider_box.bind(
            "<<ComboboxSelected>>", self._on_provider_change
        )

    # -- body ----------------------------------------------------------

    def _build_body(self):
        c = theme.COLORS
        panes = tk.PanedWindow(
            self.root,
            orient="horizontal",
            bg=c["border"],
            sashwidth=2,
            bd=0,
        )
        panes.pack(side="top", fill="both", expand=True)

        panes.add(self._build_sidebar(panes), width=330, minsize=260)
        panes.add(self._build_center(panes), minsize=440)
        panes.add(self._build_activity(panes), width=260, minsize=180)

    def _build_sidebar(self, master):
        c = theme.COLORS
        wrap = tk.Frame(master, bg=c["panel"])

        tabbar = tk.Frame(wrap, bg=c["panel"])
        tabbar.pack(side="top", fill="x", padx=10, pady=(12, 6))

        self.tab_buttons = {}
        for name in TABS:
            button = tk.Label(
                tabbar,
                text=name,
                bg=c["panel"],
                fg=c["muted"],
                font=theme.FONT_BOLD,
                padx=12,
                pady=5,
                cursor="hand2",
            )
            button.pack(side="left", padx=(0, 4))
            button.bind(
                "<Button-1>",
                lambda e, n=name: self._select_tab(n),
            )
            self.tab_buttons[name] = button

        self.sidebar_list = ScrollableList(wrap, bg=c["panel"])
        self.sidebar_list.pack(
            side="top", fill="both", expand=True, padx=6, pady=(0, 6)
        )

        self._style_tabs()
        return wrap

    def _build_center(self, master):
        c = theme.COLORS
        center = tk.Frame(master, bg=c["base"])

        self.transcript = Transcript(center)
        scroll = tk.Scrollbar(
            center, command=self.transcript.yview, width=10
        )
        self.transcript.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.transcript.pack(side="top", fill="both", expand=True)

        self._build_input(center)
        return center

    def _build_input(self, master):
        c = theme.COLORS
        wrap = tk.Frame(master, bg=c["base"])
        wrap.pack(side="bottom", fill="x", padx=14, pady=12)

        field = tk.Frame(
            wrap,
            bg=c["surface"],
            highlightthickness=1,
            highlightbackground=c["border"],
            highlightcolor=c["aegis"],
        )
        field.pack(side="left", fill="both", expand=True)

        self.input = tk.Text(
            field,
            height=2,
            wrap="word",
            bg=c["surface"],
            fg=c["text"],
            insertbackground=c["aegis"],
            relief="flat",
            padx=12,
            pady=9,
            font=theme.FONT_MAIN,
            borderwidth=0,
            highlightthickness=0,
        )
        self.input.pack(side="left", fill="both", expand=True)
        self.input.bind("<Return>", self._on_return)
        self.input.bind("<Shift-Return>", lambda e: None)
        self.input.focus_set()

        self.send_button = hover_button(
            wrap, "Send", self._send, primary=True, padx=22
        )
        self.send_button.pack(side="right", fill="y", padx=(10, 0))

    def _build_activity(self, master):
        c = theme.COLORS
        wrap = tk.Frame(master, bg=c["panel"])

        header = tk.Frame(wrap, bg=c["panel"])
        header.pack(side="top", fill="x", padx=12, pady=(12, 6))
        SectionHeader(header, "Activity").pack(side="left")

        self.activity = tk.Text(
            wrap,
            wrap="word",
            bg=c["panel"],
            fg=c["muted"],
            relief="flat",
            padx=12,
            pady=4,
            font=theme.FONT_MONO_SMALL,
            borderwidth=0,
            highlightthickness=0,
            spacing3=3,
        )
        self.activity.tag_configure(
            "time", foreground=c["faint"], font=theme.FONT_SMALL
        )
        self.activity.configure(state="disabled")
        self.activity.pack(side="top", fill="both", expand=True)
        return wrap

    def _build_statusbar(self):
        c = theme.COLORS
        bar = tk.Frame(self.root, bg=c["panel"], height=26)
        bar.pack(side="bottom", fill="x")
        bar.pack_propagate(False)

        self.status = tk.Label(
            bar,
            text="Ready",
            bg=c["panel"],
            fg=c["muted"],
            font=theme.FONT_LABEL,
            anchor="w",
        )
        self.status.pack(side="left", padx=14)

        self.db_label = tk.Label(
            bar,
            text="",
            bg=c["panel"],
            fg=c["faint"],
            font=theme.FONT_SMALL,
            anchor="e",
        )
        self.db_label.pack(side="right", padx=14)

        # A4: the active workspace is always visible, and changeable
        # from here — the same engine.set_workspace the web UI drives.
        change = tk.Label(
            bar,
            text="Change…",
            bg=c["panel"],
            fg=c["muted"],
            font=theme.FONT_SMALL,
            cursor="hand2",
        )
        change.pack(side="right")
        change.bind("<Button-1>", self._on_change_workspace)

        self.workspace_label = tk.Label(
            bar,
            text="",
            bg=c["panel"],
            fg=c["faint"],
            font=theme.FONT_SMALL,
            anchor="e",
        )
        self.workspace_label.pack(side="right", padx=(0, 8))

    # -- tabs ----------------------------------------------------------

    def _select_tab(self, name):
        self.active_tab = name
        self._style_tabs()
        self._render_sidebar()

    def _style_tabs(self):
        c = theme.COLORS
        for name, button in self.tab_buttons.items():
            if name == self.active_tab:
                button.configure(bg=c["surface"], fg=c["text"])
            else:
                button.configure(bg=c["panel"], fg=c["muted"])

    # -- startup -------------------------------------------------------

    def _greet(self):
        self.transcript.add_info(self.engine.greeting())
        self.transcript.add_info(
            "Type a message and press Enter. Shift+Enter for a new line."
        )
        self._set_status("Running startup reflection...")
        self._run_async(
            self.engine.run_startup_reflection, self._after_startup
        )

    def _after_startup(self, reports):
        for report in reports:
            kind = report.get("kind", "reflection")
            highlights = {
                k: v for k, v in report.items() if k != "kind" and v
            }
            note = highlights or "nothing to do"
            self.transcript.add_info(
                f"{kind.capitalize()} reflection ran: {note}"
            )

        self._refresh()
        self._set_status("Ready")

        self.engine.start_rhythm()
        self._poll_rhythm()

    def _poll_rhythm(self):
        try:
            status = self.engine.rhythm_status()
        except Exception:
            self.root.after(5000, self._poll_rhythm)
            return

        state = status["state"]
        self.rhythm_dot.configure(
            fg=theme.RHYTHM_COLORS.get(state, theme.COLORS["ok"])
        )
        self.rhythm_label.configure(text=state)

        if not self._busy:
            if state == "idle":
                self._set_status("Idle — light reflection running")
            elif state == "sleeping":
                self._set_status("Sleeping — deep reflection")
            else:
                self._set_status("Ready")

        changed = False
        for entry in status["recent"]:
            if (
                self._rhythm_last_seen is None
                or entry["at"] > self._rhythm_last_seen
            ):
                self._log_activity(
                    f"({entry['state']}) {entry['text']}"
                )
                self._rhythm_last_seen = entry["at"]
                changed = True

        if changed:
            self._refresh_sidebar_only()

        self.root.after(5000, self._poll_rhythm)

    # -- sending -------------------------------------------------------

    def _on_return(self, event):
        self._send()
        return "break"

    def _send(self):
        if self._busy:
            return

        text = self.input.get("1.0", "end").strip()
        if not text:
            return

        self.input.delete("1.0", "end")
        self.transcript.add_user(text)
        self._set_busy(True)
        self._set_status("Aegis is thinking...")

        self._run_async(
            lambda: self.engine.send(text), self._on_result
        )

    def _on_result(self, result):
        if result.quit:
            self.root.destroy()
            return

        for kind, payload in result.events:
            if kind == "reply":
                self.transcript.add_aegis(payload)
            elif kind == "tool":
                self.transcript.add_tool(payload)
                self._log_activity(f"tool: {payload.tool_name}")
            elif kind == "notice":
                self.transcript.add_system(payload)
            elif kind == "activity":
                self._log_activity(payload)

        self._refresh()
        self._set_busy(False)
        self._set_status("Ready")

    # -- provider / reflect --------------------------------------------

    def _on_provider_change(self, event):
        name = self.provider_var.get()
        self._set_status(f"Switching to {name}...")
        self._set_busy(True)

        def switch():
            self.engine.set_provider(name)
            return name

        def done(_):
            self.transcript.add_info(f"Provider switched to {name}.")
            self._refresh()
            self._set_busy(False)
            self._set_status("Ready")

        def failed(error):
            self.transcript.add_info(f"Could not switch: {error}")
            self._refresh()
            self._set_busy(False)
            self._set_status("Ready")

        self._run_async(switch, done, failed)

    def _on_change_workspace(self, event=None):
        """A4: pick the working directory with a folder dialog. The
        engine validates the grant — the dialog is the explicit action,
        so no extra confirmation is needed."""
        from tkinter import filedialog

        from aegis.interface.workspace import WorkspaceError

        chosen = filedialog.askdirectory(
            title="Choose Aegis' working directory"
        )

        if not chosen:
            return

        try:
            resolved = self.engine.set_workspace(chosen)
        except WorkspaceError as error:
            self.transcript.add_info(str(error))
            return

        self.workspace_label.configure(text=f"Workspace: {resolved}")
        self.transcript.add_info(
            f"Working directory set to {resolved}."
        )

    def _on_reflect(self):
        if self._busy:
            return

        self._set_busy(True)
        self._set_status("Reflecting...")
        self._log_activity("running reflection")

        def done(events):
            for kind, payload in events:
                if kind == "notice":
                    self.transcript.add_system(payload)
            self._refresh()
            self._set_busy(False)
            self._set_status("Ready")

        self._run_async(self.engine.reflect, done)

    # -- refresh -------------------------------------------------------

    def _refresh(self):
        snapshot = self.engine.snapshot()
        self._snapshot = snapshot

        self.provider_var.set(snapshot["provider"])
        self.model_label.configure(
            text=f"{snapshot['model']}  ·  {snapshot['access_mode']}"
        )
        self.db_label.configure(text=snapshot["database"])
        self.workspace_label.configure(
            text=f"Workspace: {snapshot.get('workspace', '')}"
        )
        self._render_sidebar()

    def _refresh_sidebar_only(self):
        try:
            self._snapshot = self.engine.snapshot()
            self._render_sidebar()
        except Exception:
            pass

    def _render_sidebar(self):
        self.sidebar_list.clear()

        if self.active_tab == "Mind":
            self._render_mind()
        elif self.active_tab == "Goals":
            self._render_goals()
        else:
            self._render_history()

    # -- Mind tab -------------------------------------------------------

    def _render_mind(self):
        body = self.sidebar_list.body
        snapshot = getattr(self, "_snapshot", None) or {}

        self._stat_row(body, snapshot.get("counts", {}))

        self._section(body, "Beliefs")
        beliefs = snapshot.get("beliefs", [])
        if beliefs:
            for belief in beliefs:
                status = None
                color = None
                if belief["status"] == "needs_confirmation":
                    status = "confirm?"
                    color = theme.COLORS["warn"]
                self._card(
                    body,
                    title=belief["title"],
                    body_text=belief["understanding"],
                    confidence=belief["confidence"],
                    accent=theme.confidence_color(belief["confidence"]),
                    status=status,
                    status_color=color,
                    on_click=lambda t=belief["title"]: (
                        self._show_belief_detail(t)
                    ),
                )
        else:
            self._empty(body, "No stable beliefs yet.")

        self._section(body, "Forming (candidates)")
        candidates = snapshot.get("candidates", [])
        if candidates:
            for candidate in candidates:
                self._card(
                    body,
                    title=candidate["title"],
                    body_text=f"{candidate['evidence']} piece(s) of "
                    "evidence",
                    confidence=candidate["confidence"],
                    accent=theme.COLORS["accent"],
                )
        else:
            self._empty(body, "Nothing forming yet.")

        self._section(body, "Curious about")
        investigations = snapshot.get("investigations", [])
        if investigations:
            for inv in investigations:
                self._card(
                    body,
                    title=inv["topic"],
                    body_text=f"asked {inv['asked']} question(s)",
                    confidence=inv["confidence"],
                    accent=theme.COLORS["tool"],
                )
        else:
            self._empty(body, "Not exploring anything right now.")

    def _stat_row(self, master, counts):
        row = tk.Frame(master, bg=theme.COLORS["panel"])
        row.pack(fill="x", padx=6, pady=(2, 8))

        stats = [
            ("Beliefs", counts.get("beliefs", 0)),
            ("Candidates", counts.get("candidates", 0)),
            ("Observations", counts.get("observations", 0)),
        ]
        for label, value in stats:
            chip = tk.Frame(row, bg=theme.COLORS["surface"])
            chip.pack(side="left", fill="x", expand=True, padx=3)
            tk.Label(
                chip,
                text=str(value),
                bg=theme.COLORS["surface"],
                fg=theme.COLORS["aegis"],
                font=(theme.FONT_SEMI, 15),
            ).pack(pady=(6, 0))
            tk.Label(
                chip,
                text=label,
                bg=theme.COLORS["surface"],
                fg=theme.COLORS["faint"],
                font=theme.FONT_SMALL,
            ).pack(pady=(0, 6))

    # -- Goals tab ------------------------------------------------------

    def _render_goals(self):
        body = self.sidebar_list.body

        try:
            goals = self.engine.goals()
        except Exception:
            goals = []

        active = [g for g in goals if g["status"] != "completed"]
        done = [g for g in goals if g["status"] == "completed"]

        self._section(body, "Active goals")
        if active:
            for goal in active:
                self._goal_card(body, goal)
        else:
            self._empty(
                body, "No goals yet. Say 'help me plan ...' in chat."
            )

        if done:
            self._section(body, "Completed")
            for goal in done:
                self._goal_card(body, goal)

    def _goal_card(self, master, goal):
        c = theme.COLORS
        surface = c["surface"]
        tasks = goal["tasks"]
        done = sum(1 for t in tasks if t["status"] == "done")
        total = len(tasks) or 1
        pct = int(done / total * 100)

        card = tk.Frame(master, bg=surface)
        card.pack(fill="x", padx=6, pady=4)

        inner = tk.Frame(card, bg=surface)
        inner.pack(fill="both", expand=True, padx=10, pady=8)

        tk.Label(
            inner,
            text=goal["title"],
            bg=surface,
            fg=c["text"],
            font=theme.FONT_CARD_TITLE,
            anchor="w",
            wraplength=250,
            justify="left",
        ).pack(fill="x")

        from aegis.interface.desktop.widgets import ConfidenceBar

        ConfidenceBar(inner, pct, bg=surface).pack(
            fill="x", pady=(6, 6)
        )

        for task in tasks:
            symbol = {
                "done": "✓",
                "blocked": "✕",
                "in_progress": "▸",
            }.get(task["status"], "○")
            color = {
                "done": c["ok"],
                "blocked": c["warn"],
            }.get(task["status"], c["muted"])
            row = tk.Frame(inner, bg=surface)
            row.pack(fill="x")
            tk.Label(
                row,
                text=symbol,
                bg=surface,
                fg=color,
                font=theme.FONT_CARD_BODY,
                width=2,
            ).pack(side="left")
            tk.Label(
                row,
                text=task["description"],
                bg=surface,
                fg=c["muted"] if task["status"] != "done" else c["faint"],
                font=theme.FONT_CARD_BODY,
                anchor="w",
                justify="left",
                wraplength=225,
            ).pack(side="left", fill="x", expand=True)

    # -- History tab ----------------------------------------------------

    def _render_history(self):
        body = self.sidebar_list.body

        self._section(body, "Recent reasoning")
        try:
            decisions = self.engine.decisions(limit=6)
        except Exception:
            decisions = []
        if decisions:
            for entry in decisions:
                self._card(
                    body,
                    title=entry["question"],
                    body_text=entry["conclusion"],
                    confidence=entry["confidence"],
                    accent=theme.COLORS["aegis"],
                )
        else:
            self._empty(body, "No reasoning yet. Ask me a question.")

        self._section(body, "Past sessions")
        try:
            episodes = self.engine.episodes(limit=8)
        except Exception:
            episodes = []
        if episodes:
            for episode in reversed(episodes):
                self._card(
                    body,
                    title=episode["date"],
                    body_text=episode["summary"],
                    accent=theme.COLORS["accent"],
                )
        else:
            self._empty(body, "No past sessions recorded yet.")

    # -- card helpers ---------------------------------------------------

    def _section(self, master, text):
        SectionHeader(master, text).pack(fill="x", padx=10, pady=(12, 4))

    def _card(self, master, title, body_text=None, **kwargs):
        card = Card(master, title=title, body=body_text, **kwargs)
        card.pack(fill="x", padx=6, pady=3)

    def _empty(self, master, text):
        EmptyState(master, text).pack(fill="x", padx=12, pady=4)

    # -- belief detail popup -------------------------------------------

    def _show_belief_detail(self, title):
        try:
            info = self.engine.explain_belief(title)
        except Exception:
            info = None

        if not info:
            return

        c = theme.COLORS
        top = tk.Toplevel(self.root, bg=c["base"])
        top.title(info["title"])
        top.geometry("520x560")
        top.configure(bg=c["base"])

        header = tk.Frame(top, bg=c["panel"])
        header.pack(fill="x")
        tk.Label(
            header,
            text=info["title"],
            bg=c["panel"],
            fg=c["text"],
            font=theme.FONT_HEADER,
            anchor="w",
            wraplength=480,
            justify="left",
        ).pack(fill="x", padx=16, pady=(14, 2))
        tk.Label(
            header,
            text=f"{info['confidence']}%  ·  {info['status']}",
            bg=c["panel"],
            fg=c["muted"],
            font=theme.FONT_LABEL,
            anchor="w",
        ).pack(fill="x", padx=16, pady=(0, 12))

        text = tk.Text(
            top,
            wrap="word",
            bg=c["base"],
            fg=c["text"],
            relief="flat",
            padx=16,
            pady=12,
            font=theme.FONT_CARD_BODY,
            borderwidth=0,
            highlightthickness=0,
            spacing3=3,
        )
        text.tag_configure(
            "h", foreground=c["accent"], font=theme.FONT_BOLD,
            spacing1=8,
        )
        text.tag_configure("q", foreground=c["muted"])
        text.pack(fill="both", expand=True)

        text.insert("end", "Understanding\n", ("h",))
        text.insert("end", info["understanding"] + "\n")

        if info["evidence"]:
            text.insert("end", "\nSupporting evidence\n", ("h",))
            for row in info["evidence"]:
                text.insert(
                    "end",
                    f"• [{row['kind']}] {row['value']}\n",
                )
                text.insert(
                    "end",
                    f'   "{row["supporting_text"]}"\n',
                    ("q",),
                )

        if info["observations"]:
            text.insert("end", "\nObservations\n", ("h",))
            for obs in info["observations"]:
                text.insert("end", f"• {obs['summary']}\n")

        if info["confidence_history"]:
            text.insert("end", "\nConfidence history\n", ("h",))
            for row in info["confidence_history"]:
                text.insert(
                    "end",
                    f"• {row['confidence']}% — {row['reason']}\n",
                )

        if info["history"]:
            text.insert("end", "\nHistory\n", ("h",))
            for entry in info["history"]:
                text.insert("end", f"• {entry}\n")

        text.configure(state="disabled")

    # -- activity log ---------------------------------------------------

    def _log_activity(self, label):
        self.activity.configure(state="normal")
        self.activity.insert("end", f"• {label}\n")
        self.activity.see("end")
        self.activity.configure(state="disabled")

    # -- helpers -------------------------------------------------------

    def _set_busy(self, busy):
        self._busy = busy
        state = "disabled" if busy else "normal"
        self.send_button.configure(state=state)

    def _set_status(self, text):
        self.status.configure(text=text)

    def _run_async(self, work, on_done, on_error=None):
        def runner():
            try:
                result = work()
            except Exception as error:  # noqa: BLE001
                if on_error:
                    self.root.after(0, lambda: on_error(error))
                else:
                    self.root.after(
                        0, lambda: self._set_status(f"Error: {error}")
                    )
                return

            self.root.after(0, lambda: on_done(result))

        threading.Thread(target=runner, daemon=True).start()


def run(engine, _self_close_ms=None):
    root = tk.Tk()
    AegisApp(root, engine)

    if _self_close_ms:
        root.after(_self_close_ms, root.destroy)

    root.mainloop()
