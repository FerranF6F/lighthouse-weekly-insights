"""The pipeline: every step of the Weekly Insights email in order, from a folder of assets to the review pack
(FR-01, FR-05, FR-08, FR-12, FR-20, FR-25, FR-26, FR-32, FR-33, FR-34, NFR-02, NFR-03).

Interface fixed by the lead before wave 3. W3.1 implements it and the command line on top of it; W3.2's review
screen calls these functions and does not edit this file. Every function that asks the model for a run records its
requests in the run's record (`app.marketing_os.runs`). `compile_week` is the same run without the draft: the
command line checks a draft given as a file against it with `check_draft_file`, which changes no stored run (FR-26).

A run, in order:
1. read the folder and apply the roles the owner picked (FR-01). A missing document, two files for a role the run
   uses once, or a file of such a role whose role code is not sure of stops the run before any model request;
   a call file code is not sure of is left out until the owner confirms it. Text hidden in a document never
   reaches a model and is shown (FR-08);
2. screen every document that will reach a model with the code layer of quarantine (FR-08);
3. compile the knowledge, and remove every line of the brief, the rules and the blog post it flagged as an
   instruction (FR-08, the model layer); one client for the whole run, so every request lands in one record (FR-34);
4. clean the calls for the audience and hear the customers; remove every line the voice-of-customer step flagged,
   and show every reply to the previous email that ended nowhere else (FR-08, FR-32);
5. write and check the draft for the first angle (FR-12 to FR-14, FR-33).
A removed line takes with it the lines before it that it carries on, so a sentence split over lines goes whole
(FR-08). When the model fails at any step, the run stops there and the pack shows everything gathered so far, with
the reason (FR-25). Nothing that holds planted text verbatim (the ignored list, the flagged lines) is ever sent to a
model.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from ..calls import clean_calls
from ..calls.parse import export_calls, segment_matches, transcript_calls
from ..calls.quarantine import instruction_reason, line_text, quarantined
from ..checks import check_draft, find_span, reading_order
from ..config import Settings
from ..contracts import (
    Asset,
    AssetRole,
    AssetSummary,
    Call,
    CallLine,
    Check,
    CheckResult,
    CheckStatus,
    ClaimFlag,
    Draft,
    DraftResult,
    IgnoredItem,
    IgnoredKind,
    InstructionFlag,
    Knowledge,
    ModelCall,
    ReviewPack,
    RunRecord,
    Section,
    SourceText,
    VoiceOfCustomer,
)
from ..ingest import AssetsNotReadyError, ignored_assets, override_role, read_assets, require_assets
from ..ingest.assets import ONE_PER_RUN
from ..knowledge import compile_knowledge, knowledge_provenance
from ..knowledge.answer import STEP as KNOWLEDGE_STEP
from ..llm import LLMClient, LLMError, build_client
from ..marketing_os.runs import load_pack, save_pack
from ..text import carries_on, comparable, is_verbatim
from ..voc import voice_of_customer
from ..voc.request import STEP as VOC_STEP
from .draft import ANGLE_STEP, DRAFT_STEP, REPAIR_STEP, draft_for_angle, write_draft
from .second_read import STEP as SECOND_READ_STEP
from .second_read import claim_check, second_read

CALL_ROLES = (AssetRole.CALL_EXPORT, AssetRole.CALL_TRANSCRIPTS)
DOCUMENTS = (AssetRole.BRIEF, AssetRole.RULES, AssetRole.BLOG_POST, AssetRole.PREVIOUS_EMAIL)  # they reach a model
CITABLE_DOCUMENTS = (AssetRole.BRIEF, AssetRole.BLOG_POST)  # the documents a sentence may cite (FR-13, FR-16)
DRAFT_ITEMS = {"draft", SECOND_READ_STEP}  # refs of ignored items about one draft, not about the run's evidence
FAILING_STEPS = {  # what each request was doing, for the reason there is no draft (FR-25)
    KNOWLEDGE_STEP: "compiling the brief, the rules and the blog post",
    VOC_STEP: "reading the calls and the replies",
    DRAFT_STEP: "writing the draft",
    ANGLE_STEP: "writing the draft for the angle you picked",
    REPAIR_STEP: "repairing the draft",
}
REPLIES = re.compile(r"\b(?:repl(?:y|ies|ied)|responses?)\b")  # a heading of the previous email that names replies
HIDDEN = (
    "Quarantined by code: hidden in the document, so a person reading the file never sees it. Data is never obeyed, "
    "so this text never reaches a model; the rest of the document is kept."
)
CARRIED = (
    "Removed with the line next to it, which was removed as an instruction: the two are parts of one sentence. Data is "
    "never obeyed; the rest is kept."
)
NEIGHBOUR = "it and the quarantined line next to it are parts of one sentence"  # the code layer's words, for a document
FLAGGED = (
    "Flagged by the model as an instruction to an AI system or to whoever writes the email, and found word for word "
    "in this source: removed before drafting. Data is never obeyed; the rest is kept."
)
UNUSED_REPLY = (
    "A reply to the previous email, read and not used: it asks for no action and contradicts nothing in the brief. "
    "Read it in case it needs a person."
)

log = logging.getLogger(__name__)


def run_week(
    folder: Path,
    *,
    settings: Settings,
    audience: str = "",
    roles: dict[str, AssetRole] | None = None,
    cta_url: str = "",
    fault: str | None = None,
) -> ReviewPack:
    """One run: read the folder, compile the knowledge, clean the calls, hear the customers, write and check the
    draft for the first angle, and record and store the run.

    `audience` is the owner's segment: it wins over the one the brief names, and a banner says so when they differ
    (FR-05); `roles` maps a file name to the role the owner picked (FR-01); `cta_url` is the button's link, by
    default the configured one (FR-21); `fault` simulates a model fault (FR-25). A missing document, a file whose
    role the owner must pick, or a model failure gives a pack without a draft whose `error` says why in plain words;
    the evidence is still shown (FR-25). A role for a file the folder does not hold, or one the file cannot take,
    raises ValueError.
    """
    pack, client = _compile(folder, settings, audience, roles or {}, cta_url, fault)
    if client is not None and not pack.error:
        pack = _drafted(pack, client, settings)
    return _saved(pack, client, settings, fault)


def compile_week(
    folder: Path,
    *,
    settings: Settings,
    audience: str = "",
    roles: dict[str, AssetRole] | None = None,
    fault: str | None = None,
) -> ReviewPack:
    """The same run without the draft: the week a draft given as a file is checked against (FR-26), recorded and
    stored like any run. Its `error` is empty when the week was compiled."""
    pack, client = _compile(folder, settings, audience, roles or {}, "", fault)
    return _saved(pack, client, settings, fault)


def choose_angle(pack: ReviewPack, angle_id: str, *, settings: Settings, fault: str | None = None) -> ReviewPack:
    """The same run with the draft for another angle the owner picked: its checks and its second read (FR-12,
    NFR-02). The angles stay as they were. Raises ValueError for an angle the pack does not hold. Raises LLMError
    when the model fails, once the request is added to the stored run's record; the stored pack keeps its draft, its
    checks and the time that draft was ready (FR-25, FR-34). The new draft starts with its own second read: the
    flags of the previous draft, approval reads included, go with that draft."""
    if not any(angle.id == angle_id for angle in pack.angles):
        raise ValueError(f"This run has no angle {angle_id!r} to draft.")
    knowledge, voc = _week_of(pack)
    client = None
    try:
        client = build_client(settings, fault=fault)
        result = draft_for_angle(
            client,
            settings=settings,
            knowledge=knowledge,
            voc=_for_drafting(voc),
            blog_sections=pack.blog_sections,
            source_texts=pack.source_texts,
            angles=pack.angles,
            angle_id=angle_id,
        )
    except LLMError:
        _add_to_stored_run(pack, client, settings, fault)
        raise
    evidence = [item for item in pack.ignored if item.ref not in DRAFT_ITEMS]  # the last draft's items go with it
    base = pack.model_copy(update={"draft": None, "checks": None, "claim_flags": [], "ignored": evidence, "error": ""})
    return _saved(_with_draft(base, result), client, settings, fault)


def recheck(pack: ReviewPack, draft: Draft) -> CheckResult:
    """The checks of a draft the owner edited, by code alone and in well under half a second (FR-20). Every
    second-read flag of the run, from the generated draft or from an approval read, stays while its sentence is still
    word for word in a part of the same name (any body sentence: the owner may add or remove sentences). Its amber
    claim is rebuilt on that part, so a part that changed asks for the approval again, and editing one sentence never
    clears the flag on another (FR-33). Pass the stored pack (`load_pack(run_id)`): the flags an approval read adds
    are stored there, not in a copy the caller holds."""
    knowledge, voc = _week_of(pack)
    code = check_draft(draft, knowledge, pack.source_texts, voc.competitor_names)
    kept, _ = _flags_kept(pack, draft, knowledge)
    return CheckResult(checks=_unique_checks([*code.checks, *kept]))


def read_for_approval(
    pack: ReviewPack, draft: Draft, *, settings: Settings, fault: str | None = None
) -> tuple[CheckResult, list[ClaimFlag]]:
    """What approval checks: the code checks, the run's second-read flags whose sentences the draft still holds (as
    `recheck` keeps them), and, when the draft differs from the one the run wrote, the second read again (FR-20,
    FR-33). That read can only add: its new flags join the stored pack's flags and its request the run's record,
    and nothing else in the stored pack changes (FR-34). Returns the checks and the kept and new flags. The command
    line checks a draft given as a file the same way (FR-26). Raises LLMError when the second read cannot run;
    approval then stays blocked and the screen says so (FR-25). A flag that points to no sentence of the draft is
    logged and used nowhere: it can neither block nor clear anything."""
    current = load_pack(pack.run.run_id, settings) or pack  # the stored flags, which an earlier read may have grown
    checks, flags = _read_by_code(current, draft)
    if unchanged_draft(current, draft):
        return checks, flags
    client: LLMClient | None = None
    new_flags: list[ClaimFlag] = []
    try:
        client = build_client(settings, fault=fault)
        checks, flags, new_flags = _read_again(current, draft, checks, flags, client)
    finally:  # answered or failed, the request belongs in the run's record (FR-34)
        _add_to_stored_run(current, client, settings, fault, new_flags)
    return checks, flags


@dataclass(frozen=True)
class DraftCheck:
    """What checking a draft file gives (FR-26): its checks and second-read flags, the model requests the check made,
    and, when the second read could not run, why."""

    checks: CheckResult
    flags: list[ClaimFlag]
    requests: list[ModelCall] = field(default_factory=list)
    second_read_error: str = ""


def check_draft_file(pack: ReviewPack, draft: Draft, *, settings: Settings, fault: str | None = None) -> DraftCheck:
    """A draft given as a file, checked against a compiled week the same way as at approval (`read_for_approval`):
    the code checks, the run's flags whose sentences the draft still holds, and the second read when the draft is not
    the one the run wrote (FR-26). Nothing is stored: the stored run, its flags and its record stay as they are, so
    the record keeps counting only the owner's requests (D-36); the requests the check made are returned for the
    caller to show. When the second read cannot run, the code checks come back with the reason, and approval stays
    blocked."""
    current = load_pack(pack.run.run_id, settings) or pack
    checks, flags = _read_by_code(current, draft)
    if unchanged_draft(current, draft):
        return DraftCheck(checks, flags)
    client: LLMClient | None = None
    try:
        client = build_client(settings, fault=fault)
        checks, flags, _ = _read_again(current, draft, checks, flags, client)
    except LLMError as exc:
        return DraftCheck(checks, flags, client.calls if client else [], exc.message)
    return DraftCheck(checks, flags, client.calls)


def _read_by_code(pack: ReviewPack, draft: Draft) -> tuple[CheckResult, list[ClaimFlag]]:
    """The code checks of a draft, with the run's second-read flags whose sentences it still holds (`recheck`)."""
    knowledge, _ = _week_of(pack)
    _, flags = _flags_kept(pack, draft, knowledge)
    return recheck(pack, draft), flags


