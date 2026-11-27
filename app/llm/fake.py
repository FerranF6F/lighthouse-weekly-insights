"""The offline provider, and the recorder that feeds it (NFR-01, FR-25).

The fake provider replays answers recorded for exactly the same request and nothing else. A request it has no
recording for fails with LLMNoRecordingError, which the app treats like an outage: a run on new assets can never
receive answers recorded for other assets. It is used by the tests and, when chosen explicitly, as a demo backup.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

from .base import LLMProvider, LLMRequest, LLMResult
from .errors import LLMNoRecordingError


class FakeProvider(LLMProvider):
    """Replays recorded answers: from memory (added with `record`) or from files named after the request key."""

    name = "fake"

    def __init__(self, directory: Path | None = None, *, model: str = "fake-recorded") -> None:
        self.model = model
        self.directory = directory
        self._answers: dict[str, str] = {}

    def record(self, request: LLMRequest, answer: BaseModel | dict | list | str) -> None:
        """Remember the answer to give to this exact request."""
        if isinstance(answer, BaseModel):
            text = answer.model_dump_json()
        elif isinstance(answer, str):
            text = answer
        else:
            text = json.dumps(answer)
        self._answers[request.key] = text

    def complete(self, request: LLMRequest) -> LLMResult:
        text = self._answers.get(request.key)
        if text is None and self.directory is not None:
            path = self.directory / f"{request.key}.json"
            if path.is_file():
                text = path.read_text(encoding="utf-8")
        if text is None:
            raise LLMNoRecordingError(
                f"The offline model has no recorded answer for the step {request.step!r} on these files. "
                "It only replays answers recorded for the same files; use the real model for new files."
            )
        return LLMResult(text=text, finish_reason="stop", model_version=self.model)


class RecordingProvider(LLMProvider):
    """Wraps a live provider and saves each answer under its request key, so the fake provider can replay it."""

    def __init__(self, inner: LLMProvider, directory: Path) -> None:
        self.inner = inner
        self.directory = directory
        self.name = inner.name
        self.model = inner.model

    def complete(self, request: LLMRequest) -> LLMResult:
        result = self.inner.complete(request)
        self.directory.mkdir(parents=True, exist_ok=True)
        (self.directory / f"{request.key}.json").write_text(result.text, encoding="utf-8")
        return result
