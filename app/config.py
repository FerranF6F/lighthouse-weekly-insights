"""Settings from environment variables, and from a local .env file if present. Every module reads its settings
from here, so there is one place to see what can be configured."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from dotenv import load_dotenv


def _get(name: str, default: str | None = None) -> str | None:
    value = os.getenv(name)
    return value.strip() if value not in (None, "") else default


def _optional(value: str | None) -> str | None:
    """None for an empty value, "none" or "off", so an optional setting can be switched off."""
    return None if value is None or value.lower() in {"", "none", "off"} else value


@dataclass(frozen=True)
class Settings:
    # Model
    llm_provider: str = "gemini"  # "gemini" (the real model) or "fake" (replays recorded answers only)
    gemini_api_key: str | None = None
    llm_model: str = "gemini-3.5-flash"
    llm_fallback_model: str | None = "gemini-3.5-flash-lite"
    llm_temperature: float = 0.2
    llm_max_output_tokens: int = 8192
    gemini_thinking_level: str | None = "minimal"  # minimal | low | medium | high
    llm_fault: str | None = None  # simulate a model fault (app/llm/faults.py), for demos and tests
    llm_recordings_dir: Path = Path("fixtures/recordings")  # where the fake provider reads answers
    llm_record_dir: Path | None = None  # when set, every live answer is saved there

    # Time budgets in seconds, and retries
    attempt_timeout_s: float = 60.0  # one model call; the voice-of-customer answer has taken up to 45 s
    ask_deadline_s: float = 90.0  # one request to the model, retries and repair included
    max_attempts: int = 3  # calls per generation, for transient errors only
    backoff_base_s: float = 0.5
    backoff_max_s: float = 4.0
    max_retry_wait_s: float = 10.0  # if the provider asks to wait longer, fail fast
    repair_attempts: int = 1  # extra generations when the answer is not valid JSON for its schema

    # Run
    as_of: date = field(default_factory=date.today)  # freshness is computed against this date
    min_usable_calls: int = 5  # fewer usable calls shows the "little customer evidence" banner
    cta_url: str = ""  # default link for the call to action; the owner can set it per run
    utm_source: str = "hubspot"
    utm_medium: str = "email"
    utm_campaign: str = "weekly-insights"

    # Files and state
    teams_config: Path = Path("config/teams.toml")
    sources_config: Path = Path("config/sources.toml")
    data_dir: Path = Path("data")  # SQLite state of the Marketing OS layer
    cache_dir: Path = Path("data/cache")  # compiled knowledge, by file hash (NFR-02)
    sample_folders: tuple[Path, ...] = (Path("kit"),)  # folders the owner can pick instead of uploading

    @classmethod
    def from_env(cls) -> Settings:
        load_dotenv()
        defaults = cls()
        as_of = _get("AS_OF_DATE")
        record_dir = _optional(_get("LLM_RECORD_DIR"))
        return cls(
            llm_provider=str(_get("LLM_PROVIDER", defaults.llm_provider)).lower(),
            gemini_api_key=_get("GEMINI_API_KEY"),
            llm_model=str(_get("LLM_MODEL", defaults.llm_model)),
            llm_fallback_model=_optional(_get("LLM_FALLBACK_MODEL", defaults.llm_fallback_model)),
            llm_temperature=float(_get("LLM_TEMPERATURE", str(defaults.llm_temperature))),
            llm_max_output_tokens=int(_get("LLM_MAX_OUTPUT_TOKENS", str(defaults.llm_max_output_tokens))),
            gemini_thinking_level=_optional(_get("GEMINI_THINKING_LEVEL", defaults.gemini_thinking_level)),
            llm_fault=_optional(_get("LLM_FAULT")),
            llm_recordings_dir=Path(_get("LLM_RECORDINGS_DIR", str(defaults.llm_recordings_dir))),
            llm_record_dir=Path(record_dir) if record_dir else None,
            attempt_timeout_s=float(_get("ATTEMPT_TIMEOUT_S", str(defaults.attempt_timeout_s))),
            ask_deadline_s=float(_get("ASK_DEADLINE_S", str(defaults.ask_deadline_s))),
            max_attempts=int(_get("MAX_ATTEMPTS", str(defaults.max_attempts))),
            backoff_base_s=float(_get("BACKOFF_BASE_S", str(defaults.backoff_base_s))),
            backoff_max_s=float(_get("BACKOFF_MAX_S", str(defaults.backoff_max_s))),
            max_retry_wait_s=float(_get("MAX_RETRY_WAIT_S", str(defaults.max_retry_wait_s))),
            repair_attempts=int(_get("REPAIR_ATTEMPTS", str(defaults.repair_attempts))),
            as_of=date.fromisoformat(as_of) if as_of else defaults.as_of,
            min_usable_calls=int(_get("MIN_USABLE_CALLS", str(defaults.min_usable_calls))),
            cta_url=str(_get("CTA_URL", defaults.cta_url)),
            utm_source=str(_get("UTM_SOURCE", defaults.utm_source)),
            utm_medium=str(_get("UTM_MEDIUM", defaults.utm_medium)),
            utm_campaign=str(_get("UTM_CAMPAIGN", defaults.utm_campaign)),
            teams_config=Path(_get("TEAMS_CONFIG", str(defaults.teams_config))),
            sources_config=Path(_get("SOURCES_CONFIG", str(defaults.sources_config))),
            data_dir=Path(_get("DATA_DIR", str(defaults.data_dir))),
            cache_dir=Path(_get("CACHE_DIR", str(defaults.cache_dir))),
            sample_folders=tuple(
                Path(folder.strip()) for folder in str(_get("SAMPLE_FOLDERS", "kit")).split(",") if folder.strip()
            ),
        )
