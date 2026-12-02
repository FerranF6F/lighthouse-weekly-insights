"""Step 2 · Compile the knowledge: each source's owner and freshness, computed by code (FR-04).

Owner and review rhythm come from the document when it states them, otherwise from the sources configuration,
otherwise there is no owner: the app never guesses one. A document states its owner only with an English owner label
right before the name ("Owner: …", "Maintained by …"); a byline is not one. The next review is the last update plus
one rhythm period; a source is due in the 14 days before that date, or in the last half of its period when that is
shorter (D-40), and overdue after it, on the configured "as of" date. An overdue source becomes a signal to its owner;
a source that names no owner becomes a signal too, so that someone is asked to keep it current (D-41). A signal names
a source by its title, or by its kind and its file when it has none.

The brief, the rules and the blog post are read with the model's help (`compile_source`). The call files and the
previous email are sources too, built by code alone after that step (`with_every_source`), so the model's request
does not change: their owner and rhythm come from the sources configuration only, since "Owner:" in a call is a
speaker, and their last update from the file itself.
"""

from __future__ import annotations

import re
import tomllib
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from ..config import Settings
from ..contracts import (
    Asset,
    AssetRole,
    Call,
    Evidence,
    Freshness,
    IgnoredKind,
    Knowledge,
    Signal,
    SignalKind,
    SourceInfo,
)
from ..text import comparable
from .answer import DocumentFacts
from .dates import DUE_DAYS, next_review, read_date, read_rhythm, spoken
from .verify import Document, Verifier

# The word a version number may come with, as English writes it ("Version 4.1", "Version: 4.1", "v4.1"); reasons add
# their own "v".
_VERSION_WORD = re.compile(r"^(?:version\b[.:]?|v(?=\d))\s*", re.IGNORECASE)
# An owner label, as English writes it, followed by the name: "Owner: Jane Roe", "Owner | Jane Roe", "Maintained by".
_OWNER_LABEL = r"\b(?:owner|owned by|maintained by|maintainer)\s*[:|-]?\s*"
# Where an email says when it was sent: its title or the first lines of its first section. A date further down is a
# reply's or a note's, never the email's. The first of these texts that names a year is the date line.
_TOP_LINES = 2
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_MANY_PER_RUN = (AssetRole.CALL_EXPORT, AssetRole.CALL_TRANSCRIPTS)  # roles a run may hold several files of
_KINDS = {  # a source with no title of its own, as a signal's title names it with its file
    AssetRole.BRIEF: "the positioning brief",
    AssetRole.BLOG_POST: "the blog post",
    AssetRole.RULES: "the email rules document",
    AssetRole.CALL_EXPORT: "the call export",
    AssetRole.CALL_TRANSCRIPTS: "the call transcripts file",
    AssetRole.PREVIOUS_EMAIL: "the previous email",
}


def read_sources_config(path: Path) -> dict[str, Any]:
    """Owner and rhythm by asset role, for sources whose document does not state them; none when the file is
    missing."""
    if not path.is_file():
        return {}
    with path.open("rb") as file:
        return tomllib.load(file)


