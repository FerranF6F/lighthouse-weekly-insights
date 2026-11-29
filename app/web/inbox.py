"""The Marketing OS · the approvals inbox: the owner of a claim sees what an app asked them to approve, with the
claim, the exact sentence and its sources, and approves or rejects it (FR-24, FR-30).

Its routes and its page live apart from the review screen, so the screens can be split by team later. The decision
is recorded by `approvals.decide`, which lets one of two decisions made at the same time win. The review screen reads
the requests each time it checks a draft: after an approval the claim turns green there and stops blocking; after a
rejection it stays blocked and asks for a rewrite. The page shows every text of a request as text, never as HTML,
because a claim and its sentence come from the week's files.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Body, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, ValidationError

from ..config import Settings
from ..contracts import ApprovalRequest, ReviewPack
from ..marketing_os import approvals, runs
from .view import source_view

PAGE = Path(__file__).with_name("inbox.html")
APP_NAMES = {"weekly_email": "Weekly Insights"}  # the apps that ask for approval, by their id
BAD_DECISION = 'A decision is sent as {"status": "approved"} or {"status": "rejected"}, with nothing else.'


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
        keeps the requests of an owner by any of its names; `decided=true` adds the decided requests."""
        listed = approvals.inbox(settings, owners=owner or [], include_decided=decided)
        packs = {run_id: runs.load_pack(run_id, settings) for run_id in {run_id for run_id, _ in listed}}
        everyone = approvals.inbox(settings, include_decided=True)
        return {
            "requests": [request_view(run_id, request, packs[run_id]) for run_id, request in listed],
            "owners": sorted({request.owner_team for _, request in everyone if request.owner_team}),
        }

    @router.post("/api/approvals/{request_id}/decision")
    def decide(request_id: str, body: Annotated[Any, Body()] = None) -> dict[str, Any]:
        """Approve or reject a pending request (FR-30). A decision stands: deciding again is refused with who
        decided what and when, and of two decisions at the same time only one is recorded."""
        try:
            decision = Decision.model_validate(body)
        except ValidationError as error:
            raise HTTPException(422, BAD_DECISION) from error
        try:
            request = approvals.decide(request_id, decision.status, settings)
        except KeyError as error:
            raise HTTPException(404, "There is no approval request with this id. Reload the inbox.") from error
        except ValueError as error:
            raise HTTPException(409, str(error)) from error
        return {"request": request.model_dump(mode="json")}

    return router


def request_view(run_id: str, request: ApprovalRequest, pack: ReviewPack | None) -> dict[str, Any]:
    """One request as the inbox shows it: the claim, the sentence, its sources with their text, who asked for which
    run and when, and the decision if there is one."""
    texts = {text.id: text for text in pack.source_texts} if pack else {}
    return {
        "id": request.id,
        "status": request.status,
        "claim": request.claim,
        "sentence": request.sentence,
        "sources": [source_view(source_id, texts.get(source_id)) for source_id in request.source_ids],
        "owner": request.owner_team or "the brief's owner",
        "asked_by": APP_NAMES.get(request.requested_by, request.requested_by),
        "asked": approvals.when_words(request.created_at),
        "decided": approvals.decision_words(request) if request.status != "pending" else "",
        "run": {
            "id": run_id,
            "as_of": pack.run.as_of.isoformat() if pack else "",
            "subject": pack.draft.subject.text if pack and pack.draft else "",
            "link": f"/#run={quote(run_id, safe='')}",
        },
    }
