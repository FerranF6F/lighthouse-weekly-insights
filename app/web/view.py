"""Step 7 · The review screen: what the screen shows, in plain words (FR-01, FR-05, FR-12, FR-20, FR-22, FR-24,
FR-30, NFR-07).

The page is a thin renderer: everything it shows is put together here from the review pack, the checks of the
owner's current draft and the approval requests, so what the owner sees can be tested without a browser. The words
come from the pack (every check carries its reason and next step); this module only labels, groups and counts. The
one exception is an amber claim its owner decided on in the approvals inbox: approved, it is shown green; rejected,
it says so and asks for a rewrite (FR-30). The other is an amber claim no team can approve, because its owner matches
no team or is the team that writes the email: it offers no Ask and says to rewrite it, or to name its owner (D-49).

No requirement id reaches the screen (NFR-07): each check is shown under a plain title for its kind ("Numbers and
proof points"), the groups that block approval first. The ids stay in the JSON, for the command line and the tests.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from ..contracts import (
    Angle,
    ApprovalRequest,
    AssetRole,
    Check,
    CheckResult,
    CheckStatus,
    Draft,
    DraftPart,
    Freshness,
    IgnoredItem,
    IgnoredKind,
    ReviewPack,
    SourceText,
    TeamsConfig,
)
from ..marketing_os.approvals import NO_TEAM_WORDS, decision_words, no_team_reason
from .edits import draft_key, sentence_of

STATUS_ORDER = {CheckStatus.RED: 0, CheckStatus.AMBER: 1, CheckStatus.WARNING: 2, CheckStatus.GREEN: 3}
STATUS_WORDS = {  # the same words as the "check" table of STATES in common.js; a test keeps them in step
    CheckStatus.RED: "Must change",
    CheckStatus.AMBER: "Needs approval",
    CheckStatus.WARNING: "To check",
    CheckStatus.GREEN: "Passes",
}
CHECK_TITLES = {  # the plain title each kind of check is shown under, in the order the screen lists them
    "FR-17": "Promises, roadmap and competitors",
    "FR-16": "Numbers and proof points",
    "FR-18": "Product facts",
    "FR-33": "Claims to confirm",
    "FR-19": "Words to avoid",
    "FR-15": "Format",
    "FR-13": "Sources",
    "FR-04": "Sources",
}
OTHER_CHECKS = "Other checks"
TITLE_ORDER = [*dict.fromkeys(CHECK_TITLES.values()), OTHER_CHECKS]
PART_ORDER = ["subject", "preview", "greeting", "body", "cta", "sign_off", "draft"]
PART_LABELS = {
    "subject": "Subject",
    "preview": "Preview",
    "greeting": "Greeting",
    "cta": "Button",
    "sign_off": "Sign-off",
    "draft": "Whole draft",
}
ROLE_NAMES = {
    AssetRole.BRIEF: "positioning brief",
    AssetRole.BLOG_POST: "blog post",
    AssetRole.RULES: "email rules",
    AssetRole.CALL_EXPORT: "call export",
    AssetRole.CALL_TRANSCRIPTS: "call transcripts",
    AssetRole.PREVIOUS_EMAIL: "previous email",
    AssetRole.NOT_EMAIL_ASSET: "not an email asset",
    AssetRole.UNKNOWN: "not sure",
}
IGNORED_WORDS = {  # (one, more than one)
    IgnoredKind.OTHER_SEGMENT: ("call from another segment", "calls from other segments"),
    IgnoredKind.DUPLICATE: ("duplicate call", "duplicate calls"),
    IgnoredKind.FAILED_RECORDING: ("failed recording", "failed recordings"),
    IgnoredKind.PADDING_COLLAPSED: ("call with repeated lines collapsed", "calls with repeated lines collapsed"),
    IgnoredKind.QUARANTINED_LINE: (
        "line addressed to AI systems (quarantined)",
        "lines addressed to AI systems (quarantined)",
    ),
    IgnoredKind.NOT_EMAIL_ASSET: ("file that is not an email asset", "files that are not email assets"),
    IgnoredKind.UNVERIFIED_EXTRACTION: (
        "item the model read that is not in its source (dropped)",
        "items the model read that are not in their source (dropped)",
    ),
    IgnoredKind.UNVERIFIED_FLAG: (
        "model flag that points to no text (dropped)",
        "model flags that point to no text (dropped)",
    ),
    IgnoredKind.UNREADABLE: ("file or call that could not be read", "files or calls that could not be read"),
    IgnoredKind.UNDECIDED: (
        "item the app could not decide: check it by hand",
        "items the app could not decide: check them by hand",
    ),
}
LANGUAGE_NAMES = {  # common language codes; a code not listed is shown as it is
    "ar": "Arabic",
    "cs": "Czech",
    "da": "Danish",
    "de": "German",
    "el": "Greek",
    "en": "English",
    "es": "Spanish",
    "fi": "Finnish",
    "fr": "French",
    "it": "Italian",
    "ja": "Japanese",
    "nb": "Norwegian",
    "nl": "Dutch",
    "no": "Norwegian",
    "pl": "Polish",
    "pt": "Portuguese",
    "sv": "Swedish",
    "tr": "Turkish",
    "zh": "Chinese",
}
EXCERPT = 600  # characters of a source shown under a part
TRANSCRIPT = re.compile(r"#t(\d+)$")  # a call from a transcript document: "<asset key>#t<n>" (contracts.Call)
DETAIL = 300  # characters of an ignored item's detail


# ---------------------------------------------------------------- the pack


def pack_view(pack: ReviewPack) -> dict[str, Any]:
    """Everything the screen shows about one run, apart from the checks of the current draft."""
    rules = pack.knowledge.rules if pack.knowledge else None
    return {
        "run_id": pack.run.run_id,
        "as_of": pack.run.as_of.isoformat(),
        "audience": pack.audience,
        "cta_url": pack.cta_url,
        "approved_at": pack.run.approved_at.isoformat() if pack.run.approved_at else "",
        "error": pack.error,
        "banners": pack.banners,
        "assets": [
            {
                "file_name": asset.file_name,
                "role": asset.role.value,
                "role_label": ROLE_NAMES[asset.role],
                "confident": asset.role_confident,
                "reason": asset.role_reason,
            }
            for asset in pack.assets
        ],
        "role_choices": [
            {"value": role.value, "label": ROLE_NAMES[role]} for role in AssetRole if role is not AssetRole.UNKNOWN
        ],
        "angles": [_angle(angle, pack) for angle in pack.angles],
        "why_angle": _why_angle(pack),
        "draft": _draft(pack.draft, pack.source_texts, claim_places(pack)) if pack.draft else None,
        "used": used(pack),
        "limits": {
            "subject": rules.subject_max_chars if rules else None,
            "preview": rules.preview_max_chars if rules else None,
        },
        "ignored": _ignored(pack),
        "manual": {
            "checklist": [item.text for item in rules.checklist if not item.checked_by_app] if rules else [],
            "required_parts": list(rules.required_parts) if rules else [],
            "audience_rules": list(rules.audience_rules) if rules else [],
        },
        "sources": [
            {
                "file_name": source.file_name,
                "role_label": ROLE_NAMES[source.role],
                "version": source.version,
                "last_updated": source.last_updated.isoformat() if source.last_updated else "",
                "owner": source.owner or "no owner",
                "status": source.status.value,
                "note": _freshness_note(source.status, source.review_rhythm, source.owner),
            }
            for source in pack.sources
        ],
    }


def evidence_words(angle: Angle) -> str:
    """The customer evidence behind an angle, counted by code (FR-09, FR-12)."""
    if not angle.evidence_calls:
        return "No customer calls behind it: it relies on the blog post alone."
    named = [
        (LANGUAGE_NAMES.get(code.strip().lower(), code), count) for code, count in angle.evidence_by_language.items()
    ]
    by_count = sorted(named, key=lambda item: (-item[1], item[0]))
    languages = ", ".join(f"{count} in {language}" for language, count in by_count)
    calls = _count(angle.evidence_calls, "call", "calls")
    verb = "asks" if angle.evidence_calls == 1 else "ask"
    return f"{calls} {verb} about this" + (f" ({languages})" if languages else "") + "."


def _angle(angle: Angle, pack: ReviewPack) -> dict[str, Any]:
    section = next((section for section in pack.blog_sections if section.id == angle.blog_section_id), None)
    return {
        "id": angle.id,
        "title": angle.title,
        "rationale": angle.rationale,
        "chosen": pack.draft is not None and pack.draft.angle_id == angle.id,
        "blog_section": section.heading if section else angle.blog_section_id,
        "evidence": evidence_words(angle),
    }


def _why_angle(pack: ReviewPack) -> dict[str, Any] | None:
    """The angle of the current draft, with the blog section it uses and the customer theme behind it."""
    angle = next((angle for angle in pack.angles if pack.draft and angle.id == pack.draft.angle_id), None)
    if angle is None:
        return None
    theme = next((theme for theme in (pack.voc.themes if pack.voc else []) if theme.id == angle.theme_id), None)
    return {
        **_angle(angle, pack),
        "theme": theme.label if theme else "",
        "calls": [evidence_label(call_id, pack) for call_id in theme.call_ids] if theme else [],
        "quotes": [
            {
                "call": evidence_label(quote.call_id, pack),  # "call transcript 2", never its id
                "text": quote.text,
                "english": quote.english if quote.english != quote.text else "",
            }
            for quote in (theme.quotes if theme else [])
        ],
    }


def _draft(draft: Draft, source_texts: list[SourceText], places: dict[str, str]) -> dict[str, Any]:
    """Every part of the draft with the sources it cites, each with a label and the text it holds."""
    sources = {text.id: text for text in source_texts}

    def part(draft_part: DraftPart) -> dict[str, Any]:
        cited = dict.fromkeys([*draft_part.source_ids, *draft_part.proof_point_ids])
        return {
            "text": draft_part.text,
            "sources": [source_view(source_id, sources.get(source_id), places) for source_id in cited],
        }

    return {
        "angle_id": draft.angle_id,
        "key": draft_key(draft),
        "subject": part(draft.subject),
        "preview": part(draft.preview),
        "greeting": draft.greeting,
        "body": [part(sentence) for sentence in draft.body],
        "cta": part(draft.cta),
        "cta_url": draft.cta_url,
        "sign_off": draft.sign_off,
    }


USED_GROUPS = ["Proof points", "Key messages", "Brief sections", "Blog sections", "Other sections", "Calls"]


def used(pack: ReviewPack) -> list[dict[str, Any]]:
    """What the draft uses and where (D-51): each item a part cites, once, by group (`USED_GROUPS`), with its label,
    the start of its text, the file it comes from and the parts that cite it ("Subject", "Sentence 2"), in the order
    the draft first cites it. Built from each part's sources as the run wrote them."""
    if pack.draft is None:
        return []
    texts = {text.id: text for text in pack.source_texts}
    places = claim_places(pack)
    claims = pack.knowledge.claims if pack.knowledge else None
    key_messages = {item.id for item in claims.key_messages} if claims else set()
    files = {asset.role: asset.file_name for asset in reversed(pack.assets)}  # the first file of each role
    draft = pack.draft
    parts = [("subject", None, draft.subject), ("preview", None, draft.preview)]
    parts += [("body", index, sentence) for index, sentence in enumerate(draft.body)] + [("cta", None, draft.cta)]
    items: dict[str, dict[str, Any]] = {}
    for name, index, part in parts:
        for source_id in dict.fromkeys([*part.source_ids, *part.proof_point_ids]):
            text = texts.get(source_id)
            if source_id not in items:
                view = source_view(source_id, text, places)
                if source_id in key_messages:
                    group, role = "Key messages", AssetRole.BRIEF
                elif text is not None and text.kind == "proof_point":
                    group, role = "Proof points", AssetRole.BRIEF
                elif text is not None and text.kind == "call":
                    group, role = "Calls", text.role
                elif text is not None and text.role is AssetRole.BRIEF:
                    group, role = "Brief sections", text.role
                elif text is not None and text.role is AssetRole.BLOG_POST:
                    group, role = "Blog sections", text.role
                else:
                    group, role = "Other sections", text.role if text else None
                items[source_id] = {
                    "group": group,
                    "label": view["label"],
                    "quote": _cut(" ".join(view["text"].split()), 140),
                    "file": files.get(role, "") if role else "",
                    "used_in": [],
                }
            where = part_label(name, index)
            if where not in items[source_id]["used_in"]:
                items[source_id]["used_in"].append(where)
    return sorted(items.values(), key=lambda item: USED_GROUPS.index(item["group"]))


