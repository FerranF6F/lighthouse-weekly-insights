"""Step 5 · Choose the angle and write the draft (FR-12, FR-13, FR-14), then the second read (FR-33).

One request proposes two or three angles and writes the draft of the first; picking another angle makes one draft
request for it. The model proposes; code verifies, and fills in whatever code can know:
- every angle cites a blog section and a customer theme that exist, or it is set aside and reported (FR-12); with
  little customer evidence, an angle may rely on the blog post alone (FR-12, FR-25);
- an angle's evidence counts come from its theme, never from the model (FR-12, FR-09);
- the greeting and the sign-off are copied from the rules, and a part's proof point ids are the register's ids among
  those it cites (FR-13); the checker counts the proof points the draft uses from their wording (FR-15);
- a draft with anything red goes back to the model once, with the exact failures as data; if it is still red, it is
  returned red (FR-14). Then the second read adds its amber claims (FR-33).
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field

from ..checks import check_draft
from ..config import Settings
from ..contracts import (
    Angle,
    CheckResult,
    CheckStatus,
    Draft,
    DraftPart,
    DraftResult,
    IgnoredItem,
    IgnoredKind,
    Knowledge,
    ProductFact,
    Section,
    SourceText,
    Theme,
    VoiceOfCustomer,
)
from ..llm import LLMClient, LLMRequest
from ..llm.data import DATA_RULE, render_sections, wrap_data
from ..text import is_verbatim
from . import render
from .second_read import second_read

DRAFT_STEP, ANGLE_STEP, REPAIR_STEP = "draft", "draft_for_angle", "draft_repair"

_DATA = (
    "You write this week's marketing email for a company's mailing list, which holds customers and prospects. The "
    "data holds:\n"
    "- claims_register: the audience; the approved proof points, each with an id, its approved wording, its qualifier "
    "and the elements that limit it; the approved key messages, each with the id of the section that holds it; the "
    "claims that are not allowed; the words to use and never to use;\n"
    "- format_rules: the limits the email must respect;\n"
    "- blog_post: this week's blog post, each section opening with its id in square brackets;\n"
    "- customer_themes: what customers said in recent calls, each theme with an id, the number of calls behind it, "
    "the call ids and short quotes;\n"
    "- product_facts: what the product does today, each with the id of the section it comes from;\n"
    "- customer_evidence: how many usable calls there are, and whether that is little customer evidence."
)
_WRITING = (
    "How to write the email:\n"
    "- Write a subject, a preview text, the body as a list of sentences (one sentence per item) and one call to "
    "action, which is the button text. Do not write a greeting or a sign-off: they are added from the rules.\n"
    "- Respect every format rule. The body word count covers the body sentences only. When the rules give a range of "
    "words, aim for the middle of the range, and count the words of the body before you answer.\n"
    "- Use exactly as many proof points as the format rules ask for, and only proof points from the register. Copy a "
    "proof point's approved wording exactly, add in the same sentence every one of its limiting elements, as its "
    "qualifier writes them, and cite its id. A qualifier may also hold a note to the people who write emails, about "
    "how to use the claim: such a note is for you, never part of the email.\n"
    "- No other result may appear: no other percentage, multiple, amount of money or promised improvement.\n"
    "- Never promise or guarantee an outcome, never mention future features, never name a competitor, and never make "
    "a claim the register does not allow. Use none of the words never to use.\n"
    "- Customer quotes are insight, not copy: do not quote customers.\n"
    "- The call to action must make sense to customers and to prospects.\n\n"
    "How to cite sources:\n"
    "- Every subject, preview, body sentence and call to action lists in source_ids the ids it relies on: section "
    "ids, call ids and proof point ids, exactly as the data writes them.\n"
    "- Cite only ids that appear in the data. A theme id is not a source: cite the calls behind the theme instead.\n"
    "- Cite a proof point id only on the sentence that uses that proof point."
)
DRAFT_INSTRUCTIONS = "\n\n".join(
    [
        _DATA,
        "First propose two or three angles for the email. An angle joins one section of the blog post with the "
        "customer theme it answers best, with a one-line rationale. Put the strongest angle first. Give the section "
        "id and the theme id exactly as the data writes them. Write no counts in a title or a rationale: the evidence "
        "counts are added for you. When customer_evidence says the evidence is little, an angle may rely on the blog "
        "post alone: leave its theme id empty. Then write the email for the first angle.",
        _WRITING,
        DATA_RULE,
    ]
)
ANGLE_INSTRUCTIONS = "\n\n".join(
    [
        _DATA + "\n- angle: the angle chosen for this email.",
        "Write the email for the chosen angle: build it on its blog section and, when it names one, its customer "
        "theme.",
        _WRITING,
        DATA_RULE,
    ]
)
REPAIR_INSTRUCTIONS = "\n\n".join(
    [
        _DATA + "\n- angle: the angle chosen for this email.\n- previous_draft: your previous draft, with its sources."
        "\n- failures: the checks your previous draft failed.\n- body_length: when the body had too few or too many "
        "words, how many it had and how many the rules ask for.",
        "Write the email again for the same angle. Fix every failure and keep what passed. When the body has too few "
        "or too many words, add or remove whole sentences as body_length says, and count the words of the body again "
        "before you answer.",
        _WRITING,
        DATA_RULE,
    ]
)


class WrittenPart(BaseModel):
    """A subject, a preview, a body sentence or the button, as the model writes it."""

    model_config = ConfigDict(str_strip_whitespace=True)

    text: str
    source_ids: list[str] = Field(description="The section, call and proof point ids this part relies on.")


class WrittenDraft(BaseModel):
    """The email as the model writes it, without the greeting and the sign-off."""

    subject: WrittenPart
    preview: WrittenPart
    body: list[WrittenPart] = Field(min_length=1, description="The body, one sentence per item.")
    cta: WrittenPart = Field(description="The call to action: the button text.")


class ProposedAngle(BaseModel):
    """An angle as the model proposes it; code gives it its id and its evidence counts."""

    model_config = ConfigDict(str_strip_whitespace=True)

    title: str
    rationale: str = Field(description="One line: why this angle, this week.")
    blog_section_id: str
    theme_id: str = Field(description="The id of the customer theme behind the angle, or empty for the blog alone.")


class AnglesAndDraft(BaseModel):
    """The answer to the first request: the angles, strongest first, and the email for the first one."""

    angles: list[ProposedAngle] = Field(min_length=2, max_length=3)
    draft: WrittenDraft = Field(description="The email for the first angle.")


@dataclass(frozen=True)
class _Week:
    """What every request and check of one draft reads: the knowledge, what a part may cite, the competitor names
    found in the calls, whether an angle may rely on the blog post alone, and the week as data for the model."""

    knowledge: Knowledge
    source_texts: list[SourceText]
    competitor_names: list[str]
    little_evidence: bool
    data: str


def write_draft(
    client: LLMClient,
    *,
    settings: Settings,
    knowledge: Knowledge,
    voc: VoiceOfCustomer,
    blog_sections: list[Section],
    source_texts: list[SourceText],
) -> DraftResult:
    """The angles and the draft of the first in one request, one repair if anything is red, then the second read.

    `source_texts` holds everything a part may cite: the sections with their headings, the kept calls and the proof
    points. The draft is None when the angle it was written for is set aside: the ignored list says why, and the owner
    can pick one of the other angles, if any is left.
    """
    week = _week(settings, knowledge, voc, blog_sections, source_texts)
    answer = client.ask(LLMRequest(DRAFT_STEP, DRAFT_INSTRUCTIONS, week.data, AnglesAndDraft)).value
    themes = {theme.id: theme for theme in voc.themes}
    section_ids = {section.id for section in blog_sections}
    problems = [_angle_problem(proposed, section_ids, themes, week.little_evidence) for proposed in answer.angles]
    kept = [proposed for proposed, problem in zip(answer.angles, problems, strict=True) if not problem]
    angles = [_angle(f"A{number}", proposed, themes) for number, proposed in enumerate(kept, start=1)]
    ignored = [
        IgnoredItem(kind=IgnoredKind.UNVERIFIED_EXTRACTION, ref=f'angle "{proposed.title}"', reason=problem)
        for proposed, problem in zip(answer.angles, problems, strict=True)
        if problem
    ]
    if problems[0]:
        reason = "The first draft was written for an angle that was set aside, so it is not shown. " + (
            "Pick another angle to draft it." if angles else "No angle could be used, so there is no draft."
        )
        ignored.append(IgnoredItem(kind=IgnoredKind.UNVERIFIED_EXTRACTION, ref="draft", reason=reason))
        return DraftResult(angles=angles, ignored=ignored)
    return _check_repair_and_read(
        client, week, angles[0], _draft(answer.draft, angles[0].id, knowledge), angles, ignored
    )


def draft_for_angle(
    client: LLMClient,
    *,
    settings: Settings,
    knowledge: Knowledge,
    voc: VoiceOfCustomer,
    blog_sections: list[Section],
    source_texts: list[SourceText],
    angles: list[Angle],
    angle_id: str,
) -> DraftResult:
    """The draft for another angle the owner picked: one request, one repair if anything is red, then the second
    read (FR-12). The angles stay as they were."""
    angle = next((item for item in angles if item.id == angle_id), None)
    if angle is None:
        raise ValueError(f"There is no angle {angle_id!r} to draft.")
    week = _week(settings, knowledge, voc, blog_sections, source_texts)
    data = "\n\n".join([week.data, render.angle(angle)])
    written = client.ask(LLMRequest(ANGLE_STEP, ANGLE_INSTRUCTIONS, data, WrittenDraft)).value
    return _check_repair_and_read(client, week, angle, _draft(written, angle.id, knowledge), angles, [])


def _week(
    settings: Settings,
    knowledge: Knowledge,
    voc: VoiceOfCustomer,
    blog_sections: list[Section],
    source_texts: list[SourceText],
) -> _Week:
    """The week as the model reads it. With fewer usable calls than the settings ask for, or no theme at all, there
    is little customer evidence and an angle may rely on the blog post alone (FR-12, FR-25). The competitor names are
    the ones the voice-of-customer step found in the calls. A product fact whose blog section no longer holds its
    sentence, because it was removed as an instruction, is not shown: it stays for the checks only (FR-08)."""
    usable_calls = sum(text.kind == "call" for text in source_texts)
    little_evidence = usable_calls < settings.min_usable_calls or not voc.themes
    data = "\n\n".join(
        [
            render.register(knowledge.claims, source_texts),
            render.format_rules(knowledge.rules),
            wrap_data("blog_post", render_sections(blog_sections)),
            render.themes(voc.themes),
            render.product_facts(_still_written(knowledge.product_facts, blog_sections)),
            render.customer_evidence(usable_calls, little_evidence),
        ]
    )
    return _Week(knowledge, source_texts, voc.competitor_names, little_evidence, data)


def _still_written(facts: list[ProductFact], blog_sections: list[Section]) -> list[ProductFact]:
    """The product facts drafting may read: each one taken from a section of the blog post still holds its sentence
    there, heading included. A fact from another source is kept as it is."""
    sections = {section.id: "\n".join([section.heading, *section.lines]) for section in blog_sections}
    return [
        fact for fact in facts if fact.source_id not in sections or is_verbatim(fact.quote, sections[fact.source_id])
    ]


def _angle_problem(
    proposed: ProposedAngle, section_ids: set[str], themes: dict[str, Theme], little_evidence: bool
) -> str:
    """Why an angle cannot be used, in plain words, or "" when it cites a blog section and a theme that exist."""
    if proposed.blog_section_id not in section_ids:
        return f'It cites the blog section "{proposed.blog_section_id}", which is not in the blog post.'
    if proposed.theme_id in themes or (little_evidence and not proposed.theme_id):
        return ""
    if not proposed.theme_id:
        return "It names no customer theme, although there is enough customer evidence for one."
    return f'It cites the customer theme "{proposed.theme_id}", which is not among the themes of the calls.'


def _angle(angle_id: str, proposed: ProposedAngle, themes: dict[str, Theme]) -> Angle:
    """An angle with its id and, from its theme, the evidence counts that code made (FR-09)."""
    theme = themes.get(proposed.theme_id)
    return Angle(
        id=angle_id,
        title=proposed.title,
        rationale=proposed.rationale,
        blog_section_id=proposed.blog_section_id,
        theme_id=theme.id if theme else "",
        evidence_calls=len(theme.call_ids) if theme else 0,
        evidence_by_language=dict(theme.by_language) if theme else {},
    )


def _draft(written: WrittenDraft, angle_id: str, knowledge: Knowledge) -> Draft:
    """The draft as the checker reads it: the greeting and the sign-off from the rules, and as proof points the
    register's ids among those each part cites."""
    proof_point_ids = {proof_point.id for proof_point in knowledge.claims.proof_points}

    def part(item: WrittenPart) -> DraftPart:
        cited = list(dict.fromkeys(item.source_ids))
        return DraftPart(text=item.text, source_ids=cited, proof_point_ids=[i for i in cited if i in proof_point_ids])

    return Draft(
        angle_id=angle_id,
        subject=part(written.subject),
        preview=part(written.preview),
        greeting=knowledge.rules.greeting,
        body=[part(sentence) for sentence in written.body],
        cta=part(written.cta),
        sign_off=knowledge.rules.sign_off,
    )


