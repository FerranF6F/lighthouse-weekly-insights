"""Step 3 · Clean the calls (FR-05 to FR-08), the entry function of this step: the calls of the week's assets are
kept only when they are the audience's segment, padding is collapsed, instruction-like lines are quarantined, and
failed recordings and duplicates are dropped. Everything dropped or changed is reported with its reason
(constitution, principle 4).

The order matters. Padding is collapsed before quarantine, so an instruction pasted many times in a row is reported
once; quarantine
runs before the speech check, so a call that held nothing but an instruction is dropped too; duplicates are compared
last, on the text that would reach the model.
"""

from __future__ import annotations

import datetime as dt
import re

from ..contracts import Asset, AssetRole, Call, CallLine, CleanCalls, IgnoredItem, IgnoredKind
from ..text import comparable
from .parse import export_calls, line_text, segment_matches, transcript_calls
from .quarantine import quarantine

_BRACKETED = re.compile(r"\[[^\]]*\]|\([^)]*\)|\{[^}]*\}|<[^>]*>")  # notes such as [no audio] or (laughs)
_LETTER_OR_DIGIT = re.compile(r"[^\W_]")
_BLOCK = 5  # the longest block of lines that padding repeats back to back


def clean_calls(assets: list[Asset], audience: str) -> CleanCalls:
    """The usable calls of the call export and the call transcripts among the assets, for the audience segment the
    brief names, and the report of what was dropped or changed. Assets with other roles are left alone."""
    calls: list[Call] = []
    ignored: list[IgnoredItem] = []
    for asset in assets:
        if asset.role is AssetRole.CALL_EXPORT:
            found, problems = export_calls(asset, audience)
        elif asset.role is AssetRole.CALL_TRANSCRIPTS:
            found, problems = transcript_calls(asset, audience)
        else:
            continue
        calls += found
        ignored += problems

    usable: list[Call] = []
    first_of: dict[tuple[dt.date, str], str] = {}  # (date, comparable text) -> id of the first call with it
    for call in calls:
        if not segment_matches(call.segment, audience):
            ignored.append(_item(IgnoredKind.OTHER_SEGMENT, call, _segment_reason(call.segment, audience)))
            continue
        call, notes = _collapse(call)
        ignored += notes
        call, notes = quarantine(call)
        ignored += notes
        if not any(_is_speech(line) for line in call.lines):
            reason = "It has no line of speech: it is empty or holds only bracketed notes, so nobody can be quoted."
            ignored.append(_item(IgnoredKind.FAILED_RECORDING, call, reason, detail=_text(call)))
            continue
        if call.date is not None:  # without a date, code cannot know that two calls happened on the same day
            key = (call.date, comparable(_text(call)))
            if key in first_of:
                reason = f"Same date and same text as {first_of[key]}, once spacing and case are ignored; counted once."
                ignored.append(_item(IgnoredKind.DUPLICATE, call, reason))
                continue
            first_of[key] = call.id
        usable.append(call)
    return CleanCalls(calls=usable, ignored=ignored)


def _segment_reason(segment: str, audience: str) -> str:
    if not audience.strip():
        return "The email's audience segment is not known, so no call can be matched to it. The owner picks it."
    if not segment.strip():
        return f'It names no segment, so it cannot be matched to the audience "{audience}".'
    return f'Its segment "{segment}" is not the email\'s audience "{audience}".'


def _collapse(call: Call) -> tuple[Call, list[IgnoredItem]]:
    """FR-07: padding is repetition back to back. A line, or a block of up to a few lines (padding may alternate),
    that repeats what came just before it is kept once. A line that comes back later in the conversation, such as a
    second "No." to another question, stays; the same words from another speaker are another line."""
    keys = [(comparable(line.speaker), comparable(line.text)) for line in call.lines]
    kept: list[int] = []  # positions of the lines kept
    n = 0
    while n < len(keys):
        size = next((k for k in range(1, _BLOCK + 1) if _repeats(keys, kept, n, k)), 0)
        if size:
            n += size
        else:
            kept.append(n)
            n += 1
    if len(kept) == len(call.lines):
        return call, []
    collapsed = call.model_copy(update={"lines": [call.lines[position] for position in kept]})
    reason = f"{len(call.lines) - len(kept)} lines repeated back to back were removed; each is kept once."
    detail = f"{len(_text(call))} characters before, {len(_text(collapsed))} after"
    return collapsed, [_item(IgnoredKind.PADDING_COLLAPSED, call, reason, detail)]


def _repeats(keys: list[tuple[str, str]], kept: list[int], n: int, size: int) -> bool:
    """Whether the block of `size` lines starting at n repeats the last `size` lines kept."""
    block = keys[n : n + size]
    return len(block) == size and len(kept) >= size and block == [keys[k] for k in kept[-size:]]


def _is_speech(line: CallLine) -> bool:
    """FR-06: a line of speech has a letter or a digit outside bracketed notes."""
    return bool(_LETTER_OR_DIGIT.search(_BRACKETED.sub("", line.text)))


def _text(call: Call) -> str:
    return "\n".join(line_text(line) for line in call.lines)


def _item(kind: IgnoredKind, call: Call, reason: str, detail: str = "") -> IgnoredItem:
    return IgnoredItem(kind=kind, ref=call.id, reason=reason, detail=detail)
