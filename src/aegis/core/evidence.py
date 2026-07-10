"""Evidence: raw information, nothing more (Curiosity Stage 1).

Evidence never contains AI opinions — only things that actually
happened: explicit facts ("Age = 32") and mentions ("Game Mention =
World of Warcraft", "Interest Mention = Gaming"). Every item carries
its source conversation, speaker, confidence, and the verbatim
supporting text, so every later belief can answer "why?".

Extraction is deterministic (regex) — the LLM does not decide what
counts as evidence.
"""

import re

from aegis.core.facts import FactExtractor


class Evidence:

    def __init__(
        self,
        key,
        value,
        kind,
        speaker,
        supporting_text,
        confidence=100,
        experience_id=None,
        investigation_id=None,
        polarity="positive",
    ):
        self.key = key
        self.value = value
        self.kind = kind  # fact | mention | answer | denial
        self.polarity = polarity  # positive | negative
        self.speaker = speaker
        self.supporting_text = supporting_text
        self.confidence = confidence
        self.experience_id = experience_id
        self.investigation_id = investigation_id
        self.id = None

    def topic(self):
        """The investigation topic this evidence belongs to."""
        if self.key == "game_mention":
            if self.value.lower() in KNOWN_GAMES:
                return "Gaming"

            # "playing badminton/chess/football" is its own topic.
            return self.value.title()

        return self.value.title()


# Video games cluster under one "Gaming" topic; other "playing X"
# mentions (sports, instruments) keep their own topic.
KNOWN_GAMES = {
    "wow", "world of warcraft", "ck3", "crusader kings",
    "crusader kings 3", "factorio", "minecraft", "fortnite",
    "league of legends", "dota", "cs2", "counter-strike", "valorant",
    "elden ring", "skyrim", "baldur's gate", "baldurs gate 3",
    "stellaris", "civilization", "civ 6", "rimworld", "terraria",
    "starcraft", "diablo", "path of exile", "overwatch", "apex",
    "cod", "call of duty", "gta", "red dead redemption",
    "video games", "videogames", "games",
}

# "I'm a gamer" -> Gaming, etc. Nouns worth normalising to a topic.
IDENTITY_TOPICS = {
    "gamer": "Gaming",
    "programmer": "Programming",
    "developer": "Programming",
    "coder": "Programming",
    "musician": "Music",
    "guitarist": "Guitar",
    "gardener": "Gardening",
    "runner": "Running",
    "cyclist": "Cycling",
    "reader": "Reading",
    "writer": "Writing",
    "cook": "Cooking",
    "chef": "Cooking",
    "artist": "Art",
    "photographer": "Photography",
}

_ACTIVITY_KEYS = {
    "playing": "game_mention",
    "learning": "learning_mention",
    "building": "project_mention",
    "making": "project_mention",
    "reading": "reading_mention",
    "watching": "watching_mention",
    "practicing": "learning_mention",
    "practising": "learning_mention",
}


