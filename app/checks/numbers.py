"""Step 6 · Check the draft: numbers (FR-16, D-18).

Code finds every number in a part, in digits or in English words, and tells the two kinds apart by how English writes
them. A number states a result when it is a percentage ("7%", "seven percent", "7-percent", "7 pct", or a share such
as "nine out of ten", "1/3" or "two-thirds of"), a multiple ("3x", "x3", "three times", "twice", "in half", "double
your"), a money amount (any currency sign or three capital letters before or after it: "$40", "40 $", "CHF 40",
"40SEK", "40 euros") or a comparison: a comparative right after it or after one word ("five more nights", "two hours
less a week"). Any other number is a count, a duration or a date. Number words start at "two": "one" is too common as
a pronoun to count. A number written in a form code does not read ("7,5", "27/11/2026") is treated like a result: it
is never green without a proof point. And whatever its form, a number of a proof point's wording followed by the same
word as there is checked as a result ("4 weeks" against "four weeks"; not "4 tips"). Numbers are read on the text as
app.text reads it: invisible characters dropped and full-width signs folded.

Two numbers are the same when their kind and value are equal: "two weeks" matches "2 weeks", "3x" matches "three
times", and "7%" never matches "17%". A number with a unit code does not read ("24h", "10k") only matches the same
text, and the form of a number does not matter ("12 more nights" is the "twelve more nights" of a proof point). Then,
as in the table of docs/design.md, "Step 6":

- a result number is checked against the numbers of each proof point's approved wording (not its qualifier). It is
  green only when it lies inside that wording, kept verbatim, and the sentence holds every limiting element; red,
  naming what is missing, when a limiting element is missing with its numbers, or has none; amber for the brief's
  owner when the wording was changed, or when an element's words are missing but every number in it is in the
  sentence: other words may keep the same limit, or may not, and that is a judgement code cannot make (D-50). Only
  the register's limiting elements and the numbers in them are compared. Another number of the same kind and value
  elsewhere in that sentence is not covered by the proof point.
  A result no proof point covers is an amber claim when a source the sentence cites holds it, and red otherwise;
- any other number is green when a cited section of the blog post or the brief, or a cited proof point, holds it; a
  warning when it comes from a cited call or another cited document, or only from a source the sentence does not cite;
  red when none of the week's documents holds it.

A section's text includes its heading, and a proof point's source text holds its wording and its qualifier.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from fractions import Fraction

from ..contracts import AssetRole, Check, CheckStatus, ClaimsRegister, ProofPoint, SourceText
from ..text import comparable, is_verbatim
from .parts import Part, claim_name, make_check, occurrences, traced, visible

GREEN, WARNING, AMBER, RED = CheckStatus.GREEN, CheckStatus.WARNING, CheckStatus.AMBER, CheckStatus.RED

EURO, POUND, TIMES_SIGN = chr(0x20AC), chr(0x00A3), chr(0x00D7)
SMALL = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19,
}  # fmt: skip
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
SCALES = {"hundred": 100, "thousand": 1_000, "million": 1_000_000, "billion": 1_000_000_000}
CURRENCIES = {
    "$": "USD", EURO: "EUR", POUND: "GBP", "usd": "USD", "eur": "EUR", "gbp": "GBP",
    "dollar": "USD", "dollars": "USD", "euro": "EUR", "euros": "EUR", "pound": "GBP", "pounds": "GBP",
}  # fmt: skip
FRACTIONS = {"third": 3, "quarter": 4, "fifth": 5, "tenth": 10}
ORDINAL_SUFFIXES = {"st", "nd", "rd", "th"}
ROLE_NAMES = {
    AssetRole.BRIEF: "the brief",
    AssetRole.BLOG_POST: "the blog post",
    AssetRole.RULES: "the rules",
    AssetRole.PREVIOUS_EMAIL: "the previous email",
}
DOCUMENTS = {AssetRole.BRIEF, AssetRole.BLOG_POST}  # the sections that can source a number on their own


def _either(words: Iterable[str]) -> str:
    """A regex alternation that tries longer words first, so "sixteen" is not read as "six"."""
    return "|".join(sorted(map(re.escape, words), key=len, reverse=True))


_UNIT = _either(word for word, value in SMALL.items() if value < 10)
_SCALE = _either(SCALES)
_WORDS = rf"(?:(?:{_either(TENS)})(?:[\s-](?:{_UNIT}))?|{_either(SMALL)})(?:\s(?:{_SCALE})s?)?|(?:{_SCALE})s?"
# Every currency sign Unicode knows (category Sc: the dollar, the euro, the yen, the rupee...), all of them in its first
# two planes. Built once, when the module loads.
_SIGNS = re.escape("".join(chr(code) for code in range(0x20000) if unicodedata.category(chr(code)) == "Sc"))
_CODE = r"(?-i:[A-Z]{3})"  # a currency code is any three capital letters: "CHF", "SEK"; a false "ABC 120" is safe
_NUMBER = re.compile(
    rf"""
    (?P<currency>[{_SIGNS}]\s?(?=\d)|\b(?:{_CODE}|eur|usd|gbp)\s?(?=\d))?
    (?:
        (?(currency)|(?<![\w.,/]))(?P<digits>\d+(?:,\d{{3}})*(?:\.\d+)?)   # "EUR500" too
        (?P<odd>(?:/\d+)+|,\d{{1,2}}(?!\d))?            # "1/3", "27/11/2026" or a decimal comma, "7,5"
        (?P<scale>\s(?:{_SCALE}))?(?P<unit>[^\W\d_]+)?
      | \b(?P<words>{_WORDS})(?:\b|(?=fold\b))            # "threefold" too
    )
    (?P<plus>\+)?
    (?P<after>
        \s?%
      | [\s-](?:percent|per\scent|percentage\spoints?|pct)\b
      | \s?[{_SIGNS}]
      | \s{_CODE}\b
      | \s(?:x|{TIMES_SIGN})(?!\w) | {TIMES_SIGN}
      | \stimes\b
      | [\s-]?fold\b
      | \s(?:euros?|dollars?|pounds?|eur|usd|gbp)\b
    )?
    """,
    re.IGNORECASE | re.VERBOSE,
)
_X_FIRST = re.compile(rf"(?<!\w)[x{TIMES_SIGN}](?P<digits>\d+(?:\.\d+)?)(?!\w)", re.IGNORECASE)  # "x3"
_COUNT = rf"(?:\d{{1,3}}|{_either(TENS)}|{_either(SMALL)})"
_SHARE = re.compile(
    rf"\b(?P<part>{_COUNT})\s(?:in|out\sof)\s(?P<whole>{_COUNT})\b"
    rf"|\b(?P<count>{_COUNT}|a)[\s-](?P<fraction>{_either(FRACTIONS)})s?(?=\s+of\b)",
    re.IGNORECASE,
)
_MULTIPLE = re.compile(r"\b(twice|half|doubled|tripled|doubles|triples|double|triple)\b", re.IGNORECASE)
_NOUN_BEFORE = re.compile(
    rf"\b(?:a|an|the|your|their|our|its|his|her|my|\d+|{_either(SMALL)}|{_either(TENS)})\s+$", re.IGNORECASE
)
_VERB_AFTER = re.compile(
    r"\s+(?:your|their|our|the|its|his|her|my|as|in|over|within|by|again)\b|\s*(?:[.!?;:,)]|$)", re.IGNORECASE
)
_FREQUENCY = re.compile(r"\s+(?:a|an|per|each|every)\b", re.IGNORECASE)  # "three times a week" is a count
# A comparative right after the number, or after one word that is not a link word: "five more nights", "two hours
# less a week"; not "two or more nights", and not "more than 40 items", where the comparative comes first.
_COMPARATIVE = re.compile(
    r"(?:\s+(?!(?:or|and|to|of|than|the|a|an)\b)[^\W\d_]+)?\s+(?:more|less|fewer|extra|faster|higher|lower)\b",
    re.IGNORECASE,
)
_DURATION = re.compile(r"\s+(?:a|an)\s+(?:minute|hour|day|night|week|month|season|year|dozen)s?\b", re.IGNORECASE)
_PERIOD_BEFORE = re.compile(r"\b(?:first|second|last)\s+$", re.IGNORECASE)  # "the first half of the year"
_NEXT_WORD = re.compile(r"[\s-]*([^\W\d_]+)")
_DETERMINER = re.compile(r"\s+(?:your|their|our|the|its|his|her|my|as|of)\b", re.IGNORECASE)
_SKIPPED = re.compile(r"https?://\S+|www\.\S+|\{\{.*?\}\}")  # links and merge fields are not numbers of the text


@dataclass(frozen=True)
class Number:
    """A number as written in a text, with what code compares it by."""

    span: str
    kind: str  # "percent", "share", "multiple", "money", "comparative", "unread" or "other"
    value: str  # comparable: "7", "0.5", "2400", "9/10"; the text itself when code does not read it ("24h", "7,5")
    currency: str = ""
    start: int = 0
    end: int = 0

    @property
    def states_result(self) -> bool:
        """Results, and numbers code cannot read, need a proof point to be green."""
        return self.kind != "other"

    @property
    def key(self) -> tuple[str, str, str]:
        return self.kind, self.value, self.currency


def find_numbers(text: str) -> list[Number]:
    """Every number in the text, in reading order. A share or an "x3" wins over the plain numbers inside it. The
    numbers are read on the visible text, so an invisible character cannot hide one ("8<zero-width space>%"); spans
    and positions are those of the text as written."""
    shown, kept = visible(text)
    blanked = _SKIPPED.sub(lambda match: " " * len(match.group(0)), shown)
    found = [n for m in _NUMBER.finditer(blanked) if (n := _read_number(m, blanked))]
    found += [n for m in _MULTIPLE.finditer(blanked) if (n := _read_multiple(m, blanked))]
    wide = [_read_share(m) for m in _SHARE.finditer(blanked)]
    wide += [Number(m.group(0), "multiple", m["digits"], "", m.start(), m.end()) for m in _X_FIRST.finditer(blanked)]
    found = [n for n in found if not any(w.start <= n.start < w.end for w in wide)]
    found = sorted([*found, *wide], key=lambda number: number.start)
    if shown == text:
        return found
    written = []
    for number in found:
        span, start, end = traced(text, kept, number.start, number.end)
        written.append(replace(number, span=span, start=start, end=end))
    return written


def _read_number(match: re.Match[str], text: str) -> Number | None:
    digits, odd, words = match["digits"], match["odd"] or "", match["words"]
    unit, after = match["unit"] or "", (match["after"] or "").strip()
    if words and words.lower() == "one" and not after:
        return None
    if digits:
        value = (digits + odd).lower() if odd else _plain(Decimal(digits.replace(",", "")) * _scale(match["scale"]))
    else:
        value = _word_value(words)
    unit_currency = _currency(unit)  # "5SEK"
    currency = _currency(match["currency"] or "") or _currency(after) or unit_currency  # "$5", "5 SEK", "5SEK"
    unit, after = ("" if unit_currency else unit.lower()), after.lower()
    kind = "other"
    if currency:
        kind = "money"
    elif after.startswith("%") or "per" in after or after.endswith("pct"):  # "-percent", "percentage points", "pct"
        kind = "percent"
    elif unit == "x" or after in ("x", TIMES_SIGN) or after.endswith("fold"):
        kind = "multiple"
    elif after == "times":
        kind = "other" if _FREQUENCY.match(text, match.end()) else "multiple"
    elif odd:
        share = _share(digits + odd)
        kind, value = ("share", share) if share else ("unread", value)
    elif _COMPARATIVE.match(text, match.end()):
        kind = "comparative"
    if unit and unit != "x" and unit not in ORDINAL_SUFFIXES:
        value = (digits + odd + unit).lower()  # a unit code does not read: compared as written
    return Number(match.group(0).strip(), kind, value, currency, match.start(), match.end())


def _currency(token: str) -> str:
    """The currency a sign, a code or a word names: the euro sign and "euros" are "EUR"; any other sign or code, such
    as the yen sign or "CHF", stays as written; "" when the token names none."""
    token = token.strip()
    if token.lower() in CURRENCIES:
        return CURRENCIES[token.lower()]
    if (len(token) == 1 and unicodedata.category(token) == "Sc") or re.fullmatch("[A-Z]{3}", token):
        return token
    return ""


def _read_multiple(match: re.Match[str], text: str) -> Number | None:
    """The words "twice" and "half" state a result unless they say how often or how long ("twice a week", "half an
    hour", "the first half of"). "Double" and "triple" state one as verbs ("double your bookings", "bookings double.",
    "revenue triples"), not as nouns ("a double room", "ten doubles", "double-check")."""
    word, start, end = match.group(0).lower(), match.start(), match.end()
    if word in ("double", "triple", "doubles", "triples"):
        if _NOUN_BEFORE.search(text[:start]):
            return None
        if word in ("double", "triple") and not _VERB_AFTER.match(text, end):
            return None
    value = {"twice": "2", "half": "0.5", "doubled": "2", "doubles": "2", "double": "2"}.get(word, "3")
    how_often = word == "twice" and _FREQUENCY.match(text, end)
    how_long = word == "half" and (_DURATION.match(text, end) or _PERIOD_BEFORE.search(text[:start]))
    return Number(match.group(0), "other" if how_often or how_long else "multiple", value, "", start, end)


def _read_share(match: re.Match[str]) -> Number:
    """A share is a percentage in words: "1 in 3", "nine out of ten", "a third of", "two-thirds of"."""
    if match["fraction"]:
        part, whole = match["count"], str(FRACTIONS[match["fraction"].lower()])
    else:
        part, whole = match["part"], match["whole"]
    numerator = "1" if part.lower() == "a" else part if part.isdigit() else _word_value(part)
    denominator = whole if whole.isdigit() else _word_value(whole)
    share = _share(f"{numerator}/{denominator}")
    kind, value = ("share", share) if share else ("unread", match.group(0).lower())
    return Number(match.group(0), kind, value, "", match.start(), match.end())


def _share(text: str) -> str | None:
    """ "2/6" as "1/3". None when the text is not a smaller whole number over a larger one: "24/7" or the date
    "12/03" is a form code does not read."""
    try:
        share = Fraction(text)
    except (ValueError, ZeroDivisionError):
        return None
    return f"{share.numerator}/{share.denominator}" if share < 1 else None


def _word_value(words: str) -> str:
    value = 0
    for word in re.split(r"[\s-]+", words.lower()):
        if word.rstrip("s") in SCALES:
            value = max(value, 1) * SCALES[word.rstrip("s")]
        else:
            value += SMALL.get(word, 0) + TENS.get(word, 0)
    return str(value)


def _scale(word: str | None) -> int:
    return SCALES[word.strip().lower()] if word else 1


def _plain(value: Decimal) -> str:
    """A decimal without exponent or trailing zeros: 2400, 7, 0.5."""
    return format(value.normalize(), "f")


# ---------------------------------------------------------------- the week's sources, by the numbers they hold


def _is_proof_point(text: SourceText | None) -> bool:
    return text is not None and text.kind == "proof_point"


@dataclass
class Sources:
    """The week's citable texts, and the numbers each holds. Proof points are citable only as source texts of kind
    "proof_point", as FR-13 checks them."""

    texts: dict[str, SourceText]
    numbers: dict[str, set[tuple[str, str, str]]]
    places: dict[str, int] = field(default_factory=dict)  # each proof point's place in the brief, from 1

    def label(self, source_id: str) -> str:
        """How a reason names a source, in plain words: a section by its document and its first line (its heading),
        a proof point by its place in the brief."""
        text = self.texts[source_id]
        if _is_proof_point(text):
            return self.name(source_id)
        if text.kind == "call":
            return f"call {source_id}"
        document = ROLE_NAMES.get(text.role, "a document")
        lines = text.text.strip().splitlines()
        return f'{document} ("{lines[0][:60]}")' if lines else document

    def name(self, proof_point_id: str) -> str:
        """A proof point as a reason names it: "the brief's proof point 1"."""
        place = self.places.get(proof_point_id)
        return claim_name(place) if place else f"the brief's proof point {proof_point_id}"

    def holding(self, number: Number, ids: Iterable[str]) -> list[str]:
        """The ids, among the given ones, of the sources that hold the number."""
        return [source_id for source_id in ids if number.key in self.numbers.get(source_id, ())]

    def stands_behind(self, source_id: str) -> bool:
        """Whether a source can stand behind a number on its own: a section of the blog post or the brief, or a proof
        point."""
        text = self.texts.get(source_id)
        return _is_proof_point(text) or (text is not None and text.kind == "section" and text.role in DOCUMENTS)

    def is_call(self, source_id: str) -> bool:
        text = self.texts.get(source_id)
        return text is not None and text.kind == "call"


def index_sources(source_texts: list[SourceText], proof_points: Sequence[ProofPoint] = ()) -> Sources:
    """The week's citable texts and their numbers; `proof_points`, in the brief's order, give each its place."""
    return Sources(
        texts={text.id: text for text in source_texts},
        numbers={text.id: {n.key for n in find_numbers(text.text)} for text in source_texts},
        places={point.id: place for place, point in enumerate(proof_points, 1)},
    )


# ---------------------------------------------------------------- the checks


@dataclass(frozen=True)
class _Match:
    """A number of the sentence read as a number of a proof point's wording."""

    proof_point: ProofPoint
    phrase: str  # the number and the word after it in the wording, for example "six months"
    kept_at: list[tuple[int, int]]  # where the sentence keeps the approved wording verbatim


