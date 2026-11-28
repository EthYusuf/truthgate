"""Pydantic data models for TruthGate verification pipeline."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from pydantic import BaseModel, Field

ClaimStatus = Literal["VERIFIED", "CONFLICTING", "UNVERIFIED"]
SourceType = Literal["web", "local"]


class SourceDocument(BaseModel):
    """Represents a retrieved web or local document with freshness metadata."""

    id: str
    title: str
    url: str
    content: str
    published_at: datetime | None = None
    root_domain: str = ""
    source_type: SourceType = "web"
    metadata: dict[str, Any] = Field(default_factory=dict)


class EvidenceQuote(BaseModel):
    """Verbatim quote extracted from a fresh source document."""

    source_id: str
    source_title: str
    source_url: str
    root_domain: str
    published_at: datetime | None = None
    quote: str
    stance: Literal["SUPPORTS", "REFUTES", "NEUTRAL"] = "SUPPORTS"
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class AtomicClaim(BaseModel):
    """A single verifiable factual claim and its verification outcome."""

    id: str
    text: str
    status: ClaimStatus = "UNVERIFIED"
    evidence: list[EvidenceQuote] = Field(default_factory=list)
    independent_domains: list[str] = Field(default_factory=list)
    critic_notes: str = ""


class RejectedSource(BaseModel):
    """A source document rejected by the freshness gate or citation auditor."""

    title: str
    url: str
    reason: str
    published_at: datetime | None = None


class VerificationReport(BaseModel):
    """Complete output of the TruthGate verification and synthesis pipeline."""

    query_or_input: str
    max_age_days: int
    min_independent_sources: int
    claims: list[AtomicClaim] = Field(default_factory=list)
    fresh_sources: list[SourceDocument] = Field(default_factory=list)
    rejected_sources: list[RejectedSource] = Field(default_factory=list)
    broken_urls: list[str] = Field(default_factory=list)
    synthesized_answer: str = ""
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
