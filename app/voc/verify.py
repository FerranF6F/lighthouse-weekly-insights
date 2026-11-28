"""Step 4 · Voice of customer: what code does with the model's answer (FR-08 to FR-11, FR-32).

The model proposes; code verifies (constitution, principle 9). Every quote, name and flagged line must be found word
for word in the words of a line of the call or section it cites, and every id it cites must be one that code sent;
whatever fails is dropped and reported (principle 4). Where the prompt asks for a line "quoted exactly" (flagged lines,
rep issues, contradictions), the model may keep that line's own speaker label in front; a customer quote and a
competitor name are looked for in the words alone, so a label is never one. The checks run in an order that keeps the
evidence clean:
1. instruction lines: every line that holds a text the model flags is flagged, and nothing is taken from it later;
2. rep issues: a rep's line is never a customer quote, and each line gives one issue, code's dating first;
3. themes: code counts each one by calls, languages and dates, and reports the calls the model left out of all;
4. contradictions, action requests and competitor names.
When the model lists the same thing twice it is kept once: nothing from the source is lost, so nothing is reported.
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
from ..text import comparable, is_verbatim, normalise
from .request import VoiceAnswer

_CALLS, _SECTIONS, _ANY = "one of the calls", "a section of the previous email", "a call or a previous email section"


class _Sources:
    """The calls and sections the model was given, line by line, and what was dropped while checking against them."""

    def __init__(self, calls: list[Call], sections: list[Section]) -> None:
        self.calls = {call.id: call for call in calls}
        self.sections = {section.id for section in sections}
        # Every line as (speaker label, words as written); a section line has no label.
        self.lines = {call.id: [(line.speaker, line.text) for line in call.lines] for call in calls}
        self.lines |= {s.id: [("", line) for line in [s.heading, *s.lines] if line] for s in sections}
        self.scopes = {_CALLS: set(self.calls), _SECTIONS: self.sections, _ANY: set(self.lines)}
        self.flagged: set[tuple[str, str]] = set()  # (ref, line) flagged as an instruction: no evidence comes from it
        self.rep_lines: set[tuple[str, str]] = set()  # (ref, line) of a rep issue: never a customer quote
        self.ignored: list[IgnoredItem] = []

    def lines_of(
        self,
        ref: str,
        text: str,
        what: str,
        where: str,
        *,
        kind: IgnoredKind = IgnoredKind.UNVERIFIED_EXTRACTION,
        held_out: set[tuple[str, str]] | None = None,
        label_allowed: bool = False,
    ) -> list[str]:
        """The words of every line of `ref` that holds `text` word for word, or an empty list after reporting why
        `what` was dropped. `where` says which refs count: the calls, the previous email's sections, or both. The
        lines in `held_out` hold nothing usable; by default those are the lines flagged as instructions. With
        `label_allowed`, the text may start with the line's own speaker label."""
        held_out = self.flagged if held_out is None else held_out
        if ref not in self.scopes[where]:
            self.drop(ref, f"{what} was dropped: it cites {ref!r}, which is not {where}.", text, kind)
            return []
        found = [words for speaker, words in self.lines[ref] if _holds(words, speaker, text, label_allowed)]
        usable = [line for line in found if (ref, line) not in held_out]
        if usable:
            return usable
        if not found:
            why = f"no line of {ref}, word for word"
        elif any((ref, line) in self.flagged for line in found):
            why = "a line flagged as an instruction to an AI system"
        else:
            why = "a rep's line, and a rep is never quoted as a customer"
        self.drop(ref, f"{what} was dropped: it comes from {why}.", text, kind)
        return []

    def drop(self, ref: str, reason: str, detail: str, kind: IgnoredKind = IgnoredKind.UNVERIFIED_EXTRACTION) -> None:
        self.ignored.append(IgnoredItem(kind=kind, ref=ref, reason=reason, detail=detail))

    def unlabelled(self, ref: str, text: str) -> str:
        """A quote as it is stored: without a speaker label of `ref` in front, so that a later run where the model
        leaves the label out gives the same evidence and the same signal key (FR-29)."""
        return _without_label(text, {speaker for speaker, _ in self.lines.get(ref, []) if speaker})


def _without_label(text: str, speakers: set[str]) -> str:
    """The text without a leading "speaker:" when the speaker is one of `speakers`, compared case-blind."""
    label, colon, rest = normalise(text).partition(":")
    return rest.strip() if colon and comparable(label) in {comparable(speaker) for speaker in speakers} else text


