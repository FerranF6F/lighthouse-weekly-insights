"""Step 7 · The review screen: where the week's files come from (FR-01, FR-22).

The owner uploads the week's files or picks one of the configured sample folders. Uploads are saved in a new folder
under the data folder, never in the repository, and a later run (with the roles the owner picked, or the audience)
names that folder again by its reference. A reference is "sample:<folder name>" or "upload:<32 hex characters>", so
a request can only ever point at a configured sample folder or at an upload.
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path, PureWindowsPath

from ..config import Settings

UPLOADS = "uploads"
MAX_FILES = 30  # files in one upload
MAX_FILE_BYTES = 20 * 1024 * 1024  # 20 MB for each file
_UPLOAD = re.compile(r"upload:([0-9a-f]{32})")
_NOT_IN_A_NAME = re.compile(r'[:*?"<>|\x00-\x1f]')  # what Windows does not allow in a file name; ":" names a drive


class UploadTooLargeError(ValueError):
    """An upload over the limits: too many files, or a file too large."""


def sample_folders(settings: Settings) -> list[dict[str, str]]:
    """The configured sample folders that exist, by reference and name."""
    existing = [folder for folder in settings.sample_folders if folder.is_dir()]
    return [{"ref": f"sample:{folder.name}", "name": folder.name} for folder in existing]


def save_upload(files: list[tuple[str, bytes]], settings: Settings) -> str:
    """Save the uploaded files, given as (file name, content), in a new folder under the data folder, and return its
    reference. Only the last part of each name is kept, and a name Windows could read as another place (a drive, a
    character it does not allow) is refused, so no file lands outside that folder. Two files with the same name are
    refused too, as one would silently replace the other. Every name is checked before anything is written. Raises
    ValueError, in plain words, for a name that is refused, and UploadTooLargeError for an upload over the limits."""
    if len(files) > MAX_FILES:
        raise UploadTooLargeError(f"You uploaded {len(files)} files; upload at most {MAX_FILES} files at once.")
    for name, content in files:
        if len(content) > MAX_FILE_BYTES:
            raise UploadTooLargeError(
                f'The file "{name}" is larger than {MAX_FILE_BYTES / 1024 / 1024:g} MB, the most one file may be. '
                "Upload a smaller copy of it."
            )
    folder_id = uuid.uuid4().hex
    folder = settings.data_dir / UPLOADS / folder_id
    names = [_file_name(name, folder) for name, _ in files]
    seen: set[str] = set()
    for name in names:
        if name.casefold() in seen:  # Windows does not tell "Brief.docx" from "brief.docx"
            raise ValueError(
                f'Two of the uploaded files are named "{name}". Keep one, or rename the other, and upload again.'
            )
        seen.add(name.casefold())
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


def _file_name(name: str, folder: Path) -> str:
    """The file name without any folder before it ("/" or "\\"), checked to stay in the folder once written there.
    Raises ValueError when the name holds a character Windows does not allow, or when nothing usable is left."""
    if _NOT_IN_A_NAME.search(name):
        raise ValueError(
            f'The file name "{name}" holds a character a file name cannot have (such as : ? * | < > or a quote). '
            "Rename the file and upload the files again."
        )
    base = PureWindowsPath(name).name  # takes both separators away
    if base in {"", ".", ".."} or (folder / base).resolve().parent != folder.resolve():
        raise ValueError(f'The file name "{name}" cannot be used. Rename the file and upload the files again.')
    return base