def claim_places(pack: ReviewPack | None) -> dict[str, str]:
    """Each proof point and key message of the brief, by id, as a person names it: by its place in the brief
    ("positioning brief: proof point 1"), never by the id code gave it (NFR-07)."""
    claims = pack.knowledge.claims if pack and pack.knowledge else None
    if claims is None:
        return {}
    brief = ROLE_NAMES[AssetRole.BRIEF]
    places = {item.id: f"{brief}: proof point {n}" for n, item in enumerate(claims.proof_points, 1)}
    return places | {item.id: f"{brief}: key message {n}" for n, item in enumerate(claims.key_messages, 1)}


def source_view(source_id: str, text: SourceText | None, places: dict[str, str] | None = None) -> dict[str, str]:
    """A source a part cites, with a label a person reads and the start of its text (also shown in the inbox).
    `places` names the brief's claims (`claim_places`)."""
    if text is None:
        return {"id": source_id, "label": f"{source_id} (not in this week's documents)", "text": ""}
    if text.kind == "proof_point":
        label = (places or {}).get(source_id, f"{ROLE_NAMES[AssetRole.BRIEF]}: proof point {source_id}")
    elif text.kind == "call":
        number = TRANSCRIPT.search(source_id) if text.role is AssetRole.CALL_TRANSCRIPTS else None
        if number:
            label = f"call transcript {number.group(1)}"
        else:
            label = f"{source_id} (call export)" if text.role is AssetRole.CALL_EXPORT else f"call {source_id}"
    else:
        heading = text.text.strip().splitlines()[0] if text.text.strip() else source_id
        label = f"{ROLE_NAMES[text.role] if text.role else 'document'}: {_cut(heading, 60)}"
    return {"id": source_id, "label": label, "text": _cut(text.text, EXCERPT)}


