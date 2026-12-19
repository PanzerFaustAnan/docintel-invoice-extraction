"""A thin client for any OpenAI-compatible chat API (OpenAI, Groq, Gemini's OpenAI endpoint, ...)."""
import json

from openai import OpenAI

from app.config import settings


class LLMError(Exception):
    pass


class LLMClient:
    def __init__(self, api_key: str | None = None, base_url: str | None = None, model: str | None = None):
        api_key = api_key or settings.llm_api_key
        if not api_key:
            raise LLMError("LLM_API_KEY is not set")
        self.model = model or settings.llm_model
        self.client = OpenAI(api_key=api_key, base_url=base_url or settings.llm_base_url,
                             timeout=120, max_retries=2)  # retries network errors / rate limits

    def complete_json(self, system: str, user: str) -> dict:
        response = self.client.chat.completions.create(
            model=self.model,
            temperature=0,                               # same input -> same answer, as far as possible
            response_format={"type": "json_object"},     # the API must return valid JSON
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": user}],
        )
        content = response.choices[0].message.content or ""
        try:
            return json.loads(content)
        except json.JSONDecodeError as exc:
            raise LLMError(f"LLM did not return valid JSON: {content[:200]}") from exc
