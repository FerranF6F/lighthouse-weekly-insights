"""Step 4 · Voice of customer: the signals it raises (FR-10, FR-11, FR-32, routed in FR-29).

The rep issues are one signal per call, kind of issue and product fact, for Product Marketing, which runs enablement
(FR-11, D-42); all outdated answers together are one signal (FR-10); the evidence that contradicts one proof point or
key message is one signal for the brief's owner, and each reply that asks for an action is one signal for the email's
owner (FR-32). Routing to a team happens later, from the teams configuration, so `owner_team` stays empty here; the
source a signal is about, and the owner it names, are set when there is one.

The quotes are the model's choice and vary between runs, so each signal is keyed by what it is about (`about`, D-52):
the call, the kind of issue and the product fact; the product facts and the calls file; the claim and the brief; the
reply. Findings about the same thing in one run are one signal with all their quotes, so no two signals of a run share
a key.
"""

from __future__ import annotations

from collections.abc import Iterable

from ..contracts import (
    Asset,
    AssetRole,
    Call,
    Evidence,
    Knowledge,
    RepIssue,
    RepIssueKind,
    Signal,
    SignalKind,
    VoiceOfCustomer,
)

# Said to a customer although the brief forbids it, or a claim the field contradicts, or a request nobody acted on:
# high. A wrong or outdated product answer: medium.
_REP_ISSUES = {
    RepIssueKind.GUARANTEE: ("A rep promised a guaranteed result", "high"),
    RepIssueKind.ROADMAP: ("A rep talked about the roadmap", "high"),
    RepIssueKind.WRONG_ANSWER: ("A rep's answer contradicts a product fact", "medium"),
}


def build_signals(
    voc: VoiceOfCustomer, calls: list[Call], previous_email: Asset | None, knowledge: Knowledge
) -> list[Signal]:
    """The signals of the verified voice of customer, in this order: rep issues, the outdated answers, contradictions
    by claim, action requests. `owner_team` is left to routing."""
    owners = {info.file_name: info.owner for info in knowledge.sources}
    features = {fact.id: fact.feature for fact in knowledge.product_facts}
    file_of = {call.id: call.source_file for call in calls}

    def source(file: str) -> dict[str, str]:
        """The source a signal is about, and the owner that source names."""
        return {"source_file": file, "source_owner": owners.get(file, "")}

    signals = []
    outdated = [issue for issue in voc.rep_issues if issue.kind is RepIssueKind.OUTDATED_ANSWER]
    issues = [issue for issue in voc.rep_issues if issue.kind is not RepIssueKind.OUTDATED_ANSWER]
    by_subject: dict[str, list[RepIssue]] = {}
    for issue in issues:
        by_subject.setdefault(_about(issue.call_id, issue.kind, issue.product_fact_id), []).append(issue)
    for subject, same in by_subject.items():
        first = same[0]
        title, severity = _REP_ISSUES[first.kind]
        if first.product_fact_id:
            title += f": {features[first.product_fact_id]}"
        evidence = _evidence((issue.call_id, issue.quote) for issue in same)
        signals.append(
            Signal.create(
                SignalKind.REP_ISSUE, title, severity, evidence, about=subject, **source(file_of[first.call_id])
            )
        )

    if outdated:
        facts = list(dict.fromkeys(issue.product_fact_id for issue in outdated))
        named = ", ".join(features[fact_id] for fact_id in facts)
        evidence = _evidence((issue.call_id, issue.quote) for issue in outdated)
        files = {file_of[issue.call_id] for issue in outdated}
        file = files.pop() if len(files) == 1 else ""  # a source only when every answer comes from the same one
        title = f"Rep answers made outdated by a product fact: {named}"
        subject = _about(*sorted(facts), file)
        signals.append(
            Signal.create(SignalKind.OUTDATED_ANSWERS, title, "medium", evidence, about=subject, **source(file))
        )

    brief_file = next((info.file_name for info in knowledge.sources if info.role is AssetRole.BRIEF), "")
    texts = {item.id: item.wording for item in knowledge.claims.proof_points}
    texts |= {item.id: item.text for item in knowledge.claims.key_messages}
    # a claim is named by its place in the brief ("proof point 1"), never by the id code gave it ("PP1")
    places = {item.id: f"proof point {n}" for n, item in enumerate(knowledge.claims.proof_points, 1)}
    places |= {item.id: f"key message {n}" for n, item in enumerate(knowledge.claims.key_messages, 1)}
    for target_id in dict.fromkeys(item.target_id for item in voc.contradictions):
        items = [item for item in voc.contradictions if item.target_id == target_id]
        # the claim first, then what contradicts it
        evidence = _evidence([(target_id, texts[target_id]), *((item.ref, item.quote) for item in items)])
        quoted = f'"{texts[target_id]}"'
        title = f"Customers contradict the brief's {places[target_id]}: {quoted}"
        subject = _about(target_id, brief_file)
        signals.append(
            Signal.create(SignalKind.FIELD_CONTRADICTION, title, "high", evidence, about=subject, **source(brief_file))
        )

    email_file = previous_email.file_name if previous_email else ""
    for ref in dict.fromkeys(request.ref for request in voc.action_requests):
        same = [request for request in voc.action_requests if request.ref == ref]
        evidence = _evidence((ref, request.quote) for request in same)
        actions = "; ".join(dict.fromkeys(request.action for request in same))
        title = f"A reply to the previous email asks for an action: {actions}"
        signals.append(
            Signal.create(SignalKind.ACTION_REQUEST, title, "high", evidence, about=_about(ref), **source(email_file))
        )
    return signals


def _about(*parts: str) -> str:
    """What a signal is about, as its key reads it (`Signal.create`): its parts, in order."""
    return "\x00".join(parts)


def _evidence(pairs: Iterable[tuple[str, str]]) -> list[Evidence]:
    """The evidence of one signal, each ref and quote once, in the order found."""
    return [Evidence(ref=ref, quote=quote) for ref, quote in dict.fromkeys(pairs)]
