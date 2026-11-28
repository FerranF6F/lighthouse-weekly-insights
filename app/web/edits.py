"""Step 7 · The review screen: the owner's edits to the draft (FR-20, FR-23, FR-24, FR-34).

The screen sends only the texts of the parts. The draft is rebuilt here from the generated one, so the sources each
part cites, the angle and the button's link always come from the run, never from the browser. Comparing the owner's
draft with the generated one gives the edits that approval records; the sentence a check is about, with its sources,
is what an approval request carries.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from ..contracts import Check, Draft, OwnerEdit


class DraftTexts(BaseModel):
    """The text of every part of the draft, as the owner left it on the screen."""

    model_config = ConfigDict(extra="forbid")

    subject: str
    preview: str
    greeting: str
    body: list[str]
    cta: str
    sign_off: str


def owner_draft(generated: Draft, texts: DraftTexts) -> Draft:
    """The generated draft with the owner's texts. The owner edits sentences; adding or removing one is not part of
    the review, so a different number of body sentences raises ValueError."""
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


def draft_texts(draft: Draft) -> DraftTexts:
    """The texts of a draft, as the screen shows them."""
    return DraftTexts(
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
