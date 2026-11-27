"""The LLM layer: one interface to the model, with retries, a fallback model, one repair and simulated faults
(FR-25, NFR-01). Ported from an earlier prototype by the same author and simplified: synchronous, without streaming.

Every step asks the model through `build_client(settings).ask(request)`.
"""

from __future__ import annotations

from ..config import Settings
from .base import LLMProvider, LLMRequest, LLMResult
from .client import LLMAnswer, LLMClient
from .errors import LLMError, LLMNoRecordingError, LLMNotConfiguredError
from .fake import FakeProvider, RecordingProvider
from .faults import FaultMode, with_faults

__all__ = [
    "FakeProvider",
    "FaultMode",
    "LLMAnswer",
    "LLMClient",
    "LLMError",
    "LLMNoRecordingError",
    "LLMNotConfiguredError",
    "LLMProvider",
    "LLMRequest",
    "LLMResult",
    "build_client",
]


def build_client(settings: Settings, *, fault: str | None = None) -> LLMClient:
    """The client the app uses: the configured model and its fallback, with recording and faults if asked for.

    Raises LLMNotConfiguredError when the real model is chosen without an API key, so the app can say so and
    show the evidence without a draft (FR-25).
    """
    primary = _provider(settings, settings.llm_model)
    fallback = _provider(settings, settings.llm_fallback_model) if settings.llm_fallback_model else None
    if settings.llm_record_dir is not None and settings.llm_provider != "fake":
        primary = RecordingProvider(primary, settings.llm_record_dir)
        fallback = RecordingProvider(fallback, settings.llm_record_dir) if fallback else None
    mode = fault or settings.llm_fault
    if mode:
        primary, fallback = with_faults(primary, fallback, FaultMode(mode))
    return LLMClient(primary, fallback, settings)


def _provider(settings: Settings, model: str) -> LLMProvider:
    if settings.llm_provider == "fake":
        return FakeProvider(settings.llm_recordings_dir, model=f"fake-recorded ({model})")
    if settings.llm_provider == "gemini":
        if not settings.gemini_api_key:
            raise LLMNotConfiguredError(
                "No model is configured: GEMINI_API_KEY is not set. The evidence is shown without a draft."
            )
        from .gemini import GeminiProvider  # imported here: only this provider needs the SDK

        return GeminiProvider(
            api_key=settings.gemini_api_key,
            model=model,
            temperature=settings.llm_temperature,
            max_output_tokens=settings.llm_max_output_tokens,
            thinking_level=settings.gemini_thinking_level,
            timeout_s=settings.attempt_timeout_s,
        )
    raise LLMNotConfiguredError(f"Unknown LLM_PROVIDER {settings.llm_provider!r}: use 'gemini' or 'fake'.")
