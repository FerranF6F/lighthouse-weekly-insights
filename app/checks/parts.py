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
from ..text import comparable, is_verbatim, normalise

FRACTION_SLASH = chr(0x2044)  # what NFKC writes inside a fraction sign: the half sign becomes "1", this, "2"


def visible(text: str) -> tuple[str, list[int]]:
    """The text as `app.text` reads it, one character at a time: invisible characters dropped (zero-width spaces, soft
    hyphens) and compatibility forms folded (a full-width percent sign reads "%", the half sign "1/2"), so that neither
    can hide a number or a phrase from a pattern. With it, for each character, its position in the text, so that what
    a pattern finds can be traced back to the text as written. Spaces stay as they are."""
    shown: list[str] = []
    kept: list[int] = []
    for position, char in enumerate(text):
        piece = char if char.isascii() or char.isspace() else normalise(char).replace(FRACTION_SLASH, "/")
        shown.extend(piece)
        kept.extend([position] * len(piece))
    return "".join(shown), kept


def traced(text: str, kept: list[int], start: int, end: int) -> tuple[str, int, int]:
    """What the text writes between two positions of its visible form, with its positions in the text."""
    first, last = kept[start], kept[end - 1] + 1
    return text[first:last], first, last


@dataclass(frozen=True)
class Part:
    """One place in the draft: the subject, the preview, the greeting, a body sentence, the button, the sign-off, or
    the whole draft. `cited` holds every id the part cites, source ids first, without repeats."""

    name: DraftPartName
    text: str
    index: int | None = None
    cited: tuple[str, ...] = ()


def part_of(name: DraftPartName, draft_part: DraftPart, index: int | None = None) -> Part:
    cited = tuple(dict.fromkeys([*draft_part.source_ids, *draft_part.proof_point_ids]))
    return Part(name, draft_part.text, index, cited)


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
    decides whether it is there. With `loose`, a hyphen, a space and nothing count as the same between two words
    ("cutting edge", "cutting-edge", "cuttingedge").
    With `endings`, the last word may also take an English ending: "-s", "-es", "-ed" or "-ing", with a final "e"
    dropped before "-ed" and "-ing" ("skyrocketing" for "skyrocket", "leveraged" for "leverage")."""
    held, places = _search(fragment, text, loose, endings)
    if places:
        return text[places[0][0] : places[0][1]]
    return fragment.strip() if held else ""  # held, but its spelling could not be traced back: still a check


def occurrences(fragment: str, text: str) -> list[tuple[int, int]]:
    """Every place where the text holds the fragment verbatim, as whole words, as (start, end) positions in the text.
    Where no position can be traced back, there is none: a green that depends on it is never given."""
    return _search(fragment, text, loose=False, endings=False)[1]


def _search(fragment: str, text: str, loose: bool, endings: bool) -> tuple[bool, list[tuple[int, int]]]:
    """Whether the text holds the fragment, and where. The text is folded one character at a time, the same way as
    `app.text` folds it, remembering where each folded character comes from."""
    fold: Callable[[str], str] = _loose if loose else comparable
    wanted = fold(fragment)
    if not wanted:
        return False, []

    def literal(words: str) -> str:  # loose: the space between two words may be missing ("cuttingedge")
        return " ?".join(map(re.escape, words.split(" "))) if loose else re.escape(words)

    pattern = literal(wanted)
    if endings and wanted[-1].isalpha():
        dropped_e = f"|{literal(wanted[:-1])}(?:ed|ing)" if wanted.endswith("e") else ""
        pattern = f"(?:{pattern}(?:s|es|ed|ing)?{dropped_e})"
    start = r"(?<!\w)" if re.match(r"\w", wanted) else ""  # whole words, as is_verbatim matches them
    end = r"(?!\w)" if re.match(r"\w", wanted[-1]) else ""
    whole_words = re.compile(start + pattern + end)
    if loose or endings:
        held = bool(whole_words.search(" ".join(fold(text).split())))
    else:
        held = is_verbatim(wanted, fold(text))
    if not held:  # a quick look before the slow pass below
        return False, []
    folded: list[str] = []
    origin: list[int] = []
    for position, char in enumerate(text):
        piece = fold(char)
        if not piece:  # whitespace stands for one space; an invisible character that app.text drops is skipped
            piece = " " if char.isspace() else ""
        if piece == " " and folded and folded[-1] == " ":
            continue
        folded.extend(piece)
        origin.extend([position] * len(piece))
    found = "".join(folded)
    return True, [(origin[m.start()], origin[m.end() - 1] + 1) for m in whole_words.finditer(found)]


def claim_name(place: int, kind: str = "proof point") -> str:
    """How a reason names a claim of the brief: by its place in the brief ("the brief's proof point 2"), never by the
    id code gives it (NFR-07)."""
    return f"the brief's {kind} {place}"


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
