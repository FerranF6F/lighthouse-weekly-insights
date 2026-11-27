"""Step 3 · Turn call assets into calls (FR-05 to FR-08): the rows of a call export and the transcripts of a document
become Calls with their date, segment, language, other fields and speaker-labelled lines.

An export's columns are recognised by their values, because next week's export may name and order them differently.
When the values cannot tell which column is which, code does not guess: the file is reported for a person to check.
"""

from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from collections.abc import Callable

from ..contracts import Asset, Call, CallLine, IgnoredItem, IgnoredKind
from ..text import comparable, normalise, word_count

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
_LANGUAGE_TAG = re.compile(r"[a-z]{2}(?:-[A-Z]{2})?")  # how language tags are written: "en", "nl", "pt-BR"
_ID = re.compile(r"(?=\S*[^\W\d_])(?=\S*\d)\S+")  # one token with a letter and a digit: "C-17", "call7"
# A speaker label: one to three words, the first starting with a letter, then a colon and what was said.
_LABEL = re.compile(r"([^\W\d_][\w'.&()/-]*(?: [\w'.&()/-]+){0,2}) ?:(?:\s+(.*))?")
# Fields in a transcript header are separated by a middle dot, a bullet or a bar: "Segment: X · 18 rooms".
_FIELD_LIST = re.compile(r"\s[|" + chr(0x00B7) + chr(0x2022) + r"]\s")
_FIELD_PARTS = re.compile(r"\s[|" + chr(0x00B7) + chr(0x2022) + r"]\s|[,;]\s")


def segment_matches(segment: str, audience: str) -> bool:
    """FR-05: a call's segment is the audience when the two are equal ignoring case, punctuation and a final
    plural "s". Reading uses it to find the segment column; cleaning, to keep the audience's calls."""
    key = _segment_key(audience)
    return bool(key) and _segment_key(segment) == key


def export_calls(asset: Asset, audience: str) -> tuple[list[Call], list[IgnoredItem]]:
    """One call per row of a call export, or nothing and the reason when its columns cannot be recognised."""
    rows = asset.rows
    columns = [column for column in asset.columns if any(row.get(column) for row in rows)]  # with some value
    text = _text_column(columns, rows)
    if text is None:
        reason = (
            "It was given the role of call export, but no column clearly holds the text of the calls, so it was "
            "not read. A person should check the file."
        )
        return [], [IgnoredItem(kind=IgnoredKind.NOT_EMAIL_ASSET, ref=asset.file_name, reason=reason)]
    others = [column for column in columns if column != text]
    date = _only(others, lambda column: _share(rows, column, _is_date) >= _MOST)
    language = _only(others, lambda column: _share(rows, column, _LANGUAGE_TAG.fullmatch) >= _MOST)
    own_id = _only(others, lambda column: _is_id_column(rows, column))
    others = [column for column in others if column not in (date, language, own_id)]
    segment, problem = _segment_column(others, rows, audience)
    if segment is None:
        return [], [IgnoredItem(kind=IgnoredKind.OTHER_SEGMENT, ref=asset.file_name, reason=problem)]
    calls = [
        Call(
            id=row[own_id] if own_id else f"{asset.key}#t{n}",
            source_file=asset.file_name,
            date=find_date(row.get(date, ""), whole=True) if date else None,
            segment=row.get(segment, ""),
            language=row.get(language, "") if language else "",
            metadata={column: row[column] for column in others if column != segment and row.get(column)},
            lines=split_lines(row.get(text, "")),
        )
        for n, row in enumerate(rows, start=1)
    ]
    return calls, []


def transcript_calls(asset: Asset, audience: str) -> tuple[list[Call], list[IgnoredItem]]:
    """One call per transcript of a document. The transcripts are the sections at the heading level of the
    sections that hold speaker-labelled lines, so a transcript with nothing but a note in brackets is still found."""
    levels = {section.level for section in asset.sections if any(split_line(line).speaker for line in section.lines)}
    sections = [section for section in asset.sections if section.level in levels]
    if not sections:
        reason = (
            "It was given the role of call transcripts, but none of its sections holds speaker-labelled lines, so "
            "no call was read. A person should check the file."
        )
        return [], [IgnoredItem(kind=IgnoredKind.NOT_EMAIL_ASSET, ref=asset.file_name, reason=reason)]
    calls = []
    for n, section in enumerate(sections, start=1):
        header, talk = _split_header(section.lines)
        fields = [section.heading, *header]
        metadata = {"heading": section.heading}
        if header:
            metadata["header"] = "\n".join(header)
        calls.append(
            Call(
                id=f"{asset.key}#t{n}",
                source_file=asset.file_name,
                date=next((day for text in fields if (day := find_date(text))), None),
                segment=_header_segment(fields, audience),
                metadata=metadata,
                lines=[split_line(line) for line in talk if line.strip()],
            )
        )
    return calls, []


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


