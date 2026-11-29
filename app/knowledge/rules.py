"""Step 2 · Compile the knowledge: the format rules, read from the rules document, never written in code (FR-03).

Each limit and each rule comes with the phrase that states it. Code keeps a limit only when its phrase is word for
word in the rules and writes its number; a rule only when its phrase is word for word in the rules. Whatever fails
stays at "no rule" and is reported.

The model labels each checklist item and each other rule with the app check that covers it. Code decides, from a
closed list of the checks the app really runs, whether the item's own words name that check; any item whose label
code cannot confirm is manual, in the owner's checklist, whatever the model said (D-36). Three nets keep an item from
going silent: every checklist line of the rules document the model left out is added as manual, quoted as written;
so is every numeric limit that was not read; and a line flagged as an instruction is never added, since it is shown
among the removed instructions instead (FR-08).
"""

from __future__ import annotations

import re

from ..contracts import ChecklistItem, FormatRules
from ..text import comparable, is_verbatim, normalise
from .answer import RulesAnswer
from .verify import Document, Verifier, unique, unquote

_NUMBER_WORDS = [
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty",
]  # fmt: skip
_NONE_WORDS = {"no", "none", "never", "zero", "without"}  # how English writes a limit of 0 ("No emoji")
_LIMIT_LABELS = {  # every numeric limit, as the owner's checklist names it when none was read
    "subject_max_chars": "subject length limit",
    "subject_max_emoji": "subject emoji limit",
    "preview_max_chars": "preview length limit",
    "body_min_words": "minimum body length",
    "body_max_words": "maximum body length",
    "proof_points_required": "proof point count",
}
_STRICTER = {  # a limit stated twice keeps the stricter value; an exact count (proof points) keeps the first
    "subject_max_chars": min,
    "subject_max_emoji": min,
    "preview_max_chars": min,
    "body_max_words": min,
    "body_min_words": max,
}
# A checkbox written before a checklist item: "[ ]", "[x]", or a ballot-box character.
_BOX = re.compile(r"^(?:\[[ xX]?\]|[" + "".join(map(chr, (0x2610, 0x2611, 0x2612))) + r"])\s*")
_CHECKLIST = re.compile(r"\bcheck ?lists?\b")  # a heading that names a checklist, in English
# The checks the app really runs, by the label the model gives an item (FR-15 to FR-21). An item is checked by the
# app only when each of its pieces names one check of its label; the patterns describe English words for these
# checks, never one document. Tracking is the only link check: the app adds parameters, it never opens a link.
_SUBJECT_OR_PREVIEW = r"\b(?:subject|preview|preheader)\b"
_BUTTON = r"\b(?:call to action|cta|button|label)s?\b"
_COUNT = r"\b(?:\d+|one|two|three|four|five|single|only|exactly|at least|at most)\b"
_APP_CHECKS = {
    "links": [r"\b(?:utm|tracking|tracked)\b"],
    "words": [r"\b(?:avoid|banned|forbidden|never (?:use|write|say)|(?:don't|do not) (?:use|write|say))\b"],
    "claims": [r"\b(?:claims?|proof points?|qualifiers?|numbers?|figures?)\b"],
    "format": [
        rf"{_SUBJECT_OR_PREVIEW}.*\b(?:characters?|chars?)\b",  # subject and preview length
        r"\bsubject\b.*\b(?:all caps|capitals|capital letters|upper ?case)\b",  # no all caps
        r"\bemojis?\b",  # emoji in the subject
        r"\b(?:repeats?|repeating|same as|duplicates?)\b.*\bsubject\b",  # the preview does not repeat the subject
        r"\bbody\b.*\bwords?\b",  # body length
        rf"{_COUNT}.*{_BUTTON}|{_BUTTON}.*{_COUNT}",  # one call to action
        rf"{_BUTTON}.*\bverbs?\b",  # the button starts with a verb
        rf"{_COUNT}.*\bproof points?\b",  # the number of proof points
        r"\b(?:greeting|salutation)\b",
        r"\bsign[- ]?off\b",
    ],
}
_QUOTED = re.compile(r'"[^"]*"')  # a quoted text: a greeting, a sign-off or a word, not a rule of its own
_LEAD = re.compile(r"^([^:|]{1,40}?)\s*[:|]\s*(.*)$")  # "Subject: ..." or "Subject line | ...": what the rule is about
_PIECE_END = re.compile(r"[.;:!?,](?:\s+|$)")
_RULES = {  # a rule the model may find -> the FormatRules field it sets, and the value it sets
    "subject_no_all_caps": ("subject_allows_all_caps", False),
    "preview_must_not_repeat_subject": ("preview_may_repeat_subject", False),
    "cta_starts_with_verb": ("cta_starts_with_verb", True),
}


