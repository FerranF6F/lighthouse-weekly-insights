"""Shared data models: the only interface between modules (docs/design.md, "Code structure").

Every step receives and returns these models, so steps can be built in parallel and changed without touching each
other. Fields hold what is read from the week's assets at run time; nothing here belongs to one particular kit.
Only the lead changes this file (CLAUDE.md).
"""

from __future__ import annotations

import datetime as dt
import hashlib
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict

DraftPartName = Literal["subject", "preview", "greeting", "body", "cta", "sign_off", "draft"]


class Contract(BaseModel):
    """Base of every contract: unknown fields are an error, so a typo cannot pass silently."""

    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- step 1 · read the assets


class AssetRole(StrEnum):
    """What a file is for the email, detected from its structure and content (FR-01)."""

    BRIEF = "brief"
    BLOG_POST = "blog_post"
    RULES = "rules"
    CALL_EXPORT = "call_export"
    CALL_TRANSCRIPTS = "call_transcripts"
    PREVIOUS_EMAIL = "previous_email"
    NOT_EMAIL_ASSET = "not_email_asset"
    UNKNOWN = "unknown"


ASSET_ROLE_NAMES = {  # each role as the pages name it, and My work's sentences
    AssetRole.BRIEF: "positioning brief",
    AssetRole.BLOG_POST: "blog post",
    AssetRole.RULES: "email rules",
    AssetRole.CALL_EXPORT: "call export",
    AssetRole.CALL_TRANSCRIPTS: "call transcripts",
    AssetRole.PREVIOUS_EMAIL: "previous email",
    AssetRole.NOT_EMAIL_ASSET: "not an email asset",
    AssetRole.UNKNOWN: "not sure",
}


class Section(Contract):
    """A heading and the lines under it, from a document; a section includes its heading (FR-01, FR-16)."""

    id: str  # "<asset key>#<n>", counted from 1 in document order, for example "3f2a9c1e#4"
    heading: str  # "" for text before the first heading
    level: int  # heading level; 0 for text before the first heading
    lines: list[str] = []  # paragraphs, list items and table rows, in order, as written


class Asset(Contract):
    """One file of the week, read and classified (FR-01)."""

    file_name: str
    sha256: str
    key: str  # the first 8 characters of sha256: names the file in section and call ids, whatever its role
    role: AssetRole
    role_confident: bool  # False: the owner confirms or picks the role
    role_reason: str  # plain words: why code chose this role
    title: str = ""
    sections: list[Section] = []  # documents
    columns: list[str] = []  # spreadsheets: the header row, as written
    rows: list[dict[str, str]] = []  # spreadsheets: one record per non-empty row; dates as YYYY-MM-DD
    hidden: list[str] = []  # documents: text hidden in the file, kept out of sections; quarantined and shown (FR-08)


class AssetSummary(Contract):
    """What the review screen shows about one file: its role and why (FR-01, FR-22)."""

    file_name: str
    role: AssetRole
    role_confident: bool
    role_reason: str


class SourceText(Contract):
    """A citable piece of the week's assets: a section, a call or a proof point (FR-13, FR-16)."""

    id: str  # a section id, a call id or a proof point id
    kind: Literal["section", "call", "proof_point"]
    role: AssetRole | None = None  # the asset the text comes from; None for a proof point
    text: str


# ---------------------------------------------------------------- step 2 · compile the knowledge


class ProofPoint(Contract):
    """An approved claim with every element that limits it (FR-02, FR-16)."""

    id: str  # assigned by code in the brief's order, for example "PP1"
    wording: str  # verbatim from the brief
    qualifier: str = ""  # verbatim from the brief
    limiting_elements: list[str] = []  # verbatim parts of the wording and the qualifier a sentence must keep


class ForbiddenKind(StrEnum):
    """The kinds of claim a brief can forbid (FR-02, FR-17)."""

    GUARANTEE = "guarantee"
    ROADMAP = "roadmap"
    COMPETITOR = "competitor"
    OTHER = "other"


class ForbiddenRule(Contract):
    """A type of claim the brief does not allow (FR-02, FR-17)."""

    id: str
    kind: ForbiddenKind
    text: str  # verbatim from the brief


class KeyMessage(Contract):
    """An approved message of the brief (FR-02, FR-32)."""

    id: str
    text: str  # verbatim from the brief


