"""The characters of a PDF that its fonts don't name (pdf_chars): a control character of a
font of one byte is a blank in every reader, anything else stays pdfminer's "(cid:N)"."""

import io

import pdfplumber
import pytest
from test_maatc import parsed_2027

from schedule_pipeline import maatc


def pdf(content: bytes) -> bytes:
    """A one-page PDF drawing `content` with two fonts that have no Unicode for some codes:
    F1, Helvetica in WinAnsi (one byte a character, nothing at 0-31, 127, 129), and F2, a
    Type 0 font of two bytes a character without a Unicode table."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 100]"
        b" /Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 7 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type0 /BaseFont /Glyphs /Encoding /Identity-H"
        b" /DescendantFonts [6 0 R] >>",
        b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /Glyphs /CIDSystemInfo"
        b" << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> /DW 500 >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n%s\nendobj\n" % (number, body))
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    out.write(b"".join(b"%010d 00000 n \n" % offset for offset in offsets))
    trailer = b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
    out.write(trailer % (len(objects) + 1, xref))
    return out.getvalue()


def chars(content: bytes) -> list[str]:
    with pdfplumber.open(io.BytesIO(pdf(content))) as document:
        return [c["text"] for c in document.pages[0].chars]


@pytest.mark.parametrize("code", [0, 9, 10, 13, 31, 127])
def test_a_control_character_of_a_one_byte_font_is_a_blank(code):
    # "g.<tab>3": Excel's tab in a cell, as in Šakių r.'s 2027 glass file.
    drawn = b"BT /F1 12 Tf 10 50 Td (g.\\%03o3) Tj ET" % code
    assert chars(drawn) == ["g", ".", " ", "3"]


def test_any_other_character_without_unicode_stays_as_pdfminer_writes_it():
    # 129 has no letter in WinAnsi: a glyph the font has there would be a letter, not a blank.
    assert chars(b"BT /F1 12 Tf 10 50 Td (a\\201b) Tj ET") == ["a", "(cid:129)", "b"]
    # A font of two bytes a character: 9 is the number of a glyph, which can be a letter.
    assert chars(b"BT /F2 12 Tf 10 20 Td <000900410020> Tj ET") == [
        "(cid:9)",
        "(cid:65)",
        "(cid:32)",
    ]


def test_the_tab_in_a_route_of_sakiai_2027_glass():
    # "..., Topolių g., V. Kudirkos g.<tab>3, 4, 5, ...": a tab in a smaller font drawn over the
    # letters around it, dropped as maatc drops such blanks; the street reads as the file's
    # others do ("Tilto g.32, 33", "V. Kudirkos g.11, 47").
    _, sakiai = parsed_2027("sakiai-glass-2027.pdf", maatc.SAKIAI, "glass")
    assert not [a.name for a in sakiai.areas if "(cid:" in a.name]
    (route,) = [a for a in sakiai.areas if "Topolių g., V. Kudirkos g." in a.name]
    assert "Topolių g., V. Kudirkos g.3, 4, 5, 6, 8, 9, 11, 12," in route.name
