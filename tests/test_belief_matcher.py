from aegis.core.belief_matcher import BeliefMatcher
from aegis.core.models import CandidateBelief


def test_canonical_title_maps_aliases(matcher):
    assert matcher.canonical_title("project based learning") == (
        "Learning Style"
    )
    assert matcher.canonical_title("Learning Preference") == (
        "Learning Style"
    )


def test_canonical_title_passes_through_unknown(matcher):
    assert matcher.canonical_title("Coffee Preference") == (
        "Coffee Preference"
    )


def test_matches_by_alias(matcher):
    candidate = CandidateBelief("Learning Style", "prefers projects")
    candidate.add_alias("hands on learning")

    assert matcher.matches(candidate, "hands on learning")


def test_matches_by_token_similarity(matcher):
    candidate = CandidateBelief(
        "Gavin Learning Python", "learning python"
    )

    assert matcher.matches(candidate, "Learning Python Gavin")


def test_no_match_for_unrelated(matcher):
    candidate = CandidateBelief("Learning Style", "prefers projects")

    assert not matcher.matches(candidate, "Morning Routine Habits")


def test_similarity_identical_is_one(matcher):
    assert matcher.similarity("Learning Style", "learning style") == 1.0


def test_single_token_titles_never_fuzzy_match(matcher):
    candidate = CandidateBelief("Automation", "likes automation")

    assert not matcher.matches(candidate, "Motivation")


def test_from_file_loads_map(tmp_path):
    path = tmp_path / "titles.json"
    path.write_text(
        '{"Learning Style": ["project based learning"]}',
        encoding="utf-8",
    )

    matcher = BeliefMatcher.from_file(path)

    assert matcher.canonical_title("project based learning") == (
        "Learning Style"
    )


def test_from_file_missing_file_is_empty(tmp_path):
    matcher = BeliefMatcher.from_file(tmp_path / "missing.json")

    assert matcher.canonical_title("anything at all") == "anything at all"
