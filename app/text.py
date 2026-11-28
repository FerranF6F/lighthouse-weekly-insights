"""Text helpers every step shares, so that "the same text" means the same thing everywhere: when code checks that
something the model extracted is verbatim in its source (constitution, principle 9), when it compares segments,
and when it counts words (FR-02, FR-05, FR-08, FR-15, FR-31, FR-32, FR-33)."""

from __future__ import annotations

import re
import unicodedata

# Typographic variants that mean the same character, by code point so that look-alikes stay visible in the source.
_HYPHEN, _NON_BREAKING_HYPHEN, _FIGURE_DASH, _EN_DASH, _EM_DASH, _MINUS = 0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2212
_LEFT_SINGLE, _RIGHT_SINGLE, _LEFT_DOUBLE, _RIGHT_DOUBLE = 0x2018, 0x2019, 0x201C, 0x201D
_NO_BREAK_SPACE = 0x00A0
_EQUIVALENTS = {
    **dict.fromkeys((_HYPHEN, _NON_BREAKING_HYPHEN, _FIGURE_DASH, _EN_DASH, _EM_DASH, _MINUS), "-"),
    **dict.fromkeys((_LEFT_SINGLE, _RIGHT_SINGLE), "'"),
    **dict.fromkeys((_LEFT_DOUBLE, _RIGHT_DOUBLE), '"'),
    _NO_BREAK_SPACE: " ",
}
_SPACES = re.compile(r"\s+")


def normalise(text: str) -> str:
    """The text without invisible format characters (zero-width spaces, soft hyphens, direction marks), with
    Unicode compatibility forms folded (NFKC), typographic variants unified and runs of whitespace collapsed to one
    space. Dropping the invisible characters means a word cannot hide from a check behind one."""
    visible = "".join(character for character in text if unicodedata.category(character) != "Cf")
    return _SPACES.sub(" ", unicodedata.normalize("NFKC", visible).translate(_EQUIVALENTS)).strip()


def comparable(text: str) -> str:
    """The form used to compare texts: normalised and case-folded."""
    return normalise(text).casefold()


def is_verbatim(fragment: str, source: str) -> bool:
    """Whether the fragment appears in the source as whole words, ignoring only case, whitespace and typographic
    variants: "8%" is not found in "18%", nor "two" in "network". An empty fragment is never verbatim, so an empty
    extraction cannot pass the check."""
    wanted = comparable(fragment)
    if not wanted:
        return False
    start = r"(?<!\w)" if re.match(r"\w", wanted[0]) else ""
    end = r"(?!\w)" if re.match(r"\w", wanted[-1]) else ""
    return re.search(start + re.escape(wanted) + end, comparable(source)) is not None


def word_count(text: str) -> int:
    """Words as a reader counts them: runs of characters between spaces."""
    return len(normalise(text).split())
