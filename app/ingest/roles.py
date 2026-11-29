"""Step 1 · Read the assets: decide what one file is for the email from its structure and content, never from its
file name (FR-01).

Each role has a few signs: things such documents usually show in English marketing work, for example a subject line
and a greeting in a sent email, lines that start with who is speaking in a call transcript, or the proof points and
the claims that are not allowed in a positioning brief. Code is sure of a role only when that role shows at least two
of its signs and no other role shows more than one; the call roles also need speech. Otherwise the role it proposes
is marked unsure and the owner picks; the model is never asked (constitution, principle 9; D-25).

A file with clear structure and no sign of any role is proposed as not an email asset, and a file with too little
structure to tell as unknown. Both are unsure, because no evidence is not certainty: the owner confirms or picks.
One sign of a call role other than speech, alone, is no sign: an agenda with a dated heading or a calendar with a
column of dates is proposed as not an email asset too.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable

from ..contracts import Asset, AssetRole
from ..text import normalise

ROLE_NAMES = {
    AssetRole.BRIEF: "a positioning brief",
    AssetRole.BLOG_POST: "a blog post",
    AssetRole.RULES: "an email rules document",
    AssetRole.CALL_EXPORT: "a call export",
    AssetRole.CALL_TRANSCRIPTS: "call transcripts",
    AssetRole.PREVIOUS_EMAIL: "a previous email",
    AssetRole.NOT_EMAIL_ASSET: "not an email asset",
    AssetRole.UNKNOWN: "unknown",
}

# ---------------------------------------------------------------- how English documents write these things

_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_DATE = (
    r"(?:\d{4}-\d{1,2}-\d{1,2}"  # 2026-03-14
    r"|\d{1,2}[/.]\d{1,2}[/.]\d{2,4}"  # 14/03/2026
    rf"|\d{{1,2}}(?:st|nd|rd|th)? {_MONTH},? \d{{4}}"  # 14 March 2026
    rf"|{_MONTH} \d{{1,2}}(?:st|nd|rd|th)?,? \d{{4}})"  # March 14, 2026
)
_DATE_IN_TEXT = re.compile(rf"\b{_DATE}\b", re.IGNORECASE)
_DATE_VALUE = re.compile(rf"{_DATE}(?:[ T]\d{{1,2}}:\d{{2}}(?::\d{{2}})?)?", re.IGNORECASE)  # a cell that is a date

# "Name: what they said", optionally after a timestamp; a name has one to three words and starts with a letter,
# which must be a capital in any alphabet (checked in _is_conversation, as the pattern cannot say "any capital").
_SPEAKER = re.compile(r"^(?:[\[(]?\d{1,2}:\d{2}(?::\d{2})?[\])]?\s*)?([^\W\d_][\w.'&-]*(?: [\w.'&-]+){0,2}) ?: +\S")

_POSITIONING = re.compile(
    r"\b(?:audiences?|personas?|positioning|value propositions?|messages?|messaging|pillars?)\b", re.IGNORECASE
)
_PROOF = re.compile(r"\b(?:proof|evidence)\b", re.IGNORECASE)
_CLAIM_WORDS = re.compile(r"\b(?:claims?|statements?|say|promises?)\b", re.IGNORECASE)
_NOT_ALLOWED = re.compile(r"\b(?:not allowed|forbidden|prohibited|never|must not|do not|don't)\b", re.IGNORECASE)

_LIMIT = re.compile(r"\b\d+(?:\s*(?:-|to)\s*\d+)?\s*(?:characters|chars|words)\b", re.IGNORECASE)
_TICK_BOXES = "".join(map(chr, (0x2610, 0x2611, 0x2612, 0x2713, 0x2714)))  # ballot boxes and check marks
_TICK_BOX = re.compile(rf"^(?:\[[ xX]?\]|[{_TICK_BOXES}])")
_CHECKLIST = re.compile(r"\bcheck ?lists?\b", re.IGNORECASE)
_EMAIL_PARTS = [
    re.compile(rf"\b(?:{words})\b", re.IGNORECASE)
    for words in (
        "subject",
        "preview|preheader",
        "greeting|salutation",
        "sign-?off|signature",
        "call to action|cta|button",
        "footer|unsubscribe",
    )
]

_PUBLICATION = re.compile(r"\b(?:published|posted)\b|\breading time\b|\bmin(?:ute)? read\b", re.IGNORECASE)
_BYLINE = re.compile(r"^(?:Written )?[Bb]y [A-Z]")  # "By Jane Doe"
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_INVITATION = re.compile(
    r"^[\[(\"']?(?:book|request|schedule|sign up|register|subscribe|download|try|get started|start|see|watch"
    r"|read more|learn more|discover|explore|join|contact us|talk to|reach out|find out|check out)\b",
    re.IGNORECASE,
)

_SUBJECT_LINE = re.compile(r"^subject(?: line)?\s*:\s*\S", re.IGNORECASE)
_GREETING = re.compile(r"^(?:hi|hello|hey|dear|greetings|good (?:morning|afternoon|evening))\b.{0,30}[,!]$", re.I)
_SIGN_OFF = re.compile(
    r"^(?:(?:warm|warmest|kind|best|many) (?:regards|wishes|thanks)|regards|best|cheers|thanks|thank you"
    r"|sincerely|all the best|talk soon)(?:[,!]|$)",
    re.IGNORECASE,
)
_RESULT = re.compile(
    r"\b(?:open rate|opens|click-through|click rate|clicks|ctr|unsubscribes?|bounce rate|reply rate)\b",
    re.IGNORECASE,
)
_PERCENT = re.compile(r"\d+(?:\.\d+)?\s*%")
_SENT = re.compile(rf"^(?:date )?sent\b.*\b{_DATE}\b", re.IGNORECASE)

_CALL_HEADING = re.compile(r"\b(?:calls?|meetings?|transcripts?|conversations?)\b", re.IGNORECASE)
_CALL_COLUMN_WORDS = {"call", "calls", "transcript", "transcripts", "rep", "agent", "speaker", "recording", "duration"}

# ---------------------------------------------------------------- small tests on lines and columns


def _speakers(lines: list[str]) -> Counter[str]:
    """How many lines each speaker label starts ("Name: what they said")."""
    matches = [match for line in lines if (match := _SPEAKER.match(line)) and match.group(1)[0].isupper()]
    return Counter(match.group(1) for match in matches)


def _is_conversation(lines: list[str]) -> bool:
    """At least two speakers who each speak more than once, and their lines are at least half of all lines. A
    document's calls are read together, so a label used once ("Version: 2.3") is not a speaker."""
    labels = _speakers(lines)
    speakers = [label for label, count in labels.items() if count >= 2]
    return len(speakers) >= 2 and 2 * sum(labels[speaker] for speaker in speakers) >= len(lines)


