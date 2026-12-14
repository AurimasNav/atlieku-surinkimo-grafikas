"""The characters of a PDF that its fonts don't name (pdf_chars): a control character of a
standard Latin font is a blank in every reader, anything else stays pdfminer's "(cid:N)"."""

import importlib
import io
import os
import subprocess
import sys

import pdfplumber
import pytest
from pdfminer.pdffont import PDFSimpleFont
from test_maatc import parsed_2027
from test_parsers import FIXTURES

from schedule_pipeline import maatc, pdf_chars

WIDTHS = b"/FirstChar 0 /LastChar 255 /Widths [%s]" % b" ".join([b"500"] * 256)


def descriptor(flags: int) -> bytes:
    return (
        b"/FontDescriptor << /Type /FontDescriptor /FontName /F /Flags %d /ItalicAngle 0"
        b" /FontBBox [0 0 1000 1000] /Ascent 750 /Descent -250 /CapHeight 700 /StemV 80 >>" % flags
    )


# The fonts of the page, by their names in its resources. None names a code 0-31 or 127.
FONTS = {
    # Excel's and Word's Latin letters: TrueType in WinAnsi, flagged nonsymbolic.
    b"Latin": b"<< /Type /Font /Subtype /TrueType /BaseFont /Calibri /Encoding /WinAnsiEncoding"
    b" %s %s >>" % (WIDTHS, descriptor(32)),
    # Their subsets of the letters WinAnsi lacks: symbolic, own codes from 1, no encoding.
    b"Symbolic": b"<< /Type /Font /Subtype /TrueType /BaseFont /ABCDEF+Arial %s %s >>"
    % (WIDTHS, descriptor(4)),
    # A descriptor that says neither.
    b"Unflagged": b"<< /Type /Font /Subtype /TrueType /BaseFont /Calibri"
    b" /Encoding /WinAnsiEncoding %s %s >>" % (WIDTHS, descriptor(0)),
    # One that says both.
    b"Both": b"<< /Type /Font /Subtype /TrueType /BaseFont /Calibri"
    b" /Encoding /WinAnsiEncoding %s %s >>" % (WIDTHS, descriptor(4 | 32)),
    # Drawings as glyphs, even when flagged nonsymbolic.
    b"Type3": b"<< /Type /Font /Subtype /Type3 /FontBBox [0 0 1000 1000]"
    b" /FontMatrix [0.001 0 0 0.001 0 0] /CharProcs << /g1 8 0 R >> /Resources << >>"
    b" /Encoding << /Type /Encoding /Differences [1 /g1] >> %s %s >>" % (WIDTHS, descriptor(32)),
    # Two bytes a character, without a Unicode table: the codes are glyph numbers (Excel's
    # Type 0 fonts are flagged nonsymbolic too).
    b"Type0": b"<< /Type /Font /Subtype /Type0 /BaseFont /Glyphs /Encoding /Identity-H"
    b" /DescendantFonts [<< /Type /Font /Subtype /CIDFontType2 /BaseFont /Glyphs"
    b" /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> /DW 500"
    b" %s >>] >>" % descriptor(32),
}


def pdf(content: bytes) -> bytes:
    """A one-page PDF drawing `content` with the FONTS."""
    fonts = b" ".join(b"/%s %d 0 R" % (name, 10 + i) for i, name in enumerate(FONTS))
    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 100]"
        b" /Resources << /Font << %s >> >> /Contents 7 0 R >>" % fonts,
        7: b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        8: b"<< /Length 22 >>\nstream\n1000 0 d0 0 0 m 1 1 l S\nendstream",
        **{10 + i: font for i, font in enumerate(FONTS.values())},
    }
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = {}
    for number, body in objects.items():
        offsets[number] = out.tell()
        out.write(b"%d 0 obj\n%s\nendobj\n" % (number, body))
    size = max(objects) + 1
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % size)
    for number in range(1, size):
        if number in offsets:
            out.write(b"%010d 00000 n \n" % offsets[number])
        else:
            out.write(b"0000000000 65535 f \n")
    trailer = b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
    out.write(trailer % (size, xref))
    return out.getvalue()


