"""The Weekly Insights email · what code takes out of the week's text before drafting, and shows instead (FR-08,
FR-32).

- Text hidden in a document never reaches a model, and is shown (`hidden_texts`).
- The code layer removes every heading or line that reads as an instruction (`screened`).
- The lines a model flags, in the documents or in the calls, are removed before drafting (`without_lines`,
  `calls_without_flagged`); a theme quote that no kept line holds any more goes with them (`quotes_kept`).
- A removed line takes its neighbours that are parts of its sentence, one on each side (`with_neighbours`), read in
  the order the file holds the lines, since code may already have removed the line between two kept ones.
- A model flag on text code had already removed is shown once, as code removed it (`not_already_removed`).
- Every reply to the previous email ends somewhere the owner can see (`unused_replies`).
"""

from __future__ import annotations

import re
from collections.abc import Callable

from ..calls.parse import export_calls, transcript_calls
from ..calls.quarantine import NEIGHBOUR, instruction_reason, line_text, quarantined
from ..contracts import (
    Asset,
    AssetRole,
    Call,
    CallLine,
    IgnoredItem,
    IgnoredKind,
    InstructionFlag,
    Section,
    VoiceOfCustomer,
)
from ..text import comparable, is_verbatim, with_neighbours

HIDDEN = (
    "Removed automatically: hidden in the document, so a person reading the file never sees it. Data is never "
    "obeyed, so this text never reaches the AI model; the rest of the document is kept."
)
CARRIED = (
    "Removed with the line next to it, which was removed as an instruction: the two are parts of one sentence. Data is "
    "never obeyed; the rest is kept."
)
FLAGGED = (
    "Removed: the AI model flagged it as an instruction to an AI system or to whoever writes the email, and it is "
    "word for word in this source, so it was taken out before drafting. Data is never obeyed; the rest is kept."
)
UNUSED_REPLY = (
    "A reply to the previous email, read and not used: the AI model found in it no request for action, no "
    "contradiction of the brief and no instruction. Read it in case it needs a person."
)
_REPLIES = re.compile(r"\b(?:repl(?:y|ies|ied)|responses?)\b")  # how English names the replies to an email


def hidden_texts(assets: list[Asset], roles: tuple[AssetRole, ...]) -> list[IgnoredItem]:
    """Text hidden in the files of these roles that the run uses. The reader keeps it out of the sections, so it
    never reaches a model; here each piece is shown, since a person reading the file never sees it."""
    return [
        IgnoredItem(kind=IgnoredKind.QUARANTINED_LINE, ref=asset.file_name, reason=HIDDEN, detail=text)
        for asset in assets
        if asset.role in roles and asset.role_confident
        for text in asset.hidden
    ]


def screened(asset: Asset | None) -> tuple[Asset | None, list[IgnoredItem]]:
    """The code layer on a document that will reach a model: every heading or line that reads as an instruction to
    an AI system, or to whoever writes the email, is removed and reported, with its neighbours that are parts of its
    sentence; the rest of the document is kept."""
    if asset is None:
        return None, []

    def removal(_: Section, text: str, what: str) -> IgnoredItem | None:
        why = instruction_reason(text)
        return quarantined(asset.file_name, why, what, text, rest="document") if why else None

    def neighbour(_: Section, text: str) -> IgnoredItem:
        return quarantined(asset.file_name, NEIGHBOUR, "line", text, rest="document")

    return _without(asset, removal, neighbour, asset)