class BannedWord(Contract):
    """A word the email must not use, and the document that bans it (FR-19)."""

    word: str
    source: AssetRole


class ClaimsRegister(Contract):
    """The closed list of what the email may claim, compiled from the brief and verified against it (FR-02)."""

    brief_version: str = ""
    audience_segment: str = ""  # as the brief names it; calls match it ignoring case, punctuation, spaces, a plural s
    proof_points: list[ProofPoint] = []
    forbidden: list[ForbiddenRule] = []
    competitors: list[str] = []  # competitor names the brief itself gives, each verbatim in the brief (FR-17)
    key_messages: list[KeyMessage] = []
    use_words: list[str] = []
    banned_words: list[BannedWord] = []  # the union of the brief's and the rules' lists


class ChecklistItem(Contract):
    """One item of the pre-send checklist, and whether the app checks it (FR-03, FR-22)."""

    text: str  # verbatim from the rules, or written by code for a limit it could not read ("check it by hand")
    checked_by_app: bool


class FormatRules(Contract):
    """Format rules read from the rules document; None means the document sets no such limit (FR-03, FR-15)."""

    subject_max_chars: int | None = None
    subject_allows_all_caps: bool = True
    subject_max_emoji: int | None = None
    preview_max_chars: int | None = None
    preview_may_repeat_subject: bool = True
    body_min_words: int | None = None
    body_max_words: int | None = None
    proof_points_required: int | None = None
    required_parts: list[str] = []  # verbatim, for example "one hook sentence"; checked by a person
    cta_starts_with_verb: bool = False
    greeting: str = ""
    sign_off: str = ""
    checklist: list[ChecklistItem] = []
    audience_rules: list[str] = []  # contact-policy exclusions, verbatim, shown to the owner


class ProductFact(Contract):
    """A current product fact from the week's published content, verified verbatim (FR-31)."""

    id: str
    feature: str
    description: str
    introduced: str = ""  # as written, for example a month
    introduced_on: dt.date | None = None  # resolved by code; used to flag outdated rep answers (FR-10)
    source_id: str  # the section it comes from
    quote: str  # the verbatim text it is taken from
    in_brief: bool


class Freshness(StrEnum):
    """Whether a source is within its review rhythm on the "as of" date (FR-04)."""

    CURRENT = "current"
    DUE = "due"
    OVERDUE = "overdue"
    UNKNOWN = "unknown"


class SourceInfo(Contract):
    """A source with its owner and freshness (FR-04, FR-28)."""

    role: AssetRole
    file_name: str
    title: str = ""
    version: str = ""
    last_updated: dt.date | None = None
    owner: str = ""  # "" means no owner
    owner_from: Literal["asset", "config", "none"] = "none"
    review_rhythm: str = ""  # weekly | monthly | quarterly | yearly, or "" when unknown
    status: Freshness = Freshness.UNKNOWN
    notes: list[str] = []  # verbatim notes the document makes about itself
    used_by: list[str] = []  # ids of the apps that read it


class Knowledge(Contract):
    """What step 2 compiles from the brief, the rules and the blog post (FR-02, FR-03, FR-04, FR-31)."""

    claims: ClaimsRegister
    rules: FormatRules
    product_facts: list[ProductFact] = []
    sources: list[SourceInfo] = []
    ignored: list[IgnoredItem] = []  # extracted items dropped because they are not verbatim in their source
    signals: list[Signal] = []  # overdue sources and product facts not in the brief
    instruction_flags: list[InstructionFlag] = []  # lines of the brief, rules or blog post the model flagged (FR-08)


# ---------------------------------------------------------------- step 3 · clean the calls


class CallLine(Contract):
    """One line of a call: the speaker label as written, and what was said."""

    speaker: str  # "" when the line has no label
    text: str


class Call(Contract):
    """One customer call, from the call export or from a transcript document (FR-05 to FR-08)."""

    id: str  # the export's own id when it has one, otherwise "<asset key>#t<n>"
    source_file: str
    date: dt.date | None = None
    segment: str = ""
    language: str = ""
    metadata: dict[str, str] = {}  # every other field, as written
    lines: list[CallLine] = []