def compile_rules(
    answer: RulesAnswer, rules: Document, check: Verifier, flagged: set[tuple[str, str]] | None = None
) -> FormatRules:
    """The format rules from the model's answer, each one verified against the rules document. `flagged` holds the
    lines flagged as instructions, as (section id, line): the checklist net never adds one (FR-08)."""
    values: dict[str, object] = {}
    for limit in answer.limits:
        phrase, label = unquote(limit.phrase), limit.name.replace("_", " ")
        if not rules.holds(phrase):
            reason = f'The phrase for the limit "{label}" is not word for word in the rules, so the limit was left out.'
            check.report(rules.asset.file_name, reason, f"{limit.value}: {phrase}")
        elif not states(limit.value, phrase):
            reason = f'The limit "{label}" = {limit.value} is not written in its phrase, so it was left out.'
            check.report(rules.asset.file_name, reason, phrase)
        elif limit.name not in values:
            values[limit.name] = limit.value
        elif values[limit.name] != limit.value:
            if limit.name in _STRICTER:
                values[limit.name] = _STRICTER[limit.name](values[limit.name], limit.value)
            reason = f'The rules give two values for "{label}"; {values[limit.name]} is kept.'
            check.report(rules.asset.file_name, reason, phrase)
    for rule in answer.rules:
        if check.one(rule.phrase, rules, f'The phrase for the rule "{rule.name.replace("_", " ")}"'):
            field, value = _RULES[rule.name]
            values[field] = value
    checklist = [
        ChecklistItem(text=_without_box(text), checked_by_app=app_checks(item.app_check, text, _line_of(text, rules)))
        for item in answer.checklist
        if (text := check.one(item.text, rules, "A checklist item"))
    ]
    checklist += _left_out(checklist, rules, flagged or set())
    unchecked = [
        item.text
        for item in answer.format_rules
        if not app_checks(item.app_check, item.text, _line_of(item.text, rules))
    ]
    checked = check.copied(unchecked, rules, "A rule")
    checklist += [ChecklistItem(text=_without_box(text), checked_by_app=False) for text in checked]
    checklist += [  # a limit code could not read is never silent: the owner checks it by hand
        ChecklistItem(text=f"No {label} was read from the rules: check it by hand", checked_by_app=False)
        for name, label in _LIMIT_LABELS.items()
        if name not in values
    ]
    return FormatRules(
        **values,
        required_parts=check.copied(answer.required_parts, rules, "A required part"),
        greeting=check.one(answer.greeting, rules, "The greeting"),
        sign_off=check.one(answer.sign_off, rules, "The sign-off"),
        checklist=_once(checklist),
        audience_rules=check.copied(answer.audience_rules, rules, "A contact-policy rule"),
    )


