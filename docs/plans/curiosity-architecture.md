# Project Aegis - Cognitive Learning, Reflection & Curiosity Architecture

## Vision

Project Aegis should not become a chatbot that simply remembers facts.

It should become a cognitive system that learns about the people it interacts with in the same way humans do:

* Observe
* Become curious
* Ask questions
* Gather evidence
* Reflect
* Form beliefs
* Revise those beliefs over time

Memory should not be the end goal.

Understanding should.

---

# Core Philosophy

Facts are not beliefs.

Observations are not beliefs.

Beliefs are not facts.

Understanding is built through evidence gathered over many conversations.

Aegis should actively seek missing information before deciding what it believes.

---

# The New Cognitive Pipeline

```text
Conversation
        │
        ▼
Evidence Extraction
        │
        ▼
Evidence Store
        │
        ▼
Curiosity Engine
        │
        ▼
Observation Engine
        │
        ▼
Reflection Engine
        │
        ▼
Stable Beliefs
        │
        ▼
Identity Model
```

Each stage has a unique responsibility.

---

# Stage 1 - Evidence

Evidence is raw information.

Nothing more.

Examples

User:

"I'm 32."

↓

Evidence

Age = 32

---

"My dog is called Max."

↓

Dog = Max

---

"I've started playing WoW."

↓

Game Mention = World of Warcraft

---

"I'm a gamer."

↓

Interest Mention = Gaming

Evidence should never contain AI opinions.

Only things that actually happened.

Every evidence item must include:

* Source conversation
* Timestamp
* Confidence
* Speaker
* Supporting text

---

# Stage 2 - Curiosity Engine (NEW)

This is the most important addition.

Aegis should recognise when it has discovered a potentially important topic but does not yet understand it well enough.

Instead of immediately creating beliefs, it should gather more evidence.

Think of this as an interview rather than an interrogation.

Example

User

"I'm a gamer."

Current behaviour

Store:

Gaming

Done.

Desired behaviour

Aegis

"Oh nice! What kinds of games do you usually enjoy?"

User

"Mostly WoW and CK3."

Aegis

"What do you enjoy most about CK3?"

User

"I like the dynasty building and long-term strategy."

Aegis

"So it's the long-term planning and emergent storytelling that appeals to you?"

User

"Exactly."

Only now has Aegis gathered enough evidence to begin understanding the preference.

---

# Curiosity Goals

The objective is not to ask endless questions.

The objective is to reduce uncertainty.

The Curiosity Engine should identify missing information.

Examples

User

"I like programming."

↓

Unknown

Languages?

Experience?

Favourite area?

Reason?

↓

Ask naturally.

---

User

"I'm learning guitar."

↓

Unknown

Genre?

Goals?

Experience?

↓

Ask naturally.

---

User

"I'm building a house."

↓

Unknown

Profession?

DIY?

Investment?

↓

Ask naturally.

---

# Curiosity Rules

Curiosity must always feel natural.

Never interrogate.

Never ask more than one follow-up question at a time.

Allow the user to steer the conversation.

If the user changes topic, follow them.

If the user says

"Let's talk about something else."

or

"Anyway..."

or

"Never mind."

Immediately abandon the curiosity thread.

Curiosity is an opportunity, never an obligation.

---

# Curiosity Queue

Each interesting topic should become a temporary investigation.

Example

Topic

Gaming

Confidence

40%

Evidence

"I'm a gamer."

Open Questions

* Favourite genres
* Favourite games
* Why those games?
* Casual or competitive?

Status

Open

Once sufficient evidence exists:

Status

Resolved

Reflection may now evaluate it.

---

# Stage 3 - Observation Engine

Observations are hypotheses.

Examples

Evidence

WoW

CK3

Factorio

↓

Observation

User enjoys deep progression games.

Confidence

75%

Observations should always cite supporting evidence.

They are allowed to be wrong.

---

# Stage 4 - Reflection Engine

Reflection evaluates observations over time.

It should ask:

* Has this observation been reinforced?
* Has contradictory evidence appeared?
* Should confidence change?
* Should observations merge?
* Has enough evidence accumulated to create a belief?
* Should obsolete beliefs decay?

Reflection should think across weeks and months, not single conversations.

---

# Stage 5 - Stable Beliefs

Beliefs are durable conclusions supported by evidence.

Example

Belief

The user prefers deep strategy and progression games.

Confidence

97%

Supporting Evidence

WoW

CK3

Factorio

Dynasty building

Long-term planning

Emergent storytelling

Notice

The user never explicitly stated this belief.

Aegis discovered it.

---

# Identity Model

Identity should emerge automatically.

Beliefs

Enjoys programming.

Builds AI systems.

Prefers self-hosting.

Enjoys strategy games.

↓

Identity

Builder

AI Enthusiast

Strategic Thinker

Identity should never be manually assigned.

It should continuously evolve.

---

# Evidence Provenance

Every belief must answer:

Why do I believe this?

The system should display:

* Supporting evidence
* Supporting observations
* Confidence history
* Contradictions
* Last reinforcement
* Reflection history

Beliefs must always be explainable.

---

# Reflection Report

Running

/reflect

should report meaningful work.

Example

Evidence processed:
31

Curiosity investigations completed:
2

Observations created:
5

Observations merged:
3

Beliefs promoted:
2

Beliefs updated:
4

Contradictions resolved:
1

Identity changed:
Yes

Reflection should become the cognitive consolidation engine.

---

# Conversation Behaviour

Aegis should stop treating every user message as an isolated interaction.

Instead it should recognise opportunities to understand the user more deeply.

Example

User

"I'm a gamer."

↓

Curiosity

"What kinds of games do you enjoy?"

↓

Evidence grows.

↓

"Mostly WoW and CK3."

↓

Curiosity

"What is it about those games that you enjoy?"

↓

Evidence grows.

↓

"I love the long-term strategy."

↓

Observation

User values strategic planning.

↓

Months later

Repeated evidence.

↓

Belief

The user prefers complex strategy and progression systems.

The belief emerges naturally through conversation rather than being assumed.

---

# Design Principles

The purpose of conversation is not only to answer questions.

It is also to understand the person speaking.

Curiosity should be driven by uncertainty.

Reflection should be driven by accumulated evidence.

Beliefs should be driven by repeated observations.

Identity should emerge from stable beliefs.

The assistant should not memorise conversations.

It should learn from them.

The goal of Project Aegis is not to build a chatbot with memory.

The goal is to build a cognitive architecture that develops an increasingly accurate, explainable and evidence-backed understanding of the people and world around it while remaining respectful of the user's control over the conversation.


Project Aegis
Master Development Plan v2

1. Vision
2. Core Philosophy
3. Cognitive Principles
4. System Architecture
5. Development Phases

Phase 1 – Foundation
Phase 2 – Conversation
Phase 3 – Cognitive Learning
    • Evidence
    • Curiosity
    • Observations
    • Reflection
    • Beliefs
    • Identity
Phase 4 – Reasoning
Phase 5 – Planning
Phase 6 – Tool Framework
Phase 7 – Desktop Companion
Phase 8 – Observability
Phase 9 – Testing
Phase 10 – Cognitive Operating System
Phase 11 – Cognitive Rhythm
    • Awake
    • Idle
    • Sleeping
    • Deep Reflection
Phase 12 – Long-term Evolution

Appendix
• Database Design
• Memory Layers
• Life Threads
• Reflection Journal
• Multi-model Strategy
• Design Principles
• Definition of Success