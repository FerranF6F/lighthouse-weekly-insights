"""The checker's inputs built by hand from the starter kit, until wave 2 compiles them (task W1.3).

The knowledge (claims register, format rules, product facts, sources) is written here from the kit's brief, rules and
blog post, as `docs/kit-analysis.md` describes them. The source texts are read from the kit with the wave-0 readers:
every section with its heading, every call of the export, the transcripts as calls, and the proof points. The
reference draft is the example in `docs/design.md`, "Step 7".
"""

from __future__ import annotations

import datetime as dt
from functools import cache

from app.checks import check_draft
from app.contracts import (
    Asset,
    AssetRole,
    BannedWord,
    Check,
    CheckResult,
    ClaimsRegister,
    Draft,
    DraftPart,
    ForbiddenKind,
    ForbiddenRule,
    FormatRules,
    Freshness,
    Knowledge,
    ProductFact,
    ProofPoint,
    SourceInfo,
    SourceText,
)
from app.ingest.readers import read_asset

from .conftest import KIT_DIR

FILES = {
    AssetRole.BRIEF: "01 Positioning brief, Independents.docx",
    AssetRole.BLOG_POST: "02 Blog post.docx",
    AssetRole.CALL_TRANSCRIPTS: "03 Call transcripts.docx",
    AssetRole.CALL_EXPORT: "03b Call transcripts, extended (synthetic).xlsx",
    AssetRole.PREVIOUS_EMAIL: "04 Previous weekly email.docx",
    AssetRole.RULES: "05 Email rules and checklist.docx",
}
COMPETITORS = ["RateWise"]  # what the voice-of-customer step finds in the calls (FR-17)
BRIEF_OWNER = "PMM Independents"

PP1_WORDING = "Hotels using Pricing Manager see an average 8% RevPAR uplift in the first six months."
PP1_QUALIFIER = "Source: 2025 customer study, hotels with 40+ rooms, n=310."
PP1_SENTENCE = (
    "Hotels using Pricing Manager see an average 8% RevPAR uplift in the first six months "
    "(2025 customer study, hotels with 40+ rooms, n=310)."
)


@cache
def _asset(role: AssetRole) -> Asset:
    return read_asset(KIT_DIR / FILES[role])


def section_id(role: AssetRole, heading_start: str) -> str:
    """The id of the kit section whose heading starts with the given text."""
    return next(s.id for s in _asset(role).sections if s.heading.startswith(heading_start))


def blog(heading_start: str) -> str:
    return section_id(AssetRole.BLOG_POST, heading_start)


def transcript_id(number: int) -> str:
    """The call id of transcript n of the call document, as step 3 names it ("<asset key>#t<n>")."""
    return f"{_asset(AssetRole.CALL_TRANSCRIPTS).key}#t{number}"


BLOG_INTRO = "Five weekly checks"
BLOG_CHECK_1 = "1. Start with the next 14 days"
BLOG_CHECK_2 = "2. Look at the biggest"
BLOG_CHECK_3 = "3. Compare your weekends"
BLOG_CHECK_4 = "4. Use guardrails"
BLOG_WHY = "Why it matters"


def kit_source_texts() -> list[SourceText]:
    """Everything a part of the draft can cite: sections (heading included), calls and proof points."""
    texts = []
    for role in (AssetRole.BRIEF, AssetRole.BLOG_POST, AssetRole.PREVIOUS_EMAIL, AssetRole.RULES):
        for section in _asset(role).sections:
            text = "\n".join([section.heading, *section.lines] if section.heading else section.lines)
            texts.append(SourceText(id=section.id, kind="section", role=role, text=text))
    for row in _asset(AssetRole.CALL_EXPORT).rows:
        texts.append(SourceText(id=row["id"], kind="call", role=AssetRole.CALL_EXPORT, text=row["text"]))
    transcripts = [s for s in _asset(AssetRole.CALL_TRANSCRIPTS).sections if s.heading.startswith("Transcript ")]
    for number, section in enumerate(transcripts, start=1):
        text = "\n".join(section.lines)
        texts.append(SourceText(id=transcript_id(number), kind="call", role=AssetRole.CALL_TRANSCRIPTS, text=text))
    for proof_point in kit_claims().proof_points:
        text = f"{proof_point.wording} {proof_point.qualifier}".strip()
        texts.append(SourceText(id=proof_point.id, kind="proof_point", text=text))
    return texts


