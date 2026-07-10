"""Web search — lets Aegis look things up on the internet conversationally.

Read-only. Two backends, chosen automatically:
- Brave Search API when the BRAVE_API_KEY environment variable is set
  (reliable JSON, needs a free key from https://brave.com/search/api).
- DuckDuckGo HTML otherwise (no key, best-effort scraping).

The tool returns titles, URLs, and snippets. The provider then answers
conversationally from them (the reply prompt already weaves tool results
in), so Aegis can cite what it found instead of guessing.

Network failures never crash: they come back as a failed ToolResult with
a helpful message.
"""

import html
import json
import os
import re
import urllib.parse
import urllib.request

from aegis.tools.base import Tool, ToolParam, ToolResult
from aegis.tools.registry import register_tool

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
)

_TAG_RE = re.compile(r"<[^>]+>")
_DDG_RESULT_RE = re.compile(
    r'<a rel="nofollow" class="result__a"[^>]*href="([^"]+)"[^>]*>'
    r"(.*?)</a>",
    re.S,
)
_DDG_SNIPPET_RE = re.compile(
    r'<a class="result__snippet"[^>]*>(.*?)</a>', re.S
)


@register_tool
class WebSearchTool(Tool):

    name = "web_search"
    description = (
        "Search the web for current information, news, prices, or facts "
        "that need up-to-date knowledge from the internet."
    )
    capabilities = ("read", "network")
    returns = "Web results: titles, URLs, and snippets."
    inputs = (
        ToolParam(
            "query",
            required=True,
            description="What to search the web for.",
            aliases=("q", "search"),
        ),
    )

    max_results = 5
    timeout_seconds = 10

    def run(self, context, argument):
        query = (argument or "").strip()

        if not query:
            return ToolResult(
                self.name,
                False,
                "Give me something to search for.",
            )

        try:
            if os.getenv("BRAVE_API_KEY"):
                results = self._search_brave(query)
            else:
                results = self._search_duckduckgo(query)
        except Exception as error:  # noqa: BLE001
            return ToolResult(
                self.name,
                False,
                f"Web search failed: {error}",
                details=[
                    "Check your internet connection and try again.",
                ],
            )

        if not results:
            return ToolResult(
                self.name,
                True,
                f"No web results found for '{query}'.",
            )

        details = []
        for index, item in enumerate(results, start=1):
            details.append(f"{index}. {item['title']}")
            details.append(f"   {item['url']}")
            if item["snippet"]:
                details.append(f"   {item['snippet']}")

        return ToolResult(
            self.name,
            True,
            f"Found {len(results)} web results for '{query}'.",
            details=details,
        )

    # -- backends --------------------------------------------------------

    def _search_brave(self, query):
        url = (
            "https://api.search.brave.com/res/v1/web/search?"
            + urllib.parse.urlencode(
                {"q": query, "count": self.max_results}
            )
        )
        raw = self._http_get(
            url,
            headers={
                "Accept": "application/json",
                "X-Subscription-Token": os.getenv("BRAVE_API_KEY"),
            },
        )
        data = json.loads(raw)
        results = []

        for item in data.get("web", {}).get("results", []):
            results.append(
                {
                    "title": self._clean(item.get("title", "")),
                    "url": item.get("url", ""),
                    "snippet": self._clean(
                        item.get("description", "")
                    ),
                }
            )

        return results[: self.max_results]

    def _search_duckduckgo(self, query):
        url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode(
            {"q": query}
        )
        raw = self._http_get(url, headers={"User-Agent": USER_AGENT})

        titles = _DDG_RESULT_RE.findall(raw)
        snippets = _DDG_SNIPPET_RE.findall(raw)
        results = []

        for index, (href, title) in enumerate(titles):
            if self._is_ad(href):
                continue

            snippet = snippets[index] if index < len(snippets) else ""
            results.append(
                {
                    "title": self._clean(title),
                    "url": self._decode_href(href),
                    "snippet": self._clean(snippet),
                }
            )

            if len(results) >= self.max_results:
                break

        return results

    def _is_ad(self, href):
        return (
            "y.js" in href
            or "ad_provider" in href
            or "ad_domain" in href
        )

    # -- helpers ---------------------------------------------------------

    def _http_get(self, url, headers=None):
        request = urllib.request.Request(
            url, headers=headers or {}, method="GET"
        )

        with urllib.request.urlopen(
            request, timeout=self.timeout_seconds
        ) as response:
            return response.read().decode("utf-8", errors="replace")

    def _decode_href(self, href):
        if href.startswith("//"):
            href = "https:" + href

        query = urllib.parse.urlparse(href).query
        params = urllib.parse.parse_qs(query)

        if "uddg" in params:
            return params["uddg"][0]

        return href

    def _clean(self, text):
        return html.unescape(_TAG_RE.sub("", text)).strip()