def compile_source(
    about: DocumentFacts, document: Document, role: AssetRole, config: dict[str, Any], as_of: date, check: Verifier
) -> tuple[SourceInfo, list[Signal]]:
    """The source with what its document says about itself, verified, its freshness on the "as of" date, and its
    signals: overdue, or naming no owner."""
    file_name = document.asset.file_name
    version = _VERSION_WORD.sub("", check.one(about.version, document, "The version"))
    date_text = check.one(about.date, document, "The date")
    last_updated = read_date(date_text) if date_text else None
    if date_text and last_updated is None:
        reason = "The app could not read the date, so the freshness is unknown."
        check.report(file_name, reason, date_text, IgnoredKind.UNDECIDED)
    elif last_updated and last_updated > as_of:
        reason = f'The last update is after the "as of" date ({spoken(as_of)}), so the freshness is unknown.'
        check.report(file_name, reason, date_text, IgnoredKind.UNDECIDED)
    stated_owner = check.one(about.owner, document, "The owner")
    if stated_owner and not _labelled(stated_owner, document):
        reason = (
            'The document names this person or team without an owner label ("Owner:", "Maintained by"): not its owner.'
        )
        check.report(file_name, reason, stated_owner, IgnoredKind.UNDECIDED)
        stated_owner = ""
    rhythm_text = check.one(about.review_rhythm, document, "The review rhythm")
    stated_rhythm = read_rhythm(rhythm_text)
    if rhythm_text and not stated_rhythm:
        reason = "The app could not read the review rhythm exactly as weekly, monthly, quarterly or yearly."
        check.report(file_name, reason, rhythm_text, IgnoredKind.UNDECIDED)
    configured = config.get(role.value, {})
    owner = stated_owner or str(configured.get("owner", "")).strip()
    rhythm = stated_rhythm or read_rhythm(str(configured.get("review", "")))
    info = SourceInfo(
        role=role,
        file_name=file_name,
        title=document.asset.title,
        version=version,
        last_updated=last_updated,
        owner=owner,
        owner_from="asset" if stated_owner else "config" if owner else "none",
        review_rhythm=rhythm,
        status=freshness(last_updated, rhythm, as_of),
        notes=check.copied(about.notes, document, "A note"),
    )
    return info, source_signals(info)


def with_every_source(
    knowledge: Knowledge,
    calls: list[Call],
    call_assets: list[Asset],
    previous_email: Asset | None,
    app: str,
    settings: Settings,
) -> Knowledge:
    """The knowledge with a source for each call file and for the previous email, the signals of each (overdue, or
    naming no owner), and every source marked as read by the app (FR-04, FR-28, FR-29).

    `calls` are the calls code read from the call files, whatever their segment: a source is shared by every app
    (D-05), so its freshness cannot depend on one email's audience. A call file was last updated on its newest call;
    the previous email on the date it was sent, read from its top only. Without a date the freshness is unknown.
    Two call files of one role that name no owner are one signal: the owner is configured per role."""
    config = read_sources_config(settings.sources_config)
    added = [_from_file(asset, _newest_call(asset, calls), config, settings.as_of) for asset in call_assets]
    if previous_email is not None:
        added.append(_from_file(previous_email, _sent_date(previous_email), config, settings.as_of))
    sources = [
        source.model_copy(update={"used_by": list(dict.fromkeys([*source.used_by, app]))})
        for source in [*knowledge.sources, *added]
    ]
    signals: dict[str, Signal] = {}  # by key: a signal raised twice in one run is kept once, as first raised
    for signal in (signal for source in added for signal in source_signals(source)):
        signals.setdefault(signal.key, signal)
    return knowledge.model_copy(update={"sources": sources, "signals": [*knowledge.signals, *signals.values()]})


def _newest_call(asset: Asset, calls: list[Call]) -> date | None:
    """The date of the newest call read from the file, or None when none of its calls has a date."""
    return max((call.date for call in calls if call.source_file == asset.file_name and call.date), default=None)


def _from_file(asset: Asset, last_updated: date | None, config: dict[str, Any], as_of: date) -> SourceInfo:
    """A source read by code alone: its owner and rhythm from the sources configuration, never from the file."""
    configured = config.get(asset.role.value, {})
    owner = str(configured.get("owner", "")).strip()
    rhythm = read_rhythm(str(configured.get("review", "")))
    return SourceInfo(
        role=asset.role,
        file_name=asset.file_name,
        title=asset.title,
        last_updated=last_updated,
        owner=owner,
        owner_from="config" if owner else "none",
        review_rhythm=rhythm,
        status=freshness(last_updated, rhythm, as_of),
    )


def _sent_date(asset: Asset) -> date | None:
    """The date an email was sent, read from the first text at its top that names a year; None when no text there
    does, or when code cannot read a full date in it ("31 June 2026"). Code never looks further down: that would
    take a reply's date for the email's, a guess shown as fact (constitution, principle 9)."""
    top = [asset.title, *(asset.sections[0].lines[:_TOP_LINES] if asset.sections else [])]
    dated = next((text for text in top if _YEAR.search(text)), "")
    return read_date(dated) if dated else None


