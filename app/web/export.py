"""Step 7 · The review screen: the HubSpot-ready export of an approved draft (FR-21, FR-23).

The export holds the three fields HubSpot asks for: the subject, the preview text and the HTML body. Every link
carries the UTM parameters from configuration (`app.checks.add_tracking`). Every text is escaped, so whatever a part
says is shown as text and never runs as HTML. The button wears the brand's primary colour, read from the brand file
when the export is made (NFR-07, D-38), with its label in bold at 19 px, as the brand sets its buttons: white on the
brand's orange is large text there, which passes WCAG AA.
"""

from __future__ import annotations

from html import escape

from pydantic import BaseModel

from ..checks import add_tracking
from ..config import Settings
from ..contracts import Draft
from .pages import brand_colour

DEFAULT_BUTTON = "#1f4e8c"  # when the brand file gives no primary colour
BUTTON_STYLE = (
    "display:inline-block;padding:12px 20px;background:{colour};color:#ffffff;text-decoration:none;"
    "border-radius:4px;font-size:19px;font-weight:700"
)


class HubSpotExport(BaseModel):
    """What the owner pastes into HubSpot."""

    subject: str
    preview: str
    html: str


def hubspot_export(draft: Draft, settings: Settings) -> HubSpotExport:
    """The approved draft with tracked links, as subject, preview and an HTML body: the greeting, one paragraph per
    body sentence, the button and the sign-off. A sentence the owner emptied is left out."""
    tracked = add_tracking(
        draft, source=settings.utm_source, medium=settings.utm_medium, campaign=settings.utm_campaign
    )
    blocks = [_paragraph(tracked.greeting)]
    blocks += [_paragraph(sentence.text) for sentence in tracked.body]
    blocks += [_button(tracked.cta.text, tracked.cta_url), _paragraph(tracked.sign_off)]
    return HubSpotExport(
        subject=tracked.subject.text,
        preview=tracked.preview.text,
        html="\n".join(block for block in blocks if block),
    )


def preview_html(html: str) -> str:
    """The export's body for a preview that never navigates (D-43). Its only link is the button `_button` writes
    (every other text is escaped), so that link keeps its look and shows its address as a tooltip, without an href:
    a click goes nowhere. The page shows it in a frame that runs nothing."""
    return html.replace('<a href="', '<a title="Opens ')


def _paragraph(text: str) -> str:
    """One paragraph; a line break in the text stays a line break. Empty text gives nothing."""
    lines = [escape(line.strip(), quote=False) for line in text.strip().splitlines()]
    return f"<p>{'<br>'.join(lines)}</p>" if lines else ""


def _button(text: str, url: str) -> str:
    """The call to action as a link styled as a button; without a link it is plain bold text."""
    if not text.strip():
        return ""
    label = escape(text.strip(), quote=False)
    if not url:
        return f"<p><strong>{label}</strong></p>"
    style = BUTTON_STYLE.format(colour=brand_colour("primary", DEFAULT_BUTTON))  # a colour, checked as one
    return f'<p><a href="{escape(url, quote=True)}" style="{style}">{label}</a></p>'
