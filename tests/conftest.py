"""Shared test helpers. Owned by the lead: coders add fixtures in their own test files, not here."""

from __future__ import annotations

import socket
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.config import Settings

REPO_ROOT = Path(__file__).resolve().parent.parent
KIT_DIR = REPO_ROOT / "kit"  # the starter kit: tests may use its content as input and expected values
KIT_AS_OF = date(2026, 11, 27)  # the "as of" date the kit's acceptance values are measured with
RECORDINGS_DIR = REPO_ROOT / "fixtures" / "recordings"  # recorded model answers that the fake provider replays

_LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost"}
_real_connect = socket.socket.connect


def fast_settings(**overrides: Any) -> Settings:
    """Settings for offline tests: the fake provider, the kit's "as of" date and tiny retry budgets."""
    values: dict[str, Any] = {
        "llm_provider": "fake",
        "gemini_api_key": None,
        "llm_recordings_dir": RECORDINGS_DIR,
        "as_of": KIT_AS_OF,
        "backoff_base_s": 0.0,
        "backoff_max_s": 0.0,
        "ask_deadline_s": 5.0,
    }
    values.update(overrides)
    return Settings(**values)


def _local_connect_only(self: socket.socket, address: Any) -> None:
    host = address[0] if isinstance(address, tuple) else address
    if host not in _LOCAL_HOSTS:
        raise RuntimeError(f"Offline test tried to reach the network ({host}); mark it `live` if that is intended.")
    _real_connect(self, address)


@pytest.fixture(autouse=True)
def offline(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep every test offline and reproducible (NFR-01), even in a checkout whose .env holds a real key. Values set
    here win, because .env never overrides a variable that is already set. Connections are allowed only to this
    machine (the web tests' client runs in-process). Tests marked `live` are left alone."""
    if request.node.get_closest_marker("live") is not None:
        return
    for name, value in {
        "LLM_PROVIDER": "fake",
        "GEMINI_API_KEY": "",
        "LLM_FAULT": "",
        "LLM_RECORD_DIR": "",
        "LLM_RECORDINGS_DIR": str(RECORDINGS_DIR),
        "AS_OF_DATE": KIT_AS_OF.isoformat(),
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(socket.socket, "connect", _local_connect_only)
