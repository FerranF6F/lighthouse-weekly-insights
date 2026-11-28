"""Step 3 · Turn call assets into calls (FR-05 to FR-08): the rows of a call export and the transcripts of a document
become Calls with their date, segment, language, other fields and speaker-labelled lines.

An export's columns are recognised by their values, because next week's export may name and order them differently.
When code cannot read the calls reliably (which column holds the text, the segment or the date, where one transcript
ends and the next begins), it does not guess: the file is reported as unreadable for a person to check.
"""

from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from ..contracts import Asset, Call, CallLine, IgnoredItem, IgnoredKind
from ..text import comparable, normalise, word_count
from .quarantine import instruction_reason, quarantined

_MOST = 0.9  # share of a column's filled values that must fit, so one typo does not hide a whole column

# How English writes a date: 2026-10-14 (with or without a time), 14 Oct 2026, October 14, 2026. Numeric dates
# with slashes are left out: 03/10/2026 is March in one country and October in another.
_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december")  # fmt: skip
_MONTH_NAME = r"(?<![A-Za-z])(?P<month>[A-Za-z]{3,9})\.?"
_DATE_FORMS = (
    re.compile(r"(?<!\d)(?P<year>\d{4})-(?P<month>\d{1,2})-(?P<day>\d{1,2})(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?(?!\d)"),
    re.compile(r"(?<!\d)(?P<day>\d{1,2})(?:st|nd|rd|th)?\s+" + _MONTH_NAME + r",?\s+(?P<year>\d{4})(?!\d)"),
    re.compile(_MONTH_NAME + r"\s+(?P<day>\d{1,2})(?:st|nd|rd|th)?,?\s+(?P<year>\d{4})(?!\d)"),
)
_LANGUAGE_TAG = re.compile(r"[a-z]{2}(?:-[a-z]{2})?", re.IGNORECASE)  # how language tags are written: "fr", "pt-BR"
_ID = re.compile(r"(?=\S*[^\W\d_])(?=\S*\d)\S+")  # one token with a letter and a digit: "C-17", "call7"
_KEY = re.compile(r"\S*\d\S*")  # one token with a digit, the shape of any id: "4711", "C-17"
# A speaker label: one to three words, the first starting with a letter, then a colon and what was said.
_LABEL = re.compile(r"([^\W\d_][\w'.&()/-]*(?: [\w'.&()/-]+){0,2}) ?:(?:\s+(.*))?")
# Fields in a transcript header are separated by a middle dot, a bullet or a bar: "Segment: Spa hotels · 9 rooms".
_FIELD_LIST = re.compile(r"\s[|" + chr(0x00B7) + chr(0x2022) + r"]\s")
_FIELD_PARTS = re.compile(r"\s[|" + chr(0x00B7) + chr(0x2022) + r"]\s|[,;]\s")


def segment_matches(segment: str, audience: str) -> bool:
    """FR-05: a call's segment is the audience when the two are equal ignoring case, punctuation, spaces and a final
    plural "s". Reading uses it to find the segment column; cleaning, to keep the audience's calls. An unknown
    audience ("") matches nothing; cleaning then skips the segment filter."""
    key = _segment_key(audience)
    return bool(key) and _segment_key(segment) == key


