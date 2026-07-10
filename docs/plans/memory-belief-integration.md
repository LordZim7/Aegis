# Aegis Architecture Improvement Plan – Memory & Belief Integration

## Context

Project Aegis is a personal lifelong AI collaborator.

It is **not** intended to behave like a stateless chatbot.

The architecture already contains:

* Experiences
* Observations
* Candidate Beliefs
* Stable Beliefs
* Identity generation
* Memory retrieval
* Multiple providers (OpenAI / Ollama)
* Tool routing

The architecture is correct, but the chat system is not consistently using it.

The goal of this task is **not** to improve the LLM.

The goal is to ensure the **architecture** controls the conversation.

---

# Problem 1 – Stable beliefs are never injected into conversation

## Example

User:

> I am 32 years old.

Aegis stores:

```
Stable Belief
-------------
I am 32 years old
Confidence: 100%
```

Later:

User:

> How old am I?

Current reply:

> I don't have access to your personal information.

This proves the belief exists but was never retrieved before generating the response.

---

## Required behaviour

Every conversational reply should have access to relevant stable beliefs.

The flow should become:

```
User Message
      ↓
Intent Analysis
      ↓
Relevant Belief Retrieval
      ↓
Relevant Memory Retrieval
      ↓
Identity
      ↓
Context Builder
      ↓
Provider
      ↓
Response
```

The provider should never have to guess what it knows.

---

# Problem 2 – Providers believe they are generic assistants

Current responses include:

> My primary function is to assist with project files.

or

> I don't have access to personal information.

These are provider defaults leaking through.

Aegis should always behave as Aegis regardless of provider.

Every provider should receive the same identity and system prompt.

The provider should never decide whether it has memory.

Aegis decides that.

---

# Problem 3 – Provider claims memory actions it never performed

Current response:

> I've noted that.

or

> I'll remember that.

This is incorrect.

The provider has no authority to write memory.

Memory writes belong exclusively to the architecture.

Required behaviour:

```
User says:

"I am 32."

↓

Architecture writes belief

↓

Architecture confirms success

↓

Provider may now naturally acknowledge it.
```

The provider should never invent memory operations.

---

# Problem 4 – Personal facts should use a fast path

Current pipeline:

Experience
↓

Observation

↓

Reasoning

↓

Candidate

↓

Belief

This is unnecessary for explicit user facts.

If the user directly states:

"I have three children."

"I am 32."

"I want to become self employed."

then the architecture should recognise these as explicit user-confirmed facts.

Recommended flow:

```
Explicit User Fact

↓

High confidence

↓

Stable Belief

↓

Store immediately
```

No inference required.

---

# Problem 5 – Candidate beliefs contain noise

Examples currently stored:

* Code Has Bugs
* Needs Debugging
* Project metadata inquiry
* Understanding Test Frameworks
* Insufficient Details

These are not long-term beliefs.

They are temporary observations.

Candidate beliefs should represent persistent knowledge only.

Introduce filtering so transient observations are discarded before entering long-term memory.

---

# Problem 6 – Missing Context Builder

The conversation currently appears to do something similar to:

```
provider.reply(user_message)
```

Instead build conversation context first.

Example:

```
Relevant Stable Beliefs

- User is 32 years old.
- User has three children.
- User enjoys project-based learning.
- User wants to become self employed.

Relevant Candidate Beliefs

...

Current Identity

...

Recent Memories

...

Current User Message

How old am I?
```

Only then call the provider.

---

# Problem 7 – Belief format

Current belief:

```
I am in fact 32 years old
```

Better:

```
User is 32 years old
```

or

```
Age = 32
```

Beliefs should be stored from Aegis' perspective rather than echoing the user's wording.

This improves retrieval and consistency.

---

# Problem 8 – Automatic memory retrieval

If the user asks:

* What do you know about me?
* Who am I?
* What have I told you?
* Tell me about myself.
* How old am I?
* Do you remember...

The architecture should automatically perform belief retrieval before the provider is called.

The user should never need to manually invoke `/recall`.

---

# Problem 9 – Context ownership

The provider should become stateless.

It should receive everything it needs.

Example:

```
ConversationContext

Stable Beliefs

Candidate Beliefs

Identity

Relevant Memories

Tool Results

Current User Message
```

The provider should simply generate the best response from that context.

Architecture owns memory.

Provider owns language generation.

---

# Goal

The end result should be:

* Every provider behaves like Aegis.
* Stable beliefs are automatically available in conversation.
* Explicit user facts become stable beliefs without unnecessary reasoning.
* Candidate beliefs only contain meaningful long-term knowledge.
* Providers never claim to remember or forget anything themselves.
* The architecture, not the LLM, determines what Aegis knows.

The objective is to make Aegis feel like a persistent cognitive system rather than a chatbot with optional memory.


# Problem 10 – Terminal Interface Limits Development

