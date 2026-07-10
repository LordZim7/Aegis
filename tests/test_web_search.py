import pytest

from aegis.tools.base import ToolContext
from aegis.tools.builtin.web import WebSearchTool
from aegis.tools.router import NaturalToolRouter

SAMPLE_DDG_HTML = """
<div class="result">
  <a rel="nofollow" class="result__a"
     href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fpizza&rut=x">
     Best <b>Pizza</b> in London
  </a>
  <a class="result__snippet">A guide to the <b>best pizza</b> spots.</a>
</div>
<div class="result">
  <a rel="nofollow" class="result__a"
     href="//duckduckgo.com/l/?uddg=https%3A%2F%2Ffoo.org%2Fslice">
     Slice Heaven
  </a>
  <a class="result__snippet">Neapolitan pizza reviews.</a>
</div>
"""


@pytest.fixture
def context(tmp_path):
    return ToolContext(tmp_path)


def make_tool(html=SAMPLE_DDG_HTML):
    tool = WebSearchTool()
    tool._http_get = lambda url, headers=None: html
    return tool


def test_empty_query_fails(context):
    result = make_tool().run(context, "")

    assert not result.success
    assert "search for" in result.summary.lower()


def test_parses_duckduckgo_results(context):
    result = make_tool().run(context, "best pizza in London")

    assert result.success
    assert "2 web results" in result.summary
    joined = "\n".join(result.details)
    assert "Best Pizza in London" in joined  # tags stripped
    assert "https://example.com/pizza" in joined  # uddg decoded
    assert "best pizza spots" in joined.lower()


def test_no_results_is_graceful(context):
    result = make_tool(html="<html>nothing here</html>").run(
        context, "asdfqwer"
    )

    assert result.success
    assert "No web results" in result.summary


def test_network_failure_is_graceful(context):
    tool = WebSearchTool()

    def boom(url, headers=None):
        raise OSError("no network")

    tool._http_get = boom

    result = tool.run(context, "anything")

    assert not result.success
    assert "failed" in result.summary.lower()


def test_respects_max_results(context):
    tool = make_tool()
    tool.max_results = 1

    result = tool.run(context, "pizza")

    assert "1 web results" in result.summary


def test_decode_href_plain_url():
    tool = WebSearchTool()

    assert (
        tool._decode_href("https://plain.example.com/x")
        == "https://plain.example.com/x"
    )


# -- router routing -----------------------------------------------------


@pytest.fixture
def router():
    return NaturalToolRouter()


@pytest.mark.parametrize(
    "message,expected",
    [
        ("search the web for python news", "python news"),
        ("search the internet for pizza recipes", "pizza recipes"),
        ("google the weather in Tokyo", "the weather in Tokyo"),
        ("look up quantum computing online", "quantum computing"),
        ("what's the latest on the election?", "the election"),
        ("latest news about AI regulation", "AI regulation"),
    ],
)
def test_router_routes_web_search(router, message, expected):
    request = router.parse(message)

    assert request is not None
    assert request["tool"] == "web_search"
    assert request["argument"] == expected


def test_router_does_not_confuse_memory_search(router):
    # 'search memory for' must still be the in-memory plan, not the web.
    plan = router.parse("search memory for learning")

    assert getattr(plan, "is_plan", False)
    assert plan.steps[0]["tool"] == "memory_search"


def test_router_plain_chat_still_none(router):
    assert router.parse("how are you today?") is None
