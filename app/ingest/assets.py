"""Step 1's entry: the week's files, read from one folder and given their roles (FR-01).

Also what the pipeline needs around the roles: the owner's choice when code is not sure, the files left out as not
email assets, and the stop before drafting when the brief, the rules or the blog post is missing, or when two files
are confirmed for a role the run uses once.
"""

from __future__ import annotations

from pathlib import Path

from ..contracts import Asset, AssetRole, IgnoredItem, IgnoredKind
from .readers import read_asset
from .roles import ROLE_NAMES, detect_role

REQUIRED_ROLES = (AssetRole.BRIEF, AssetRole.RULES, AssetRole.BLOG_POST)  # the run cannot draft without them
ONE_PER_RUN = (AssetRole.BRIEF, AssetRole.RULES, AssetRole.BLOG_POST, AssetRole.PREVIOUS_EMAIL)


class AssetsNotReadyError(Exception):
    """The brief, the rules or the blog post is missing or not confirmed, or a role the run uses once is confirmed
    for two files, so the run stops before drafting. The message says what to do, in plain words; `roles` lists
    the roles that stop it."""

    def __init__(self, roles: list[AssetRole], message: str) -> None:
        super().__init__(message)
        self.roles = roles


def read_assets(folder: Path) -> list[Asset]:
    """Every file directly in the folder, read and given a role, in file-name order. Subfolders are not read."""
    assets = [detect_role(read_asset(path)) for path in sorted(folder.iterdir()) if path.is_file()]
    return [_unsure_if_another_has_its_role(asset, assets) for asset in assets]


def override_role(asset: Asset, role: AssetRole) -> Asset:
    """The asset with the role its owner picked, which code then treats as sure (the CLI flag and the UI call it).
    A file nothing could be read from can only be set aside: as a brief it would give the run an empty brief. One
    already set aside keeps its reason, which says why it could not be read and what to do."""
    if role is AssetRole.UNKNOWN:
        raise ValueError("The owner picks a role for the file; unknown is not one.")
    if not _has_content(asset):
        if role is not AssetRole.NOT_EMAIL_ASSET:
            raise ValueError(
                f"Nothing could be read from {asset.file_name}, so it cannot be used as {ROLE_NAMES[role]}."
            )
        if asset.role is AssetRole.NOT_EMAIL_ASSET:
            return asset
    reason = f"The owner picked this role: {ROLE_NAMES[role]}."
    return asset.model_copy(update={"role": role, "role_confident": True, "role_reason": reason})


def ignored_assets(assets: list[Asset]) -> list[IgnoredItem]:
    """The files the run leaves out as not email assets, each with its reason. A file nothing could be read from is
    reported as unreadable, because a person must check what it holds; a file that was read and shows no sign of an
    email asset is reported as not an email asset."""
    return [
        IgnoredItem(
            kind=IgnoredKind.NOT_EMAIL_ASSET if _has_content(asset) else IgnoredKind.UNREADABLE,
            ref=asset.file_name,
            reason=asset.role_reason,
        )
        for asset in assets
        if asset.role is AssetRole.NOT_EMAIL_ASSET
    ]


def require_assets(assets: list[Asset]) -> None:
    """Stop before drafting, with a clear message, unless a brief, rules and a blog post are each confirmed (found
    by code for sure, or picked by the owner) and no role the run uses once is confirmed for two files. Raises
    AssetsNotReadyError."""
    missing = [role for role in REQUIRED_ROLES if not _confirmed(assets, role)]
    doubled = [role for role in ONE_PER_RUN if len(_confirmed(assets, role)) > 1]
    if missing or doubled:
        raise AssetsNotReadyError(missing + doubled, _stop_message(missing, doubled, assets))


def _unsure_if_another_has_its_role(asset: Asset, assets: list[Asset]) -> Asset:
    """A run uses one brief, one rules document, one blog post and one previous email. When code is sure of one of
    these roles for a file and another file looks like it too, even unsure (for example a newer brief whose headings
    changed), code cannot tell which one the run should use, so the owner picks."""
    others = [other.file_name for other in assets if other is not asset and other.role is asset.role]
    if asset.role not in ONE_PER_RUN or not asset.role_confident or not others:
        return asset
    reason = (
        f"{asset.role_reason} But {', '.join(others)} also looks like {ROLE_NAMES[asset.role]}: pick the one to use."
    )
    return asset.model_copy(update={"role_confident": False, "role_reason": reason})


def _confirmed(assets: list[Asset], role: AssetRole) -> list[str]:
    return [asset.file_name for asset in assets if asset.role is role and asset.role_confident]


def _has_content(asset: Asset) -> bool:
    return bool(asset.sections or asset.rows)


def _stop_message(missing: list[AssetRole], doubled: list[AssetRole], assets: list[Asset]) -> str:
    """What stops the run and what the owner can do about it: confirm or pick a role for a file code is not sure
    about, re-save a file that could not be read, add a missing file, or keep one of two confirmed files."""
    sentences = ["The run stopped before drafting."]
    for role in missing:
        proposed = [asset.file_name for asset in assets if asset.role is role and not asset.role_confident]
        if proposed:
            files = ", ".join(proposed)
            sentences.append(f"It needs {ROLE_NAMES[role]}: confirm which file it is, as the app is not sure: {files}.")
        else:
            sentences.append(f"It needs {ROLE_NAMES[role]}, and none was found.")
    for role in doubled:
        files = ", ".join(_confirmed(assets, role))
        sentences.append(
            f"It uses one file as {ROLE_NAMES[role]}, but these are all confirmed as one: {files}. Keep one."
        )
    if missing:
        proposed_for_missing = {asset.file_name for asset in assets if asset.role in missing}
        unsure = [
            asset.file_name
            for asset in assets
            if not asset.role_confident and _has_content(asset) and asset.file_name not in proposed_for_missing
        ]
        unread = [asset.file_name for asset in assets if not _has_content(asset)]
        if unsure:
            files = ", ".join(unsure)
            sentences.append(
                f"The app is not sure about these files; if one is a missing file, pick its role: {files}."
            )
        if unread:
            files = ", ".join(unread)
            sentences.append(
                f"These files could not be read or are empty: {files}. If one is a missing file, save it as .docx or"
                " .xlsx and add it again."
            )
        sentences.append("Otherwise, add the missing file to the folder.")
    return " ".join(sentences)