def _labelled(owner: str, document: Document) -> bool:
    """Whether a line of the document puts an owner label right before the name."""
    stated = re.compile(_OWNER_LABEL + re.escape(comparable(owner)))
    return any(stated.search(comparable(line)) for line in document.lines)


def review_date(last_updated: date | None, rhythm: str, as_of: date) -> date | None:
    """When the source's next review is or was due, or None when that cannot be told: without a date or a rhythm,
    or with a last update after the "as of" date. The freshness and the Sources page both read it here."""
    if last_updated is None or not rhythm or last_updated > as_of:
        return None
    return next_review(last_updated, rhythm)


def freshness(last_updated: date | None, rhythm: str, as_of: date) -> Freshness:
    """Current; due in the 14 days before the next review, or in the last half of the review period when that is
    shorter (a weekly source: 3 days, D-40); overdue after it. Unknown without a next review (`review_date`)."""
    review = review_date(last_updated, rhythm, as_of)
    if review is None:
        return Freshness.UNKNOWN
    if as_of > review:
        return Freshness.OVERDUE
    window = min(DUE_DAYS, (review - last_updated).days // 2)  # a month of 28 days or more keeps the 14 days
    if as_of >= review - timedelta(days=window):
        return Freshness.DUE
    return Freshness.CURRENT


def source_signals(info: SourceInfo) -> list[Signal]:
    """What needs action about a source: overdue for its review (to its owner), naming no owner (to the email's
    owner team, by the routing table), or both."""
    return [*_overdue_signal(info), *_no_owner_signal(info)]


def _overdue_signal(info: SourceInfo) -> list[Signal]:
    """The signal to the source's owner. Its evidence is the source's role and the last update code read from it
    (as YYYY-MM-DD, whatever the model copied around the date), so the same overdue source gives the same signal next
    week, even renamed or saved again, and an updated one a new signal."""
    if info.status is not Freshness.OVERDUE or info.last_updated is None:
        return []
    review = next_review(info.last_updated, info.review_rhythm)
    title = (
        f"{_named(info)} is overdue for its {info.review_rhythm} review: last updated {spoken(info.last_updated)}, "
        f"next review {spoken(review)}."
    )
    evidence = Evidence(ref=_ref(info), quote=info.last_updated.isoformat())
    return [
        Signal.create(
            SignalKind.SOURCE_OVERDUE,
            title,
            "medium",
            [evidence],
            source_file=info.file_name,
            source_owner=info.owner,
        )
    ]


def _no_owner_signal(info: SourceInfo) -> list[Signal]:
    """The signal for a source that names no owner, in its document or the sources configuration (D-41). Its
    evidence is the source's role alone, even for a call file: the owner is configured per role, so the same role
    gives the same signal next week, whatever its file is called, until someone owns it; its file is for the page."""
    if info.owner:
        return []
    title = f"{_named(info)} names no owner: nobody is asked to keep it current."
    evidence = Evidence(ref=info.role.value)
    return [Signal.create(SignalKind.SOURCE_WITHOUT_OWNER, title, "medium", [evidence], source_file=info.file_name)]


def _ref(info: SourceInfo) -> str:
    """What an overdue source's signal points to: its role, or its file name for a call file, since a run may hold
    several files of one role, each with its own last update, and each overdue file is a signal of its own."""
    return info.file_name if info.role in _MANY_PER_RUN else info.role.value


def _named(info: SourceInfo) -> str:
    """A source as a signal's title names it, at the start of the sentence: its title in quotes, or, when it has
    none, its kind and its file ("The call export (calls.xlsx)")."""
    if info.title:
        return f'"{info.title}"'
    kind = _KINDS.get(info.role, "the source")
    return f"{kind[0].upper()}{kind[1:]} ({info.file_name})"
