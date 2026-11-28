"""Standard stdio MCP server exposing TruthGate freshness & verification tools."""

from __future__ import annotations

import json
from typing import Any

from mcp.server.fastmcp import FastMCP

from truthgate.config import TruthGateConfig
from truthgate.pipeline import TruthGatePipeline

mcp = FastMCP("TruthGate")

_pipeline: TruthGatePipeline | None = None


def get_pipeline() -> TruthGatePipeline:
    """Return a lazily initialized TruthGatePipeline instance."""
    global _pipeline
    if _pipeline is None:
        _pipeline = TruthGatePipeline(TruthGateConfig.from_env())
    return _pipeline


@mcp.tool()
def truthgate_search_fresh(
    query: str,
    max_age_days: int = 90,
    include_web: bool = True,
    include_local: bool = True,
    max_results: int = 8,
) -> str:
    """Search ONLY fresh web and local sources within max_age_days.

    Rejects undated or stale documents and reports why rejected sources were excluded.
    """
    pipeline = get_pipeline()
    fresh, rejected = pipeline.search_fresh(
        query=query,
        max_age_days=max_age_days,
        include_web=include_web,
        include_local=include_local,
        max_results=max_results,
    )
    payload: dict[str, Any] = {
        "query": query,
        "max_age_days": max_age_days,
        "fresh_count": len(fresh),
        "rejected_count": len(rejected),
        "fresh_sources": [
            {
                "id": d.id,
                "title": d.title,
                "url": d.url,
                "root_domain": d.root_domain,
                "published_at": d.published_at.isoformat() if d.published_at else None,
                "source_type": d.source_type,
                "excerpt": d.content[:1200],
            }
            for d in fresh
        ],
        "rejected_sources": [
            {
                "title": r.title,
                "url": r.url,
                "reason": r.reason,
                "published_at": r.published_at.isoformat() if r.published_at else None,
            }
            for r in rejected
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


@mcp.tool()
def truthgate_verify_answer(
    answer_text: str,
    search_query: str = "",
    max_age_days: int = 90,
    audit_citations: bool = True,
) -> str:
    """Verify an answer or draft text against 2+ independent fresh sources.

    Extracts atomic claims, matches verbatim quotes, runs an isolated critic audit,
    verifies HTTP 200 citations, and strips unverified/hallucinated claims.
    """
    pipeline = get_pipeline()
    report = pipeline.verify_text(
        text=answer_text,
        search_query=search_query or None,
        max_age_days=max_age_days,
        audit_citations=audit_citations,
    )
    return report.model_dump_json(indent=2)


@mcp.tool()
def truthgate_ingest_docs(
    directory: str,
    max_age_days: int = 90,
    allow_undated: bool = False,
) -> str:
    """Index local fresh .pdf, .md, and .txt documents into SQLite FTS5.

    Files older than max_age_days (or undated when allow_undated=False) are rejected
    and never indexed.
    """
    pipeline = get_pipeline()
    fresh, rejected = pipeline.ingest_docs(
        directory=directory,
        max_age_days=max_age_days,
        allow_undated=allow_undated,
    )
    payload = {
        "directory": directory,
        "max_age_days": max_age_days,
        "indexed_count": len(fresh),
        "rejected_count": len(rejected),
        "indexed_docs": [
            {
                "id": d.id,
                "title": d.title,
                "url": d.url,
                "published_at": d.published_at.isoformat() if d.published_at else None,
            }
            for d in fresh
        ],
        "rejected_docs": [
            {
                "title": r.title,
                "url": r.url,
                "reason": r.reason,
            }
            for r in rejected
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def main() -> None:
    """Run the TruthGate stdio MCP server."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
