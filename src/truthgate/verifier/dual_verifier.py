"""Two-pass dual verification engine: verbatim evidence matching + isolated critic audit."""

from __future__ import annotations

import re
from typing import Any

from truthgate.core.freshness_gate import extract_root_domain
from truthgate.core.models import AtomicClaim, EvidenceQuote, SourceDocument
from truthgate.verifier.llm_client import LLMClient

_PASS1_SYSTEM = """You are Pass 1 (Evidence Matcher) of TruthGate.
Given an atomic claim and a set of fresh source documents, find verbatim quotes from the documents that directly support or refute the claim.
Rules:
1. Every quote MUST be an exact, word-for-word substring from the source content. Do NOT paraphrase.
2. Classify each quote's stance as "SUPPORTS", "REFUTES", or "NEUTRAL".
3. Only include sources that genuinely address the claim.
4. Return ONLY valid JSON:
{
  "evidence": [
    {"source_id": "...", "quote": "...", "stance": "SUPPORTS|REFUTES|NEUTRAL"}
  ]
}"""

_PASS2_CRITIC_SYSTEM = """You are Pass 2 (Independent Critic Auditor) of TruthGate.
You are strictly isolated from the original writer. Your job is to prevent hallucinations and over-claiming.
Given an atomic claim and verbatim quotes from independent sources, decide:
- "VERIFIED": Multiple quotes explicitly and unambiguously state the claim with zero extrapolation.
- "CONFLICTING": Sources contradict each other on key facts, numbers, dates, or outcomes.
- "UNVERIFIED": Quotes do not explicitly prove the claim, require inference/assumptions, or lack sufficient support.

Rules:
1. Do NOT allow any inference not explicitly stated in the quotes.
2. Return ONLY valid JSON:
{"verdict": "VERIFIED|CONFLICTING|UNVERIFIED", "notes": "brief explanation"}"""


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def _quote_exists_in_source(quote: str, source_content: str) -> bool:
    """Verify that the quote is genuinely present in the source document."""
    q_norm = _normalize_ws(quote)
    if len(q_norm) < 8:
        return False
    return q_norm in _normalize_ws(source_content)


