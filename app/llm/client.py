"""One request to the model, end to end: retries, the fallback model, validation and one repair (FR-25).

Two kinds of failure are handled differently:
- transient (rate limit, server error, network): retry. If a fallback model is configured, the retry goes to it at
  once, because retrying a saturated model mostly adds waiting;
- invalid output (the answer is not valid JSON for its schema): ask again once, saying what was wrong.
Anything else (a rejected or blocked request, no recorded answer) fails at once: retrying would not help, and a
configuration problem must stay visible.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel, ValidationError

from ..config import Settings
from ..contracts import ModelCall
from .base import LLMProvider, LLMRequest, LLMResult
from .errors import LLMError, LLMInvalidOutputError, LLMTransientError, LLMUnavailableError


@dataclass(frozen=True)
class LLMAnswer[T: BaseModel]:
    """A validated answer and the record of what it took."""

    value: T
    call: ModelCall


class InvalidOutput(Exception):
    """The model answered, but the answer does not validate; `feedback` is what the repair tells the model."""

    def __init__(self, feedback: str) -> None:
        super().__init__(feedback)
        self.feedback = feedback


def parse[T: BaseModel](result: LLMResult, response_model: type[T]) -> T:
    """Validate the raw answer against its schema, or say exactly what is wrong with it."""
    if result.finish_reason == "max_tokens":
        raise InvalidOutput(
            "Your previous answer was cut off because it was too long. Return the complete JSON again, shorter."
        )
    try:
        return response_model.model_validate_json(result.text)
    except ValidationError as exc:
        problems = "\n".join(f"- {'.'.join(map(str, e['loc'])) or '(root)'}: {e['msg']}" for e in exc.errors()[:10])
        raise InvalidOutput(
            f"Your previous answer was rejected by schema validation:\n{problems}\n"
            "Return the complete answer again as JSON that satisfies the schema."
        ) from exc


def backoff_delay(attempt: int, base_s: float, cap_s: float, rand: Callable[[], float] = random.random) -> float:
    """Exponential backoff with full jitter."""
    return rand() * min(cap_s, base_s * 2 ** (attempt - 1))


class LLMClient:
    """Asks the model through the main provider and, when it is unavailable, through the fallback.

    Every request, answered or failed, is appended to `calls`, so the pipeline can put them in the run record
    (FR-34) without each step passing them along. The time budget of one request is ask_deadline_s, checked before
    each attempt; an attempt that has started can add up to attempt_timeout_s on top.
    """

    def __init__(
        self,
        primary: LLMProvider,
        fallback: LLMProvider | None,
        settings: Settings,
        *,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.primary = primary
        self.fallback = fallback
        self.settings = settings
        self.calls: list[ModelCall] = []
        self._sleep = sleep
        self._clock = clock

    def ask(self, request: LLMRequest) -> LLMAnswer:
        """Return the validated answer, or raise an LLMError whose `call` says what was tried."""
        started = self._clock()
        deadline = started + self.settings.ask_deadline_s
        call = ModelCall(step=request.step, provider=self.primary.name, model=self.primary.model)
        self.calls.append(call)
        current = self.primary
        try:
            for generation in range(self.settings.repair_attempts + 1):
                current, result = self._complete_with_retries(current, request, deadline, call)
                call.input_tokens = _add(call.input_tokens, result.input_tokens)
                call.output_tokens = _add(call.output_tokens, result.output_tokens)
                try:
                    value = parse(result, request.response_model)
                except InvalidOutput as exc:
                    if generation == self.settings.repair_attempts:
                        raise LLMInvalidOutputError(
                            "The model's answer was still not valid after one repair attempt."
                        ) from exc
                    call.repairs += 1
                    request = request.with_feedback(exc.feedback)
                    continue
                call.answered_by = current.model
                call.model_version = result.model_version or ""
                return LLMAnswer(value=value, call=call)
        except LLMError as exc:
            call.error = exc.message
            exc.call = call
            raise
        finally:
            call.latency_ms = int((self._clock() - started) * 1000)
        raise AssertionError("unreachable: the last generation either returns or raises")

    def _complete_with_retries(
        self, current: LLMProvider, request: LLMRequest, deadline: float, call: ModelCall
    ) -> tuple[LLMProvider, LLMResult]:
        for attempt in range(1, self.settings.max_attempts + 1):
            if self._clock() >= deadline:
                raise LLMUnavailableError(f"The model did not answer within {self.settings.ask_deadline_s:g} s.")
            call.attempts += 1
            try:
                return current, current.complete(request)
            except LLMTransientError as exc:
                switch = self.fallback is not None and current is not self.fallback
                delay = 0.0 if switch else max(self._backoff(attempt), exc.retry_after_s or 0.0)
                if (
                    attempt == self.settings.max_attempts
                    or delay > self.settings.max_retry_wait_s
                    or self._clock() + delay >= deadline
                ):
                    raise LLMUnavailableError(
                        f"The model is not available right now ({exc.message}). "
                        f"Tried {call.attempts} time(s){', fallback included' if call.fallback_used else ''}."
                    ) from exc
                if switch:  # fail over at once, and only once
                    current = self.fallback
                    call.fallback_used = True
                if delay:
                    self._sleep(delay)
        raise AssertionError("unreachable: the last attempt either returns or raises")

    def _backoff(self, attempt: int) -> float:
        return backoff_delay(attempt, self.settings.backoff_base_s, self.settings.backoff_max_s)


def _add(total: int | None, more: int | None) -> int | None:
    return more if total is None else total + (more or 0)
