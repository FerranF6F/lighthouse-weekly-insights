"""Step 1 · Read the assets: .docx and .xlsx files into Assets (FR-01, FR-08). Reading only: deciding what each file
is for comes after.

Documents become sections: every heading starts one, and the text before the first heading forms its own. Tables
become one line per row, cells joined by " | ". Spreadsheets become the header row of the first sheet with data
and one record per non-empty row, every value as text and dates as YYYY-MM-DD.

Text that Word hides, with the "hidden" font property set on the text itself or through its style, is kept out of
the sections and listed in the asset's `hidden`, as written: a person reading the file never sees it, so it cannot be
a genuine part of the email's sources, and the reviewer is shown it (FR-08). A hidden paragraph mark hides no text (it
only joins the paragraph to the next one), so it is not looked at. Not covered:
- "hidden" set in the document's defaults or in a table style: such text reads as visible;
- Word's toggle rule, by which "hidden" set in both the character style and the paragraph style cancels out: code
  treats such text as hidden, which fails safe (it is shown to the reviewer instead of reaching a model);
- text made invisible in other ways, such as white text, a tiny font or text behind an image: it reads as visible
  text and goes through the same screen as any other line;
- headers, footers, footnotes, comments, text boxes, content controls and tracked changes, which are not read at
  all, hidden or not.

A file that cannot be read, because of its type or because it is damaged, does not stop the run: it comes back as
not an email asset, with the reason in plain words, so the reviewer sees it (constitution, principle 4).
"""

from __future__ import annotations

import datetime as dt
import hashlib
from itertools import groupby
from pathlib import Path

import docx
from docx.table import Table
from docx.text.hyperlink import Hyperlink
from docx.text.paragraph import Paragraph
from docx.text.run import Run
from openpyxl import load_workbook

from ..contracts import Asset, AssetRole, Section

NOT_CLASSIFIED = "Not classified yet."


def read_asset(path: Path) -> Asset:
    """Read one file. Its role stays unknown until role detection runs, unless the file cannot be read. A file that
    cannot even be opened is hashed by its name, as there are no bytes to hash, so its key is still unique."""
    try:
        data = path.read_bytes()
    except OSError as error:  # for example no permission to read it
        unopened = _new_asset(path.name, path.name.encode("utf-8"))
        return _not_read(unopened, f"the file could not be opened ({type(error).__name__})")
    asset = _new_asset(path.name, data)
    suffix = path.suffix.lower()
    if suffix not in (".docx", ".xlsx"):
        kind = f"{suffix} is" if suffix else "a file without an extension is"
        return _not_read(asset, f"{kind} not a supported file type; only .docx and .xlsx files are read")
    try:
        if suffix == ".docx":
            asset.title, asset.sections, asset.hidden = read_docx(path, asset.key)
        else:
            asset.columns, asset.rows = read_xlsx(path)
    except Exception as error:  # the parsers fail in many ways on a damaged file; none of them may stop the run
        why = f"the file could not be read as {suffix} ({type(error).__name__})"
        # The name only explains the failure; the failed read is what sets the file aside.
        if path.name.startswith("~$"):
            return _not_read(asset, f"{why}; it is the small file Word or Excel keeps while a document is open")
        return _not_read(asset, f"{why}; it may be damaged or saved in another format")
    return asset


def _new_asset(file_name: str, data: bytes) -> Asset:
    sha256 = hashlib.sha256(data).hexdigest()
    return Asset(
        file_name=file_name,
        sha256=sha256,
        key=sha256[:8],
        role=AssetRole.UNKNOWN,
        role_confident=False,
        role_reason=NOT_CLASSIFIED,
    )


def _not_read(asset: Asset, why: str) -> Asset:
    """The asset of a file that cannot be read: not an email asset, for sure, why, and what to do."""
    reason = f"Not read: {why}. If it holds one of the week's assets, save it as .docx or .xlsx and add it again."
    asset.role, asset.role_confident, asset.role_reason = AssetRole.NOT_EMAIL_ASSET, True, reason
    return asset


