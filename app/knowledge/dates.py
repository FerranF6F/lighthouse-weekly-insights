"""Step 2 · Compile the knowledge: dates and review rhythms, read by code from the text the model copied (FR-04,
FR-31). The patterns describe how English writes dates, never one document."""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

from ..text import comparable

MONTHS = [
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
]  # fmt: skip
_SHORT = "jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec"  # short forms
_MONTH = rf"({'|'.join(MONTHS)}|{_SHORT})\.?"
_DAY_MONTH_YEAR = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)? {_MONTH},? (\d{{4}})\b")
_MONTH_DAY_YEAR = re.compile(rf"\b{_MONTH} (\d{{1,2}})(?:st|nd|rd|th)?,? (\d{{4}})\b")
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_MONTH_YEAR = re.compile(rf"\b{_MONTH},? (\d{{4}})\b")
# A month named alone. "may" alone could be the verb or the month, so it is no month, and a text that holds it
# cannot say which month it means; next to a day or a year it counts.
_MONTH_ALONE = re.compile(rf"\b({'|'.join(month for month in MONTHS if month != 'may')}|{_SHORT})\.?(?!\w)")
_MAY = re.compile(r"\bmay\b")
_YEAR = re.compile(r"\b\d{4}\b")

RHYTHM_MONTHS = {"weekly": 0, "monthly": 1, "quarterly": 3, "yearly": 12}  # "weekly" adds seven days instead
_RHYTHMS = {  # the one word of a rhythm text that names its period, and the rhythm it means
    "weekly": "weekly", "week": "weekly",
    "monthly": "monthly", "month": "monthly",
    "quarterly": "quarterly", "quarter": "quarterly",
    "yearly": "yearly", "year": "yearly", "annual": "yearly", "annually": "yearly",
}  # fmt: skip
_RHYTHM_FILLERS = {"review", "reviewed", "reviews", "rhythm", "every", "each", "once", "a", "per", "on", "basis", "is"}
DUE_DAYS = 14  # a source is due in the 14 days before its next review (FR-04)


def _month(name: str) -> int:
    return next(number for number, month in enumerate(MONTHS, start=1) if month.startswith(name[:3]))


def _date(year: str, month: int, day: str) -> date | None:
    try:
        return date(int(year), month, int(day))
    except ValueError:  # for example 31 June
        return None


def read_date(text: str) -> date | None:
    """The first full date in the text: "14 March 2026", "March 14, 2026", "14 Mar 2026" or "2026-03-14"."""
    text = comparable(text)
    if match := _DAY_MONTH_YEAR.search(text):
        return _date(match[3], _month(match[2]), match[1])
    if match := _MONTH_DAY_YEAR.search(text):
        return _date(match[3], _month(match[1]), match[2])
    if match := _ISO.search(text):
        return _date(match[1], int(match[2]), match[3])
    return None


def start_date(text: str, reference: date | None) -> date | None:
    """When something started, from how a text says it. `reference` is the date of the document that says it (its
    own date, copied from it and read by code), or None when it states none.

    A full date gives that day, and a month with a year gives its first day ("June 2026" gives 1 June 2026). A month
    without a year ("in June") infers its year from the document's date: the latest such month not after it, so a
    document dated January that says "in October" means October of the year before; with no document date it gives
    None. A start after the document's date is not resolvable, so it gives None too: code does not guess."""
    text = comparable(text)
    start = read_date(text)
    if start is None and (match := _MONTH_YEAR.search(text)):
        start = date(int(match[2]), _month(match[1]), 1)
    if start is not None:
        return start if reference is None or start <= reference else None
    months = _MONTH_ALONE.findall(text)
    if len(months) != 1 or _YEAR.search(text) or _MAY.search(text) or reference is None:
        return None
    start = date(reference.year, _month(months[0]), 1)
    return start if start <= reference else date(reference.year - 1, start.month, 1)


def read_rhythm(text: str) -> str:
    """weekly, monthly, quarterly or yearly, when the text names exactly one period and nothing else: "Monthly",
    "Reviewed every quarter", "Annual review". Anything else is "": "twice a year", "half-yearly", "biannual",
    "6-monthly" or "every two weeks" name no rhythm code can map exactly, and code never guesses one."""
    words = [word for word in re.findall(r"[a-z0-9]+", comparable(text)) if word not in _RHYTHM_FILLERS]
    return _RHYTHMS.get(words[0], "") if len(words) == 1 else ""


def next_review(last_updated: date, rhythm: str) -> date:
    """The last update plus one rhythm period; a month that is too short ends the period on its last day."""
    if rhythm == "weekly":
        return last_updated + timedelta(days=7)
    months = last_updated.month - 1 + RHYTHM_MONTHS[rhythm]
    year, month = last_updated.year + months // 12, months % 12 + 1
    return date(year, month, min(last_updated.day, calendar.monthrange(year, month)[1]))


def spoken(day: date) -> str:
    """A date as a reason writes it: "14 March 2026"."""
    return f"{day.day} {MONTHS[day.month - 1].title()} {day.year}"
