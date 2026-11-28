"""Run records: every run of the email app is kept, with its review pack, so that the owner's screen can be
reloaded and the record can show whether the app is working (FR-34).

Interface fixed by the lead before wave 3. W3.1 implements it; W3.2 calls `load_pack` and `record_approval` and does
not edit this file.
"""

from __future__ import annotations

import datetime as dt

from ..config import Settings
from ..contracts import OwnerEdit, ReviewPack, RunRecord


def save_pack(pack: ReviewPack, settings: Settings) -> None:
    """Store the pack and its run record under the pack's run id, replacing an earlier version of the same run
    (after another angle is drafted, for example)."""
    raise NotImplementedError("W3.1")


def load_pack(run_id: str, settings: Settings) -> ReviewPack | None:
    """The latest stored pack of this run, or None when there is no such run."""
    raise NotImplementedError("W3.1")


def record_approval(run_id: str, edits: list[OwnerEdit], approved_at: dt.datetime, settings: Settings) -> RunRecord:
    """Record the owner's approval: what they changed compared with the generated draft, the time, and the minutes
    from draft ready to approval (FR-23, FR-34). Returns the updated record. Raises KeyError for an unknown run."""
    raise NotImplementedError("W3.1")
