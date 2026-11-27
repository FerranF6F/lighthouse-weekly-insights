"""Step 1's entry: the week's files, read from one folder and given their roles (FR-01).

Also what the pipeline needs around the roles: the owner's choice when code is not sure, the files left out as not
email assets, and the stop before drafting when the brief, the rules or the blog post is missing.
"""

from __future__ import annotations

from pathlib import Path

from ..contracts import Asset, AssetRole, IgnoredItem, IgnoredKind
from .readers import read_asset
from .roles import ROLE_NAMES, detect_role

REQUIRED_ROLES = (AssetRole.BRIEF, AssetRole.RULES, AssetRole.BLOG_POST)  # the run cannot draft without them
ONE_PER_RUN = (AssetRole.BRIEF, AssetRole.RULES, AssetRole.BLOG_POST, AssetRole.PREVIOUS_EMAIL)


class MissingAssetsError(Exception):
    """The brief, the rules or the blog post is missing or not confirmed, so the run stops before drafting. The
    message says what to do, in plain words; `roles` lists what is missing."""

    def __init__(self, roles: list[AssetRole], message: str) -> None:
        super().__init__(message)
        self.roles = roles


def read_assets(folder: Path) -> list[Asset]:
    """Every file directly in the folder, read and given a role, in file-name order. Subfolders are not read."""
    assets = [detect_role(read_asset(path)) for path in sorted(folder.iterdir()) if path.is_file()]
    return [_unsure_if_another_has_its_role(asset, assets) for asset in assets]


def override_role(asset: Asset, role: AssetRole) -> Asset:
    """The asset with the role its owner picked, which code then treats as sure (the CLI flag and the UI call it)."""
    if role is AssetRole.UNKNOWN:
        raise ValueError("The owner picks a role for the file; unknown is not one.")
    reason = f"The owner picked this role: {ROLE_NAMES[role]}."
    return asset.model_copy(update={"role": role, "role_confident": True, "role_reason": reason})


def ignored_assets(assets: list[Asset]) -> list[IgnoredItem]:
    """The files the run leaves out because they are not email assets, each with its reason."""
    return [
        IgnoredItem(kind=IgnoredKind.NOT_EMAIL_ASSET, ref=asset.file_name, reason=asset.role_reason)
        for asset in assets
        if asset.role is AssetRole.NOT_EMAIL_ASSET
    ]


def require_assets(assets: list[Asset]) -> None:
    """Stop before drafting, with a clear message, unless a brief, rules and a blog post are each confirmed: found
    by code for sure, or picked by the owner. Raises MissingAssetsError."""
    missing = [role for role in REQUIRED_ROLES if not any(a.role is role and a.role_confident for a in assets)]
    if missing:
        what_to_do = " ".join(_what_to_do(role, assets) for role in missing)
        raise MissingAssetsError(missing, f"The run stopped before drafting. {what_to_do}")


def _unsure_if_another_has_its_role(asset: Asset, assets: list[Asset]) -> Asset:
    """A run uses one brief, one rules document, one blog post and one previous email. When code is sure of the
    same one of these roles for two files, it cannot tell which one the run should use, so the owner picks."""
    others = [
        other.file_name for other in assets if other is not asset and other.role is asset.role and other.role_confident
    ]
    if asset.role not in ONE_PER_RUN or not asset.role_confident or not others:
        return asset
    reason = (
        f"{asset.role_reason} But {', '.join(others)} also looks like {ROLE_NAMES[asset.role]}: pick the one to use."
    )
    return asset.model_copy(update={"role_confident": False, "role_reason": reason})


def _what_to_do(role: AssetRole, assets: list[Asset]) -> str:
    """What the owner can do about one missing role: confirm a file code is not sure about, or add the file."""
    name = ROLE_NAMES[role]
    unsure = [asset.file_name for asset in assets if asset.role is role and not asset.role_confident]
    if unsure:
        return f"It needs {name}: confirm which of these files it is, as code is not sure: {', '.join(unsure)}."
    left_out = [asset.file_name for asset in assets if asset.role in (AssetRole.UNKNOWN, AssetRole.NOT_EMAIL_ASSET)]
    hint = f" If one of these files holds it, pick its role: {', '.join(left_out)}." if left_out else ""
    return f"It needs {name}, and none was found: add it to the folder.{hint}"
