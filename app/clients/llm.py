import logging
from typing import Protocol, TypeVar

from google import genai
from google.genai import types
from pydantic import BaseModel

from app.core.config import Settings
from app.core.exceptions import LLMError

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

Turn = tuple[str, str]  # (role: "user" | "model", text)


class LLMClient(Protocol):
    def generate_structured(self, system: str, turns: list[Turn], schema: type[T]) -> T: ...

    def generate_text(self, system: str, turns: list[Turn]) -> str: ...


class GeminiClient:
    """Gemini on Vertex AI. Uses ADC; no API keys. Only prompts + schema text are sent."""

    def __init__(self, settings: Settings):
        self._model = settings.gemini_model
        self._client = genai.Client(
            vertexai=True,
            project=settings.gcp_project,
            location=settings.gcp_location,
            http_options=types.HttpOptions(
                timeout=settings.llm_timeout_seconds * 1000,
                retry_options=types.HttpRetryOptions(attempts=3),
            ),
        )

    @staticmethod
    def _contents(turns: list[Turn]) -> list[types.Content]:
        return [types.Content(role=r, parts=[types.Part(text=t)]) for r, t in turns]

    def _call(self, system: str, turns: list[Turn], **cfg):
        try:
            return self._client.models.generate_content(
                model=self._model,
                contents=self._contents(turns),
                config=types.GenerateContentConfig(system_instruction=system, temperature=0.0, **cfg),
            )
        except Exception as e:  # SDK raises several error types
            log.exception("Gemini call failed")
            raise LLMError("The AI model is currently unavailable. Please try again.") from e

    def generate_structured(self, system: str, turns: list[Turn], schema: type[T]) -> T:
        resp = self._call(system, turns, response_mime_type="application/json", response_schema=schema)
        parsed = resp.parsed
        if isinstance(parsed, schema):
            return parsed
        try:
            return schema.model_validate_json(resp.text or "")
        except Exception as e:
            raise LLMError("The AI model returned an unreadable response.") from e

    def generate_text(self, system: str, turns: list[Turn]) -> str:
        text = (self._call(system, turns).text or "").strip()
        if not text:
            raise LLMError("The AI model returned an empty response.")
        return text
