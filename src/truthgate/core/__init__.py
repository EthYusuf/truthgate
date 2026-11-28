"""Core data models and freshness gate for TruthGate."""

from truthgate.core.freshness_gate import (
    extract_root_domain,
    filter_fresh_documents,
    normalize_to_utc,
)
from truthgate.core.models import (
    AtomicClaim,
    ClaimStatus,
    EvidenceQuote,
    RejectedSource,
    SourceDocument,
    VerificationReport,
)

__all__ = [
    "AtomicClaim",
    "ClaimStatus",
    "EvidenceQuote",
    "RejectedSource",
    "SourceDocument",
    "VerificationReport",
    "extract_root_domain",
    "filter_fresh_documents",
    "normalize_to_utc",
]
