"""Step 2 · Compile the knowledge: how code checks what the model copied (FR-02, FR-03, FR-04, FR-31).

Every text the model returns must be word for word in the document it comes from (constitution, principle 9). A
text that is not is left out and reported, with its reason, so the reviewer sees it (principle 4).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property

from ..contracts import Asset, IgnoredItem, IgnoredKind, Section
from ..text import comparable, is_verbatim

_QUOTES = "\"'" + "".join(map(chr, (0x2018, 0x2019, 0x201C, 0x201D, 0x00AB, 0x00BB)))  # straight, curly, angle


def section_text(section: Section) -> str:
    """A section as one text, its heading first."""
    return "\n".join([section.heading, *section.lines] if section.heading else section.lines)


@dataclass(frozen=True)
class Document:
    """One of the three documents the step reads, and how reasons name it ("brief", "rules", "blog post")."""

    name: str
    asset: Asset

    @cached_property
    def text(self) -> str:
        return "\n\n".join(section_text(section) for section in self.asset.sections)

    def holds(self, text: str) -> bool:
        """Whether one section holds the text word for word: a text stitched across two sections is not copied."""
        return self.section_holding(text) is not None

    def section_holding(self, text: str) -> Section | None:
        """The first section that holds the text word for word."""
        return next((s for s in self.asset.sections if is_verbatim(text, section_text(s))), None)

    def only(self, section: Section) -> Document:
        """The same document reduced to one of its sections, to check a text against that section alone."""
        return Document(f"{self.name} section", self.asset.model_copy(update={"sections": [section]}))

    @cached_property
    def lines(self) -> list[str]:
        """Every heading and line, one by one."""
        return [line for section in self.asset.sections for line in [section.heading, *section.lines] if line]

    def position(self, text: str) -> int:
        """Where the text first appears, to put items in the document's order."""
        return comparable(self.text).find(comparable(text))


def unquote(text: str) -> str:
    """The text without the quotation marks that only surround it: a brief quotes its approved wording, and the
    marks are not part of it. Inner quotation marks stay ('"You" not "guests"' keeps its marks)."""
    text = text.strip()
    inner = text[1:-1]
    if len(text) >= 2 and text[0] in _QUOTES and text[-1] in _QUOTES and not any(q in inner for q in _QUOTES):
        return inner.strip()
    return text


def unique(texts: list[str]) -> list[str]:
    """The texts once each, compared as app.text compares them, in their first order."""
    kept: list[str] = []
    seen: set[str] = set()
    for text in texts:
        if comparable(text) not in seen:
            seen.add(comparable(text))
            kept.append(text)
    return kept


@dataclass
class Verifier:
    """Checks copied texts against their documents and keeps the report of what was left out."""

    ignored: list[IgnoredItem] = field(default_factory=list)

    def report(self, ref: str, reason: str, detail: str, kind: IgnoredKind = IgnoredKind.UNVERIFIED_EXTRACTION) -> None:
        """Unverified by default; a duplicate, or a verified text code cannot decide (a date it cannot read), says
        so with its own kind."""
        self.ignored.append(IgnoredItem(kind=kind, ref=ref, reason=reason, detail=detail))

    def one(self, text: str, document: Document, what: str) -> str:
        """The text, unquoted, when the document holds it word for word; otherwise "" and the drop is reported. An
        empty text means the model found nothing, which is not a drop."""
        text = unquote(text)
        if not text or document.holds(text):
            return text
        reason = f"{what} is not word for word in the {document.name}, so it was left out."
        self.report(document.asset.file_name, reason, text)
        return ""

    def copied(self, texts: list[str], document: Document, what: str) -> list[str]:
        """The texts the document holds word for word, once each; the others are reported."""
        return unique([kept for text in texts if (kept := self.one(text, document, what))])
