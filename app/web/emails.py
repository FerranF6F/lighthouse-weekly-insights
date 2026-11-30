"""The email app's approved emails (FR-23, D-43): the Emails list and an approved email's export, seen again.

`/api/emails` lists every approved email, newest approval first, with its week, audience, subject and when and by
which team it was approved: the team that owns the email app, the only one that can approve it. `/api/runs/{id}/export`
gives an approved run's export again, rebuilt the way approval built it: the stored draft with the owner's edits that
the run record keeps (`owner_edits`), through the same `hubspot_export`, so it is the same, byte for byte, as what the
approval returned while the brand file and the UTM settings are unchanged, since the rebuild reads them when it runs.
A run that is not approved has no export.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException

from ..config import Settings
from ..contracts import ReviewPack, Team
from ..marketing_os import runs, teams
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
        """Every approved email, newest approval first."""
        owner = teams.app_owner(EMAIL_APP, teams_config(settings))
        approved = [pack for pack in runs.recent_packs(settings, limit=LISTED) if pack.run.approved_at and pack.draft]
        approved.sort(key=lambda pack: pack.run.approved_at, reverse=True)
        return {"emails": [email_view(pack, owner) for pack in approved]}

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


def email_view(pack: ReviewPack, owner: Team | None) -> dict[str, Any]:
    """One approved email as the list shows it, with a link that opens it. Raises ValueError for a run that is not
    approved."""
    if pack.draft is None or pack.run.approved_at is None:
        raise ValueError("This run is not approved, so it is not in the list.")
    return {
        "run_id": pack.run.run_id,
        "as_of": pack.run.as_of.isoformat(),
        "audience": pack.audience,
        "subject": approved_draft(pack.draft, pack.run.owner_edits).subject.text,
        "approved_at": pack.run.approved_at.isoformat(),
        "approved_by": owner.name if owner else "",
        "link": f"/#run={quote(pack.run.run_id, safe='')}",
    }
