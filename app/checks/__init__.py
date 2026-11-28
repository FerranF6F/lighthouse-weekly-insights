"""Step 6 · Check the draft: the deterministic checker (FR-13 references, FR-15 to FR-19, FR-20 re-check, FR-21).

Plain code, no model. `check_draft` returns every check of a draft; `add_tracking` puts UTM parameters on its links.
The second read (FR-33) builds its checks with the same pieces, so that its ids follow the same rule: `make_check`,
the parts of a draft (`cited_parts`, `reading_order`), `find_span` and the brief's owner (`brief_name_and_owner`).
"""

from .checker import brief_name_and_owner, check_draft
from .parts import cited_parts, find_span, make_check, reading_order
from .tracking import add_tracking

__all__ = [
    "add_tracking",
    "brief_name_and_owner",
    "check_draft",
    "cited_parts",
    "find_span",
    "make_check",
    "reading_order",
]