def read_docx(path: Path, key: str) -> tuple[str, list[Section], list[str]]:
    """The document's title (its first heading), its sections in document order, and the text Word hides in it, each
    piece once: a merged table cell comes back in every row and column it covers."""
    document = docx.Document(str(path))
    sections: list[Section] = []
    hidden: list[str] = []
    current = Section(id=f"{key}#1", heading="", level=0)
    for block in _blocks(document):
        if isinstance(block, Paragraph):
            text = _visible(block, hidden).strip()
            level = _heading_level(block)
            if level is not None and text:
                if current.heading or current.lines:
                    sections.append(current)
                current = Section(id=f"{key}#{len(sections) + 1}", heading=text, level=level)
            elif text:
                current.lines.append(text)
        else:
            for row in block.rows:
                cells = ["\n".join(_visible(p, hidden) for p in cell.paragraphs).strip() for cell in row.cells]
                if any(cells):
                    current.lines.append(" | ".join(cells))
    if current.heading or current.lines:
        sections.append(current)
    title = next((section.heading for section in sections if section.heading), "")
    return title, sections, list(dict.fromkeys(hidden))


def _visible(paragraph: Paragraph, hidden: list[str]) -> str:
    """The paragraph's text as a reader sees it in Word. Each stretch of hidden text in it is added to `hidden`, as
    written. The runs are the ones python-docx reads into a paragraph's text: its own and those of its links."""
    runs = [run for item in paragraph.iter_inner_content() for run in _runs(item)]
    pieces = [(_is_hidden(run, paragraph), run.text) for run in runs]
    for is_hidden, stretch in groupby(pieces, key=lambda piece: piece[0]):
        written = "".join(text for _, text in stretch).strip()
        if is_hidden and written:
            hidden.append(written)
    return "".join(text for is_hidden, text in pieces if not is_hidden)


def _runs(item: Run | Hyperlink) -> list[Run]:
    return item.runs if isinstance(item, Hyperlink) else [item]


def _is_hidden(run: Run, paragraph: Paragraph) -> bool:
    """Whether Word hides the run: its own formatting says so or, when it says nothing, its character style or the
    paragraph's style does, or a style either one is based on. A file can base a style on itself, or two styles on
    each other, so each chain stops at a style it has already seen instead of going round for ever."""
    if run.font.hidden is not None:
        return run.font.hidden
    for style in (run.style, paragraph.style):
        seen: set[str] = set()
        while style is not None and style.style_id not in seen:
            if style.font.hidden is not None:
                return style.font.hidden
            seen.add(style.style_id)
            style = style.base_style
    return False


def read_xlsx(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    """The header row and the records of the first sheet that has data."""
    workbook = load_workbook(str(path), read_only=True, data_only=True)
    try:
        for sheet in workbook.worksheets:
            rows = [[_cell_text(value) for value in row] for row in sheet.iter_rows(values_only=True)]
            rows = [row for row in rows if any(row)]
            if not rows:
                continue
            header = [name or f"column {index + 1}" for index, name in enumerate(rows[0])]
            records = [dict(zip(header, row + [""] * (len(header) - len(row)), strict=False)) for row in rows[1:]]
            return header, records
        return [], []
    finally:
        workbook.close()


def _blocks(document: docx.document.Document) -> list[Paragraph | Table]:
    """Paragraphs and tables in the order they appear in the document's body."""
    blocks: list[Paragraph | Table] = []
    for child in document.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            blocks.append(Paragraph(child, document))
        elif tag == "tbl":
            blocks.append(Table(child, document))
    return blocks


def _heading_level(paragraph: Paragraph) -> int | None:
    """1 for "Heading 1" and so on, 0 for "Title"; None for any other style."""
    name = (paragraph.style.name if paragraph.style is not None else "") or ""
    if name == "Title":
        return 0
    if name.startswith("Heading "):
        suffix = name.removeprefix("Heading ")
        return int(suffix) if suffix.isdigit() else None
    return None


def _cell_text(value: object) -> str:
    """A spreadsheet value as text: dates as YYYY-MM-DD, whole numbers without a decimal point."""
    if value is None:
        return ""
    if isinstance(value, dt.datetime):
        return value.date().isoformat() if value.time() == dt.time() else value.isoformat(sep=" ")
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()
