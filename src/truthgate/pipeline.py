"""High-level orchestration pipeline shared by CLI and MCP server."""

from __future__ import annotations

from pathlib import Path

from truthgate.config import TruthGateConfig
from truthgate.core.models import RejectedSource, SourceDocument, VerificationReport
from truthgate.retrievers.local_rag_retriever import LocalRAGRetriever
from truthgate.retrievers.web_retriever import WebRetriever
from truthgate.synthesizer import Synthesizer
from truthgate.verifier.citation_auditor import CitationAuditor
from truthgate.verifier.claim_extractor import ClaimExtractor
from truthgate.verifier.dual_verifier import DualVerifier
from truthgate.verifier.llm_client import LLMClient


class TruthGatePipeline:
    """Coordinates fresh retrieval, dual verification, citation auditing, and synthesis."""

    def __init__(self, config: TruthGateConfig | None = None) -> None:
        self.config = config or TruthGateConfig.from_env()
        self.web_retriever = WebRetriever(self.config)
        self.local_retriever = LocalRAGRetriever(self.config.db_path)
        self.llm_client = LLMClient(config=self.config)
        self.claim_extractor = ClaimExtractor(self.llm_client)
        self.dual_verifier = DualVerifier(
            self.llm_client,
            min_independent_sources=self.config.min_independent_sources,
        )
        self.citation_auditor = CitationAuditor(
            timeout=self.config.http_timeout,
            min_independent_sources=self.config.min_independent_sources,
        )
        self.synthesizer = Synthesizer()

    def search_fresh(
        self,
        query: str,
        max_age_days: int | None = None,
        include_web: bool = True,
        include_local: bool = True,
        max_results: int | None = None,
    ) -> tuple[list[SourceDocument], list[RejectedSource]]:
        """Search fresh web and local sources within max_age_days."""
        age_limit = max_age_days if max_age_days is not None else self.config.default_max_age_days
        fresh: list[SourceDocument] = []
        rejected: list[RejectedSource] = []

        if include_local:
            local_fresh, local_rej = self.local_retriever.search(
                query=query,
                max_age_days=age_limit,
                limit=max_results or 5,
            )
            fresh.extend(local_fresh)
            rejected.extend(local_rej)

        if include_web:
            web_fresh, web_rej = self.web_retriever.search(
                query=query,
                max_age_days=age_limit,
                max_results=max_results or self.config.max_search_results,
            )
            fresh.extend(web_fresh)
            rejected.extend(web_rej)

        return fresh, rejected

    def ingest_docs(
        self,
        directory: str | Path,
        max_age_days: int | None = None,
        allow_undated: bool = False,
    ) -> tuple[list[SourceDocument], list[RejectedSource]]:
        """Ingest local .pdf/.md/.txt files into SQLite FTS5 if they pass the freshness gate."""
        age_limit = max_age_days if max_age_days is not None else self.config.default_max_age_days
        return self.local_retriever.ingest_directory(
            directory=directory,
            max_age_days=age_limit,
            allow_undated=allow_undated,
        )

    def verify_text(
        self,
        text: str,
        search_query: str | None = None,
        max_age_days: int | None = None,
        audit_citations: bool = True,
    ) -> VerificationReport:
        """Extract claims from text, retrieve fresh sources, verify, audit URLs, and synthesize."""
        age_limit = max_age_days if max_age_days is not None else self.config.default_max_age_days
        query = (search_query or text[:200]).strip()

        fresh_sources, rejected_sources = self.search_fresh(
            query=query,
            max_age_days=age_limit,
        )
        raw_claims = self.claim_extractor.extract(text)
        verified_claims = self.dual_verifier.verify_claims(raw_claims, fresh_sources)

        broken_urls: list[str] = []
        if audit_citations:
            verified_claims, broken_urls = self.citation_auditor.audit_claims(verified_claims)

        synthesized = self.synthesizer.synthesize(verified_claims)
        return VerificationReport(
            query_or_input=text,
            max_age_days=age_limit,
            min_independent_sources=self.config.min_independent_sources,
            claims=verified_claims,
            fresh_sources=fresh_sources,
            rejected_sources=rejected_sources,
            broken_urls=broken_urls,
            synthesized_answer=synthesized,
        )

    def ask(
        self,
        question: str,
        max_age_days: int | None = None,
        audit_citations: bool = True,
    ) -> VerificationReport:
        """Answer a user question using ONLY fresh retrieved sources and dual verification."""
        age_limit = max_age_days if max_age_days is not None else self.config.default_max_age_days
        fresh_sources, rejected_sources = self.search_fresh(
            query=question,
            max_age_days=age_limit,
        )

        if not fresh_sources:
            report = VerificationReport(
                query_or_input=question,
                max_age_days=age_limit,
                min_independent_sources=self.config.min_independent_sources,
                fresh_sources=[],
                rejected_sources=rejected_sources,
                synthesized_answer=(
                    "### Doğrulanmış Yanıt\n"
                    f"Son {age_limit} gün içinde yayınlanmış güncel ve doğrulanabilir kaynak bulunamadı."
                ),
            )
            return report

        # Generate a candidate draft strictly grounded in retrieved fresh sources
        sources_context = "\n\n".join(
            f"[{s.id} | {s.title} | {s.published_at.date().isoformat() if s.published_at else 'unknown'}]\n"
            f"{s.content[:2500]}"
            for s in fresh_sources
        )
        draft = self.llm_client.complete(
            system_prompt=(
                "Answer the user's question concisely using ONLY the provided fresh sources. "
                "Do not use prior training memory. State only factual sentences."
            ),
            user_prompt=f"Question: {question}\n\nFresh Sources:\n{sources_context}",
        )

        raw_claims = self.claim_extractor.extract(draft)
        verified_claims = self.dual_verifier.verify_claims(raw_claims, fresh_sources)

        broken_urls: list[str] = []
        if audit_citations:
            verified_claims, broken_urls = self.citation_auditor.audit_claims(verified_claims)

        synthesized = self.synthesizer.synthesize(verified_claims)
        return VerificationReport(
            query_or_input=question,
            max_age_days=age_limit,
            min_independent_sources=self.config.min_independent_sources,
            claims=verified_claims,
            fresh_sources=fresh_sources,
            rejected_sources=rejected_sources,
            broken_urls=broken_urls,
            synthesized_answer=synthesized,
        )
