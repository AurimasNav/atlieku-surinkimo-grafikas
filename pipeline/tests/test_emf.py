"""The tables in EMF pictures (emf.py), drawn record by record as Excel does."""

import struct

import pytest

from schedule_pipeline import emf

BLACK, GREY, RED = 0x000000, 0xD4D4D4, 0x0000FF  # red is the lowest byte
END = struct.pack("<5I", 14, 20, 0, 16, 20)


def record(kind, *values, form=None):
    body = struct.pack(form or f"<{len(values)}i", *values)
    return struct.pack("<2I", kind, 8 + len(body)) + body


def header():
    return struct.pack("<2I", 1, 108) + bytes(32) + b" EMF" + bytes(64)


def pen(color, number=1):
    return record(38, number, 0, 1, 0, color, form="<2I2iI") + record(37, number)


def line(x0, y0, x1, y1):
    return record(27, x0, y0) + record(54, x1, y1)


def box(left, top, right, bottom):
    corners = [(left, top), (right, top), (right, bottom), (left, bottom), (left, top)]
    return b"".join(line(*a, *b) for a, b in zip(corners, corners[1:], strict=False))


def text(left, top, words, width=None, height=10, options=0, hidden=False, length=None):
    data = words.encode("utf-16-le")
    data += bytes(-len(data) % 4)
    right = left + (width or 6 * len(words))
    bounds = (0, 0, -1, -1) if hidden else (left, top, right, top + height)
    body = struct.pack("<4iI2f2i", *bounds, 1, 1.0, 1.0, left, top)
    body += struct.pack("<3I4iI", length or len(words), 76, options, 0, 0, -1, -1, 0) + data
    return struct.pack("<2I", 84, 8 + len(body)) + body


def color(value):
    return record(24, value, form="<I")


def clip(*rectangle):
    return record(30, *rectangle)


UNCLIP = record(75, 0, 5)


def font(struck_out):
    return struct.pack("<3I", 82, 332, 3) + bytes(22) + bytes([struck_out]) + bytes(297)


def fill(image=0):
    return struct.pack("<2I", 76, 100) + bytes(88) + struct.pack("<I", image)


def picture(*records):
    return header() + b"".join(records) + END


def read(*records):
    return [(c.text, (c.left, c.top, c.right, c.bottom)) for c in emf.cells(picture(*records))]


# Two rows: a cell merged down both, and one each next to it.
GRID = pen(BLACK) + box(0, 0, 200, 80) + line(100, 0, 100, 80) + line(100, 40, 200, 40)


def test_the_cells_the_lines_close_off():
    assert read(GRID, text(5, 5, "Beržai"), text(110, 5, "7"), text(110, 45, "14")) == [
        ("Beržai", (0, 0, 100, 80)),
        ("7", (100, 0, 200, 40)),
        ("14", (100, 40, 200, 80)),
    ]


def test_the_sheets_own_faint_grid_parts_nothing():
    faint = pen(GREY, 2) + line(50, 0, 50, 80) + line(0, 20, 200, 20)
    assert len(read(GRID, faint)) == 3
    # The black pen's number is no pen's once it is deleted, or a brush's or a font's.
    drawn = record(37, 1) + line(50, 0, 50, 80)
    assert len(read(GRID, pen(GREY, 2), drawn)) == 4
    for gone in (
        record(40, 1),
        record(39, 1, 0, 0, 0, form="<4I"),
        font(False)[:8] + bytes([1]) + font(False)[9:],
    ):
        assert len(read(GRID, pen(GREY, 2), gone, drawn)) == 3


def test_the_stock_pens():
    white, black, none = (record(37, n - (1 << 32)) for n in (0x80000006, 0x80000007, 0x80000008))
    for stock, cells in ((white, 3), (black, 4), (none, 3)):
        assert len(read(GRID, stock, line(50, 0, 50, 80))) == cells