def evidence_label(ref: str, pack: ReviewPack | None, file_name: str = "") -> str:
    """Where a piece of a signal's evidence comes from, in words, never by the id code gave it (NFR-07): a proof
    point or a key message by its place in the brief ("positioning brief: proof point 1"); a section or a call a
    sentence can cite as the review screen names it ("blog post: 4. Use…", "call transcript 3"); a role by its name;
    a section of another document by its file and its number; anything else by its file. `file_name` is the file the
    signal store found for the ref, "" when it found none. The review screen names what a run left out the same way."""
    places = claim_places(pack)
    if ref in places:
        return places[ref]
    texts = {text.id: text for text in pack.source_texts} if pack else {}
    if ref in texts:
        return source_view(ref, texts[ref])["label"]
    if ref in {role.value for role in AssetRole}:
        return ROLE_NAMES[AssetRole(ref)]
    key, hashed, number = ref.partition("#")
    if hashed and pack and not file_name:  # "<asset key>#<n>": the key names the file, whatever its role
        file_name = {digest[:8]: name for name, digest in pack.run.asset_files.items()}.get(key, "")
    roles = {asset.file_name: asset.role for asset in pack.assets} if pack else {}
    transcript = TRANSCRIPT.search(ref)
    if transcript and roles.get(file_name) is AssetRole.CALL_TRANSCRIPTS:  # a call left out is not a source text
        return f"call transcript {transcript.group(1)}"
    if hashed and file_name and number.isdigit():
        return f"{file_name}: section {number}"
    return f"{file_name}: {ref}" if file_name and ref != file_name else file_name or ref  # an export's own call id


