"""Step 2 · Compile the knowledge: the claims register, verified against the brief (FR-02).

The model proposes; code keeps only what the brief holds word for word, puts it in the brief's order, gives the ids
and applies the safety net on limiting elements (D-33).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..contracts import (
    AssetRole,
    BannedWord,
    ClaimsRegister,
    ForbiddenKind,
    ForbiddenRule,
    IgnoredKind,
    KeyMessage,
    ProofPoint,
)
from ..text import comparable, is_verbatim, normalise
from .answer import BriefAnswer, ProofPointAnswer
from .verify import Document, Verifier, unique, unquote

_QUOTED = re.compile(r"[\"“]([^\"“”]+)[\"”]")  # a text in double quotation marks
# Numbers as English writes them, in digits or in words, as the safety net looks for them in a qualifier.
_NUMBER = re.compile(
    r"\d+(?:[.,]\d+)*|\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen"
    r"|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred"
    r"|thousand|million)\b"
)


def compile_claims(
    answer: BriefAnswer, rules_avoid_words: list[str], brief: Document, rules: Document, version: str, check: Verifier
) -> ClaimsRegister:
    """The register from the model's answer: every item word for word in its document, or left out and reported.
    `version` is the brief's own, already verified with its other facts (sources.py)."""
    rules_kept = [(rule.kind, check.one(rule.text, brief, "A claim rule")) for rule in answer.forbidden]
    forbidden = sorted([(kind, text) for kind, text in rules_kept if text], key=lambda rule: brief.position(rule[1]))
    messages = sorted(check.copied(answer.key_messages, brief, "A key message"), key=brief.position)
    brief_words = _with_quoted(check.copied(answer.avoid_words, brief, "A word to avoid"))
    rules_words = _with_quoted(check.copied(rules_avoid_words, rules, "A word to avoid"))
    return ClaimsRegister(
        brief_version=version,
        audience_segment=check.one(answer.audience_segment, brief, "The audience segment"),
        proof_points=_proof_points(answer.proof_points, brief, check),
        forbidden=[ForbiddenRule(id=f"F{n}", kind=ForbiddenKind(k), text=t) for n, (k, t) in enumerate(forbidden, 1)],
        competitors=[
            n for n in check.copied(answer.competitors, brief, "A competitor name") if _is_name(n, brief, check)
        ],
        key_messages=[KeyMessage(id=f"KM{n}", text=text) for n, text in enumerate(messages, 1)],
        use_words=check.copied(answer.use_words, brief, "A word to use"),
        banned_words=[BannedWord(word=word, source=AssetRole.BRIEF) for word in brief_words]
        + [BannedWord(word=word, source=AssetRole.RULES) for word in rules_words],
    )


def _with_quoted(words: list[str]) -> list[str]:
    """The banned words, plus every word quoted inside one of them: when the model returns a whole phrase such as
    'terms like "x" and "y"', x and y are still banned. A model mistake can only add bans, never lose one."""
    return unique([*words, *(quoted.strip() for word in words for quoted in _QUOTED.findall(word))])


def _is_name(name: str, brief: Document, check: Verifier) -> bool:
    """A competitor name is at least two characters and the brief writes it with a capital letter, so a common word
    the brief happens to hold ("a", "the", "competitors") cannot become a name every draft is red for."""
    written = any(normalise(name) in normalise(line) for line in brief.lines)
    if len(name) >= 2 and written and any(character.isupper() for character in name):
        return True
    reason = "A competitor name must be written in the brief with a capital letter, so it was left out."
    check.report(brief.asset.file_name, reason, name, IgnoredKind.UNDECIDED)
    return False


@dataclass
class _Entry:
    """A verified proof point before it gets its id."""

    wording: str
    qualifier: str
    elements: list[str]
    other_qualifiers: list[str] = field(default_factory=list)

    def merge(self, qualifier: str, elements: list[str]) -> None:
        """A second entry for the same wording: keep everything either entry limits the claim with. The qualifier
        the first lacked is taken; a different second qualifier becomes a limiting element of its own."""
        if not self.qualifier:
            self.qualifier = qualifier
        elif qualifier and comparable(qualifier) != comparable(self.qualifier):
            self.other_qualifiers.append(qualifier)
        self.elements += elements


def _proof_points(items: list[ProofPointAnswer], brief: Document, check: Verifier) -> list[ProofPoint]:
    """Proof points whose wording and qualifier the brief holds, in the brief's order, numbered PP1, PP2... Two
    entries for the same wording are merged, never one dropped, and the duplicate is reported."""
    entries: dict[str, _Entry] = {}
    for item in items:
        wording, qualifier = unquote(item.wording), unquote(item.qualifier)
        if not wording:
            continue
        if not brief.holds(wording):
            reason = "A proof point is not word for word in the brief, so it was left out."
            check.report(brief.asset.file_name, reason, wording)
        elif qualifier and not brief.holds(qualifier):
            reason = "A proof point's qualifier is not word for word in the brief, so the proof point was left out."
            check.report(brief.asset.file_name, reason, f"{wording} {qualifier}")
        elif comparable(wording) in entries:
            entries[comparable(wording)].merge(qualifier, item.limiting_elements)
            reason = (
                "The model gave this proof point twice; both entries are merged, so nothing that limits it is lost."
            )
            check.report(brief.asset.file_name, reason, wording, IgnoredKind.DUPLICATE)
        else:
            entries[comparable(wording)] = _Entry(wording, qualifier, list(item.limiting_elements))
    ordered = sorted(entries.values(), key=lambda entry: brief.position(entry.wording))
    return [_limited(f"PP{n}", entry, check) for n, entry in enumerate(ordered, 1)]


def _limited(pp_id: str, entry: _Entry, check: Verifier) -> ProofPoint:
    """The proof point with the limiting elements its wording or qualifiers hold word for word, plus each other
    qualifier whole, plus the whole qualifier when one of its numbers is in none of them (D-33): a missed element
    makes the check stricter, never looser. A qualifier added whole loses its final period, as a sentence may quote
    it in brackets."""
    texts = [entry.wording, entry.qualifier, *entry.other_qualifiers]
    limiting = []
    for element in unique([unquote(element) for element in entry.elements if element.strip()]):
        if any(is_verbatim(element, text) for text in texts if text):
            limiting.append(element)
        else:
            reason = f"A limiting element of {pp_id} is not word for word in its wording or qualifier: left out."
            check.report(pp_id, reason, element)
    limiting += [_bare(qualifier) for qualifier in entry.other_qualifiers]
    uncovered = _uncovered_numbers(entry.qualifier, limiting)
    if uncovered:
        limiting.append(_bare(entry.qualifier))
        listed = ", ".join(f'"{number}"' for number in uncovered)
        reason = f"Numbers in the qualifier of {pp_id} are in no limiting element, so the whole qualifier is one."
        check.report(pp_id, reason, listed)
    return ProofPoint(id=pp_id, wording=entry.wording, qualifier=entry.qualifier, limiting_elements=unique(limiting))


def _bare(qualifier: str) -> str:
    return qualifier.strip().removesuffix(".")


def _uncovered_numbers(qualifier: str, elements: list[str]) -> list[str]:
    """The numbers of the qualifier that fall inside none of the elements, where they stand in the qualifier."""
    text = comparable(qualifier)
    spans = [match.span() for element in elements for match in re.finditer(re.escape(comparable(element)), text)]
    numbers = _NUMBER.finditer(text)
    return [n.group() for n in numbers if not any(start <= n.start() and n.end() <= end for start, end in spans)]
