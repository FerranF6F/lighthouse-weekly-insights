"""The Weekly Insights app: angles with the first draft, repair, second read, and the pipeline that runs every
step (FR-12, FR-13, FR-14, FR-25, FR-33, FR-34).

`write_draft` proposes the angles and writes the first draft; `draft_for_angle` drafts another angle the owner picks;
both repair a red draft once and end with the second read. `second_read` runs on its own too, for a draft the owner
edited or one given as a file.
"""

from .draft import draft_for_angle, write_draft
from .second_read import second_read

__all__ = ["draft_for_angle", "second_read", "write_draft"]