def _ignored(pack: ReviewPack) -> dict[str, Any]:
    """What the run left out or changed, counted by kind, and every item with its reason (constitution, principle 4).
    Items kept by the knowledge and the voice-of-customer steps are shown too, once each."""
    items: dict[tuple[str, str, str, str], IgnoredItem] = {}
    for item in [
        *pack.ignored,
        *(pack.knowledge.ignored if pack.knowledge else []),
        *(pack.voc.ignored if pack.voc else []),
    ]:
        items.setdefault((item.kind, item.ref, item.reason, item.detail), item)
    views = [
        (
            item.kind,
            {
                "kind": IGNORED_WORDS[item.kind][0],
                "label": evidence_label(item.ref, pack),
                "reason": item.reason,
                "detail": _cut(item.detail, DETAIL),
            },
        )
        for item in items.values()
    ]
    groups = []
    for kind in IgnoredKind:  # one group per kind, in a fixed order, each titled with its count
        of_kind = [view for item_kind, view in views if item_kind is kind]
        if of_kind:
            line = _count(len(of_kind), *IGNORED_WORDS[kind])
            if kind is IgnoredKind.OTHER_SEGMENT and pack.audience:
                line += f" (the audience is {pack.audience})"
            groups.append({"title": line, "items": of_kind})
    return {"count": len(views), "groups": groups}