def check_numbers(part: Part, sources: Sources, register: ClaimsRegister, owner: str) -> list[Check]:
    """One check per number of the part, each occurrence apart. `owner` is the brief's owner, who approves an amber
    claim.

    A result number matches a proof point whose wording holds a number of the same kind and value. Any other number
    matches one only when the same word follows it in both, whatever its form: "6 months" against "the first six
    months" is a result, "the next 6 weeks" is an ordinary number."""
    wordings = [
        (
            pp,
            [(n, _next_word(pp.wording, n.end)) for n in find_numbers(pp.wording)],
            occurrences(_bare(pp.wording), part.text),
        )
        for pp in register.proof_points
    ]
    checks = []
    for index, number in enumerate(find_numbers(part.text)):
        word, rule = _next_word(part.text, number.end), f"number {index + 1}"  # two "8%" in a sentence: two checks
        matches = [
            _Match(pp, f"{n.span} {after}".strip(), kept_at)
            for pp, numbers, kept_at in wordings
            for n, after in numbers
            if n.key == number.key and (number.states_result or after == word)
        ]
        if matches:
            checks.append(_against_proof_point(part, number, matches, sources, owner, rule))
        elif number.states_result:
            checks.append(_unapproved(part, number, sources, owner, rule))
        else:
            checks.append(_other(part, number, sources, rule))
    return checks