def _is_exchange(lines: list[str]) -> bool:
    """One call, in one cell: at least two speakers, and their lines are at least half of all lines. A short call
    can be a single question and its answer, so a speaker may speak only once."""
    labels = _speakers(lines)
    return len(labels) >= 2 and 2 * sum(labels.values()) >= len(lines)


def _ends_with_invitation(lines: list[str]) -> bool:
    """A sentence in the last three lines starts by inviting the reader to act."""
    sentences = [sentence for line in lines[-3:] for sentence in _SENTENCE_END.split(line)]
    return any(_INVITATION.match(sentence) for sentence in sentences)


def _short(line: str) -> bool:
    return len(line.split()) <= 6


def _lines(text: str) -> list[str]:
    """The non-empty lines of a cell or a paragraph (which may hold line breaks), each normalised."""
    return [line for line in (normalise(part) for part in text.splitlines()) if line]


def _values(rows: list[dict[str, str]], column: str) -> list[str]:
    return [row[column] for row in rows if row.get(column, "").strip()]


def _has_date_column(columns: list[str], rows: list[dict[str, str]]) -> bool:
    """A column with values, at least four in five of them dates."""
    for column in columns:
        values = _values(rows, column)
        if values and 5 * sum(bool(_DATE_VALUE.fullmatch(value.strip())) for value in values) >= 4 * len(values):
            return True
    return False


def _has_conversation_column(columns: list[str], rows: list[dict[str, str]]) -> bool:
    """A column with values, at least half of them exchanges, one line per turn, and in at least one of them the
    turn comes back to a speaker. A list of fields ("Name: ...", "Phone: ...") also starts each line with a label,
    but fills each field once."""
    for column in columns:
        values = [_lines(value) for value in _values(rows, column)]
        exchanges = [lines for lines in values if _is_exchange(lines)]
        comes_back = any(max(_speakers(lines).values()) >= 2 for lines in exchanges)
        if values and 2 * len(exchanges) >= len(values) and comes_back:
            return True
    return False


