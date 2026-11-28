"""Step 1 · Read the assets: docx and xlsx readers and asset role detection (FR-01).

The pipeline calls `read_assets(folder)`; the owner's choice of a role goes through `override_role`; files that are
not email assets are reported by `ignored_assets`; `require_assets` stops the run before drafting when the brief,
the rules or the blog post is missing. Nothing here uses the model.
"""

from .assets import AssetsNotReadyError, ignored_assets, override_role, read_assets, require_assets

__all__ = ["AssetsNotReadyError", "ignored_assets", "override_role", "read_assets", "require_assets"]
