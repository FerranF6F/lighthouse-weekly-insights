"""Step 7 · The review screen and its API (FR-01, FR-05, FR-12, FR-20, FR-22, FR-23, FR-24, FR-33, FR-34).

Thin routes over the pipeline (`app.weekly_email.pipeline`), the run records (`app.marketing_os.runs`) and the
approval requests (`app.marketing_os.approvals`). The browser sends only the texts the owner wrote; the server
rebuilds the draft, checks it and decides. Approval is refused here while anything blocks, whatever the page shows.
The pipeline owns the stored pack: every route loads it again, and nothing here ever writes a pack back, because a
copy held here can be older than the stored one (FR-34). The approvals inbox, where a claim's owner decides, has its
routes in `inbox.py` (FR-30); the script and the style sheet both pages share are served from `/assets/`. Input a
route cannot read is refused in plain words, like every other refusal.

Start it from the repository folder with `uvicorn app.web.server:create_app --factory`.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict

from ..checks import make_check, reading_order
from ..config import Settings
from ..contracts import AssetRole, Check, CheckResult, CheckStatus, Draft, ReviewPack
from ..llm import LLMError
from ..llm.errors import LLMUnavailableError
from ..marketing_os import approvals, reads, runs
from ..marketing_os.runs import EMAIL_APP  # the app that asks for approval: this one
from ..weekly_email import pipeline
from . import emails, folders, inbox, pages, sources, work
from .edits import DraftTexts, StaleDraftError, draft_key, owner_draft, owner_edits, sentence_of
from .export import hubspot_export, preview_html
from .view import checks_view, pack_view
from .view_as import readable_teams

CHANGED = "Changed: the AI reads it again when you continue."  # a part the second read has not read (D-45)
CHANGED_NEXT = "Moving on from the draft runs the AI's read of the changed sentences; approval reads them too."
PAGE = Path(__file__).with_name("page.html")
ASSETS = {"common.js": "text/javascript", "common.css": "text/css"}  # what every page shares; nothing else is served


class AngleChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    angle_id: str


class AskOwner(BaseModel):
    model_config = ConfigDict(extra="forbid")

    check_id: str
    texts: DraftTexts


def create_app(settings: Settings | None = None) -> FastAPI:
    """The review screen's server, on the given settings or on the environment's."""
    settings = settings or Settings.from_env()
    api = FastAPI(title="Weekly Insights review")
    api.add_exception_handler(RequestValidationError, _plain_validation_error)
    api.include_router(inbox.routes(settings))
    for module in (work, sources, pages, emails):  # wave 4: each task owns one module
        api.include_router(module.routes(settings))

    def stored_pack(run_id: str) -> ReviewPack:
        pack = runs.load_pack(run_id, settings)
        if pack is None:
            raise HTTPException(404, "There is no run with this id. Start a new run.")
        return pack

    def owners_draft(pack: ReviewPack, texts: DraftTexts) -> Draft:
        if pack.draft is None:
            raise HTTPException(409, pack.error or "This run has no draft to check.")
        try:
            return owner_draft(pack.draft, texts)
        except StaleDraftError as error:
            raise HTTPException(409, str(error)) from error
        except ValueError as error:
            raise HTTPException(400, str(error)) from error

    def refuse_if_approved(pack: ReviewPack) -> None:
        """One approval per run: once approved, its draft and its record stay as they were (FR-23, FR-34)."""
        approved = pack.run.approved_at
        if approved is not None:
            raise HTTPException(
                409,
                f"This run was already approved, at {approved:%H:%M} UTC on {approved:%d %B}. "
                "Start a new run to send another version.",
            )

    def still_stored(run_id: str, texts: DraftTexts) -> ReviewPack:
        """The stored run, refused when, during a read, another tab approved it or drafted another angle: the texts
        must still belong to its draft."""
        current = stored_pack(run_id)
        refuse_if_approved(current)
        owners_draft(current, texts)
        return current

    def record_read(run_id: str, texts: DraftTexts, draft: Draft) -> None:
        """Keep that the second read has read `draft`, the owner's texts, for the draft of the run they were written
        on, once they are checked to still belong to the stored one."""
        reads.record_read(run_id, written_draft(still_stored(run_id, texts)), part_texts(draft), settings)

    def checks_for(run_id: str, result: CheckResult | None, draft: Draft | None) -> dict[str, Any]:
        """The screen's checks of `draft`, with where each claim's approval request stands, and a warning on each
        part the second read has not read yet (`changed`, D-45): such a part is never shown as passing on code
        alone. `changed` says how many there are, so moving on knows to have them read."""
        requests = approvals.requests_for_run(run_id, settings)  # read once, for the checks and their requests
        changed = changed_parts(runs.load_pack(run_id, settings), draft, settings)
        checked = CheckResult(checks=[*(result or CheckResult()).checks, *changed])
        config = readable_teams(settings)  # a claim whose owner is no team offers no Ask (D-49)
        view = checks_view(checked, requests, approvals.approved_ids(requests), draft, config, EMAIL_APP)
        return view | {"changed": len(changed)}

    def screen(pack: ReviewPack) -> dict[str, Any]:
        """The whole screen for a stored pack. Its draft is checked again rather than shown with the checks it was
        generated with, so a claim a second read flagged at approval is listed too (FR-33, principle 5)."""
        checks = pipeline.recheck(pack, pack.draft) if pack.draft else pack.checks
        return {"pack": pack_view(pack), "checks": checks_for(pack.run.run_id, checks, pack.draft)}

    @api.get("/", include_in_schema=False)
    def page() -> FileResponse:
        return FileResponse(PAGE, media_type="text/html")

    @api.get("/assets/{name}", include_in_schema=False)
    def asset(name: str) -> FileResponse:
        """The script and the style sheet every page shares. Only the files named in ASSETS are served."""
        if name not in ASSETS:
            raise HTTPException(404, "There is no such file.")
        return FileResponse(Path(__file__).with_name(name), media_type=ASSETS[name])

    @api.get("/api/setup")
    def setup() -> dict[str, Any]:
        """What the start form offers: the sample folders and the default link for the button."""
        return {"samples": folders.sample_folders(settings), "cta_url": settings.cta_url}

    @api.post("/api/runs")
    def start_run(
        files: Annotated[list[UploadFile] | None, File()] = None,
        folder: Annotated[str, Form()] = "",
        cta_url: Annotated[str, Form()] = "",
        audience: Annotated[str, Form()] = "",
        roles: Annotated[str, Form()] = "",
        leave_out: Annotated[str, Form()] = "",
    ) -> dict[str, Any]:
        """A run on uploaded files, on a folder (a sample, or the files of an earlier run), or on a folder changed by
        the owner: its files without the names `leave_out` lists (a JSON list), and the files uploaded now, saved as a
        new folder so the earlier run keeps its own (D-46); with the roles and the audience the owner gave (FR-01,
        FR-05, FR-22)."""
        try:
            link, owner_roles, left_out = _link(cta_url), _roles(roles), _names(leave_out)  # before any file is written
            uploaded: list[tuple[str, bytes]] = []
            if files:
                folders.check_count(len(files))  # before any file is read
                # one byte over the limit is enough to know a file is too large
                uploaded = [(upload.filename or "", upload.file.read(folders.MAX_FILE_BYTES + 1)) for upload in files]
            if folder and (uploaded or left_out):
                folder = folders.compose(folder, uploaded, left_out, settings)
            elif uploaded:
                folder = folders.save_upload(uploaded, settings)
            if not folder:
                raise ValueError("Upload the week's files or pick a sample folder.")
            path = folders.resolve(folder, settings)
            pack = pipeline.run_week(
                path, settings=settings, audience=audience.strip(), roles=owner_roles or None, cta_url=link
            )
        except folders.UploadTooLargeError as error:
            raise HTTPException(413, str(error)) from error
        except ValueError as error:  # also a role the pipeline refuses, for a file that is not in the folder
            raise HTTPException(400, str(error)) from error
        return {"folder": folder, **screen(pack)}

    @api.get("/api/runs/{run_id}")
    def show_run(run_id: str) -> dict[str, Any]:
        """A stored run, for example after the page is reloaded: its draft as generated, with every claim flagged."""
        return screen(stored_pack(run_id))

    @api.post("/api/runs/{run_id}/angle")
    def choose_angle(run_id: str, choice: AngleChoice) -> dict[str, Any]:
        """The draft for another angle (FR-12), stored by the pipeline. The owner's edits to the current draft are
        left behind. When the model fails, the stored draft stays as it was and the reason is shown. An approved run
        drafts no other angle, so its record keeps describing the stored draft (FR-34)."""
        pack = stored_pack(run_id)
        refuse_if_approved(pack)
        try:
            chosen = pipeline.choose_angle(pack, choice.angle_id, settings=settings)
        except ValueError as error:
            message = "This run has no such angle. Reload the page and pick one of its angles."
            raise HTTPException(400, message) from error
        except LLMError as error:
            message = f"The draft for this angle could not be written, so the current draft stays. {error.message}"
            raise HTTPException(503, message) from error
        return screen(chosen)

    @api.post("/api/runs/{run_id}/check")
    def check(run_id: str, texts: DraftTexts) -> dict[str, Any]:
        """The checks of the owner's edited draft, by code alone (FR-20). The stored pack holds every claim the second
        read flagged, at approval too, so a flag stays while its sentence is unchanged (FR-33)."""
        pack = stored_pack(run_id)
        draft = owners_draft(pack, texts)
        return checks_for(run_id, pipeline.recheck(pack, draft), draft)

    @api.post("/api/runs/{run_id}/ask")
    def ask_owner(run_id: str, ask: AskOwner) -> dict[str, Any]:
        """Send an amber claim of the current draft to its owner, with the claim, the exact sentence and its sources
        (FR-24), and with it every other amber claim of the same sentence for the same owner not sent yet: one Ask
        per sentence and owner, as the inbox shows one card (D-50). The claims are looked up in the server's own
        checks of that draft, never taken from the browser. `requests` holds every request this Ask made or found."""
        pack = stored_pack(run_id)
        draft = owners_draft(pack, ask.texts)
        result = pipeline.recheck(pack, draft)
        check = next((check for check in result.checks if check.id == ask.check_id), None)
        if check is None:
            raise HTTPException(409, "This claim is no longer in the draft: its sentence changed. Ask from the checks.")
        config = readable_teams(settings)  # read once, for every claim this Ask sends
        sentence, source_ids = sentence_of(draft, check)
        try:
            request = approvals.request_approval(
                run_id, check, sentence, source_ids, requested_by=EMAIL_APP, settings=settings, config=config
            )
        except ValueError as error:
            raise HTTPException(409, str(error)) from error
        sent = [request]
        approved = approvals.approved_ids(approvals.requests_for_run(run_id, settings))
        for other in result.blocking(approved):
            same = (other.part, other.index, other.approver) == (check.part, check.index, check.approver)
            if other.id == check.id or not same or other.status is not CheckStatus.AMBER:
                continue
            other_sentence, other_sources = sentence_of(draft, other)
            try:
                made = approvals.request_approval(
                    run_id,
                    other,
                    other_sentence,
                    other_sources,
                    requested_by=EMAIL_APP,
                    settings=settings,
                    config=config,
                )
            except approvals.RejectedClaimError:  # its owner rejected these words: that claim waits for a rewrite
                continue
            except ValueError as error:  # any other refusal is the owner's to read
                raise HTTPException(409, str(error)) from error
            sent.append(made)
        return {
            "request": request.model_dump(mode="json"),
            "requests": [made.model_dump(mode="json") for made in sent],
            "checks": checks_for(run_id, result, draft),
        }

    @api.post("/api/runs/{run_id}/preview")
    def preview(run_id: str, texts: DraftTexts) -> Any:
        """The email as approval would export it, from the owner's texts, before it is approved (D-43). It records
        nothing and approves nothing: approval checks everything again."""
        export = hubspot_export(owners_draft(stored_pack(run_id), texts), settings)
        return {"export": export.model_dump(), "preview_html": preview_html(export.html)}

    @api.post("/api/runs/{run_id}/read")
    def read(run_id: str, texts: DraftTexts) -> Any:
        """The second read of the owner's changed sentences, when the owner moves on from the draft (FR-33, D-45):
        it reads the current texts, adds its flags to the run as approval does (`read_for_approval`), and approves
        nothing. What it read is recorded for the draft written, once the texts are checked to still be the stored
        draft's, so those sentences no longer show as not yet read. When the model cannot run, the screen says
        so, the sentences stay not yet read, and approval stays blocked as before (FR-25)."""
        pack = stored_pack(run_id)
        refuse_if_approved(pack)
        draft = owners_draft(pack, texts)
        try:
            result, _flags = pipeline.read_for_approval(pack, draft, settings=settings)
        except LLMError as error:
            message = f"The AI model could not read your changed sentences, so they stay not yet read. {error.message}"
            if isinstance(error, LLMUnavailableError):  # the model was busy or slow: it may answer later
                message += " Try again in a minute."
            checks = checks_for(run_id, pipeline.recheck(stored_pack(run_id), draft), draft)
            return JSONResponse({"read": False, "message": message, "checks": checks}, status_code=503)
        record_read(run_id, texts, draft)
        return {"read": True, "checks": checks_for(run_id, result, draft)}

    @api.post("/api/runs/{run_id}/approve")
    def approve(run_id: str, texts: DraftTexts) -> Any:
        """Approve the owner's draft: the code checks and, whenever the text differs from the generated draft, the
        second read again, even when a read on moving on read the same words (FR-33, D-47). Anything red, any claim
        its owner has not approved, or a second read that cannot run keeps approval blocked (FR-20, FR-25).
        Otherwise the export, with tracked links, and the record of the owner's edits (FR-23, FR-34)."""
        pack = stored_pack(run_id)
        refuse_if_approved(pack)
        draft = owners_draft(pack, texts)
        try:
            result, _flags = pipeline.read_for_approval(pack, draft, settings=settings)
        except LLMError as error:
            message = (
                "Approval stays blocked: the AI model could not read your edited draft once more, so claims that "
                f"fixed patterns miss have not been looked for. {error.message}"
            )
            if isinstance(error, LLMUnavailableError):  # the model was busy or slow: it may answer later
                message += " Try again in a minute."
            checks = checks_for(run_id, pipeline.recheck(stored_pack(run_id), draft), draft)
            return JSONResponse({"approved": False, "message": message, "checks": checks}, status_code=503)
        record_read(run_id, texts, draft)  # the model has read these words now
        checks = checks_for(run_id, result, draft)
        if checks["blocked"]:
            return JSONResponse(
                {"approved": False, "message": checks["approve_label"], "checks": checks}, status_code=409
            )
        record = runs.record_approval(run_id, owner_edits(pack.draft, draft), dt.datetime.now(dt.UTC), settings)
        export = hubspot_export(draft, settings)
        return {
            "approved": True,
            "export": export.model_dump(),
            "preview_html": preview_html(export.html),
            "edits": [edit.model_dump(mode="json") for edit in record.owner_edits],
            "minutes_to_approval": record.minutes_to_approval,
            "checks": checks,
        }

    return api


