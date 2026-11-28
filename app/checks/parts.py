"""Step 6 · Check the draft: the parts a check points at, the text a check is about, and how a check gets its id
(FR-13, FR-20).

A check's id is a hash of its requirement, the rule that made it, the part, the body index, the part's full text and
the span. Any edit to a part gives its checks new ids, so an approval given to a check id stops covering a sentence
once it is edited (FR-20, `CheckResult.blocking`). Two identical sentences still get different ids: the index differs.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass

from ..contracts import Check, CheckStatus, Draft, DraftPart, DraftPartName
from ..text import comparable, is_verbatim


@dataclass(frozen=True)
class Part:
    """One place in the draft: the subject, the preview, the greeting, a body sentence, the button, the sign-off, or
    the whole draft. `cited` holds every id the part cites, source ids first, without repeats."""

    name: DraftPartName
    text: str
    index: int | None = None
    cited: tuple[str, ...] = ()
    proof_point_ids: tuple[str, ...] = ()


def part_of(name: DraftPartName, draft_part: DraftPart, index: int | None = None) -> Part:
    cited = tuple(dict.fromkeys([*draft_part.source_ids, *draft_part.proof_point_ids]))
    return Part(name, draft_part.text, index, cited, tuple(dict.fromkeys(draft_part.proof_point_ids)))


def cited_parts(draft: Draft) -> list[Part]:
    """The parts that cite sources, in reading order: subject, preview, body sentences and the button."""
    body = [part_of("body", sentence, index) for index, sentence in enumerate(draft.body)]
    return [part_of("subject", draft.subject), part_of("preview", draft.preview), *body, part_of("cta", draft.cta)]


def reading_order(draft: Draft) -> list[Part]:
    """Every part with text, in reading order: the cited parts, plus the greeting and the sign-off, which cite
    nothing."""
    subject, preview, *body, button = cited_parts(draft)
    return [subject, preview, Part("greeting", draft.greeting), *body, button, Part("sign_off", draft.sign_off)]


def whole_draft(draft: Draft) -> Part:
    """The draft as one part, for checks about the draft as a whole: any edit anywhere gives them new ids."""
    return Part("draft", "\n".join(part.text for part in reading_order(draft)))


def _loose(text: str) -> str:
    return comparable(text).replace("-", " ")


def find_span(fragment: str, text: str, *, loose: bool = False, endings: bool = False) -> str:
    """The fragment as the text writes it, or "" when the text does not hold it, as whole words. `app.text.is_verbatim`
    decides whether it is there. With `loose`, a hyphen and a space count as the same ("cutting edge", "cutting-edge").
    With `endings`, the last word may also take an English ending: "-s", "-es", "-ed" or "-ing", with a final "e"
    dropped before "-ed" and "-ing" ("skyrocketing" for "skyrocket", "leveraged" for "leverage").

    To recover the spelling, the text is folded one character at a time, the same way, remembering where each folded
    character comes from."""
    fold: Callable[[str], str] = _loose if loose else comparable
    wanted = fold(fragment)
    if not wanted:
        return ""
    pattern = re.escape(wanted)
    if endings and wanted[-1].isalpha():
        dropped_e = f"|{re.escape(wanted[:-1])}(?:ed|ing)" if wanted.endswith("e") else ""
        pattern = f"(?:{pattern}(?:s|es|ed|ing)?{dropped_e})"
    start = r"(?<!\w)" if re.match(r"\w", wanted) else ""  # whole words, as is_verbatim matches them
    end = r"(?!\w)" if re.match(r"\w", wanted[-1]) else ""
    whole_words = re.compile(start + pattern + end)
    if endings:
        if not whole_words.search(" ".join(fold(text).split())):  # a quick look before the slow pass below
            return ""
    elif not is_verbatim(wanted, fold(text)):
        return ""
    folded: list[str] = []
    origin: list[int] = []
    for position, char in enumerate(text):
        piece = fold(char) or " "  # whitespace folds to nothing: it stands for one space
        if piece == " " and folded and folded[-1] == " ":
            continue
        folded.extend(piece)
        origin.extend([position] * len(piece))
    match = whole_words.search("".join(folded))
    if match is None:
        return "" if endings else fragment.strip()
    return text[origin[match.start()] : origin[match.end() - 1] + 1]


def make_check(
    part: Part,
    requirement: str,
    rule: str,
    status: CheckStatus,
    span: str,
    reason: str,
    next_step: str = "",
    approver: str = "",
) -> Check:
    """A check on one part. `rule` names what was checked (for example "subject length"), so that two checks on the
    same span of the same part, such as a part's length and its capitals, still get different ids."""
    key = "\x1f".join([requirement, rule, part.name, str(part.index), part.text, span])
    return Check(
        id=hashlib.sha256(key.encode("utf-8")).hexdigest()[:16],
        requirement=requirement,
        status=status,
        part=part.name,
        index=part.index,
        span=span,
        reason=reason,
        next_step=next_step,
        approver=approver,
    )
