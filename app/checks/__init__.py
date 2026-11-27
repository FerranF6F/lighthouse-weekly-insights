"""Step 6 · Check the draft: the deterministic checker (FR-13 references, FR-15 to FR-19, FR-20 re-check, FR-21).

Plain code, no model. `check_draft` returns every check of a draft; `add_tracking` puts UTM parameters on its links.
"""

from .checker import check_draft
from .tracking import add_tracking, tracked_url

__all__ = ["add_tracking", "check_draft", "tracked_url"]