def _holds(words: str, speaker: str, text: str, label_allowed: bool) -> bool:
    """Whether a line's words hold the text word for word. With `label_allowed`, a text that starts with this line's
    own label ("Rep: ...") is matched without it, as the model saw the line; a label alone holds nothing."""
    if label_allowed and speaker:
        text = _without_label(text, {speaker})
    return is_verbatim(text, words)


def verify(answer: VoiceAnswer, calls: list[Call], sections: list[Section], knowledge: Knowledge) -> VoiceOfCustomer:
    """The voice of customer that survives the checks, without signals (signals.py builds them from it)."""
    sources = _Sources(calls, sections)
    flags = _instruction_flags(answer, sources)
    rep_issues = _rep_issues(answer, sources, knowledge)
    themes = _themes(answer, sources)
    return VoiceOfCustomer(
        themes=themes,
        rep_issues=rep_issues,
        contradictions=_contradictions(answer, sources, knowledge),
        action_requests=_action_requests(answer, sources),
        competitor_names=_competitor_names(answer, sources),
        instruction_flags=flags,
        ignored=sources.ignored,
    )


def _instruction_flags(answer: VoiceAnswer, sources: _Sources) -> list[InstructionFlag]:
    """FR-08, the model layer. Every line that holds the flagged text is flagged: when a fragment fits more than one
    line, flagging them all is the safe side. A flag names the whole line as written, so the pipeline can remove
    exactly that line before drafting."""
    flags = []
    for item in answer.instruction_lines:
        found = sources.lines_of(
            item.ref,
            item.line,
            "A flagged line",
            _ANY,
            kind=IgnoredKind.UNVERIFIED_FLAG,
            held_out=set(),
            label_allowed=True,
        )
        for line in found:
            if (item.ref, line) not in sources.flagged:  # a line flagged twice is one flag
                sources.flagged.add((item.ref, line))
                flags.append(InstructionFlag(ref=item.ref, line=line))
    return flags


def _rep_issues(answer: VoiceAnswer, sources: _Sources, knowledge: Knowledge) -> list[RepIssue]:
    """FR-10 and FR-11. A "not available" answer is outdated when its call came before the feature was introduced,
    and wrong when it came after; without both dates a person decides. Guarantees, roadmap statements and wrong
    answers are kept when found in their call; a wrong answer must name the product fact it contradicts. Each line
    gives one issue, and code's dating comes first, so it wins over the model's own label for the same line. Every
    line found is marked as a rep's line, so that no theme quote comes from it (never copy)."""
    facts = {fact.id: fact for fact in knowledge.product_facts}
    issues: dict[tuple[str, str], RepIssue] = {}  # (call id, line) -> the first issue found on that line

    for item in answer.not_available_answers:
        found = sources.lines_of(item.call_id, item.quote, 'A "not available" answer', _CALLS, label_allowed=True)
        if not found:
            continue
        sources.rep_lines.update((item.call_id, line) for line in found)
        call, fact = sources.calls[item.call_id], facts.get(item.product_fact_id)
        if fact is None:
            reason = f'A "not available" answer was dropped: {item.product_fact_id!r} is not one of the product facts.'
            sources.drop(call.id, reason, item.quote)
            continue
        if call.date is None or fact.introduced_on is None:
            missing = "the call has no date" if call.date is None else "the date it was introduced is unknown"
            reason = f'A "not available" answer about {fact.feature} is left to a person: {missing}.'
            sources.drop(call.id, reason, item.quote, IgnoredKind.UNDECIDED)
            continue
        since = f"{fact.feature} has been available since {fact.introduced or fact.introduced_on}"
        if call.date < fact.introduced_on:
            kind, why = RepIssueKind.OUTDATED_ANSWER, f"True on {call.date}, out of date now: {since}."
        else:
            kind, why = RepIssueKind.WRONG_ANSWER, f"Wrong on {call.date}: {since}."
        explanation = f"A rep said {fact.feature} was not available. {why}"
        issue = RepIssue(
            call_id=call.id,
            kind=kind,
            quote=sources.unlabelled(call.id, item.quote),
            date=call.date,
            explanation=explanation,
            product_fact_id=fact.id,
        )
        issues.setdefault((call.id, found[0]), issue)

    for item in answer.rep_statements:
        found = sources.lines_of(item.call_id, item.quote, "A rep statement", _CALLS, label_allowed=True)
        if not found:
            continue
        sources.rep_lines.update((item.call_id, line) for line in found)
        fact_id = item.product_fact_id if item.kind == "wrong_answer" else ""
        if item.kind == "wrong_answer" and fact_id not in facts:
            reason = f"A wrong answer was dropped: {fact_id!r} is not one of the product facts it could contradict."
            sources.drop(item.call_id, reason, item.quote)
            continue
        issue = RepIssue(
            call_id=item.call_id,
            kind=RepIssueKind(item.kind),
            quote=sources.unlabelled(item.call_id, item.quote),
            date=sources.calls[item.call_id].date,
            explanation=item.explanation,
            product_fact_id=fact_id,
        )
        issues.setdefault((item.call_id, found[0]), issue)
    return list(issues.values())