def _has_call_columns(columns: list[str], rows: list[dict[str, str]]) -> bool:
    return any(set(re.findall(r"[a-z]+", column.lower())) & _CALL_COLUMN_WORDS for column in columns)


# ---------------------------------------------------------------- the signs of each role

DocumentSign = Callable[[list[str], list[str]], bool]  # (headings, lines) -> whether the sign shows
SpreadsheetSign = Callable[[list[str], list[dict[str, str]]], bool]  # (columns, rows) -> whether the sign shows

_SPEECH_IN_LINES = "lines that mostly start with who is speaking ('Name: what they said')"
_SPEECH_IN_COLUMN = "a column of conversations, each line starting with who is speaking"

DOCUMENT_SIGNS: list[tuple[AssetRole, str, DocumentSign]] = [
    (
        AssetRole.BRIEF,
        "headings about its audience, positioning or key messages",
        lambda headings, lines: any(_POSITIONING.search(heading) for heading in headings),
    ),
    (
        AssetRole.BRIEF,
        "headings for proof points",
        lambda headings, lines: any(_PROOF.search(heading) for heading in headings),
    ),
    (
        AssetRole.BRIEF,
        "a heading for claims that are not allowed",
        lambda headings, lines: any(
            _CLAIM_WORDS.search(heading) and _NOT_ALLOWED.search(heading) for heading in headings
        ),
    ),
    (
        AssetRole.RULES,
        "limits in characters or words",
        lambda headings, lines: sum(bool(_LIMIT.search(line)) for line in lines) >= 2,
    ),
    (
        AssetRole.RULES,
        "a checklist",
        lambda headings, lines: (
            any(_CHECKLIST.search(heading) for heading in headings)
            or sum(bool(_TICK_BOX.match(line)) for line in lines) >= 2
        ),
    ),
    (
        AssetRole.RULES,
        "rules for the parts of an email (subject, greeting, call to action)",
        lambda headings, lines: sum(any(part.search(text) for text in headings + lines) for part in _EMAIL_PARTS) >= 3,
    ),
    (
        AssetRole.BLOG_POST,
        "a line near the top saying when it was published, who wrote it or how long it takes to read",
        lambda headings, lines: any(_PUBLICATION.search(line) or _BYLINE.match(line) for line in lines[:3]),
    ),
    (
        AssetRole.BLOG_POST,
        "an ending that invites the reader to act (book, sign up, read more)",
        lambda headings, lines: _ends_with_invitation(lines),
    ),
    (AssetRole.CALL_TRANSCRIPTS, _SPEECH_IN_LINES, lambda headings, lines: _is_conversation(lines)),
    (
        AssetRole.CALL_TRANSCRIPTS,
        "a heading with a date",
        lambda headings, lines: any(_DATE_IN_TEXT.search(heading) for heading in headings),
    ),
    (
        AssetRole.CALL_TRANSCRIPTS,
        "headings that name calls, meetings or transcripts",
        lambda headings, lines: any(_CALL_HEADING.search(heading) for heading in headings),
    ),
    (
        AssetRole.PREVIOUS_EMAIL,
        "a subject line",
        lambda headings, lines: any(_SUBJECT_LINE.match(line) and not _LIMIT.search(line) for line in lines),
    ),
    (
        AssetRole.PREVIOUS_EMAIL,
        "a greeting line",
        lambda headings, lines: any(_GREETING.match(line) and _short(line) for line in lines),
    ),
    (
        AssetRole.PREVIOUS_EMAIL,
        "a sign-off line",
        lambda headings, lines: any(_SIGN_OFF.match(line) and _short(line) for line in lines),
    ),
    (
        AssetRole.PREVIOUS_EMAIL,
        "results such as open or click rates",
        lambda headings, lines: any(_RESULT.search(line) and _PERCENT.search(line) for line in lines),
    ),
    (
        AssetRole.PREVIOUS_EMAIL,
        "a line saying when it was sent",
        lambda headings, lines: any(_SENT.search(line) for line in lines),
    ),
]

SPREADSHEET_SIGNS: list[tuple[AssetRole, str, SpreadsheetSign]] = [
    (AssetRole.CALL_EXPORT, "a column of dates", _has_date_column),
    (AssetRole.CALL_EXPORT, _SPEECH_IN_COLUMN, _has_conversation_column),
    (AssetRole.CALL_EXPORT, "column names about calls (call, rep, agent)", _has_call_columns),
]

