"""Live web retriever using DuckDuckGo (ddgs) or Tavily with HTML publication-date parsing."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

import httpx
from bs4 import BeautifulSoup
from dateutil import parser as date_parser

from truthgate.config import TruthGateConfig
from truthgate.core.freshness_gate import extract_root_domain, filter_fresh_documents, normalize_to_utc
from truthgate.core.models import RejectedSource, SourceDocument

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

_META_DATE_KEYS = (
    "article:published_time",
    "og:article:published_time",
    "datepublished",
    "pubdate",
    "publishdate",
    "publish-date",
    "dc.date.issued",
    "dc.date",
    "sailthru.date",
    "article:modified_time",
    "og:updated_time",
    "date",
)


def _parse_date_safe(value: str | None) -> datetime | None:
    """Parse an arbitrary date string into a UTC-aware datetime, or return None."""
    if not value or not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    try:
        dt = date_parser.parse(cleaned, fuzzy=False)
        return normalize_to_utc(dt)
    except (ValueError, OverflowError, TypeError):
        return None


def _find_date_in_jsonld(obj: Any) -> datetime | None:
    """Recursively search JSON-LD structures for datePublished or dateModified."""
    if isinstance(obj, list):
        for item in obj:
            found = _find_date_in_jsonld(item)
            if found is not None:
                return found
        return None

    if isinstance(obj, dict):
        for key in ("datePublished", "dateCreated", "dateModified"):
            val = obj.get(key)
            if isinstance(val, str):
                parsed = _parse_date_safe(val)
                if parsed is not None:
                    return parsed
        if "@graph" in obj:
            found = _find_date_in_jsonld(obj["@graph"])
            if found is not None:
                return found
        for val in obj.values():
            if isinstance(val, (dict, list)):
                found = _find_date_in_jsonld(val)
                if found is not None:
                    return found
    return None


def extract_published_date(html: str) -> datetime | None:
    """Extract publication date from HTML via JSON-LD, OpenGraph/meta tags, or <time> tags."""
    if not html:
        return None

    soup = BeautifulSoup(html, "html.parser")

    # 1. JSON-LD <script type="application/ld+json">
    for script in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)}):
        raw_json = script.string or script.get_text()
        if not raw_json:
            continue
        try:
            data = json.loads(raw_json)
            found = _find_date_in_jsonld(data)
            if found is not None:
                return found
        except (json.JSONDecodeError, TypeError):
            continue

    # 2. OpenGraph and standard meta tags
    meta_map: dict[str, str] = {}
    for meta in soup.find_all("meta"):
        key = (meta.get("property") or meta.get("name") or meta.get("itemprop") or "").strip().lower()
        content = (meta.get("content") or "").strip()
        if key and content and key not in meta_map:
            meta_map[key] = content

    for key in _META_DATE_KEYS:
        if key in meta_map:
            parsed = _parse_date_safe(meta_map[key])
            if parsed is not None:
                return parsed

    # 3. <time datetime="...">
    for time_tag in soup.find_all("time"):
        dt_attr = time_tag.get("datetime")
        parsed = _parse_date_safe(dt_attr)
        if parsed is not None:
            return parsed

    return None


def extract_clean_text(html: str, max_chars: int = 12000) -> tuple[str, str]:
    """Extract (title, clean_body_text) from HTML."""
    soup = BeautifulSoup(html, "html.parser")
    title = ""
    if soup.title and soup.title.string:
        title = soup.title.string.strip()

    for tag in soup(["script", "style", "noscript", "nav", "footer", "header", "aside"]):
        tag.decompose()

    text = soup.get_text(separator="\n")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    cleaned = "\n".join(lines)
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars]
    return title, cleaned


class WebRetriever:
    """Retrieves live web pages via DuckDuckGo or Tavily and enforces freshness."""

    def __init__(self, config: TruthGateConfig | None = None) -> None:
        self.config = config or TruthGateConfig.from_env()

    def _search_urls(self, query: str, max_results: int) -> list[dict[str, str]]:
        """Search web URLs using Tavily (if key set) or DuckDuckGo (ddgs)."""
        if self.config.tavily_api_key:
            try:
                return self._search_tavily(query, max_results)
            except Exception:
                # Fall back to DuckDuckGo if Tavily fails
                pass
        return self._search_ddg(query, max_results)

    def _search_tavily(self, query: str, max_results: int) -> list[dict[str, str]]:
        with httpx.Client(timeout=self.config.http_timeout) as client:
            resp = client.post(
                "https://api.tavily.com/search",
                json={
                    "api_key": self.config.tavily_api_key,
                    "query": query,
                    "max_results": max_results,
                    "search_depth": "basic",
                },
            )
            resp.raise_for_status()
            data = resp.json()
        results: list[dict[str, str]] = []
        for item in data.get("results", []):
            url = item.get("url")
            if url:
                results.append(
                    {
                        "url": url,
                        "title": item.get("title") or url,
                        "snippet": item.get("content") or "",
                        "published_date": item.get("published_date") or "",
                    }
                )
        return results

    def _search_ddg(self, query: str, max_results: int) -> list[dict[str, str]]:
        from ddgs import DDGS

        results: list[dict[str, str]] = []
        with DDGS() as ddgs:
            for item in ddgs.text(query, max_results=max_results):
                url = item.get("href") or item.get("url")
                if url:
                    results.append(
                        {
                            "url": url,
                            "title": item.get("title") or url,
                            "snippet": item.get("body") or "",
                            "published_date": "",
                        }
                    )
        return results

    def _fetch_document(self, client: httpx.Client, item: dict[str, str]) -> SourceDocument | None:
        url = item["url"]
        try:
            resp = client.get(url, headers={"User-Agent": _USER_AGENT}, follow_redirects=True)
            if resp.status_code >= 400:
                return None
            html = resp.text
        except Exception:
            return None

        parsed_title, clean_text = extract_clean_text(html)
        published_at = extract_published_date(html)
        if published_at is None and item.get("published_date"):
            published_at = _parse_date_safe(item["published_date"])

        content = clean_text or item.get("snippet", "")
        if not content.strip():
            return None

        doc_id = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
        return SourceDocument(
            id=f"web_{doc_id}",
            title=parsed_title or item.get("title") or url,
            url=str(resp.url),
            content=content,
            published_at=published_at,
            root_domain=extract_root_domain(str(resp.url)),
            source_type="web",
            metadata={"snippet": item.get("snippet", "")},
        )

    def search(
        self,
        query: str,
        max_age_days: int | None = None,
        max_results: int | None = None,
        allow_undated: bool = False,
        now: datetime | None = None,
    ) -> tuple[list[SourceDocument], list[RejectedSource]]:
        """Search the web and return only documents passing the freshness gate."""
        age_limit = max_age_days if max_age_days is not None else self.config.default_max_age_days
        limit = max_results if max_results is not None else self.config.max_search_results

        raw_items = self._search_urls(query, limit)
        fetched_docs: list[SourceDocument] = []
        rejected_fetch: list[RejectedSource] = []

        with httpx.Client(timeout=self.config.http_timeout) as client:
            for item in raw_items:
                doc = self._fetch_document(client, item)
                if doc is None:
                    rejected_fetch.append(
                        RejectedSource(
                            title=item.get("title") or item["url"],
                            url=item["url"],
                            reason="fetch_failed: unreachable or empty content",
                        )
                    )
                else:
                    fetched_docs.append(doc)

        fresh_docs, rejected_freshness = filter_fresh_documents(
            fetched_docs,
            max_age_days=age_limit,
            allow_undated=allow_undated,
            now=now or datetime.now(timezone.utc),
        )
        return fresh_docs, rejected_fetch + rejected_freshness