def chars(font: bytes, drawn: bytes) -> list[str]:
    content = b"BT /%s 12 Tf 10 50 Td %s Tj ET" % (font, drawn)
    with pdfplumber.open(io.BytesIO(pdf(content))) as document:
        return [c["text"] for c in document.pages[0].chars]


@pytest.mark.parametrize("code", [0, 9, 10, 13, 31, 127])
def test_a_control_character_of_a_standard_latin_font_is_a_blank(code):
    # "g.<tab>3": Excel's tab in a cell, as in Šakių r.'s 2027 glass file.
    assert chars(b"Latin", b"(g.\\%03o3)" % code) == ["g", ".", " ", "3"]


@pytest.mark.parametrize(
    ("font", "drawn", "read"),
    [
        # 129 has no letter in WinAnsi: a glyph the font has there would be a letter.
        (b"Latin", b"(a\\201b)", ["a", "(cid:129)", "b"]),
        # A symbolic font's codes are its own: Word puts letters at 1, 2, 3, ...
        (b"Symbolic", b"(\\001\\002\\011)", ["(cid:1)", "(cid:2)", "(cid:9)"]),
        # A font that doesn't say it is nonsymbolic, or says it is symbolic as well.
        (b"Unflagged", b"(g.\\0113)", ["g", ".", "(cid:9)", "3"]),
        (b"Both", b"(g.\\0113)", ["g", ".", "(cid:9)", "3"]),
        # A Type 3 font's glyphs are drawings, whatever its descriptor says.
        (b"Type3", b"(\\001\\011)", ["(cid:1)", "(cid:9)"]),
        # Two bytes a character: 9 is the number of a glyph, which can be a letter.
        (b"Type0", b"<000900410020>", ["(cid:9)", "(cid:65)", "(cid:32)"]),
    ],
)
def test_any_other_character_without_unicode_stays_as_pdfminer_writes_it(font, drawn, read):
    assert chars(font, drawn) == read


def test_the_letters_of_a_symbolic_subset_are_never_blanks(monkeypatch):
    # Švenčionių r.'s packaging file draws ų, ė, ū, č in symbolic subsets of Arial at codes 1 to
    # 6, which their Unicode tables name. Without those tables they must stay unknown, not
    # turn into word breaks: "Kaltan(cid:3)n(cid:4)" (Kaltanėnų), not "Kaltan n ".
    init = PDFSimpleFont.__init__

    def without_unicode_table(self, descriptor, widths, spec):
        init(self, descriptor, widths, spec)
        self.unicode_map = None

    monkeypatch.setattr(PDFSimpleFont, "__init__", without_unicode_table)
    path = FIXTURES / "svencionys" / "pakuotes-2026.pdf"
    with pdfplumber.open(path) as document:
        text = document.pages[0].extract_text()
    assert "Kaltan(cid:3)n(cid:4), Labanoro, Sari(cid:4), Str(cid:5)nai(cid:6)io" in text


def test_reloading_keeps_one_handler():
    importlib.reload(pdf_chars)
    assert chars(b"Latin", b"(a\\201\\011b)") == ["a", "(cid:129)", " ", "b"]


def test_any_module_of_the_package_reads_pdfs_with_it():
    # A reader run on its own (python -m schedule_pipeline.maatc) imports the package first.
    found = subprocess.run(
        [
            sys.executable,
            "-c",
            "import schedule_pipeline.maatc; from pdfminer.converter import PDFLayoutAnalyzer;"
            " print(PDFLayoutAnalyzer.handle_undefined_char.__module__)",
        ],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
    )
    assert found.stdout.strip() == "schedule_pipeline.pdf_chars"


def test_the_tab_in_a_route_of_sakiai_2027_glass():
    # "..., Topolių g., V. Kudirkos g.<tab>3, 4, 5, ...": a tab in a smaller font drawn over the
    # letters around it, dropped as maatc drops such blanks; the street reads as the file's
    # others do ("Tilto g.32, 33", "V. Kudirkos g.11, 47").
    _, sakiai = parsed_2027("sakiai-glass-2027.pdf", maatc.SAKIAI, "glass")
    assert not [a.name for a in sakiai.areas if "(cid:" in a.name]
    (route,) = [a for a in sakiai.areas if "Topolių g., V. Kudirkos g." in a.name]
    assert "Topolių g., V. Kudirkos g.3, 4, 5, 6, 8, 9, 11, 12," in route.name
