"""The Marketing OS · My work (FR-27): for the selected team, the email runs in progress with what each waits on,
and what waits on the team itself.

A team that sees the email app gets its latest runs, newest first, each with where it stands: no draft, draft ready,
waiting on other teams' approvals, or approved. The teams that approve a run's claims or own a source it reads see
the runs of the newest week too, with the reason in plain words, so they learn of the week's email while it is still a
draft, before it goes out (D-41); each item's `role` tells these apart. Each item leads to the team's own page, never
into an app the team does not use (D-48): the run for the team that writes it, the run's requests in the approvals
inbox for a team that approves its claims, the source it owns on the Sources page for a source's owner. Past weeks
stay with the team that writes the email.

A request waits on its owner while it is pending and its run is not approved (`approvals.waiting`), the rule the inbox
lists by, so My work and the inbox always count the same. A request names its owner as the week's brief does ("PMM,
hotels"); it belongs to the team whose owner name it contains (`teams.team_for_owner`, FR-29). An owner that matches
no team, or no owner at all, goes to the email app's owner team with a note, so no request waits on nobody. What waits
on a team is counted for approvals only: signals and sources are stored and routed by FR-29, and are not counted here
yet.
"""

from __future__ import annotations

import datetime as dt
from typing import Any
from urllib.parse import quote

from ..config import Settings
from ..contracts import ApprovalRequest, AssetRole, CheckStatus, ReviewPack, Team, TeamsConfig
from . import approvals, runs, teams

EMAIL_APP = "weekly_email"  # the app whose runs `runs.py` stores: the only app with work in progress so far
SOURCE_NAMES = {  # a source by its kind, as the Sources page names it (the web layer's own map cannot be imported here)
    AssetRole.BRIEF: "positioning brief",
    AssetRole.BLOG_POST: "blog post",
    AssetRole.RULES: "email rules",
    AssetRole.CALL_EXPORT: "call export",
    AssetRole.CALL_TRANSCRIPTS: "call transcripts",
    AssetRole.PREVIOUS_EMAIL: "previous email",
}


def my_work(team: Team, config: TeamsConfig, settings: Settings) -> dict[str, Any]:
    """What My work shows for this team (docs/design.md, "Wave 4: screens and API"): the email runs it has a part in,
    each with its role, the team's own work first and each group newest first, and the sentences that wait on its
    decision. A team that does not write the email sees only the runs of the newest week: the week's runs, the "as
    of" date of the newest run."""
    everything = approvals.inbox(settings)  # read once: every request, for the counts, the roles and the dates
    waiting = approvals.waiting(everything, settings)
    packs = runs.recent_packs(settings)  # newest first
    week = packs[0].run.as_of if packs else None
    items = []
    for pack in packs:
        asked = [request for request in everything if request.run_id == pack.run.run_id]
        role, why = _role(team, pack, asked, config)
        if role == "owner" or (role and pack.run.as_of == week):
            item = _item(pack, asked, waiting, config)
            items.append({**item, "role": role, "role_words": why, "link": _link(role, team, pack, config)})
    # With one app a team is owner of every run or of none; the sort orders the list once a second app mixes roles.
    items.sort(key=lambda item: item["role"] != "owner")  # stable: owner items first, each group still newest first
    return {"team": {"id": team.id, "name": team.name}, "items": items, "for_you": _for_you(team, waiting, config)}


