"""Step 6 · Check the draft: tracking on every link (FR-21).

Code adds `utm_source`, `utm_medium` and `utm_campaign` to the button's link and to every link written in the text
("https://..." or "www..."). The values come from the caller, who reads them from configuration. A link keeps its
own query parameters and its fragment; a UTM parameter it already had, in any case, is replaced, so tracking twice
gives the same link. A link that cannot be parsed is left as it is.
"""

from __future__ import annotations

import re
from urllib.parse import urlencode, urlsplit

from ..contracts import Draft, DraftPart

UTM_KEYS = ("utm_source", "utm_medium", "utm_campaign")
_LINK = re.compile(r"(?:https?://|(?<![\w./@])www\.)[^\s<>\"']+", re.IGNORECASE)
_TRAILING = ".,;:!?)]}"  # punctuation that ends a sentence, not a link


def add_tracking(draft: Draft, *, source: str, medium: str, campaign: str) -> Draft:
    """A copy of the draft whose button link and text links all carry the UTM parameters; the draft given is not
    changed."""
    utm = urlencode(dict(zip(UTM_KEYS, (source, medium, campaign), strict=True)))

    def track_text(text: str) -> str:
        def track(match: re.Match[str]) -> str:
            link = match.group(0)
            bare = link.rstrip(_TRAILING)
            return _tracked(bare, utm) + link[len(bare) :]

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
            "cta_url": _tracked(draft.cta_url, utm),
            "sign_off": track_text(draft.sign_off),
        }
    )


def _tracked(url: str, utm: str) -> str:
    """The link with the UTM query added; an empty link, or one that cannot be parsed, stays as it is."""
    if not url:
        return url
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    kept = [piece for piece in parts.query.split("&") if piece and piece.split("=", 1)[0].lower() not in UTM_KEYS]
    return parts._replace(query="&".join([*kept, utm])).geturl()