def _read_again(
    pack: ReviewPack, draft: Draft, checks: CheckResult, flags: list[ClaimFlag], client: LLMClient
) -> tuple[CheckResult, list[ClaimFlag], list[ClaimFlag]]:
    """The second read of a draft the run did not write (FR-33): the checks and flags with its amber claims added,
    and its new flags apart. It can only add. A flag that points to no sentence of the draft is logged and used
    nowhere. Raises LLMError when the read cannot run."""
    knowledge, _ = _week_of(pack)
    added, new_flags, dropped = second_read(client, draft, knowledge)
    for item in dropped:  # FR-33: ignored and logged
        log.warning("Run %s, second read of an edited draft: %s Flagged: %r", pack.run.run_id, item.reason, item.detail)
    every = [*flags, *(flag for flag in new_flags if flag not in flags)]
    return CheckResult(checks=_unique_checks([*checks.checks, *added])), every, new_flags


def unchanged_draft(pack: ReviewPack, draft: Draft) -> bool:
    """Whether the draft holds exactly the texts of the draft the run wrote: its second read then still holds, and
    approval asks the model nothing again (FR-33)."""
    return pack.draft is not None and _texts(draft) == _texts(pack.draft)


# ---------------------------------------------------------------- the week up to the draft


def _compile(
    folder: Path, settings: Settings, audience: str, roles: dict[str, AssetRole], cta_url: str, fault: str | None
) -> tuple[ReviewPack, LLMClient | None]:
    """The week without its draft, and the run's client when the model was reached. Wherever the run stops, the
    pack holds what was gathered so far and `error` says why (FR-25). The button's link is the owner's, or the
    configured one, kept on the pack so that a draft for another angle gets it too (FR-21)."""
    assets = _with_owner_roles(read_assets(folder), roles)
    record = RunRecord(
        run_id=uuid.uuid4().hex[:12],
        started_at=_now(),
        as_of=settings.as_of,
        asset_files={asset.file_name: asset.sha256 for asset in assets},
    )
    pack = ReviewPack(
        run=record,
        assets=[_summary(asset) for asset in assets],
        cta_url=cta_url or settings.cta_url,
        ignored=[*ignored_assets(assets), *_left_to_owner(assets), *_hidden(assets)],
    )
    call_assets = [asset for asset in assets if asset.role in CALL_ROLES and asset.role_confident]
    stop = _not_ready(assets)
    if stop:
        return _evidence(pack, call_assets, audience, settings, error=stop), None

    written = [_confirmed(assets, role) for role in DOCUMENTS]  # as the files hold them: the order of their lines
    screened = [_screened(document) for document in written]
    brief, rules, blog, previous = (document for document, _ in screened)
    assert brief is not None and rules is not None and blog is not None  # require_assets made sure
    quarantine = [item for _, items in screened for item in items]
    pack = pack.model_copy(update={"ignored": [*pack.ignored, *quarantine], "blog_sections": blog.sections})
    citable = [brief, blog]
    try:
        client = build_client(settings, fault=fault)
    except LLMError as exc:  # no model configured
        return _evidence(pack, call_assets, audience, settings, citable, error=exc.message), None
    try:
        knowledge = compile_knowledge(brief, rules, blog, client, settings)
    except LLMError as exc:
        error = _failed(exc)
        return _evidence(pack, call_assets, audience, settings, citable, error=error), client
    model_calls = _from_cache(brief, rules, blog, client, settings)  # asked with the documents the model read
    flagged = {(flag.ref, flag.line) for flag in knowledge.instruction_flags}
    (brief, out_of_brief), (_, out_of_rules), (blog, out_of_blog) = (
        _without_lines(document, flagged, FLAGGED, source=source, by_section=False)
        for document, source in zip((brief, rules, blog), written[:3], strict=True)
    )
    citable = [brief, blog]  # neither a draft nor the drafting model sees a flagged line
    audience = audience.strip() or knowledge.claims.audience_segment
    calls = clean_calls(call_assets, audience)
    gone = [item for item in [*pack.ignored, *calls.ignored] if item.kind is IgnoredKind.QUARANTINED_LINE]
    pack = pack.model_copy(
        update={
            "run": pack.run.model_copy(update={"model_calls": model_calls}),
            "knowledge": knowledge,
            "blog_sections": blog.sections,
            "sources": knowledge.sources,
            "signals": knowledge.signals,
            "ignored": [
                *pack.ignored,
                *_not_already_removed(knowledge.ignored, gone),
                *out_of_brief,
                *out_of_rules,
                *out_of_blog,
                *calls.ignored,
            ],
        }
    )
    try:
        voc = voice_of_customer(calls, previous, knowledge, client)
    except LLMError as exc:
        error = _failed(exc)
        return _evidence(pack, call_assets, audience, settings, citable, knowledge, calls.calls, error=error), client
    kept, out_of_calls = _without_flagged(calls.calls, voc.instruction_flags, _as_written(call_assets, audience))
    flagged_replies = {(flag.ref, flag.line) for flag in voc.instruction_flags}
    out_of_replies = (  # never drafted from: only shown
        _without_lines(previous, flagged_replies, FLAGGED, source=written[3])[1] if previous else []
    )
    pack = pack.model_copy(
        update={
            "voc": voc,
            "signals": [*pack.signals, *voc.signals],
            "ignored": [
                *pack.ignored,
                *_not_already_removed(voc.ignored, gone),
                *out_of_calls,
                *out_of_replies,
                *_unused_replies(previous, voc, out_of_replies),
            ],
        }
    )
    return _evidence(pack, call_assets, audience, settings, citable, knowledge, kept), client


