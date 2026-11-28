"""Tests for the TruthGate MCP server tools."""

import json
from datetime import datetime, timezone
from pathlib import Path

from truthgate.core.models import AtomicClaim, EvidenceQuote, SourceDocument, VerificationReport
from truthgate.server import mcp_server


class FakePipeline:
    """Mock TruthGatePipeline for testing MCP tool handlers."""

    def search_fresh(self, **kwargs):  # type: ignore[no-untyped-def]
        doc = SourceDocument(
            id="web_1",
            title="Fresh Source",
            url="https://example.com/news",
            content="Verified fresh content.",
            published_at=datetime(2026, 11, 25, tzinfo=timezone.utc),
            root_domain="example.com",
            source_type="web",
        )
        return [doc], []

    def verify_text(self, **kwargs):  # type: ignore[no-untyped-def]
        claim = AtomicClaim(
            id="C1",
            text="Python 3.14 is installed.",
            status="VERIFIED",
            independent_domains=["alpha.com", "beta.org"],
            evidence=[
                EvidenceQuote(
                    source_id="s1",
                    source_title="Alpha",
                    source_url="https://alpha.com/py",
                    root_domain="alpha.com",
                    published_at=datetime(2026, 11, 20, tzinfo=timezone.utc),
                    quote="Python 3.14 is installed.",
                    stance="SUPPORTS",
                ),
                EvidenceQuote(
                    source_id="s2",
                    source_title="Beta",
                    source_url="https://beta.org/py",
                    root_domain="beta.org",
                    published_at=datetime(2026, 11, 21, tzinfo=timezone.utc),
                    quote="Python 3.14 is installed.",
                    stance="SUPPORTS",
                ),
            ],
        )
        return VerificationReport(
            query_or_input=kwargs["text"],
            max_age_days=kwargs.get("max_age_days", 90),
            min_independent_sources=2,
            claims=[claim],
            synthesized_answer="### Doğrulanmış Yanıt\n- Python 3.14 is installed. [Kaynak 1 - 2026-11-20][Kaynak 2 - 2026-11-21]",
        )

    def ingest_docs(self, **kwargs):  # type: ignore[no-untyped-def]
        doc = SourceDocument(
            id="local_1",
            title="spec.md",
            url="local:///docs/spec.md",
            content="Fresh local spec.",
            published_at=datetime(2026, 11, 26, tzinfo=timezone.utc),
            root_domain="local",
            source_type="local",
        )
        return [doc], []


def test_mcp_tools_registered() -> None:
    tool_names = {tool.name for tool in mcp_server.mcp._tool_manager.list_tools()}
    assert {
        "truthgate_search_fresh",
        "truthgate_verify_answer",
        "truthgate_ingest_docs",
    }.issubset(tool_names)


def test_mcp_tool_execution(monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(mcp_server, "get_pipeline", lambda: FakePipeline())

    search_out = json.loads(mcp_server.truthgate_search_fresh(query="test", max_age_days=30))
    assert search_out["fresh_count"] == 1
    assert search_out["fresh_sources"][0]["root_domain"] == "example.com"

    verify_out = json.loads(mcp_server.truthgate_verify_answer(answer_text="Python 3.14 is installed."))
    assert verify_out["claims"][0]["status"] == "VERIFIED"
    assert "[Kaynak 1 - 2026-11-20]" in verify_out["synthesized_answer"]

    ingest_out = json.loads(mcp_server.truthgate_ingest_docs(directory=str(tmp_path)))
    assert ingest_out["indexed_count"] == 1
    assert ingest_out["indexed_docs"][0]["title"] == "spec.md"