def states(value: int, phrase: str) -> bool:
    """Whether the phrase writes the number: in digits ("45 characters"), in words ("one emoji"), or as a limit of
    0 with a word such as "no" ("No emoji"), but only when the phrase writes no other number: "No more than 2 emoji"
    and "Never exceed 45 characters" do not state 0."""
    words = re.findall(r"\w+", re.sub(r"(?<=\d),(?=\d{3})", "", comparable(phrase)))
    in_words = _NUMBER_WORDS[value] if 0 <= value < len(_NUMBER_WORDS) else ""
    if str(value) in words or in_words in words:
        return True
    other_numbers = [word for word in words if word.isdigit() or word in _NUMBER_WORDS]
    return value == 0 and not _NONE_WORDS.isdisjoint(words) and not other_numbers


def app_checks(label: str, text: str, line: str = "") -> bool:
    """Whether the app checks the item: the model's label is one of the app's checks, and each piece of the item
    names one check of that label. A piece is a part of the item between punctuation, read together with what the
    item, or the line of the rules that holds it, is about ("Subject line: under 50 characters. Never all caps"
    gives "subject line under 50 characters" and "subject line never all caps"; "Under 50 characters." on that line
    gives the first). A list of words to avoid is one piece. "Every link opens the right page" names no link check
    the app runs, so it is manual whatever its label."""
    patterns = _APP_CHECKS.get(label)
    if not patterns:
        return False
    pieces = _pieces(text, line, whole=label == "words")
    return all(any(re.search(pattern, piece) for pattern in patterns) for piece in pieces)


def _pieces(text: str, line: str, *, whole: bool = False) -> list[str]:
    """The item's pieces in comparable form, each with what its line and the item are about in front; quoted texts
    left out."""
    form = _QUOTED.sub(" ", comparable(_without_box(text)))
    if whole:
        return [form]
    lead, rest = (match.group(1), match.group(2)) if (match := _LEAD.match(form)) else ("", form)
    lead = f"{_lead(line)} {lead}".strip()
    pieces = [piece.strip() for piece in _PIECE_END.split(rest) if piece.strip()]
    return [f"{lead} {piece}".strip() for piece in pieces] or [lead]


def _lead(line: str) -> str:
    """What a line of the rules is about, when it says so before a colon or a bar ("Subject line | ..."), or ""."""
    match = _LEAD.match(_QUOTED.sub(" ", comparable(_without_box(line))))
    return match.group(1) if match else ""


def _line_of(text: str, rules: Document) -> str:
    """The first line of the rules that holds the text word for word, or ""."""
    return next((line for line in rules.lines if is_verbatim(unquote(text), line)), "")


def _left_out(checklist: list[ChecklistItem], rules: Document, flagged: set[tuple[str, str]]) -> list[ChecklistItem]:
    """The net for checklist items the model left out (D-36): every checklist line of the rules, by its form (a
    checkbox in front, or a line under a heading that names a checklist, other than the document's title, which
    names the whole document), that no item gives as written, is added as manual, quoted as written. A flagged line
    is never added: it is shown among the removed instructions."""
    given = {_same(item.text) for item in checklist}
    title = comparable(rules.asset.title)
    under = {
        section.id
        for section in rules.asset.sections
        if _CHECKLIST.search(comparable(section.heading)) and comparable(section.heading) != title
    }
    return [
        ChecklistItem(text=_without_box(line), checked_by_app=False)
        for section in rules.asset.sections
        for line in section.lines
        if (section.id in under or _BOX.match(normalise(line)))
        and (section.id, line) not in flagged
        and _same(_without_box(line)) not in given
    ]


def _same(text: str) -> str:
    """The form in which two checklist texts are the same item: compared as app.text compares them, without a final
    full stop."""
    return comparable(text).removesuffix(".").strip()


def _without_box(text: str) -> str:
    """The item without the checkbox written before it ("[ ] Footer is present" becomes "Footer is present"); what
    is left is still word for word in the rules."""
    return _BOX.sub("", text).strip() or text


def _once(items: list[ChecklistItem]) -> list[ChecklistItem]:
    """Each checklist text once: a rule listed twice keeps its first entry."""
    texts = unique([item.text for item in items])
    return [next(item for item in items if item.text == text) for text in texts]
