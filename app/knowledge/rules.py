"""Step 2 · Compile the knowledge: the format rules, read from the rules document, never written in code (FR-03).

Each limit and each rule comes with the phrase that states it. Code keeps a limit only when its phrase is word for
word in the rules and writes its number; a rule only when its phrase is word for word in the rules. Whatever fails
stays at "no rule" and is reported. The model labels each checklist item and each other rule with the app check that
covers it; the ones no check covers go to the owner's checklist as manual. So does every numeric limit that was not
read, so that a limit the model left out is never silent.
"""

from __future__ import annotations

import re

from ..contracts import ChecklistItem, FormatRules
from ..text import comparable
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
_RULES = {  # a rule the model may find -> the FormatRules field it sets, and the value it sets
    "subject_no_all_caps": ("subject_allows_all_caps", False),
    "preview_must_not_repeat_subject": ("preview_may_repeat_subject", False),
    "cta_starts_with_verb": ("cta_starts_with_verb", True),
}


def compile_rules(answer: RulesAnswer, rules: Document, check: Verifier) -> FormatRules:
    """The format rules from the model's answer, each one verified against the rules document."""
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
        ChecklistItem(text=_without_box(text), checked_by_app=item.app_check != "none")
        for item in answer.checklist
        if (text := check.one(item.text, rules, "A checklist item"))
    ]
    unchecked = [item.text for item in answer.format_rules if item.app_check == "none"]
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


def _without_box(text: str) -> str:
    """The item without the checkbox written before it ("[ ] Footer is present" becomes "Footer is present"); what
    is left is still word for word in the rules."""
    return _BOX.sub("", text).strip() or text


def _once(items: list[ChecklistItem]) -> list[ChecklistItem]:
    """Each checklist text once: a rule listed twice keeps its first entry."""
    texts = unique([item.text for item in items])
    return [next(item for item in items if item.text == text) for text in texts]
