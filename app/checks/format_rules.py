"""Step 6 · Check the draft: format (FR-15), every limit read from the rules document (FR-03).

A limit the rules do not set (None, or an empty greeting or sign-off) is not checked. Body words are the words of the
body sentences: between the greeting and the sign-off, without the button. A proof point counts as used when the draft
keeps its approved wording verbatim, whatever the parts declare. A button whose first word is not a verb code knows is
a warning for a person, never green. Two warnings need no rule of the document and block nothing (D-50): a body
sentence that does not end with a full stop, a question mark or an exclamation mark, closing quotes or brackets
allowed, may be cut off; and a button with no link exports as plain text.
"""

from __future__ import annotations

import re
import unicodedata

from ..contracts import Check, CheckStatus, Draft, FormatRules, ProofPoint
from ..text import is_verbatim, normalise, word_count
from .parts import Part, cited_parts, claim_name, make_check, traced, visible, whole_draft

GREEN, WARNING, RED = CheckStatus.GREEN, CheckStatus.WARNING, CheckStatus.RED
EN_DASH = chr(0x2013)
FIRST_EMOJI = 0x2600  # emoji are "other symbols" from this code point up; arrows, (c) and (tm) come before it

# Imperative verbs that open a button in English. A button that starts with any other word is a warning, not a red:
# the list cannot hold every verb.
BUTTON_VERBS = frozenset({
    "access", "activate", "apply", "ask", "book", "browse", "build", "buy", "call", "chat", "check", "choose",
    "claim", "compare", "connect", "contact", "continue", "create", "discover", "download", "enable", "explore",
    "find", "follow", "get", "give", "go", "join", "keep", "learn", "let", "make", "meet", "open", "order", "plan",
    "read", "register", "request", "reserve", "review", "save", "schedule", "see", "set", "share", "shop", "show",
    "sign", "start", "subscribe", "switch", "take", "talk", "tell", "try", "turn", "unlock", "upgrade", "use",
    "view", "visit", "watch",
})  # fmt: skip


def check_format(draft: Draft, rules: FormatRules, proof_points: list[ProofPoint]) -> list[Check]:
    """Every format rule the rules document sets, on the subject, the preview, the greeting, the sign-off, the body
    and the button. `proof_points` are the register's, to count the ones the draft uses."""
    parts = cited_parts(draft)
    subject, preview, button = parts[0], parts[1], parts[-1]
    return [
        *_length(subject, rules.subject_max_chars, "subject"),
        *_capitals(subject, rules.subject_allows_all_caps),
        *_emoji(subject, rules.subject_max_emoji),
        *_length(preview, rules.preview_max_chars, "preview"),
        *_repeats_subject(preview, subject, rules.preview_may_repeat_subject),
        *_fixed_line(Part("greeting", draft.greeting), rules.greeting, "greeting"),
        *_fixed_line(Part("sign_off", draft.sign_off), rules.sign_off, "sign-off"),
        *_body_words(draft, rules.body_min_words, rules.body_max_words),
        *_proof_points(draft, rules.proof_points_required, proof_points),
        *_button(button, rules.cta_starts_with_verb),
        *_unfinished(parts[2:-1]),
        *_no_link(button, draft.cta_url),
    ]


def _length(part: Part, limit: int | None, label: str) -> list[Check]:
    if limit is None:
        return []
    count = len(" ".join(part.text.split()))  # characters as the inbox shows them: only runs of spaces collapse
    if count <= limit:
        return [make_check(part, "FR-15", f"{label} length", GREEN, part.text, f"{count}/{limit} characters.")]
    reason = f"The {label} has {count} characters; the rules allow {limit} at most."  # over a limit: never one
    return [make_check(part, "FR-15", f"{label} length", RED, part.text, reason, f"Shorten the {label}.")]


def _capitals(subject: Part, allowed: bool) -> list[Check]:
    """All caps is red. A word of four or more capital letters may be an acronym or may be shouting: code cannot tell,
    so it is a warning for a person ("check the capitals")."""
    if allowed:
        return []
    letters = [c for c in subject.text if c.isalpha()]
    if len(letters) > 1 and all(c.isupper() for c in letters):
        reason = "The subject is written in capitals; the rules do not allow all caps."
        next_step = "Write the subject in normal case."
        return [make_check(subject, "FR-15", "all caps", RED, subject.text, reason, next_step)]
    shown, kept = visible(subject.text)  # an invisible character cannot split a word in capitals
    shouting = [m for m in re.finditer(r"[^\W\d_]{4,}", shown) if m.group(0).isupper()]
    return [
        make_check(
            subject,
            "FR-15",
            "word in capitals",
            WARNING,
            traced(subject.text, kept, m.start(), m.end())[0],
            f'"{m.group(0)}" is written in capitals, and the rules do not allow all caps: the app cannot tell an '
            "acronym from shouting.",
            f'Check the capitals: write "{m.group(0)}" in normal case, unless it is an acronym.',
        )
        for m in shouting
    ]


def _emoji(subject: Part, limit: int | None) -> list[Check]:
    if limit is None:
        return []
    emoji = [c for c in subject.text if ord(c) >= FIRST_EMOJI and unicodedata.category(c) == "So"]
    if len(emoji) <= limit:
        return []
    reason = f"The subject has {len(emoji)} emoji; the rules allow {limit} at most."
    return [make_check(subject, "FR-15", "emoji", RED, "".join(emoji), reason, "Remove emoji from the subject.")]