def kit_claims() -> ClaimsRegister:
    return ClaimsRegister(
        brief_version="2.3",
        audience_segment="Independents",
        proof_points=[
            ProofPoint(
                id="PP1",
                wording=PP1_WORDING,
                qualifier=PP1_QUALIFIER,
                limiting_elements=[
                    "average",
                    "in the first six months",
                    "2025 customer study",
                    "hotels with 40+ rooms",
                    "n=310",
                ],
            ),
            ProofPoint(id="PP2", wording="Works with all major property management systems (PMS)."),
            ProofPoint(id="PP3", wording="Rates update every night."),
        ],
        forbidden=[
            ForbiddenRule(id="F1", kind=ForbiddenKind.GUARANTEE, text="Any guaranteed uplift or percentage guarantee."),
            ForbiddenRule(id="F2", kind=ForbiddenKind.ROADMAP, text="Statements about features on the roadmap."),
            ForbiddenRule(id="F3", kind=ForbiddenKind.COMPETITOR, text="Comparisons that name competitors."),
        ],
        use_words=["hands-off", "automatic", "time back", "simple"],
        banned_words=[
            BannedWord(word="revolutionary", source=AssetRole.BRIEF),
            BannedWord(word="game-changer", source=AssetRole.BRIEF),
            BannedWord(word="AI-powered", source=AssetRole.RULES),
            BannedWord(word="cutting-edge", source=AssetRole.RULES),
            BannedWord(word="yield", source=AssetRole.BRIEF),
            BannedWord(word="ADR", source=AssetRole.BRIEF),
        ],
    )


def kit_rules(**changes: object) -> FormatRules:
    """The rules document's format rules; keyword arguments change a limit, as a rules variant would (FR-03)."""
    rules = FormatRules(
        subject_max_chars=45,
        subject_allows_all_caps=False,
        subject_max_emoji=1,
        preview_max_chars=90,
        preview_may_repeat_subject=False,
        body_min_words=120,
        body_max_words=150,
        proof_points_required=1,
        required_parts=["One hook sentence", "one insight", "one proof point", "one call to action"],
        cta_starts_with_verb=True,
        greeting="Hi {{first_name}},",
        sign_off="Warm regards, The Lighthouse team.",
    )
    return rules.model_copy(update=changes)


def kit_knowledge(**rule_changes: object) -> Knowledge:
    blog_check_4 = blog(BLOG_CHECK_4)
    return Knowledge(
        claims=kit_claims(),
        rules=kit_rules(**rule_changes),
        product_facts=[
            ProductFact(
                id="F1",
                feature="approval mode",
                description="Suggests a change, shows the reason, and the hotel approves it before it goes live.",
                introduced="October",
                introduced_on=dt.date(2026, 10, 1),
                source_id=blog_check_4,
                quote="In October we introduced approval mode",
                in_brief=False,
            ),
            ProductFact(
                id="F2",
                feature="nightly rate updates",
                description="Rates update every night.",
                source_id=section_id(AssetRole.BRIEF, "Approved proof points"),
                quote="Rates update every night.",
                in_brief=True,
            ),
        ],
        sources=[
            SourceInfo(
                role=AssetRole.BRIEF,
                file_name=FILES[AssetRole.BRIEF],
                title="Positioning brief: Independents, Pricing Manager",
                version="2.3",
                last_updated=dt.date(2026, 8, 14),
                owner=BRIEF_OWNER,
                owner_from="asset",
                review_rhythm="quarterly",
                status=Freshness.OVERDUE,
            ),
            SourceInfo(role=AssetRole.RULES, file_name=FILES[AssetRole.RULES], title="Email writing rules"),
        ],
    )