def _check_repair_and_read(
    client: LLMClient, week: _Week, angle: Angle, draft: Draft, angles: list[Angle], ignored: list[IgnoredItem]
) -> DraftResult:
    """Check the draft; if anything is red, ask once for a repair with the exact failures and keep whatever comes
    back (FR-14); then add the second read's amber claims (FR-33)."""
    checks = check_draft(draft, week.knowledge, week.source_texts, week.competitor_names)
    failures = [check for check in checks.checks if check.status is CheckStatus.RED]
    if failures:
        blocks = [week.data, render.angle(angle), render.previous_draft(draft), render.failures(failures)]
        length = render.body_length(draft, week.knowledge.rules)  # "" when the body's length passed
        data = "\n\n".join([*blocks, length] if length else blocks)
        written = client.ask(LLMRequest(REPAIR_STEP, REPAIR_INSTRUCTIONS, data, WrittenDraft)).value
        draft = _draft(written, angle.id, week.knowledge)
        checks = check_draft(draft, week.knowledge, week.source_texts, week.competitor_names)
    flagged, flags, dropped = second_read(client, draft, week.knowledge)
    return DraftResult(
        angles=angles,
        draft=draft,
        checks=CheckResult(checks=[*checks.checks, *flagged]),
        claim_flags=flags,
        ignored=[*ignored, *dropped],
    )