# Calls are what people said: without speech, dates and call-like headings or columns are not enough to be sure,
# and one of them alone is no sign of calls at all: agendas, calendars and reports have dated headings too.
SURE_ONLY_WITH = {AssetRole.CALL_TRANSCRIPTS: _SPEECH_IN_LINES, AssetRole.CALL_EXPORT: _SPEECH_IN_COLUMN}

# ---------------------------------------------------------------- deciding


def detect_role(asset: Asset) -> Asset:
    """The asset with its role, whether code is sure of it, and why in plain words. A role already set when the
    file was read (a file that could not be read) is kept."""
    if asset.role is not AssetRole.UNKNOWN:
        return asset
    if asset.columns:
        found = [(role, sign) for role, sign, shows in SPREADSHEET_SIGNS if shows(asset.columns, asset.rows)]
        enough_to_tell = bool(asset.rows)
        nothing_found = "a spreadsheet without a column of dates, a column of conversations or columns about calls"
    else:
        headings = [normalise(section.heading) for section in asset.sections if section.heading]
        lines = [line for section in asset.sections for text in section.lines for line in _lines(text)]
        found = [(role, sign) for role, sign, shows in DOCUMENT_SIGNS if shows(headings, lines)]
        enough_to_tell = len(headings) >= 2
        nothing_found = (
            "a document with headings and text, but none of the signs of a positioning brief, a blog post, email"
            " rules, call transcripts or a previous email"
        )
    role, confident, reason = _decide(found, enough_to_tell, nothing_found)
    return asset.model_copy(update={"role": role, "role_confident": confident, "role_reason": reason})


def _decide(
    found: list[tuple[AssetRole, str]], enough_to_tell: bool, nothing_found: str
) -> tuple[AssetRole, bool, str]:
    """Sure when one role shows at least two signs, including the one it cannot do without, and no other role
    shows more than one. Otherwise the leading role is proposed, or unknown when two roles tie, and the owner
    picks. A call role with a single sign that is not speech is set aside: that sign alone is no sign of calls. No
    sign at all is no evidence either way: the file is proposed as not an email asset, unsure."""
    signs: dict[AssetRole, list[str]] = {}
    for role, sign in found:
        signs.setdefault(role, []).append(sign)
    set_aside = {role: more[0] for role, more in signs.items() if _alone_no_sign(role, more)}
    kept = [(role, more) for role, more in signs.items() if role not in set_aside]
    ranked = sorted(kept, key=lambda item: len(item[1]), reverse=True)
    if not ranked:
        if not enough_to_tell:
            reason = "Not sure what this is: it has too little structure to tell. Pick its role."
            return AssetRole.UNKNOWN, False, reason
        why = nothing_found
        if set_aside:  # one at most today: a document shows only transcript signs, a spreadsheet only export signs
            role, sign = next(iter(set_aside.items()))
            why = f"the only thing it shares with {ROLE_NAMES[role]} is {sign}, which alone is not enough to tell"
        return AssetRole.NOT_EMAIL_ASSET, False, f"Probably not an email asset: {why}. Confirm, or pick its role."
    (best, best_signs), *others = ranked
    runner_up = len(others[0][1]) if others else 0
    needed = SURE_ONLY_WITH.get(best)
    if len(best_signs) >= 2 and runner_up <= 1 and (needed is None or needed in best_signs):
        return best, True, f"Looks like {ROLE_NAMES[best]}: {'; '.join(best_signs)}."
    tie = runner_up == len(best_signs)
    looks = ", but also like ".join(f"{ROLE_NAMES[role]} ({'; '.join(more)})" for role, more in ranked)
    lacking = f" It does not have {needed}." if needed and needed not in best_signs and not tie else ""
    reason = f"Not sure: it looks {'' if tie else 'most '}like {looks}.{lacking} Pick its role."
    return (AssetRole.UNKNOWN if tie else best), False, reason


def _alone_no_sign(role: AssetRole, signs: list[str]) -> bool:
    """A call role with one sign, and not speech: a dated heading, a column of dates or a call-like name alone."""
    return role in SURE_ONLY_WITH and len(signs) == 1 and signs[0] != SURE_ONLY_WITH[role]