def test_a_line_that_doesnt_fit_its_cell_is_read_too():
    """Vilainių sen.'s packaging: "Zavišinė." starts at the very bottom of its cell."""
    clipped = (record(33), clip(100, 0, 200, 40), clip(0, 0, 200, 80))
    hidden = text(102, 40, "Zavišinė.", hidden=True)
    drawn = (
        GRID,
        *clipped,
        text(102, 4, "Tubiai,"),
        text(102, 16, "Valkaičiai,"),
        text(102, 28, "Vilainiai, "),
        hidden,
        record(34, -1),
        text(110, 45, "14"),
    )
    assert [t for t, _ in read(*drawn)] == ["", "Tubiai, Valkaičiai, Vilainiai,  Zavišinė.", "14"]
    # Its line counts for what fits.
    assert emf.cells(picture(*drawn))[1].full
    # Not clipped any more, or clipped outside the table: it is nobody's.
    for away in ((*clipped, record(34, -1)), (*clipped, UNCLIP), (clip(300, 0, 400, 40),)):
        with pytest.raises(ValueError, match="hidden text"):
            read(GRID, *away, hidden)
    # One without characters says nothing.
    assert len(read(GRID, text(0, 0, "  ", hidden=True))) == 3


def test_a_cells_text_is_put_together_line_by_line():
    found = read(
        GRID,
        # Drawn out of order; "Šlapaberžė" in two pieces, the words of a line and two lines.
        text(5, 20, "Tubiai"),
        text(41, 4, "beržė,"),  # a pixel higher: still the same line, after "Šlapa"
        text(5, 5, "Šlapa", width=36),
        text(110, 5, "2", width=6),
        text(116, 5, "8"),
        text(130, 5, "30"),
    )
    assert [t for t, _ in found] == ["Šlapaberžė, Tubiai", "28 30", ""]


def test_the_colour_of_each_character():
    drawn = (
        GRID,
        text(110, 5, "7"),
        color(RED),
        text(110, 20, "21"),
        color(BLACK),
        text(110, 45, "4"),
    )
    _, first, second = emf.cells(picture(*drawn))
    assert (first.text, first.colors) == ("7 21", ["000000", "000000", "ff0000", "ff0000"])
    assert second.colors == ["000000"]
    # The colour before a saved state comes back with it.
    saved = (record(33), color(RED), record(34, -1), text(110, 5, "7"))
    assert emf.cells(picture(GRID, *saved))[1].colors == ["000000"]


def test_a_line_outside_the_table_is_a_cell_of_its_own():
    title = text(10, 100, "2027 M."), text(60, 100, "GRAFIKAI")
    assert read(GRID, *title)[-1] == ("2027 M. GRAFIKAI", (10, 100, 108, 110))


def test_a_cell_full_to_its_last_line():
    def full(*texts):
        return emf.cells(picture(pen(BLACK), box(0, 0, 100, 40), *texts))[0].full

    lines = [text(5, y, "Ledai,") for y in (2, 13, 24)]
    assert full(*lines)
    assert not full(*lines[:2])
    assert not full()
    assert len(read(GRID, font(False), fill())) == 3  # skipped
    # In the middle of its cell: the room above and below is what a line more would take.
    assert not full(text(5, 9, "a"), text(5, 20, "b"))


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"PK\3\4" + bytes(60), "not an EMF picture"),
        (picture(GRID)[: -len(END)], "without its end"),
        (header() + struct.pack("<2I", 27, 400), "record of 400 bytes"),
        (header() + struct.pack("<2I", 27, 0) + END, "record of 0 bytes"),
        (picture(pen(BLACK), line(0, 0, 50, 50)), "slanted"),
        (picture(GRID, text(5, 5, "abc", options=0x10)), "glyph numbers"),
        (picture(GRID, text(5, 5, "abc", length=40)), "40 characters"),
        (picture(font(True)), "struck-out"),
        (picture(fill(image=40)), "an image"),
        (picture(record(75, 48, 5)), "clipped to a region"),
        (picture(record(70, 16, 0x2B464D45, 0x4036, 12, form="<4I")), "EMF\\+"),
        (picture(record(17, 8)), "don't read: 17"),  # another scale: SETMAPMODE
        (picture(record(10, 5, 0)), "origin moved"),
        (picture(record(34, -1)), "didn't save"),
        (picture(record(70, 16, 0x2B464D45, 0x4008 + 0x14, 12, form="<4I")), "EMF\\+"),
        # An L: a square missing from the corner of what the lines close off.
        (
            picture(pen(BLACK), box(0, 0, 100, 100), line(50, 0, 50, 50), line(50, 50, 100, 50)),
            "isn't a rectangle",
        ),
    ],
)
def test_anything_else_fails(content, message):
    with pytest.raises(ValueError, match=message):
        emf.cells(content)
