"""The LLM layer: the fake provider replays only what was recorded, and the client retries, falls back and repairs
within its limits (FR-25, NFR-01)."""

from __future__ import annotations

import os

import pytest
from pydantic import BaseModel

from app.llm import FakeProvider, LLMClient, LLMRequest, RecordingProvider, build_client
from app.llm.base import LLMProvider, LLMResult
from app.llm.errors import (
    LLMInvalidOutputError,
    LLMNoRecordingError,
    LLMNotConfiguredError,
    LLMRejectedError,
    LLMTransientError,
    LLMUnavailableError,
)
from app.llm.faults import FaultMode, with_faults

from .conftest import fast_settings


class Answer(BaseModel):
    summary: str
    count: int


def request(data: str = "<data>three rows</data>", step: str = "summary") -> LLMRequest:
    return LLMRequest(step=step, system="Summarise the data.", user=data, response_model=Answer)


def recorded_fake(model: str = "main") -> FakeProvider:
    fake = FakeProvider(model=model)
    fake.record(request(), Answer(summary="three rows", count=3))
    return fake


def client(fault: FaultMode | None = None, fallback: bool = True) -> tuple[LLMClient, list[float]]:
    primary, backup = recorded_fake("main"), recorded_fake("backup") if fallback else None
    if fault:
        primary, backup = with_faults(primary, backup, fault)
    sleeps: list[float] = []
    return LLMClient(primary, backup, fast_settings(), sleep=sleeps.append), sleeps


class Scripted(LLMProvider):
    """Raises the given errors in order, then answers like a recorded fake."""

    name = "scripted"
    model = "scripted-v1"

    def __init__(self, *errors: Exception) -> None:
        self.errors = list(errors)
        self.calls = 0

    def complete(self, req: LLMRequest) -> LLMResult:
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return recorded_fake().complete(req)


# ---------------------------------------------------------------- the fake provider


def test_nfr01_fake_replays_a_recorded_answer_as_validated_json():
    llm, _ = client()

    answer = llm.ask(request())

    assert answer.value == Answer(summary="three rows", count=3)
    assert answer.call.answered_by == "main"
    assert (answer.call.attempts, answer.call.repairs, answer.call.fallback_used) == (1, 0, False)


def test_fr25_fake_answers_nothing_for_a_request_it_has_not_recorded():
    llm, _ = client()

    with pytest.raises(LLMNoRecordingError) as raised:
        llm.ask(request(data="<data>other files</data>"))

    assert "summary" in raised.value.message  # it says which step had no recording
    assert raised.value.call is not None and raised.value.call.attempts == 1  # no pointless retries


def test_nfr01_live_answers_recorded_once_replay_offline(tmp_path):
    live = RecordingProvider(recorded_fake("live-model"), tmp_path)
    live.complete(request())

    offline = LLMClient(FakeProvider(tmp_path), None, fast_settings())

    assert offline.ask(request()).value.count == 3
    with pytest.raises(LLMNoRecordingError):
        offline.ask(request(data="<data>new files</data>"))


def test_fr25_fake_provider_from_settings_reads_the_recordings_directory(tmp_path):
    RecordingProvider(recorded_fake(), tmp_path).complete(request())

    llm = build_client(fast_settings(llm_recordings_dir=tmp_path))

    assert llm.ask(request()).value.summary == "three rows"


# ---------------------------------------------------------------- retries, fallback, repair


def test_fr25_transient_errors_are_retried_and_then_answered():
    llm, _ = client(FaultMode.TRANSIENT)

    answer = llm.ask(request())

    assert answer.value.count == 3
    assert (answer.call.attempts, answer.call.fallback_used) == (3, True)


def test_fr25_the_fallback_answers_when_the_main_model_is_down():
    llm, sleeps = client(FaultMode.PRIMARY_DOWN)

    answer = llm.ask(request())

    assert (answer.call.answered_by, answer.call.fallback_used, answer.call.attempts) == ("backup", True, 2)
    assert sleeps == []


def test_fr25_an_outage_of_both_models_is_reported_with_what_was_tried():
    llm, _ = client(FaultMode.OUTAGE)

    with pytest.raises(LLMUnavailableError) as raised:
        llm.ask(request())

    assert "fallback included" in raised.value.message
    assert raised.value.call.attempts == 3 and raised.value.call.error


def test_fr25_a_rejected_request_is_not_retried_and_does_not_fail_over():
    llm, _ = client(FaultMode.REJECTED)

    with pytest.raises(LLMRejectedError) as raised:
        llm.ask(request())

    assert (raised.value.call.attempts, raised.value.call.fallback_used) == (1, False)


def test_fr25_a_long_retry_after_fails_fast_instead_of_waiting():
    primary = Scripted(LLMTransientError("429 quota exceeded", retry_after_s=36))
    llm = LLMClient(primary, None, fast_settings())

    with pytest.raises(LLMUnavailableError):
        llm.ask(request())

    assert primary.calls == 1


def test_fr25_invalid_json_gets_one_repair_attempt():
    llm, _ = client(FaultMode.MALFORMED)

    answer = llm.ask(request())

    assert answer.value.count == 3
    assert answer.call.repairs == 1