class EvidenceExtractor:
    """Turns a user message into evidence rows.

    Facts (via FactExtractor patterns) become kind='fact' at 100.
    Mentions (activities, identities, interests) become kind='mention'
    at 80 — enough to notice, not enough to believe.
    """

    MENTION_CONFIDENCE = 80

    def __init__(self, owner="Gavin"):
        self.owner = owner
        self.facts = FactExtractor(owner=owner)

    def extract(self, message):
        evidence = []

        for fact in self.facts.extract(message):
            evidence.append(
                Evidence(
                    key=fact.key,
                    value=fact.statement,
                    kind="fact",
                    speaker=self.owner,
                    supporting_text=message,
                    confidence=100,
                )
            )

        denials = self._denials(message)
        evidence.extend(denials)

        # A denial turn is corrective; don't mine it for new interests
        # ("I don't really like gaming" must not create a Gaming
        # mention).
        if not denials:
            evidence.extend(self._activity_mentions(message))
            evidence.extend(self._identity_mentions(message))
            evidence.extend(self._interest_mentions(message))

        return self._dedupe(evidence)

    # -- negative evidence ---------------------------------------------------

    _PET_WORDS = "dog|cat|bird|fish|rabbit|hamster|horse"

    def _denials(self, message):
        """Explicit denials become NEGATIVE evidence at full
        confidence — the user correcting the record outranks anything
        previously inferred."""
        results = []

        # "I don't have a dog" / "I have no dog"
        for match in re.finditer(
            rf"\bi (?:don'?t|do not) have (?:a|an|any)?\s*"
            rf"({self._PET_WORDS})\b"
            rf"|\bi have no\s+({self._PET_WORDS})\b",
            message,
            re.IGNORECASE,
        ):
            animal = (match.group(1) or match.group(2)).lower()
            results.append(
                Evidence(
                    key=f"pet_{animal}",
                    value=f"{self.owner} does not have a {animal}.",
                    kind="denial",
                    polarity="negative",
                    speaker=self.owner,
                    supporting_text=message,
                    confidence=100,
                )
            )

        # "I don't have kids/children"
        if re.search(
            r"\bi (?:don'?t|do not) have (?:any\s+)?(?:kids?|children)"
            r"\b|\bi have no (?:kids?|children)\b",
            message,
            re.IGNORECASE,
        ):
            results.append(
                Evidence(
                    key="children",
                    value=f"{self.owner} does not have children.",
                    kind="denial",
                    polarity="negative",
                    speaker=self.owner,
                    supporting_text=message,
                    confidence=100,
                )
            )

        # "I'm not a gamer" — identity denial
        for match in re.finditer(
            r"\bi(?:'m| am) not (?:really\s+)?(?:a|an)\s+"
            r"([a-z][\w-]{2,20})\b",
            message,
            re.IGNORECASE,
        ):
            noun = match.group(1).lower()

            if noun in IDENTITY_TOPICS:
                topic = IDENTITY_TOPICS[noun]
                results.append(
                    Evidence(
                        key="interest_mention",
                        value=topic,
                        kind="denial",
                        polarity="negative",
                        speaker=self.owner,
                        supporting_text=message,
                        confidence=100,
                    )
                )

        # "I don't (really) like/enjoy/play X (anymore)"
        for match in re.finditer(
            r"\bi (?:don'?t|do not|no longer) "
            r"(?:really\s+|actually\s+)?"
            r"(?:like|love|enjoy|play)\s+"
            r"(?:playing\s+)?([\w][\w' -]{2,40}?)"
            r"(?=[.,!?;]|\s+(?:anymore|any more|these days|now)\b|$)",
            message,
            re.IGNORECASE,
        ):
            value = self._trim_value(match.group(1))

            if not value or self._looks_like_noise(value):
                continue

            results.append(
                Evidence(
                    key="interest_mention",
                    value=value,
                    kind="denial",
                    polarity="negative",
                    speaker=self.owner,
                    supporting_text=message,
                    confidence=100,
                )
            )

        return results

    # -- mention patterns --------------------------------------------------

    def _activity_mentions(self, message):
        """"I've started playing WoW", "I'm learning guitar"..."""
        results = []
        pattern = re.compile(
            r"\bi(?:'ve| have|'m| am)?\s*"
            r"(?:just |recently |started |been |am |keep |still "
            r"|always )*"
            r"(playing|learning|building|making|reading|watching|"
            r"practicing|practising)\s+"
            r"(?:the\s+|a\s+|an\s+|some\s+)?"
            r"([\w][\w' :-]{1,40}?)(?=[.,!?;]|\s+(?:and|but|so|"
            r"because|which|lately|recently|again|now|these days)\b|$)",
            re.IGNORECASE,
        )

        for match in pattern.finditer(message):
            verb = match.group(1).lower()
            value = self._trim_value(match.group(2))

            if not value or self._looks_like_noise(value):
                continue

            results.append(
                Evidence(
                    key=_ACTIVITY_KEYS[verb],
                    value=value,
                    kind="mention",
                    speaker=self.owner,
                    supporting_text=message,
                    confidence=self.MENTION_CONFIDENCE,
                )
            )

        return results

    def _identity_mentions(self, message):
        """"I'm a gamer", "I am a programmer"..."""
        results = []
        pattern = re.compile(
            r"\bi(?:'m| am)\s+(?:a|an)\s+([a-z][\w-]{2,20})\b",
            re.IGNORECASE,
        )

        for match in pattern.finditer(message):
            noun = match.group(1).lower()

            if noun not in IDENTITY_TOPICS:
                continue

            results.append(
                Evidence(
                    key="interest_mention",
                    value=IDENTITY_TOPICS[noun],
                    kind="mention",
                    speaker=self.owner,
                    supporting_text=message,
                    confidence=self.MENTION_CONFIDENCE,
                )
            )

        return results

    def _interest_mentions(self, message):
        """"I really enjoy woodworking", "I love strategy games"..."""
        results = []
        pattern = re.compile(
            r"\bi\s+(?:really\s+|absolutely\s+)?"
            r"(?:like|love|enjoy)\s+"
            r"(?:playing\s+|doing\s+)?"
            r"([\w][\w' -]{2,40}?)(?=[.,!?;]|\s+(?:and|but|so|"
            r"because|when|most)\b|$)",
            re.IGNORECASE,
        )

        for match in pattern.finditer(message):
            value = self._trim_value(match.group(1))

            if not value or self._looks_like_noise(value):
                continue

            results.append(
                Evidence(
                    key="interest_mention",
                    value=value,
                    kind="mention",
                    speaker=self.owner,
                    supporting_text=message,
                    confidence=self.MENTION_CONFIDENCE,
                )
            )

        return results

    # Adverbial tails that are not part of the topic itself:
    # "guitar whenever I can" -> "guitar".
    _TRAILING_CUTOFF = re.compile(
        r"\s+(?:whenever|when|while|most|every|each|some|often|"
        r"usually|sometimes|lately|today|tonight|again|now|"
        r"a lot|lots)\b.*$",
        re.IGNORECASE,
    )

    def _trim_value(self, value):
        value = self._TRAILING_CUTOFF.sub("", value.strip())
        value = re.sub(r"'s$", "", value)  # possessive, not plural s
        return value.strip()

    def _looks_like_noise(self, value):
        """Values that are pronouns/filler, not real topics."""
        lowered = value.lower().strip()

        noise = {
            "it", "this", "that", "them", "you", "me", "him", "her",
            "the", "a", "an", "one", "some", "things", "stuff",
            "to", "with you", "talking", "chatting",
        }

        return lowered in noise or len(lowered) < 3

    def _dedupe(self, evidence):
        seen = set()
        unique = []

        for item in evidence:
            marker = (item.key, item.value.lower())

            if marker in seen:
                continue

            seen.add(marker)
            unique.append(item)

        return unique
