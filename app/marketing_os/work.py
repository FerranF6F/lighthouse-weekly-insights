"""The Marketing OS · My work (FR-27): for the selected team, the email runs in progress with what each waits on,
and what waits on the team itself.

A team that sees the email app gets its latest runs, newest first, each with where it stands: no draft, draft ready,
waiting on other teams' approvals, or approved. A request waits on its owner while it is pending and its run is not
approved (`approvals.waiting`), the rule the inbox lists by, so My work and the inbox always count the same. A
request names its owner as the week's brief does ("PMM, hotels"); it belongs to the team whose owner name it
contains (`teams.team_for_owner`, FR-29). An owner that matches no team, or no owner at all, goes to the email app's
owner team with a note, so no request waits on nobody. What waits on a team is counted for approvals only: signals
and sources are stored and routed by FR-29, and are not counted here yet.
"""

from __future__ import annotations

import datetime as dt
from collections import Counter
from typing import Any
from urllib.parse import quote

from ..config import Settings
from ..contracts import ApprovalRequest, ReviewPack, Team, TeamsConfig
from . import approvals, runs, teams

EMAIL_APP = "weekly_email"  # the app whose runs `runs.py` stores: the only app with work in progress so far


def my_work(team: Team, config: TeamsConfig, settings: Settings) -> dict[str, Any]:
    """What My work shows for this team (docs/design.md, "Wave 4: screens and API"): its email runs, if it sees the
    email app, and the claims that wait on its decision."""
    everything = approvals.inbox(settings)  # read once: every request, for the counts and the dates
    waiting = approvals.waiting(everything, settings)
    packs = runs.recent_packs(settings) if EMAIL_APP in team.apps else []
    return {
        "team": {"id": team.id, "name": team.name},
        "items": [_item(pack, everything, waiting, config) for pack in packs],
        "for_you": _for_you(team, waiting, config),
    }


def _item(
    pack: ReviewPack, everything: list[ApprovalRequest], waiting: list[ApprovalRequest], config: TeamsConfig
) -> dict[str, Any]:
    """One run as My work shows it: where it stands in plain words, and whose approvals it waits on."""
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
    asked = [request for request in everything if request.run_id == run.run_id]
    moments = [run.started_at, run.draft_ready_at, run.approved_at]
    moments += [moment for request in asked for moment in (request.created_at, request.decided_at)]
    app_name = next((app.name for app in config.apps if app.id == EMAIL_APP), EMAIL_APP)
    return {
        "app": EMAIL_APP,
        "title": f"{app_name} · {pack.audience}" if pack.audience else app_name,
        "run_id": run.run_id,
        "status": status,
        "status_words": words,
        "waiting_on": waits,
        "updated_at": max(moment.astimezone(dt.UTC) for moment in moments if moment).isoformat(),
        "link": f"/#run={quote(run.run_id, safe='')}",
    }


def _waits(requests: list[ApprovalRequest], config: TeamsConfig) -> list[dict[str, Any]]:
    """The approvals these requests wait on, counted by owner team, in the order first asked. The team's name says
    whom they wait on; an owner placed by default keeps an entry of its own, with its name and the note, so it is
    never hidden in another count."""
    counts: Counter[tuple[str, str, str]] = Counter()
    names: dict[str, str] = {}
    for request in requests:
        team, note = _placed(request.owner_team, config)
        names[team.id] = team.name
        counts[team.id, request.owner_team if note else "", note] += 1
    return [
        {
            "team": team_id,
            "team_name": names[team_id],
            "what": _counted(count, "approval") + _whose(owner, note),
            "count": count,
        }
        for (team_id, owner, note), count in counts.items()
    ]


def _for_you(team: Team, waiting: list[ApprovalRequest], config: TeamsConfig) -> list[dict[str, Any]]:
    """The claims that wait on this team's decision, in the order first asked: one entry per owner name, since the
    inbox filters by name, each linked to that owner's requests in the inbox."""
    counts: Counter[str] = Counter()
    notes: dict[str, str] = {}
    for request in waiting:
        placed, note = _placed(request.owner_team, config)
        if placed.id == team.id:
            counts[request.owner_team] += 1
            notes[request.owner_team] = note
    return [
        {
            "kind": "approval",
            "count": count,
            "words": f"{_counted(count, 'claim')} to approve{_whose(owner, notes[owner])}",
            "link": f"/inbox#owner={quote(owner, safe='')}" if owner else "/inbox",
        }
        for owner, count in counts.items()
    ]


def _placed(owner: str, config: TeamsConfig) -> tuple[Team, str]:
    """The team an owner named in a request belongs to, and a note when it goes there by default (FR-29)."""
    team = teams.team_for_owner(owner, config)
    if team is not None:
        return team, ""
    note = "no team matches this owner" if owner.strip() else "no owner is named"
    return teams.default_team(EMAIL_APP, config), note


def _whose(owner: str, note: str) -> str:
    """ " for Lifecycle Marketing (no team matches this owner)": the owner, when given, and the note, when there is
    one."""
    return (f" for {owner}" if owner.strip() else "") + (f" ({note})" if note else "")


def _counted(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"
