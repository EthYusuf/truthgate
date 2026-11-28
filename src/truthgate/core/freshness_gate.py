"""Freshness gate and root-domain deduplication to block stale or fake multi-source data."""

from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import urlparse

from truthgate.core.models import RejectedSource, SourceDocument

# Common two-level public suffixes so subdomains like news.bbc.co.uk -> bbc.co.uk
_MULTI_PART_TLDS = frozenset(
    {
        "co.uk",
        "org.uk",
        "gov.uk",
        "ac.uk",
        "net.uk",
        "com.tr",
        "org.tr",
        "edu.tr",
        "gov.tr",
        "net.tr",
        "com.au",
        "org.au",
        "net.au",
        "edu.au",
        "co.jp",
        "ne.jp",
        "or.jp",
        "com.br",
        "co.in",
        "co.kr",
        "com.cn",
        "co.nz",
        "co.za",
    }
)


def normalize_to_utc(dt: datetime) -> datetime:
    """Ensure a datetime is timezone-aware in UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def extract_root_domain(url: str) -> str:
    """Extract the registrable root domain from a URL or local path.

    Examples:
        https://news.example.com/article -> example.com
        https://www.example.com/page    -> example.com
        https://news.bbc.co.uk/world    -> bbc.co.uk
        local:///docs/spec.md           -> local
    """
    raw = (url or "").strip()
    if not raw:
        return ""

    if raw.startswith("local://") or raw.startswith("file://"):
        return "local"

    # Handle bare Windows/POSIX paths passed without scheme
    if "://" not in raw and (raw.startswith("/") or (len(raw) > 2 and raw[1] == ":")):
        return "local"

    candidate = raw if "://" in raw else f"https://{raw}"
    parsed = urlparse(candidate)
    host = (parsed.hostname or "").lower().strip(".")
    if not host:
        return "local"

    parts = [p for p in host.split(".") if p]
    if len(parts) <= 2:
        return host

    last_two = ".".join(parts[-2:])
    if last_two in _MULTI_PART_TLDS and len(parts) >= 3:
        return ".".join(parts[-3:])

    return last_two


def filter_fresh_documents(
    docs: list[SourceDocument],
    max_age_days: int,
    allow_undated: bool = False,
    now: datetime | None = None,
) -> tuple[list[SourceDocument], list[RejectedSource]]:
    """Filter documents by publication freshness.

    Rejects documents without a publication date (unless allow_undated=True)
    and documents older than `max_age_days`.
    """
    ref_now = normalize_to_utc(now or datetime.now(timezone.utc))
    fresh: list[SourceDocument] = []
    rejected: list[RejectedSource] = []

    for doc in docs:
        if doc.published_at is None:
            if not allow_undated:
                rejected.append(
                    RejectedSource(
                        title=doc.title,
                        url=doc.url,
                        reason="undated: missing publication timestamp",
                        published_at=None,
                    )
                )
                continue
        else:
            pub_utc = normalize_to_utc(doc.published_at)
            age_seconds = (ref_now - pub_utc).total_seconds()
            age_days = age_seconds / 86400.0
            if age_days > max_age_days:
                rejected.append(
                    RejectedSource(
                        title=doc.title,
                        url=doc.url,
                        reason=f"too_old: {int(age_days)} days old (max {max_age_days} days)",
                        published_at=pub_utc,
                    )
                )
                continue

        root_domain = doc.root_domain or extract_root_domain(doc.url)
        fresh.append(doc.model_copy(update={"root_domain": root_domain}))

    return fresh, rejected