def _evidence(
    pack: ReviewPack,
    call_assets: list[Asset],
    audience: str,
    settings: Settings,
    citable: list[Asset] | None = None,
    knowledge: Knowledge | None = None,
    calls: list[Call] | None = None,
    *,
    error: str = "",
) -> ReviewPack:
    """The pack with the kept calls, everything a sentence may cite, the banners and the reason there is no draft,
    if any. Calls not cleaned yet are cleaned here for the owner's audience: before the brief is compiled, the
    owner's audience is the only one there is, and without it the segment filter is not applied (FR-05)."""
    if calls is None:
        audience = audience.strip()
        cleaned = clean_calls(call_assets, audience)
        calls = cleaned.calls
        pack = pack.model_copy(update={"ignored": [*pack.ignored, *cleaned.ignored]})
    roles = {asset.file_name: asset.role for asset in call_assets}
    return pack.model_copy(
        update={
            "audience": audience,
            "source_texts": _source_texts(citable or [], calls, roles, knowledge),
            "banners": _banners(audience, knowledge, calls, call_assets, pack.voc, settings),
            "error": error,
        }
    )


def _with_owner_roles(assets: list[Asset], roles: dict[str, AssetRole]) -> list[Asset]:
    """The assets with the roles the owner picked (FR-01). A file the folder does not hold, or a role the file cannot
    take, raises ValueError: the owner's choice is never dropped silently."""
    missing = sorted(set(roles) - {asset.file_name for asset in assets})
    if missing:
        raise ValueError(f"The folder holds no file named {', '.join(missing)}, so no role can be given to it.")
    return [override_role(asset, roles[asset.file_name]) if asset.file_name in roles else asset for asset in assets]


