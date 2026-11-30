"""The email app's emails (FR-22, FR-23, D-43, D-44): the Emails list and an approved email's export, seen again.

`/api/emails` lists one email per week and audience, the week being Monday to Sunday of a run's "as of" date: the
latest approved run of that week and audience, the one that counts, or, when none is approved, its latest run, not
approved. The week's other runs are its other versions, each saying where it stands: an earlier approved one, the
version approved after it; a run not approved and started after the one that counts, that it is in progress (it opens
as any run does); any other run, that it was not approved. Nothing is deleted. Each email says when
and by which team it was approved: the team that owns the email app, the only one that can approve it. `this_week`
tells the page whether the current week (of the server's "as of" date) already has an approved email for the latest
run's audience, so starting a new one can say so first; the page computes no weeks. `/api/runs/{id}/export`
gives an approved run's export again, rebuilt the way approval built it: the stored draft with the owner's edits that
the run record keeps (`owner_edits`), through the same `hubspot_export`, so it is the same, byte for byte, as what the
approval returned while the brand file and the UTM settings are unchanged, since the rebuild reads them when it runs.
A run that is not approved has no export.
"""

from __future__ import annotations

import datetime as dt
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException

from ..config import Settings
from ..contracts import ReviewPack, Team
from ..marketing_os import approvals, runs, teams
from ..marketing_os.work import EMAIL_APP
from .edits import approved_draft
from .export import hubspot_export, preview_html
from .view_as import teams_config

LISTED = 500  # how many of the latest runs the list looks through for approved ones


def routes(settings: Settings) -> APIRouter:
    """The routes of this module, on the given settings."""
    router = APIRouter()

    @router.get("/api/emails")
    def emails() -> dict[str, Any]:
        """One email per week and audience, newest week first, with its earlier versions; and this week's."""
        owner = teams.app_owner(EMAIL_APP, teams_config(settings))
        packs = runs.recent_packs(settings, limit=LISTED)  # newest first
        weeks: dict[tuple[dt.date, str], list[ReviewPack]] = {}
        for pack in packs:
            weeks.setdefault((week_of(pack.run.as_of), pack.audience), []).append(pack)
        rows = [week_view(week, audience, versions, owner) for (week, audience), versions in weeks.items()]
        rows.sort(key=lambda row: (row["week"], row["audience"]), reverse=True)
        audience = packs[0].audience if packs else ""
        current = next(
            (row for row in rows if row["week"] == week_of(settings.as_of).isoformat() and row["audience"] == audience),
            None,
        )
        return {
            "emails": rows,
            "this_week": {
                "week": week_of(settings.as_of).isoformat(),
                "audience": audience,
                "approved": current if current and current["approved"] else None,
            },
        }

    @router.get("/api/runs/{run_id}/export")
    def export(run_id: str) -> dict[str, Any]:
        """An approved run's export, its recorded edits and when it was approved, as approval returned them."""
        pack = runs.load_pack(run_id, settings)
        if pack is None:
            raise HTTPException(404, "There is no run with this id. Start a new run.")
        if pack.run.approved_at is None or pack.draft is None:
            raise HTTPException(409, "This email is not approved yet, so it has no export. Approve it first.")
        return approved_export(pack, settings)

    return router


def approved_export(pack: ReviewPack, settings: Settings) -> dict[str, Any]:
    """The export of an approved run, rebuilt from its stored draft and the owner's recorded edits. Raises
    ValueError for a run that is not approved."""
    if pack.draft is None or pack.run.approved_at is None:
        raise ValueError("This run is not approved, so it has no export.")
    export = hubspot_export(approved_draft(pack.draft, pack.run.owner_edits), settings)
    return {
        "export": export.model_dump(),
        "preview_html": preview_html(export.html),
        "edits": [edit.model_dump(mode="json") for edit in pack.run.owner_edits],
        "minutes_to_approval": pack.run.minutes_to_approval,
        "approved_at": pack.run.approved_at.isoformat(),
    }


def week_of(day: dt.date) -> dt.date:
    """The Monday of a date's week, Monday to Sunday (ISO 8601)."""
    return day - dt.timedelta(days=day.weekday())


def week_view(week: dt.date, audience: str, versions: list[ReviewPack], owner: Team | None) -> dict[str, Any]:
    """One week and audience: the email that counts, its latest approved run or else its latest run, and the week's
    other runs as its earlier versions, newest first. `versions` are newest run first."""
    approved = sorted(
        (pack for pack in versions if pack.run.approved_at), key=lambda pack: pack.run.approved_at, reverse=True
    )
    counts = approved[0] if approved else versions[0]
    earlier = [email_view(pack, owner) | version_words(pack, counts) for pack in versions if pack is not counts]
    return email_view(counts, owner) | {"week": week.isoformat(), "earlier": earlier}


def version_words(pack: ReviewPack, counts: ReviewPack) -> dict[str, Any]:
    """Where another version of the week stands beside the one that counts: approved and replaced by it; not
    approved and started after it, so still in progress (`in_progress`); or not approved."""
    in_progress = pack.run.approved_at is None and pack.run.started_at > counts.run.started_at
    if pack.run.approved_at and counts.run.approved_at:
        words = f"Replaced by the version approved on {approvals.when_words(counts.run.approved_at)}"
    else:
        words = "In progress" if in_progress else "Not approved"
    return {"words": words, "in_progress": in_progress}


def email_view(pack: ReviewPack, owner: Team | None) -> dict[str, Any]:
    """One run as the list shows it: its week's date, audience and subject (as approved, when it was), whether and
    when and by whom it was approved, and a link that opens it."""
    approved_at = pack.run.approved_at
    draft = approved_draft(pack.draft, pack.run.owner_edits) if pack.draft and approved_at else pack.draft
    return {
        "run_id": pack.run.run_id,
        "as_of": pack.run.as_of.isoformat(),
        "audience": pack.audience,
        "subject": draft.subject.text if draft else "",
        "approved": approved_at is not None,
        "approved_at": approved_at.isoformat() if approved_at else None,
        "approved_by": owner.name if owner and approved_at else "",
        "link": f"/#run={quote(pack.run.run_id, safe='')}",
    }
