"""The pages of the Marketing OS and the brand they wear (NFR-07, FR-27, FR-28, FR-29).

The pages: My work, Sources and Signals are served here; the review screen ("/", `server.py`) and the approvals
inbox ("/inbox", `inbox.py`) keep their own routes, so every link to them keeps working. Every page is plain HTML
that loads the shell, the helpers and the style sheet every page shares (`common.js`, `common.css`) and renders the
JSON of its API; the shell asks `/api/brand` for the name and the logo.

The brand: the company's name, logo, colours, shape and fonts are read from `config/brand.toml` on every request, so
another brand, or another colour, is a change of that file and a reload, never of code (D-38). `/brand.css` turns
them into CSS custom properties that `common.css` builds on. `/brand/logo/<name>` serves a logo the brand file
names, and `/brand/fonts/<file>` a font the fonts list names (`config/brand/fonts/fonts.toml`): the request only
ever names an entry, never a path. Nothing is loaded from the internet.

Status colours are not the brand's: they live in `common.css`, apart from the brand's orange. That orange is too
light for small text on the brand's own backgrounds, so `/brand.css` adds a shade of it for text, darkened just
enough to pass WCAG 2.1 AA (`text_shade`). Values the stylesheet cannot take safely are left out and named in it.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response

from ..config import Settings

BRAND = Path("config/brand.toml")  # relative to the working folder, like every path in Settings
FONTS = Path("config/brand/fonts")  # the fonts served, with fonts.toml naming them
HERE = Path(__file__).parent
PAGES = {"/my-work": "my_work.html", "/sources": "sources.html", "/signals": "signals.html"}
MEDIA_TYPES = {".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2", ".woff": "font/woff"}
AA_TEXT = 4.5  # WCAG 2.1 AA contrast for normal text
TEXT_SURFACES = ("background", "card", "card_strong", "white")  # where text sits: the shade must pass on each
GENERIC_FONTS = {"serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui", "math", "emoji"}
GENERIC_FONTS |= {"ui-serif", "ui-sans-serif", "ui-monospace", "ui-rounded"}
FONT_FORMATS = {".woff2": "woff2", ".woff": "woff"}  # what @font-face says each file is

_KEY = re.compile(r"[a-z][a-z0-9_]*")
_COLOUR = re.compile(r"#(?:[0-9a-fA-F]{3}){1,2}")
_LENGTH = re.compile(r"\d+(?:\.\d+)?(?:px|rem|em|%)")
_FONT_NAME = re.compile(r"[A-Za-z0-9 -]+")
_FILE_NAME = re.compile(r"[A-Za-z0-9._-]+")


def routes(settings: Settings, brand: Path = BRAND, fonts: Path = FONTS) -> APIRouter:
    """The pages, the brand's style sheet, logos and fonts, and what the shell shows of the brand."""
    router = APIRouter()
    for path, file_name in PAGES.items():
        router.add_api_route(path, _page(file_name), methods=["GET"], include_in_schema=False)

    @router.get("/brand.css", include_in_schema=False)
    def brand_stylesheet() -> Response:
        css = brand_css(read_toml(brand), font_list(fonts))
        return Response(css, media_type="text/css", headers={"Cache-Control": "no-cache"})

    @router.get("/brand/logo/{name}", include_in_schema=False)
    def logo(name: str) -> FileResponse:
        """A logo the brand file names under [logo], by its name there ("light_background")."""
        logos = read_toml(brand).get("logo", {})
        path = Path(str(logos.get(name, ""))) if isinstance(logos, dict) and logos.get(name) else None
        if path is None or path.suffix not in MEDIA_TYPES or not path.is_file():
            raise HTTPException(404, "There is no such logo.")
        return FileResponse(path, media_type=MEDIA_TYPES[path.suffix], headers={"Cache-Control": "no-cache"})

    @router.get("/brand/fonts/{file_name}", include_in_schema=False)
    def font(file_name: str) -> FileResponse:
        """A font file the fonts list names; any other name, or a path, is not served."""
        named = {entry["file"] for entry in font_list(fonts)}
        path = fonts / file_name
        if file_name not in named or path.suffix not in MEDIA_TYPES or not path.is_file():
            raise HTTPException(404, "There is no such font.")
        return FileResponse(path, media_type=MEDIA_TYPES[path.suffix])

    @router.get("/api/brand")
    def brand_names() -> dict[str, Any]:
        """The company's name and product, and where its logos are, for the shell of every page."""
        raw = read_toml(brand)
        company = raw.get("company", {}) if isinstance(raw.get("company"), dict) else {}
        logos = raw.get("logo", {}) if isinstance(raw.get("logo"), dict) else {}
        return {
            "name": str(company.get("name", "")),
            "product": str(company.get("product", "")),
            "logos": {name: f"/brand/logo/{name}" for name in logos if _KEY.fullmatch(name)},
        }

    return router


def _page(file_name: str) -> Any:
    def page() -> FileResponse:
        return FileResponse(HERE / file_name, media_type="text/html")

    return page


def read_toml(path: Path) -> dict[str, Any]:
    """A TOML file, or {} when it cannot be read, so a broken brand file leaves the screens on their defaults."""
    try:
        with path.open("rb") as file:
            return tomllib.load(file)
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def brand_colour(name: str, default: str) -> str:
    """A colour of the brand file's [colours], read now, or `default` when the file cannot be read or the value is not
    a colour: what is written into the email's HTML is always a colour, never the file's text."""
    colours = _table(read_toml(BRAND), "colours")
    value = colours.get(name)
    return value if isinstance(value, str) and _COLOUR.fullmatch(value) else default


