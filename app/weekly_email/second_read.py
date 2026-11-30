"""Step 6 · Check the draft: the second read (FR-33).

Patterns in code cannot catch every claim: "your bookings will go up" promises a result without a word a pattern
knows. After the final draft, one request reads it against the claims register and lists the sentences that
promise, compare, state a result or a product fact the register does not cover, or make a claim the brief forbids
that code does not check. Code keeps a flag only when its sentence is verbatim in the draft, and turns each one into
an amber claim for the brief's owner. A line label copied from the email, quotes or a final punctuation mark do not
hide a flag, and a flag that joins sentences or lines counts for each one the draft holds. The second read can only
add checks: it never sees or removes the checker's. `claim_check` builds a flag's amber claim, here and wherever a
flag is kept after an edit.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..checks import brief_name_and_owner, find_span, make_check, reading_order
from ..checks.parts import Part
from ..contracts import Check, CheckStatus, ClaimFlag, Draft, IgnoredItem, IgnoredKind, Knowledge
from ..llm import LLMClient, LLMRequest
from ..llm.data import DATA_RULE
from ..text import is_verbatim, normalise
from . import render

STEP = "second_read"
RULE = "second read"  # the rule its checks are made with: part of every check id (app.checks.make_check)
KIND_NAMES = {"promise": "promise", "comparison": "comparison", "result": "result", "product_fact": "product fact"}
# Where a flag that joins several sentences or lines may be cut: after a sentence end, at a line break, before a label.
PIECES = re.compile(rf"(?<=[.!?])\s+|\s*\n\s*|\s+(?={render.LABELS})", re.IGNORECASE)

INSTRUCTIONS = "\n\n".join(
    [
        "You check a marketing email before it is sent. The data holds claims_register, what the company's brief "
        "approves: proof points with their qualifiers, key messages, and the claims that are not allowed. It also "
        "holds email, the draft, one part per line.",
        "List every sentence of the email that does any of these:\n"
        "- promises or guarantees an outcome, in any words;\n"
        "- compares the product, or its users, with something else;\n"
        "- states a result or an improvement, with or without a number;\n"
        "- states what the product does or will do, when no proof point or key message says it;\n"
        "- uses an approved proof point without its whole qualifier, or with a qualifier that limits it less;\n"
        "- makes a claim that the register does not allow, or one like it.",
        "Leave out a sentence that only repeats an approved proof point with its qualifier, or an approved key "
        "message. Copy each sentence exactly as the email writes it, one sentence per flag. Choose the kind that fits "
        "best and say in one short line what the sentence claims and why the register does not cover it; for a claim "
        "that is not allowed, name the rule. If no sentence needs a flag, return an empty list.",
        DATA_RULE,
    ]
)


class FlaggedSentence(BaseModel):
    """One sentence the second read flags."""

    model_config = ConfigDict(str_strip_whitespace=True)

    sentence: str = Field(description="The sentence, copied exactly as the email writes it.")
    kind: Literal["promise", "comparison", "result", "product_fact"]
    reason: str = Field(description="One short line: what the sentence claims and why the register does not cover it.")


class SecondReadAnswer(BaseModel):
    """What the model returns: the flagged sentences, possibly none."""

    flags: list[FlaggedSentence]


def second_read(
    client: LLMClient, draft: Draft, knowledge: Knowledge
) -> tuple[list[Check], list[ClaimFlag], list[IgnoredItem]]:
    """The amber checks the second read adds, the flags behind them, and the flags dropped because their sentence is
    not in the draft. A sentence found in two parts is flagged in both."""
    data = "\n\n".join([render.register(knowledge.claims), render.email(draft)])
    answer = client.ask(LLMRequest(STEP, INSTRUCTIONS, data, SecondReadAnswer)).value
    parts = reading_order(draft)
    checks: dict[str, Check] = {}
    flags: list[ClaimFlag] = []
    ignored: list[IgnoredItem] = []
    for flagged in answer.flags:
        text = _clean(flagged.sentence)
        whole = any(is_verbatim(text, part.text) for part in parts)
        pieces = [] if whole else [piece for piece in map(_clean, PIECES.split(flagged.sentence)) if piece]
        for sentence in pieces or [text]:
            places = [part for part in parts if is_verbatim(sentence, part.text)]
            if not places:
                reason = "The model pointed to a sentence that is not in the draft, so its flag was not used."
                detail = flagged.sentence if sentence == text else sentence
                ignored.append(IgnoredItem(kind=IgnoredKind.UNVERIFIED_FLAG, ref=STEP, reason=reason, detail=detail))
            for part in places:
                span = find_span(sentence, part.text)
                flag = ClaimFlag(
                    part=part.name, index=part.index, sentence=span, kind=flagged.kind, reason=flagged.reason
                )
                flags.append(flag)
                check = claim_check(part, flag, knowledge)
                checks.setdefault(check.id, check)  # the same sentence flagged twice is one claim to approve
    return list(checks.values()), flags, ignored


def claim_check(part: Part, flag: ClaimFlag, knowledge: Knowledge) -> Check:
    """The amber claim a flag makes on the part that holds its sentence, for the brief's owner to approve (FR-20,
    FR-33). Its id follows the part's text, so an edit anywhere in the part asks for the approval again."""
    owner = brief_name_and_owner(knowledge)[1]
    reason = f"The AI flags this sentence: {flag.reason}"  # its kind stays in the flag: the model may misname it
    next_step = (
        f"Ask {owner or 'the owner of the brief'} to approve this sentence, or rewrite it so that it claims only what "
        "the brief approves."
    )
    return make_check(part, "FR-33", RULE, CheckStatus.AMBER, flag.sentence, reason, next_step, owner)


def _clean(flagged: str) -> str:
    """A flagged sentence as the draft may hold it: normalised (typographic quotes become straight ones), without the
    line label of the email block ("body sentence 3:"), quotes around it or a final ".", "!" or "?"."""
    return render.LABEL.sub("", normalise(flagged).strip("\"' ")).strip("\"' .!?")