def without_lines(
    asset: Asset, flagged: set[tuple[str, str]], reason: str, *, source: Asset | None = None, by_section: bool = True
) -> tuple[Asset, list[IgnoredItem]]:
    """The model layer on a document: every heading or line flagged as (section id, line) is removed and reported
    with `reason`, with its neighbours in `source` (the document as written, before code removed anything) that are
    parts of its sentence. Reports name the section, or with `by_section=False` the file, as the code layer's do."""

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
    `neighbour` reports; a heading takes nothing. The reports come in document order."""
    written = {section.id: section.lines for section in source.sections}
    ignored: list[IgnoredItem] = []
    sections = []
    for section in asset.sections:
        heading = removal(section, section.heading, "heading") if section.heading else None
        found = {n: item for n, line in enumerate(section.lines) if (item := removal(section, line, "line"))}
        taken = neighbours_in_source(section.lines, written.get(section.id, section.lines), set(found), str)
        ignored += [heading] if heading else []
        ignored += [found[n] if n in found else neighbour(section, section.lines[n]) for n in sorted(taken)]
        lines = [line for n, line in enumerate(section.lines) if n not in taken]
        sections.append(section.model_copy(update={"heading": "" if heading else section.heading, "lines": lines}))
    return asset.model_copy(update={"sections": sections}), ignored


def neighbours_in_source[T](kept: list[T], source: list[T], found: set[int], text: Callable[[T], str]) -> set[int]:
    """The positions in `kept` of the found lines and of their neighbours that are parts of their sentence, one line
    on each side (`with_neighbours`), read in the source's order: two lines left next to each other were not always
    neighbours. A line the source holds twice may stand at either place, so both are read, the safe side. A
    neighbour already removed is not taken again. `kept` is the source with some lines removed; if it is not, its own
    order is used."""
    first, last = _positions(kept, source), _positions(kept[::-1], source[::-1])
    if first is None or last is None:
        first = last = list(range(len(kept)))
        source = kept
    else:
        last = [len(source) - 1 - position for position in reversed(last)]
    taken = with_neighbours([text(line) for line in source], {at[n] for at in (first, last) for n in found})
    return {n for n in range(len(kept)) if n in found or first[n] in taken or last[n] in taken}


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


def calls_without_flagged(
    calls: list[Call], flags: list[InstructionFlag], written: dict[str, list[CallLine]] | None = None
) -> tuple[list[Call], list[IgnoredItem]]:
    """The model layer on the calls: every line the voice-of-customer step flagged as an instruction, which code
    found word for word, is removed before drafting with its neighbours that are parts of its sentence, and the rest
    of its call is kept. Neighbours are read in `written`, each call's lines as its file holds them, since cleaning
    may have removed the line between two kept ones; the texts are compared without speakers' labels, as the code
    layer compares them. Flagged replies to the previous email are reported by `without_lines`."""
    flagged = {(flag.ref, flag.line) for flag in flags}
    kept: list[Call] = []
    removed: list[IgnoredItem] = []
    for call in calls:
        found = {n for n, line in enumerate(call.lines) if (call.id, line.text) in flagged}
        source = (written or {}).get(call.id, call.lines)
        taken = neighbours_in_source(call.lines, source, found, lambda line: line.text)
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


def as_written(call_assets: list[Asset], audience: str) -> dict[str, list[CallLine]]:
    """Each call's lines as its file holds them, before cleaning removed any: where a line's neighbours are. The call
    files are read again, because cleaning gives back only what it kept."""
    read = {AssetRole.CALL_EXPORT: export_calls, AssetRole.CALL_TRANSCRIPTS: transcript_calls}
    return {
        call.id: call.lines
        for asset in call_assets
        if asset.role in read
        for call in read[asset.role](asset, audience)[0]
    }


def quotes_kept(voc: VoiceOfCustomer, calls: list[Call]) -> VoiceOfCustomer:
    """The voice of customer with only the theme quotes that a kept line of their call still holds word for word: a
    quote from a line removed as an instruction, or with one, never reaches drafting. The removed line is shown."""
    lines = {call.id: [line.text for line in call.lines] for call in calls}

    def held(call_id: str, quote: str) -> bool:
        return any(is_verbatim(quote, line) for line in lines.get(call_id, []))

    themes = [
        theme.model_copy(update={"quotes": [quote for quote in theme.quotes if held(quote.call_id, quote.text)]})
        for theme in voc.themes
    ]
    return voc.model_copy(update={"themes": themes})


def not_already_removed(ignored: list[IgnoredItem], gone: list[IgnoredItem]) -> list[IgnoredItem]:
    """The items without the flags that point at text code had already removed: such a line is shown once, as code
    removed it, never also as an unverified flag. A flag matches a removal of the same source that holds its text,
    or a removed line that is its whole text."""

    def removed(flag: IgnoredItem) -> bool:
        return any(
            (item.ref == flag.ref and is_verbatim(flag.detail, item.detail)) or _bare(item.detail) == _bare(flag.detail)
            for item in gone
        )

    return [item for item in ignored if item.kind is not IgnoredKind.UNVERIFIED_FLAG or not removed(item)]


def _bare(text: str) -> str:
    """A line compared as a whole: as app.text compares texts, without the quotation marks around it."""
    return comparable(text).strip("\"' ")


def unused_replies(previous: Asset | None, voc: VoiceOfCustomer, removed: list[IgnoredItem]) -> list[IgnoredItem]:
    """FR-32: every reply to the previous email ends somewhere the owner can see. The replies are the lines of a
    section whose heading is about them, and of the sections nested under it. A reply that holds no action request or
    contradiction the voice-of-customer step kept (each quote counting on the first line that holds it, as that step
    counts it), and was not removed as an instruction, is shown as read and not used."""
    if previous is None:
        return []
    replies = [(section.id, line) for section in _reply_sections(previous) for line in section.lines]
    used = set()
    for item in [*voc.action_requests, *voc.contradictions]:
        first = next((reply for reply in replies if reply[0] == item.ref and is_verbatim(item.quote, reply[1])), None)
        if first is not None:
            used.add(first)
    gone = {(item.ref, item.detail) for item in removed}
    return [
        IgnoredItem(kind=IgnoredKind.UNDECIDED, ref=ref, reason=UNUSED_REPLY, detail=line)
        for ref, line in replies
        if (ref, line) not in gone and (ref, line) not in used
    ]


def _reply_sections(previous: Asset) -> list[Section]:
    """The sections that hold the replies: one whose heading is about them, and the sections nested under it, up to
    the next heading of the same or a higher level."""
    found: list[Section] = []
    level: int | None = None
    for section in previous.sections:
        if level is not None and section.level > level:
            found.append(section)
            continue
        level = section.level if _about_replies(section.heading) else None
        if level is not None:
            found.append(section)
    return found


def _about_replies(heading: str) -> bool:
    """Whether a heading is about the replies, not one that only lists them among other things: the reply word comes
    before any colon and before any comma ("What readers replied" and "Replies, 21-28 Oct" are about replies;
    "Results: opens, clicks, replies" and "Opens, clicks, replies" list them)."""
    head = comparable(heading).split(":", 1)[0]
    match = _REPLIES.search(head)
    return match is not None and "," not in head[: match.start()]