def export_calls(asset: Asset, audience: str) -> tuple[list[Call], list[IgnoredItem]]:
    """One call per row of a call export, or nothing and the reason when its calls cannot be read reliably. A date or
    language column that cannot be told apart is reported too, and the calls are kept without it. A fully blank row is
    not a call. A column whose header reads as an instruction is dropped and reported once. Without an audience there
    is no segment column to find, so the segment stays with the other fields."""
    rows = [row for row in asset.rows if any(value.strip() for value in row.values())]
    columns = [column for column in asset.columns if any(row.get(column) for row in rows)]  # with some value
    problems = [
        quarantined(asset.file_name, why, "column header", column, rest="file")
        for column in columns
        if (why := instruction_reason(column))
    ]
    columns = [column for column in columns if not instruction_reason(column)]
    text = _text_column(columns, rows)
    if text is None:
        return [], [*problems, _unreadable(asset.file_name, "no column clearly holds the text of the calls")]
    others = [column for column in columns if column != text]
    dates = [column for column in others if _share(rows, column, _is_date) >= _MOST]
    languages = [column for column in others if _share(rows, column, _LANGUAGE_TAG.fullmatch) >= _MOST]
    pieces = _pieces_of_calls(rows, text, [column for column in others if column not in dates])
    if pieces:
        why = f'most rows hold one line and rows that share a "{pieces}" come together: each row is a piece of a call'
        return [], [*problems, _unreadable(asset.file_name, why)]
    id_like = [column for column in others if all(_ID.fullmatch(row.get(column, "")) for row in rows)]
    unique_ids = [column for column in id_like if len({row[column] for row in rows}) == len(rows)]
    date, language, own_id = _single(dates), _single(languages), _single(unique_ids)
    others = [column for column in others if column not in (date, language, own_id)]
    segment, why = _segment_column(others, rows, audience) if audience.strip() else (None, "")
    if why:
        return [], [*problems, _unreadable(asset.file_name, why)]
    recognised = _Columns(text=text, segment=segment, date=date, language=language, own_id=own_id)
    others = [column for column in others if column != segment]
    calls = [_row_call(asset, n, row, recognised, others) for n, row in enumerate(rows, start=1)]
    if date is None:
        found = f"columns {_names(dates)} all hold dates and none is clearly the call date" if dates else ""
        why = f"{found or 'no column holds dates'}, so its calls are kept without dates"
        problems.append(_unreadable(asset.file_name, why))
    if len(languages) > 1:
        why = f"columns {_names(languages)} all hold language codes, so its calls are kept without a language"
        problems.append(_unreadable(asset.file_name, why))
    return calls, problems


def transcript_calls(asset: Asset, audience: str) -> tuple[list[Call], list[IgnoredItem]]:
    """One call per transcript of a document. The transcripts are the sections at the heading level of the
    sections that hold speaker-labelled lines, so a transcript with nothing but a note in brackets is still found.
    A header line in the middle of a conversation means transcripts are not separated by headings: the document is
    reported, never read as one long call. A transcript without a date is kept and reported."""
    levels = {section.level for section in asset.sections if any(split_line(line).speaker for line in section.lines)}
    sections = [section for section in asset.sections if section.level in levels]
    if not sections:
        return [], [_unreadable(asset.file_name, "none of its sections holds speaker-labelled lines")]
    calls, problems = [], []
    for n, section in enumerate(sections, start=1):
        speakers = _speakers(section.lines)
        header, talk = _split_header(section.lines, audience, speakers)
        where = section.heading or section.id
        if any(_starts_another_call(line, speakers) for line in talk):
            why = f'it could not be split into calls: a header line comes in the middle of a conversation ("{where}")'
            return [], [_unreadable(asset.file_name, why)]
        metadata = {"heading": section.heading}
        if header:
            metadata["header"] = "\n".join(header)
        texts = [section.heading, *header]
        call = Call(
            id=f"{asset.key}#t{n}",
            source_file=asset.file_name,
            date=next((day for text in texts if (day := find_date(text))), None),
            segment=_header_segment(texts, audience) if audience.strip() else "",  # else it stays in the header
            metadata=metadata,
            lines=[split_line(line) for line in talk if line.strip()],
        )
        calls.append(call)
        if call.date is None:
            why = f'neither the heading nor the header of "{where}" holds a date, so the call is kept without a date'
            problems.append(_unreadable(call.id, why))
    return calls, problems


def split_lines(text: str) -> list[CallLine]:
    """The non-empty lines of a call's text, each split into its speaker label and what was said."""
    return [split_line(line) for line in text.splitlines() if line.strip()]


