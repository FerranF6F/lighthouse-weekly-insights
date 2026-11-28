"""Step 4 · Voice of customer: what code does with the model's answer (FR-08 to FR-11, FR-32).

The model proposes; code verifies (constitution, principle 9). Every quote, name and flagged line must be found word
for word in a line of the call or section it cites, and every id it cites must be one that code sent; whatever fails
is dropped and reported (principle 4). Lines the model flags as instructions to an AI system are checked first and
then left out of the evidence, so no quote, issue or name can come from them. Code numbers the themes and counts each
one by calls, languages and dates; it decides from the dates whether a "not available" answer was outdated or wrong.
"""

from __future__ import annotations

from collections import Counter

from ..contracts import (
    ActionRequest,
    Call,
    Contradiction,
    IgnoredItem,
    IgnoredKind,
    InstructionFlag,
    Knowledge,
    Quote,
    RepIssue,
    RepIssueKind,
    Section,
    Theme,
    VoiceOfCustomer,
)
from ..text import comparable, is_verbatim
from .request import VoiceAnswer, shown_line

_CALLS, _SECTIONS, _ANY = "one of the calls", "a section of the previous email", "a call or a previous email section"


class _Sources:
    """The calls and sections the model was given, line by line, and what was dropped while checking against them."""

    def __init__(self, calls: list[Call], sections: list[Section]) -> None:
        self.calls = {call.id: call for call in calls}
        self.sections = {section.id for section in sections}
        # Each line as the model read it, to look for the quote, and as it is written, to name the line.
        self.lines: dict[str, list[tuple[str, str]]] = {}
        for call in calls:
            self.lines[call.id] = [(shown_line(line.speaker, line.text), line.text) for line in call.lines]
        for section in sections:
            self.lines[section.id] = [(line, line) for line in [section.heading, *section.lines] if line]
        self.scopes = {_CALLS: set(self.calls), _SECTIONS: self.sections, _ANY: set(self.lines)}
        self.flagged: set[tuple[str, str]] = set()  # (ref, line as written) flagged as an instruction
        self.ignored: list[IgnoredItem] = []

    def line_of(self, ref: str, text: str, what: str, where: str, *, kind: IgnoredKind | None = None) -> str | None:
        """The written line of `ref` that holds `text` word for word, or None after reporting why `what` was
        dropped. `where` says which refs count: the calls, the previous email's sections, or both. A line flagged as
        an instruction holds nothing usable."""
        if ref not in self.scopes[where]:
            self.drop(ref, f"{what} was dropped: it cites {ref!r}, which is not {where}.", text, kind)
            return None
        found = [written for shown, written in self.lines[ref] if is_verbatim(text, shown)]
        usable = [written for written in found if (ref, written) not in self.flagged]
        if not usable:
            why = "a line flagged as an instruction to an AI system" if found else f"no line of {ref}, word for word"
            self.drop(ref, f"{what} was dropped: it comes from {why}.", text, kind)
            return None
        return usable[0]

    def drop(self, ref: str, reason: str, detail: str, kind: IgnoredKind | None = None) -> None:
        self.ignored.append(
            IgnoredItem(kind=kind or IgnoredKind.UNVERIFIED_EXTRACTION, ref=ref, reason=reason, detail=detail)
        )


def verify(answer: VoiceAnswer, calls: list[Call], sections: list[Section], knowledge: Knowledge) -> VoiceOfCustomer:
    """The voice of customer that survives the checks, without signals (signals.py builds them from it)."""
    sources = _Sources(calls, sections)
    flags = _instruction_flags(answer, sources)  # first, so every later check leaves the flagged lines out
    themes = _themes(answer, sources)
    rep_issues = _not_available(answer, sources, knowledge) + _rep_statements(answer, sources, knowledge)

    targets = {item.id for item in [*knowledge.claims.proof_points, *knowledge.claims.key_messages]}
    contradictions = []
    for check in answer.claim_checks:
        for item in check.contradicted_by:
            if sources.line_of(item.ref, item.quote, "A contradiction of the brief", _ANY) is None:
                continue
            if check.target_id not in targets:
                reason = f"A contradiction was dropped: {check.target_id!r} is not a proof point or key message."
                sources.drop(item.ref, reason, item.quote)
                continue
            contradictions.append(
                Contradiction(ref=item.ref, target_id=check.target_id, quote=item.quote, explanation=item.explanation)
            )

    action_requests = [
        ActionRequest(ref=item.ref, quote=item.quote, action=item.action)
        for item in answer.action_requests
        if sources.line_of(item.ref, item.quote, "An action request", _SECTIONS) is not None
    ]

    competitor_names: list[str] = []
    for item in answer.competitors:
        if sources.line_of(item.call_id, item.name, "A competitor name", _CALLS) is None:
            continue
        if comparable(item.name) not in {comparable(name) for name in competitor_names}:
            competitor_names.append(item.name)

    return VoiceOfCustomer(
        themes=themes,
        rep_issues=rep_issues,
        contradictions=contradictions,
        action_requests=action_requests,
        competitor_names=competitor_names,
        instruction_flags=flags,
        ignored=sources.ignored,
    )


def _instruction_flags(answer: VoiceAnswer, sources: _Sources) -> list[InstructionFlag]:
    """FR-08, the model layer: a flagged line counts once it is found in its call or section; the flag names the
    whole line as written, so that the pipeline can remove exactly that line before drafting."""
    flags = []
    for item in answer.instruction_lines:
        line = sources.line_of(item.ref, item.line, "A flagged line", _ANY, kind=IgnoredKind.UNVERIFIED_FLAG)
        if line is not None:
            sources.flagged.add((item.ref, line))
            flags.append(InstructionFlag(ref=item.ref, line=line))
    return flags


