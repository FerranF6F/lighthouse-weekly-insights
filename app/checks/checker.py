"""Step 6 · Check the draft: the entry function (FR-13, FR-15 to FR-20).

Plain code, no model, fast enough to run again on every edit (FR-20). Everything the checker knows about the week
comes from its inputs: the knowledge compiled from the brief, the rules and the blog post, the citable source texts,
and the competitor names found in the calls. Green only on an exact match with the week's documents; anything code
cannot place is amber or a warning for a person, never green.
"""

from __future__ import annotations

from ..contracts import AssetRole, Check, CheckResult, CheckStatus, Draft, Knowledge, SourceText
from .format_rules import check_format
from .numbers import check_numbers, index_sources
from .parts import Part, cited_parts, make_check, reading_order
from .words import check_always_red, check_banned_words, check_product_facts


def check_draft(
    draft: Draft, knowledge: Knowledge, source_texts: list[SourceText], competitor_names: list[str]
) -> CheckResult:
    """Every check of the draft: format, references, banned words, always-red claims, product facts and numbers.

    `source_texts` holds everything a part can cite (FR-13): the sections of the week's documents, each with its
    heading, the kept calls and the proof points. `competitor_names` holds the names the voice-of-customer step found
    in the calls; the competitors the brief names come from the knowledge (FR-17). Names match ignoring case. A
    check's id changes with any edit to its part, so an approval stops covering an edited sentence.
    """
    sources = index_sources(source_texts)
    brief, owner = brief_name_and_owner(knowledge)
    known = set(sources.texts)
    competitors = [*competitor_names, *knowledge.claims.competitors]  # from the calls, and from the brief itself
    checks = check_format(draft, knowledge.rules, knowledge.claims.proof_points)
    for part in cited_parts(draft):
        checks += _references(part, known)
    for part in reading_order(draft):  # the greeting and the sign-off too: they can hold a claim like any sentence
        checks += check_banned_words(part, knowledge.claims)
        checks += check_always_red(part, knowledge.claims, competitors)
        checks += check_product_facts(part, knowledge.product_facts, brief, owner)
        checks += check_numbers(part, sources, knowledge.claims, owner)
    unique: dict[str, Check] = {}
    for check in checks:  # a banned word the brief and the rules both list gets one check
        unique.setdefault(check.id, check)
    return CheckResult(checks=list(unique.values()))


def brief_name_and_owner(knowledge: Knowledge) -> tuple[str, str]:
    """How a reason names the brief ("brief v2", or "the brief" without a version), and the brief's owner as the
    knowledge names it ("" when it names none)."""
    info = next((source for source in knowledge.sources if source.role is AssetRole.BRIEF), None)
    owner = info.owner if info else ""
    version = (knowledge.claims.brief_version or (info.version if info else "")).strip()
    if not version:
        return "the brief", owner
    return (f"brief v{version}" if version[0].isdigit() else f"brief {version}"), owner


def _references(part: Part, known: set[str]) -> list[Check]:
    """FR-13: every id the part cites exists in the week's source texts, and each part lists its sources."""
    if not part.cited:
        reason = "This part cites no source, so the reviewer cannot see where it comes from."
        next_step = "Add the section, call or proof point it comes from, or remove the part."
        return [make_check(part, "FR-13", "no source", CheckStatus.WARNING, part.text, reason, next_step)]
    return [
        make_check(
            part,
            "FR-13",
            f"reference {source_id}",
            CheckStatus.RED,
            part.text,
            f'It cites "{source_id}", which is not in this week\'s documents.',
            "Cite a section, call or proof point that exists, or remove what this source was meant to support.",
        )
        for source_id in part.cited
        if source_id not in known
    ]