class IgnoredKind(StrEnum):
    """Why something was left out or changed; every case is shown to the reviewer (constitution, principle 4)."""

    OTHER_SEGMENT = "other_segment"
    DUPLICATE = "duplicate"
    FAILED_RECORDING = "failed_recording"
    PADDING_COLLAPSED = "padding_collapsed"
    QUARANTINED_LINE = "quarantined_line"
    NOT_EMAIL_ASSET = "not_email_asset"
    UNVERIFIED_EXTRACTION = "unverified_extraction"
    UNVERIFIED_FLAG = "unverified_flag"
    UNREADABLE = "unreadable"  # a file, or the calls in it, that code could not read reliably: a person checks it
    UNDECIDED = "undecided"  # verified, but code cannot decide it (an answer with no date): a person checks it


class IgnoredItem(Contract):
    """Something the app dropped, quarantined or changed, with its reason in plain words (FR-22)."""

    kind: IgnoredKind
    ref: str  # a call id, a file name or a register item id
    reason: str
    detail: str = ""  # for example the quarantined line, or the length before and after collapsing


class CleanCalls(Contract):
    """The usable calls and the report of what cleaning dropped or changed (FR-05 to FR-08)."""

    calls: list[Call] = []
    ignored: list[IgnoredItem] = []


# ---------------------------------------------------------------- step 4 · voice of customer


class Quote(Contract):
    """A customer's words in the original language, with an English translation (FR-09)."""

    call_id: str
    text: str  # verbatim from the call
    language: str
    english: str


class Theme(Contract):
    """A customer theme with the calls behind it, counted by code (FR-09)."""

    id: str
    label: str  # in English
    call_ids: list[str] = []
    by_language: dict[str, int] = {}
    first_date: dt.date | None = None
    last_date: dt.date | None = None
    quotes: list[Quote] = []


class RepIssueKind(StrEnum):
    """What is wrong with something a rep said (FR-10, FR-11)."""

    GUARANTEE = "guarantee"
    ROADMAP = "roadmap"
    WRONG_ANSWER = "wrong_answer"
    OUTDATED_ANSWER = "outdated_answer"


class RepIssue(Contract):
    """Something a rep said that is not allowed, wrong or outdated; a signal, never copy (FR-10, FR-11)."""

    call_id: str
    kind: RepIssueKind
    quote: str  # verbatim from the call
    date: dt.date | None = None
    explanation: str
    product_fact_id: str = ""  # for wrong and outdated answers


class Contradiction(Contract):
    """Field evidence that contradicts a proof point or a key message of the brief (FR-32)."""

    ref: str  # a call id, or the section id of the previous email's replies
    target_id: str  # a proof point id or a key message id
    quote: str  # verbatim
    explanation: str


class ActionRequest(Contract):
    """A reply to the previous email that asks for an action (FR-32)."""

    ref: str  # the section id of the reply
    quote: str  # verbatim
    action: str  # plain words, for example a removal from the list


class InstructionFlag(Contract):
    """A line the model flagged as an instruction to an AI system, removed before drafting (FR-08)."""

    ref: str  # a call id, or a section id: a reply to the previous email, or the brief, the rules or the blog post
    line: str  # must match a line of that call or section verbatim


class VoiceOfCustomer(Contract):
    """What the week's calls and replies say, verified against them and counted by code (FR-08 to FR-11, FR-32)."""

    themes: list[Theme] = []
    rep_issues: list[RepIssue] = []
    contradictions: list[Contradiction] = []
    action_requests: list[ActionRequest] = []
    competitor_names: list[str] = []  # each one found verbatim in a call
    instruction_flags: list[InstructionFlag] = []
    ignored: list[IgnoredItem] = []  # model output dropped because it is not verbatim in its source
    signals: list[Signal] = []  # rep issues, outdated answers, contradictions and action requests


# ---------------------------------------------------------------- step 5 · angles and draft


class Angle(Contract):
    """One way to frame the email: a blog section and the customer theme behind it (FR-12)."""

    id: str
    title: str
    rationale: str
    blog_section_id: str
    theme_id: str = ""
    evidence_calls: int = 0  # filled by code from the theme (FR-09), never by the model
    evidence_by_language: dict[str, int] = {}  # filled by code


class DraftPart(Contract):
    """The subject, the preview, a body sentence or the button, with the sources it cites (FR-13)."""

    text: str
    source_ids: list[str] = []  # everything the part cites: section, call and proof point ids (FR-13, FR-16)
    proof_point_ids: list[str] = []  # the proof points the part uses, also listed in source_ids (FR-15)


