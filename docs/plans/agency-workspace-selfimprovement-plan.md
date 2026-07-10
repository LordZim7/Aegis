# Agency, Workspace & Guided Self-Improvement — plan

Execution-ready plan for three linked capabilities Gavin asked for
(2026-07-09):

1. **Frictionless agency** — "if I say create a file, it does it; if I say
   find all X docs, it does it." Natural language → action, minimal
   ceremony.
2. **A configurable working directory** — a UI control (and natural
   phrasing like "set working directory to my Documents folder") that
   points Aegis at a chosen folder, which becomes the environment it
   operates in.
3. **Guided self-improvement** — Aegis improves its own code under Gavin's
   direction.

These are sequenced deliberately: the workspace is the *environment*
agency acts in, and self-improvement is agency pointed at Aegis's own
repo. Build order at the bottom.

---

## The core tension, stated up front

AGENTS.md invariant #4 today: *"The tool sandbox is a security boundary.
Every path a tool touches must go through `ToolContext.resolve_project_path`
(refuses anything outside the project root)."* A user-chosen working
directory **deliberately relaxes** this — but it must stay a *sandbox*,
just a **relocatable, explicitly-granted** one, not an open door to the
whole machine.

Guiding rules for the whole plan:

- **The sandbox never disappears; it moves.** At any moment there is
  exactly one active root, and every path still resolves against it and
  cannot escape above it. We are replacing "fixed root" with "chosen,
  confirmed root," not removing the check.
- **Grants are explicit, confirmed, and visible.** A new folder becomes
  writable only after Gavin explicitly grants it; the active workspace is
  always shown in the UI.
- **Writes and destructive actions escalate.** Reading/listing/finding is
  low-friction; creating is easy; overwriting/deleting/moving needs
  confirmation. Permission still flows through `access.py`.
- **Self-editing is the highest-trust action** and gets the strongest
  gate: branch-only, tests-must-pass, human approves before apply and
  before merge, strong-tier model only.

