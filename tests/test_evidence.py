import pytest

from aegis.core.evidence import Evidence, EvidenceExtractor


@pytest.fixture
def extractor():
    return EvidenceExtractor(owner="Gavin")


def keys_values(evidence):
    return {(item.key, item.value.lower()) for item in evidence}


def test_explicit_fact_becomes_fact_evidence(extractor):
    evidence = extractor.extract("I'm 32 years old.")

    facts = [item for item in evidence if item.kind == "fact"]
    assert len(facts) == 1
    assert facts[0].key == "age"
    assert facts[0].confidence == 100
    assert facts[0].supporting_text == "I'm 32 years old."


def test_game_mention(extractor):
    evidence = extractor.extract("I've started playing WoW")

    mentions = [item for item in evidence if item.kind == "mention"]
    assert ("game_mention", "wow") in keys_values(mentions)
    assert mentions[0].topic() == "Gaming"


def test_identity_mention_maps_topic(extractor):
    evidence = extractor.extract("I'm a gamer.")

    assert ("interest_mention", "gaming") in keys_values(evidence)
    assert evidence[0].topic() == "Gaming"


def test_learning_mention_topic_is_value(extractor):
    evidence = extractor.extract("I'm learning guitar")

    mentions = [item for item in evidence if item.kind == "mention"]
    assert ("learning_mention", "guitar") in keys_values(mentions)
    assert mentions[0].topic() == "Guitar"


def test_interest_mention(extractor):
    evidence = extractor.extract("I really enjoy woodworking")

    assert ("interest_mention", "woodworking") in keys_values(evidence)


def test_mention_confidence_below_fact(extractor):
    evidence = extractor.extract("I've been playing Factorio")

    assert all(
        item.confidence < 100
        for item in evidence
        if item.kind == "mention"
    )


def test_plain_chat_yields_nothing(extractor):
    assert extractor.extract("how are you today?") == []
    assert extractor.extract("can you list the project files?") == []


def test_noise_values_filtered(extractor):
    evidence = extractor.extract("I love it")

    assert evidence == []


def test_dedupe(extractor):
    evidence = extractor.extract(
        "I'm a gamer and I really enjoy gaming"
    )

    values = [item.value.lower() for item in evidence]
    assert values.count("gaming") == 1


def test_evidence_persists_and_loads(store):
    item = Evidence(
        key="game_mention",
        value="WoW",
        kind="mention",
        speaker="Gavin",
        supporting_text="I've started playing WoW",
        confidence=80,
    )

    store.save_evidence(item)

    assert item.id is not None
    rows = store.load_evidence()
    assert len(rows) == 1
    assert rows[0]["value"] == "WoW"
    assert rows[0]["kind"] == "mention"


def test_observation_evidence_linking(store):
    item = Evidence(
        key="interest_mention",
        value="Gaming",
        kind="mention",
        speaker="Gavin",
        supporting_text="I'm a gamer",
    )
    store.save_evidence(item)
    store.link_observation_evidence(42, [item.id])

    rows = store.evidence_for_observation(42)
    assert len(rows) == 1
    assert rows[0]["value"] == "Gaming"