class Draft(Contract):
    """A structured, traceable email draft (FR-13)."""

    angle_id: str
    subject: DraftPart
    preview: DraftPart
    greeting: str
    body: list[DraftPart]
    cta: DraftPart
    cta_url: str = ""
    sign_off: str


# ---------------------------------------------------------------- step 6 · check the draft


class CheckStatus(StrEnum):
    """Green passes. A warning is shown and does not block. Amber is a claim that blocks until its owner
    approves it. Red blocks until the text changes (FR-20)."""

    GREEN = "green"
    WARNING = "warning"
    AMBER = "amber"
    RED = "red"


class Check(Contract):
    """One check on one part of the draft, with the exact span and what to do, in plain words (FR-15 to FR-22)."""

    id: str  # a hash of requirement, rule, part, index, the part's full text and the span: an edit gives a new id
    requirement: str  # for example "FR-16"
    status: CheckStatus
    part: DraftPartName
    index: int | None = None  # the body sentence, counted from 0
    span: str = ""  # the exact text the check is about
    reason: str  # what is wrong, or why it passes
    next_step: str = ""  # what the owner can do
    approver: str = ""  # for an amber claim: the owner who approves it, as the brief names it


class CheckResult(Contract):
    """Every check of one draft (FR-20)."""

    checks: list[Check] = []

    def blocking(self, approved_ids: frozenset[str] = frozenset()) -> list[Check]:
        """The checks that stop approval: every red one, and every amber claim whose id is not approved. An
        approval names a check id, and the id changes with any edit to its part, so an edit opens it again."""
        return [
            check
            for check in self.checks
            if check.status is CheckStatus.RED or (check.status is CheckStatus.AMBER and check.id not in approved_ids)
        ]


class ClaimFlag(Contract):
    """A sentence the second read flags as a claim the register does not cover (FR-33)."""

    part: DraftPartName
    index: int | None = None
    sentence: str  # verbatim in the draft the second read read: the generated one, or an edited one at approval
    kind: Literal["promise", "comparison", "result", "product_fact"]
    reason: str


# ---------------------------------------------------------------- the Marketing OS layer


class Team(Contract):
    """A team of the Marketing OS: which apps it sees and which owner names stand for it (FR-27, FR-29)."""

    id: str
    name: str
    owner_names: list[str] = []  # an owner named in an asset belongs to the team when it contains one of these
    apps: list[str] = []  # ids of the apps the team sees, for example "weekly_email" or "approvals"


class AppInfo(Contract):
    """An app of the Marketing OS and the team that owns it (FR-27, FR-29)."""

    id: str
    name: str
    owner: str  # a team id


class TeamsConfig(Contract):
    """The teams configuration: the teams, the apps and where each kind of signal goes (FR-27, FR-29)."""

    teams: list[Team]
    apps: list[AppInfo] = []
    routing: dict[str, str] = {}  # signal kind -> a team id, or "source_owner", "brief_owner" or "app_owner"


class SignalKind(StrEnum):
    """The kinds of signal and, through the teams configuration, who owns each one (FR-29)."""

    SOURCE_OVERDUE = "source_overdue"
    PRODUCT_FACT_NOT_IN_BRIEF = "product_fact_not_in_brief"
    FIELD_CONTRADICTION = "field_contradiction"
    REP_ISSUE = "rep_issue"
    OUTDATED_ANSWERS = "outdated_answers"
    ACTION_REQUEST = "action_request"
    SOURCE_WITHOUT_OWNER = "source_without_owner"  # a source no document or configuration gives an owner (D-41)


class Evidence(Contract):
    """Where a signal comes from: a reference and, when there is one, the verbatim quote."""

    ref: str
    quote: str = ""