def _repeats_subject(preview: Part, subject: Part, allowed: bool) -> list[Check]:
    if allowed or not is_verbatim(subject.text, preview.text):
        return []
    reason = "The preview repeats the subject; the rules ask for a preview that adds something new."
    return [make_check(preview, "FR-15", "repeats subject", RED, subject.text, reason, "Rewrite the preview.")]


def _fixed_line(part: Part, expected: str, label: str) -> list[Check]:
    """The greeting and the sign-off must be the rules' own text, after turning line breaks into spaces and
    ignoring a final period."""
    if not expected:
        return []
    if normalise(part.text).removesuffix(".") == normalise(expected).removesuffix("."):
        return [make_check(part, "FR-15", label, GREEN, part.text, f"The {label} matches the rules.")]
    reason = f'The {label} is not the one the rules give: "{expected}".'
    return [make_check(part, "FR-15", label, RED, part.text, reason, f"Use the {label} from the rules.")]


def _body_words(draft: Draft, minimum: int | None, maximum: int | None) -> list[Check]:
    if minimum is None and maximum is None:
        return []
    count = sum(word_count(sentence.text) for sentence in draft.body)
    if minimum is not None and maximum is not None:
        wanted = f"{minimum}{EN_DASH}{maximum}"
    else:
        wanted = f"at least {minimum}" if minimum is not None else f"at most {maximum}"
    too_few = minimum is not None and count < minimum
    too_many = maximum is not None and count > maximum
    whole = whole_draft(draft)
    if not too_few and not too_many:
        return [make_check(whole, "FR-15", "body words", GREEN, "", f"{_words(count)} ({wanted}).")]
    reason = f"The body has {_words(count)}; the rules ask for {wanted}."
    next_step = "Shorten the body." if too_many else "Add to the body."
    return [make_check(whole, "FR-15", "body words", RED, "", reason, next_step)]


def _words(count: int) -> str:
    return f"{count} word" if count == 1 else f"{count} words"


def _proof_points(draft: Draft, required: int | None, proof_points: list[ProofPoint]) -> list[Check]:
    """The register's proof points whose approved wording the draft keeps verbatim, its final period aside (the same
    test FR-16 uses for green), counted once each. Declaring an id does not count: a part can cite a proof point
    without using it, or use one without citing it. The check quotes nothing from the draft: it names the proof points
    it counted in its reason, so its span stays empty."""
    if required is None:
        return []
    parts = cited_parts(draft)
    used = [
        claim_name(place)  # the brief's proof point 1, by its place, never by its id
        for place, pp in enumerate(proof_points, 1)
        if any(is_verbatim(pp.wording.strip().removesuffix("."), part.text) for part in parts)
    ]
    count, names = len(used), ", ".join(used)
    whole = whole_draft(draft)
    plural = "proof point" if count == 1 else "proof points"
    if count == required:
        reason = f"{count} {plural}, as the rules ask: {names}." if names else "No proof point, as the rules ask."
        return [make_check(whole, "FR-15", "proof points", GREEN, "", reason)]
    reason = f"The draft uses {count} {plural}" + (f": {names}" if names else "") + f"; the rules ask for {required}."
    next_step = "Keep only the strongest proof point." if count > required else "Add an approved proof point."
    return [make_check(whole, "FR-15", "proof points", RED, "", reason, next_step)]


SENTENCE_END = re.compile(r"[.?!][\"'\u2019\u201d\u00bb)\]]*\s*$")  # closing quotes or brackets may follow


def _unfinished(body: list[Part]) -> list[Check]:
    """A warning on each body sentence that does not end like a sentence, as a cut-off one would not (D-50). Only
    body sentences: the subject, the preview, the greeting, the button and the sign-off need no full stop."""
    checks = []
    for part in body:
        shown = visible(part.text)[0].strip()
        if shown and not SENTENCE_END.search(shown):
            reason = f"Sentence {(part.index or 0) + 1} does not end like a sentence: check that it is complete."
            checks.append(make_check(part, "FR-15", "sentence end", WARNING, "", reason))
    return checks


def _no_link(button: Part, link: str) -> list[Check]:
    """A warning when the button has no link: the export would show it as plain text (D-50)."""
    if link.strip():
        return []
    reason = "The button has no link, so it exports as plain text: start the week again with its link."
    return [make_check(button, "FR-15", "button link", WARNING, "", reason)]


def _button(button: Part, starts_with_verb: bool) -> list[Check]:
    shown, kept = visible(button.text)
    word = re.search(r"[^\W_]+(?:'[^\W_]+)?", shown)
    if word is None:
        return [make_check(button, "FR-15", "button", RED, button.text, "The button has no text.", "Write a button.")]
    if not starts_with_verb:
        return []
    first = traced(button.text, kept, word.start(), word.end())[0]
    if word.group(0).casefold() in BUTTON_VERBS:
        return [make_check(button, "FR-15", "button", GREEN, first, f'The button starts with the verb "{first}".')]
    reason = f'The rules ask for a button that starts with a verb, and the app does not know "{first}" as one.'
    next_step = "Please check that the button starts with a verb."
    return [make_check(button, "FR-15", "button", WARNING, first, reason, next_step)]
