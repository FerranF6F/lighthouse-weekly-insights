"""Simulated model faults, for the demo and the tests (FR-25).

Wraps the main provider and its fallback and makes their calls fail in a chosen way. Both wrappers share one
FaultState, so "fail the first two calls" counts calls to either model. The faults go through the same retry,
fallback and repair paths as real ones, and the run record says a fault was simulated (FR-34).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

from .base import LLMProvider, LLMRequest, LLMResult
from .errors import LLMRejectedError, LLMTransientError


class FaultMode(StrEnum):
    """The faults that can be simulated."""

    TRANSIENT = "transient"  # the first two calls fail with a retryable error, the third works
    PRIMARY_DOWN = "primary_down"  # the main model always fails; the fallback works
    OUTAGE = "outage"  # every call fails with a retryable error, fallback included
    REJECTED = "rejected"  # a non-retryable error, for example an invalid API key
    MALFORMED = "malformed"  # the first answer is broken JSON; the repair works
    MALFORMED_ALWAYS = "malformed_always"  # every answer is broken JSON


@dataclass
class FaultState:
    """The fault and how many calls it has seen, shared by the main provider and the fallback."""

    mode: FaultMode
    calls: int = 0


def with_faults(
    primary: LLMProvider, fallback: LLMProvider | None, mode: FaultMode
) -> tuple[LLMProvider, LLMProvider | None]:
    """Wrap the main provider and its fallback so that they share one fault state."""
    state = FaultState(mode)
    return (
        FaultyProvider(primary, state, is_primary=True),
        FaultyProvider(fallback, state, is_primary=False) if fallback else None,
    )


class FaultyProvider(LLMProvider):
    """A provider that fails as its FaultState says, and otherwise passes the call through."""

    def __init__(self, inner: LLMProvider, state: FaultState, *, is_primary: bool) -> None:
        self.inner = inner
        self.state = state
        self.is_primary = is_primary
        self.name = inner.name
        self.model = inner.model

    def complete(self, request: LLMRequest) -> LLMResult:
        self.state.calls += 1
        mode, calls = self.state.mode, self.state.calls
        if (
            mode is FaultMode.OUTAGE
            or (mode is FaultMode.TRANSIENT and calls <= 2)
            or (mode is FaultMode.PRIMARY_DOWN and self.is_primary)
        ):
            raise LLMTransientError(f"Simulated outage of {self.model} (call {calls}).")
        if mode is FaultMode.REJECTED:
            raise LLMRejectedError("Simulated rejection: the provider says the API key is not valid.")
        result = self.inner.complete(request)
        if mode is FaultMode.MALFORMED_ALWAYS or (mode is FaultMode.MALFORMED and calls == 1):
            return replace(result, text=result.text[: len(result.text) // 2])  # cut in half: not valid JSON
        return result
