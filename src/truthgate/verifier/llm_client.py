"""Provider-agnostic LLM client powered by LiteLLM."""

from __future__ import annotations

import json
import re
from typing import Any

import litellm

from truthgate.config import TruthGateConfig


def _strip_code_fences(raw: str) -> str:
    text = raw.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, flags=re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return text


class LLMClient:
    """Thin wrapper around litellm.completion supporting any configured provider."""

    def __init__(self, model: str | None = None, config: TruthGateConfig | None = None) -> None:
        cfg = config or TruthGateConfig.from_env()
        self.model = model or cfg.llm_model

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.0,
    ) -> str:
        """Send a chat completion request and return the text response."""
        response = litellm.completion(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=temperature,
        )
        content = response.choices[0].message.content
        return (content or "").strip()

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.0,
    ) -> Any:
        """Send a chat completion request and parse the JSON response."""
        raw = self.complete(system_prompt, user_prompt, temperature=temperature)
        cleaned = _strip_code_fences(raw)
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            # Try extracting first JSON object or array from surrounding prose
            match = re.search(r"(\{.*\}|\[.*\])", cleaned, flags=re.DOTALL)
            if match:
                return json.loads(match.group(1))
            raise
