"""The Marketing OS · signals: what needs action, routed to one owner team and remembered across runs (FR-29).

Each run's signals are stored once the run is saved, in one table of the shared state file (`store.py`), one row per
signal and run. A signal keeps its key from one run to the next (`Signal.create`), so a signal seen again is another
row of the same key: its count is the number of runs that saw it, and its first and last seen dates are theirs. A run
stored again (after another angle is drafted, for example) replaces its own rows, so it counts once. The day a run
sees a signal is the run's "as of" date: the app's today, set in configuration so that tests and demos give the same
dates.

Routing is computed when signals are read, from the routing table of the teams configuration, so a change to the
configuration re-routes every remembered signal and a run never fails on it. "source_owner" and "brief_owner" send a
signal to the team of the owner its source names, "app_owner" to the team that owns the app that raised it, and any
other value names a team. An owner that matches no team, or a source that names none, goes to the app's owner team
(the first team of the configuration when no team owns the app) with a note that says so: the app never guesses an
owner, and every signal has one owner team. A team also sees, for information, the signals about the
sources its apps read, as the latest sources say (`sources.py`).
"""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, field, replace

from ..config import Settings
from ..contracts import AssetRole, ReviewPack, Signal, SourceInfo, Team, TeamsConfig
from .store import connect
from .teams import app_owner, default_team, team_by_id, team_for_owner

_TABLE = """CREATE TABLE IF NOT EXISTS signal_sightings (
    key TEXT NOT NULL,
    run_id TEXT NOT NULL,
    app TEXT NOT NULL,
    seen_on TEXT NOT NULL,
    started_at TEXT NOT NULL,
    signal TEXT NOT NULL,
    files TEXT NOT NULL,
    PRIMARY KEY (key, run_id)
)"""
_SEVERITY = ("high", "medium", "low")  # the order a list shows them in
BY_SOURCE_OWNER = {"source_owner", "brief_owner"}  # routing values resolved through the owner the source names


@dataclass(frozen=True)
class Remembered:
    """A signal as the latest run that saw it raised it, with how often and when it was seen and, once routed, its
    owner team and the note that says why routing fell back, if it did."""

    signal: Signal  # its count and last-seen date filled in; its owner team once routed
    app: str  # the app whose run raised it
    run_id: str  # the latest run that saw it
    first_seen: dt.date
    files: dict[str, str] = field(default_factory=dict)  # the file each evidence ref points to, "" when code can't tell
    note: str = ""


# ---------------------------------------------------------------- remembered across runs


def remember_signals(pack: ReviewPack, app: str, settings: Settings) -> None:
    """Store the run's signals as seen by this run of the app, replacing what an earlier save of the run stored."""
    find = _file_finder(pack)
    rows = [
        (
            signal.key,
            pack.run.run_id,
            app,
            pack.run.as_of.isoformat(),
            pack.run.started_at.isoformat(),
            signal.model_dump_json(),
            json.dumps({item.ref: find(item.ref) for item in signal.evidence}),
        )
        for signal in pack.signals
    ]
    with closing(connect(settings)) as connection, connection:
        connection.execute(_TABLE)
        connection.execute("DELETE FROM signal_sightings WHERE run_id = ?", (pack.run.run_id,))
        # OR REPLACE: a run that raises one signal twice (the same kind and evidence) sees it once
        connection.executemany("INSERT OR REPLACE INTO signal_sightings VALUES (?, ?, ?, ?, ?, ?, ?)", rows)


def remembered(settings: Settings) -> list[Remembered]:
    """Every signal ever stored, once, as the latest run that saw it raised it: the latest run's signals first, then
    by severity and title. Not routed yet (`routed`)."""
    with closing(connect(settings)) as connection:
        connection.execute(_TABLE)
        rows = connection.execute("SELECT * FROM signal_sightings ORDER BY started_at, run_id").fetchall()
    sightings: dict[str, list[sqlite3.Row]] = {}  # key -> its rows, oldest first
    for row in rows:
        sightings.setdefault(row["key"], []).append(row)
    items = [_from_sightings(seen) for seen in sightings.values()]
    started = {key: seen[-1]["started_at"] for key, seen in sightings.items()}
    by_weight = sorted(items, key=lambda item: (_SEVERITY.index(item.signal.severity), item.signal.title))
    return sorted(by_weight, key=lambda item: started[item.signal.key], reverse=True)  # stable: ties keep by_weight


