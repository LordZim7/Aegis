"""The Planning Engine (Master Plan Phase 5).

Goals break into tasks, progress is tracked from natural conversation
("I finished X", "I'm stuck on Y"), blocked tasks trigger replanning,
and everything persists — a goal outlives any session.

Division of labour, as everywhere in Aegis: the LLM may PROPOSE a task
breakdown or an alternative step; the architecture gates every proposal
(count and length limits), owns all state transitions, and computes
progress mechanically.
"""

import re


class GoalPlanner:

    MIN_TASKS = 2
    MAX_TASKS = 7
    MAX_TASK_LENGTH = 140
    MAX_REPLAN_TASKS = 3

    def __init__(self, store, config, provider=None, owner="Gavin"):
        self.store = store
        self.config = config
        self.provider = provider
        self.owner = owner

    # -- creating goals ---------------------------------------------------

    def create_goal(self, title):
        """Create a goal and break it into tasks. Returns the goal
        dict (with tasks)."""
        goal_id = self.store.create_goal(title.strip())
        tasks = self._propose_tasks(title)

        for index, description in enumerate(tasks):
            self.store.add_goal_task(goal_id, description, index)

        return self.get_goal(goal_id)

    def _propose_tasks(self, title):
        fallback = [
            f"Work out what '{title}' needs to get started",
            "Take the first concrete step",
            "Review progress and decide the next step",
        ]

        if not self.provider:
            return fallback

        try:
            raw = self.provider._chat(
                "Break this goal into 3 to 6 short, concrete, "
                "ordered steps. One step per line, no numbering, no "
                "extra text.\n"
                f"Goal for {self.owner}: {title}",
                role="planner",
            )
        except Exception:
            return fallback

        tasks = [
            re.sub(r"^[\d\-.*)\s]+", "", line).strip()
            for line in raw.splitlines()
            if line.strip()
        ]
        tasks = [
            task
            for task in tasks
            if 3 <= len(task) <= self.MAX_TASK_LENGTH
        ]

        # Architecture gate: a sane breakdown or none at all.
        if not (self.MIN_TASKS <= len(tasks) <= self.MAX_TASKS):
            return fallback

        return tasks

    # -- state -----------------------------------------------------------

    def get_goal(self, goal_id):
        for goal in self.store.load_goals():
            if goal["id"] == goal_id:
                return goal

        return None

    def active_goals(self):
        return self.store.load_goals(status="active")

    def progress(self, goal):
        tasks = goal["tasks"]

        if not tasks:
            return 0, 0

        done = sum(1 for task in tasks if task["status"] == "done")
        return done, len(tasks)

    def complete_task(self, task, goal):
        self.store.update_goal_task(task["id"], "done")

        refreshed = self.get_goal(goal["id"])
        done, total = self.progress(refreshed)

        if done == total:
            self.store.set_goal_status(goal["id"], "completed")
            return "completed"

        return "progressed"

    def block_task(self, task, reason):
        self.store.update_goal_task(
            task["id"], "blocked", blocker=reason[:200]
        )

    # -- conversational tracking ---------------------------------------------

    def match_task(self, message):
        """Find the active-goal task this message is talking about —
        keyword overlap, mechanical."""
        message_words = self._words(message)
        best = None
        best_overlap = 0

        for goal in self.active_goals():
            for task in goal["tasks"]:
                if task["status"] == "done":
                    continue

                task_words = self._words(task["description"])
                overlap = len(message_words & task_words)

                if overlap > best_overlap and overlap >= 2:
                    best = (task, goal)
                    best_overlap = overlap

        return best

    @staticmethod
    def _words(text):
        stop = {
            "the", "a", "an", "to", "of", "and", "for", "with", "on",
            "in", "my", "i", "im", "ive", "have", "that", "this",
        }
        return {
            word
            for word in re.findall(r"[a-z0-9]+", text.lower())
            if word not in stop and len(word) > 2
        }

    # -- replanning --------------------------------------------------------------

    def replan_blocked(self, goal):
        """Propose alternative steps for blocked tasks. Gated: at most
        MAX_REPLAN_TASKS new steps; blocked tasks stay in the record
        (marked, never deleted)."""
        blocked = [
            task
            for task in goal["tasks"]
            if task["status"] == "blocked"
        ]

        if not blocked or not self.provider:
            return []

        added = []

        for task in blocked[: self.MAX_REPLAN_TASKS]:
            try:
                raw = self.provider._chat(
                    "This step of a plan is blocked. Suggest ONE "
                    "short alternative step to route around the "
                    "blocker. Reply with only the step text.\n"
                    f"Goal: {goal['title']}\n"
                    f"Blocked step: {task['description']}\n"
                    f"Blocker: {task['blocker'] or 'unknown'}",
                    role="planner",
                ).strip()
            except Exception:
                continue

            if 3 <= len(raw) <= self.MAX_TASK_LENGTH and "\n" not in raw:
                order = max(
                    (t["order_index"] for t in goal["tasks"]),
                    default=0,
                ) + 1
                self.store.add_goal_task(goal["id"], raw, order)
                added.append(raw)

        return added


