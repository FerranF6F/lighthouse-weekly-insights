"""Why a model request failed. Providers raise the first group; the client turns retries that ran out into the
second group. Every message is written for the person who sees it on the review screen."""

from __future__ import annotations

from ..contracts import ModelCall


class LLMError(Exception):
    """A request to the model failed. `call` records what was tried, for the run record (FR-34)."""

    def __init__(self, message: str, *, retry_after_s: float | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.retry_after_s = retry_after_s
        self.call: ModelCall | None = None


# ---------------------------------------------------------------- raised by providers


class LLMTransientError(LLMError):
    """Rate limit, server error or network failure: worth retrying."""


class LLMRejectedError(LLMError):
    """The provider refused the request (bad key, unknown model, bad request): retrying will not help."""


class LLMBlockedError(LLMError):
    """The provider's safety filters blocked the prompt or the answer."""


class LLMNoRecordingError(LLMError):
    """The fake provider has no recorded answer for this request, so it answers nothing (FR-25)."""


# ---------------------------------------------------------------- raised by the client


class LLMNotConfiguredError(LLMError):
    """No model is configured, for example no API key (FR-25)."""


class LLMUnavailableError(LLMError):
    """Retries and the fallback model ran out (FR-25)."""


class LLMInvalidOutputError(LLMError):
    """The answer was still not valid for its schema after the repair attempt (FR-25)."""
