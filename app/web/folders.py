"""Step 7 · The review screen: where the week's files come from (FR-01, FR-22).

The owner uploads the week's files or picks one of the configured sample folders. Uploads are saved in a new folder
under the data folder, never in the repository, and a later run (with the roles the owner picked, or the audience)
names that folder again by its reference. A reference is "sample:<name>" or "upload:<32 hex characters>", so a
request can only ever point at a configured sample folder or at an upload. A sample folder is named by the end of
its path, as much of it as tells it apart from the other sample folders ("week-b/assets" beside "week-c/assets").
An upload the server cannot store, for example a file name too long for the disk, is refused in plain words, and
nothing of it is kept.
"""

from __future__ import annotations

import re
import shutil
import uuid
from pathlib import Path, PureWindowsPath
from typing import Any

from ..config import Settings

UPLOADS = "uploads"
MAX_FILES = 30  # files in one upload
MAX_FILE_BYTES = 20 * 1024 * 1024  # 20 MB for each file
MAX_NAME = 150  # characters in a file name: a whole path on Windows has about 260, and the upload folder needs ~100
_UPLOAD = re.compile(r"upload:([0-9a-f]{32})")
_DEVICES = {"CON", "PRN", "AUX", "NUL", *(f"COM{n}" for n in range(1, 10)), *(f"LPT{n}" for n in range(1, 10))}
_NOT_IN_A_NAME = re.compile(r'[:*?"<>|\x00-\x1f]')  # what Windows does not allow in a file name; ":" names a drive


class UploadTooLargeError(ValueError):
    """An upload over the limits: too many files, or a file too large."""


def sample_folders(settings: Settings) -> list[dict[str, Any]]:
    """The configured sample folders that exist, by reference and name, with the names of the files a run reads in
    each (the files directly in it), so the start form can list them."""
    return [{"ref": f"sample:{name}", "name": name, "files": files_of(folder)} for name, folder in _samples(settings)]


def files_of(folder: Path) -> list[str]:
    """The names of the files a run reads in a folder: those directly in it, in name order."""
    return sorted(path.name for path in folder.iterdir() if path.is_file())


def compose(base: str, uploads: list[tuple[str, bytes]], leave_out: list[str], settings: Settings) -> str:
    """A new upload folder holding the files of a base folder (a sample, or the files an earlier run read) without
    the ones left out, and the files uploaded now (D-46), and its reference. The base stays as it is, so an earlier
    run keeps its files. Every name left out must be one of the base's files. The files are saved as an upload is
    (`save_upload`), with its checks of names, count and size. Raises ValueError and UploadTooLargeError as it does."""
    folder = resolve(base, settings)
    names = files_of(folder)
    unknown = [name for name in leave_out if name not in names]
    if unknown:
        raise ValueError(
            f'"{_short(unknown[0])}" is not one of these files, so it cannot be left out. Reload the page.'
        )
    kept = [name for name in names if name not in set(leave_out)]
    check_count(len(kept) + len(uploads))  # before any file of the base is read
    return save_upload([*((name, (folder / name).read_bytes()) for name in kept), *uploads], settings)


def _samples(settings: Settings) -> list[tuple[str, Path]]:
    """Each configured sample folder that exists, once, with its name: the last parts of its path, as few as tell it
    apart from every other sample folder. A name never holds the drive or the root of an absolute path: two folders
    that only those tell apart are numbered instead ("kit (2)")."""
    folders = list(dict.fromkeys(folder for folder in settings.sample_folders if folder.is_dir()))
    parts = {folder: folder.parts[1:] if folder.anchor else folder.parts for folder in folders}
    named: list[tuple[str, Path]] = []
    for folder in folders:
        own, others = parts[folder], [parts[other] for other in folders if other != folder]
        size = next((size for size in range(1, len(own)) if all(o[-size:] != own[-size:] for o in others)), len(own))
        name = "/".join(own[-size:]) or folder.name
        if any(name == earlier for earlier, _ in named):
            name = f"{name} ({sum(earlier.startswith(name) for earlier, _ in named) + 1})"
        named.append((name, folder))
    return named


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
                f'The file "{_short(name)}" is larger than {MAX_FILE_BYTES / 1024 / 1024:g} MB, '
                "the most one file may be. Upload a smaller copy of it."
            )
    folder_id = uuid.uuid4().hex
    folder = settings.data_dir / UPLOADS / folder_id
    try:
        names = [_file_name(name, folder) for name, _ in files]
    except OSError as error:  # the disk cannot even place the name
        raise ValueError(_UNSTORABLE) from error
    seen: set[str] = set()
    for name in names:
        if name.casefold() in seen:  # Windows does not tell "Brief.docx" from "brief.docx"
            raise ValueError(
                f'Two of the uploaded files are named "{name}". Keep one, or rename the other, and upload again.'
            )
        seen.add(name.casefold())
    try:
        folder.mkdir(parents=True)
    except OSError as error:  # nothing was made, so there is nothing to clean up
        raise ValueError(f"The upload could not be saved on the server. {_UNSTORABLE}") from error
    written = ""
    try:
        for name, (_, content) in zip(names, files, strict=True):
            written = name
            _write_new(folder / name, content)
    except (OSError, ValueError) as error:
        shutil.rmtree(folder, ignore_errors=True)  # a half-written upload is never kept, nor used
        if isinstance(error, ValueError):
            raise
        raise ValueError(f'The file "{_short(written)}" could not be saved on the server. {_UNSTORABLE}') from error
    return f"upload:{folder_id}"


def resolve(ref: str, settings: Settings) -> Path:
    """The folder a reference names. Raises ValueError for anything else."""
    upload = _UPLOAD.fullmatch(ref)
    if upload:
        folder = settings.data_dir / UPLOADS / upload.group(1)
        if folder.is_dir():
            return folder
    for name, folder in _samples(settings):
        if ref == f"sample:{name}":
            return folder
    raise ValueError("These files are no longer available. Upload the week's files or pick a sample folder again.")


_UNSTORABLE = "Give the file a shorter, plain name (letters, digits, spaces and hyphens) and upload the files again."


def _short(name: str, length: int = 60) -> str:
    """A file name as a message quotes it: a very long one is cut, so the message stays readable."""
    return name if len(name) <= length else name[: length - 1] + "…"


def _file_name(name: str, folder: Path) -> str:
    """The file name without any folder before it ("/" or "\\"), as Windows will write it, checked to stay in the
    folder. Raises ValueError when the name is too long, holds a character Windows does not allow, names a device,
    or leaves nothing usable."""
    if _NOT_IN_A_NAME.search(name):
        raise ValueError(
            f'The file name "{_short(name)}" holds a character a file name cannot have '
            "(such as : ? * | < > or a quote). Rename the file and upload the files again."
        )
    base = PureWindowsPath(name).name.rstrip(". ")  # no separators; Windows drops trailing dots and spaces itself
    if len(base) > MAX_NAME:
        raise ValueError(
            f'The file name "{_short(base)}" has {len(base)} characters; a file name may have at most {MAX_NAME}. '
            "Rename the file with a shorter name and upload the files again."
        )
    unusable = not base or base.split(".")[0].rstrip(" ").upper() in _DEVICES  # "nul.docx" is a device, not a file
    if unusable or (folder / base).resolve().parent != folder.resolve():
        raise ValueError(f'The file name "{_short(name)}" cannot be used. Rename the file and upload the files again.')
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
