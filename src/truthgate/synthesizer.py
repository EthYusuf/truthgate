"""Citation-locked response synthesizer for verified, conflicting, and unverified claims."""

from __future__ import annotations

from truthgate.core.models import AtomicClaim, EvidenceQuote


def _format_date(ev: EvidenceQuote) -> str:
    if ev.published_at is None:
        return "Tarih Yok"
    return ev.published_at.date().isoformat()


class Synthesizer:
    """Builds a citation-locked answer from VERIFIED claims and reports conflicts/removals."""

    def synthesize(self, claims: list[AtomicClaim]) -> str:
        """Produce the final structured Markdown response from audited claims."""
        verified = [c for c in claims if c.status == "VERIFIED"]
        conflicting = [c for c in claims if c.status == "CONFLICTING"]
        unverified = [c for c in claims if c.status == "UNVERIFIED"]

        source_registry: dict[str, tuple[int, EvidenceQuote]] = {}

        def get_source_tag(ev: EvidenceQuote) -> str:
            key = ev.source_url
            if key not in source_registry:
                idx = len(source_registry) + 1
                source_registry[key] = (idx, ev)
            idx, stored = source_registry[key]
            return f"[Kaynak {idx} - {_format_date(stored)}]"

        sections: list[str] = []

        # 1. Verified main body
        if verified:
            verified_lines: list[str] = []
            for claim in verified:
                supporting = [ev for ev in claim.evidence if ev.stance == "SUPPORTS"]
                # Deduplicate tags by root_domain / source_url while preserving order
                tags: list[str] = []
                seen_urls: set[str] = set()
                for ev in supporting:
                    if ev.source_url not in seen_urls:
                        seen_urls.add(ev.source_url)
                        tags.append(get_source_tag(ev))
                tag_str = "".join(tags)
                sentence = claim.text.rstrip()
                verified_lines.append(f"- {sentence} {tag_str}".strip())
            sections.append("### Doğrulanmış Yanıt\n" + "\n".join(verified_lines))
        else:
            sections.append(
                "### Doğrulanmış Yanıt\n"
                "Güncel ve en az 2 bağımsız kaynak tarafından doğrulanan bir bilgi bulunamadı."
            )

        # 2. Conflicting claims side-by-side
        if conflicting:
            conflict_lines: list[str] = []
            for claim in conflicting:
                conflict_lines.append(f"- **İddia:** {claim.text}")
                for ev in claim.evidence:
                    tag = get_source_tag(ev)
                    conflict_lines.append(
                        f"  - {tag} ({ev.stance}): \"{ev.quote}\""
                    )
                if claim.critic_notes:
                    conflict_lines.append(f"  - *Denetçi Notu:* {claim.critic_notes}")
            sections.append("### Çelişkili Kaynaklar (CONFLICTING)\n" + "\n".join(conflict_lines))

        # 3. Unverified / stripped claims
        if unverified:
            unverified_lines = [
                f"- ~~{claim.text}~~ — *Çıkarılma Nedeni:* {claim.critic_notes or 'Yetersiz güncel bağımsız kaynak'}"
                for claim in unverified
            ]
            sections.append(
                "### Doğrulanamayan ve Yanıttan Çıkarılan İddialar (UNVERIFIED)\n"
                + "\n".join(unverified_lines)
            )

        # 4. Source Legend
        if source_registry:
            legend_lines = [
                f"- **Kaynak {idx}** ({_format_date(ev)}): [{ev.source_title}]({ev.source_url})"
                for idx, ev in sorted(source_registry.values(), key=lambda item: item[0])
            ]
            sections.append("### Kaynakça\n" + "\n".join(legend_lines))

        return "\n\n".join(sections)