def _themes(answer: VoiceAnswer, sources: _Sources) -> list[Theme]:
    """FR-09: the model names the themes and lists the calls of each; code counts every theme by its calls, languages
    and dates, keeps the quotes found in the theme's own calls, puts the largest theme first and numbers them."""
    theme_of: dict[str, int] = {}  # call id -> position of its theme in the answer
    for position, theme in enumerate(answer.themes):
        for call_id in theme.call_ids:
            if call_id not in sources.calls:
                reason = f"A call of a theme was dropped: it cites {call_id!r}, which is not {_CALLS}."
            elif call_id in theme_of:
                reason = "A call listed in a second theme was left out of it: each call counts in one theme."
            else:
                theme_of[call_id] = position
                continue
            sources.drop(call_id, reason, theme.label)
    named = {item.call_id: item.language for item in answer.calls}  # used only when the source gives no language
    language = {
        call_id: sources.calls[call_id].language or comparable(named.get(call_id, "")) or "unknown"
        for call_id in theme_of
    }

    counted = []
    for position, theme in enumerate(answer.themes):
        members = [call for call in sources.calls.values() if theme_of.get(call.id) == position]
        if not members:
            sources.drop(theme.label, "A theme was dropped: none of its calls is one of the calls.", "")
            continue
        quotes = []
        for quote in theme.quotes:
            if sources.line_of(quote.call_id, quote.text, "A theme quote", _CALLS) is None:
                continue
            if theme_of.get(quote.call_id) != position:
                reason = "A theme quote was dropped: its call is not counted in this theme."
                sources.drop(quote.call_id, reason, quote.text)
                continue
            quotes.append(
                Quote(call_id=quote.call_id, text=quote.text, language=language[quote.call_id], english=quote.english)
            )
        dates = sorted(call.date for call in members if call.date)
        counted.append(
            Theme(
                id="",
                label=theme.label,
                call_ids=[call.id for call in members],
                by_language=dict(Counter(language[call.id] for call in members)),
                first_date=dates[0] if dates else None,
                last_date=dates[-1] if dates else None,
                quotes=quotes,
            )
        )
    counted.sort(key=lambda theme: len(theme.call_ids), reverse=True)  # stable: ties keep the model's order
    return [theme.model_copy(update={"id": f"TH{n}"}) for n, theme in enumerate(counted, start=1)]


def _not_available(answer: VoiceAnswer, sources: _Sources, knowledge: Knowledge) -> list[RepIssue]:
    """FR-10: a rep answer saying a feature is not available is outdated when the call came before the feature was
    introduced, and wrong when it came after. Without both dates code cannot tell, so a person checks it."""
    facts = {fact.id: fact for fact in knowledge.product_facts}
    issues = []
    for item in answer.not_available_answers:
        if sources.line_of(item.call_id, item.quote, 'A "not available" answer', _CALLS) is None:
            continue
        fact = facts.get(item.product_fact_id)
        call = sources.calls[item.call_id]
        if fact is None:
            reason = f'A "not available" answer was dropped: {item.product_fact_id!r} is not one of the product facts.'
        elif call.date is None or fact.introduced_on is None:
            missing = "the call has no date" if call.date is None else "the feature's introduction date is unknown"
            reason = (
                f'A "not available" answer about {fact.feature} was set aside for a person: {missing}, so code '
                "cannot tell whether it was outdated or wrong."
            )
        else:
            since = f"{fact.feature} has been available since {fact.introduced or fact.introduced_on}"
            if call.date < fact.introduced_on:
                kind, why = RepIssueKind.OUTDATED_ANSWER, f"True on {call.date}, out of date now: {since}."
            else:
                kind, why = RepIssueKind.WRONG_ANSWER, f"Wrong on {call.date}: {since}."
            issues.append(
                RepIssue(
                    call_id=call.id,
                    kind=kind,
                    quote=item.quote,
                    date=call.date,
                    explanation=f"A rep said {fact.feature} was not available. {why}",
                    product_fact_id=fact.id,
                )
            )
            continue
        sources.drop(item.call_id, reason, item.quote)
    return issues


def _rep_statements(answer: VoiceAnswer, sources: _Sources, knowledge: Knowledge) -> list[RepIssue]:
    """FR-11: guarantees, roadmap statements and answers that contradict a product fact, each found in its call. A
    wrong answer must name the product fact it contradicts, or code cannot show what is wrong with it."""
    facts = {fact.id for fact in knowledge.product_facts}
    issues = []
    for item in answer.rep_statements:
        if sources.line_of(item.call_id, item.quote, "A rep statement", _CALLS) is None:
            continue
        fact_id = item.product_fact_id if item.kind == "wrong_answer" else ""
        if item.kind == "wrong_answer" and fact_id not in facts:
            reason = f"A wrong answer was dropped: {fact_id!r} is not one of the product facts it could contradict."
            sources.drop(item.call_id, reason, item.quote)
            continue
        issues.append(
            RepIssue(
                call_id=item.call_id,
                kind=RepIssueKind(item.kind),
                quote=item.quote,
                date=sources.calls[item.call_id].date,
                explanation=item.explanation,
                product_fact_id=fact_id,
            )
        )
    return issues