class DualVerifier:
    """Verifies atomic claims across 2+ independent fresh domains using two LLM passes."""

    def __init__(
        self,
        llm_client: LLMClient,
        min_independent_sources: int = 2,
    ) -> None:
        self.llm = llm_client
        self.min_independent_sources = min_independent_sources

    def _pass1_match_evidence(
        self, claim_text: str, sources: list[SourceDocument]
    ) -> list[EvidenceQuote]:
        if not sources:
            return []

        source_map = {s.id: s for s in sources}
        sources_blob = "\n\n".join(
            f"[SOURCE id={s.id} domain={s.root_domain or extract_root_domain(s.url)} "
            f"date={s.published_at.date().isoformat() if s.published_at else 'unknown'}]\n"
            f"Title: {s.title}\nContent:\n{s.content[:3500]}"
            for s in sources
        )
        user_prompt = f"Claim: {claim_text}\n\nSources:\n{sources_blob}"

        try:
            data: dict[str, Any] = self.llm.complete_json(_PASS1_SYSTEM, user_prompt)
        except Exception:
            return []

        raw_items = data.get("evidence", []) if isinstance(data, dict) else []
        matched: list[EvidenceQuote] = []
        seen_pairs: set[tuple[str, str]] = set()

        for item in raw_items:
            if not isinstance(item, dict):
                continue
            sid = str(item.get("source_id", "")).strip()
            quote = str(item.get("quote", "")).strip()
            stance = str(item.get("stance", "NEUTRAL")).upper().strip()
            if stance not in ("SUPPORTS", "REFUTES", "NEUTRAL"):
                stance = "NEUTRAL"

            src = source_map.get(sid)
            if src is None or not _quote_exists_in_source(quote, src.content):
                continue

            domain = src.root_domain or extract_root_domain(src.url)
            pair = (sid, _normalize_ws(quote))
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)

            matched.append(
                EvidenceQuote(
                    source_id=src.id,
                    source_title=src.title,
                    source_url=src.url,
                    root_domain=domain,
                    published_at=src.published_at,
                    quote=quote,
                    stance=stance,  # type: ignore[arg-type]
                )
            )
        return matched

    def _pass2_critic_audit(
        self, claim_text: str, evidence: list[EvidenceQuote]
    ) -> tuple[str, str]:
        if not evidence:
            return "UNVERIFIED", "No verbatim evidence found in fresh sources."

        quotes_blob = "\n".join(
            f"- [{ev.source_id} | {ev.root_domain} | {ev.stance}]: \"{ev.quote}\""
            for ev in evidence
        )
        user_prompt = f"Claim: {claim_text}\n\nVerbatim Evidence:\n{quotes_blob}"

        try:
            data = self.llm.complete_json(_PASS2_CRITIC_SYSTEM, user_prompt)
            verdict = str(data.get("verdict", "UNVERIFIED")).upper().strip()
            notes = str(data.get("notes", "")).strip()
            if verdict not in ("VERIFIED", "CONFLICTING", "UNVERIFIED"):
                verdict = "UNVERIFIED"
            return verdict, notes
        except Exception as exc:
            return "UNVERIFIED", f"Critic audit failed: {exc}"

    def verify_claim(
        self,
        claim_id: str,
        claim_text: str,
        sources: list[SourceDocument],
    ) -> AtomicClaim:
        """Run Pass 1 (evidence matching) + Pass 2 (critic audit) + domain quorum gate."""
        evidence = self._pass1_match_evidence(claim_text, sources)

        supporting_domains = sorted(
            {ev.root_domain for ev in evidence if ev.stance == "SUPPORTS" and ev.root_domain}
        )
        refuting_domains = sorted(
            {ev.root_domain for ev in evidence if ev.stance == "REFUTES" and ev.root_domain}
        )

        # If there are no supporting/refuting quotes, short-circuit as UNVERIFIED
        if not supporting_domains and not refuting_domains:
            return AtomicClaim(
                id=claim_id,
                text=claim_text,
                status="UNVERIFIED",
                evidence=evidence,
                independent_domains=[],
                critic_notes="No supporting or refuting verbatim quotes matched in fresh sources.",
            )

        critic_verdict, critic_notes = self._pass2_critic_audit(claim_text, evidence)

        # Deterministic quorum & conflict enforcement
        if refuting_domains and supporting_domains:
            final_status = "CONFLICTING"
        elif critic_verdict == "CONFLICTING":
            final_status = "CONFLICTING"
        elif len(supporting_domains) < self.min_independent_sources:
            final_status = "UNVERIFIED"
            if not critic_notes:
                critic_notes = (
                    f"Insufficient independent domains: {len(supporting_domains)} "
                    f"< required {self.min_independent_sources}."
                )
            else:
                critic_notes = (
                    f"{critic_notes} (Only {len(supporting_domains)}/{self.min_independent_sources} "
                    f"independent domains)."
                )
        elif critic_verdict == "VERIFIED":
            final_status = "VERIFIED"
        else:
            final_status = "UNVERIFIED"

        return AtomicClaim(
            id=claim_id,
            text=claim_text,
            status=final_status,  # type: ignore[arg-type]
            evidence=evidence,
            independent_domains=supporting_domains,
            critic_notes=critic_notes,
        )

    def verify_claims(
        self,
        claims: list[str],
        sources: list[SourceDocument],
    ) -> list[AtomicClaim]:
        """Verify a list of atomic claim strings against fresh sources."""
        results: list[AtomicClaim] = []
        for idx, text in enumerate(claims, start=1):
            results.append(self.verify_claim(f"C{idx}", text, sources))
        return results
