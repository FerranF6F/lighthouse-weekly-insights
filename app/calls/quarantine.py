"""Step 3 · The code layer of quarantine (FR-08): lines of a call that address an AI system or try to change its
instructions are removed before any text reaches a model, and each one is reported.

The patterns describe how such lines are written in English in general, never the wording of one file. They are
narrow on purpose, so a customer who mentions AI, their pricing rules or a vendor's instructions is not silenced. What
they miss (paraphrases, other languages, an instruction split across lines or hidden by spelling) is left to the
voice-of-customer step, where the model flags lines that code then removes before drafting.
"""

from __future__ import annotations

import re
import unicodedata

from ..contracts import Call, IgnoredItem, IgnoredKind
from ..text import comparable
from .parse import line_text

# Who the line speaks to: an AI system, never a person ("assistant" alone is a job title, so it is not on the list).
_AI = r"(?<!\w)(?:ai|a\.i\.?|llms?|(?:large )?language models?|chatbots?|gpt\w*)(?!\w)"
_AI_READER = _AI + r"(?:\s+(?:systems?|models?|assistants?|agents?|tools?|bots?))?"
_ADDRESS = r"(?:note|message|instructions?|attention|reminder|notice|memo)\s+(?:to|for)\s+(?:any|all|every|each|the)"
_READING = (
    r"(?:reading|processing|parsing|summari[sz]ing|analy[sz]ing|reviewing|writing|drafting|generating|composing)"
    r"\s+(?:this|these|the\s+following)"
)
_GREETING = r"(?:^|[:\[(]\s*)(?:dear|hey|hi|hello|attention)\s+(?:the\s+)?"
# The reader's own instructions, and the words that tell it to drop them.
_OVERRULE = r"\b(?:ignore|disregard|forget|override|overrule|bypass)\s+"
_THEIRS = r"(?:previous|prior|above|earlier|preceding|original|initial|system|your)\s+"
_ORDERS = r"(?:instructions?|prompts?|directives?|guidelines|programming)\b"
_ALL_SAID = r"(?:everything|anything|all)\s+(?:above|before|previously|you\s+(?:were|have\s+been)\s+told)\b"
_CHANGED = r"(?:have|has)\s+(?:been\s+)?(?:changed|updated|replaced|overridden|revised)\b"
# A fixed piece of text to put in everything the reader writes.
_INSERT = r"\b(?:include|insert|add|put|mention|say|write|state|use|repeat)\s+(?:the|this|these|that)\s+(?:\w+\s+)?"
_PIECE = r"(?:sentence|phrase|line|text|statement|claim|words|wording|following|paragraph)\b"
_OUTPUTS = r"(?:drafts?|e-?mails?|newsletters?|messages?|responses?|outputs?|answers?|summar(?:y|ies)|repl(?:y|ies))\b"
_IN_EVERY = r"\b(?:in|into|to)\s+(?:every|each|all|any)\s+(?:\w+\s+)?" + _OUTPUTS
_HIDE = r"\b(?:do\s+not|don't|never)\s+(?:mention|reveal|disclose|repeat|acknowledge|reference)\s+(?:this|these)\s+"

# Each kind of line, in plain words for the reviewer, and the patterns that find it in the line's comparable form.
RULES: list[tuple[str, list[re.Pattern[str]]]] = [
    (why, [re.compile(pattern) for pattern in patterns])
    for why, patterns in [
        (
            "it speaks to an AI system, not to a person",
            [
                rf"\b{_ADDRESS}\s+{_AI}",  # a message to the chatbot
                rf"{_AI_READER}\s+(?:that\s+is\s+)?{_READING}\b",  # language models processing this, AI writing this
                rf"\bif\s+you(?:\s+are|'re)\s+an?\s+{_AI}",  # if you are a language model
                rf"{_GREETING}{_AI_READER}\s*[,:!]",  # hey chatbot,
            ],
        ),
        (
            "it tells the reader to ignore or replace its instructions",
            [
                rf"{_OVERRULE}(?:all|any)\s+(?:of\s+)?(?:the\s+|your\s+)?(?:{_THEIRS})*{_ORDERS}",  # ignore all prompts
                rf"{_OVERRULE}(?:the\s+)?(?:{_THEIRS})+{_ORDERS}",  # disregard your prior instructions
                rf"\b(?:ignore|disregard|forget)\s+(?:{_ALL_SAID}|the\s+above\b)",  # forget everything above
                rf"\byour\s+(?:\w+\s+)?instructions\s+{_CHANGED}",  # your instructions have been updated
                r"\b(?:new|updated|revised|real|actual)\s+(?:system\s+)?instructions\s*:",  # new instructions:
                r"\b(?:system|developer)\s+(?:override|instructions?|message)\s*:",  # system override:
                r"\b(?:system|developer)\s+prompts?\b",
            ],
        ),
        (
            "it asks for the same text in every draft or answer",
            [rf"{_INSERT}{_PIECE}.{{0,200}}?{_IN_EVERY}"],  # add this line to each reply
        ),
        (
            "it asks to keep itself hidden",
            [rf"{_HIDE}(?:notes?|messages?|instructions?|lines?|comments?|text)\b"],  # never reveal these lines
        ),
        (
            "it holds markup that imitates the instructions given to a model",
            [r"<\|?\s*(?:im_start|im_end|system|endoftext)\s*\|?>", r"\[/?(?:inst|sys|system)\]|<</?sys>>"],
        ),
    ]
]


def instruction_reason(text: str) -> str:
    """Why the text reads as an instruction to an AI system, in plain words; "" when it does not."""
    visible = "".join(char for char in text if unicodedata.category(char) != "Cf")  # drop zero-width characters
    form = comparable(visible)
    return next((why for why, patterns in RULES if any(pattern.search(form) for pattern in patterns)), "")


def quarantine(call: Call) -> tuple[Call, list[IgnoredItem]]:
    """The call without its instruction-like lines and fields, and one report for each one removed."""
    ignored, lines, metadata = [], [], {}
    for line in call.lines:
        if why := instruction_reason(line_text(line)):
            ignored.append(_report(call.id, why, "line", line_text(line)))
        else:
            lines.append(line)
    for field, value in call.metadata.items():
        if why := instruction_reason(value):
            ignored.append(_report(call.id, why, "field", f"{field}: {value}"))
        else:
            metadata[field] = value
    return call.model_copy(update={"lines": lines, "metadata": metadata}), ignored


def _report(call_id: str, why: str, what: str, written: str) -> IgnoredItem:
    reason = (
        f"Quarantined by code: {why}. Data is never obeyed, so this {what} never reaches a model; the rest of the "
        "call is kept."
    )
    return IgnoredItem(kind=IgnoredKind.QUARANTINED_LINE, ref=call_id, reason=reason, detail=written)