This aligns with vision.md ("Support my projects and goals", "Help build
itself") without abandoning Principle 1 (the architecture decides).

---

## Theme A — Configurable workspace (build first; it's the foundation)

### Current state
`ToolContext(project_root)` is built once in `interface/session.py`; every
file tool resolves paths through `resolve_project_path` against that fixed
root (`tools/base.py`, used by `tools/builtin/files.py`,
`builtin/project.py`, `builtin/testing.py`). Nine files reference it.

### A1 — Workspace model + relocatable ToolContext — LANDED 2026-07-09
- Introduce a `Workspace` concept: an active root directory plus a set of
  previously granted roots.
- Refactor `ToolContext` to hold `root` (the active workspace) instead of
  a hard-coded project root. Keep `resolve_project_path` as a thin alias
  of a new `resolve_path` so the nine call sites keep working; migrate the
  name later.
- Default `root = project_root` → **fully backward compatible**; nothing
  changes until a workspace is set.
- Config gains a `workspace` block: `{ "root": <abs path or null>,
  "granted_roots": [<abs>...] }`. `null` root means "use the Aegis
  project root."
- Tests: path resolution against a relocated root; escape above the root
  still refused; default still = project root.

### A2 — Safe grant + guardrails — LANDED 2026-07-09
- `Workspace.grant(path)`:
  - Resolve to an absolute, existing directory.
  - **Denylist** filesystem-critical roots: a drive root (`C:\`, `D:\`),
    `/`, the Windows dir, `Program Files`, the home dir *itself* (allow
    subfolders like `~/Documents`, not `~`), and the Aegis `data/` dir.
  - Require an explicit grant action (UI button or an explicit
    "set working directory" command) — never inferred from casual chat.
  - Persist the granted root to `config.workspace.granted_roots`; switching
    back to an already-granted root later needs no re-confirmation.
- Tests: denylist rejects system roots; a normal subfolder is accepted;
  grant persists.

### A3 — Set / switch workspace (command + natural language) — LANDED 2026-07-09 (command form AND natural-language phrasing; new roots confirm, granted roots switch silently)
- New command `/workspace` (show current) and `/workspace set <path>`.
- Natural phrasing routed deterministically (extends `router.py` /
  replaces the honest-refusal guard from the tool-usage fixes): "set
  working directory to <X>", "work in <X>", "your workspace is <X>".
- Resolve common named folders cross-platform: documents → `~/Documents`,
  downloads, desktop, home. Anything else treated as a literal path.
- On a *new* (un-granted) root, Aegis states the resolved absolute path and
  asks for confirmation before granting; on an already-granted root it
  just switches.
- Tests: named-folder resolution; new root asks to confirm; granted root
  switches silently.

### A4 — UI: working-directory control — LANDED 2026-07-09 (desktop status-bar label + Change… folder dialog; web Settings field + POST /api/workspace; both drive AegisEngine.set_workspace)
- **Desktop** (`interface/desktop/app.py`): a "Working directory" field +
  "Change…" button using `tkinter.filedialog.askdirectory`; show the
  active root in the status bar.
- **Web** (`interface/web/server.py` + `static/index.html`): a settings
  field showing the active root with a "Set" action (POST to a new
  `/workspace` endpoint); directory chooser where supported, text input as
  fallback.
- Both drive the SAME engine method (`AegisEngine.set_workspace`) — one
  brain, many faces (AGENTS.md).
- Update AGENTS.md invariant #4 to describe the relocatable-but-still-
  enforced sandbox.

---

## Theme B — Frictionless natural-language agency

### Current state
Deterministic `NaturalToolRouter` handles common phrasings; the LLM agent
controller (`chat._try_agent_action` + `providers/base.propose_agent_action`)
handles the rest. Read-only plans already auto-run; writes need permission;
some tools are phrase-gated. There is no file *search/find* tool.

### Depends on (from the LLM-tiering plan)
- **M2 JSON self-repair** — landed.
- **M4 capability-aware controller** and **M5 required-input validation +
  clarifying ask** — build these first so "just do it" is safe on weak
  models and never fires a doomed/destructive call.

### B1 — Find & search tools ("find all X docs") — LANDED 2026-07-09
- New `find_files` tool (read/filesystem): match by name/glob across the
  active workspace, e.g. "all .docx", "invoice*", "notes 2026". Reuses the
  sandbox resolve + excluded-dirs logic.
- New `search_text` tool (read/filesystem): find files whose *contents*
  match a query (pure-Python walk, capped results — usage-aware).
- Router phrases: "find all … (docs|files|pdfs)", "where are my …",
  "search my files for …", "find files named …".
- Tests: name/glob match, content match, result caps, sandbox respected.

### B2 — Act-don't-ask policy (scoped by permission + tier) — LANDED 2026-07-09 (reads/new files free; overwrite/replace confirm with a preview even in full access; one-shot yes/no like the workspace grant)
- Define when a single tool action runs immediately vs. confirms:
  - **Read/list/find/search** → always run.
  - **Create new file / append** → run when writes are permitted (granted
    workspace + `full_access`, or an explicit grant phrase).
  - **Overwrite existing / replace / move / delete** → always confirm,
    even in full access (show what will change first).
- Wire into `chat._try_agent_action`: strong tier gets the latitude above;
  weak tier stays conservative (M4).
- Tests: create runs; overwrite prompts; read always runs; weak-tier
  malformed action asks instead of dispatching.

### B3 — Mutating file ops (careful additions) — LANDED 2026-07-09 (move_file never overwrites; delete_file goes to .aegis_trash; both always confirm; router phrases for rename/move/delete)
- Add `move_file`/`rename_file` and `delete_file` tools (write capability),
  each with a mandatory confirmation step and a dry-run summary. Deletes
  go to a workspace `.aegis_trash/` rather than hard-unlinking where
  possible (nothing important is deleted — Principle 7, applied to files).
- Tests: confirmation required; trash restore path; sandbox respected.

### B4 — "Do what I want" conversational surface
- The agent controller, given a granted workspace + full access, maps
  natural requests to the above tools end-to-end: "make a shopping list
  file", "find all my PDFs from June", "rename report.docx to final.docx".
- Acceptance script (mock + one live strong model) covering each verb.

---

## Theme C — Guided self-improvement

Aegis improving its own repo. Highest trust → strongest gate. This is
agency (Theme B) pointed at the Aegis project root, plus git safety and a
human-in-the-loop.

### C1 — Self-improvement workspace + guardrails
- A dedicated mode/command that sets the active workspace to the Aegis
  project root and enables code tools — separate and explicit, so ordinary
  document work can never accidentally edit Aegis's own source.
- Hard rules, enforced in code:
  - **Strong-tier model only** (weak models may *propose*, never *apply*).
  - **Branch only** — all edits on a fresh git branch, never `main`.
  - **Never auto-commit to main, never push, never merge** without an
    explicit human approval action.
  - Every self-edit run recorded (reflection journal / a `self_changes`
    log) for provenance.

### C2 — Git helper tool (guarded subprocess)
- A `git` tool (process capability) scoped to the Aegis repo: status,
  diff, create-branch, add, commit. **Excludes** push/merge/reset --hard
  behind the approval gate.
- Tests: branch created; diff surfaced; blocked ops refused.

### C3 — The propose → approve → apply → verify → merge loop
- Gavin describes an improvement conversationally.
- `goal_planner` (already exists) breaks it into tracked tasks.
- Aegis proposes a concrete change and shows a **diff** for approval
  *before* writing (or writes on a branch and shows the diff — decide in
  design).
- On approval: apply on the branch → run `run_tests` → report pass/fail +
  diff.
- Gavin reviews and merges (or asks for revisions). Aegis never merges
  itself.
- A rollback is always one git command away.
- Tests: full loop on a trivial change with the mock provider; tests-fail
  path blocks the "ready to merge" state.

### C4 — Learning from guidance
- Feedback Gavin gives during self-improvement ("do it this way",
  "always add a test") becomes durable guidance — stored as beliefs /
  feedback the reasoner and future proposals consult, so Aegis's style of
  self-editing converges on Gavin's preferences over time (ties to the
  curiosity/belief system already built).

---

## Cross-cutting concerns

- **Permissions model.** Extend `access.py`: keep safe/builder/full_access;
  add the workspace grant as an orthogonal axis (you can be in full_access
  but with no external workspace granted). Self-improvement is its own
  explicit toggle on top.
- **Observability.** Every workspace switch, grant, mutating file op, and
  self-edit is logged to the activity stream and (for writes/edits) the
  journal, so Gavin can always see what Aegis did and where.
- **Safety net.** Destructive file ops use trash-not-delete; self-edits use
  branches; both are reversible. Nothing irreversible happens without an
  explicit confirm.
- **Usage.** Find/search tools cap results and truncate content; the agent
  controller prefers deterministic routing before spending an LLM call.

---

## Build order & dependencies

```
Tiering M4 + M5  ─┐        (safe "just do it" on any model)
                  ├─> B1 find/search ─> B2 act-policy ─> B3 mutating ops ─> B4 surface
A1 workspace ─────┘                        │
   └─> A2 guardrails ─> A3 set/switch ─> A4 UI                              │
                                                                           ▼
                                          A (workspace) + B (agency) ─> C self-improvement
                                                                       (C1 ─> C2 ─> C3 ─> C4)
```

Recommended sequence: **A1–A2 → A3 → M4/M5 → B1 → B2 → A4 → B3 → B4 → C1 →
C2 → C3 → C4.** Workspace foundation and safety first, then agency, then
the UI to drive it, then self-improvement last (it depends on everything
being safe).

## Files this will touch

- `src/aegis/tools/base.py` — `Workspace`, relocatable `ToolContext`.
- `src/aegis/interface/session.py` — build context from active workspace.
- `src/aegis/config.py`, `config/config.json` — `workspace` block.
- `src/aegis/tools/router.py` — set-workspace + find/search phrasing.
- `src/aegis/tools/builtin/files.py` — `find_files`, `search_text`,
  `move_file`, `delete_file` (+ trash).
- new `src/aegis/tools/builtin/git.py` — guarded git tool.
- `src/aegis/interface/chat.py` — act-don't-ask policy, self-improve flow.
- `src/aegis/interface/access.py` — workspace grant axis.
- `src/aegis/interface/engine.py` — `set_workspace`, self-improve entry.
- `src/aegis/interface/desktop/app.py`, `interface/web/server.py`,
  `web/static/index.html` — working-directory control.
- `src/aegis/core/goal_planner.py` — reuse for improvement tasks.
- `AGENTS.md` — update invariant #4 (relocatable sandbox).
- `tests/` — one suite per milestone; a new `tests/test_workspace.py`,
  `tests/test_find_search.py`, `tests/test_self_improve.py`.

## Risks & mitigations

| Risk | Mitigation |
|------|-----------|
| Workspace grant exposes the whole machine | Denylist system roots; explicit confirm; visible active root; still sandboxed within the chosen root |
| Accidental data loss on delete/move | Trash-not-delete; dry-run + confirm; sandbox-scoped |
| Self-edit breaks Aegis | Branch-only; tests must pass; human merges; git rollback |
| Weak model does the wrong destructive thing | Destructive ops always confirm; self-edits strong-tier only; M4 conservative routing |
| "Do what I want" over-reaches | Read is free, create is easy, destroy/overwrite confirms — friction scales with consequence |

## Verification

- Full `pytest` green after each milestone.
- Manual acceptance, drawn from Gavin's ask:
  - "set working directory to my Documents folder" → confirmed, then
    active; UI shows it.
  - "create a file called ideas.txt with …" inside that workspace → file
    appears there, no ceremony.
  - "find all my .docx files" → lists them from the workspace.
  - "delete old.txt" → asks to confirm, then trashes (recoverable).
  - "improve yourself so you can X" → proposes a branch + diff, runs tests,
    waits for Gavin to merge.
