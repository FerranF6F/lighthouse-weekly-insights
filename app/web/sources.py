"""Sources and signals (FR-04, FR-28, FR-29): the JSON API the pages read, in the shapes of docs/design.md, "Wave 4:
screens and API".

`/api/sources` gives every source of the latest run of each app (`app.marketing_os.sources`), the same for every team
(D-05), with its status in plain words; `/api/signals` gives the remembered signals (`app.marketing_os.signals`),
routed with the teams configuration read on every request: the selected team's own first, then those it sees for
information, and how many each team owns. Without `team`, the email app's owner team is selected; a team the
configuration does not hold is refused in plain words.
"""

from __future__ import annotations

import datetime as dt
import logging
from typing import Any

from fastapi import APIRouter, HTTPException

from ..config import Settings
from ..contracts import Freshness, SignalKind, SourceInfo, Team, TeamsConfig
from ..knowledge.dates import next_review, spoken
from ..marketing_os import teams
from ..marketing_os.signals import Remembered, counts, remembered, routed, seen_by
from ..marketing_os.sources import LatestSource, latest_sources

EMAIL_APP = "weekly_email"  # the app whose owner team is selected when a route names none
KIND_WORDS = {
    SignalKind.SOURCE_OVERDUE: "A source is overdue for review",
    SignalKind.PRODUCT_FACT_NOT_IN_BRIEF: "A product fact is missing from the brief",
    SignalKind.FIELD_CONTRADICTION: "Customers contradict the brief",
    SignalKind.REP_ISSUE: "A rep said something not allowed or wrong",
    SignalKind.OUTDATED_ANSWERS: "Rep answers are out of date",
    SignalKind.ACTION_REQUEST: "A reply asks for an action",
}

log = logging.getLogger(__name__)


def routes(settings: Settings) -> APIRouter:
    """The routes of this module, on the given settings."""
    router = APIRouter()

    @router.get("/api/sources")
    def sources(team: str = "") -> dict[str, Any]:
        """Every source of the latest run of each app, needing attention first, and the latest date their freshness
        was computed on (the configured "as of" date before any run)."""
        config = teams_config(settings)
        selected_team(team, config)  # the list is every team's; an unknown team is still refused
        latest = latest_sources(settings)
        as_of = max((entry.as_of for entry in latest), default=settings.as_of)
        return {"as_of": as_of.isoformat(), "sources": [source_view(entry, config) for entry in latest]}

    @router.get("/api/signals")
    def signals(team: str = "") -> dict[str, Any]:
        """The selected team's signals, then those it sees for information, and how many each team owns."""
        config = teams_config(settings)
        chosen = selected_team(team, config)
        items = routed(remembered(settings), config)
        read = [entry.source for entry in latest_sources(settings)]  # which apps read each source, for information
        views = [signal_view(item, information, config) for item, information in seen_by(chosen, items, read)]
        return {"signals": views, "counts": counts(items, config)}

    return router


def teams_config(settings: Settings) -> TeamsConfig:
    """The teams configuration, or an HTTP 500 that says in plain words it could not be read. Where the file is, and
    why it failed, go to the log, not to the screen."""
    try:
        return teams.load_teams(settings)
    except (OSError, ValueError) as error:  # a missing or unreadable file, bad TOML, or no team in it
        log.exception("The teams configuration %s could not be read.", settings.teams_config)
        raise HTTPException(500, "The teams configuration could not be read, so no team can be shown.") from error


def selected_team(team_id: str, config: TeamsConfig) -> Team:
    """The team a route was asked for, or the email app's owner team (the first team when the app has no owner) when
    none is named. Raises an HTTP 404 in plain words for a team the configuration does not hold."""
    if not team_id.strip():
        return teams.app_owner(EMAIL_APP, config) or config.teams[0]
    team = teams.team_by_id(team_id.strip(), config)
    if team is None:
        raise HTTPException(404, f'There is no team "{team_id}". Pick a team from the "View as" list.')
    return team


# ---------------------------------------------------------------- sources


def source_view(entry: LatestSource, config: TeamsConfig) -> dict[str, Any]:
    """One source as the sources page shows it: its owner and the owner's team ("" when it matches none), its
    status in plain words, and the names of the apps that read it; an app the teams configuration does not name is
    shown by its id, with a note."""
    source = entry.source
    team = teams.team_for_owner(source.owner, config)
    review = next_review(source.last_updated, source.review_rhythm) if _reviewable(source, entry.as_of) else None
    apps = {app.id: app.name for app in config.apps}
    return {
        "role": source.role.value,
        "file_name": source.file_name,
        "title": source.title,
        "version": source.version,
        "last_updated": source.last_updated.isoformat() if source.last_updated else None,
        "owner": source.owner,
        "owner_team": team.id if team else "",
        "owner_team_name": team.name if team else "",
        "owner_from": source.owner_from,
        "review_rhythm": source.review_rhythm,
        "status": source.status.value,
        "status_words": status_words(source, review),
        "next_review": review.isoformat() if review else None,
        "notes": source.notes,
        "used_by": [apps.get(app, f"{app} (an app the teams configuration does not name)") for app in source.used_by],
        "run_id": entry.run_id,
    }


def _reviewable(source: SourceInfo, as_of: dt.date) -> bool:
    """Whether the source has a next review: a last update not after the "as of" date and a rhythm code read."""
    return source.last_updated is not None and source.review_rhythm != "" and source.last_updated <= as_of


def status_words(source: SourceInfo, review: dt.date | None) -> str:
    """The source's status as a person says it: when its review is or was due, or why code cannot tell."""
    if review is not None and source.status is Freshness.OVERDUE:
        return f"Overdue: its {source.review_rhythm} review was due on {spoken(review)}."
    if review is not None and source.status is Freshness.DUE:
        return f"Due: its {source.review_rhythm} review is due on {spoken(review)}."
    if review is not None and source.status is Freshness.CURRENT:
        return f"Current: its next {source.review_rhythm} review is on {spoken(review)}."
    missing = [
        "no date of its last update could be read" if source.last_updated is None else "",
        "no review rhythm is stated or configured" if not source.review_rhythm else "",
    ]
    if not any(missing):
        return "Unknown: its last update is later than the date the app checks against."
    return "Unknown: " + " and ".join(reason for reason in missing if reason) + "."


# ---------------------------------------------------------------- signals


def signal_view(item: Remembered, for_information: bool, config: TeamsConfig) -> dict[str, Any]:
    """One routed signal as the signals page shows it, with the file each piece of evidence comes from."""
    signal = item.signal
    owner = teams.team_by_id(signal.owner_team, config)
    return {
        "key": signal.key,
        "kind": signal.kind.value,
        "kind_words": KIND_WORDS[signal.kind],
        "title": signal.title,
        "severity": signal.severity,
        "owner_team": signal.owner_team,
        "owner_team_name": owner.name if owner else "",
        "for_information": for_information,
        "note": item.note,
        "evidence": [
            {"ref": evidence.ref, "quote": evidence.quote, "source_file": item.files.get(evidence.ref, "")}
            for evidence in signal.evidence
        ],
        "source_file": signal.source_file,
        "count": signal.count,
        "first_seen": item.first_seen.isoformat(),
        "last_seen": signal.last_seen.isoformat() if signal.last_seen else None,
        "run_id": item.run_id,
    }