def _freshness_note(status: Freshness, rhythm: str, owner: str) -> str:
    who = owner or "no owner"
    review = f"its {rhythm} review" if rhythm else "review"
    if status is Freshness.OVERDUE:
        return f"Overdue for {review} (owner: {who}). It does not block approval; check it is still current."
    if status is Freshness.DUE:
        return f"Due for {review} (owner: {who}). It does not block approval."
    if status is Freshness.UNKNOWN:
        return "Its review date is unknown. It does not block approval."
    return ""


# ---------------------------------------------------------------- the checks


def checks_view(
    result: CheckResult,
    requests: list[ApprovalRequest],
    approved: frozenset[str],
    draft: Draft | None = None,
    config: TeamsConfig | None = None,
    app: str = "",
) -> dict[str, Any]:
    """The checks of the owner's current draft, most serious first, each with what to do and, for an amber claim,
    where its approval request stands; and whether approval is blocked, in plain words (FR-20, FR-22, FR-24, FR-30).
    `draft` is the draft the checks are about, so a rejected sentence moved in it shows as rejected. With the teams
    configuration (`config`), a claim whose owner matches no team, or is the team that owns the `app`, is marked
    (`no_team`, D-49): it can be neither sent nor decided, and a request for it stored before then waits on no one.
    `to_send` holds the sentences to send for approval: the amber claims of one sentence that share an owner, not
    sent yet, go with one Ask (D-50). `counts` counts the checks by colour, except amber, counted in sentences.
    The checks panel reads `rows`, what stands before approval by sentence, `worth_a_look`, the warnings, and
    `passed` (D-51)."""
    by_check = _requests_of(result, requests, draft)
    blocking = result.blocking(approved)
    blocking_ids = {check.id for check in blocking}
    no_team = {
        check.id: reason
        for check in blocking
        if config is not None and check.status is CheckStatus.AMBER and _open(by_check.get(check.id))
        for reason in [no_team_reason(check.approver, config, app)]
        if reason
    }
    shown = sorted(  # by the colour shown, so an approved claim counts and sorts as green
        (
            _check(check, by_check.get(check.id), check.id in blocking_ids, no_team.get(check.id, ""))
            for check in result.checks
        ),
        key=lambda view: (STATUS_ORDER[view["status"]], PART_ORDER.index(view["part"]), view["index"] or 0),
    )
    counts = Counter(view["status"] for view in shown)
    # what needs approval is counted in sentences, by sentence and owner, as `to_send` and the reasons count it (D-50)
    counts["amber"] = len(
        {(view["part"], view["index"], view["approver"]) for view in shown if view["status"] == "amber"}
    )
    return {
        "checks": shown,
        "groups": _groups(shown),
        "counts": {status.value: counts[status.value] for status in CheckStatus},
        "blocked": bool(blocking),
        "to_send": to_send(blocking, by_check, frozenset(no_team), draft),
        "rows": rows(shown),
        "worth_a_look": [view for view in shown if view["status"] == "warning" and not view["changed"]],  # the AI
        # check's state says what changed (D-51)
        "passed": [view for view in shown if view["status"] == "green"],
        "approve_label": approve_label(blocking, by_check, frozenset(no_team)),
        "blocking_reasons": blocking_reasons(blocking, by_check, frozenset(no_team)),
    }