def _themes(answer: VoiceAnswer, sources: _Sources) -> list[Theme]:
    """FR-09: the model names the themes and lists the calls of each; code counts every theme by its calls, languages
    and dates, keeps the customer quotes found in the theme's own calls, puts the largest theme first and numbers
    them. A kept call the model put in no theme is reported, because it counts nowhere."""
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
    for call_id in sources.calls:
        if call_id not in theme_of:
            reason = "The model put this call in no theme, so it is not counted in any."
            sources.drop(call_id, reason, "", IgnoredKind.UNDECIDED)

    named = {item.call_id: item.language for item in answer.calls}  # used only when the source gives no language
    language = {
        call_id: comparable(sources.calls[call_id].language) or comparable(named.get(call_id, "")) or "unknown"
        for call_id in theme_of
    }
    counted = []
    for position, theme in enumerate(answer.themes):
        members = [call for call in sources.calls.values() if theme_of.get(call.id) == position]
        if not members:
            sources.drop("theme", "A theme was dropped: none of its calls is one of the calls.", theme.label)
            continue
        quotes = []
        for quote in theme.quotes:
            held_out = sources.flagged | sources.rep_lines
            if not sources.lines_of(quote.call_id, quote.text, "A theme quote", _CALLS, held_out=held_out):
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


def _contradictions(answer: VoiceAnswer, sources: _Sources, knowledge: Knowledge) -> list[Contradiction]:
    """FR-32: evidence against a proof point or key message of the brief, from a call or a reply, once per claim
    and line."""
    targets = {item.id for item in [*knowledge.claims.proof_points, *knowledge.claims.key_messages]}
    contradictions: dict[tuple[str, str, str], Contradiction] = {}  # (claim id, ref, line) -> the first one
    for check in answer.claim_checks:
        for item in check.contradicted_by:
            found = sources.lines_of(item.ref, item.quote, "A contradiction of the brief", _ANY, label_allowed=True)
            if not found:
                continue
            if check.target_id not in targets:
                reason = f"A contradiction was dropped: {check.target_id!r} is not a proof point or key message."
                sources.drop(item.ref, reason, item.quote)
                continue
            contradiction = Contradiction(
                ref=item.ref,
                target_id=check.target_id,
                quote=sources.unlabelled(item.ref, item.quote),
                explanation=item.explanation,
            )
            contradictions.setdefault((check.target_id, item.ref, found[0]), contradiction)
    return list(contradictions.values())


def _action_requests(answer: VoiceAnswer, sources: _Sources) -> list[ActionRequest]:
    """FR-32: replies to the previous email that ask for an action, once per line of a reply."""
    requests: dict[tuple[str, str], ActionRequest] = {}  # (section id, line) -> the first request on it
    for item in answer.action_requests:
        found = sources.lines_of(item.ref, item.quote, "An action request", _SECTIONS)
        if found:
            requests.setdefault((item.ref, found[0]), ActionRequest(ref=item.ref, quote=item.quote, action=item.action))
    return list(requests.values())


def _competitor_names(answer: VoiceAnswer, sources: _Sources) -> list[str]:
    """Competitor names for the checker (FR-17), each found in the words of a call and kept once, ignoring case."""
    names: list[str] = []
    for item in answer.competitors:
        found = sources.lines_of(item.call_id, item.name, "A competitor name", _CALLS)
        if found and comparable(item.name) not in {comparable(name) for name in names}:
            names.append(item.name)
    return names
