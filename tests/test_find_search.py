"""B1: find_files + search_text tools and their router phrases."""

import pytest

from aegis.tools.base import ToolContext
from aegis.tools.builtin.files import FindFilesTool, SearchTextTool
from aegis.tools.router import NaturalToolRouter


@pytest.fixture
def workspace(tmp_path):
    (tmp_path / "report.pdf").write_text("x", encoding="utf-8")
    (tmp_path / "Invoice-June.PDF").write_text("x", encoding="utf-8")
    (tmp_path / "notes 2026.txt").write_text(
        "learning guitar chords", encoding="utf-8"
    )
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "invoice-07.pdf").write_text(
        "x", encoding="utf-8"
    )
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "hidden.pdf").write_text("x", encoding="utf-8")
    return ToolContext(tmp_path)


# -- find_files -----------------------------------------------------------


def test_find_by_extension(workspace):
    result = FindFilesTool().run(workspace, "*.pdf")

    assert result.success
    assert "Found 3 files" in result.summary  # data/ is excluded
    assert any("invoice-07.pdf" in line for line in result.details)
    assert not any("hidden.pdf" in line for line in result.details)


def test_find_matches_case_insensitively(workspace):
    result = FindFilesTool().run(workspace, ".pdf")

    assert "Found 3 files" in result.summary
    assert any("Invoice-June.PDF" in line for line in result.details)


def test_find_by_glob(workspace):
    result = FindFilesTool().run(workspace, "invoice*")

    assert "Found 2 files" in result.summary


def test_find_by_name_fragment_with_spaces(workspace):
    result = FindFilesTool().run(workspace, "notes 2026")

    assert "Found 1 files" in result.summary


def test_find_respects_limit(workspace):
    result = FindFilesTool().run(workspace, "*.pdf --limit 1")

    assert "Found 3 files" in result.summary
    assert any("more matches not shown" in line for line in result.details)


def test_find_empty_pattern_fails_cleanly(workspace):
    result = FindFilesTool().run(workspace, "")

    assert not result.success


def test_find_stays_in_sandbox(workspace):
    result = FindFilesTool().run(workspace, "* --folder ..")

    assert not result.success
    assert "workspace" in result.summary.lower()


def test_find_encode_arguments():
    encoded = FindFilesTool().encode_arguments(
        {"pattern": "*.pdf", "folder": "sub", "limit": 5}
    )

    assert encoded == "*.pdf --folder sub --limit 5"


def test_find_missing_inputs():
    assert FindFilesTool().missing_inputs("") == ["pattern"]
    assert FindFilesTool().missing_inputs("*.pdf") == []


# -- search_text ----------------------------------------------------------


def test_search_finds_content(workspace):
    result = SearchTextTool().run(workspace, "GUITAR")

    assert result.success
    assert "Found 'GUITAR' in 1 files" in result.summary
    assert any("notes 2026.txt" in line for line in result.details)


def test_search_reports_no_hits(workspace):
    result = SearchTextTool().run(workspace, "violin")

    assert result.success
    assert "No files contain" in result.summary


def test_search_skips_binary_suffixes(workspace, tmp_path):
    (tmp_path / "fake.png").write_text("guitar", encoding="utf-8")

    result = SearchTextTool().run(workspace, "guitar")

    assert "in 1 files" in result.summary  # only the .txt


def test_search_stays_in_sandbox(workspace):
    result = SearchTextTool().run(workspace, "x --folder ../..")

    assert not result.success


# -- router phrases ---------------------------------------------------------


@pytest.fixture
def router():
    return NaturalToolRouter()


def test_router_find_all_my_pdfs(router):
    request = router.parse("find all my pdfs")

    assert request["tool"] == "find_files"
    assert request["argument"] == "*.pdf"


def test_router_find_extension_files(router):
    request = router.parse("find all my .docx files")

    assert request["tool"] == "find_files"
    assert request["argument"] == "*.docx"


def test_router_find_named(router):
    request = router.parse("find files named invoice*")

    assert request["tool"] == "find_files"
    assert request["argument"] == "invoice*"


def test_router_find_name_fragment(router):
    request = router.parse("find all invoice files")

    assert request["tool"] == "find_files"
    assert request["argument"] == "invoice"


def test_router_where_are_my_docs(router):
    request = router.parse("where are my pdf files?")

    assert request["tool"] == "find_files"
    assert request["argument"] == "*.pdf"


def test_router_search_my_files(router):
    request = router.parse("search my files for guitar chords")

    assert request["tool"] == "search_text"
    assert request["argument"] == "guitar chords"


def test_router_conversational_find_stays_chat(router):
    assert router.parse("where are my keys?") is None
    assert router.parse("I can't find my motivation") is None