def _next_word(text: str, end: int) -> str:
    """The word right after a number, compared as app.text compares words: "months" in "six months", "" when none
    follows."""
    match = _NEXT_WORD.match(comparable(text[end:]))
    return match.group(1) if match else ""


def _bare(wording: str) -> str:
    """A proof point's wording without its final period, as a sentence may quote it."""
    return wording.strip().removesuffix(".")


def _missing(proof_point: ProofPoint, text: str) -> list[str]:
    return [element for element in proof_point.limiting_elements if not is_verbatim(element, text)]


def _restated(missing: list[str], text: str) -> tuple[list[str], list[Number]]:
    """The missing limiting elements the sentence may keep in other words, because it holds every number of each,
    and those numbers as the sentence writes them (D-50). An element with no number ("average"), or with a number the
    sentence does not hold, is not among them: it is missing."""
    found = find_numbers(text)
    elements: list[str] = []
    numbers: list[Number] = []
    for element in missing:
        own = [next((n for n in found if n.key == number.key), None) for number in find_numbers(element)]
        if own and all(own):
            elements.append(element)
            numbers += [n for n in own if n is not None and n not in numbers]
    return elements, numbers


def _quoted(texts: Iterable[str]) -> str:
    return ", ".join(f'"{text}"' for text in texts)


