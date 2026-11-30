"""Approval requests: Ask PMM sends an amber claim to its owner with the claim, the exact sentence and its sources
(FR-24), the owner approves or rejects it in the approvals inbox (FR-30), and the claims the owner approved are the
only ones that stop blocking approval (FR-20).

This module stores the requests, one per claim and run, in its own table of the shared state file, so they and their
decisions survive a restart. `inbox` reads them all, `of_owners` keeps one owner's and `waiting` keeps those that
still wait on a decision; `decide` records the owner's decision once, even when two arrive at the same time;
`approved_check_ids` is where an approval reaches the email's checks. An approval names one check id, and a check's
id changes with any edit to its sentence, so an approved claim opens again as soon as its sentence is edited
(`CheckResult.blocking`). A rejection stands too: the same claim in the same sentence is never sent again in that run,
even from another place in the draft; a rewritten sentence is a new claim. A rewrite leaves the request for the old
sentence pending: nothing withdraws it until its run is approved, which closes it (`is_closed`). A rejection can say
why, or the wording its owner would accept, in one line (`note`, D-46); a table written before notes existed gets
the column added the first time it is opened, so its rows keep working. A claim whose owner matches no team, or is
the team that owns the app asking, can be neither sent nor decided: the team that writes the email would approve its
own claim (D-49, `no_team_reason`), so a request stored before that rule waits on no one.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import sqlite3
from collections.abc import Sequence
from contextlib import closing
from typing import Literal

from ..config import Settings
from ..contracts import ApprovalRequest, Check, CheckStatus, RunRecord, TeamsConfig
from . import runs, teams
from .store import connect

TABLE = "approval_requests"
_COLUMNS = (
    "id, run_id, check_id, claim, sentence, source_ids, owner_team, requested_by, status, created_at, decided_at, note"
)
NOTE_LIMIT = 200  # characters: a rejection's note is one line
CLOSED_WORDS = "Closed: the run was approved without this sentence, so nothing waits on this decision."
NO_TEAM_WORDS = "No team can approve this; rewrite it."  # a request stored before D-49 whose owner is no team
TEAMS_UNREADABLE = (
    "The teams configuration could not be read, so no claim can be sent for approval or decided now. Ask whoever runs "
    "the app."
)


class RejectedClaimError(ValueError):
    """Asking again for a claim its owner already rejected in the same sentence: only a rewrite goes on from there."""


def no_team_reason(owner: str, config: TeamsConfig, app: str) -> str:
    """Why a claim of the `app` whose owner (the brief's) is `owner` can be neither sent for approval nor decided, in
    plain words with what to do, or "" when a team other than the writer approves it (D-49). An owner that matches no
    team would leave the approval to the team that writes the email, and one that is the team owning the app is that
    team: either way the writer would approve its own claim. The brief's own owner wins over the sources
    configuration (FR-04), so a brief that names an owner of no team is fixed in the teams configuration, and one
    that names none in the sources configuration."""
    team, writer = teams.team_for_owner(owner, config), teams.app_owner(app, config)
    if team is not None and (writer is None or team.id != writer.id):
        return ""
    rewrite = "Rewrite the sentence so that it claims only what the brief approves"
    if team is not None:
        return (
            f"No team can approve this: the brief names {team.name}, the team that writes this email, as its owner, "
            f"and no team approves its own claims. {rewrite}, or name a different owner for the brief."
        )
    if owner.strip():
        return (
            f"No team can approve this: the brief's owner, {owner.strip()}, matches no team. {rewrite}, or add "
            f"{owner.strip()} to a team's owner names in config/teams.toml."
        )
    return f"No team can approve this: the brief names no owner. {rewrite}, or name its owner in config/sources.toml."


def request_approval(
    run_id: str,
    check: Check,
    sentence: str,
    source_ids: list[str],
    *,
    requested_by: str,
    settings: Settings,
    config: TeamsConfig | None = None,
) -> ApprovalRequest:
    """Store a request to the check's approver to approve one exact sentence, and return it. The claim is the check's
    span. Asking again for the same claim of the same run returns the request already made, pending or approved.
    Raises ValueError for a check that is not an amber claim, because only an amber claim waits on its owner; for a
    claim whose owner matches no team or is the team that owns the asking app, which no team may approve (D-49,
    `no_team_reason`; `config` is the teams configuration, read from `settings` when not given); and when the owner
    already rejected the same claim in the same sentence in this run, wherever the sentence now stands in the draft
    (`RejectedClaimError`): asking again never reopens a rejection; a rewritten sentence is a new claim."""
    if check.status is not CheckStatus.AMBER:
        raise ValueError("Only a claim waiting on its owner (amber) can be sent for approval.")
    reason = no_team_reason(check.approver, _teams(settings, config), requested_by)
    if reason:
        raise ValueError(reason)
    request = ApprovalRequest(
        id=hashlib.sha256(f"{run_id}\x1f{check.id}".encode()).hexdigest()[:16],
        run_id=run_id,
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
        rejected = connection.execute(  # the same words, maybe from another place in the draft (another check id)
            f"SELECT {_COLUMNS} FROM {TABLE} WHERE run_id = ? AND claim = ? AND sentence = ? AND status = 'rejected'",
            (run_id, request.claim, request.sentence),
        ).fetchone()
        if rejected is None:
            connection.execute(
                f"INSERT OR IGNORE INTO {TABLE} ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    request.id,
                    request.run_id,
                    request.check_id,
                    request.claim,
                    request.sentence,
                    json.dumps(request.source_ids),
                    request.owner_team,
                    request.requested_by,
                    request.status,
                    request.created_at.isoformat(),
                    None,
                    "",
                ),
            )
        row = rejected or connection.execute(f"SELECT {_COLUMNS} FROM {TABLE} WHERE id = ?", (request.id,)).fetchone()
    stored = _request(row)
    if stored.status == "rejected":
        raise RejectedClaimError(
            f"{decision_words(stored)}. Rewrite it or remove it: the new sentence is checked again and, if it still "
            "needs approval, can be sent again."
        )
    return stored


def decide(
    request_id: str,
    status: Literal["approved", "rejected"],
    settings: Settings,
    note: str = "",
    config: TeamsConfig | None = None,
) -> ApprovalRequest:
    """Record the owner's decision on a pending request, with its time, and return the request. Approving lets the
    claim's check through `approved_check_ids`; rejecting keeps it blocking, with the owner's `note`, if any: why, or
    the wording they would accept, kept as one line of at most `NOTE_LIMIT` characters (an approval keeps none). A
    decision stands: a request already decided raises ValueError, which says who decided what and when, and so does
    a closed one (`is_closed`), whose words no draft will send, and a pending one that no team may decide, stored
    before D-49 (`no_team_reason`; `config` as for `request_approval`). Raises KeyError for an unknown request.

    The update itself checks that the request is still pending, so of two decisions made at the same time (two tabs,
    two people) SQLite lets exactly one change the row, and the other finds it decided."""
    if status not in ("approved", "rejected"):
        raise ValueError("A request is either approved or rejected.")
    with closing(connect(settings)) as connection, connection:
        _create_table(connection)
        row = connection.execute(f"SELECT {_COLUMNS} FROM {TABLE} WHERE id = ?", (request_id,)).fetchone()
    if row is None:
        raise KeyError(f"There is no approval request {request_id!r}.")
    if is_closed(_request(row), _run(row["run_id"], settings)):
        raise ValueError(CLOSED_WORDS)
    if row["status"] == "pending":  # a decided one says who decided it, below
        reason = no_team_reason(row["owner_team"], _teams(settings, config), row["requested_by"])
        if reason:
            raise ValueError(reason)
    decided_at = dt.datetime.now(dt.UTC).isoformat()
    kept = " ".join(note.split())[:NOTE_LIMIT] if status == "rejected" else ""
    with closing(connect(settings)) as connection, connection:
        changed = connection.execute(
            f"UPDATE {TABLE} SET status = ?, decided_at = ?, note = ? WHERE id = ? AND status = 'pending'",
            (status, decided_at, kept, request_id),
        ).rowcount
        row = connection.execute(f"SELECT {_COLUMNS} FROM {TABLE} WHERE id = ?", (request_id,)).fetchone()
    request = _request(row)
    if not changed:
        raise ValueError(f"This request was already decided: {decision_words(request)}. A decision stands.")
    return request


def _teams(settings: Settings, config: TeamsConfig | None) -> TeamsConfig:
    """The teams configuration given, or read from the settings. Raises ValueError, in plain words, when it cannot be
    read: then no claim is sent or decided, rather than one the writer might approve."""
    try:
        return config or teams.load_teams(settings)
    except (OSError, ValueError) as error:  # a missing or unreadable file, bad TOML, or no team in it
        raise ValueError(TEAMS_UNREADABLE) from error


def inbox(settings: Settings) -> list[ApprovalRequest]:
    """Every request, the pending ones first, each group in the order it was asked in."""
    with closing(connect(settings)) as connection, connection:
        _create_table(connection)
        rows = connection.execute(  # rowid: the order they were asked in, when two share a time
            f"SELECT {_COLUMNS} FROM {TABLE} ORDER BY status != 'pending', created_at, rowid"
        ).fetchall()
    return [_request(row) for row in rows]


def waiting(requests: list[ApprovalRequest], settings: Settings) -> list[ApprovalRequest]:
    """Those of these requests that still wait on their owner's decision: pending, and not closed. What the inbox
    lists and what a count of approvals waiting on an owner must count."""
    pending = [request for request in requests if request.status == "pending"]
    run_of = {run_id: _run(run_id, settings) for run_id in {request.run_id for request in pending}}
    return [request for request in pending if not is_closed(request, run_of[request.run_id])]


def is_closed(request: ApprovalRequest, run: RunRecord | None) -> bool:
    """Whether a request is still pending in a run that was approved without it: the approved draft did not hold its
    sentence (rewritten or removed), so its words will never be sent and approving them would approve nothing."""
    return request.status == "pending" and run is not None and run.approved_at is not None


def of_owners(requests: list[ApprovalRequest], owners: Sequence[str]) -> list[ApprovalRequest]:
    """The requests whose owner contains one of these names, ignoring case: the rule by which an owner named in an
    asset maps to a team (FR-29), so "PMM" keeps the requests for "PMM Nordics". No name, or only empty ones, keeps
    every request."""
    names = [name.strip().casefold() for name in owners if name.strip()]
    if not names:
        return list(requests)
    return [request for request in requests if any(name in request.owner_team.casefold() for name in names)]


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
    is approved until the owner decides in the inbox (FR-30)."""
    return approved_ids(requests_for_run(run_id, settings))


def approved_ids(requests: list[ApprovalRequest]) -> frozenset[str]:
    """The check ids among these requests whose claim its owner approved, for a caller that already holds them."""
    return frozenset(request.check_id for request in requests if request.status == "approved")


def decision_words(request: ApprovalRequest) -> str:
    """The owner's decision in plain words: "PMM approved this sentence on 1 December 2026 at 09:05 UTC"."""
    owner = request.owner_team or "The brief's owner"
    when = f" on {when_words(request.decided_at)}" if request.decided_at else ""
    return f"{owner} {request.status} this sentence{when}"


def when_words(moment: dt.datetime) -> str:
    """A moment as the screens say it, in UTC: "1 December 2026 at 09:05 UTC"."""
    utc = moment.astimezone(dt.UTC)
    return f"{utc.day} {utc:%B %Y at %H:%M} UTC"


def _run(run_id: str, settings: Settings) -> RunRecord | None:
    """The record of the run a request belongs to, or None when the run is not stored."""
    pack = runs.load_pack(run_id, settings)
    return pack.run if pack else None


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
            decided_at TEXT,
            note TEXT NOT NULL DEFAULT ''
        )"""
    )
    columns = {row["name"] for row in connection.execute(f"PRAGMA table_info({TABLE})")}
    if "note" not in columns:  # a table written before rejections had notes (D-46): its rows keep working
        connection.execute(f"ALTER TABLE {TABLE} ADD COLUMN note TEXT NOT NULL DEFAULT ''")


def _request(row: sqlite3.Row) -> ApprovalRequest:
    return ApprovalRequest(
        id=row["id"],
        run_id=row["run_id"],
        check_id=row["check_id"],
        claim=row["claim"],
        sentence=row["sentence"],
        source_ids=json.loads(row["source_ids"]),
        owner_team=row["owner_team"],
        requested_by=row["requested_by"],
        status=row["status"],
        created_at=dt.datetime.fromisoformat(row["created_at"]),
        decided_at=dt.datetime.fromisoformat(row["decided_at"]) if row["decided_at"] else None,
        note=row["note"] or "",
    )
