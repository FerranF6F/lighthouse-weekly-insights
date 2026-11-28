"""Step 7 · The review screen: where the week's files come from (FR-01, FR-22).

The owner uploads the week's files or picks one of the configured sample folders. Uploads are saved in a new folder
under the data folder, never in the repository, and a later run (with the roles the owner picked, or the audience)
names that folder again by its reference. A reference is "sample:<folder name>" or "upload:<32 hex characters>", so
a request can only ever point at a configured sample folder or at an upload.
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path, PurePosixPath

from ..config import Settings

UPLOADS = "uploads"
_UPLOAD = re.compile(r"upload:([0-9a-f]{32})")


def sample_folders(settings: Settings) -> list[dict[str, str]]:
    """The configured sample folders that exist, by reference and name."""
    existing = [folder for folder in settings.sample_folders if folder.is_dir()]
    return [{"ref": f"sample:{folder.name}", "name": folder.name} for folder in existing]


def save_upload(files: list[tuple[str, bytes]], settings: Settings) -> str:
    """Save the uploaded files, given as (file name, content), in a new folder under the data folder, and return its
    reference. Only the last part of each name is kept, so a name cannot place a file anywhere else."""
    names = [_file_name(name) for name, _ in files]
    folder_id = uuid.uuid4().hex
    folder = settings.data_dir / UPLOADS / folder_id
    folder.mkdir(parents=True)
    for name, (_, content) in zip(names, files, strict=True):
        (folder / name).write_bytes(content)
    return f"upload:{folder_id}"


def resolve(ref: str, settings: Settings) -> Path:
    """The folder a reference names. Raises ValueError for anything else."""
    upload = _UPLOAD.fullmatch(ref)
    if upload:
        folder = settings.data_dir / UPLOADS / upload.group(1)
        if folder.is_dir():
            return folder
    for folder in settings.sample_folders:
        if ref == f"sample:{folder.name}" and folder.is_dir():
            return folder
    raise ValueError("These files are no longer available. Upload the week's files or pick a sample folder again.")


def _file_name(name: str) -> str:
    """The file name without any folder before it; raises ValueError when nothing usable is left."""
    base = PurePosixPath(name.replace("\\", "/")).name
    if base in {"", ".", ".."}:
        raise ValueError("One of the uploaded files has no name. Rename it and upload the files again.")
    return base
