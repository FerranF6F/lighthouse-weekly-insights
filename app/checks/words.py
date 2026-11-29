"""Step 6 · Check the draft: words and phrases (FR-17, FR-18, FR-19).

- Always red (FR-17): guarantees and promises of results, statements about future features, and named competitors.
  The phrase patterns describe how English writes a promise or a roadmap statement; the competitor names come from
  the week's calls and from the brief, and match ignoring case. A reason quotes the brief's own rule when the brief
  has one. Patterns cannot catch every paraphrase: the second read (FR-33) can add what they miss.
- Amber (FR-18): a product fact the brief does not mention, named in the sentence; its approver is the brief's owner.
- Red (FR-19): a word from the banned list (the union of the brief's and the rules'), matched as a whole word, also
  with an English ending ("-s", "-es", "-ed", "-ing").

Banned words and product-fact names match with a hyphen and a space counted as the same: "cutting edge" is the
banned "cutting-edge".
"""

from __future__ import annotations

import re

from ..contracts import Check, CheckStatus, ClaimsRegister, ForbiddenKind, ProductFact
from .numbers import find_numbers
from .parts import Part, find_span, make_check, traced, visible

AMBER, RED = CheckStatus.AMBER, CheckStatus.RED
RIGHT_QUOTE = chr(0x2019)  # the typographic apostrophe of "we're" and "you'll"