def _against_proof_point(
    part: Part, number: Number, matches: list[_Match], sources: Sources, owner: str, rule: str
) -> Check:
    """Green only for a number inside the approved wording, kept verbatim, in a sentence that holds every limiting
    element (constitution, principle 9). Another number of the same value elsewhere in that sentence is not covered:
    it is checked like any result."""

    def closeness(match: _Match) -> tuple[bool, int, bool]:
        return match.proof_point.id not in part.cited, len(_missing(match.proof_point, part.text)), not match.kept_at

    match = min(matches, key=closeness)
    proof_point, span, kept_at = match.proof_point, number.span, match.kept_at
    if kept_at and not any(start <= number.start and number.end <= end for start, end in kept_at):
        return _unapproved(part, number, sources, owner, rule, outside=proof_point.id)
    missing = _missing(proof_point, part.text)
    restated, kept_numbers = _restated(missing, part.text)  # maybe kept in other words: a person judges (D-50)
    missing = [element for element in missing if element not in restated]
    wording, approver = f'"{proof_point.wording}"', owner or "the owner of the brief"
    if kept_at:
        claim, rephrase = f'"{span}" is {sources.name(proof_point.id)}', ""
    elif number.states_result:
        claim, rephrase = f'"{span}" matches {sources.name(proof_point.id)}', ""
    else:  # a count or a duration that only reads like the proof point's number
        claim = f'"{span}" reads like the "{match.phrase}" of {sources.name(proof_point.id)}'
        rephrase = "If this is not that result, rephrase it; if it is, "
    name = sources.name(proof_point.id)
    if missing:
        listed = _quoted(missing)
        # the same words for each number of the proof point, so the screen shows them once (D-51)
        reason = (
            f"{claim}, but the sentence leaves out {listed}."
            if rephrase
            else (f"The sentence leaves out {listed}, which {name} needs.")
        )
        if kept_at:
            next_step = "Add what is missing, or remove the number."
        elif rephrase:
            next_step = f"{rephrase}use the proof point's wording, {wording}, and its qualifier."
        else:
            next_step = f"Use the approved wording, {wording}, with what is missing, or remove the number."
        return make_check(part, "FR-16", rule, RED, span, reason, next_step)
    if restated:
        listed = _quoted(restated)
        reason = (  # the same words for each number of the proof point, so the screen shows them once (D-51)
            f"{listed} of {name} may be written in other words: the sentence has "
            f"{_quoted(n.span for n in kept_numbers)}, but not the brief's words."
            + ("" if kept_at else f" Its wording differs from the approved one, {wording}.")
        )
        reason = (f"{claim}. " if rephrase else "") + reason[0].upper() + reason[1:]
        words = f"the brief's words, {listed}" if kept_at else f"the approved wording, {wording}, with {listed}"
        next_step = f"{rephrase or ''}ask {approver} to approve this wording, or use {words}."
        return make_check(part, "FR-16", rule, AMBER, span, reason, next_step[0].upper() + next_step[1:], owner)
    if not kept_at:
        reason = f"{claim}, in other wording: the brief's owner approves the new wording."
        next_step = f"{rephrase or ''}ask {approver} to approve this sentence, or use the approved wording, {wording}."
        return make_check(part, "FR-16", rule, AMBER, span, reason, next_step[0].upper() + next_step[1:], owner)
    reason = f"{claim}, in its approved wording and with all the details that qualify it."
    return make_check(part, "FR-16", rule, GREEN, span, reason)