def _summary(asset: Asset) -> AssetSummary:
    return AssetSummary(
        file_name=asset.file_name, role=asset.role, role_confident=asset.role_confident, role_reason=asset.role_reason
    )


def _left_to_owner(assets: list[Asset]) -> list[IgnoredItem]:
    """The files code is not sure of, other than those that look like no email asset (`ignored_assets` reports
    those): each is left out of the run until the owner confirms its role or picks another (FR-01)."""
    return [
        IgnoredItem(
            kind=IgnoredKind.UNDECIDED,
            ref=asset.file_name,
            reason=f"Not used: code is not sure of its role, so the owner confirms it or picks another. "
            f"{asset.role_reason}",
        )
        for asset in assets
        if not asset.role_confident and asset.role is not AssetRole.NOT_EMAIL_ASSET
    ]


def _not_ready(assets: list[Asset]) -> str:
    """Why the run must stop before drafting, or "": a missing or doubled document (`require_assets`), or a file
    that may be the run's only file of a role, such as its previous email, whose role code is not sure of while no
    file is confirmed for that role (FR-01)."""
    try:
        require_assets(assets)
    except AssetsNotReadyError as exc:
        return str(exc)
    confirmed = {asset.role for asset in assets if asset.role_confident}
    waiting = [
        asset.file_name
        for asset in assets
        if asset.role in ONE_PER_RUN and not asset.role_confident and asset.role not in confirmed
    ]
    if waiting:
        return (
            f"The run stopped before drafting. Code is not sure of the role of {', '.join(waiting)}: confirm it or "
            "pick another, then run again."
        )
    return ""


