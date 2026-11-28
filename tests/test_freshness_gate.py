"""Tests for freshness gate, root-domain deduplication, and HTML date extraction."""

from datetime import datetime, timedelta, timezone

from truthgate.core.freshness_gate import extract_root_domain, filter_fresh_documents
from truthgate.core.models import SourceDocument
from truthgate.retrievers.web_retriever import extract_published_date


def test_extract_root_domain_deduplicates_subdomains() -> None:
    assert extract_root_domain("https://news.example.com/tech/1") == "example.com"
    assert extract_root_domain("https://www.example.com/about") == "example.com"
    assert extract_root_domain("https://api.v2.example.com") == "example.com"
    assert extract_root_domain("https://news.bbc.co.uk/world") == "bbc.co.uk"
    assert extract_root_domain("https://www.bbc.co.uk/news") == "bbc.co.uk"
    assert extract_root_domain("local:///tmp/notes.md") == "local"


def test_filter_fresh_documents_rejects_old_and_undated() -> None:
    now = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
    docs = [
        SourceDocument(
            id="fresh1",
            title="Fresh Article",
            url="https://news.alpha.com/post",
            content="Fresh content",
            published_at=now - timedelta(days=10),
        ),
        SourceDocument(
            id="old1",
            title="Stale Article",
            url="https://beta.com/old",
            content="Old content",
            published_at=now - timedelta(days=120),
        ),
        SourceDocument(
            id="undated1",
            title="Undated Article",
            url="https://gamma.com/nodate",
            content="Undated content",
            published_at=None,
        ),
    ]

    fresh, rejected = filter_fresh_documents(docs, max_age_days=90, allow_undated=False, now=now)
    assert [d.id for d in fresh] == ["fresh1"]
    assert fresh[0].root_domain == "alpha.com"
    assert len(rejected) == 2
    reasons = {r.title: r.reason for r in rejected}
    assert "too_old" in reasons["Stale Article"]
    assert "undated" in reasons["Undated Article"]


def test_filter_fresh_documents_allows_undated_when_enabled() -> None:
    now = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
    docs = [
        SourceDocument(
            id="undated1",
            title="Undated",
            url="https://gamma.com/nodate",
            content="Content",
            published_at=None,
        )
    ]
    fresh, rejected = filter_fresh_documents(docs, max_age_days=30, allow_undated=True, now=now)
    assert len(fresh) == 1
    assert len(rejected) == 0


def test_extract_published_date_from_html_sources() -> None:
    jsonld_html = """
    <html><head>
    <script type="application/ld+json">
    {"@context": "https://schema.org", "@type": "NewsArticle", "datePublished": "2026-11-15T09:30:00Z"}
    </script>
    </head><body>Hello</body></html>
    """
    dt1 = extract_published_date(jsonld_html)
    assert dt1 is not None
    assert dt1.year == 2026 and dt1.month == 11 and dt1.day == 15

    og_html = """
    <html><head>
    <meta property="article:published_time" content="2026-10-20T14:00:00+00:00" />
    </head><body>Hello</body></html>
    """
    dt2 = extract_published_date(og_html)
    assert dt2 is not None
    assert dt2.year == 2026 and dt2.month == 10 and dt2.day == 20

    time_html = """
    <html><body><time datetime="2026-11-01">Nov 1, 2026</time></body></html>
    """
    dt3 = extract_published_date(time_html)
    assert dt3 is not None
    assert dt3.year == 2026 and dt3.month == 11 and dt3.day == 1
