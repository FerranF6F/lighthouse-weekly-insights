"""Step 2 · Compile the knowledge: the claims register, verified against the brief (FR-02).

The model proposes; code keeps only what the brief holds word for word, puts it in the brief's order, gives the ids
and applies the safety nets on limiting elements (D-33, D-34).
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
from .verify import QUOTES, Document, Verifier, unique, unquote

_QUOTED = re.compile(r"[\"“]([^\"“”]+)[\"”]")  # a text in double quotation marks
_NOTE = re.compile(r"\s*\([^()]*\)\s*$")  # a note in brackets at the end of a word
# A generic source label before a qualifier, such as "Source:"; what follows is still word for word in the brief.
# The list is closed: any other label ("UK hotels only:") may itself be a limit, so it stays for the nets to see.
_LABEL = re.compile(r"^(?:sources?|based on|data|reference|note)\s*:\s*", re.IGNORECASE)
# Numbers as English writes them, in digits or in words, as the safety nets look for them in a qualifier or a line.
_NUMBER = re.compile(
    r"\d+(?:[.,]\d+)*|\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen"
    r"|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred"
    r"|thousand|million)\b",
    re.IGNORECASE,
)
_LETTER = re.compile(r"[^\W\d_]")  # any letter, in any alphabet


def compile_claims(
    answer: BriefAnswer, rules_avoid_words: list[str], brief: Document, rules: Document, version: str, check: Verifier
) -> ClaimsRegister:
    """The register from the model's answer: every item word for word in its document, or left out and reported.
    `version` is the brief's own, already verified with its other facts (sources.py)."""
    rules_kept = [(rule.kind, check.one(rule.text, brief, "A claim rule")) for rule in answer.forbidden]
    forbidden = sorted([(kind, text) for kind, text in rules_kept if text], key=lambda rule: brief.position(rule[1]))
    messages = sorted(check.copied(answer.key_messages, brief, "A key message"), key=brief.position)
    # Quoted words first, then notes: a word quoted inside a bracket note is still banned.
    brief_words = _without_notes(_with_quoted(check.copied(answer.avoid_words, brief, "A word to avoid")))
    rules_words = _without_notes(_with_quoted(check.copied(rules_avoid_words, rules, "A word to avoid")))
    return ClaimsRegister(
        brief_version=version,
        audience_segment=check.one(answer.audience_segment, brief, "The audience segment"),
        proof_points=_proof_points(answer.proof_points, brief, check),
        forbidden=[ForbiddenRule(id=f"F{n}", kind=ForbiddenKind(k), text=t) for n, (k, t) in enumerate(forbidden, 1)],
        competitors=[
            n for n in check.copied(answer.competitors, brief, "A competitor name") if _is_name(n, brief, check)
        ],
        key_messages=[KeyMessage(id=f"KM{n}", text=text) for n, text in enumerate(messages, 1)],
        use_words=_without_notes(check.copied(answer.use_words, brief, "A word to use")),
        banned_words=[BannedWord(word=word, source=AssetRole.BRIEF) for word in brief_words]
        + [BannedWord(word=word, source=AssetRole.RULES) for word in rules_words],
    )


def _without_notes(words: list[str]) -> list[str]:
    """Each word without a note in brackets at its end: "AI-powered (unless Legal agrees)" becomes "AI-powered". Both
    are verbatim, and a shorter banned word matches more sentences, so a note can only make a ban stricter."""
    return unique([_NOTE.sub("", word).strip() or word for word in words])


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
    """A verified proof point before it gets its id.

    Its qualifier has no generic source label in front ("Source:" is removed; any other label stays, as it may be a
    limit), but it may still end with a usage note for the writer
    (a reminder to always include it). Code keeps that note, because removing a sentence could drop a real limit;
    the checks rely on the limiting elements, never on the qualifier's text."""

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
        wording, qualifier = unquote(item.wording), _LABEL.sub("", unquote(item.qualifier))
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
    return [
        _limited(f"PP{n}", entry, [other for other in ordered if other is not entry], brief, check)
        for n, entry in enumerate(ordered, 1)
    ]


