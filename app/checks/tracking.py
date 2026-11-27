"""Step 6 · Check the draft: tracking on every link (FR-21).

Code adds `utm_source`, `utm_medium` and `utm_campaign` to the button's link and to every link written in the text.
The values come from the caller, who reads them from configuration. A link keeps its own query parameters and its
fragment; a UTM parameter it already had is replaced, so tracking twice gives the same link.
"""

from __future__ import annotations

import re
from urllib.parse import urlencode, urlsplit

from ..contracts import Draft, DraftPart

UTM_KEYS = ("utm_source", "utm_medium", "utm_campaign")
_LINK = re.compile(r"https?://[^\s<>\"']+")
_TRAILING = ".,;:!?)]}"  # punctuation that ends a sentence, not a link


def tracked_url(url: str, *, source: str, medium: str, campaign: str) -> str:
    """The link with the three UTM parameters; an empty link stays empty."""
    if not url:
        return url
    parts = urlsplit(url)
    kept = [piece for piece in parts.query.split("&") if piece and piece.split("=", 1)[0] not in UTM_KEYS]
    utm = urlencode(dict(zip(UTM_KEYS, (source, medium, campaign), strict=True)))
    return parts._replace(query="&".join([*kept, utm])).geturl()


def add_tracking(draft: Draft, *, source: str, medium: str, campaign: str) -> Draft:
    """A copy of the draft whose button link and text links all carry the UTM parameters; the draft given is not
    changed."""
    values = {"source": source, "medium": medium, "campaign": campaign}

    def track_text(text: str) -> str:
        def track(match: re.Match[str]) -> str:
            link = match.group(0)
            bare = link.rstrip(_TRAILING)
            return tracked_url(bare, **values) + link[len(bare) :]

        return _LINK.sub(track, text)

    def track_part(part: DraftPart) -> DraftPart:
        return part.model_copy(update={"text": track_text(part.text)})

    return draft.model_copy(
        update={
            "subject": track_part(draft.subject),
            "preview": track_part(draft.preview),
            "greeting": track_text(draft.greeting),
            "body": [track_part(sentence) for sentence in draft.body],
            "cta": track_part(draft.cta),
            "cta_url": tracked_url(draft.cta_url, **values),
            "sign_off": track_text(draft.sign_off),
        }
    )
