"""Live HTTP citation auditor to eliminate broken or unreachable source URLs."""

from __future__ import annotations

import httpx

from truthgate.core.models import AtomicClaim


class CitationAuditor:
    """Checks that every cited URL responds with HTTP 200 OK (or valid non-error status)."""

    def __init__(self, timeout: float = 8.0, min_independent_sources: int = 2) -> None:
        self.timeout = timeout
        self.min_independent_sources = min_independent_sources

    def is_url_reachable(self, client: httpx.Client, url: str) -> bool:
        """Return True for local:// URLs or HTTP URLs returning 200 OK (or < 400 after redirects)."""
        if url.startswith("local://") or url.startswith("file://"):
            return True
        if not (url.startswith("http://") or url.startswith("https://")):
            return False

        try:
            resp = client.head(url, follow_redirects=True)
            if resp.status_code in (403, 405, 501):
                resp = client.get(url, follow_redirects=True)
            return resp.status_code == 200
        except Exception:
            return False

    def audit_claims(self, claims: list[AtomicClaim]) -> tuple[list[AtomicClaim], list[str]]:
        """Verify all cited URLs in claims and strip broken links.

        If removing broken links drops a VERIFIED claim below `min_independent_sources`,
        downgrade it to UNVERIFIED.
        """
        unique_urls = {
            ev.source_url
            for claim in claims
            for ev in claim.evidence
            if ev.source_url
        }
        url_status: dict[str, bool] = {}

        with httpx.Client(timeout=self.timeout) as client:
            for url in sorted(unique_urls):
                url_status[url] = self.is_url_reachable(client, url)

        broken_urls = sorted(url for url, ok in url_status.items() if not ok)
        audited: list[AtomicClaim] = []

        for claim in claims:
            valid_evidence = [
                ev for ev in claim.evidence if url_status.get(ev.source_url, False)
            ]
            supporting_domains = sorted(
                {ev.root_domain for ev in valid_evidence if ev.stance == "SUPPORTS" and ev.root_domain}
            )
            status = claim.status
            notes = claim.critic_notes

            if status == "VERIFIED" and len(supporting_domains) < self.min_independent_sources:
                status = "UNVERIFIED"
                notes = (
                    f"{notes} [Downgraded by CitationAuditor: broken citation URL(s) "
                    f"reduced independent domains to {len(supporting_domains)}]"
                ).strip()

            audited.append(
                claim.model_copy(
                    update={
                        "evidence": valid_evidence,
                        "independent_domains": supporting_domains,
                        "status": status,
                        "critic_notes": notes,
                    }
                )
            )

        return audited, broken_urls