def split_line(line: str) -> CallLine:
    """Split "Rep: Hello." into speaker "Rep" and text "Hello.". A label must look like a name (every word starts
    with a capital or a digit), so "the problem is: price" stays one piece of text without a speaker."""
    line = line.strip()
    match = _LABEL.fullmatch(line)
    if match and all(word[0].isupper() or word[0] in "(0123456789" for word in match[1].split()):
        return CallLine(speaker=match[1], text=(match[2] or "").strip())
    return CallLine(speaker="", text=line)


def find_date(text: str, whole: bool = False) -> dt.date | None:
    """The earliest date written in the text; with whole=True, a date only when the whole text is one."""
    if whole:
        matches = [match for form in _DATE_FORMS if (match := form.fullmatch(text.strip()))]
    else:
        matches = sorted((match for form in _DATE_FORMS for match in form.finditer(text)), key=re.Match.start)
    return next((day for match in matches if (day := _to_date(match))), None)


def _is_date(value: str) -> bool:
    return find_date(value, whole=True) is not None


def _to_date(match: re.Match[str]) -> dt.date | None:
    month = match["month"]
    names = (n for n, name in enumerate(_MONTHS, start=1) if name.startswith(month.lower()))
    number = int(month) if month.isdigit() else next(names, 0)
    try:
        return dt.date(int(match["year"]), number, int(match["day"]))
    except ValueError:  # not a real day, or a word that is not a month
        return None


def _segment_key(text: str) -> str:
    """The form segments are compared in: case-folded, without punctuation or spaces, without a final "s"."""
    return re.sub(r"[\W_]+", "", comparable(text)).removesuffix("s")


def _unreadable(ref: str, why: str) -> IgnoredItem:
    """The report of a file, or of a call, that code could not read reliably; ref names which."""
    reason = f"Not read reliably: {why}. A person should check it."
    return IgnoredItem(kind=IgnoredKind.UNREADABLE, ref=ref, reason=reason)


def _names(columns: list[str]) -> str:
    return ", ".join(f'"{column}"' for column in columns)


@dataclass(frozen=True)
class _Columns:
    """The columns of an export that code recognised; None when no column could be told apart."""

    text: str
    segment: str | None
    date: str | None
    language: str | None
    own_id: str | None


def _row_call(asset: Asset, n: int, row: dict[str, str], columns: _Columns, others: list[str]) -> Call:
    """One row as a call. A language value that is not a language tag stays with the other fields, where quarantine
    screens it, so no unchecked text reaches a model through the language."""
    value = row.get(columns.language, "") if columns.language else ""
    tag = value.lower() if _LANGUAGE_TAG.fullmatch(value) else ""
    metadata = {column: row[column] for column in others if row.get(column)}
    if columns.language and value and not tag:
        metadata[columns.language] = value
    return Call(
        id=row[columns.own_id] if columns.own_id else f"{asset.key}#t{n}",
        source_file=asset.file_name,
        date=find_date(row.get(columns.date, ""), whole=True) if columns.date else None,
        segment=row.get(columns.segment, "") if columns.segment else "",
        language=tag,
        metadata=metadata,
        lines=split_lines(row.get(columns.text, "")),
    )


def _text_column(columns: list[str], rows: list[dict[str, str]]) -> str | None:
    """The column that holds the calls: the one with the most words, if it holds more than all others together."""
    words = {column: sum(word_count(row.get(column, "")) for row in rows) for column in columns}
    best = max(columns, key=words.__getitem__, default=None)
    return best if best is not None and words[best] > sum(words.values()) - words[best] else None


def _pieces_of_calls(rows: list[dict[str, str]], text: str, columns: list[str]) -> str | None:
    """A column of ids (tokens with a digit) that runs in blocks, each id on adjacent rows and most rows sharing
    theirs, in an export where most rows hold a single line: one row per utterance, so a row is a piece of a call.
    An account or rep id repeats too, but spread across the sheet, or on rows that hold whole conversations."""
    if _share(rows, text, lambda value: len(split_lines(value)) == 1) <= 0.5:
        return None
    for column in columns:
        values = [row.get(column, "") for row in rows]
        if not all(_KEY.fullmatch(value) for value in values):
            continue
        times = Counter(values)
        blocks = [value for n, value in enumerate(values) if n == 0 or value != values[n - 1]]
        if len(blocks) == len(times) and sum(times[value] > 1 for value in values) > len(values) / 2:
            return column
    return None