def part(text: str, *source_ids: str, proof_point_ids: tuple[str, ...] = ()) -> DraftPart:
    return DraftPart(text=text, source_ids=[*source_ids, *proof_point_ids], proof_point_ids=list(proof_point_ids))


def example_draft() -> Draft:
    """The reference draft of `docs/design.md`: every format check and every number passes, and its only blocking
    item is the product fact that the brief does not mention."""
    intro = blog(BLOG_INTRO)
    check_1 = blog(BLOG_CHECK_1)
    return Draft(
        angle_id="A1",
        subject=part("A Monday habit for your hotel rates", intro),
        preview=part("Five checks that fit into a Monday morning.", intro),
        greeting="Hi {{first_name}},",
        body=[
            part("Pricing your rooms should not take over your week.", section_id(AssetRole.BRIEF, "Key messages")),
            part("A few minutes each Monday is enough to catch most of what matters.", intro),
            part(
                "This week's insight: start with the next 14 days, because that is where small pricing mistakes "
                "cost the most.",
                check_1,
            ),
            part("Dates further out change slowly, so they can wait.", check_1),
            part("Next, look at the biggest price moves and check that each makes sense.", blog(BLOG_CHECK_2)),
            part("Then compare your weekends with what's on in town.", blog(BLOG_CHECK_3)),
            part("Many of you told us you want to see changes before they go live.", "call_005", "call_018"),
            part(
                "Approval mode does exactly that: Pricing Manager suggests a change, shows the reason, and you "
                "approve it with one click.",
                blog(BLOG_CHECK_4),
            ),
            part(PP1_SENTENCE, proof_point_ids=("PP1",)),
            part("A short weekly habit adds up quickly.", blog(BLOG_WHY)),
        ],
        cta=part("Read the five checks", intro),
        cta_url="https://example.com/blog/five-weekly-checks",
        sign_off="Warm regards,\nThe Lighthouse team",
    )


APPROVAL_MODE_INDEX = 7  # the body sentence of the example draft about the product fact not in the brief
PP1_INDEX = 8


def previous_email_draft() -> Draft:
    """The previous weekly email (`04`) as a draft: its body is about a hundred words, below the rules' range."""
    section = _asset(AssetRole.PREVIOUS_EMAIL).sections[0].id
    lines = _asset(AssetRole.PREVIOUS_EMAIL).sections[0].lines
    body = lines[lines.index("Hi {{first_name}},") + 1 : lines.index("Warm regards,")]
    return Draft(
        angle_id="previous",
        subject=part("Your weekend rates: set once, relax", section),
        preview=part("Let Pricing Manager handle your pricing while you focus on guests.", section),
        greeting="Hi {{first_name}},",
        body=[part(line.replace("[Book a demo]", "").strip(), section) for line in body],
        cta=part("Book a demo", section),
        sign_off="Warm regards,\nThe Lighthouse team",
    )


def with_sentence(text: str, *source_ids: str, proof_point_ids: tuple[str, ...] = ()) -> tuple[Draft, int]:
    """The example draft with one more body sentence, and that sentence's index."""
    draft = example_draft()
    draft.body.append(part(text, *source_ids, proof_point_ids=proof_point_ids))
    return draft, len(draft.body) - 1


def run_checks(draft: Draft, knowledge: Knowledge | None = None) -> CheckResult:
    """The checker on the kit: the hand-built knowledge, every source text and the competitors found in the calls."""
    return check_draft(draft, knowledge or kit_knowledge(), kit_source_texts(), COMPETITORS)


def checks_of(
    result: CheckResult, requirement: str, *, part: str | None = None, index: int | None = None
) -> list[Check]:
    """The checks of one requirement, optionally only those on one part or on one body sentence."""
    return [
        check
        for check in result.checks
        if check.requirement == requirement
        and (part is None or check.part == part)
        and (index is None or (check.part == "body" and check.index == index))
    ]
