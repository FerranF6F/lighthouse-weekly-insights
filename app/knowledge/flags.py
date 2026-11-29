"""Step 2 · Compile the knowledge: the lines of the brief, the rules and the blog post that the model flags as
instructions to whoever or whatever writes the email (FR-08, the model layer, D-36).

The model proposes; code verifies. A flag cites a section of one of the three documents, and every line of that
section that holds the flagged text word for word is flagged: when a fragment fits more than one line, flagging them
all is the safe side. A flag that cites no such section, or whose text no line of it holds, is left out and reported
as an unverified flag. The pipeline removes the flagged lines before drafting and shows them.

What the same answer took from a flagged line, and from no other line, is left out too, so that a planted line
cannot reach the drafting model or the owner's lists in another form: a proof point, a key message, a word to use, a
required part, a checklist item or rule, the greeting, the sign-off or a product fact. What only makes a check
stricter stays (words to avoid, claims not allowed, competitor names, format limits and rules, contact-policy rules,
the audience): a flag may be wrong, and a wrong flag must never loosen a check (D-19).
"""

from __future__ import annotations

from ..contracts import IgnoredKind, InstructionFlag
from ..text import is_verbatim
from .answer import InstructionLineAnswer, KnowledgeAnswer
from .verify import Document, Verifier, unquote

Line = tuple[str, str]  # (section id, line as written)


def verify_flags(
    items: list[InstructionLineAnswer], documents: list[Document], check: Verifier
) -> list[InstructionFlag]:
    """The flags whose text a line of the cited section holds word for word, one per line; the others are reported.
    A section's heading counts as one of its lines."""
    sections = {section.id: (document, section) for document in documents for section in document.asset.sections}
    flags: list[InstructionFlag] = []
    for item in items:
        text = unquote(item.line)
        if item.section_id not in sections:
            reason = (
                f"A line flagged as an instruction was not used: it cites {item.section_id!r}, which is not a section "
                "of the brief, the rules or the blog post."
            )
            check.report(item.section_id, reason, text, IgnoredKind.UNVERIFIED_FLAG)
            continue
        document, section = sections[item.section_id]
        lines = [line for line in [section.heading, *section.lines] if line and is_verbatim(text, line)]
        if not lines:
            reason = (
                f"A line flagged as an instruction was not used: no line of section {section.id} of the "
                f"{document.name} holds it word for word."
            )
            check.report(document.asset.file_name, reason, text, IgnoredKind.UNVERIFIED_FLAG)
            continue
        for line in lines:
            if (flag := InstructionFlag(ref=section.id, line=line)) not in flags:  # a line flagged twice is one flag
                flags.append(flag)
    return flags


def without_flagged(
    answer: KnowledgeAnswer,
    brief: Document,
    rules: Document,
    blog: Document,
    flags: list[InstructionFlag],
    check: Verifier,
) -> KnowledgeAnswer:
    """A copy of the answer without the items that only flagged lines hold, each one reported."""
    flagged = flagged_lines(flags)
    if not flagged:
        return answer

    def kept(text: str, document: Document, what: str) -> bool:
        if not _held_only_by(unquote(text), document, flagged):
            return True
        reason = (
            f"{what} was left out: it comes from a line flagged as an instruction to whoever writes the email, which "
            "is removed before drafting."
        )
        check.report(document.asset.file_name, reason, text, IgnoredKind.QUARANTINED_LINE)
        return False

    answer = answer.model_copy(deep=True)
    claims, format_rules, post = answer.brief, answer.rules, answer.blog_post
    claims.proof_points = [item for item in claims.proof_points if kept(item.wording, brief, "A proof point")]
    claims.key_messages = [text for text in claims.key_messages if kept(text, brief, "A key message")]
    claims.use_words = [text for text in claims.use_words if kept(text, brief, "A word to use")]
    format_rules.required_parts = [text for text in format_rules.required_parts if kept(text, rules, "A required part")]
    format_rules.checklist = [item for item in format_rules.checklist if kept(item.text, rules, "A checklist item")]
    format_rules.format_rules = [item for item in format_rules.format_rules if kept(item.text, rules, "A rule")]
    format_rules.greeting = format_rules.greeting if kept(format_rules.greeting, rules, "The greeting") else ""
    format_rules.sign_off = format_rules.sign_off if kept(format_rules.sign_off, rules, "The sign-off") else ""
    post.product_facts = [item for item in post.product_facts if kept(item.quote, blog, "A product fact")]
    return answer


def flagged_lines(flags: list[InstructionFlag]) -> set[Line]:
    """The flagged lines, as (section id, line) pairs."""
    return {(flag.ref, flag.line) for flag in flags}


def _held_only_by(text: str, document: Document, flagged: set[Line]) -> bool:
    """Whether some line of the document holds the text word for word, and every line that holds it is flagged."""
    holding = {
        (section.id, line)
        for section in document.asset.sections
        for line in [section.heading, *section.lines]
        if line and is_verbatim(text, line)
    }
    return bool(holding) and holding <= flagged
