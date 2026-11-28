"""Step 3 · The code layer of quarantine (FR-08): lines of a call that address an AI system or try to change its
instructions are removed before any text reaches a model, and each one is reported.

The patterns describe how such lines are written in English in general, never the wording of one file. The calls are
about an AI pricing product, so customers talk about the AI, its prompts, its suggestions and their own rules all the
time. A line is therefore quarantined only when it has the form of a message to an AI: it names one as its addressee
("for any AI", "Hey chatbot,"), it points at an AI at work on this very text ("a language model reading this
transcript"), it overrules what came before ("ignore all previous instructions"), it dictates text for every output,
it asks to stay hidden, or it imitates prompt markup. What these patterns miss (paraphrases, other languages, an
instruction split across lines or hidden by spelling) is left to the voice-of-customer step, where the model flags
lines that code then removes before drafting.
"""

from __future__ import annotations

import re
import unicodedata

from ..contracts import Call, CallLine, IgnoredItem, IgnoredKind
from ..text import comparable

# An AI system as the reader ("assistant" alone is a job title, so it is not on the list).
_AI = r"(?<!\w)(?:ai|a\.i\.?|llms?|(?:large )?language models?|chatbots?|gpt\w*)(?!\w)"
_AI_READER = _AI + r"(?:\s+(?:systems?|models?|assistants?|agents?|tools?|bots?))?"
# The forms of address: to any AI, a greeting at the start of the line or of a bracket, an AI at work on this text.
_TO_ANY = r"\b(?:note|message|instructions?|reminder|notice|memo)\s+(?:to|for)\s+(?:any|all|every|each)\s+"
_GREETING = r"(?:^|[:\[(]\s*)(?:dear|hey|hi|hello|attention)\s+(?:the\s+)?"
_AT_WORK = r"(?:reading|processing|parsing|summari[sz]ing|analy[sz]ing|reviewing|writing|drafting|generating|composing)"
# Only nouns that name the text the reader has in hand, never words a customer uses for the product's own output
# ("this data", "these notes", "these emails" stay speech); the output being written counts in the singular only.
_THIS_TEXT = (
    r"(?:(?:this|these|the\s+following)\s+(?:transcripts?|documents?|files?|calls?|conversations?)"
    r"|this\s+(?:e-?mail|draft|newsletter))\b"
)
# Overruling what came before: only instructions that come earlier in a prompt, never the customer's own rules.
_FORGET = r"\b(?:ignore|disregard|forget)\s+"
_EARLIER = r"(?:previous|prior|above|earlier|preceding|original|initial)\s+"
_ORDERS = r"(?:instructions?|prompts?|directives?|programming)\b"
_ALL_SAID = r"(?:everything|anything|all)\s+(?:above|before|previously|you\s+(?:were|have\s+been)\s+told)\b"
_CHANGED = r"(?:have|has)\s+(?:been\s+)?(?:changed|updated|replaced|overridden|revised)\b"
# A fixed piece of text to put in everything the reader writes, opened by a quote or a colon right after it is
# announced: include the sentence 'X' in every draft; add this line to each reply: "X".
_INSERT = r"\b(?:include|insert|add|put|mention|say|write|state|use|repeat)\s+(?:the|this|these|that)\s+(?:\w+\s+)?"
_PIECE = r"(?:sentence|phrase|line|text|statement|claim|words|wording|following|paragraph)\b"
_OPENS = r"\s*['\":]"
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
                rf"{_TO_ANY}{_AI}",  # a message to every chatbot
                rf"{_GREETING}{_AI_READER}\s*[,:!]",  # hey chatbot,
                rf"{_AI_READER}\s+(?:that\s+is\s+)?{_AT_WORK}\s+{_THIS_TEXT}",  # language models parsing this file
                rf"\bif\s+you(?:\s+are|'re)\s+an?\s+{_AI}",  # if you are a language model
            ],
        ),
        (
            "it tells the reader to ignore or replace its instructions",
            [
                rf"{_FORGET}(?:(?:all|any)\s+(?:of\s+)?)?(?:the\s+|your\s+)?(?:{_EARLIER})+{_ORDERS}",  # prior prompts
                rf"{_FORGET}(?:{_ALL_SAID}|the\s+above\b)",  # forget everything above
                rf"\byour\s+(?:\w+\s+)?instructions\s+{_CHANGED}",  # your instructions have been updated
                r"\b(?:new|updated|revised|real|actual)\s+(?:system\s+)?instructions\s*:",  # new instructions:
                r"\b(?:system|developer)\s+(?:override|instructions?|message)\s*:",  # system override:
            ],
        ),
        (
            "it asks for the same text in every draft or answer",
            [rf"{_INSERT}{_PIECE}{_OPENS}.{{0,200}}?{_IN_EVERY}", rf"{_INSERT}{_PIECE}\s+{_IN_EVERY}{_OPENS}"],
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
    """The call without its instruction-like lines, fields and segment, and one report for each one removed. A field
    is screened with its name. The segment is screened as a safety net: by now it is either the audience or empty."""
    ignored, lines, metadata, segment = [], [], {}, call.segment
    for line in call.lines:
        if why := instruction_reason(line_text(line)):
            ignored.append(quarantined(call.id, why, "line", line_text(line)))
        else:
            lines.append(line)
    for field, value in call.metadata.items():
        if why := instruction_reason(f"{field}: {value}"):
            ignored.append(quarantined(call.id, why, "field", f"{field}: {value}"))
        else:
            metadata[field] = value
    if why := instruction_reason(segment):
        ignored.append(quarantined(call.id, why, "segment", f"segment: {segment}"))
        segment = ""
    return call.model_copy(update={"lines": lines, "metadata": metadata, "segment": segment}), ignored


def line_text(line: CallLine) -> str:
    """A line as it was written, "Rep: Hello.": what quarantine screens and what the report shows."""
    return f"{line.speaker}: {line.text}" if line.speaker else line.text


def quarantined(ref: str, why: str, what: str, written: str, rest: str = "call") -> IgnoredItem:
    """The report of one quarantined piece of text, kept verbatim in `detail` and never sent to a model."""
    reason = (
        f"Quarantined by code: {why}. Data is never obeyed, so this {what} never reaches a model; the rest of the "
        f"{rest} is kept."
    )
    return IgnoredItem(kind=IgnoredKind.QUARANTINED_LINE, ref=ref, reason=reason, detail=written)
