"""Step 7 · The review screen: where the week's files come from (FR-01, FR-22).

The owner uploads the week's files or picks one of the configured sample folders. Uploads are saved in a new folder
under the data folder, never in the repository, and a later run (with the roles the owner picked, or the audience)
names that folder again by its reference. A reference is "sample:<folder name>" or "upload:<32 hex characters>", so
a request can only ever point at a configured sample folder or at an upload.
"""

from __future__ import annotations

import re
import shutil
import uuid
from pathlib import Path, PureWindowsPath

from ..config import Settings

UPLOADS = "uploads"
MAX_FILES = 30  # files in one upload
MAX_FILE_BYTES = 20 * 1024 * 1024  # 20 MB for each file
_UPLOAD = re.compile(r"upload:([0-9a-f]{32})")
_DEVICES = {"CON", "PRN", "AUX", "NUL", *(f"COM{n}" for n in range(1, 10)), *(f"LPT{n}" for n in range(1, 10))}
_NOT_IN_A_NAME = re.compile(r'[:*?"<>|\x00-\x1f]')  # what Windows does not allow in a file name; ":" names a drive


class UploadTooLargeError(ValueError):
    """An upload over the limits: too many files, or a file too large."""


def sample_folders(settings: Settings) -> list[dict[str, str]]:
    """The configured sample folders that exist, by reference and name."""
    existing = [folder for folder in settings.sample_folders if folder.is_dir()]
    return [{"ref": f"sample:{folder.name}", "name": folder.name} for folder in existing]


def check_count(count: int) -> None:
    """Raise UploadTooLargeError for an upload of more files than the limit; the server asks before reading any."""
    if count > MAX_FILES:
        raise UploadTooLargeError(f"You uploaded {count} files; upload at most {MAX_FILES} files at once.")


def save_upload(files: list[tuple[str, bytes]], settings: Settings) -> str:
    """Save the uploaded files, given as (file name, content), in a new folder under the data folder, and return its
    reference. Only the last part of each name is kept, and a name Windows could read as another place (a drive, a
    character it does not allow, a device) is refused, so no file lands outside that folder. Two files with the same
    name, as Windows writes it, are refused too, as one would silently replace the other; and no file is ever opened
    over another. Every name is checked before anything is written. Raises
    ValueError, in plain words, for a name that is refused, and UploadTooLargeError for an upload over the limits."""
    check_count(len(files))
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
    try:
        for name, (_, content) in zip(names, files, strict=True):
            _write_new(folder / name, content)
    except ValueError:
        shutil.rmtree(folder)  # a half-written upload is never used
        raise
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
    """The file name without any folder before it ("/" or "\\"), as Windows will write it, checked to stay in the
    folder. Raises ValueError when the name holds a character Windows does not allow, names a device, or leaves
    nothing usable."""
    if _NOT_IN_A_NAME.search(name):
        raise ValueError(
            f'The file name "{name}" holds a character a file name cannot have (such as : ? * | < > or a quote). '
            "Rename the file and upload the files again."
        )
    base = PureWindowsPath(name).name.rstrip(". ")  # no separators; Windows drops trailing dots and spaces itself
    unusable = not base or base.split(".")[0].rstrip(" ").upper() in _DEVICES  # "nul.docx" is a device, not a file
    if unusable or (folder / base).resolve().parent != folder.resolve():
        raise ValueError(f'The file name "{name}" cannot be used. Rename the file and upload the files again.')
    return base


def _write_new(path: Path, content: bytes) -> None:
    """Write a file that is not there yet; a file already there is never replaced (FR-22, nothing hidden)."""
    try:
        with path.open("xb") as file:
            file.write(content)
    except FileExistsError as error:
        raise ValueError(
            f'Two of the uploaded files would be saved as "{path.name}". Rename one of them and upload again.'
        ) from error
