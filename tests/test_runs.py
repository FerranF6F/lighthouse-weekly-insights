"""Run records (FR-34): a run's review pack and record are stored, reloaded, replaced by a later version of the same
run, and completed by the owner's approval with the minutes from draft ready to approval."""

from __future__ import annotations

import datetime as dt

import pytest

from app.contracts import ModelCall, OwnerEdit, ReviewPack, RunRecord
from app.marketing_os.runs import load_pack, recent_packs, record_approval, save_pack

from .conftest import KIT_AS_OF, fast_settings

READY = dt.datetime(2026, 11, 27, 9, 0, tzinfo=dt.UTC)


def pack(run_id: str = "run1", **record: object) -> ReviewPack:
    run = RunRecord(run_id=run_id, started_at=READY - dt.timedelta(seconds=40), as_of=KIT_AS_OF, **record)
    return ReviewPack(run=run, banners=["first version"])


def test_fr34_a_stored_pack_comes_back_with_its_record(tmp_path):
    settings = fast_settings(data_dir=tmp_path)
    call = ModelCall(step="draft", provider="gemini", model="main", answered_by="main", attempts=2, latency_ms=900)
    stored = pack(model_calls=[call], checks_by_status={"green": 3, "red": 0}, draft_ready_at=READY)

    save_pack(stored, settings)

    assert load_pack("run1", settings) == stored
    assert load_pack("another run", settings) is None


def test_fr34_saving_the_same_run_again_replaces_it(tmp_path):
    settings = fast_settings(data_dir=tmp_path)
    save_pack(pack(), settings)
    later = pack().model_copy(update={"banners": ["second version"]})

    save_pack(later, settings)

    assert load_pack("run1", settings) == later


def test_fr34_the_approval_records_the_edits_the_time_and_the_minutes_from_draft_ready(tmp_path):
    settings = fast_settings(data_dir=tmp_path)
    save_pack(pack(draft_ready_at=READY), settings)
    edits = [OwnerEdit(part="body", index=2, before="Old sentence.", after="New sentence.")]
    approved_at = READY + dt.timedelta(minutes=2, seconds=30)

    record = record_approval("run1", edits, approved_at, settings)

    assert (record.owner_edits, record.approved_at, record.minutes_to_approval) == (edits, approved_at, 2.5)
    assert load_pack("run1", settings).run == record  # stored with the pack, so a reload shows it


def test_fr34_a_local_approval_time_is_compared_with_a_utc_draft_time_correctly(tmp_path):
    settings = fast_settings(data_dir=tmp_path)
    save_pack(pack(draft_ready_at=READY), settings)
    local = (READY + dt.timedelta(minutes=3)).astimezone().replace(tzinfo=None)  # what datetime.now() gives

    record = record_approval("run1", [], local, settings)

    assert record.minutes_to_approval == 3.0
    assert record.approved_at == READY + dt.timedelta(minutes=3) and record.approved_at.utcoffset() == dt.timedelta(0)
    assert load_pack("run1", settings).run.approved_at.utcoffset() == dt.timedelta(0)  # stored in UTC too


def test_fr34_approving_a_run_without_a_draft_records_no_minutes(tmp_path):
    settings = fast_settings(data_dir=tmp_path)
    save_pack(pack(), settings)

    assert record_approval("run1", [], READY, settings).minutes_to_approval is None


def test_fr34_approving_an_unknown_run_raises_key_error(tmp_path):
    with pytest.raises(KeyError):
        record_approval("no such run", [], READY, fast_settings(data_dir=tmp_path))


def test_fr34_recent_packs_come_newest_first_and_stop_at_the_limit(tmp_path):
    settings = fast_settings(data_dir=tmp_path)
    for run_id, hours in [("old", 0), ("new", 2), ("middle", 1)]:  # saved out of order
        started = READY + dt.timedelta(hours=hours)
        save_pack(
            pack(run_id).model_copy(update={"run": pack(run_id).run.model_copy(update={"started_at": started})}),
            settings,
        )

    assert [p.run.run_id for p in recent_packs(settings)] == ["new", "middle", "old"]
    assert [p.run.run_id for p in recent_packs(settings, limit=1)] == ["new"]
    assert recent_packs(fast_settings(data_dir=tmp_path / "empty")) == []