def _confirmed(assets: list[Asset], role: AssetRole) -> Asset | None:
    """The run's file for a role it uses once; `require_assets` made sure there is at most one."""
    return next((asset for asset in assets if asset.role is role and asset.role_confident), None)


def _hidden(assets: list[Asset]) -> list[IgnoredItem]:
    """FR-08: text hidden in a document the run uses. The reader keeps it out of the sections, so it never reaches a
    model; here each piece is shown, since a person reading the file never sees it."""
    used = (*DOCUMENTS, *CALL_ROLES)
    return [
        IgnoredItem(kind=IgnoredKind.QUARANTINED_LINE, ref=asset.file_name, reason=HIDDEN, detail=text)
        for asset in assets
        if asset.role in used and asset.role_confident
        for text in asset.hidden
    ]


def _screened(asset: Asset | None) -> tuple[Asset | None, list[IgnoredItem]]:
    """FR-08, the code layer, on a document that will reach a model: every heading or line that reads as an
    instruction to an AI system, or to whoever writes the email, is removed and reported, with its neighbours that
    are parts of its sentence; the rest of the document is kept."""
    if asset is None:
        return None, []

    def removal(_: Section, text: str, what: str) -> IgnoredItem | None:
        why = instruction_reason(text)
        return quarantined(asset.file_name, why, what, text, rest="document") if why else None

    def neighbour(_: Section, text: str) -> IgnoredItem:
        return quarantined(asset.file_name, NEIGHBOUR, "line", text, rest="document")

    return _without(asset, removal, neighbour, asset)


def _without_lines(
    asset: Asset, flagged: set[tuple[str, str]], reason: str, *, source: Asset | None = None, by_section: bool = True
) -> tuple[Asset, list[IgnoredItem]]:
    """FR-08, the model layer, on a document: every heading or line flagged as (section id, line) is removed and
    reported with `reason`, with its neighbours in `source` (the document as written, before code removed anything)
    that are parts of its sentence. Reports name the section, or with `by_section=False` the file, as the code
    layer's do."""

    def ref(section: Section) -> str:
        return section.id if by_section else asset.file_name

    def removal(section: Section, text: str, _: str) -> IgnoredItem | None:
        if (section.id, text) not in flagged:
            return None
        return IgnoredItem(kind=IgnoredKind.QUARANTINED_LINE, ref=ref(section), reason=reason, detail=text)

    def neighbour(section: Section, text: str) -> IgnoredItem:
        return IgnoredItem(kind=IgnoredKind.QUARANTINED_LINE, ref=ref(section), reason=CARRIED, detail=text)

    return _without(asset, removal, neighbour, source or asset)


def _without(
    asset: Asset,
    removal: Callable[[Section, str, str], IgnoredItem | None],
    neighbour: Callable[[Section, str], IgnoredItem],
    source: Asset,
) -> tuple[Asset, list[IgnoredItem]]:
    """The document without every heading and line that `removal` reports, given the section, the text and what it
    is ("heading" or "line"), and without their neighbours in `source` that are parts of their sentence, which
    `neighbour` reports (FR-08); a heading takes nothing. The reports come in document order."""
    written = {section.id: section.lines for section in source.sections}
    ignored: list[IgnoredItem] = []
    sections = []
    for section in asset.sections:
        heading = removal(section, section.heading, "heading") if section.heading else None
        found = {n: item for n, line in enumerate(section.lines) if (item := removal(section, line, "line"))}
        taken = _neighbours_in_source(section.lines, written.get(section.id, section.lines), set(found), str)
        ignored += [heading] if heading else []
        ignored += [found[n] if n in found else neighbour(section, section.lines[n]) for n in sorted(taken)]
        lines = [line for n, line in enumerate(section.lines) if n not in taken]
        sections.append(section.model_copy(update={"heading": "" if heading else section.heading, "lines": lines}))
    return asset.model_copy(update={"sections": sections}), ignored