# -- natural language triggers -------------------------------------------------

PLAN_REQUEST = re.compile(
    r"\b(?:help me plan|make (?:me )?a plan (?:for|to)|"
    r"plan out|i want to plan|let'?s plan)\s+(.+)",
    re.IGNORECASE,
)

DONE_STATEMENT = re.compile(
    r"\bi(?:'ve| have)?\s*(?:just\s+)?"
    r"(?:finished|completed|done with|did)\s+(.+)",
    re.IGNORECASE,
)

BLOCKED_STATEMENT = re.compile(
    r"\bi(?:'m| am)?\s*(?:stuck on|blocked on|can'?t (?:do|get past))"
    r"\s+(.+)",
    re.IGNORECASE,
)


# "set X as a goal" / "make this a goal"
GOAL_AS_REQUEST = re.compile(
    r"\b(?:set|make|save|add)\s+(.+?)\s+as\s+(?:a\s+|the\s+)?goal",
    re.IGNORECASE,
)

# "add a goal to X" / "create a new goal: X"
GOAL_REQUEST = re.compile(
    r"\b(?:set|add|create|make)\s+(?:a\s+)?(?:new\s+)?goal"
    r"(?:\s+(?:for|to|of|called))?\s*[:\-]?\s*(.+)",
    re.IGNORECASE,
)

# Phrasings whose subject lives in the conversation, not the message.
CONTEXT_GOAL_PHRASES = (
    "set this as a goal",
    "set that as a goal",
    "make this a goal",
    "make that a goal",
    "add this as a goal",
    "remember this as something to come back",
    "something to come back on",
    "something to come back to",
)

_CONTEXT_WORDS = {
    "this", "that", "it", "this project", "the project", "for this",
}


def parse_plan_request(message):
    match = PLAN_REQUEST.search(message)
    return match.group(1).strip().rstrip(".!?") if match else None


def parse_goal_request(message):
    """An explicit request to create a goal. Returns the goal title,
    "" when the title must come from conversation context ("set this
    as a goal"), or None when it isn't a goal request. This is what
    keeps "set this as a goal" from being answered with an empty
    promise — the architecture creates the goal, or asks."""
    lowered = message.lower()

    if any(phrase in lowered for phrase in CONTEXT_GOAL_PHRASES):
        return ""

    for pattern in (GOAL_AS_REQUEST, GOAL_REQUEST):
        match = pattern.search(message)

        if not match:
            continue

        title = match.group(1).strip().rstrip(".!?")

        if not title or title.lower().strip() in _CONTEXT_WORDS:
            return ""

        return title

    return None


def parse_done_statement(message):
    match = DONE_STATEMENT.search(message)
    return match.group(1).strip().rstrip(".!?") if match else None


def parse_blocked_statement(message):
    match = BLOCKED_STATEMENT.search(message)
    return match.group(1).strip().rstrip(".!?") if match else None
