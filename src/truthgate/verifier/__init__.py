"""Dual verification engine: LLM client, claim extraction, evidence/critic verification, and citation auditing."""

from truthgate.verifier.citation_auditor import CitationAuditor
from truthgate.verifier.claim_extractor import ClaimExtractor
from truthgate.verifier.dual_verifier import DualVerifier
from truthgate.verifier.llm_client import LLMClient

__all__ = [
    "CitationAuditor",
    "ClaimExtractor",
    "DualVerifier",
    "LLMClient",
]