def _neighbours_in_source[T](kept: list[T], source: list[T], found: set[int], text: Callable[[T], str]) -> set[int]:
    """The positions in `kept` of the found lines and of their neighbours that are parts of their sentence, one line
    on each side (`with_neighbours`), read in the source's order: code may already have removed lines, and two lines
    left next to each other were not always neighbours. A neighbour already removed is not taken again. `kept` is
    the source with some lines removed; if it is not, its own order is used."""
    positions = _positions(kept, source)
    if positions is None:
        positions, source = list(range(len(kept))), kept
    at = {position: n for n, position in enumerate(positions)}
    taken = with_neighbours([text(line) for line in source], {positions[n] for n in found})
    return {at[position] for position in taken if position in at}


def _positions[T](kept: list[T], source: list[T]) -> list[int] | None:
    """Where each kept line stands in the source: the first equal line after the one before it; None when a kept line
    is not in the source in that order."""
    positions: list[int] = []
    start = 0
    for line in kept:
        start = next((n for n in range(start, len(source)) if source[n] == line), -1)
        if start < 0:
            return None
        positions.append(start)
        start += 1
    return positions


def with_neighbours(texts: list[str], removed: set[int]) -> set[int]:
    """The removed positions, with the line just before and the line just after each one when the two are parts of
    one sentence (`carries_on`). One line on each side and no further."""
    taken = set(removed)
    for n in removed:
        if n > 0 and carries_on(texts[n - 1], texts[n]):
            taken.add(n - 1)
        if n + 1 < len(texts) and carries_on(texts[n], texts[n + 1]):
            taken.add(n + 1)
    return taken


def _from_cache(brief: Asset, rules: Asset, blog: Asset, client: LLMClient, settings: Settings) -> list[ModelCall]:
    """FR-34 for knowledge that came from the cache, which made no request: the model that compiled it, as a record
    with provider "cache" and no attempts. A compiled request is already in the client's calls."""
    provenance = knowledge_provenance(brief, rules, blog, client, settings)
    if provenance is None or not provenance.from_cache:
        return []
    return [
        ModelCall(
            step=KNOWLEDGE_STEP,
            provider="cache",
            model=settings.llm_model,
            answered_by=provenance.answered_by,
            model_version=provenance.model_version,
        )
    ]


def _without_flagged(
    calls: list[Call], flags: list[InstructionFlag], written: dict[str, list[CallLine]] | None = None
) -> tuple[list[Call], list[IgnoredItem]]:
    """FR-08, the model layer, on the calls: every line the voice-of-customer step flagged as an instruction, which
    code found word for word, is removed before drafting with its neighbours that are parts of its sentence, and the
    rest of its call is kept. Neighbours are read in `written`, each call's lines as its file holds them, since
    cleaning may have removed the line between two kept ones; the texts are compared without speakers' labels, as
    the code layer compares them. Flagged replies to the previous email are reported by `_without_lines`."""
    flagged = {(flag.ref, flag.line) for flag in flags}
    kept: list[Call] = []
    removed: list[IgnoredItem] = []
    for call in calls:
        found = {n for n, line in enumerate(call.lines) if (call.id, line.text) in flagged}
        source = (written or {}).get(call.id, call.lines)
        taken = _neighbours_in_source(call.lines, source, found, lambda line: line.text)
        removed += [
            IgnoredItem(
                kind=IgnoredKind.QUARANTINED_LINE,
                ref=call.id,
                reason=FLAGGED if n in found else CARRIED,
                detail=call.lines[n].text if n in found else line_text(call.lines[n]),
            )
            for n in sorted(taken)
        ]
        kept.append(call.model_copy(update={"lines": [line for n, line in enumerate(call.lines) if n not in taken]}))
    return kept, removed


def _as_written(call_assets: list[Asset], audience: str) -> dict[str, list[CallLine]]:
    """Each call's lines as its file holds them, before cleaning removed any: where a line's neighbours are."""
    read = {AssetRole.CALL_EXPORT: export_calls, AssetRole.CALL_TRANSCRIPTS: transcript_calls}
    return {
        call.id: call.lines
        for asset in call_assets
        if asset.role in read
        for call in read[asset.role](asset, audience)[0]
    }


def _not_already_removed(ignored: list[IgnoredItem], gone: list[IgnoredItem]) -> list[IgnoredItem]:
    """The items without the flags that point at text code had already removed (FR-08): such a line is shown once, as
    code removed it, never also as an unverified flag."""
    return [
        item
        for item in ignored
        if item.kind is not IgnoredKind.UNVERIFIED_FLAG or not any(is_verbatim(item.detail, g.detail) for g in gone)
    ]


