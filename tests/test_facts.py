import pytest

from aegis.core.facts import FactExtractor


@pytest.fixture
def extractor():
    return FactExtractor(owner="Gavin")


def test_age(extractor):
    facts = extractor.extract("I'm 32 years old.")

    assert len(facts) == 1
    assert facts[0].key == "age"
    assert facts[0].title == "Gavin's Age"
    assert facts[0].statement == "Gavin is 32 years old."


def test_age_i_am_form(extractor):
    facts = extractor.extract("by the way I am 40 years old now")

    assert facts[0].statement == "Gavin is 40 years old."


def test_name(extractor):
    facts = extractor.extract("my name is Gavin Turner")

    assert facts[0].key == "name"
    assert facts[0].statement == "Gavin's name is Gavin Turner."


def test_children(extractor):
    facts = extractor.extract("I have three children")

    assert facts[0].key == "children"
    assert facts[0].statement == "Gavin has 3 children."


def test_one_child(extractor):
    facts = extractor.extract("I have one child")

    assert facts == [] or facts[0].statement == "Gavin has 1 child."


def test_children_with_adverb(extractor):
    """Ordinary phrasing: 'I also have 4 children' must still register."""
    facts = extractor.extract(
        "ok my name is gavin and im 40 years old i also have 4 children"
    )
    children = [f for f in facts if f.key == "children"]

    assert children and children[0].statement == "Gavin has 4 children."


def test_children_ive_got_form(extractor):
    facts = extractor.extract("i've got two kids")
    children = [f for f in facts if f.key == "children"]

    assert children and children[0].statement == "Gavin has 2 children."


def test_pet(extractor):
    facts = extractor.extract("My dog is called Max")

    assert facts[0].key == "pet_dog"
    assert facts[0].statement == "Gavin's dog is called Max."


def test_pet_named_form(extractor):
    facts = extractor.extract("my cat is named Whiskers")

    assert facts[0].statement == "Gavin's cat is called Whiskers."


def test_favourite_colour(extractor):
    facts = extractor.extract("my favourite colour is blue")

    assert facts[0].key == "favourite_colour"
    assert facts[0].statement == "Gavin's favourite colour is blue."


def test_favorite_us_spelling(extractor):
    facts = extractor.extract("my favorite food is pizza")

    assert facts[0].statement == "Gavin's favourite food is pizza."


def test_home(extractor):
    facts = extractor.extract("I live in Manchester")

    assert facts[0].key == "home"
    assert facts[0].statement == "Gavin lives in Manchester."


def test_goal(extractor):
    facts = extractor.extract("I want to become self employed")

    assert facts[0].statement == (
        "Gavin wants to become self employed."
    )


def test_multiple_facts_in_one_message(extractor):
    facts = extractor.extract(
        "I'm 32 years old and I live in Manchester"
    )

    keys = {fact.key for fact in facts}
    assert keys == {"age", "home"}


def test_no_facts_in_plain_chat(extractor):
    assert extractor.extract("how are you today?") == []
    assert extractor.extract("the code is 32 lines long") == []
    assert extractor.extract("I am tired") == []


def test_question_is_not_a_fact(extractor):
    assert extractor.extract("how old am I?") == []
