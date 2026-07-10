"""Explicit personal fact extraction — the fast path to stable beliefs.

When the user directly states a fact about themselves ("I am 32 years
old", "my dog is called Max"), no inference is needed: the architecture
recognises it deterministically and stores it as a stable belief
immediately at full confidence.

Facts are keyed (age, name, favourite colour...) so a new value REVISES
the existing belief instead of creating a contradicting one, and stored
in third person from Aegis' perspective ("Gavin is 32 years old"), which
improves retrieval and consistency.

Regex only — the LLM has no say in what becomes a belief.
"""

import re


class ExtractedFact:

    def __init__(self, key, title, statement):
        self.key = key
        self.title = title
        self.statement = statement


NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}


def _count(text):
    text = text.lower()

    if text.isdigit():
        return int(text)

    return NUMBER_WORDS.get(text)


class FactExtractor:

    def __init__(self, owner="Gavin"):
        self.owner = owner

    def extract(self, message):
        """Returns a list of ExtractedFact for every explicit personal
        fact in the message. Empty list when none are stated."""
        facts = []

        for extractor in (
            self._age,
            self._name,
            self._children,
            self._pet,
            self._favourite,
            self._home,
            self._goal,
        ):
            fact = extractor(message)

            if fact:
                facts.append(fact)

        return facts

    def _age(self, message):
        match = re.search(
            r"\bi(?:'m| am)\s+(\d{1,3})\s+years?\s+old\b",
            message,
            re.IGNORECASE,
        )

        if not match:
            return None

        age = int(match.group(1))

        return ExtractedFact(
            key="age",
            title=f"{self.owner}'s Age",
            statement=f"{self.owner} is {age} years old.",
        )

    def _name(self, message):
        match = re.search(
            r"\bmy name is\s+([A-Z][\w-]*(?:\s+[A-Z][\w-]*)?)",
            message,
        )

        if not match:
            return None

        name = match.group(1).strip()

        return ExtractedFact(
            key="name",
            title=f"{self.owner}'s Name",
            statement=f"{self.owner}'s name is {name}.",
        )

    _CHILD_COUNT = (
        r"(\d+|one|two|three|four|five|six|seven|eight|nine|ten)"
        r"\s+(?:kids?|children)\b"
    )

    def _children(self, message):
        # Tolerate ordinary phrasing, incl. an adverb before the verb:
        # "i have", "i also have", "i already have", "i now have",
        # and "i've got" / "i have got".
        patterns = (
            r"\bi\s+(?:(?:also|already|now|just|even)\s+)?"
            r"have(?:\s+got)?\s+" + self._CHILD_COUNT,
            r"\bi'?ve(?:\s+got)?\s+" + self._CHILD_COUNT,
        )

        match = None

        for pattern in patterns:
            match = re.search(pattern, message, re.IGNORECASE)

            if match:
                break

        if not match:
            return None

        count = _count(match.group(1))

        if count is None:
            return None

        word = "child" if count == 1 else "children"

        return ExtractedFact(
            key="children",
            title=f"{self.owner}'s Children",
            statement=f"{self.owner} has {count} {word}.",
        )

    def _pet(self, message):
        match = re.search(
            r"\bmy\s+(dog|cat|bird|fish|rabbit|hamster|horse)"
            r"(?:'s name)?\s+is\s+(?:called\s+|named\s+)?"
            r"([A-Z][\w-]*)",
            message,
            re.IGNORECASE,
        )

        if not match:
            return None

        animal = match.group(1).lower()
        name = match.group(2).strip()

        return ExtractedFact(
            key=f"pet_{animal}",
            title=f"{self.owner}'s {animal.capitalize()}",
            statement=(
                f"{self.owner}'s {animal} is called {name}."
            ),
        )

    def _favourite(self, message):
        match = re.search(
            r"\bmy favou?rite\s+([\w ]+?)\s+is\s+([\w' -]+)",
            message,
            re.IGNORECASE,
        )

        if not match:
            return None

        thing = match.group(1).strip().lower()
        value = match.group(2).strip().rstrip(".!,")

        return ExtractedFact(
            key=f"favourite_{thing.replace(' ', '_')}",
            title=f"{self.owner}'s Favourite {thing.title()}",
            statement=(
                f"{self.owner}'s favourite {thing} is {value}."
            ),
        )

    def _home(self, message):
        match = re.search(
            r"\b[Ii] live in\s+([A-Z][\w' -]*)",
            message,
        )

        if not match:
            return None

        place = match.group(1).strip().rstrip(".!,")

        return ExtractedFact(
            key="home",
            title=f"{self.owner}'s Home",
            statement=f"{self.owner} lives in {place}.",
        )

    def _goal(self, message):
        match = re.search(
            r"\bi want to (?:become|be)\s+([\w' -]+)",
            message,
            re.IGNORECASE,
        )

        if not match:
            return None

        goal = match.group(1).strip().rstrip(".!,")

        return ExtractedFact(
            key=f"goal_{goal.replace(' ', '_')[:30].lower()}",
            title=f"{self.owner}'s Goal: {goal.title()}",
            statement=f"{self.owner} wants to become {goal}.",
        )
