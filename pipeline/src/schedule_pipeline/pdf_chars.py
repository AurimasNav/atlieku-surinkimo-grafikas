"""The characters of a PDF that its fonts don't name, as every reader of the package gets them.

pdfplumber reads a PDF's characters with pdfminer, which writes one it has no Unicode for as
"(cid:N)", N the character's code in its font. In a font of one byte a character (TrueType and
Type 1 fonts: the Latin letters of the PDFs Excel and Word save) the codes below 32 and 127 are
control characters, not letters, and Excel draws a cell's tab with one: Šakių r.'s 2027 glass
file has "V. Kudirkos g.(cid:9)3, 4, 5, ..." in a route. Such a character is a blank, as a space
its font named would be, before any text, word or table cell is read, in every reader (and in
the pdfminer devices of their own, as taurage's). Any other code stays "(cid:N)": a letter of a
font without a Unicode table, or a glyph of a font of two bytes a character (Type 0, whose codes
are the glyphs' numbers, so 9 can be a letter), is never dropped or read as another letter. It
shows in the route's name, and a place it is part of isn't read, as any unknown text.

schedule_pipeline/__init__.py imports this module, so it applies whichever module runs.
"""

from __future__ import annotations

from pdfminer.converter import PDFLayoutAnalyzer
from pdfminer.pdffont import PDFFont

# The control characters of every encoding of one byte: C0 and DEL.
CONTROL_CODES = frozenset((*range(32), 127))
BLANK = " "

_unnamed = PDFLayoutAnalyzer.handle_undefined_char


def unnamed_char(self: PDFLayoutAnalyzer, font: PDFFont, cid: int) -> str:
    """The text of a character `font` has no Unicode for: a blank for a control character of a
    font of one byte, pdfminer's "(cid:N)" for anything else."""
    if not font.is_multibyte() and cid in CONTROL_CODES:
        return BLANK
    return _unnamed(self, font, cid)


PDFLayoutAnalyzer.handle_undefined_char = unnamed_char
