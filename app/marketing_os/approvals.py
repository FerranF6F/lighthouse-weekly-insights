"""Approval requests: Ask PMM sends an amber claim to its owner with the claim, the exact sentence and its sources
(FR-24), and the claims the owner approved are the only ones that stop blocking approval (FR-20).

This module stores the requests, one per claim and run, in its own table of the shared state file, and records the
owner's decision on one (`decide`). W4.3 adds the owner's inbox (FR-30), which calls `decide`; `approved_check_ids`
is where an approval reaches the email's checks. An approval names one check id, and a check's
id changes with any edit to its sentence, so an approved claim opens again as soon as its sentence is edited
(`CheckResult.blocking`).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import sqlite3
from contextlib import closing
from typing import Literal

from ..config import Settings
from ..contracts import ApprovalRequest, Check, CheckStatus
from .store import connect

TABLE = "approval_requests"
_COLUMNS = "id, run_id, check_id, claim, sentence, source_ids, owner_team, requested_by, status, created_at, decided_at"


def request_approval(
    run_id: str, check: Check, sentence: str, source_ids: list[str], *, requested_by: str, settings: Settings
) -> ApprovalRequest:
    """Store a request to the check's approver to approve one exact sentence, and return it. The claim is the check's
    span. Asking again for the same claim of the same run returns the request already made, whatever its status: after
    a rejection the sentence has to change, which makes it a new claim. Raises ValueError for a check that is not an
    amber claim, because only an amber claim waits on its owner."""
    if check.status is not CheckStatus.AMBER:
        raise ValueError("Only a claim waiting on its owner (amber) can be sent for approval.")
    request = ApprovalRequest(
        id=hashlib.sha256(f"{run_id}\x1f{check.id}".encode()).hexdigest()[:16],
        check_id=check.id,
        claim=check.span or sentence,
        sentence=sentence,
        source_ids=source_ids,
        owner_team=check.approver,  # as the brief names its owner; "" when it names none
        requested_by=requested_by,
        created_at=dt.datetime.now(dt.UTC),
    )
    with closing(connect(settings)) as connection, connection:
        _create_table(connection)
        connection.execute(
            f"INSERT OR IGNORE INTO {TABLE} ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                request.id,
                run_id,
                request.check_id,
                request.claim,
                request.sentence,
                json.dumps(request.source_ids),
                request.owner_team,
                request.requested_by,
                request.status,
                request.created_at.isoformat(),
                None,
            ),
        )
        row = connection.execute(f"SELECT {_COLUMNS} FROM {TABLE} WHERE id = ?", (request.id,)).fetchone()
    return _request(row)


def decide(request_id: str, status: Literal["approved", "rejected"], settings: Settings) -> ApprovalRequest:
    """Record the owner's decision on a pending request, with its time, and return the request. Approving lets the
    claim's check through `approved_check_ids`; rejecting keeps it blocking. A decision stands: a request already
    decided raises ValueError (after a rejection the sentence has to change, which makes a new claim). Raises
    KeyError for an unknown request."""
    if status not in ("approved", "rejected"):
        raise ValueError("A request is either approved or rejected.")
    with closing(connect(settings)) as connection, connection:
        _create_table(connection)
        row = connection.execute(f"SELECT {_COLUMNS} FROM {TABLE} WHERE id = ?", (request_id,)).fetchone()
        if row is None:
            raise KeyError(f"There is no approval request {request_id!r}.")
        if row["status"] != "pending":
            raise ValueError(f"This request was already {row['status']}.")
        decided_at = dt.datetime.now(dt.UTC).isoformat()
        connection.execute(
            f"UPDATE {TABLE} SET status = ?, decided_at = ? WHERE id = ?", (status, decided_at, request_id)
        )
        row = connection.execute(f"SELECT {_COLUMNS} FROM {TABLE} WHERE id = ?", (request_id,)).fetchone()
    return _request(row)


def requests_for_run(run_id: str, settings: Settings) -> list[ApprovalRequest]:
    """Every request made for this run, oldest first."""
    with closing(connect(settings)) as connection, connection:
        _create_table(connection)
        rows = connection.execute(
            f"SELECT {_COLUMNS} FROM {TABLE} WHERE run_id = ? ORDER BY created_at, id", (run_id,)
        ).fetchall()
    return [_request(row) for row in rows]


def approved_check_ids(run_id: str, settings: Settings) -> frozenset[str]:
    """The check ids of this run whose claim its owner approved: what `CheckResult.blocking` lets through. Nothing
    is approved until the owner decides in the inbox (W4.3, FR-30)."""
    return approved_ids(requests_for_run(run_id, settings))


def approved_ids(requests: list[ApprovalRequest]) -> frozenset[str]:
    """The check ids among these requests whose claim its owner approved, for a caller that already holds them."""
    return frozenset(request.check_id for request in requests if request.status == "approved")


def _create_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        f"""CREATE TABLE IF NOT EXISTS {TABLE} (
            id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL,
            check_id TEXT NOT NULL,
            claim TEXT NOT NULL,
            sentence TEXT NOT NULL,
            source_ids TEXT NOT NULL,
            owner_team TEXT NOT NULL,
            requested_by TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            decided_at TEXT
        )"""
    )


def _request(row: sqlite3.Row) -> ApprovalRequest:
    return ApprovalRequest(
        id=row["id"],
        check_id=row["check_id"],
        claim=row["claim"],
        sentence=row["sentence"],
        source_ids=json.loads(row["source_ids"]),
        owner_team=row["owner_team"],
        requested_by=row["requested_by"],
        status=row["status"],
        created_at=dt.datetime.fromisoformat(row["created_at"]),
        decided_at=dt.datetime.fromisoformat(row["decided_at"]) if row["decided_at"] else None,
    )
