"""The provider interface. A provider only talks to a model; retries, the fallback and validation live in the
client (client.py), so every provider gets the same policy.

A provider translates its own exceptions into LLMTransientError (worth retrying) or LLMRejectedError and
LLMBlockedError (not worth retrying), and reports truncation through finish_reason="max_tokens".
"""

from __future__ import annotations

import hashlib
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, replace

from pydantic import BaseModel


@dataclass(frozen=True)
class LLMRequest:
    """One request: the step it belongs to, the instructions, the data, and the schema of the answer.

    `user` holds the data, wrapped and labelled as data by the step that builds it. `feedback` is set only on a
    repair, to tell the model what was wrong with its previous answer.
    """

    step: str  # for example "knowledge" or "voice_of_customer"; names the request in logs and recordings
    system: str
    user: str
    response_model: type[BaseModel]
    feedback: str | None = None

    @property
    def prompt(self) -> str:
        """What the model receives as the user message."""
        if not self.feedback:
            return self.user
        return f"{self.user}\n\n<previous_attempt_feedback>\n{self.feedback}\n</previous_attempt_feedback>"

    def with_feedback(self, feedback: str) -> LLMRequest:
        """The same request plus the reason the previous answer was rejected."""
        return replace(self, feedback=feedback)

    @property
    def key(self) -> str:
        """Identifies the request for recordings. It leaves out the repair feedback, so that a repair replays the
        same recorded answer; a repair that must get a different answer is a request with its own step name."""
        content = "\x00".join((self.step, self.system, self.user, self.response_model.__name__))
        name = re.sub(r"[^a-z0-9_-]", "_", self.step.lower())  # the key is also a file name, on every system
        return f"{name}-{hashlib.sha256(content.encode('utf-8')).hexdigest()[:16]}"


@dataclass(frozen=True)
class LLMResult:
    """The raw answer of one call."""

    text: str
    finish_reason: str | None = None  # "stop", "max_tokens" or a provider-specific value
    input_tokens: int | None = None
    output_tokens: int | None = None
    model_version: str | None = None  # the model that actually answered, if the provider says


class LLMProvider(ABC):
    """A model behind one interface: Gemini, the fake provider, or a wrapper around either."""

    name: str
    model: str

    @abstractmethod
    def complete(self, request: LLMRequest) -> LLMResult:
        """One call; returns the raw JSON text produced under the request's schema."""
