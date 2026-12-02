"""Live web search helper prioritizing official Indian government (.gov.in / .nic.in) portals."""

from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote, urlparse
import requests


@dataclass
class SearchResult:
    """Single web search hit."""

    title: str
    url: str
    snippet: str


class _DDGHtmlParser(HTMLParser):
    """Minimal stdlib parser for DuckDuckGo HTML search results."""

    def __init__(self) -> None:
        super().__init__()
        self.results: list[SearchResult] = []
        self._in_title = False
        self._in_snippet = False
        self._cur_title: list[str] = []
        self._cur_snippet: list[str] = []
        self._cur_url: str = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        cls = attr_map.get("class", "") or ""
        if tag == "a" and "result__a" in cls:
            self._in_title = True
            self._cur_title = []
            self._cur_url = self._decode_ddg_url(attr_map.get("href", "") or "")
        elif tag in ("a", "div", "span") and "result__snippet" in cls:
            self._in_snippet = True
            self._cur_snippet = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._in_title:
            self._in_title = False
        elif self._in_snippet and tag in ("a", "div", "span"):
            self._in_snippet = False
            title = " ".join("".join(self._cur_title).split())
            snippet = " ".join("".join(self._cur_snippet).split())
            if title and self._cur_url:
                self.results.append(SearchResult(title=title, url=self._cur_url, snippet=snippet))
            self._cur_title = []
            self._cur_snippet = []
            self._cur_url = ""

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._cur_title.append(data)
        elif self._in_snippet:
            self._cur_snippet.append(data)

    @staticmethod
    def _decode_ddg_url(raw_href: str) -> str:
        if "uddg=" in raw_href:
            parsed = urlparse(raw_href)
            uddg = parse_qs(parsed.query).get("uddg")
            if uddg:
                return unquote(uddg[0])
        if raw_href.startswith("//"):
            return "https:" + raw_href
        return raw_href


def _ddg_html_search(query: str, max_results: int = 5, timeout_seconds: int = 8) -> list[SearchResult]:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    }
    resp = requests.post(
        "https://html.duckduckgo.com/html/",
        data={"q": query, "kl": "in-en"},
        headers=headers,
        timeout=timeout_seconds,
    )
    resp.raise_for_status()
    parser = _DDGHtmlParser()
    parser.feed(resp.text)
    parser.close()
    return parser.results[:max_results]


def search_indian_gov_web(query: str, max_results: int = 5) -> list[SearchResult]:
    """Search live web results prioritizing official Indian .gov.in / .nic.in portals."""
    clean_q = query.strip()
    if not clean_q:
        return []

    gov_query = f"{clean_q} India required documents site:gov.in OR site:nic.in"
    results: list[SearchResult] = []
    seen_urls: set[str] = set()

    for candidate_q in (gov_query, f"{clean_q} India official documents apply"):
        try:
            hits = _ddg_html_search(candidate_q, max_results=max_results)
        except requests.RequestException:
            hits = []

        for hit in hits:
            if hit.url in seen_urls:
                continue
            seen_urls.add(hit.url)
            results.append(hit)
            if len(results) >= max_results:
                return results

        if len(results) >= 3:
            break

    return results


def format_web_results(results: list[SearchResult]) -> str:
    """Format search results cleanly for LLM grounding."""
    if not results:
        return "No live web results were retrieved."
    lines: list[str] = []
    for idx, res in enumerate(results, 1):
        lines.append(f"{idx}. {res.title}\n   URL: {res.url}\n   Snippet: {res.snippet}")
    return "\n".join(lines)
