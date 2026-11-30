"""Step 7 · The review screen: the owner's edits to the draft (FR-20, FR-23, FR-24, FR-34).

The screen sends only the texts of the parts. The draft is rebuilt here from the generated one, so the sources each
part cites, the angle and the button's link always come from the run, never from the browser. The texts name the
draft they were written on (its angle and a fingerprint of its generated texts), so texts written on an earlier draft
of the run are refused instead of being checked against sources the owner never saw. Comparing the owner's
draft with the generated one gives the edits that approval records; the sentence a check is about, with its sources,
is what an approval request carries.
"""

from __future__ import annotations

import hashlib

from pydantic import BaseModel, ConfigDict

from ..contracts import Check, Draft, OwnerEdit


class DraftTexts(BaseModel):
    """The text of every part of the draft, as the owner left it on the screen, and the draft it was written on."""

    model_config = ConfigDict(extra="forbid")

    angle_id: str  # the angle of the draft the screen showed
    draft_key: str  # `draft_key` of the draft the screen showed
    subject: str
    preview: str
    greeting: str
    body: list[str]
    cta: str
    sign_off: str


class StaleDraftError(ValueError):
    """Texts written on another draft of the run than the stored one."""


def draft_key(draft: Draft) -> str:
    """A fingerprint of a generated draft's texts: a new draft of the run, even for the same angle, has another."""
    parts = [draft.subject.text, draft.preview.text, draft.greeting, *(s.text for s in draft.body), draft.cta.text]
    return hashlib.sha256("\x1f".join([*parts, draft.sign_off]).encode("utf-8")).hexdigest()[:16]


def owner_draft(generated: Draft, texts: DraftTexts) -> Draft:
    """The generated draft with the owner's texts. Raises StaleDraftError when the texts were written on another
    draft of the run. The owner edits sentences; adding or removing one is not part of the review, so a different
    number of body sentences raises ValueError."""
    if texts.angle_id != generated.angle_id or texts.draft_key != draft_key(generated):
        raise StaleDraftError(
            "This draft changed since the page showed it, for example because another angle was drafted. "
            "Reload the page to see the current draft; your last edits were not used."
        )
    if len(texts.body) != len(generated.body):
        raise ValueError(
            f"The draft has {len(generated.body)} body sentences and the edit sent {len(texts.body)}. "
            "Reload the page and edit again."
        )
    return generated.model_copy(
        update={
            "subject": generated.subject.model_copy(update={"text": texts.subject}),
            "preview": generated.preview.model_copy(update={"text": texts.preview}),
            "greeting": texts.greeting,
            "body": [
                sentence.model_copy(update={"text": text})
                for sentence, text in zip(generated.body, texts.body, strict=True)
            ],
            "cta": generated.cta.model_copy(update={"text": texts.cta}),
            "sign_off": texts.sign_off,
        }
    )


def approved_draft(generated: Draft, edits: list[OwnerEdit]) -> Draft:
    """The draft as it was approved: the generated one with each part the owner changed, as the run record keeps
    the changes (`owner_edits`). Its export is the one approval gave (D-43)."""
    texts = draft_texts(generated).model_dump()
    for edit in edits:
        if edit.part == "body" and edit.index is not None:
            texts["body"][edit.index] = edit.after
        else:
            texts[edit.part] = edit.after
    return owner_draft(generated, DraftTexts(**texts))


def draft_texts(draft: Draft) -> DraftTexts:
    """The texts of a draft, as the screen shows them."""
    return DraftTexts(
        angle_id=draft.angle_id,
        draft_key=draft_key(draft),
        subject=draft.subject.text,
        preview=draft.preview.text,
        greeting=draft.greeting,
        body=[sentence.text for sentence in draft.body],
        cta=draft.cta.text,
        sign_off=draft.sign_off,
    )


def sentence_of(draft: Draft, check: Check) -> tuple[str, list[str]]:
    """The exact text of the part a check is about, and the sources that part cites (FR-24). The greeting and the
    sign-off cite nothing; a check on the whole draft is about its span."""
    if check.part == "body" and check.index is not None and 0 <= check.index < len(draft.body):
        part = draft.body[check.index]
    elif check.part in ("subject", "preview", "cta"):
        part = getattr(draft, check.part)
    elif check.part in ("greeting", "sign_off"):
        return getattr(draft, check.part), []
    else:
        return check.span, []
    return part.text, list(dict.fromkeys([*part.source_ids, *part.proof_point_ids]))


def owner_edits(generated: Draft, approved: Draft) -> list[OwnerEdit]:
    """Each part whose text the owner changed, in reading order, with its text before and after."""
    before, after = draft_texts(generated), draft_texts(approved)
    edits = [
        OwnerEdit(part=name, before=getattr(before, name), after=getattr(after, name))
        for name in ("subject", "preview", "greeting")
        if getattr(before, name) != getattr(after, name)
    ]
    edits += [
        OwnerEdit(part="body", index=index, before=old, after=new)
        for index, (old, new) in enumerate(zip(before.body, after.body, strict=True))
        if old != new
    ]
    edits += [
        OwnerEdit(part=name, before=getattr(before, name), after=getattr(after, name))
        for name in ("cta", "sign_off")
        if getattr(before, name) != getattr(after, name)
    ]
    return edits
