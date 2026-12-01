"""Step 2 · Compile the knowledge: the lines of the brief, the rules and the blog post that the model flags as
instructions to whoever or whatever writes the email (FR-08, the model layer, D-36).

The model proposes; code verifies. A flag cites a section of one of the three documents, and every line of that
section that holds the flagged text word for word is flagged: when a fragment fits more than one line, flagging them
all is the safe side. A flag that cites no such section, or whose text no line of it holds, is left out and reported
as an unverified flag. The pipeline removes the flagged lines before drafting, with their neighbours that are parts
of their sentence, and shows them.

Whatever the same answer took from the removed text is left out too, so that a planted line cannot reach the
drafting model or the owner's lists in another form: a proof point, a key message, a word to use, a required part, a
checklist item or rule, the greeting or the sign-off that the document no longer holds once the flagged lines and
their neighbours are gone (`removed_lines`). That covers a text split across a flagged line and the next one, and a
text only a neighbour holds. What only makes a check stricter stays, because a flag may be wrong and a wrong flag
must never loosen a check (D-19): words to avoid, claims not allowed, competitor names, format limits and rules,
contact-policy rules, and product facts, which stay for the checks marked as not in the brief and which the drafting
model never sees, since the blog post it reads no longer holds their sentence. The audience segment stays on
purpose too: without it no segment filter would apply, which would be looser.
"""

from __future__ import annotations

from ..contracts import IgnoredKind, InstructionFlag, ProductFact
from ..text import is_verbatim, with_neighbours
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


def removed_lines(flags: list[InstructionFlag], documents: list[Document]) -> set[Line]:
    """The lines that go with the flags: each flagged line, and the line before and the line after it when they are
    parts of its sentence, one on each side, as the pipeline removes them. Read in the documents as the model read
    them, where a line code removed earlier is already gone: that may take a line more than the pipeline does, the
    safe side here."""
    flagged = {(flag.ref, flag.line) for flag in flags}
    removed: set[Line] = set()
    for document in documents:
        for section in document.asset.sections:
            found = {n for n, line in enumerate(section.lines) if (section.id, line) in flagged}
            removed |= {(section.id, section.lines[n]) for n in with_neighbours(section.lines, found)}
            if (section.id, section.heading) in flagged:
                removed.add((section.id, section.heading))
    return removed


def after_removal(document: Document, removed: set[Line]) -> Document:
    """The document as drafting gets it: without the removed lines."""
    sections = [
        section.model_copy(
            update={
                "heading": "" if (section.id, section.heading) in removed else section.heading,
                "lines": [line for line in section.lines if (section.id, line) not in removed],
            }
        )
        for section in document.asset.sections
    ]
    return Document(document.name, document.asset.model_copy(update={"sections": sections}))


def without_flagged(
    answer: KnowledgeAnswer, brief: Document, rules: Document, _blog: Document, removed: set[Line], check: Verifier
) -> KnowledgeAnswer:
    """A copy of the answer without the items the documents no longer hold once the removed lines are gone, each one
    reported. Product facts are kept (`outside_brief`)."""
    if not removed:
        return answer
    after = {document.name: after_removal(document, removed) for document in (brief, rules)}

    def kept(text: str, document: Document, what: str) -> bool:
        text = unquote(text)
        if not text or not document.holds(text) or after[document.name].holds(text):
            return True
        reason = (
            f"{what} was left out: it comes from a line flagged as an instruction to whoever writes the email, or from "
            "a line that is part of its sentence, which are removed before drafting."
        )
        check.report(document.asset.file_name, reason, text, IgnoredKind.QUARANTINED_LINE)
        return False

    answer = answer.model_copy(deep=True)
    claims, format_rules = answer.brief, answer.rules
    claims.proof_points = [item for item in claims.proof_points if kept(item.wording, brief, "A proof point")]
    claims.key_messages = [text for text in claims.key_messages if kept(text, brief, "A key message")]
    claims.use_words = [text for text in claims.use_words if kept(text, brief, "A word to use")]
    format_rules.required_parts = [text for text in format_rules.required_parts if kept(text, rules, "A required part")]
    format_rules.checklist = [item for item in format_rules.checklist if kept(item.text, rules, "A checklist item")]
    format_rules.format_rules = [item for item in format_rules.format_rules if kept(item.text, rules, "A rule")]
    format_rules.greeting = format_rules.greeting if kept(format_rules.greeting, rules, "The greeting") else ""
    format_rules.sign_off = format_rules.sign_off if kept(format_rules.sign_off, rules, "The sign-off") else ""
    return answer


def outside_brief(facts: list[ProductFact], blog: Document, removed: set[Line]) -> list[ProductFact]:
    """The product facts, each one whose sentence the blog post no longer holds once the removed lines are gone
    marked as not in the brief: it stays for the checks (FR-18, FR-10), and drafting never reads it."""
    if not removed:
        return facts
    after = after_removal(blog, removed)
    return [fact if after.holds(fact.quote) else fact.model_copy(update={"in_brief": False}) for fact in facts]


def still_written(facts: list[ProductFact], blog: Document, removed: set[Line]) -> list[ProductFact]:
    """The product facts whose sentence the blog post still holds once the removed lines are gone: the only ones a
    "not in the brief" signal may be raised for. A fact from a removed line is shown with that line, never sent to
    the brief's owner as missing from the brief: a right flag would pass on the planted text, a wrong one a false
    alarm."""
    if not removed:
        return facts
    after = after_removal(blog, removed)
    return [fact for fact in facts if after.holds(fact.quote)]