def _segment_column(columns: list[str], rows: list[dict[str, str]], audience: str) -> tuple[str | None, str]:
    """The column whose values hold the audience. When several do, a header that says "segment" breaks the tie
    (header names never decide alone); without one, the columns must agree on every row. Otherwise the file is
    reported, and the second value says why."""
    candidates = [column for column in columns if any(segment_matches(row.get(column, ""), audience) for row in rows)]
    if not candidates:
        return None, f'none of its columns holds the audience "{audience}", so its {len(rows)} rows cannot be matched'
    named = [column for column in candidates if "segment" in column.casefold()]
    if len(named) == 1:
        return named[0], ""
    decisions = {tuple(segment_matches(row.get(column, ""), audience) for row in rows) for column in candidates}
    if len(decisions) == 1:
        return candidates[0], ""
    return None, f'columns {_names(candidates)} all hold the audience "{audience}" but disagree on some rows'


def _share(rows: list[dict[str, str]], column: str, fits: Callable[[str], object]) -> float:
    """The share of a column's filled values that fit a test."""
    values = [row[column] for row in rows if row.get(column)]
    return sum(bool(fits(value)) for value in values) / len(values) if values else 0.0


def _single(columns: list[str]) -> str | None:
    """The column, when exactly one fits: two date columns, for example, leave the date unknown."""
    return columns[0] if len(columns) == 1 else None


def _speakers(lines: list[str]) -> set[str]:
    """The speakers of a conversation: the labels used on two or more lines."""
    used = Counter(split_line(line).speaker for line in lines)
    return {label for label, times in used.items() if label and times > 1}


def _split_header(lines: list[str], audience: str, speakers: set[str]) -> tuple[list[str], list[str]]:
    """A transcript's header lines and its conversation. Leading lines are header only when they list fields or name
    the segment, or when they hold a date or the audience and no speaker says them; the conversation starts at the
    first line that is none of these, so a customer's only line, or "Rep: Today is ...", is never a header."""
    for n, line in enumerate(lines):
        said = split_line(line).speaker in speakers
        holds_audience = any(segment_matches(value, audience) for _, value in _fields(line))
        if not (_lists_fields(line) or (not said and (find_date(line) or holds_audience))):
            return lines[:n], lines[n:]
    return lines, []


def _starts_another_call(line: str, speakers: set[str]) -> bool:
    """A header line in the middle of a conversation: it lists fields, names the segment, or holds a date that no
    speaker says. It means the document's transcripts are not separated by headings."""
    return _lists_fields(line) or (split_line(line).speaker not in speakers and find_date(line) is not None)


def _lists_fields(line: str) -> bool:
    """A line that reads as a header: several fields in a row, or a field labelled "segment"."""
    return bool(_FIELD_LIST.search(line)) or "segment" in split_line(line).speaker.casefold()


def _fields(text: str) -> list[tuple[str, str]]:
    """The fields of a header text, as (label, value); the label is "" for a value written without one."""
    fields = []
    for part in _FIELD_PARTS.split(normalise(text)):
        label, colon, value = part.partition(":")
        fields.append((label.strip(), value.strip()) if colon else ("", label.strip()))
    return fields


def _header_segment(texts: list[str], audience: str) -> str:
    """A transcript's segment: the value of a header field labelled "segment", or else a header value that is the
    audience; "" when the header states neither."""
    fields = [field for text in texts for field in _fields(text)]
    labelled = next((value for label, value in fields if "segment" in label.casefold()), "")
    return labelled or next((value for _, value in fields if segment_matches(value, audience)), "")
