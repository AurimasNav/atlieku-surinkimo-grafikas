"""The characters of a PDF that its fonts don't name, as every reader of the package gets them.

pdfplumber reads a PDF's characters with pdfminer, which writes one it has no Unicode for as
"(cid:N)", N the character's code in its font. Excel draws a cell's tab with code 9 of the
cell's font: Šakių r.'s 2027 glass file has "V. Kudirkos g.(cid:9)3, 4, 5, ..." in a route, in a
TrueType Calibri in WinAnsi. A control character (codes 0-31 and 127) of a font whose codes are
those of a standard Latin encoding is a blank, as a space its font named would be, before any
text, word or table cell is read, in every reader (and in the pdfminer devices of their own, as
taurage's). Such a font has one byte a character, isn't Type 3, and its descriptor flags it
nonsymbolic: it has only the standard Latin characters, at the codes of a standard encoding,
none of which has a letter at a control code.

Any other character without Unicode stays "(cid:N)", so a letter is never dropped or read as
another one; it shows in a route's name, and a place it is part of isn't read, as any unknown
text. That is: a code of a standard encoding without a letter (129 in WinAnsi); every code of a
symbolic font, whose codes are its own (Word's and Excel's subsets of the letters WinAnsi lacks
put ų, ė, ū, č at codes 1, 2, 3, ...: Švenčionių r.'s packaging file, named there by the font's
Unicode table); a Type 3 font's (its glyphs are drawings, any code can be one); a font of two
bytes a character's (Type 0: the code is the glyph's number, 9 can be a letter); and a font
whose descriptor says neither (pdfminer gives the 14 standard fonts no flags).

schedule_pipeline/__init__.py imports this module, so it applies whichever module runs.
"""

from __future__ import annotations

from pdfminer.converter import PDFLayoutAnalyzer
from pdfminer.pdffont import PDFFont, PDFType3Font

# The control characters of every encoding of one byte: C0 and DEL.
CONTROL_CODES = frozenset((*range(32), 127))
BLANK = " "
# The font descriptor's flags (PDF 32000-1, 9.8.2).
SYMBOLIC = 1 << 2
NONSYMBOLIC = 1 << 5

# pdfminer's own handler, also when this module runs again (importlib.reload).
_unnamed = getattr(
    PDFLayoutAnalyzer.handle_undefined_char,
    "__wrapped__",
    PDFLayoutAnalyzer.handle_undefined_char,
)


def standard_latin(font: PDFFont) -> bool:
    """Whether `font`'s codes are those of a standard Latin encoding (see above)."""
    return (
        not font.is_multibyte()
        and not isinstance(font, PDFType3Font)
        and font.flags & (SYMBOLIC | NONSYMBOLIC) == NONSYMBOLIC
    )


def unnamed_char(self: PDFLayoutAnalyzer, font: PDFFont, cid: int) -> str:
    """The text of a character `font` has no Unicode for: a blank for a control character of a
    standard Latin font, pdfminer's "(cid:N)" for anything else."""
    if cid in CONTROL_CODES and standard_latin(font):
        return BLANK
    return _unnamed(self, font, cid)


unnamed_char.__wrapped__ = _unnamed
PDFLayoutAnalyzer.handle_undefined_char = unnamed_char
