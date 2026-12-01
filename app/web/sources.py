"""Sources and signals (FR-04, FR-28, FR-29): the JSON API the pages read, in the shapes of docs/design.md, "Wave 4:
screens and API".

`/api/sources` gives every source of the latest run of each app (`app.marketing_os.sources`), the same for every team
(D-05), with its status in plain words and the apps that use it; the selected team's own sources come first (D-48):
those it owns, and those that name no owner of a team, which go to the team that owns an app that uses them, as their
signals do (FR-29). `/api/signals` gives the remembered signals (`app.marketing_os.signals`), routed with the teams
configuration read on every request: the selected team's own first, then those it sees for information, and how many
each team owns. Each names the app whose run raised it (D-48). The teams configuration and the selected team come from
`view_as.py`. Each piece of evidence carries a label that says where it comes from in words, as the review screen names
a source (`view.evidence_label`), so no id reaches the page; an overdue source's evidence, its last update, reads as a
date (NFR-07). Each signal also says what its owner does next, in a few words for its row and in a sentence for when it
is open (D-41), and a rep's signal names the call and the start of what the rep said, so that two alike stand apart.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from fastapi import APIRouter

from ..config import Settings
from ..contracts import (
    Evidence,
    Freshness,
    RepIssueKind,
    ReviewPack,
    Signal,
    SignalKind,
    SourceInfo,
    Team,
    TeamsConfig,
)
from ..knowledge.dates import next_review, spoken
from ..marketing_os import runs, teams
from ..marketing_os.signals import Remembered, counts, remembered, routed, seen_by
from ..marketing_os.sources import LatestSource, latest_sources
from .view import evidence_label
from .view_as import selected_team, teams_config

KIND_WORDS = {
    SignalKind.SOURCE_OVERDUE: "A source is overdue for review",
    SignalKind.PRODUCT_FACT_NOT_IN_BRIEF: "A product fact is missing from the brief",
    SignalKind.FIELD_CONTRADICTION: "Customers contradict the brief",
    SignalKind.REP_ISSUE: "A rep said something not allowed or wrong",
    SignalKind.OUTDATED_ANSWERS: "Rep answers are out of date",
    SignalKind.ACTION_REQUEST: "A reply asks for an action",
    SignalKind.SOURCE_WITHOUT_OWNER: "A source names no owner",
}

# What the owner of a signal does next (FR-29, D-41): a few words for the signal's row, and the sentence shown when
# the row is open. "{changed}" is the day the product fact changed, when the run that raised the signal knows it.
NEXT_STEPS = {
    SignalKind.SOURCE_OVERDUE: (
        "Ask its owner to review it",
        "Ask the owner to review it, or update its date if it is still current.",
    ),
    SignalKind.PRODUCT_FACT_NOT_IN_BRIEF: (
        "Decide if the brief needs it",
        "Decide whether the brief should include it, or ask the blog post's owner to change the post.",
    ),
    SignalKind.FIELD_CONTRADICTION: (
        "Review the claim against the evidence",
        "Review the claim against the evidence below, then update the brief or tell Sales how to answer.",
    ),
    SignalKind.REP_ISSUE: (
        "Coach the rep",
        "Coach the rep in the call; correct the answer in the enablement material.",
    ),
    SignalKind.OUTDATED_ANSWERS: (
        "Update the answer reps give",
        "Update the answer reps give; the product fact changed on {changed}.",
    ),
    SignalKind.ACTION_REQUEST: (
        "Handle the reader's request",
        "Handle the reader's request before the next email goes out (for example, remove them from the list).",
    ),
    SignalKind.SOURCE_WITHOUT_OWNER: (
        "Name an owner",
        "Name an owner for this document in the sources configuration.",
    ),
}
OUTDATED_WITHOUT_DATE = "Update the answer reps give to match the current product fact."
QUOTE_WORDS = 8  # how much of a rep's words the row shows


def routes(settings: Settings) -> APIRouter:
    """The routes of this module, on the given settings."""
    router = APIRouter()

    @router.get("/api/sources")
    def sources(team: str = "") -> dict[str, Any]:
        """Every source of the latest run of each app, the selected team's own first, each group needing attention
        first, and the latest date their freshness was computed on (the configured "as of" date before any run)."""
        config = teams_config(settings)
        chosen = selected_team(team, config)  # the list is every team's: only its order is the team's
        latest = latest_sources(settings)
        as_of = max((entry.as_of for entry in latest), default=settings.as_of)
        views = [source_view(entry, config, chosen) for entry in latest]
        views.sort(key=lambda view: not view["own"])  # stable: within each group, the order the list had
        return {"as_of": as_of.isoformat(), "sources": views}

    @router.get("/api/signals")
    def signals(team: str = "") -> dict[str, Any]:
        """The selected team's signals, then those it sees for information, and how many each team owns."""
        config = teams_config(settings)
        chosen = selected_team(team, config)
        items = routed(remembered(settings), config)
        read = [entry.source for entry in latest_sources(settings)]  # which apps read each source, for information
        shown = seen_by(chosen, items, read)
        # each run loaded once, to name the evidence
        packs = {run_id: runs.load_pack(run_id, settings) for run_id in {item.run_id for item, _ in shown}}
        views = [signal_view(item, information, config, packs[item.run_id]) for item, information in shown]
        return {"signals": views, "counts": counts(items, config)}

    return router


