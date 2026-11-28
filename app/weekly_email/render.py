"""Steps 5 and 6 · How the week and the draft are shown to the model (FR-12, FR-13, FR-14, FR-33).

Each function returns one block wrapped and labelled as data (FR-08): the claims register, the format rules, the
customer themes with their code-made counts and verified quotes (never the raw calls), the product facts, the customer
evidence, an angle, a draft, the checks it failed and, when the body's length failed, its word count. The blocks
state facts; the instructions that say what to do with them live in the step that sends the request.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from ..checks import cited_parts, reading_order
from ..contracts import (
    Angle,
    AssetRole,
    Check,
    ClaimsRegister,
    Draft,
    DraftPartName,
    FormatRules,
    ProductFact,
    SourceText,
    Theme,
)
from ..llm.data import wrap_data
from ..text import is_verbatim, word_count

NONE = "(none)"
PART_LABELS = {"cta": "call to action", "sign_off": "sign-off", "draft": "whole draft"}
# The labels `label` writes, as a model may copy them into the lines it quotes back.
LABELS = r"(?:subject|preview|greeting|body sentence \d+|call to action|sign-off|whole draft)\s*:"
LABEL = re.compile(rf"^{LABELS}\s*", re.IGNORECASE)


def register(claims: ClaimsRegister, source_texts: Iterable[SourceText] = ()) -> str:
    """What the email may claim: the proof points by id with their limiting elements, the approved messages, the
    claims that are not allowed, and the words to use and never to use. Given the source texts, each key message
    names the brief section that holds it, so that a sentence built on it can cite that section."""
    brief = [text for text in source_texts if text.kind == "section" and text.role is AssetRole.BRIEF]
    lines = [f"Audience: {claims.audience_segment or NONE}", "Proof points:"]
    for proof_point in claims.proof_points:
        lines.append(f"[{proof_point.id}] {proof_point.wording}")
        if proof_point.qualifier:
            lines.append(f"  qualifier: {proof_point.qualifier}")
        if proof_point.limiting_elements:
            lines.append(f"  limiting elements: {'; '.join(proof_point.limiting_elements)}")
    if not claims.proof_points:
        lines.append(f"- {NONE}")
    lines += ["Key messages:", *_listed(_with_source(message.text, brief) for message in claims.key_messages)]
    lines += ["Claims not allowed:", *_listed(f"({rule.kind}) {rule.text}" for rule in claims.forbidden)]
    lines.append(f"Words to use: {', '.join(claims.use_words) or NONE}")
    lines.append(f"Words never to use: {', '.join(word.word for word in claims.banned_words) or NONE}")
    return wrap_data("claims_register", "\n".join(lines))


def format_rules(rules: FormatRules) -> str:
    """The limits the rules document sets; a limit it does not set is left out. The greeting and the sign-off are
    not shown: code copies them from the rules."""
    lines = []
    if rules.subject_max_chars is not None:
        lines.append(f"Subject: at most {rules.subject_max_chars} characters")
    if not rules.subject_allows_all_caps:
        lines.append("Subject: no all caps")
    if rules.subject_max_emoji is not None:
        lines.append(f"Subject: at most {rules.subject_max_emoji} emoji")
    if rules.preview_max_chars is not None:
        lines.append(f"Preview: at most {rules.preview_max_chars} characters")
    if not rules.preview_may_repeat_subject:
        lines.append("Preview: does not repeat the subject")
    if rules.body_min_words is not None and rules.body_max_words is not None:
        lines.append(f"Body: {rules.body_min_words} to {rules.body_max_words} words")
    elif rules.body_min_words is not None:
        lines.append(f"Body: at least {rules.body_min_words} words")
    elif rules.body_max_words is not None:
        lines.append(f"Body: at most {rules.body_max_words} words")
    if rules.proof_points_required is not None:
        lines.append(f"Proof points: exactly {rules.proof_points_required}")
    if rules.cta_starts_with_verb:
        lines.append("Call to action: starts with a verb")
    lines += [f"Required part: {part}" for part in rules.required_parts]
    return wrap_data("format_rules", "\n".join(lines) or NONE)


def themes(customer_themes: list[Theme]) -> str:
    """Each theme with its id, the number of calls behind it and their languages (counted by code, FR-09), the call
    ids, and the quotes the voice-of-customer step verified against the calls."""
    blocks = []
    for theme in customer_themes:
        languages = ", ".join(f"{language} {count}" for language, count in sorted(theme.by_language.items()))
        lines = [f"[{theme.id}] {theme.label}: {len(theme.call_ids)} calls" + (f" ({languages})" if languages else "")]
        lines.append(f"  calls: {', '.join(theme.call_ids) or NONE}")
        for quote in theme.quotes:
            language = f" ({quote.language})" if quote.language else ""
            english = f' (in English: "{quote.english}")' if quote.english and quote.english != quote.text else ""
            lines.append(f'  quote from {quote.call_id}{language}: "{quote.text}"{english}')
        blocks.append("\n".join(lines))
    return wrap_data("customer_themes", "\n\n".join(blocks) or NONE)


def product_facts(facts: list[ProductFact]) -> str:
    """What the product does today, each with the section it comes from, so that a sentence using it can cite it."""
    lines = [
        f"- {fact.feature}: {fact.description} (source: {fact.source_id}"
        + (f"; introduced {fact.introduced}" if fact.introduced else "")
        + ")"
        for fact in facts
    ]
    return wrap_data("product_facts", "\n".join(lines) or NONE)


def customer_evidence(usable_calls: int, little: bool) -> str:
    """How many usable calls there are, and whether code judged that to be little customer evidence."""
    return wrap_data(
        "customer_evidence", f"Usable calls: {usable_calls}\nLittle customer evidence: {'yes' if little else 'no'}"
    )


def angle(chosen: Angle) -> str:
    """The angle a draft is written for."""
    lines = [
        f"Title: {chosen.title}",
        f"Rationale: {chosen.rationale}",
        f"Blog section: {chosen.blog_section_id}",
        f"Customer theme: {chosen.theme_id or '(none: the blog post alone)'}",
    ]
    return wrap_data("angle", "\n".join(lines))


def previous_draft(draft: Draft) -> str:
    """A draft as the repair request shows it: every part that cites sources, with the ids it cites."""
    lines = [
        f"{label(part.name, part.index)}: {_one_line(part.text)}\n  sources: {', '.join(part.cited) or NONE}"
        for part in cited_parts(draft)
    ]
    return wrap_data("previous_draft", "\n".join(lines))


def email(draft: Draft) -> str:
    """A draft as the second read sees it: every part with text, in reading order, without sources."""
    lines = [f"{label(part.name, part.index)}: {_one_line(part.text)}" for part in reading_order(draft)]
    return wrap_data("email", "\n".join(lines))


def body_length(draft: Draft, rules: FormatRules) -> str:
    """When the body has fewer or more words than the rules allow, how many it has, how many they ask for, and about
    how many sentences to add or remove to reach the middle of the range (FR-14, FR-15); "" otherwise. The words are
    counted as the checker counts them."""
    low, high = rules.body_min_words, rules.body_max_words
    count = sum(word_count(sentence.text) for sentence in draft.body)
    if (low is None or count >= low) and (high is None or count <= high):
        return ""
    if low is not None and high is not None:
        wanted, target = f"{low} to {high}", (low + high) // 2
    else:
        wanted, target = (f"at least {low}", low) if low is not None else (f"at most {high}", high or 0)
    each = count / len(draft.body) if draft.body else 0.0
    words = abs(target - count)
    sentences = max(1, round(words / each)) if each else 1
    lines = [
        f"The body of your previous draft has {count} words in {len(draft.body)} sentences, about {round(each)} "
        "words each.",
        f"The format rules ask for {wanted} words.",
        f"{'Add' if count < target else 'Remove'} about {words} words, about {sentences} sentence(s) as long as "
        f"yours, so that the body has about {target} words.",
    ]
    return wrap_data("body_length", "\n".join(lines))


def failures(checks: list[Check]) -> str:
    """The checks a draft failed, each with its part, its exact span, what is wrong and what to do (FR-14)."""
    lines = []
    for check in checks:
        span = f' "{check.span}"' if check.span else ""
        lines.append(f"- {label(check.part, check.index)}{span}: {check.reason} {check.next_step}".rstrip())
    return wrap_data("failures", "\n".join(lines))


def label(name: DraftPartName, index: int | None) -> str:
    """How a prompt names a part: "subject", "body sentence 3", "call to action"."""
    if name == "body" and index is not None:
        return f"body sentence {index + 1}"
    return PART_LABELS.get(name, name)


def _listed(items: Iterable[str]) -> list[str]:
    return [f"- {item}" for item in items] or [f"- {NONE}"]


def _with_source(message: str, sections: list[SourceText]) -> str:
    holder = next((section.id for section in sections if is_verbatim(message, section.text)), "")
    return f"{message} (source: {holder})" if holder else message


def _one_line(text: str) -> str:
    return " ".join(text.split())