def _unapproved(part: Part, number: Number, sources: Sources, owner: str, rule: str, outside: str = "") -> Check:
    """A result no proof point covers: an amber claim when a source the sentence cites holds it, red otherwise.
    `outside` names the proof point whose approved wording the sentence keeps elsewhere."""
    span, approver = number.span, owner or "the owner of the brief"
    if number.kind == "unread":
        claim = f'"{span}" is written in a form the app cannot read, so no proof point approves it'
    elif outside:
        claim = f'"{span}" states a result, but not the one in the approved wording of {sources.name(outside)} here'
    else:
        claim = f'"{span}" states a result that no proof point approves'
    cited = sources.holding(number, part.cited)
    if cited:
        reason = f"{claim}; {sources.label(cited[0])} holds it."
        next_step = f"Ask {approver} to approve this sentence, or remove the number."
        return make_check(part, "FR-16", rule, AMBER, span, reason, next_step, approver=owner)
    reason = f"{claim}, and no source this sentence cites holds it."
    elsewhere = sources.holding(number, [i for i in sources.numbers if i not in part.cited])
    if elsewhere:
        reason += f" It appears in {sources.label(elsewhere[0])}, which this sentence does not cite."
    next_step = "Remove the number, or use an approved proof point with all the details that qualify it."
    return make_check(part, "FR-16", rule, RED, span, reason, next_step)


def _other(part: Part, number: Number, sources: Sources, rule: str) -> Check:
    span = number.span
    cited = sources.holding(number, part.cited)
    behind = [source_id for source_id in cited if sources.stands_behind(source_id)]
    if behind:
        reason = f'"{span}" is in {sources.label(behind[0])}, which this sentence cites.'
        return make_check(part, "FR-16", rule, GREEN, span, reason)
    if cited:
        source = sources.label(cited[0])
        if sources.is_call(cited[0]):
            reason = f'"{span}" is a number from a call ({source}): check it.'
        else:
            reason = f'"{span}" comes from {source}, which is not the blog post or the brief: check it.'
        next_step = "Check the number, or cite the blog post or the brief that states it."
        return make_check(part, "FR-16", rule, WARNING, span, reason, next_step)
    elsewhere = sources.holding(number, [i for i in sources.numbers if i not in part.cited])
    if elsewhere:
        reason = f'"{span}" appears in {sources.label(elsewhere[0])}, which this sentence does not cite.'
        return make_check(part, "FR-16", rule, WARNING, span, reason, "Cite its source.")
    reason = f'None of this week\'s documents holds "{span}".'
    return make_check(part, "FR-16", rule, RED, span, reason, "Remove the number, or correct it from a source.")