# ---------------------------------------------------------------- sources


def source_view(entry: LatestSource, config: TeamsConfig, viewer: Team | None = None) -> dict[str, Any]:
    """One source as the sources page shows it: its owner and the owner's team ("" when it matches none), its
    status in plain words, and the apps that read it (`apps`, each with its id and name); an app the teams
    configuration does not name is shown by its id, with a note. `own` says whether it is the viewing team's,
    and `own_words` why, when the source names no owner of a team."""
    source = entry.source
    team = teams.team_for_owner(source.owner, config)
    review = next_review(source.last_updated, source.review_rhythm) if _reviewable(source, entry.as_of) else None
    apps = {app.id: app.name for app in config.apps}
    names = [apps.get(app, f"{app} (an app the teams configuration does not name)") for app in source.used_by]
    own, own_words = _own(source, team, viewer, config)
    return {
        "role": source.role.value,
        "file_name": source.file_name,
        "title": source.title,
        "version": source.version,
        "last_updated": source.last_updated.isoformat() if source.last_updated else None,
        "owner": source.owner,
        "owner_team": team.id if team else "",
        "owner_team_name": team.name if team else "",
        "owner_from": source.owner_from,
        "review_rhythm": source.review_rhythm,
        "status": source.status.value,
        "status_words": status_words(source, review),
        "next_review": review.isoformat() if review else None,
        "notes": source.notes,
        "apps": [{"id": app, "name": name} for app, name in zip(source.used_by, names, strict=True)],
        "own": own,
        "own_words": own_words,
        "run_id": entry.run_id,
    }


def _own(source: SourceInfo, team: Team | None, viewer: Team | None, config: TeamsConfig) -> tuple[bool, str]:
    """Whether the source is the viewing team's (D-48): it owns it, or the source names no owner of a team and the
    viewer owns an app that uses it, as a signal about such a source goes to that app's owner (FR-29). With the words
    that say so in the second case."""
    if viewer is None:
        return False, ""
    if team is not None:
        return team.id == viewer.id, ""
    owned = [app.name for app in config.apps if app.id in source.used_by and app.owner == viewer.id]
    if not owned:
        return False, ""
    why = f"{source.owner} matches no team" if source.owner else "It names no owner"
    return True, f"{why}, so it comes to {viewer.name}, which runs {' and '.join(owned)}."


def _reviewable(source: SourceInfo, as_of: dt.date) -> bool:
    """Whether the source has a next review: a last update not after the "as of" date and a rhythm code read."""
    return source.last_updated is not None and source.review_rhythm != "" and source.last_updated <= as_of


def status_words(source: SourceInfo, review: dt.date | None) -> str:
    """The source's status as a person says it: when its review is or was due, or why code cannot tell."""
    if review is not None and source.status is Freshness.OVERDUE:
        return f"Overdue: its {source.review_rhythm} review was due on {spoken(review)}."
    if review is not None and source.status is Freshness.DUE:
        return f"Due: its {source.review_rhythm} review is due on {spoken(review)}."
    if review is not None and source.status is Freshness.CURRENT:
        return f"Current: its next {source.review_rhythm} review is on {spoken(review)}."
    missing = [
        "no date of its last update could be read" if source.last_updated is None else "",
        "no review rhythm is stated or configured" if not source.review_rhythm else "",
    ]
    if not any(missing):
        return "Unknown: its last update is later than the date the app checks against."
    return "Unknown: " + " and ".join(reason for reason in missing if reason) + "."


