# Aegis 1.0

Aegis is Gavin's lifelong AI collaborator — a system that develops an
increasingly accurate understanding of him over time and helps create
freedom through learning, automation, and AI.

**Mission: Create freedom through AI.**

## The idea

Aegis is not a chatbot. The LLM is a replaceable part; the architecture
is the product.

- **The architecture determines truth, not the LLM.** Models suggest;
  mechanical rules decide what becomes a belief.
- Information flows strictly upward:
  `Experience → Observation → Proposal → Candidate Belief → Belief → Identity`
- **Beliefs change gradually.** One conversation almost never changes
  long-term understanding; repeated evidence does (+10 confidence per
  observation, promotion at 90%+ with 2+ pieces of evidence).
- **Everything is traceable.** Every belief links to the observations
  and experiences that support it, with an append-only history.
- **Nothing important is deleted.** Candidates and beliefs are archived
  or flagged, never erased.
- **Identity emerges.** It is generated from the current belief set,
  never stored or edited.

## Quickstart

Desktop app (graphical):

```
cd D:\Projects\Aegis-1.0
.venv\Scripts\activate
python desktop.py
```

Terminal (REPL):

```
python start.py
```

The active provider is whatever `provider` in `config/config.json`
points at (currently `openai`; local [Ollama](https://ollama.com)
variants like `ollama_qwen` are configured too — pull the model and
have the Ollama server running). Switch anytime:

```
/provider openai    (needs the OPENAI_API_KEY environment variable)
/provider ollama
/model <name>
```

### Adding a model (no code)

To plug in any new Ollama model, add one block to `models` in
`config/config.json` and point `provider` at it — no Python change:

```json
"provider": "ollama_mistral",
"models": {
    "ollama_mistral": {
        "default": "mistral:latest",
        "planner": "mistral:latest",
        "reflection": "mistral:latest"
    }
}
```

The name convention is `<backend>_<label>`: anything starting with
`ollama_` is served by the local Ollama backend, and anything starting
with `openai_` by the OpenAI backend — so the name is a free label, only
the prefix matters. Pull the model first (`ollama pull mistral`), then
pick it from the web **Settings** panel or with `/provider ollama_mistral`.
The three roles can point at different models (e.g. a small fast one for
`planner`, a stronger one for `reflection`) or all at the same one.

Type `/help` inside Aegis for all commands. Highlights:

- `/beliefs`, `/candidates`, `/identity` — inspect what Aegis believes
- `/recall <query>` — search memory
- `/reflect`, `/reflect daily`, `/reflect weekly` — run reflection now
- `/tools`, `/tool <name> <argument>` — the tool system
- `/mode`, `/full_access on|off` — access control for write tools
- `/workspace`, `/workspace set <folder>` — the working directory

## The working directory

Aegis works inside one sandboxed folder at a time. It defaults to the
Aegis project itself, and you can point it anywhere: say "set working
directory to my documents folder" (or `/workspace set documents`). A
folder you've never granted before is confirmed with you — Aegis states
the exact resolved path and waits for a yes — and system locations
(drive roots, Windows, your home folder itself) are refused outright.
Once granted, a folder switches silently next time.

Inside the workspace, natural requests just work: "find all my pdfs",
"find files named invoice*", "search my files for guitar" run the
sandboxed `find_files` / `search_text` tools with capped results. If a
file request is missing something (a name, the content), Aegis asks one
clarifying question instead of failing.

Aegis starts in `safe` mode: reading is free, writes need explicit
permission in the message ("you have my permission") or `/full_access
on` for the session.

## How it grows

Every message becomes an Experience. The perception provider analyses it
into an Observation with possible belief titles. Mechanical reasoning
turns those into Proposals; the Belief Manager accepts anything at 70%+
confidence into Candidate Beliefs. Candidates gain +10 confidence per
new supporting observation and are promoted to stable Beliefs by the
Reflection Engine at 90%+ with 2+ pieces of evidence.

Scheduled reflection runs at startup when due:

- **Daily** — idle candidates decay, similar candidates merge (gated by
  the deterministic matcher, never by the LLM alone), strong candidates
  promote.
- **Weekly** — beliefs not reinforced in 30 days are flagged for gentle
  confirmation in conversation.

Say "save the belief that ..." to store a user-confirmed belief
immediately at 100% confidence.

**Explicit personal facts take a fast path.** Statements like "I'm 32
years old", "my dog is called Max", or "my favourite colour is blue"
are recognised deterministically and stored as stable beliefs
immediately — keyed, so "I'm 33 now" revises the same belief with
history instead of contradicting it. Transient observations ("code has
bugs", "needs debugging") are filtered out before they can pollute
long-term memory.

**The architecture owns the conversation.** Every reply is generated
from a `ConversationContext` the architecture builds first — stable
beliefs, conversation history, retrieved memories, tool results, and a
report of the memory writes that actually happened this turn. Providers
are stateless: they never decide what Aegis knows, and can only
acknowledge memory actions the architecture performed. Memory questions
("how old am I?", "what do you know about me?") are answered from
beliefs and never trigger project tools.

## The desktop interface

`python desktop.py` opens a graphical window that exposes Aegis'
cognition rather than hiding it:

- **Chat transcript** with markdown-lite rendering (headers, bullets,
  bold, inline code, fenced code blocks) and right-click copy.
- **Multi-line input** — Enter sends, Shift+Enter adds a line.
- **Memory sidebar** — live stable beliefs, candidate beliefs, and
  counts, plus an Identity tab, refreshed after every turn.
- **Activity panel** — every tool run and reflection pass as it happens.
- **Provider controls** — switch provider from a dropdown; current model
  and access mode always visible.
- Runs the model on a background thread, so the window stays responsive
  while Aegis thinks.

The GUI is a thin presentation layer. It contains no cognition: it talks
only to an `AegisEngine`, which runs the same chat and command pipeline
the terminal uses and returns structured results. Because of that seam,
the terminal, desktop, and any future web or voice interface all share
one brain.

## Architecture: how interfaces stay thin

```
Interface (REPL / Desktop / future web)
        │  sends a message, renders structured results
        ▼
AegisEngine        ← headless, UI-independent facade
        │
        ▼
ChatSession / CommandHandler   ← emit through an Output sink, never print()
        │
        ▼
AegisSession  →  Mind · CognitiveCycle · Providers · Tools · Reflection
```

The `Output` sink is the seam: `ConsoleOutput` prints (terminal),
`CaptureOutput` records typed events (GUI). Cognition never calls
`print()`.

## Plugging things in

Everything extends through one simple pattern: subclass + register.

| Extension | Base class | Register with |
|-----------|-----------|----------------|
| LLM provider | `aegis.providers.base.Provider` | `@register_provider("name")` |
| Tool | `aegis.tools.base.Tool` | `@register_tool` |
| Interface | `aegis.interface.base.Interface` | drive an `AegisEngine` |
| Memory retriever | `aegis.memory.retrieval.Retriever` | pass to `Mind(matcher, retriever)` |

A new provider only implements `_chat(prompt, role)` — transport only.
Prompts, JSON parsing, and safe fallbacks are shared, and no provider
can bypass the belief manager or tool permission rules.

Tools receive a sandboxed `ToolContext`: every path must resolve inside
the project root, and write tools require explicit permission
(`--allow-write` or full_access mode) no matter who asks.

## Web search

Aegis can look things up on the internet conversationally — just ask
("search the web for the latest Python release", "what's the latest on
X", "google Y"). The `web_search` tool fetches real results and Aegis
answers from them, citing what it found. It works with **no API key**
via DuckDuckGo; set a `BRAVE_API_KEY` environment variable to use the
Brave Search API instead (more reliable, free tier at
brave.com/search/api). The tool is read-only and fails gracefully with
no network.

## Layout

```
config/          config.json (runtime settings), canonical_titles.json
data/            aegis.db (SQLite memory, gitignored)
start.py         terminal launcher
desktop.py       desktop GUI launcher
src/aegis/
  core/          cognitive cycle, reasoning, belief manager, reflection,
                 context builder, fact fast-path, belief filter
  memory/        knowledge system, retrieval, SQLite store
  providers/     ollama, openai, mock + registry
  tools/         sandbox, registry, planner, router + builtin tools
  interface/     engine, output sink, chat flow, commands, access
    desktop/     Tkinter window, transcript, theme
tests/           pytest suite
```

## Development

```
.venv\Scripts\python.exe -m pytest
```

Aegis can inspect and edit its own project through its tools — ask it
to list files, read code, run the test suite, or (with permission)
write changes. That is by design: Aegis helps build Aegis.