def _from_sightings(seen: list[sqlite3.Row]) -> Remembered:
    """One signal from its sightings, oldest first: the latest gives what it says, all of them how often and when."""
    latest = seen[-1]
    days = [dt.date.fromisoformat(row["seen_on"]) for row in seen]
    signal = Signal.model_validate_json(latest["signal"]).model_copy(
        update={"count": len(seen), "last_seen": max(days)}
    )
    return Remembered(signal, latest["app"], latest["run_id"], min(days), json.loads(latest["files"]))


def _file_finder(pack: ReviewPack) -> Callable[[str], str]:
    """The file an evidence ref points to, or "" when code cannot tell. An overdue call file is named by its name; a
    section or a transcript names its file by the file's key ("<key>#4"); an exported call, a proof point or a key
    message, and an asset role (the evidence of another overdue source) name a role, whose file is the run's one
    source of that role: the call's, or the brief."""
    by_key = {digest[:8]: name for name, digest in pack.run.asset_files.items()}
    files: dict[AssetRole, list[str]] = {}
    for source in pack.sources:
        files.setdefault(source.role, []).append(source.file_name)
    role_of: dict[str, AssetRole] = {role.value: role for role in AssetRole}
    if pack.knowledge is not None:
        claims = [*pack.knowledge.claims.proof_points, *pack.knowledge.claims.key_messages]
        role_of |= {claim.id: AssetRole.BRIEF for claim in claims}
    role_of |= {text.id: text.role for text in pack.source_texts if text.kind == "call" and text.role}

    def find(ref: str) -> str:
        if ref in pack.run.asset_files:  # a file named by its name: an overdue call file
            return ref
        key, hashed, _ = ref.partition("#")
        if hashed and key in by_key:
            return by_key[key]
        named = files.get(role_of[ref], []) if ref in role_of else []
        return named[0] if len(named) == 1 else ""

    return find


# ---------------------------------------------------------------- routed to teams


def routed(items: list[Remembered], config: TeamsConfig) -> list[Remembered]:
    """The signals with their owner team from the routing table, and a note wherever routing fell back."""
    return [_route(item, config) for item in items]


def _route(item: Remembered, config: TeamsConfig) -> Remembered:
    """One owner team for the signal, always (FR-29). When the rule finds no team, the team that owns the app that
    raised it takes the signal, or the first team of the configuration when no team owns the app (`default_team`),
    and the note says why."""
    rule = config.routing.get(item.signal.kind.value, "")
    team: Team | None = None
    why = ""  # why the rule found no team
    if rule in BY_SOURCE_OWNER:
        named = item.signal.source_owner
        team = team_for_owner(named, config)
        why = f'The owner its source names, "{named}", matches no team' if named else "Its source names no owner"
    elif rule != "app_owner":
        team = team_by_id(rule, config)
        why = f'The routing names "{rule}", which is no team' if rule else "The routing names no owner for this kind"
    note = ""
    if team is None:  # the app's owner team: by the rule, or because the rule found no team
        team = default_team(item.app, config)
        app = next((app.name for app in config.apps if app.id == item.app), item.app)
        if app_owner(item.app, config) is not None:
            note = f"{why}, so it goes to {team.name}, the team that owns {app}." if why else ""
        else:
            reasons = f"{why}, and no team owns {app}" if why else f"No team owns {app}, the app that raised it"
            note = f"{reasons}, so it goes to {team.name}, the first team of the teams configuration."
    signal = item.signal.model_copy(update={"owner_team": team.id})
    return replace(item, signal=signal, note=note)


def seen_by(team: Team, items: list[Remembered], sources: list[SourceInfo]) -> list[tuple[Remembered, bool]]:
    """What a team sees of the routed signals, each with whether it is for information: its own signals first, then
    those about a source that an app it sees reads, by the `used_by` of the latest sources (`sources.py`). A signal
    about no one source, such as outdated answers from two call files, is shown to the teams that see the app that
    raised it; one about a source no app reads any more, only to its owner."""
    used_by = {source.file_name: source.used_by for source in sources}

    def read_by_its_apps(item: Remembered) -> bool:
        file = item.signal.source_file
        return any(app in team.apps for app in (used_by.get(file, []) if file else [item.app]))

    own = [item for item in items if item.signal.owner_team == team.id]
    shown = [item for item in items if item not in own and read_by_its_apps(item)]
    return [(item, False) for item in own] + [(item, True) for item in shown]


def counts(items: list[Remembered], config: TeamsConfig) -> dict[str, int]:
    """How many of the routed signals each team owns, every team of the configuration included."""
    return {team.id: sum(item.signal.owner_team == team.id for item in items) for team in config.teams}
