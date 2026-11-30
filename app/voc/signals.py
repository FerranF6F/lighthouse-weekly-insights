"""Step 4 · Voice of customer: the signals it raises (FR-10, FR-11, FR-32, routed in FR-29).

Each rep issue is one signal for Product Marketing, which runs enablement (FR-11, D-42); all outdated answers together
are one signal (FR-10); the evidence that contradicts one proof point or key message is one signal for the brief's
owner, and each reply that asks for an action is one signal for the email's owner (FR-32). Routing to a team happens
later, from the teams configuration, so `owner_team` stays empty here; the source a signal is about, and the owner it
names, are set when there is one.
"""

from __future__ import annotations

from ..contracts import Asset, AssetRole, Call, Evidence, Knowledge, RepIssueKind, Signal, SignalKind, VoiceOfCustomer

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
    owners = {source.file_name: source.owner for source in knowledge.sources}
    features = {fact.id: fact.feature for fact in knowledge.product_facts}
    file_of = {call.id: call.source_file for call in calls}

    def about(file: str) -> dict[str, str]:
        """The source a signal is about, and the owner that source names."""
        return {"source_file": file, "source_owner": owners.get(file, "")}

    signals = []
    outdated = [issue for issue in voc.rep_issues if issue.kind is RepIssueKind.OUTDATED_ANSWER]
    for issue in voc.rep_issues:
        if issue.kind is RepIssueKind.OUTDATED_ANSWER:
            continue
        title, severity = _REP_ISSUES[issue.kind]
        if issue.product_fact_id:
            title += f": {features[issue.product_fact_id]}"
        evidence = [Evidence(ref=issue.call_id, quote=issue.quote)]
        signals.append(Signal.create(SignalKind.REP_ISSUE, title, severity, evidence, **about(file_of[issue.call_id])))

    if outdated:
        named = ", ".join(dict.fromkeys(features[issue.product_fact_id] for issue in outdated))
        evidence = [Evidence(ref=issue.call_id, quote=issue.quote) for issue in outdated]
        files = {file_of[issue.call_id] for issue in outdated}
        file = files.pop() if len(files) == 1 else ""  # a source only when every answer comes from the same one
        title = f"Rep answers made outdated by a product fact: {named}"
        signals.append(Signal.create(SignalKind.OUTDATED_ANSWERS, title, "medium", evidence, **about(file)))

    brief_file = next((source.file_name for source in knowledge.sources if source.role is AssetRole.BRIEF), "")
    texts = {item.id: item.wording for item in knowledge.claims.proof_points}
    texts |= {item.id: item.text for item in knowledge.claims.key_messages}
    # a claim is named by its place in the brief ("proof point 1"), never by the id code gave it ("PP1")
    places = {item.id: f"proof point {n}" for n, item in enumerate(knowledge.claims.proof_points, 1)}
    places |= {item.id: f"key message {n}" for n, item in enumerate(knowledge.claims.key_messages, 1)}
    for target_id in dict.fromkeys(item.target_id for item in voc.contradictions):
        items = [item for item in voc.contradictions if item.target_id == target_id]
        # The claim comes first, so that the same quote against two claims gives two signals with their own keys.
        evidence = [Evidence(ref=target_id, quote=texts[target_id])]
        evidence += [Evidence(ref=item.ref, quote=item.quote) for item in items]
        quoted = f'"{texts[target_id]}"'
        title = f"Customers contradict the brief's {places[target_id]}: {quoted}"
        signals.append(Signal.create(SignalKind.FIELD_CONTRADICTION, title, "high", evidence, **about(brief_file)))

    email_file = previous_email.file_name if previous_email else ""
    for request in voc.action_requests:
        evidence = [Evidence(ref=request.ref, quote=request.quote)]
        title = f"A reply to the previous email asks for an action: {request.action}"
        signals.append(Signal.create(SignalKind.ACTION_REQUEST, title, "high", evidence, **about(email_file)))
    return signals