class Signal(Contract):
    """Something that needs action, routed to one owner team and remembered across runs (FR-29)."""

    key: str  # "<kind>:<12 hex of a hash of what it is about, or of its evidence>": the same in a later run
    kind: SignalKind
    title: str
    severity: Literal["high", "medium", "low"]
    evidence: list[Evidence] = []
    source_file: str = ""  # the source the signal is about, if any: teams whose apps use it see it too
    source_owner: str = ""  # the owner named by that source, used by routing
    owner_team: str = ""  # a team id, set by routing
    last_seen: dt.date | None = None
    count: int = 1

    @classmethod
    def create(
        cls, kind: SignalKind, title: str, severity: str, evidence: list[Evidence], *, about: str = "", **fields: object
    ) -> Signal:
        """A new signal whose key comes from its kind and what it is about, so that it is counted again in a later run
        instead of added twice (FR-29). `about` names what the signal is about when its quotes are the model's choice,
        which varies between runs (the claim contradicted, the call and what the rep said, D-52); without it, the key
        comes from the evidence, refs and quotes, in any order. Every step that raises a signal builds it here."""
        material = [about] if about else sorted(f"{item.ref}\x00{item.quote}" for item in evidence)
        digest = hashlib.sha256("\x01".join(material).encode("utf-8")).hexdigest()[:12]
        return cls(key=f"{kind}:{digest}", kind=kind, title=title, severity=severity, evidence=evidence, **fields)


class ApprovalRequest(Contract):
    """A request to a claim's owner to approve one exact sentence (FR-24, FR-30)."""

    id: str
    run_id: str = ""  # the run whose draft holds the sentence
    check_id: str
    claim: str  # the span of the amber check
    sentence: str  # the exact sentence; editing it opens the claim again
    source_ids: list[str] = []
    owner_team: str
    requested_by: str
    status: Literal["pending", "approved", "rejected"] = "pending"
    created_at: dt.datetime
    decided_at: dt.datetime | None = None
    note: str = ""  # with a rejection: why, or the wording its owner would accept, in one line (D-46)


class ModelCall(Contract):
    """One request to the model and what it took: retries, fallback, repair (FR-25, FR-34)."""

    step: str
    provider: str
    model: str  # the configured main model
    answered_by: str = ""  # the model that answered: the main one or the fallback
    model_version: str = ""  # as reported by the provider
    attempts: int = 0
    repairs: int = 0
    fallback_used: bool = False
    input_tokens: int | None = None
    output_tokens: int | None = None
    latency_ms: int = 0
    error: str = ""  # why the request failed, if it did


class OwnerEdit(Contract):
    """A part of the draft the owner changed before approving it (FR-23, FR-34)."""

    part: DraftPartName
    index: int | None = None
    before: str
    after: str


class RunRecord(Contract):
    """One run, recorded to show whether the app is working and whether quality drifts (FR-34)."""

    run_id: str
    started_at: dt.datetime
    as_of: dt.date
    asset_files: dict[str, str] = {}  # file name -> sha256
    model_calls: list[ModelCall] = []
    fault_simulated: str = ""
    checks_by_status: dict[str, int] = {}
    owner_edits: list[OwnerEdit] = []
    draft_ready_at: dt.datetime | None = None
    approved_at: dt.datetime | None = None
    minutes_to_approval: float | None = None


class ReviewPack(Contract):
    """Everything the owner sees on the review screen, produced by one run (FR-22)."""

    run: RunRecord
    assets: list[AssetSummary] = []
    audience: str = ""  # the segment the calls were kept for: the brief's, or the one the owner gave (FR-05)
    cta_url: str = ""  # the button's link for this run: the owner's, or the configured one (FR-21)
    knowledge: Knowledge | None = None  # the rules the draft is checked against, also after an edit
    blog_sections: list[Section] = []  # the blog post as the model reads it: drafting another angle needs it (FR-12)
    source_texts: list[SourceText] = []  # everything a part can cite, for re-checking and traceability
    sources: list[SourceInfo] = []
    banners: list[str] = []  # for example "little customer evidence" or "no model configured"
    ignored: list[IgnoredItem] = []
    voc: VoiceOfCustomer | None = None
    angles: list[Angle] = []
    draft: Draft | None = None
    checks: CheckResult | None = None
    claim_flags: list[ClaimFlag] = []  # every flag of the run, approval reads included: match them by sentence
    signals: list[Signal] = []
    error: str = ""  # why there is no draft, in plain words


class DraftResult(Contract):
    """What drafting returns: the angles, the draft after at most one repair, its checks and the second read
    (FR-12, FR-13, FR-14, FR-33)."""

    angles: list[Angle] = []
    draft: Draft | None = None
    checks: CheckResult | None = None
    claim_flags: list[ClaimFlag] = []
    ignored: list[IgnoredItem] = []  # for example second-read flags that point to no sentence of the draft


Knowledge.model_rebuild()
VoiceOfCustomer.model_rebuild()