_MONTHS = "january|february|march|april|may|june|july|august|september|october|november|december"
_SEASONS = "spring|summer|autumn|fall|winter"
_WHEN = (
    rf"(?:Q[1-4]|{_MONTHS}|{_SEASONS}|20\d\d|(?:early|late|mid)[\s-](?:{_MONTHS}|{_SEASONS}|20\d\d)"
    r"|the\s+(?:next|coming)\s+(?:weeks|months|quarter|year|release|version|update))"
)
# A release in the future, written as a time ahead next to something new. Each half alone is ordinary copy ("next
# month's demand", "we add your events every week", "you will be able to see each reason"), so both must be there:
# - something we release ("we launch, release, ship, add, introduce, roll out, unveil", also with "will", "are going
#   to" or "-ing") right after a time ahead ("Next quarter we launch", "This summer we're launching", "Next week we
#   launch"), or with a time ahead that ends its clause ("We ship a booking widget next year.");
# - something the reader "will be able to" do, only right after a time ahead ("Soon you will be able to", "From
#   March, you'll be able to"). Never with the time after it, and never after "this summer" or "next week": "hotels
#   will be able to charge more next month" is the market, which this email writes about;
# - "we will launch, introduce, unveil or roll out" needs no time: these verbs are about something new.
# What is left to a person, red on the safe side: an event rather than a feature ("next week we launch our
# webinars", "this month we add two more checks"), and a market sentence that starts with a time ahead ("Next month,
# you'll be able to fill those gaps").
_APOSTROPHE = f"['{RIGHT_QUOTE}]"
_PERIOD = rf"(?:month|quarter|year|season|{_SEASONS}|{_MONTHS})"
_LATER = (
    rf"(?:(?<!as\s)soon|(?:next|this\s+coming)\s+{_PERIOD}|later\s+this\s+(?:month|quarter|year)"
    r"|in\s+the\s+(?:coming|next)\s+(?:months|quarters|year))"
)
_FROM = rf"from\s+(?:{_SEASONS}|{_MONTHS})"
_THIS = rf"(?:this\s+{_PERIOD}|next\s+week)"
_WE_RELEASE = (
    rf"(?:we(?:\s+will|{_APOSTROPHE}ll|\s+are\s+going\s+to|\s+plan\s+to)?\s+"
    r"(?:launch|release|ship|add|introduce|roll\s+out|unveil)"
    rf"|we(?:\s+are|{_APOSTROPHE}re|\s+will\s+be|{_APOSTROPHE}ll\s+be)\s+"
    r"(?:launching|releasing|shipping|adding|introducing|rolling\s+out|unveiling))"
)
_ABLE = rf"(?:you|guests|hotels|owners|everyone)(?:\s+will|{_APOSTROPHE}ll)\s+be\s+able\s+to"
_WE_WILL_LAUNCH = (
    rf"(?:we(?:\s+will|{_APOSTROPHE}ll|\s+are\s+going\s+to|\s+plan\s+to)\s+(?:launch|introduce|unveil|roll\s+out)"
    rf"|we(?:\s+will|{_APOSTROPHE}ll)\s+be\s+(?:launching|introducing|unveiling|rolling\s+out))"
)
# "Update" and "version" also name the newsletter or a translation ("coming in the weekly update", "in the Spanish
# version of this email"), so they count only after a word that puts them ahead: next, upcoming, new, a season, a
# month or a year. "Release" counts unless it is a press release or its notes. Left on the safe side: "coming in the
# next update" can mean the next issue, and is red.
_RELEASE_NAME = (
    r"(?:(?<!press\s)releases?\b(?!\s+notes?\b)"
    rf"|(?:next|upcoming|new|{_SEASONS}|{_MONTHS}|20\d\d)\s+(?:updates?|versions?)\b(?!\s+of\b))"
)
# A promise without a number needs a result noun: "will boost your bookings" is a promise, while "will raise your
# rates when demand is high" describes the product. RevPAR is the hotel industry's standard revenue measure.
GUARANTEE_PATTERNS = [
    r"\bguarantee[sd]?\b",
    r"\b(?:we|I)\s+promise\b",
    r"\bwill\s+(?:\w+\s+){0,2}(?:increase|boost|grow|double|triple|raise|lift|maximi[sz]e)\s+(?:\w+\s+){0,2}?"
    r"(?:revenue|bookings|occupancy|profits?|income|earnings|sales|revpar)\b",
]
ROADMAP_PATTERNS = [
    r"\broadmap\b",
    rf"\bcoming\s+(?:soon|next\s+(?:month|quarter|year)|later\s+this\s+year|this\s+(?:{_SEASONS}|quarter|year)"
    rf"|in\s+{_WHEN})\b",
    rf"\b(?:launch(?:es|ing)?|releas(?:es|ing)|ship(?:s|ping)?|available)\s+(?:soon|in\s+{_WHEN}|next\s+(?:month|"
    r"quarter|year)|later\s+this\s+year)\b",
    r"\bwill\s+(?:soon\s+)?(?:be\s+)?(?:launched|released|available|shipped|added|introduced|rolled\s+out)\b",
    r"\bwill\s+soon\b",
    r"\b(?:in|by|from|during|until|for)\s+Q[1-4]\b",
    rf"\b(?:we\s+are|we['{RIGHT_QUOTE}]re)\s+(?:working\s+on|building|developing|adding|planning)\b",
    r"\b(?:upcoming|planned|future)\s+(?:features?|releases?|versions?|updates?)\b",
    r"\bin\s+the\s+(?:pipeline|works)\b",
    r"\bnext\s+(?:release|version)\b",
    rf"\b(?:{_LATER}|{_FROM}|{_THIS}),?\s+{_WE_RELEASE}\b",  # "Next quarter we launch", "This summer we're launching"
    rf"\b(?:{_LATER}|{_FROM}),?\s+{_ABLE}\b",  # "Soon you will be able to", "From March, you'll be able to"
    rf"\b{_WE_RELEASE}\b[^.!?,;]*?\b{_LATER}\b(?=\s*(?:[,;.!?]|$))",  # "We ship a booking widget next year."
    rf"\b{_WE_WILL_LAUNCH}\b",  # "We will launch a booking widget."
    # "coming in the spring release", "arriving with our next update": the release, not a season, says it is new
    rf"\b(?:coming|arriv(?:e|es|ing)|land(?:s|ing)?|due)\s+(?:in|with)\s+(?:the|our|an?)\s+(?:[\w-]+\s+){{0,2}}?"
    rf"{_RELEASE_NAME}",
]
# A result number after these words is a promise: "you will get 10% more", "at least 10% more".
_FUTURE = re.compile(rf"(?:\bwill|\b\w+['{RIGHT_QUOTE}]ll|\bgoing\s+to)\b[^.!?]*$", re.IGNORECASE)
_AT_LEAST = re.compile(r"\bat\s+least\s+$", re.IGNORECASE)