def font_list(folder: Path) -> list[dict[str, str]]:
    """The fonts `fonts.toml` names whose file is a plain file name in the folder."""
    entries = read_toml(folder / "fonts.toml").get("font", [])
    fonts = []
    for entry in entries if isinstance(entries, list) else []:
        file_name, family = str(entry.get("file", "")), str(entry.get("family", ""))
        if _FILE_NAME.fullmatch(file_name) and Path(file_name).name == file_name and _FONT_NAME.fullmatch(family):
            fonts.append(
                {
                    "family": family,
                    "file": file_name,
                    "weight": str(entry.get("weight", "400")),
                    "style": str(entry.get("style", "normal")),
                }
            )
    return fonts


# ---------------------------------------------------------------- the style sheet


def brand_css(brand: dict[str, Any], fonts: list[dict[str, str]]) -> str:
    """The brand as CSS custom properties (`--brand-primary`, `--brand-card-radius`, `--brand-space-3`,
    `--brand-font-body`, ...) and the @font-face rules of the served fonts. A value that is not a colour, a length or
    a font name is left out, and the style sheet says which, so a typo can never break or rewrite the page's CSS."""
    lines, skipped = [], []
    colours = _table(brand, "colours")
    for key, value in colours.items():
        if _KEY.fullmatch(key) and isinstance(value, str) and _COLOUR.fullmatch(value):
            lines.append(f"  --brand-{_name(key)}: {value};")
        else:
            skipped.append(f"colours.{key}")
    primary = colours.get("primary")
    surfaces = [colours[name] for name in TEXT_SURFACES if _COLOUR.fullmatch(str(colours.get(name, "")))]
    if isinstance(primary, str) and _COLOUR.fullmatch(primary) and surfaces:
        lines.append(f"  --brand-primary-text: {text_shade(primary, surfaces)};")
    shape = _table(brand, "shape")
    for key, value in shape.items():
        steps = value if key == "spacing" and isinstance(value, list) else None
        if steps is not None and all(isinstance(step, int) and not isinstance(step, bool) for step in steps):
            lines += [f"  --brand-space-{number}: {step}px;" for number, step in enumerate(value, start=1)]
        elif _KEY.fullmatch(key) and isinstance(value, str) and _LENGTH.fullmatch(value):
            lines.append(f"  --brand-{_name(key)}: {value};")
        else:
            skipped.append(f"shape.{key}")
    for key, value in _table(brand, "fonts").items():
        stack = _font_stack(value) if _KEY.fullmatch(key) and isinstance(value, str) else ""
        if stack:
            lines.append(f"  --brand-font-{_name(key)}: {stack};")
        else:
            skipped.append(f"fonts.{key}")
    head = "/* The brand, generated from the brand file on each request. */"
    if not brand:
        head += "\n/* The brand file could not be read: the screens use their default colours. */"
    if skipped:  # named with the characters a key may hold, so a name can never close the comment
        named = ", ".join(re.sub(r"[^a-z0-9_.]", "?", entry) for entry in skipped)
        head += f"\n/* Left out, not a value CSS can take safely: {named}. */"
    faces = [
        "@font-face {\n"
        f'  font-family: "{font["family"]}";\n'
        f'  src: url("/brand/fonts/{font["file"]}") format("{FONT_FORMATS.get(Path(font["file"]).suffix, "woff2")}");\n'
        f"  font-weight: {_safe(font['weight'], '400')};\n"
        f"  font-style: {_safe(font['style'], 'normal')};\n"
        "  font-display: swap;\n"
        "}"
        for font in fonts
    ]
    return "\n".join([head, *faces, ":root {", *lines, "}", ""])


def _table(brand: dict[str, Any], name: str) -> dict[str, Any]:
    table = brand.get(name, {})
    return table if isinstance(table, dict) else {}


def _name(key: str) -> str:
    return key.replace("_", "-")


def _font_stack(value: str) -> str:
    """ "Degular, DM Sans, sans-serif" as CSS: each family quoted, generic ones as they are; "" when a name holds
    anything but letters, digits, spaces and hyphens."""
    names = [name.strip() for name in value.split(",") if name.strip()]
    if not names or not all(_FONT_NAME.fullmatch(name) for name in names):
        return ""
    return ", ".join(name if name in GENERIC_FONTS else f'"{name}"' for name in names)


def _safe(value: str, default: str) -> str:
    return value if re.fullmatch(r"[a-z0-9 ]+", value) else default


# ---------------------------------------------------------------- contrast (WCAG 2.1)


def luminance(colour: str) -> float:
    """The relative luminance of a colour written "#rrggbb" or "#rgb", as WCAG 2.1 defines it."""
    digits = colour.lstrip("#")
    if len(digits) == 3:
        digits = "".join(digit * 2 for digit in digits)
    channels = [int(digits[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    red, green, blue = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(one: str, other: str) -> float:
    """The WCAG 2.1 contrast ratio of two colours, from 1 to 21."""
    lighter, darker = sorted((luminance(one), luminance(other)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def text_shade(colour: str, backgrounds: list[str], ratio: float = AA_TEXT) -> str:
    """The colour itself when it passes `ratio` as text on every background; otherwise the colour mixed with black,
    in steps of 5%, until it does. The brand's orange stays recognisable, only darker."""
    for step in range(21):
        shade = _mix(colour, step / 20)
        if all(contrast(shade, background) >= ratio for background in backgrounds):
            return shade
    return "#000000"


def _mix(colour: str, black: float) -> str:
    digits = colour.lstrip("#")
    if len(digits) == 3:
        digits = "".join(digit * 2 for digit in digits)
    channels = [round(int(digits[i : i + 2], 16) * (1 - black)) for i in (0, 2, 4)]
    return "#" + "".join(f"{channel:02x}" for channel in channels)