def _limited(pp_id: str, entry: _Entry, others: list[_Entry], brief: Document, check: Verifier) -> ProofPoint:
    """The proof point with the limiting elements its wording, its qualifiers or the brief's lines that hold its
    wording hold word for word, plus each other qualifier whole, and then the two safety nets, so that a missed
    element makes the check stricter, never looser:
    - D-33: when a number of the qualifier is in no limiting element, the whole qualifier becomes one;
    - D-34: on every brief line that holds the wording, when a number outside the wording is outside the qualifier and
      every limiting element too, the rest of that line becomes one. It catches a qualifier left out and a wording
      cut short. Only when the proof point's own qualifier is on that line (and D-33 guards its numbers) does the
      rest stop at another proof point's wording or qualifier; otherwise it runs to the line's ends.
    An element covers a number only when it also holds a word: "2025" alone limits nothing.
    Anything added whole loses its final period, as a sentence may quote it in brackets."""
    lines = [normalise(line) for s in brief.asset.sections for line in s.lines if is_verbatim(entry.wording, line)]
    texts = [entry.wording, entry.qualifier, *entry.other_qualifiers, *lines]
    limiting = []
    for element in unique([unquote(element) for element in entry.elements if element.strip()]):
        if any(is_verbatim(element, text) for text in texts if text):
            limiting.append(element)
        else:
            reason = f"A limiting element of {pp_id} is not word for word in its wording, qualifier or line: left out."
            check.report(pp_id, reason, element)
    limiting += [_bare(qualifier) for qualifier in entry.other_qualifiers]
    uncovered = _uncovered_numbers(entry.qualifier, limiting)
    if uncovered:
        limiting.append(_bare(entry.qualifier))
        reason = f"Numbers in the qualifier of {pp_id} are in no limiting element, so the whole qualifier is one."
        check.report(pp_id, reason, _listed(uncovered))
    stops = [text for other in others for text in (other.wording, other.qualifier) if text]
    stops = [text for text in stops if comparable(text) != comparable(entry.qualifier)]
    for line in lines:
        own_qualifier_here = bool(entry.qualifier) and is_verbatim(entry.qualifier, line)
        line_stops = stops if own_qualifier_here else []
        rest, uncovered = _rest_of_line(line, entry.wording, [entry.qualifier, *limiting], line_stops)
        if rest:
            limiting += rest
            reason = f"Numbers on a brief line for {pp_id} are in no limiting element, so the rest of the line is one."
            check.report(pp_id, reason, _listed(uncovered))
    return ProofPoint(id=pp_id, wording=entry.wording, qualifier=entry.qualifier, limiting_elements=unique(limiting))


def _rest_of_line(
    line: str, wording: str, covering: list[str], stops: list[str]
) -> tuple[list[str], list[re.Match[str]]]:
    """The parts of the line before and after the wording, each up to the nearest stop (another proof point's
    wording or qualifier), that hold a number outside the wording and the covering texts, without their quotation
    marks and final period; and those numbers."""
    found = re.search(re.escape(normalise(wording)), line, re.IGNORECASE)
    if not found:
        return [], []
    stop_spans = [m.span() for s in stops for m in re.finditer(re.escape(normalise(s)), line, re.IGNORECASE)]
    start = max([end for begin, end in stop_spans if end <= found.start()], default=0)
    stop = min([begin for begin, end in stop_spans if begin >= found.end()], default=len(line))
    pieces = [(start, found.start()), (found.end(), stop)]
    numbers = _uncovered_numbers(line, [wording, *covering])
    uncovered = [n for n in numbers if any(begin <= n.start() < end for begin, end in pieces)]
    rest = [
        _bare(line[begin:end].strip(QUOTES + " "))
        for begin, end in pieces
        if any(begin <= number.start() < end for number in uncovered)
    ]
    return rest, uncovered


def _bare(text: str) -> str:
    return text.strip().removesuffix(".")


def _listed(numbers: list[re.Match[str]]) -> str:
    return ", ".join(f'"{number.group()}"' for number in numbers)


def _uncovered_numbers(text: str, covering: list[str]) -> list[re.Match[str]]:
    """The numbers of the text that fall inside none of the covering texts, where they stand in the text. A covering
    text counts only when it holds a letter, so a bare number ("2025") covers nothing. Case is ignored and the text
    is normalised as app.text does, so the positions are those of `normalise(text)`."""
    text = normalise(text)
    worded = [c for c in covering if _LETTER.search(c)]
    spans = [m.span() for c in worded for m in re.finditer(re.escape(normalise(c)), text, re.IGNORECASE)]
    numbers = _NUMBER.finditer(text)
    return [n for n in numbers if not any(start <= n.start() and n.end() <= end for start, end in spans)]
