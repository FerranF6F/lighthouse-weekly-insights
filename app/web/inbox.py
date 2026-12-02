"""The Marketing OS · the approvals inbox: the owner of a claim sees what an app asked them to approve, with the
claim, the exact sentence and its sources, and approves or rejects it (FR-24, FR-30).

Its routes and its page live apart from the review screen, so the screens can be split by team later. The decision
is recorded by `approvals.decide`, which lets one of two decisions made at the same time win. The review screen reads
the requests each time it checks a draft: after an approval the claim turns green there and stops blocking; after a
rejection it stays blocked and asks for a rewrite. A request whose run was approved without it waits on nobody: it is
shown closed and cannot be decided. The page shows every text of a request as text, never as HTML, because a claim
and its sentence come from the week's files. Each request carries the reason its claim was found, as the run's own
checks of its draft give it ("" when the owner had edited the sentence), so the page can show the requests of one
sentence together, each with its reason (NFR-07). A pending request that no team may decide, because its owner
matches no team or is the team that writes the email, stored before such a claim could no longer be sent (D-49), says
so (`no_team`): the inbox offers no decision on it, the server refuses one, and the email's approvals step asks for a
rewrite.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from ..config import Settings
from ..contracts import ApprovalRequest, CheckResult, ReviewPack, TeamsConfig
from ..marketing_os import approvals, runs, teams
from ..text import iso_utc
from ..weekly_email import pipeline
from .view import claim_places, source_view
from .view_as import readable_teams

PAGE = Path(__file__).with_name("inbox.html")
APP_NAMES = {"weekly_email": "Weekly Insights"}  # the apps that ask for approval, by their id
UNKNOWN = "There is no approval request with this id. Reload the inbox."


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["approved", "rejected"]
    note: str = Field(default="", max_length=approvals.NOTE_LIMIT)  # with a rejection: why, in one line (D-46)


def routes(settings: Settings) -> APIRouter:
    """The inbox page and its API, on the given settings."""
    router = APIRouter()

    @router.get("/inbox", include_in_schema=False)
    def page() -> FileResponse:
        return FileResponse(PAGE, media_type="text/html")

    @router.get("/api/approvals")
    def requests(owner: Annotated[list[str] | None, Query()] = None, decided: bool = False) -> dict[str, Any]:
        """The requests waiting on a decision, oldest first, and the owners anyone asked. `owner` (it may be repeated)
        keeps the requests of an owner by any of its names; `decided=true` adds the decided and the closed ones."""
        everyone = approvals.inbox(settings)  # read once: the owners come from every request
        mine = approvals.of_owners(everyone, owner or [])
        listed = mine if decided else approvals.waiting(mine, settings)
        packs = {run_id: runs.load_pack(run_id, settings) for run_id in {request.run_id for request in listed}}
        reasons = {run_id: reasons_of(pack) for run_id, pack in packs.items()}
        config = readable_teams(settings)
        views = [
            request_view(request, packs[request.run_id], reasons[request.run_id]) | _team_of(request, config)
            for request in listed
        ]
        return {  # what waits on a decision first, then the closed and decided ones, each in the order asked
            "requests": sorted(views, key=lambda view: view["status"] != "pending"),
            "owners": sorted({request.owner_team for request in everyone if request.owner_team}),
        }

    @router.post("/api/approvals/{request_id}/decision")
    def decide(request_id: str, decision: Decision) -> dict[str, Any]:
        """Approve or reject a pending request (FR-30). A decision stands: deciding again is refused with who
        decided what and when, and of two decisions at the same time only one is recorded. A closed request, whose
        run was approved without it, cannot be decided."""
        try:
            decided = approvals.decide(request_id, decision.status, settings, note=decision.note)
        except KeyError as error:
            raise HTTPException(404, UNKNOWN) from error
        except ValueError as error:
            raise HTTPException(409, str(error)) from error
        return {"request": decided.model_dump(mode="json")}

    return router


def reasons_of(pack: ReviewPack | None) -> dict[str, str]:
    """The reason of each check of the run's draft, by check id: why a claim asked for approval. A run with no
    compiled week cannot be checked again; its stored checks are used instead."""
    if pack is None or pack.draft is None:
        return {}
    try:
        result = pipeline.recheck(pack, pack.draft)
    except ValueError:  # no compiled week to check against
        result = pack.checks or CheckResult()
    return {check.id: check.reason for check in result.checks}


def _team_of(request: ApprovalRequest, config: TeamsConfig | None) -> dict[str, Any]:
    """The id of the team the request was sent to (`team`, "" when its owner matches none), from which My work shows
    a team only the sentences sent to it (D-52), and whether no team may decide it (`no_team`, D-49)."""
    # the most specific team the owner names, as for My work's roles (`work._owns`); the inbox's owner filter
    # (`approvals.of_owners`) keeps instead every request whose owner contains one of the names it is given
    team = teams.team_for_owner(request.owner_team, config) if config else None
    no_team = bool(config and approvals.no_team_reason(request.owner_team, config, request.requested_by))
    return {"team": team.id if team else "", "no_team": no_team}


def request_view(
    request: ApprovalRequest, pack: ReviewPack | None, reasons: dict[str, str] | None = None
) -> dict[str, Any]:
    """One request as the inbox shows it: the claim and why it was found, the sentence, its sources with their text,
    who asked for which run and when, and where it stands: pending, approved, rejected, or closed when its run was
    approved without it. `asked_at` and `decided_at` are the same moments as ISO 8601 in UTC, for My work's recent
    activity."""
    closed = approvals.is_closed(request, pack.run if pack else None)
    status = "closed" if closed else request.status
    texts = {text.id: text for text in pack.source_texts} if pack else {}
    places = claim_places(pack)
    if status == "closed":
        decided = approvals.CLOSED_WORDS
    elif status == "pending":
        decided = ""
    else:
        decided = f"{approvals.decision_words(request)}."
    return {
        "id": request.id,
        "status": status,
        "claim": request.claim,
        "reason": (reasons or {}).get(request.check_id, ""),
        "sentence": request.sentence,
        "sources": [source_view(source_id, texts.get(source_id), places) for source_id in request.source_ids]
        if pack
        else [],
        "owner": request.owner_team or "the brief's owner",
        "asked_by": APP_NAMES.get(request.requested_by, request.requested_by),
        "asked": approvals.when_words(request.created_at),
        "asked_at": iso_utc(request.created_at),
        "decided": decided,
        "decided_at": iso_utc(request.decided_at),
        "note": request.note,
        "run": {
            "id": request.run_id,
            "found": pack is not None,
            "note": ""
            if pack
            else "The run that asked for this approval was not found, so its sources cannot be shown.",
            "as_of": pack.run.as_of.isoformat() if pack else "",
            "subject": pack.draft.subject.text if pack and pack.draft else "",
        },
    }