def test_fr25_invalid_json_twice_fails_visibly():
    llm, _ = client(FaultMode.MALFORMED_ALWAYS)

    with pytest.raises(LLMInvalidOutputError) as raised:
        llm.ask(request())

    assert raised.value.call.repairs == 1


def test_fr25_the_repair_tells_the_model_what_was_wrong():
    seen: list[LLMRequest] = []

    class Capturing(LLMProvider):
        name, model = "capturing", "capturing-v1"

        def complete(self, req: LLMRequest) -> LLMResult:
            seen.append(req)
            return LLMResult(text='{"summary": "x"}' if len(seen) == 1 else '{"summary": "x", "count": 1}')

    LLMClient(Capturing(), None, fast_settings()).ask(request())

    assert seen[0].feedback is None
    assert "count" in seen[1].prompt and "schema validation" in seen[1].prompt


# ---------------------------------------------------------------- configuration


def test_fr25_the_real_model_without_a_key_is_reported_as_not_configured():
    with pytest.raises(LLMNotConfiguredError) as raised:
        build_client(fast_settings(llm_provider="gemini", gemini_api_key=None))

    assert "GEMINI_API_KEY" in raised.value.message


def test_fr25_a_fault_can_be_simulated_from_the_settings(tmp_path):
    RecordingProvider(recorded_fake(), tmp_path).complete(request())
    llm = build_client(fast_settings(llm_recordings_dir=tmp_path, llm_fault="primary_down"))

    assert llm.ask(request()).call.fallback_used is True


@pytest.mark.live
def test_fr25_live_gemini_answers_with_its_model_version():
    from app.config import Settings

    settings = Settings.from_env()
    if not settings.gemini_api_key or os.getenv("LLM_PROVIDER", "gemini") != "gemini":
        pytest.skip("needs GEMINI_API_KEY and LLM_PROVIDER=gemini")

    answer = build_client(settings).ask(
        LLMRequest(
            step="live_check",
            system="Answer in JSON. Count the items in the data.",
            user="<data>apple, pear, plum</data>",
            response_model=Answer,
        )
    )

    assert answer.value.count == 3
    assert answer.call.model_version


# ---------------------------------------------------------------- limits and records


def test_fr25_a_request_stops_when_its_time_budget_runs_out():
    ticks = iter(range(0, 1000, 4))  # every look at the clock moves it 4 seconds on
    primary = Scripted(LLMTransientError("busy"), LLMTransientError("busy"))
    llm = LLMClient(primary, None, fast_settings(ask_deadline_s=5.0), sleep=lambda _: None, clock=lambda: next(ticks))

    with pytest.raises(LLMUnavailableError):
        llm.ask(request())

    assert primary.calls == 1


def test_fr25_with_a_single_attempt_the_fallback_is_not_reported_as_used():
    primary, backup = with_faults(recorded_fake("main"), recorded_fake("backup"), FaultMode.PRIMARY_DOWN)
    llm = LLMClient(primary, backup, fast_settings(max_attempts=1))

    with pytest.raises(LLMUnavailableError) as raised:
        llm.ask(request())

    assert raised.value.call.fallback_used is False
    assert "fallback included" not in raised.value.message


def test_fr34_every_request_answered_or_failed_is_kept_for_the_run_record():
    llm, _ = client()

    llm.ask(request())
    with pytest.raises(LLMNoRecordingError):
        llm.ask(request(data="<data>other files</data>"))

    assert [call.step for call in llm.calls] == ["summary", "summary"]
    assert (llm.calls[0].error, bool(llm.calls[1].error)) == ("", True)


def test_fr25_recording_keys_are_safe_file_names():
    key = request(step="Voice of customer: calls/2").key

    assert key.startswith("voice_of_customer__calls_2-") and len(key.rsplit("-", 1)[1]) == 16


# ---------------------------------------------------------------- the Gemini provider, offline


def test_fr25_the_gemini_schema_inlines_references_and_drops_what_the_api_rejects():
    from pydantic import Field

    from app.llm.gemini import gemini_json_schema

    class Item(BaseModel):
        name: str = Field(min_length=1)

    class Items(BaseModel):
        items: list[Item]

    schema = gemini_json_schema(Items)

    assert "$ref" not in str(schema) and "minLength" not in str(schema)
    assert schema["properties"]["items"]["items"]["properties"]["name"]["type"] == "string"
    assert schema["propertyOrdering"] == ["items"]


def test_fr25_gemini_errors_become_retryable_or_not():
    import httpx
    from google.genai import errors as genai_errors

    from app.llm.gemini import _translate

    busy = genai_errors.APIError(503, {"error": {"message": "busy", "details": [{"retryDelay": "7s"}]}})
    bad_key = genai_errors.APIError(400, {"error": {"message": "API key not valid"}})

    assert isinstance(_translate(busy), LLMTransientError) and _translate(busy).retry_after_s == 7.0
    assert isinstance(_translate(bad_key), LLMRejectedError)
    assert isinstance(_translate(httpx.ReadTimeout("slow")), LLMTransientError)
    assert isinstance(_translate(ValueError("surprise")), LLMRejectedError)  # reported, never lost