def _role(team: Team, pack: ReviewPack, asked: list[ApprovalRequest], config: TeamsConfig) -> tuple[str, str]:
    """Why this team sees a run, and the reason in plain words. "owner": it works on the email app, the run is its
    own work, and no reason is needed. "approver": it approves claims of the run, because a request was sent to it or
    an amber claim of the draft names it as approver, even before anyone asks. "source_owner": the run reads a source
    it owns. A team that approves and owns a source is an approver, and the words say both. ("", "") when the team
    has no part in the run."""
    if EMAIL_APP in team.apps:
        return "owner", ""
    checks = pack.checks.checks if pack.checks else []
    approvers = [request.owner_team for request in asked]
    approvers += [check.approver for check in checks if check.status is CheckStatus.AMBER]
    approves = any(_placed(owner, config)[0].id == team.id for owner in approvers)
    owned = [_source_name(source.role) for source in pack.sources if _owns(team, source.owner, config)]
    reasons = ["you approve its claims"] if approves else []
    if owned:
        reasons.append(f"it reads your {_listed(list(dict.fromkeys(owned)))}")
    if not reasons:
        return "", ""
    words = " and ".join(reasons)
    return "approver" if approves else "source_owner", words[0].upper() + words[1:]


def _link(role: str, team: Team, pack: ReviewPack, config: TeamsConfig) -> str:
    """Where a team's item leads, by its role: its own page, never an app it does not use (D-48). The run, for the
    team that writes it; the run's requests in the approvals inbox, for a team that approves its claims; the first
    source of the run it owns, on the Sources page, for a source's owner."""
    run = quote(pack.run.run_id, safe="")
    if role == "approver":
        return f"/inbox#run={run}"
    if role == "source_owner":
        owned = next((source.file_name for source in pack.sources if _owns(team, source.owner, config)), "")
        return f"/sources#file={quote(owned, safe='')}" if owned else "/sources"
    return f"/#run={run}"


def _source_name(role: AssetRole) -> str:
    """A source by its kind, in the Sources page's words; a kind the map does not name, in its own words."""
    return SOURCE_NAMES.get(role, role.value.replace("_", " "))


def _owns(team: Team, owner: str, config: TeamsConfig) -> bool:
    """Whether a source's owner, as its document or the sources configuration names it, belongs to this team. An
    owner that matches no team belongs to none: a source is not routed by default the way a claim is."""
    found = teams.team_for_owner(owner, config)
    return found is not None and found.id == team.id


def _item(
    pack: ReviewPack, asked: list[ApprovalRequest], waiting: list[ApprovalRequest], config: TeamsConfig
) -> dict[str, Any]:
    """One run as My work shows it: where it stands in plain words, and whose approvals it waits on. `asked` holds
    every request of the run, `waiting` those of every run that still wait on a decision."""
    run = pack.run
    waits = _waits([request for request in waiting if request.run_id == run.run_id], config)
    if run.approved_at is not None:
        status, words = "approved", f"Approved on {approvals.when_words(run.approved_at)}"
    elif pack.draft is None:
        status, words = "no_draft", f"No draft. {pack.error}".strip()
    elif waits:
        status = "waiting_on_others"
        words = "Draft ready · " + "; ".join(f"{wait['what']} waiting on {wait['team_name']}" for wait in waits)
    else:
        status, words = "draft_ready", "Draft ready for review"
    moments = [run.started_at, run.draft_ready_at, run.approved_at]
    moments += [moment for request in asked for moment in (request.created_at, request.decided_at)]
    app_name = next((app.name for app in config.apps if app.id == EMAIL_APP), EMAIL_APP)
    return {
        "app": EMAIL_APP,
        "title": f"{app_name} · {pack.audience}" if pack.audience else app_name,
        "run_id": run.run_id,
        "as_of": run.as_of.isoformat(),  # the week the run was for, as My work lists it
        "status": status,
        "status_words": words,
        "waiting_on": waits,
        "updated_at": max(moment.astimezone(dt.UTC) for moment in moments if moment).isoformat(),
        "draft_ready_at": _utc(run.draft_ready_at),  # with approved_at, what the page's recent activity lists
        "approved_at": _utc(run.approved_at),
        "link": f"/#run={quote(run.run_id, safe='')}",
    }


def _utc(moment: dt.datetime | None) -> str | None:
    """A moment as ISO 8601 in UTC, or None when it has not happened."""
    return moment.astimezone(dt.UTC).isoformat() if moment else None