## Current Situation

Aegis is currently operated through a terminal REPL.

While this has been useful during early development, it is now slowing development and reducing usability.

Examples:

* Multi-line code cannot be pasted naturally.
* Files cannot be dragged directly into conversations.
* Long conversations become difficult to navigate.
* Memory, beliefs and reports require slash commands instead of being visible.
* Tool execution is difficult to inspect.
* Rich outputs (markdown, tables, syntax highlighting) are limited.
* It is difficult to compare previous conversations.
* Copying and debugging code is cumbersome.

The interface is now limiting the architecture rather than supporting it.

---

# Goal

Design a proper Aegis desktop interface that remains completely separate from the cognitive architecture.

The UI should simply communicate with an AegisSession.

The cognitive architecture must remain UI-independent.

The same backend should eventually support:

* Terminal
* Desktop GUI
* Web Interface
* Voice Interface

without modification.

---

# Requirements

## Modern Chat Interface

The desktop UI should resemble modern AI chat applications.

Features:

* Conversation history
* Markdown rendering
* Syntax highlighting
* Code blocks
* Copy buttons
* Streaming responses
* Scrollable history
* Message timestamps

---

## Proper Multi-line Input

Replace the terminal input with a rich text editor.

Required behaviour:

* Enter sends message.
* Shift+Enter creates a new line.
* Unlimited message length.
* Proper indentation for code.

The user should be able to paste entire source files naturally.

---

## Drag-and-Drop Files

Support:

* Python files
* Markdown
* Text
* JSON
* ZIP projects

Files should automatically become available to Aegis tools.

---

## Built-in Code Viewer

When Aegis returns code:

* Syntax highlighting
* Line numbers
* Copy button
* Optional "Apply" or "Save As"

---

## Memory Sidebar

A dedicated panel showing:

Stable Beliefs

Candidate Beliefs

Recent Experiences

Recent Observations

Current Identity

This should update live as Aegis thinks.

---

## Tool Activity Window

Show every tool invocation.

Example:

Read File

Searching Memory

Running Reflection

Writing Belief

Searching Project

Executing Tool Plan

This makes Aegis feel like an active cognitive system rather than a black-box chatbot.

---

## Reflection Dashboard

Display:

* Total experiences
* Total observations
* Candidate beliefs
* Stable beliefs
* Reflection history
* Confidence changes
* Belief promotions

This provides visibility into Aegis' internal cognitive state.

---

## Conversation Inspector

Allow selecting any previous message and viewing:

* Retrieved memories
* Retrieved beliefs
* Retrieved identity
* Tool calls
* Provider used
* Prompt context (developer/debug mode)

This will be invaluable for debugging the architecture.

---

## Provider Controls

Switch providers from the UI.

Display:

Current Provider

Current Model

Response Time

Token Usage (where available)

Errors

This allows direct comparison between providers.

---

## Long-Term Vision

The interface should not merely imitate ChatGPT.

It should expose Aegis' cognition.

The user should be able to observe how Aegis reasons, remembers, reflects, reinforces beliefs, executes tools, and builds identity over time.

The UI should make the cognitive architecture visible rather than hiding it.

---

# Design Principle

The desktop application must remain a thin presentation layer.

It should never contain business logic.

All cognition, memory, reasoning, reflection, and tool execution must remain inside the Aegis backend.

The UI simply visualises and interacts with that architecture.

---

# Implementation Status

Problems 1–9 (memory & belief integration): **done.** See the commit
"Implement memory-belief integration".

Problem 10 (desktop interface): **first version done.**

Delivered:

- `Output` sink (`interface/output.py`) decouples all cognition from
  `print()`. `ConsoleOutput` drives the terminal; `CaptureOutput` records
  typed events for the GUI. The terminal REPL is byte-for-byte unchanged.
- `AegisEngine` (`interface/engine.py`): the headless, UI-independent
  conversation API. Every interface talks to it; it never prints.
- Tkinter desktop app (`interface/desktop/`): chat transcript with
  markdown-lite + code blocks, multi-line input (Enter / Shift+Enter),
  live memory sidebar (beliefs, candidates, counts) + identity tab, tool
  activity panel, provider dropdown, background threading. Launch with
  `python desktop.py`.
- The backend is genuinely UI-independent: terminal and desktop share one
  `AegisEngine`; a web or voice front end would too.

Deferred to a later pass (require larger work or extra dependencies):

- Token-by-token **streaming** — providers currently return complete
  replies; the UI shows a "thinking" state instead.
- **Drag-and-drop files** — native DnD needs a non-stdlib package
  (`tkinterdnd2`); not added to keep the zero-dependency footprint.
- **Conversation inspector** (per-message retrieved beliefs/memories/
  prompt), **multi-tab conversations**, and the full **reflection
  dashboard** with confidence-change history.
