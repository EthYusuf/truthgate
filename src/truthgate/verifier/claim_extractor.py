"""Extracts atomic, independently verifiable factual claims from text."""

from __future__ import annotations

import re

from truthgate.verifier.llm_client import LLMClient

_SYSTEM_PROMPT = """You are a strict fact-checking claim extractor.
Given a text, break it down into individual, self-contained atomic factual claims.
Rules:
1. Each claim must contain exactly one verifiable fact.
2. Resolve pronouns (e.g., replace "it", "they", "the company" with the actual entity name).
3. Exclude opinions, greetings, or meta-commentary.
4. Return ONLY a JSON object with a single key "claims" containing a list of strings.
Example: {"claims": ["Python 3.13 was released in October 2024.", "Python 3.13 added an experimental free-threaded mode."]}"""


class ClaimExtractor:
    """Splits an answer or draft text into atomic factual claims."""

    def __init__(self, llm_client: LLMClient) -> None:
        self.llm = llm_client

    def extract(self, text: str) -> list[str]:
        """Return a list of atomic factual claims from the input text."""
        cleaned = (text or "").strip()
        if not cleaned:
            return []

        try:
            data = self.llm.complete_json(_SYSTEM_PROMPT, f"Text to decompose:\n\n{cleaned}")
            if isinstance(data, dict) and isinstance(data.get("claims"), list):
                claims = [str(c).strip() for c in data["claims"] if str(c).strip()]
                if claims:
                    return claims
            if isinstance(data, list):
                claims = [str(c).strip() for c in data if str(c).strip()]
                if claims:
                    return claims
        except Exception:
            pass

        # Deterministic sentence-split fallback if LLM JSON parsing fails
        sentences = re.split(r"(?<=[.!?])\s+", cleaned)
        return [s.strip() for s in sentences if len(s.strip()) > 5]
