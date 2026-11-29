"""The Marketing OS · the approvals inbox: the owner of a claim sees what an app asked them to approve, with the
claim, the exact sentence and its sources, and approves or rejects it (FR-24, FR-30).

Its routes and its page live apart from the review screen, so the screens can be split by team later. The decision
is recorded by `approvals.decide`, which lets one of two decisions made at the same time win. The review screen reads
the requests each time it checks a draft: after an approval the claim turns green there and stops blocking; after a
rejection it stays blocked and asks for a rewrite. A request whose run was approved without it waits on nobody: it is
shown closed and cannot be decided. The page shows every text of a request as text, never as HTML, because a claim
and its sentence come from the week's files.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict

from ..config import Settings
from ..contracts import ApprovalRequest, ReviewPack
from ..marketing_os import approvals, runs
from .view import source_view

PAGE = Path(__file__).with_name("inbox.html")
APP_NAMES = {"weekly_email": "Weekly Insights"}  # the apps that ask for approval, by their id


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["approved", "rejected"]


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
        everyone = approvals.inbox(settings, include_decided=True)  # read once: the owners come from every request
        candidates = [
            request for request in approvals.of_owners(everyone, owner or []) if decided or is_pending(request)
        ]
        packs = {run_id: runs.load_pack(run_id, settings) for run_id in {request.run_id for request in candidates}}
        views = [request_view(request, packs[request.run_id]) for request in candidates]
        return {
            "requests": sorted(  # what waits on a decision first; then the rest, in the order they were asked
                (view for view in views if decided or view["status"] == "pending"),
                key=lambda view: view["status"] != "pending",
            ),
            "owners": sorted({request.owner_team for request in everyone if request.owner_team}),
        }

    @router.post("/api/approvals/{request_id}/decision")
    def decide(request_id: str, decision: Decision) -> dict[str, Any]:
        """Approve or reject a pending request (FR-30). A decision stands: deciding again is refused with who
        decided what and when, and of two decisions at the same time only one is recorded. A request whose run was
        approved without it is closed and cannot be decided."""
        request = approvals.get_request(request_id, settings)
        if request is None:
            raise HTTPException(404, "There is no approval request with this id. Reload the inbox.")
        if closed(request, runs.load_pack(request.run_id, settings)):
            raise HTTPException(409, CLOSED + " Reload the inbox.")
        try:
            decided = approvals.decide(request_id, decision.status, settings)
        except KeyError as error:
            raise HTTPException(404, "There is no approval request with this id. Reload the inbox.") from error
        except ValueError as error:
            raise HTTPException(409, str(error)) from error
        return {"request": decided.model_dump(mode="json")}

    return router


CLOSED = "Closed: the run was approved without this sentence, so nothing waits on this decision."


def is_pending(request: ApprovalRequest) -> bool:
    return request.status == "pending"


def closed(request: ApprovalRequest, pack: ReviewPack | None) -> bool:
    """A request still pending whose run was approved without it: its sentence will never be sent, and approving it
    now would approve words no draft holds."""
    return is_pending(request) and pack is not None and pack.run.approved_at is not None


def request_view(request: ApprovalRequest, pack: ReviewPack | None) -> dict[str, Any]:
    """One request as the inbox shows it: the claim, the sentence, its sources with their text, who asked for which
    run and when, and where it stands: pending, approved, rejected, or closed when its run was approved without it."""
    status = "closed" if closed(request, pack) else request.status
    texts = {text.id: text for text in pack.source_texts} if pack else {}
    if status == "closed":
        decided = CLOSED
    elif status == "pending":
        decided = ""
    else:
        decided = f"{approvals.decision_words(request)}."
    return {
        "id": request.id,
        "status": status,
        "claim": request.claim,
        "sentence": request.sentence,
        "sources": [source_view(source_id, texts.get(source_id)) for source_id in request.source_ids] if pack else [],
        "owner": request.owner_team or "the brief's owner",
        "asked_by": APP_NAMES.get(request.requested_by, request.requested_by),
        "asked": approvals.when_words(request.created_at),
        "decided": decided,
        "run": {
            "id": request.run_id,
            "found": pack is not None,
            "note": ""
            if pack
            else "The run that asked for this approval was not found, so its sources cannot be shown.",
            "as_of": pack.run.as_of.isoformat() if pack else "",
            "subject": pack.draft.subject.text if pack and pack.draft else "",
            "link": f"/#run={quote(request.run_id, safe='')}",
        },
    }
