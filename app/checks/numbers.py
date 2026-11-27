"""Step 6 · Check the draft: numbers (FR-16, D-18).

Code finds every number in a part, in digits or in English words, and tells the two kinds apart by how English writes
them. A number states a result when it is a percentage ("8%", "eight percent", or a share such as "nine out of ten"
or "two-thirds of"), a multiple ("3x", "three times", "twice", "half the", "double your") or a money amount; any other
number is a count, a duration or a date. Number words start at "two": "one" is too common as a pronoun to count.

Two numbers are the same when their kind and value are equal: "two weeks" matches "2 weeks", "3x" matches "three
times", and "8%" never matches "18%". A number with a unit code does not read ("24h", "10k") only matches the same
text. Then, as in the table of docs/design.md, "Step 6":

- a result must be a proof point, and its sentence must hold every limiting element of that proof point (green, or red
  naming what is missing); a result no proof point holds is an amber claim when a source the sentence cites holds it,
  and red otherwise;
- any other number is green when a cited section of the blog post or the brief, or a cited proof point, holds it; a
  warning when it comes from a cited call or another cited document, or only from a source the sentence does not cite;
  red when none of the week's documents holds it.

A section's text includes its heading, and a proof point holds the numbers of its wording and its qualifier.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

from ..contracts import AssetRole, Check, CheckStatus, ClaimsRegister, ProofPoint, SourceText
from ..text import is_verbatim
from .parts import Part, make_check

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
_SIGNS = re.escape("$" + EURO + POUND)
_NUMBER = re.compile(
    rf"""
    (?P<currency>[{_SIGNS}]\s?(?=\d)|\b(?:EUR|USD|GBP)\s(?=\d))?
    (?:
        (?<![\w.,])(?P<digits>\d+(?:,\d{{3}})*(?:\.\d+)?)(?P<scale>\s(?:{_SCALE}))?(?P<unit>[^\W\d_]+)?
      | \b(?P<words>{_WORDS})\b
    )
    (?P<plus>\+)?
    (?P<after>
        \s?%
      | \s(?:percent|per\scent|percentage\spoints?)\b
      | \s(?:x|{TIMES_SIGN})(?!\w) | {TIMES_SIGN}
      | \stimes\b
      | -?fold\b
      | \s(?:euros?|dollars?|pounds?|EUR|USD|GBP)\b
    )?
    """,
    re.IGNORECASE | re.VERBOSE,
)
_COUNT = rf"(?:\d{{1,3}}|{_either(TENS)}|{_either(SMALL)})"
_SHARE = re.compile(
    rf"\b(?P<part>{_COUNT})\s(?:in|out\sof)\s(?P<whole>{_COUNT})\b"
    rf"|\b(?P<count>{_COUNT}|a)[\s-](?P<fraction>{_either(FRACTIONS)})s?(?=\s+of\b)",
    re.IGNORECASE,
)
_MULTIPLE = re.compile(r"\b(twice|half|doubled|tripled|double|triple)\b", re.IGNORECASE)
_FREQUENCY = re.compile(r"\s+(?:a|an|per|each|every)\b", re.IGNORECASE)  # "three times a week" is a count
_DETERMINER = re.compile(r"\s+(?:your|their|our|the|its|his|her|my|as|of)\b", re.IGNORECASE)
_PERIOD_BEFORE = re.compile(r"\b(?:first|second|last|other)\s+$", re.IGNORECASE)  # "the first half of the year"
_SKIPPED = re.compile(r"https?://\S+|www\.\S+|\{\{.*?\}\}")  # links and merge fields are not numbers of the text


@dataclass(frozen=True)
class Number:
    """A number as written in a text, with what code compares it by."""

    span: str
    kind: str  # "percent", "share", "multiple", "money" or "other"
    value: str  # comparable: "8", "0.5", "1150", "9/10"; the text itself when code does not read its unit ("24h")
    currency: str = ""
    start: int = 0
    end: int = 0

    @property
    def states_result(self) -> bool:
        return self.kind != "other"

    @property
    def key(self) -> tuple[str, str, str]:
        return self.kind, self.value, self.currency


def find_numbers(text: str) -> list[Number]:
    """Every number in the text, in reading order."""
    blanked = _SKIPPED.sub(lambda match: " " * len(match.group(0)), text)
    found = [n for m in _NUMBER.finditer(blanked) if (n := _read_number(m, blanked))]
    found += [n for m in _MULTIPLE.finditer(blanked) if (n := _read_multiple(m, blanked))]
    shares = [n for m in _SHARE.finditer(blanked) if (n := _read_share(m))]
    found = [n for n in found if not any(share.start <= n.start < share.end for share in shares)]  # "nine" of a share
    return sorted([*found, *shares], key=lambda number: number.start)


def _read_number(match: re.Match[str], text: str) -> Number | None:
    digits, words, unit = match["digits"], match["words"], (match["unit"] or "").lower()
    after = (match["after"] or "").strip().lower()
    if words and words.lower() == "one" and not after:
        return None
    value = _plain(Decimal(digits.replace(",", "")) * _scale(match["scale"])) if digits else _word_value(words)
    kind, currency = "other", ""
    sign = (match["currency"] or "").strip().lower()
    if sign or after in CURRENCIES:
        kind, currency = "money", CURRENCIES[sign or after]
    elif after.startswith(("%", "per")):
        kind = "percent"
    elif unit == "x" or after in ("x", TIMES_SIGN) or after.endswith("fold"):
        kind = "multiple"
    elif after == "times":
        kind = "other" if _FREQUENCY.match(text, match.end()) else "multiple"
    if unit and unit != "x" and unit not in ORDINAL_SUFFIXES:
        value = (digits + unit).lower()  # a unit code does not read: compared as written
    return Number(match.group(0).strip(), kind, value, currency, match.start(), match.end())


def _read_multiple(match: re.Match[str], text: str) -> Number | None:
    """The words "twice" and "half" state a result unless they say how often or how long ("twice a week", "half an
    hour", "the first half of"); "double" and "triple" only as verbs ("double your bookings"), not as nouns ("a
    double room")."""
    word, end = match.group(0).lower(), match.end()
    if word in ("double", "triple") and not _DETERMINER.match(text, end):
        return None
    value = {"twice": "2", "half": "0.5", "doubled": "2", "double": "2", "tripled": "3", "triple": "3"}[word]
    how_often = word == "twice" and _FREQUENCY.match(text, end)
    how_long = word == "half" and (not _DETERMINER.match(text, end) or _PERIOD_BEFORE.search(text[: match.start()]))
    kind = "other" if how_often or how_long else "multiple"
    return Number(match.group(0), kind, value, "", match.start(), end)


def _read_share(match: re.Match[str]) -> Number | None:
    """A share is a percentage in words: "1 in 3", "nine out of ten", "a third of", "two-thirds of"."""
    if match["fraction"]:
        part, whole = match["count"], str(FRACTIONS[match["fraction"].lower()])
    else:
        part, whole = match["part"], match["whole"]
    numerator = 1 if part.lower() == "a" else int(part if part.isdigit() else _word_value(part))
    denominator = int(whole if whole.isdigit() else _word_value(whole))
    if denominator == 0:
        return None
    share = Fraction(numerator, denominator)
    return Number(match.group(0), "share", f"{share.numerator}/{share.denominator}", "", match.start(), match.end())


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
    """A decimal without exponent or trailing zeros: 1150, 8, 0.5."""
    return format(value.normalize(), "f")


# ---------------------------------------------------------------- the week's sources, by the numbers they hold


@dataclass
class Sources:
    """The week's citable texts, and the numbers each holds. A proof point holds the numbers of its wording and its
    qualifier, also when no source text was built for it."""

    texts: dict[str, SourceText]
    proof_points: dict[str, ProofPoint]
    numbers: dict[str, set[tuple[str, str, str]]]

    def label(self, source_id: str) -> str:
        """How a reason names a source, in plain words: a section by its document and its first line (its heading)."""
        text = self.texts.get(source_id)
        if source_id in self.proof_points or (text is not None and text.kind == "proof_point"):
            return f"proof point {source_id}"
        if text is None:
            return source_id
        if text.kind == "call":
            return f"call {source_id}"
        document = ROLE_NAMES.get(text.role, "a document")
        lines = text.text.strip().splitlines()
        return f'{document} ("{lines[0][:60]}")' if lines else document

    def holding(self, number: Number, ids: Iterable[str]) -> list[str]:
        """The ids, among the given ones, of the sources that hold the number."""
        return [source_id for source_id in ids if number.key in self.numbers.get(source_id, ())]

    def is_document(self, source_id: str) -> bool:
        """Whether a source can stand behind a number on its own: a section of the blog post or the brief, or a proof
        point."""
        text = self.texts.get(source_id)
        if source_id in self.proof_points or (text is not None and text.kind == "proof_point"):
            return True
        return text is not None and text.kind == "section" and text.role in DOCUMENTS

    def is_call(self, source_id: str) -> bool:
        text = self.texts.get(source_id)
        return text is not None and text.kind == "call"


def index_sources(source_texts: list[SourceText], register: ClaimsRegister) -> Sources:
    numbers = {text.id: {n.key for n in find_numbers(text.text)} for text in source_texts}
    for proof_point in register.proof_points:
        found = find_numbers(f"{proof_point.wording} {proof_point.qualifier}")
        numbers.setdefault(proof_point.id, set()).update(n.key for n in found)
    return Sources(
        texts={text.id: text for text in source_texts},
        proof_points={proof_point.id: proof_point for proof_point in register.proof_points},
        numbers=numbers,
    )


# ---------------------------------------------------------------- the checks


def check_numbers(part: Part, sources: Sources, owner: str) -> list[Check]:
    """One check per number of the part. `owner` is the brief's owner, who approves an amber claim."""
    checks = []
    for number in find_numbers(part.text):
        check = _result(part, number, sources, owner) if number.states_result else _other(part, number, sources)
        checks.append(check)
    return checks


def _missing(proof_point: ProofPoint, text: str) -> list[str]:
    return [element for element in proof_point.limiting_elements if not is_verbatim(element, text)]


def _result(part: Part, number: Number, sources: Sources, owner: str) -> Check:
    span = number.span
    matches = [pp for pp in sources.proof_points.values() if number.key in sources.numbers[pp.id]]
    if matches:
        proof_point = min(matches, key=lambda pp: (pp.id not in part.cited, len(_missing(pp, part.text))))
        missing = _missing(proof_point, part.text)
        if not missing:
            reason = f'"{span}" matches proof point {proof_point.id} with all its limiting elements.'
            return make_check(part, "FR-16", "result", GREEN, span, reason)
        listed = ", ".join(f'"{element}"' for element in missing)
        reason = f'"{span}" is proof point {proof_point.id}, but the sentence leaves out {listed}.'
        return make_check(part, "FR-16", "result", RED, span, reason, "Add what is missing, or remove the number.")
    cited = sources.holding(number, part.cited)
    if cited:
        reason = f'"{span}" states a result that {sources.label(cited[0])} holds but no proof point approves.'
        next_step = f"Ask {owner or 'the owner of the brief'} to approve this sentence, or remove the number."
        return make_check(part, "FR-16", "result", AMBER, span, reason, next_step, approver=owner)
    reason = f'"{span}" states a result that no proof point approves and no source of this sentence holds.'
    elsewhere = sources.holding(number, [i for i in sources.numbers if i not in part.cited])
    if elsewhere:
        reason += f" It appears in {sources.label(elsewhere[0])}, which this sentence does not cite."
    next_step = "Remove the number, or use an approved proof point with all its limiting elements."
    return make_check(part, "FR-16", "result", RED, span, reason, next_step)


def _other(part: Part, number: Number, sources: Sources) -> Check:
    span = number.span
    cited = sources.holding(number, part.cited)
    documents = [source_id for source_id in cited if sources.is_document(source_id)]
    if documents:
        reason = f'"{span}" is in {sources.label(documents[0])}, which this sentence cites.'
        return make_check(part, "FR-16", "number", GREEN, span, reason)
    if cited:
        source = sources.label(cited[0])
        if sources.is_call(cited[0]):
            reason = f'"{span}" is a number from a call ({source}): check it.'
        else:
            reason = f'"{span}" comes from {source}, which is not the blog post or the brief: check it.'
        next_step = "Check the number, or cite the blog post or the brief that states it."
        return make_check(part, "FR-16", "number", WARNING, span, reason, next_step)
    elsewhere = sources.holding(number, [i for i in sources.numbers if i not in part.cited])
    if elsewhere:
        reason = f'"{span}" appears in {sources.label(elsewhere[0])}, which this sentence does not cite.'
        return make_check(part, "FR-16", "number", WARNING, span, reason, "Cite its source.")
    reason = f'None of this week\'s documents holds "{span}".'
    return make_check(part, "FR-16", "number", RED, span, reason, "Remove the number, or correct it from a source.")
