"""Google Gemini provider (google-genai SDK). The API enforces the answer's JSON schema through
response_json_schema; the client still validates every answer with Pydantic."""

from __future__ import annotations

from typing import Any

import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel

from .base import LLMProvider, LLMRequest, LLMResult
from .errors import LLMBlockedError, LLMRejectedError, LLMTransientError

_RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}
_BLOCKED_FINISH = {"SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "RECITATION"}
# JSON Schema keywords that response_json_schema accepts. Everything else (minLength, pattern, defaults...) is
# dropped here and enforced by Pydantic.
_SUPPORTED_KEYWORDS = {
    "type", "format", "title", "description", "enum", "items", "prefixItems", "minItems", "maxItems", "minimum",
    "maximum", "anyOf", "oneOf", "properties", "additionalProperties", "required", "propertyOrdering",
}  # fmt: skip


class GeminiProvider(LLMProvider):
    """Calls one Gemini model; the client decides about retries and the fallback."""

    name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        temperature: float,
        max_output_tokens: int,
        thinking_level: str | None,
        timeout_s: float,
    ) -> None:
        self.model = model
        self._temperature = temperature
        self._max_output_tokens = max_output_tokens
        self._thinking_level = thinking_level
        self._schemas: dict[type[BaseModel], dict[str, Any]] = {}
        # The client owns retries. attempts=1 keeps the SDK from adding its own, which would multiply calls.
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=int(timeout_s * 1000), retry_options=types.HttpRetryOptions(attempts=1)
            ),
        )

    def complete(self, request: LLMRequest) -> LLMResult:
        try:
            response = self._client.models.generate_content(
                model=self.model, contents=request.prompt, config=self._config(request)
            )
        except Exception as exc:
            raise _translate(exc) from exc
        return LLMResult(text=response.text or "", finish_reason=_finish_reason(response), **_usage(response))

    def _config(self, request: LLMRequest) -> types.GenerateContentConfig:
        schema = self._schemas.get(request.response_model)
        if schema is None:
            schema = self._schemas[request.response_model] = gemini_json_schema(request.response_model)
        config: dict[str, Any] = {
            "system_instruction": request.system,
            "temperature": self._temperature,
            "max_output_tokens": self._max_output_tokens,
            "response_mime_type": "application/json",
            "response_json_schema": schema,
        }
        if self._thinking_level:
            level = types.ThinkingLevel(self._thinking_level.upper())
            config["thinking_config"] = types.ThinkingConfig(thinking_level=level)
        return types.GenerateContentConfig(**config)


def gemini_json_schema(model: type[BaseModel]) -> dict[str, Any]:
    """The model's JSON schema with $refs inlined, unsupported keywords removed and the field order explicit."""
    schema = model.model_json_schema()
    definitions = schema.pop("$defs", {})

    def clean(node: Any) -> Any:
        if isinstance(node, list):
            return [clean(item) for item in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            target = definitions[node["$ref"].rsplit("/", 1)[-1]]
            return clean({**target, **{k: v for k, v in node.items() if k != "$ref"}})
        out: dict[str, Any] = {}
        for key, value in node.items():
            if key == "properties":
                out[key] = {name: clean(sub) for name, sub in value.items()}
                out["propertyOrdering"] = list(value)
            elif key in _SUPPORTED_KEYWORDS:
                out[key] = clean(value)
        return out

    return clean(schema)


def _translate(exc: Exception) -> Exception:
    """Map SDK and network exceptions to the errors the client understands. Anything unexpected becomes a
    rejection, so it is reported with what was tried instead of escaping the run record."""
    if isinstance(exc, genai_errors.APIError):
        detail = f"Gemini returned {exc.code} {exc.status or ''}: {exc.message or ''}".strip()
        if exc.code in _RETRYABLE_STATUS:
            return LLMTransientError(detail, retry_after_s=_retry_after(exc))
        return LLMRejectedError(detail)
    if isinstance(exc, (httpx.TimeoutException, httpx.TransportError)):
        return LLMTransientError(f"Network error talking to Gemini: {type(exc).__name__}")
    return LLMRejectedError(f"Unexpected error talking to Gemini: {type(exc).__name__}: {exc}")


def _retry_after(exc: genai_errors.APIError) -> float | None:
    """Gemini puts the advised wait in a RetryInfo detail ("retryDelay": "7s")."""
    body = exc.details if isinstance(exc.details, dict) else {}
    for item in (body.get("error") or {}).get("details") or []:
        delay = item.get("retryDelay") if isinstance(item, dict) else None
        if isinstance(delay, str) and delay.endswith("s"):
            try:
                return float(delay[:-1])
            except ValueError:
                return None
    return None


def _finish_reason(response: types.GenerateContentResponse) -> str | None:
    feedback = response.prompt_feedback
    if feedback is not None and feedback.block_reason:
        raise LLMBlockedError(f"Gemini blocked the prompt ({feedback.block_reason}).")
    if not response.candidates or response.candidates[0].finish_reason is None:
        return None
    reason = response.candidates[0].finish_reason
    name = getattr(reason, "value", str(reason))
    if name in _BLOCKED_FINISH:
        raise LLMBlockedError(f"Gemini stopped the answer ({name}).")
    return {"STOP": "stop", "MAX_TOKENS": "max_tokens"}.get(name, name.lower())


def _usage(response: types.GenerateContentResponse) -> dict[str, Any]:
    """Token counts (thinking tokens are billed as output) and the model version that answered."""
    usage = response.usage_metadata
    if usage is None:
        return {"model_version": response.model_version}
    output = (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)
    return {
        "input_tokens": usage.prompt_token_count,
        "output_tokens": output or None,
        "model_version": response.model_version,
    }