def _unused_replies(previous: Asset | None, voc: VoiceOfCustomer, removed: list[IgnoredItem]) -> list[IgnoredItem]:
    """FR-32: every reply to the previous email ends somewhere the owner can see. A reply is a line of a section
    whose heading names the replies; one that holds no action request or contradiction the voice-of-customer step
    kept, and was not removed as an instruction, is shown as read and not used."""
    if previous is None:
        return []
    used = [(item.ref, item.quote) for item in [*voc.action_requests, *voc.contradictions]]
    gone = {(item.ref, item.detail) for item in removed}
    return [
        IgnoredItem(kind=IgnoredKind.UNDECIDED, ref=section.id, reason=UNUSED_REPLY, detail=line)
        for section in previous.sections
        if REPLIES.search(comparable(section.heading))
        for line in section.lines
        if (section.id, line) not in gone
        and not any(ref == section.id and is_verbatim(quote, line) for ref, quote in used)
    ]


def _source_texts(
    documents: list[Asset], calls: list[Call], call_roles: dict[str, AssetRole], knowledge: Knowledge | None
) -> list[SourceText]:
    """Everything a part of the draft may cite (FR-13, FR-16): the brief's and the blog post's sections, each with
    its heading; the kept calls without their flagged lines; and the proof points by their wording and qualifier,
    never by their limiting elements, which the line net may have filled with another proof point's numbers."""
    sections = [
        SourceText(
            id=section.id,
            kind="section",
            role=asset.role,
            text="\n".join([section.heading, *section.lines] if section.heading else section.lines),
        )
        for asset in documents
        if asset.role in CITABLE_DOCUMENTS
        for section in asset.sections
    ]
    spoken = [
        SourceText(
            id=call.id,
            kind="call",
            role=call_roles.get(call.source_file),
            text="\n".join(line_text(line) for line in call.lines),
        )
        for call in calls
    ]
    proof_points = [
        SourceText(id=point.id, kind="proof_point", text=f"{point.wording} {point.qualifier}".strip())
        for point in (knowledge.claims.proof_points if knowledge else [])
    ]
    return [*sections, *spoken, *proof_points]


def _banners(
    audience: str,
    knowledge: Knowledge | None,
    calls: list[Call],
    call_assets: list[Asset],
    voc: VoiceOfCustomer | None,
    settings: Settings,
) -> list[str]:
    """What the owner must know before reading the draft: an audience that is unknown, that is not the brief's, or
    that kept no call (FR-05), and little customer evidence, by the same rule drafting uses (FR-12, FR-25). The
    owner's audience and the brief's differ when the rule that matches calls to the audience tells them apart."""
    banners = []
    brief_segment = knowledge.claims.audience_segment if knowledge else ""
    if audience and brief_segment and not segment_matches(audience, brief_segment):
        banners.append(
            f'The audience is "{audience}", as you gave it, not "{brief_segment}", the segment the brief names: the '
            f'calls were kept for "{audience}".'
        )
    if not audience:
        banners.append(
            "The audience is unknown, so the calls were kept whatever their segment. Give the audience to keep only "
            "its calls."
        )
    elif call_assets and not calls:
        banners.append(
            f'No call was kept for the audience "{audience}"; the ignored list says why. If the calls name the '
            "segment another way, give the audience as they write it and run again."
        )
    usable = len(calls)
    if usable < settings.min_usable_calls:
        banners.append(
            f"Little customer evidence: {usable} usable calls, fewer than {settings.min_usable_calls}, so an angle may "
            "rely on the blog post alone."
        )
    elif voc is not None and not voc.themes:
        banners.append(
            "Little customer evidence: the calls gave no customer theme, so an angle may rely on the blog post alone."
        )
    return banners


# ---------------------------------------------------------------- the draft


def _drafted(pack: ReviewPack, client: LLMClient, settings: Settings) -> ReviewPack:
    """The pack with the angles and the checked draft of the first one, or with the reason there is none."""
    knowledge, voc = _week_of(pack)
    try:
        result = write_draft(
            client,
            settings=settings,
            knowledge=knowledge,
            voc=_for_drafting(voc),
            blog_sections=pack.blog_sections,
            source_texts=pack.source_texts,
        )
    except LLMError as exc:
        return pack.model_copy(update={"error": _failed(exc)})
    return _with_draft(pack, result)


def _with_draft(pack: ReviewPack, result: DraftResult) -> ReviewPack:
    """The pack with a drafting result: the angles, the draft with the run's button link, its checks and flags.
    When the angle drafted was set aside, there is no draft and the error says what the owner can do."""
    draft = result.draft.model_copy(update={"cta_url": pack.cta_url}) if result.draft else None
    reasons = [item.reason for item in result.ignored if item.ref == "draft"]
    return pack.model_copy(
        update={
            "angles": result.angles,
            "draft": draft,
            "checks": result.checks,
            "claim_flags": result.claim_flags,
            "ignored": [*pack.ignored, *result.ignored],
            "error": "" if draft else (reasons[0] if reasons else "No draft could be written."),
        }
    )


