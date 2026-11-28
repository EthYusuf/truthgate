"""Tests for DualVerifier (Pass 1 evidence + Pass 2 critic) and Synthesizer."""

from datetime import datetime, timezone
from typing import Any

from truthgate.core.models import SourceDocument
from truthgate.synthesizer import Synthesizer
from truthgate.verifier.dual_verifier import DualVerifier


class FakeLLMClient:
    """Deterministic mock LLMClient for unit testing DualVerifier."""

    def __init__(self, pass1_response: dict[str, Any], pass2_response: dict[str, Any]) -> None:
        self.pass1_response = pass1_response
        self.pass2_response = pass2_response

    def complete_json(self, system_prompt: str, user_prompt: str, temperature: float = 0.0) -> Any:
        if "Pass 1" in system_prompt:
            return self.pass1_response
        return self.pass2_response


def _make_sources() -> list[SourceDocument]:
    pub = datetime(2026, 11, 20, 10, 0, tzinfo=timezone.utc)
    return [
        SourceDocument(
            id="s1",
            title="Alpha News",
            url="https://news.alpha.com/release",
            content="TruthGate 0.1.0 was released in November 2026 with strict freshness gating.",
            published_at=pub,
            root_domain="alpha.com",
        ),
        SourceDocument(
            id="s1_sub",
            title="Alpha Blog",
            url="https://blog.alpha.com/release",
            content="TruthGate 0.1.0 was released in November 2026 with strict freshness gating.",
            published_at=pub,
            root_domain="alpha.com",
        ),
        SourceDocument(
            id="s2",
            title="Beta Docs",
            url="https://docs.beta.org/truthgate",
            content="Independent report confirms TruthGate 0.1.0 was released in November 2026.",
            published_at=pub,
            root_domain="beta.org",
        ),
        SourceDocument(
            id="s3",
            title="Gamma Skeptic",
            url="https://gamma.io/correction",
            content="Actually TruthGate 0.1.0 was delayed until December 2026.",
            published_at=pub,
            root_domain="gamma.io",
        ),
    ]


def test_single_domain_and_subdomain_stay_unverified() -> None:
    sources = _make_sources()[:2]  # Both are alpha.com subdomains
    llm = FakeLLMClient(
        pass1_response={
            "evidence": [
                {
                    "source_id": "s1",
                    "quote": "TruthGate 0.1.0 was released in November 2026",
                    "stance": "SUPPORTS",
                },
                {
                    "source_id": "s1_sub",
                    "quote": "TruthGate 0.1.0 was released in November 2026",
                    "stance": "SUPPORTS",
                },
            ]
        },
        pass2_response={"verdict": "VERIFIED", "notes": "Looks supported."},
    )
    verifier = DualVerifier(llm_client=llm, min_independent_sources=2)  # type: ignore[arg-type]
    claim = verifier.verify_claim("C1", "TruthGate 0.1.0 was released in November 2026.", sources)

    assert claim.status == "UNVERIFIED"
    assert claim.independent_domains == ["alpha.com"]


def test_two_independent_domains_pass_as_verified() -> None:
    sources = _make_sources()
    llm = FakeLLMClient(
        pass1_response={
            "evidence": [
                {
                    "source_id": "s1",
                    "quote": "TruthGate 0.1.0 was released in November 2026",
                    "stance": "SUPPORTS",
                },
                {
                    "source_id": "s2",
                    "quote": "TruthGate 0.1.0 was released in November 2026",
                    "stance": "SUPPORTS",
                },
            ]
        },
        pass2_response={"verdict": "VERIFIED", "notes": "Explicitly confirmed by two domains."},
    )
    verifier = DualVerifier(llm_client=llm, min_independent_sources=2)  # type: ignore[arg-type]
    claim = verifier.verify_claim("C1", "TruthGate 0.1.0 was released in November 2026.", sources)

    assert claim.status == "VERIFIED"
    assert claim.independent_domains == ["alpha.com", "beta.org"]

    synthesized = Synthesizer().synthesize([claim])
    assert "[Kaynak 1 - 2026-11-20][Kaynak 2 - 2026-11-20]" in synthesized


def test_conflicting_sources_marked_conflicting() -> None:
    sources = _make_sources()
    llm = FakeLLMClient(
        pass1_response={
            "evidence": [
                {
                    "source_id": "s1",
                    "quote": "TruthGate 0.1.0 was released in November 2026",
                    "stance": "SUPPORTS",
                },
                {
                    "source_id": "s3",
                    "quote": "TruthGate 0.1.0 was delayed until December 2026",
                    "stance": "REFUTES",
                },
            ]
        },
        pass2_response={"verdict": "CONFLICTING", "notes": "November vs December release date."},
    )
    verifier = DualVerifier(llm_client=llm, min_independent_sources=2)  # type: ignore[arg-type]
    claim = verifier.verify_claim("C1", "TruthGate 0.1.0 was released in November 2026.", sources)

    assert claim.status == "CONFLICTING"
    synthesized = Synthesizer().synthesize([claim])
    assert "Çelişkili Kaynaklar (CONFLICTING)" in synthesized


def test_hallucinated_quote_not_in_source_is_rejected() -> None:
    sources = _make_sources()
    llm = FakeLLMClient(
        pass1_response={
            "evidence": [
                {
                    "source_id": "s1",
                    "quote": "This fabricated sentence does not exist in the source text.",
                    "stance": "SUPPORTS",
                },
                {
                    "source_id": "s2",
                    "quote": "Another fabricated quote not present anywhere.",
                    "stance": "SUPPORTS",
                },
            ]
        },
        pass2_response={"verdict": "VERIFIED", "notes": "Should never be reached."},
    )
    verifier = DualVerifier(llm_client=llm, min_independent_sources=2)  # type: ignore[arg-type]
    claim = verifier.verify_claim("C1", "Some hallucinated claim.", sources)

    assert claim.status == "UNVERIFIED"
    assert claim.evidence == []
