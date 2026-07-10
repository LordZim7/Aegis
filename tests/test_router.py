import pytest

from aegis.tools.router import NaturalToolRouter


@pytest.fixture
def router():
    return NaturalToolRouter()


def test_list_files_in_project(router):
    request = router.parse("list files in the project folder")

    assert request["tool"] == "list_files"
    assert request["argument"] == "."


def test_list_python_files(router):
    request = router.parse("show me the python files in src")

    assert request["tool"] == "list_files"
    assert ".py" in request["argument"]


def test_read_file(router):
    request = router.parse("read config/config.json")

    assert request["tool"] == "read_file"
    assert request["argument"] == "config/config.json"


def test_read_first_lines(router):
    request = router.parse("show me the first 10 lines of main.py")

    assert request["tool"] == "read_file"
    assert "--lines 10" in request["argument"]


def test_run_tests(router):
    request = router.parse("please run the tests")

    assert request["tool"] == "run_tests"


def test_project_health_plan(router):
    plan = router.parse("check the project health")

    assert plan.is_plan
    assert [step["tool"] for step in plan.steps] == [
        "project_status",
        "run_tests",
    ]


def test_project_summary_plan(router):
    plan = router.parse("summarize the project for me")

    assert plan.is_plan
    assert plan.steps[0]["tool"] == "project_summary"


def test_memory_search_plan(router):
    plan = router.parse("search memory for woodworking")

    assert plan.is_plan
    assert plan.steps[0]["tool"] == "memory_search"
    assert plan.steps[0]["argument"] == "woodworking"


def test_create_file_without_permission(router):
    request = router.parse('create file "notes.txt" with "hello"')

    assert request["tool"] == "write_file"
    assert request["allow_write"] is False


def test_create_file_with_permission(router):
    request = router.parse(
        'create file "notes.txt" with "hello" --allow-write'
    )

    assert request["tool"] == "write_file"
    assert request["allow_write"] is True
    assert "--allow-write" not in request["argument"]


def test_replace_text(router):
    request = router.parse(
        "replace old line with new line in notes.txt allow write"
    )

    assert request["tool"] == "replace_text"
    assert request["allow_write"] is True


def test_plain_chat_returns_none(router):
    assert router.parse("how are you feeling today?") is None
    assert router.parse("i had a great day at work") is None