# A row's state, in the order one wins over another: what must change, then a rejection, then a claim no team can
# approve, then one to send, then one waiting (D-51). Each with the action the row offers.
ROW_STATES = {
    "must_change": "show",
    "rejected": "show",
    "no_team": "show",
    "needs_approval": "ask",
    "waiting": "",
}


def rows(views: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What stands before approval, one row per sentence in reading order (D-51): its state in plain words, its
    findings each in one line marked "AI" or "Code" (the same words found for several numbers of one proof point are
    one line, with their spans), and the one action that applies: "ask" with the claims one Ask sends, "show" to
    rewrite it, or none while it waits."""
    by_part: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for view in views:
        if view["blocks"]:
            by_part.setdefault((view["part"], view["index"] or 0), []).append(view)
    entries = []
    for (part, _index), found in sorted(by_part.items(), key=lambda item: (PART_ORDER.index(item[0][0]), item[0][1])):
        ambers = [view for view in found if view["status"] == "amber"]
        requests = [view["request"] for view in ambers if view["request"]]
        rejected = next((request for request in requests if request["status"] == "rejected"), None)
        stuck = next((view for view in ambers if view["no_team"]), None)
        askable = [view["id"] for view in ambers if view["can_ask"]]
        owner = next((request["owner"] for request in requests), "") or next(
            (view["approver"] for view in ambers if view["approver"]), "the brief's owner"
        )
        if any(view["status"] == "red" for view in found):
            state, words, why = "must_change", "Must change", ""
        elif rejected:
            state, words, why = "rejected", f"Rejected by {rejected['owner']}", rejected["note"]
        elif stuck:
            state, words, why = "no_team", "No team can approve this", stuck["next_step"]
        elif askable:
            state, words, why = "needs_approval", f"Needs {_possessive(owner)} approval", ""
        else:
            state, words, why = "waiting", f"Waiting on {owner}", ""
        entries.append(
            {
                "part": part,
                "index": found[0]["index"],
                "part_label": found[0]["part_label"],
                "state": state,
                "state_words": words,
                "why": why,
                "owner": owner,
                "action": ROW_STATES[state],
                "check_ids": askable,
                "findings": _lines(found),
            }
        )
    return entries


def _possessive(name: str) -> str:
    """ "PMM Independents'", "Product Marketing's": a name with its possessive ending."""
    return f"{name}'" if name.endswith("s") else f"{name}'s"


def _lines(views: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A row's findings, one line each, marked by who found it: "AI" for the second read's claims, "Code" for every
    other check. Findings with the same words are one line, with every span they were found on."""
    lines: dict[tuple[str, str, str], dict[str, Any]] = {}
    for view in views:
        by = view["by"]
        line = lines.setdefault(
            (by, view["status"], view["reason"]),
            {"by": by, "status": view["status"], "words": view["reason"], "spans": [], "check_ids": []},
        )
        if view["span"] and view["span"] not in line["spans"]:
            line["spans"].append(view["span"])
        line["check_ids"].append(view["id"])
    return list(lines.values())


def to_send(
    blocking: list[Check], requests: dict[str, ApprovalRequest], no_team: frozenset[str], draft: Draft | None
) -> list[dict[str, Any]]:
    """The sentences whose amber claims are still to send, one entry per sentence and owner, in reading order: what
    one Ask sends together (D-50), with the claims it carries. A claim no team can approve is not among them."""
    groups: dict[tuple[str, int, str], list[Check]] = {}
    for check in blocking:
        if check.status is CheckStatus.AMBER and check.id not in requests and check.id not in no_team:
            groups.setdefault((check.part, check.index or 0, check.approver), []).append(check)
    entries = []
    for (part, _index, approver), checks in sorted(
        groups.items(), key=lambda item: (PART_ORDER.index(item[0][0]), item[0][1])
    ):
        whole = sentence_of(draft, checks[0])[0] if draft else ""
        entries.append(
            {
                "part": part,
                "index": checks[0].index,
                "part_label": part_label(part, checks[0].index),
                "owner": approver or "the brief's owner",
                "check_ids": [check.id for check in checks],
                "claims": [
                    "the whole sentence" if _bare(check.span) == _bare(whole) else check.span for check in checks
                ],
            }
        )
    return entries


def _bare(text: str) -> str:
    """A sentence or a claim without the spaces and the end mark around it, to tell a claim on the whole sentence."""
    return text.strip().rstrip(".!?").strip()


def _sentence_count(checks: list[Check]) -> int:
    """How many sentences these claims are in, counted as one Ask sends them: by sentence and owner (D-50)."""
    return len({(check.part, check.index, check.approver) for check in checks})


def _open(request: ApprovalRequest | None) -> bool:
    """Whether a claim's approval is still to come: never asked, or asked and waiting."""
    return request is None or request.status == "pending"


def check_title(requirement: str) -> str:
    """The plain title a check is shown under: "Numbers and proof points" for FR-16, never the id itself."""
    return CHECK_TITLES.get(requirement, OTHER_CHECKS)


def _groups(views: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The checks by title. A group that holds a more serious check comes first, so whatever blocks approval is on
    top; groups as serious as each other keep the screen's fixed order. Each group keeps its checks' order."""
    by_title: dict[str, list[dict[str, Any]]] = {}
    for view in views:
        by_title.setdefault(view["title"], []).append(view)
    groups = []
    for title, checks in by_title.items():
        worst = min((CheckStatus(view["status"]) for view in checks), key=STATUS_ORDER.__getitem__)
        groups.append(
            {
                "title": title,
                "status": worst.value,
                "open": sum(view["status"] != CheckStatus.GREEN.value for view in checks),
                "checks": checks,
            }
        )
    return sorted(
        groups, key=lambda group: (STATUS_ORDER[CheckStatus(group["status"])], TITLE_ORDER.index(group["title"]))
    )


def _requests_of(
    result: CheckResult, requests: list[ApprovalRequest], draft: Draft | None
) -> dict[str, ApprovalRequest]:
    """The approval request each check stands on: its own; or, for an amber claim with none, a rejected request of the
    same claim in the same sentence. Moving a sentence gives its check another id, but its owner rejected these words
    in this run, and asking again would only be refused (`approvals.request_approval`), so it shows as rejected."""
    by_check = {request.check_id: request for request in requests}
    rejected = {(request.claim, request.sentence): request for request in requests if request.status == "rejected"}
    if draft is None or not rejected:
        return by_check
    for check in result.checks:
        if check.status is CheckStatus.AMBER and check.id not in by_check:
            sentence, _ = sentence_of(draft, check)
            match = rejected.get((check.span or sentence, sentence))  # the claim as a request names it
            if match is not None:
                by_check[check.id] = match
    return by_check


def part_label(part: str, index: int | None) -> str:
    """How the screen names a part: "Subject", "Sentence 3", "Button"."""
    if part == "body" and index is not None:
        return f"Sentence {index + 1}"
    return PART_LABELS.get(part, part)


def approve_label(
    blocking: list[Check], requests: dict[str, ApprovalRequest], no_team: frozenset[str] = frozenset()
) -> str:
    """What the approve button says: why it is blocked, or that the draft can be approved."""
    reasons = blocking_reasons(blocking, requests, no_team)
    return "Approve and export: blocked, " + ", ".join(reasons) if reasons else "Approve and export"


def blocking_reasons(
    blocking: list[Check], requests: dict[str, ApprovalRequest], no_team: frozenset[str] = frozenset()
) -> list[str]:
    """Why approval is blocked, one plain reason per kind of blocker ("1 red check to fix", "1 sentence waiting on
    PMM"); empty when nothing blocks. What waits on an owner, or was rejected by one, is counted in sentences, as the
    inbox groups its cards (one per sentence and owner): a sentence can carry two claims, decided together. The
    claims still to send are counted in sentences too, since one Ask sends a sentence's claims for one owner (D-50),
    and so are the claims no team can approve (`no_team`, D-49), which only a rewrite clears."""
    reasons: list[str] = []
    reds = sum(check.status is CheckStatus.RED for check in blocking)
    if reds:
        reasons.append(f"{_count(reds, 'red check', 'red checks')} to fix")
    stuck = _sentence_count([check for check in blocking if check.id in no_team])
    if stuck:
        reasons.append(
            f"{_count(stuck, 'sentence', 'sentences')} no team can approve: rewrite {'it' if stuck == 1 else 'them'}"
        )
    ambers = [check for check in blocking if check.status is CheckStatus.AMBER and check.id not in no_team]
    unsent = [check for check in ambers if check.id not in requests]
    pending = [check for check in ambers if check.id in requests and requests[check.id].status == "pending"]
    rejected = [check for check in ambers if check.id in requests and requests[check.id].status == "rejected"]
    if pending:
        owners = sorted({check.approver or "the brief's owner" for check in pending})
        reasons.append(
            f"{_count(_sentences(pending, requests), 'sentence', 'sentences')} waiting on {', '.join(owners)}"
        )
    if unsent:
        reasons.append(f"{_count(_sentence_count(unsent), 'sentence', 'sentences')} to send for approval or rewrite")
    if rejected:
        owners = sorted({requests[check.id].owner_team or "the brief's owner" for check in rejected})
        count = _sentences(rejected, requests)
        them = "it" if count == 1 else "them"
        reasons.append(f"{_count(count, 'sentence', 'sentences')} rejected by {', '.join(owners)}: rewrite {them}")
    return reasons


def _sentences(checks: list[Check], requests: dict[str, ApprovalRequest]) -> int:
    """How many sentences these claims are in, one per part of the draft and owner, as the inbox counts its cards."""
    return len({(check.part, check.index, requests[check.id].owner_team) for check in checks})


def _check(check: Check, request: ApprovalRequest | None, blocks: bool, no_team: str = "") -> dict[str, Any]:
    """One check as the screen shows it. An amber claim that no longer blocks was approved by its owner for this
    exact sentence, so it is shown green; one its owner rejected says that these words cannot be sent (FR-30). One no
    team can approve (`no_team`, its reason) stays amber, offers no Ask and says what to do instead (D-49); a request
    for it stored before then says it waits on no one."""
    status, status_words, next_step = check.status, STATUS_WORDS[check.status], check.next_step
    if no_team:
        next_step = no_team
    if check.status is CheckStatus.AMBER and not blocks:
        status, status_words, next_step = CheckStatus.GREEN, "Approved by its owner", ""  # nothing left to do
    elif check.status is CheckStatus.AMBER and request is not None and request.status == "rejected":
        status_words = "Rejected by its owner"
        next_step = (
            "Rewrite or remove this sentence: its owner rejected these exact words. The new sentence is checked "
            "again and, if it still needs approval, can be sent again."
        )
    return {
        "id": check.id,
        "status": status.value,
        "status_words": status_words,
        "requirement": check.requirement,
        "title": check_title(check.requirement),
        "part": check.part,
        "index": check.index,
        "part_label": part_label(check.part, check.index),
        "span": check.span,
        "reason": check.reason,
        "next_step": next_step,
        "approver": check.approver,
        "blocks": blocks,
        "can_ask": check.status is CheckStatus.AMBER and request is None and not no_team,
        "no_team": bool(no_team),
        # who found it, "AI" (the second read) or "Code", and whether it only says the part changed since (D-45, D-51)
        "by": "AI" if check.requirement == "FR-33" and check.status is CheckStatus.AMBER else "Code",
        "changed": check.requirement == "FR-33" and check.status is CheckStatus.WARNING,
        "request": (_request(request) | ({"words": NO_TEAM_WORDS} if no_team else {})) if request else None,
    }


def _request(request: ApprovalRequest) -> dict[str, str]:
    """Where a claim's approval request stands: waiting, or its owner's decision with its time."""
    owner = request.owner_team or "the brief's owner"
    if request.status == "pending":
        words = f"Sent to {owner}: waiting for their approval."
    else:
        words = f"{decision_words(request)}."
    return {"id": request.id, "status": request.status, "owner": owner, "words": words, "note": request.note}


def _count(number: int, one: str, more: str) -> str:
    return f"{number} {one if number == 1 else more}"


def _cut(text: str, length: int) -> str:
    return text if len(text) <= length else text[: length - 1].rstrip() + "…"