RULE_NAMES = {
    ForbiddenKind.GUARANTEE: "A guarantee or a promise of results.",
    ForbiddenKind.ROADMAP: "A statement about a future feature.",
}
NEXT_STEPS = {
    ForbiddenKind.GUARANTEE: "Remove the promise, or state an approved proof point with the details that qualify it.",
    ForbiddenKind.ROADMAP: "Remove it: the email describes only what the product does now.",
    ForbiddenKind.COMPETITOR: "Remove the competitor's name.",
}


def check_always_red(part: Part, register: ClaimsRegister, competitor_names: list[str]) -> list[Check]:
    """At most one check per kind of claim and sentence (the first match), plus one per competitor named. The
    patterns read the visible text, so an invisible character cannot hide a phrase ("guar<soft hyphen>antee")."""
    checks = []
    shown, kept = visible(part.text)
    for kind, found in ((ForbiddenKind.GUARANTEE, _promise(shown)), (ForbiddenKind.ROADMAP, _roadmap(shown))):
        if found:
            span = traced(part.text, kept, *found)[0]
            reason = f"{RULE_NAMES[kind]} {_brief_rule(register, kind)}"
            checks.append(make_check(part, "FR-17", kind.value, RED, span, reason, NEXT_STEPS[kind]))
    competitor = ForbiddenKind.COMPETITOR
    for name in competitor_names:
        span = find_span(name, part.text) if name.strip() else ""
        if span:
            reason = f'Names a competitor, "{span}". {_brief_rule(register, competitor)}'
            checks.append(make_check(part, "FR-17", competitor.value, RED, span, reason, NEXT_STEPS[competitor]))
    return checks


def _first(patterns: list[str], text: str) -> re.Match[str] | None:
    matches = [m for p in patterns if (m := re.search(p, text, re.IGNORECASE))]
    return min(matches, key=lambda match: match.start(), default=None)


def _promise(text: str) -> tuple[int, int] | None:
    """Where the first promise of the sentence is: a guarantee phrase, or a result number after "will" or "at
    least"."""
    places = []
    if match := _first(GUARANTEE_PATTERNS, text):
        places.append((match.start(), match.end()))
    for number in find_numbers(text):
        if not number.states_result:
            continue
        before = text[: number.start]
        if lead := _FUTURE.search(before) or _AT_LEAST.search(before):
            places.append((lead.start(), number.end))
    return min(places, default=None)


def _roadmap(text: str) -> tuple[int, int] | None:
    match = _first(ROADMAP_PATTERNS, text)
    return (match.start(), match.end()) if match else None


def _brief_rule(register: ClaimsRegister, kind: ForbiddenKind) -> str:
    rule = next((rule.text for rule in register.forbidden if rule.kind is kind), "")
    return f'The brief does not allow: "{rule}"' if rule else "This is never allowed in the email."


def check_product_facts(part: Part, facts: list[ProductFact], brief: str, owner: str) -> list[Check]:
    """`brief` names the brief and its version, for example "brief v4"; `owner` is the brief's owner."""
    checks = []
    for fact in facts:
        span = "" if fact.in_brief or not fact.feature.strip() else find_span(fact.feature, part.text, loose=True)
        if not span:
            continue
        reason = f'"{span}" is a product fact that is not in {brief}.'
        next_step = f"Ask {owner or 'the owner of the brief'} to approve this sentence, or remove the product fact."
        checks.append(make_check(part, "FR-18", f"product fact {fact.id}", AMBER, span, reason, next_step, owner))
    return checks


def check_banned_words(part: Part, register: ClaimsRegister) -> list[Check]:
    checks = []
    for banned in register.banned_words:
        span = find_span(banned.word, part.text, loose=True, endings=True) if banned.word.strip() else ""
        if span:
            reason = f'"{span}" is a word not to use (banned by the {banned.source.value.replace("_", " ")}).'
            checks.append(make_check(part, "FR-19", "banned word", RED, span, reason, "Use another word."))
    return checks