def part_texts(draft: Draft) -> dict[str, str]:
    """Each part's text, named as the screen names a part: "subject", "body-0", "sign_off"."""
    return {
        part.name if part.index is None else f"{part.name}-{part.index}": part.text for part in reading_order(draft)
    }


def written_draft(pack: ReviewPack) -> str:
    """Which draft of the run the reads belong to: the one written at `draft_ready_at`, which every new draft sets,
    with its texts' fingerprint. A draft written again with the same texts (another angle, then this one again) loses
    its flags, so it is another draft and starts with nothing read (D-47)."""
    ready = pack.run.draft_ready_at
    return f"{draft_key(pack.draft) if pack.draft else ''}@{ready.isoformat() if ready else ''}"


def changed_parts(pack: ReviewPack | None, draft: Draft | None, settings: Settings) -> list[Check]:
    """A warning for each part of `draft` the second read has not read: its text is neither the one the run wrote,
    which the run's own second read read, nor one a later read of this same draft written was given (`reads`); a
    read of another draft, even with the same texts, counts for nothing here. An approved run changes no more."""
    if pack is None or pack.draft is None or draft is None or pack.run.approved_at is not None:
        return []
    generated, read = part_texts(pack.draft), reads.read_texts(pack.run.run_id, written_draft(pack), settings)
    return [
        make_check(part, "FR-33", "changed", CheckStatus.WARNING, part.text, CHANGED, CHANGED_NEXT)
        for part, (key, text) in zip(reading_order(draft), part_texts(draft).items(), strict=True)
        if text.strip() and text != generated.get(key) and text not in read.get(key, set())
    ]


