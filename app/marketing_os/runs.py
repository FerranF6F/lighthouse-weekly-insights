"""Run records: every run of the email app is kept, with its review pack, so that the owner's screen can be
reloaded and the record can show whether the app is working (FR-34).

Interface fixed by the lead before wave 3. W3.1 implements it; W3.2 calls `load_pack` and `record_approval` and does
not edit this file.

One table in the shared state file (`store.py`): one row per run, holding the run record and the whole review pack
as JSON. The record is also kept on its own, so that later screens can read the records without the packs.
"""

from __future__ import annotations

import datetime as dt
import sqlite3
from contextlib import closing

from ..config import Settings
from ..contracts import OwnerEdit, ReviewPack, RunRecord
from .store import connect

EMAIL_APP = "weekly_email"  # the app whose runs this module stores, by its id in the teams configuration

_TABLE = """CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    record TEXT NOT NULL,
    pack TEXT NOT NULL
)"""


def save_pack(pack: ReviewPack, settings: Settings) -> None:
    """Store the pack and its run record under the pack's run id, replacing an earlier version of the same run
    (after another angle is drafted, for example)."""
    with closing(connect(settings)) as connection, connection:
        connection.execute(_TABLE)
        connection.execute(
            "INSERT INTO runs (run_id, started_at, record, pack) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (run_id) DO UPDATE SET record = excluded.record, pack = excluded.pack",
            (pack.run.run_id, pack.run.started_at.isoformat(), pack.run.model_dump_json(), pack.model_dump_json()),
        )


def load_pack(run_id: str, settings: Settings) -> ReviewPack | None:
    """The latest stored pack of this run, or None when there is no such run."""
    with closing(connect(settings)) as connection:
        connection.execute(_TABLE)
        row: sqlite3.Row | None = connection.execute("SELECT pack FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    return ReviewPack.model_validate_json(row["pack"]) if row else None


def recent_packs(settings: Settings, limit: int = 20) -> list[ReviewPack]:
    """The latest stored packs, newest run first: what My work, the sources page and the signals page read (FR-27,
    FR-28, FR-29). Added by the lead before wave 4, so that no wave-4 task edits this file."""
    with closing(connect(settings)) as connection:
        connection.execute(_TABLE)
        rows = connection.execute(
            "SELECT pack FROM runs ORDER BY started_at DESC, run_id DESC LIMIT ?", (max(limit, 0),)
        ).fetchall()
    return [ReviewPack.model_validate_json(row["pack"]) for row in rows]


def record_approval(run_id: str, edits: list[OwnerEdit], approved_at: dt.datetime, settings: Settings) -> RunRecord:
    """Record the owner's approval: what they changed compared with the generated draft, the time, and the minutes
    from draft ready to approval (FR-23, FR-34). Returns the updated record. Raises KeyError for an unknown run."""
    pack = load_pack(run_id, settings)
    if pack is None:
        raise KeyError(f"There is no run {run_id!r} to approve.")
    ready, approved = pack.run.draft_ready_at, _utc(approved_at)
    minutes = None if ready is None else round((approved - _utc(ready)).total_seconds() / 60, 2)
    record = pack.run.model_copy(
        update={"owner_edits": list(edits), "approved_at": approved, "minutes_to_approval": minutes}
    )
    save_pack(pack.model_copy(update={"run": record}), settings)
    return record


def _utc(moment: dt.datetime) -> dt.datetime:
    """The moment in UTC. A time without a time zone is read as this machine's local time, which is what
    `datetime.now()` gives, so a local approval time and a UTC draft time still give the right minutes."""
    return moment.astimezone(dt.UTC)