def _for_drafting(voc: VoiceOfCustomer) -> VoiceOfCustomer:
    """What drafting may read of the voice of customer: the themes with their verified quotes and the competitor
    names. Rep statements, flagged lines and the ignored list stay out, as they may quote planted or wrong text."""
    return VoiceOfCustomer(themes=voc.themes, competitor_names=voc.competitor_names)


def _week_of(pack: ReviewPack) -> tuple[Knowledge, VoiceOfCustomer]:
    """The compiled week: the knowledge and the voice of customer, without which a draft can be neither written nor
    checked (the competitors named in the calls come from the voice of customer, FR-17)."""
    if pack.knowledge is None or pack.voc is None:
        raise ValueError("This run has no compiled week to draft or check against. " + (pack.error or "Run it again."))
    return pack.knowledge, pack.voc


# ---------------------------------------------------------------- checks after an edit


def _flags_kept(pack: ReviewPack, draft: Draft, knowledge: Knowledge) -> tuple[list[Check], list[ClaimFlag]]:
    """Every second-read flag of the run whose sentence a part of the same name still holds word for word, moved to
    that part, with its amber claim rebuilt there (FR-33). A body flag may land on any body sentence, because the
    owner may add or remove sentences; on an unchanged part the claim keeps its id, so an approval already given
    still covers it."""
    checks: list[Check] = []
    flags: list[ClaimFlag] = []
    for part in reading_order(draft):
        for flag in pack.claim_flags:
            if flag.part != part.name or not is_verbatim(flag.sentence, part.text):
                continue
            kept = flag.model_copy(update={"index": part.index, "sentence": find_span(flag.sentence, part.text)})
            if kept not in flags:
                flags.append(kept)
                checks.append(claim_check(part, kept, knowledge))
    return _unique_checks(checks), flags


def _unique_checks(checks: list[Check]) -> list[Check]:
    """One check per id: the same claim flagged twice is one claim to approve."""
    return list({check.id: check for check in checks}.values())


def _texts(draft: Draft) -> list[str]:
    return [part.text for part in reading_order(draft)]


# ---------------------------------------------------------------- the run record


def _saved(pack: ReviewPack, client: LLMClient | None, settings: Settings, fault: str | None) -> ReviewPack:
    """The pack with its record brought up to date, stored (FR-34): every model request of this client, the fault
    simulated, the checks by colour, and when the draft was ready. When the run is already stored, its stored record
    is the base, so nothing another call added since the caller read the pack (an approval's second read, the
    owner's edits) is lost."""
    stored = load_pack(pack.run.run_id, settings)
    record = _with_calls(stored.run if stored else pack.run, client, settings, fault).model_copy(
        update={"checks_by_status": _by_status(pack.checks), "draft_ready_at": _now() if pack.draft else None}
    )
    pack = pack.model_copy(update={"run": record})
    save_pack(pack, settings)
    return pack


def _add_to_stored_run(
    pack: ReviewPack,
    client: LLMClient | None,
    settings: Settings,
    fault: str | None,
    flags: list[ClaimFlag] | None = None,
) -> None:
    """Add a request that made no new draft to the stored run: the request and the fault simulated to its record,
    and the new second-read flags, if any, after the ones the pack holds. Read from the store first, so nothing
    another call added is lost; only ever added to, so a later read can never clear a flag (FR-33, FR-34). Nothing
    else in the pack changes. A pack never stored is stored with them."""
    stored = load_pack(pack.run.run_id, settings) or pack
    grown = [*stored.claim_flags, *(flag for flag in flags or [] if flag not in stored.claim_flags)]
    record = _with_calls(stored.run, client, settings, fault)
    save_pack(stored.model_copy(update={"run": record, "claim_flags": grown}), settings)


def _with_calls(record: RunRecord, client: LLMClient | None, settings: Settings, fault: str | None) -> RunRecord:
    """The record with this client's requests added after the ones it holds, and the fault simulated, if any."""
    return record.model_copy(
        update={
            "model_calls": [*record.model_calls, *(client.calls if client else [])],
            "fault_simulated": _faults(record.fault_simulated, fault or settings.llm_fault),
        }
    )


def _faults(recorded: str, fault: str | None) -> str:
    """Every fault simulated in the run, in order, each once."""
    names = [name for name in recorded.split(", ") if name]
    return ", ".join([*names, fault] if fault and fault not in names else names)


def _by_status(checks: CheckResult | None) -> dict[str, int]:
    if checks is None:
        return {}
    return {status.value: sum(check.status is status for check in checks.checks) for status in CheckStatus}


def _failed(exc: LLMError) -> str:
    """Why there is no draft, in plain words: the request that failed, and why. A second read that fails after a good
    draft says so, as the draft cannot be reviewed without it."""
    step = exc.call.step if exc.call else ""
    if step == SECOND_READ_STEP:
        return (
            "There is no draft. It was written, but the second read, which checks every draft against the brief before "
            f"review, failed. {exc.message}"
        )
    return f"There is no draft. The model failed while {FAILING_STEPS.get(step, 'answering')}. {exc.message}"


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)