# ---------------------------------------------------------------- signals


def signal_view(
    item: Remembered, for_information: bool, config: TeamsConfig, pack: ReviewPack | None = None
) -> dict[str, Any]:
    """One routed signal as the signals page shows it, with the app whose run raised it (D-48), the file each piece
    of evidence comes from and, from the run that raised it (`pack`), a label that says where in words."""
    signal = item.signal
    owner = teams.team_by_id(signal.owner_team, config)
    return {
        "key": signal.key,
        "kind": signal.kind.value,
        "kind_words": KIND_WORDS[signal.kind],
        "title": signal.title,
        "detail": detail(signal, pack, item.files),
        "next_step_short": NEXT_STEPS[signal.kind][0],
        "next_step": next_step(signal, pack),
        "severity": signal.severity,
        "owner_team": signal.owner_team,
        "owner_team_name": owner.name if owner else "",
        "app": item.app,
        "app_name": next((app.name for app in config.apps if app.id == item.app), item.app),
        "for_information": for_information,
        "note": item.note,
        "evidence": [
            {
                "ref": evidence.ref,
                "quote": evidence.quote,
                "source_file": item.files.get(evidence.ref, ""),
                "label": _label(signal.kind, evidence, pack, item.files.get(evidence.ref, "")),
            }
            for evidence in signal.evidence
        ],
        "source_file": signal.source_file,
        "count": signal.count,
        "first_seen": item.first_seen.isoformat(),
        "last_seen": signal.last_seen.isoformat() if signal.last_seen else None,
        "run_id": item.run_id,
    }


def next_step(signal: Signal, pack: ReviewPack | None) -> str:
    """What the signal's owner does next, in a sentence. For outdated answers it says the day the product fact
    changed, found from the run: the rep answers quoted as evidence, the fact each is about, and when it came in."""
    sentence = NEXT_STEPS[signal.kind][1]
    if signal.kind is not SignalKind.OUTDATED_ANSWERS:
        return sentence
    quoted = {(evidence.ref, evidence.quote) for evidence in signal.evidence}
    issues = pack.voc.rep_issues if pack and pack.voc else []
    fact_ids = {
        issue.product_fact_id
        for issue in issues
        if issue.kind is RepIssueKind.OUTDATED_ANSWER and (issue.call_id, issue.quote) in quoted
    }
    facts = pack.knowledge.product_facts if pack and pack.knowledge else []
    days = sorted({fact.introduced_on for fact in facts if fact.id in fact_ids and fact.introduced_on})
    if not days:
        return OUTDATED_WITHOUT_DATE
    return sentence.format(changed=" and ".join(spoken(day) for day in days))


def detail(signal: Signal, pack: ReviewPack | None, files: dict[str, str]) -> str:
    """For a rep's signal, the call and the start of what the rep said, so that two signals with the same title
    stand apart in their rows: 'row 7 (call export): "We promise you…"'. Other signals say it in their title."""
    if signal.kind is not SignalKind.REP_ISSUE or not signal.evidence:
        return ""
    evidence = signal.evidence[0]
    words = evidence.quote.split()
    start = " ".join(words[:QUOTE_WORDS]) + ("…" if len(words) > QUOTE_WORDS else "")
    return f'{evidence_label(evidence.ref, pack, files.get(evidence.ref, ""))}: "{start}"'


def _label(kind: SignalKind, evidence: Evidence, pack: ReviewPack | None, file_name: str) -> str:
    """Where the evidence comes from, in words. An overdue source's evidence is the date it was last updated
    (`knowledge.sources`), so it says so as a date: "positioning brief: last updated 3 March 2025"."""
    label = evidence_label(evidence.ref, pack, file_name)
    if kind is SignalKind.SOURCE_OVERDUE:
        try:
            return f"{label}: last updated {spoken(dt.date.fromisoformat(evidence.quote))}"
        except ValueError:  # not a date: the label alone
            return label
    return label