def _waits(requests: list[ApprovalRequest], config: TeamsConfig) -> list[dict[str, Any]]:
    """The approvals these requests wait on, by owner team, in the order first asked. One approval is one decision on
    one sentence, so they are counted in sentences (`sentence_count`), whatever number of claims a sentence carries.
    The team's name says whom they wait on; an owner placed by default keeps an entry of its own, with its name and
    the note, so it is never hidden in another count."""
    groups: dict[tuple[str, str, str], list[ApprovalRequest]] = {}
    shown: dict[tuple[str, str, str], tuple[str, str]] = {}  # the team's name and the owner, as first asked
    for request in requests:
        team, note = _placed(request.owner_team, config)
        owner = request.owner_team.strip() if note else ""
        key = (team.id, owner.casefold(), note)  # owner names compared as the inbox compares them
        groups.setdefault(key, []).append(request)
        shown.setdefault(key, (team.name, owner))
    entries = []
    for key, asked in groups.items():
        count = sentence_count(asked)
        what = _counted(count, "approval") + _whose(shown[key][1], key[2])
        entries.append({"team": key[0], "team_name": shown[key][0], "what": what, "count": count})
    return entries


def sentence_count(requests: list[ApprovalRequest]) -> int:
    """How many sentences these requests ask about: one per run, sentence and owner, the way the inbox groups its
    cards. One sentence can carry two claims, a product fact code found and the second read's flag on the whole
    sentence, and its owner decides them together, so what waits on a team is counted in sentences."""
    return len({(request.run_id, request.sentence, request.owner_team) for request in requests})


def _for_you(team: Team, waiting: list[ApprovalRequest], config: TeamsConfig) -> list[dict[str, Any]]:
    """The sentences that wait on this team's decision, in the order first asked, one entry per owner name, each
    linked to the inbox filtered by that name. The inbox keeps a request whose owner contains the name, ignoring case
    (`approvals.of_owners`), so each entry counts the sentences of what that same function keeps: its count is the
    cards its link opens. A name that contains another of the team's names ("PMM, hotels" and "PMM") is left to that
    one's entry, so no sentence is counted twice. The inbox cannot show only the sentences whose owner is not named:
    their entry says so."""
    names: dict[str, tuple[str, str]] = {}  # comparison form -> the name as first asked, and its note
    for request in waiting:
        placed, note = _placed(request.owner_team, config)
        if placed.id == team.id:
            name = request.owner_team.strip()
            names.setdefault(name.casefold(), (name, note))
    entries = []
    for key, (name, note) in names.items():
        if any(other and other != key and other in key for other in names):
            continue  # counted in the entry of the shorter name it contains
        if name:
            count = sentence_count(approvals.of_owners(waiting, [name]))
            words = f"{_counted(count, 'sentence')} to approve{_whose(name, note)}"
            link = f"/inbox#owner={quote(name, safe='')}"
        else:
            count = sentence_count([request for request in waiting if not request.owner_team.strip()])
            listed = "it" if count == 1 else "them"
            words = f"{_counted(count, 'sentence')} to approve ({note}): the inbox shows {listed} among every owner's"
            words += " requests"
            link = "/inbox"
        entries.append({"kind": "approval", "count": count, "words": words, "link": link})
    return entries


def _placed(owner: str, config: TeamsConfig) -> tuple[Team, str]:
    """The team an owner named in a request belongs to, and a note when it goes there by default (FR-29)."""
    team = teams.team_for_owner(owner, config)
    if team is not None:
        return team, ""
    note = "no team matches this owner" if owner.strip() else "no owner is named"
    return teams.default_team(EMAIL_APP, config), note


def _whose(owner: str, note: str) -> str:
    """The owner, when given, and the note, when there is one: " for Lifecycle Marketing (no team matches this
    owner)"."""
    return (f" for {owner}" if owner else "") + (f" ({note})" if note else "")


def _listed(names: list[str]) -> str:
    """ "call transcripts and call export": names joined as a sentence lists them."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _counted(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"
