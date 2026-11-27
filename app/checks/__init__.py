"""Step 6 · Check the draft: the deterministic checker (FR-13 references, FR-15 to FR-19, FR-20 re-check).

Plain code, no model. `check_draft` returns every check of a draft.
"""

from .checker import check_draft

__all__ = ["check_draft"]
