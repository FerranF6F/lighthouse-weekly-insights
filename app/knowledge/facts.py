"""Step 2 · Compile the knowledge: current product facts from the blog post, and the ones the brief lacks (FR-31).

The model proposes each fact with its words copied from the post. Code finds the section that holds the quote,
checks the feature's name against that section and the other words against the post, reads the date, marks whether
the brief mentions the feature, and raises a signal to the brief's owner for each fact the brief does not mention.
"""

from __future__ import annotations

from datetime import date

from ..contracts import Evidence, IgnoredKind, ProductFact, Signal, SignalKind, SourceInfo
from ..text import comparable, is_verbatim
from .answer import BlogAnswer
from .dates import start_date
from .verify import Document, Verifier, section_text, unquote


def compile_facts(
    answer: BlogAnswer, blog: Document, brief: Document, published: date | None, check: Verifier
) -> list[ProductFact]:
    """Facts whose quote is in a section of the post and whose feature name is in that section, in the post's order,
    numbered PF1, PF2... A description or a date that is not word for word in that section is cleared and reported,
    and the fact stays: dropping it would also drop the amber check on sentences that mention it (FR-18). A second
    fact about the same feature is reported and the first kept.
    `published` is the post's own date, copied from the post and read by code (None when it states none): a month
    without a year infers its year from it, and a start after it stays empty (dates.start_date). A date code cannot
    resolve is reported."""
    facts: list[ProductFact] = []
    for item in answer.product_facts:
        feature, quote = unquote(item.feature), unquote(item.quote)
        if not feature:
            continue
        section = blog.section_holding(quote) if quote else None
        if section is None or not is_verbatim(feature, section_text(section)):
            reason = "A product fact is not word for word in the blog post, so it was left out."
            check.report(blog.asset.file_name, reason, f"{feature}: {quote}")
            continue
        if comparable(feature) in {comparable(fact.feature) for fact in facts}:
            reason = f'The model gave a second fact about "{feature}"; the first one is kept.'
            check.report(blog.asset.file_name, reason, quote, IgnoredKind.DUPLICATE)
            continue
        own_section = blog.only(section)
        description = check.one(item.description, own_section, f'What "{feature}" does')
        introduced = check.one(item.introduced, own_section, f'When "{feature}" was introduced')
        introduced_on = start_date(introduced, published) if introduced else None
        if introduced and introduced_on is None:
            reason = (
                f'The app could not resolve when "{feature}" was introduced from the post and its date: left empty.'
            )
            check.report(blog.asset.file_name, reason, introduced, IgnoredKind.UNDECIDED)
        facts.append(
            ProductFact(
                id="",
                feature=feature,
                description=description,
                introduced=introduced,
                introduced_on=introduced_on,
                source_id=section.id,
                quote=quote,
                in_brief=brief.holds(feature),
            )
        )
    facts.sort(key=lambda fact: blog.position(fact.quote))
    return [fact.model_copy(update={"id": f"PF{n}"}) for n, fact in enumerate(facts, 1)]


def brief_label(version: str) -> str:
    """How a reason names the brief: "brief v4" for a version that starts with a digit, "the brief" without one."""
    if not version:
        return "the brief"
    return f"brief v{version}" if version[0].isdigit() else f"brief {version}"


def fact_signals(facts: list[ProductFact], brief: SourceInfo) -> list[Signal]:
    """One signal to the brief's owner for each fact the brief does not mention (FR-31, FR-29). It is known by its
    feature and the brief (`about`, D-52), not by the sentence the model quoted, which may vary; a run keeps one fact
    per feature (`compile_facts`), so no two signals of a run share a key."""
    return [
        Signal.create(
            SignalKind.PRODUCT_FACT_NOT_IN_BRIEF,
            f'"{fact.feature}" is a product fact that is not in {brief_label(brief.version)}.',
            "high",
            [Evidence(ref=fact.source_id, quote=fact.quote), Evidence(ref=fact.source_id, quote=fact.feature)],
            about=f"{comparable(fact.feature)}\x00{brief.file_name}",
            source_file=brief.file_name,
            source_owner=brief.owner,
        )
        for fact in facts
        if not fact.in_brief
    ]
