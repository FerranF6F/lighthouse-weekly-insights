"""The test suite runs offline and reproducibly, whatever the local .env says (NFR-01)."""

from __future__ import annotations

import socket

import pytest

from app.config import Settings

from .conftest import KIT_AS_OF


def test_nfr01_offline_tests_cannot_reach_the_network():
    with pytest.raises(RuntimeError, match="reach the network"):
        socket.create_connection(("203.0.113.1", 80), timeout=1)  # a documentation-only address


def test_nfr01_offline_tests_ignore_the_model_settings_of_a_local_env_file():
    settings = Settings.from_env()

    assert (settings.llm_provider, settings.gemini_api_key, settings.llm_fault) == ("fake", None, None)
    assert (settings.llm_record_dir, settings.as_of) == (None, KIT_AS_OF)