def line_text(line: CallLine) -> str:
    """A line as it was written: "Rep: Hello."."""
    return f"{line.speaker}: {line.text}" if line.speaker else line.text


def find_date(text: str, whole: bool = False) -> dt.date | None:
    """The first date written in the text; with whole=True, only when the whole text is a date."""
    for form in _DATE_FORMS:
        for match in [form.fullmatch(text.strip())] if whole else form.finditer(text):
            if match and (day := _to_date(match)):
                return day
    return None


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
    """The form segments are compared in: case-folded, punctuation as spaces, without a final "s"."""
    return re.sub(r"[\W_]+", " ", comparable(text)).strip().removesuffix("s").strip()


def _text_column(columns: list[str], rows: list[dict[str, str]]) -> str | None:
    """The column that holds the calls: the one with the most words, if it holds more than all others together."""
    words = {column: sum(word_count(row.get(column, "")) for row in rows) for column in columns}
    best = max(columns, key=words.__getitem__, default=None)
    return best if best is not None and words[best] > sum(words.values()) - words[best] else None


def _segment_column(columns: list[str], rows: list[dict[str, str]], audience: str) -> tuple[str | None, str]:
    """The column whose values hold the audience. When several do, a header that says "segment" breaks the tie
    (header names never decide alone); without one, the columns must agree on every row. Otherwise the file is
    reported, and the second value says why."""
    candidates = [column for column in columns if any(segment_matches(row.get(column, ""), audience) for row in rows)]
    if not candidates:
        return None, (
            f'None of its columns holds the audience "{audience}", so its {len(rows)} rows cannot be matched to it. '
            "The owner picks the segment."
        )
    named = [column for column in candidates if "segment" in column.casefold()]
    if len(named) == 1:
        return named[0], ""
    decisions = {tuple(segment_matches(row.get(column, ""), audience) for row in rows) for column in candidates}
    if len(decisions) == 1:
        return candidates[0], ""
    names = ", ".join(f'"{column}"' for column in candidates)
    return None, (
        f'Columns {names} all hold the audience "{audience}" but disagree on some rows, so code cannot tell which '
        "one is the segment. A person should check the file."
    )


def _is_id_column(rows: list[dict[str, str]], column: str) -> bool:
    """Every row has a value, every value is a single token with a letter and a digit, and no value repeats."""
    values = [row.get(column, "") for row in rows]
    return all(_ID.fullmatch(value) for value in values) and len(set(values)) == len(values)


def _share(rows: list[dict[str, str]], column: str, fits: Callable[[str], object]) -> float:
    """The share of a column's filled values that fit a test."""
    values = [row[column] for row in rows if row.get(column)]
    return sum(bool(fits(value)) for value in values) / len(values) if values else 0.0


def _only(columns: list[str], fits: Callable[[str], bool]) -> str | None:
    """The column that fits, when exactly one does: two date columns, for example, leave the date unknown."""
    found = [column for column in columns if fits(column)]
    return found[0] if len(found) == 1 else None


def _split_header(lines: list[str]) -> tuple[list[str], list[str]]:
    """A transcript's header lines and its conversation. The conversation starts at the first line that is not a
    list of fields and is spoken by a speaker, a label used on more than one line; when nobody speaks twice (a very
    short or failed call), at the first line that is not a list of fields."""
    used = Counter(split_line(line).speaker for line in lines)
    speakers = {label for label, times in used.items() if label and times > 1}
    for n, line in enumerate(lines):
        if not _FIELD_LIST.search(line) and (not speakers or split_line(line).speaker in speakers):
            return lines[:n], lines[n:]
    return lines, []


def _header_segment(fields: list[str], audience: str) -> str:
    """A transcript's segment: the value of a header field labelled "segment", or else a header value that is the
    audience; "" when the header states neither."""
    parts = [part.partition(":") for text in fields for part in _FIELD_PARTS.split(normalise(text))]
    labelled = next((value.strip() for label, colon, value in parts if colon and "segment" in label.casefold()), "")
    values = [(value if colon else label).strip() for label, colon, value in parts]
    return labelled or next((value for value in values if segment_matches(value, audience)), "")