def _names(given: str) -> list[str]:
    """The file names the owner left out, sent as a JSON list of strings; "" is none."""
    if not given.strip():
        return []
    try:
        names = json.loads(given)
    except json.JSONDecodeError as error:
        raise ValueError("The files to leave out could not be read. Reload the page and try again.") from error
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        raise ValueError("The files to leave out could not be read. Reload the page and try again.")
    return names


async def _plain_validation_error(_request: Request, error: RequestValidationError) -> JSONResponse:
    """Input a route cannot read, on every route, said in one plain sentence instead of a list of field errors."""
    problems = "; ".join(_problem(item) for item in error.errors())
    message = f"The server could not read what was sent ({problems}). Reload the page and try again."
    return JSONResponse({"detail": message}, status_code=422)


def _problem(item: dict[str, Any]) -> str:
    if item.get("type") == "json_invalid":
        return "it is not valid JSON"
    place = [str(part) for part in item.get("loc", ())]
    where = ".".join(place[1:]) or (place[0] if place else "the request")  # without "body", "query" or "path"
    return f"{where}: {item.get('msg', 'not valid')}"


def _link(text: str) -> str:
    """The button's link the owner gave, or "" for the configured one (FR-21). Raises ValueError for anything but a
    web address, so the button can never run a script or open a file."""
    link = text.strip()
    try:
        parts = urlsplit(link)
        web = parts.scheme.lower() in {"http", "https"} and bool(parts.netloc)
    except ValueError:  # for example "http://[", which is no address at all
        web = False
    if link and not web:
        raise ValueError(
            "The button's link must be a web address that starts with http:// or https://, "
            "for example https://example.com/blog/this-week."
        )
    return link


def _roles(text: str) -> dict[str, AssetRole]:
    """The roles the owner picked, sent as a JSON object from file name to role. Raises ValueError otherwise."""
    if not text.strip():
        return {}
    try:
        picked = json.loads(text)
        if not isinstance(picked, dict):
            raise ValueError
        roles = {str(name): AssetRole(role) for name, role in picked.items()}
    except ValueError as error:  # json.JSONDecodeError is a ValueError
        raise ValueError("The roles picked could not be read. Reload the page and pick them again.") from error
    if AssetRole.UNKNOWN in roles.values():
        raise ValueError("Pick a role for every file you change, or leave it as it is.")
    return roles
