"""Reads the table of a picture in Windows' EMF format, which a Word document can have in place of
a table (a range of cells pasted from Excel "as a picture"): Kėdainių r.'s files of 2027.

Such a picture isn't an image but the list of the drawing calls that make it, so the table is in it
exactly, with nothing to recognise: each text as its characters, with its place and colour
(EMR_EXTTEXTOUTW), and the cells' borders as black lines (EMR_MOVETOEX, EMR_LINETO). Excel draws
the sheet's own faint grid too, in grey, which isn't read.

    header, ..., SETTEXTCOLOR 0000ff, EXTTEXTOUTW (634, 460) "24", ..., MOVETOEX (274, 85),
    LINETO (274, 729), ..., EOF

The cells are the areas the lines close off (cells): merged ones are one, whatever they span.
Excel clips each text to its cell. A line of a list that doesn't fit is in the file all the same,
outside the clip, where the picture doesn't show it (Vilainių sen.'s "Zavišinė."): it has no
bounds, and the clip says whose it is.

Strict: a record that changes the scale or can hold text we don't read, struck-out text, a hidden
text of no cell, a cell that isn't a rectangle, and a file cut short raise ValueError. Only plain
fills and what sets the drawing up are skipped. [MS-EMF] describes the format."""

from __future__ import annotations

import struct
from collections.abc import Iterator
from dataclasses import dataclass, field

_MOVE_TO, _LINE_TO, _SAVE, _RESTORE, _END = 27, 54, 33, 34, 14
_TEXT_COLOR, _TEXT = 24, 84
_SELECT, _PEN, _BRUSH, _FONT, _DELETE = 37, 38, 39, 82, 40
_WINDOW_ORIGIN = 10
_CLIP_TO, _CLIP_REGION, _FILL = 30, 75, 76
# Settings that don't move or resize what comes after: the header, comments, the background, the
# raster mode and text alignment.
_IGNORED = frozenset({1, 18, 20, 22, 25, 70})
_COMMENT = 70
# Two texts of a line are one word if the second starts where the first ends, give or take this.
_GAP = 3


@dataclass
class Text:
    """A text the picture draws: where, and its colour ("ff0000")."""

    left: int
    top: int
    right: int
    bottom: int
    text: str
    color: str
    # Of a hidden one, the rectangle it was clipped to: its cell's.
    clip: tuple[int, int, int, int] | None = None

    @property
    def middle(self) -> tuple[float, float]:
        """A point of the cell it is in."""
        left, top, right, bottom = self.clip or (self.left, self.top, self.right, self.bottom)
        return (left + right) / 2, (top + bottom) / 2


@dataclass
class Cell:
    """A cell of the table: its edges, its text, the colour of each character, and whether it is
    `full`: another line wouldn't fit."""

    left: int
    top: int
    right: int
    bottom: int
    text: str = ""
    colors: list[str] = field(default_factory=list)
    full: bool = False


@dataclass(frozen=True)
class _Line:
    x0: int
    y0: int
    x1: int
    y1: int


def is_emf(content: bytes) -> bool:
    return content[:4] == b"\x01\0\0\0" and content[40:44] == b" EMF"


def _records(content: bytes) -> Iterator[tuple[int, bytes]]:
    at = 0
    while True:
        if at + 8 > len(content):
            raise ValueError("an EMF picture without its end")
        kind, size = struct.unpack_from("<II", content, at)
        if size < 8 or size % 4 or at + size > len(content):
            raise ValueError(f"an EMF record of {size} bytes at {at}")
        yield kind, content[at : at + size]
        if kind == _END:
            return
        at += size


def _draws(comment: bytes) -> bool:
    """Whether a comment has EMF+ records (GDI+'s, next to the plain ones) that draw something: Word
    writes those that begin, end and set it up, and leaves the drawing to the plain ones."""
    if comment[12:16] != b"EMF+":
        return False
    at, end = 16, 12 + struct.unpack_from("<I", comment, 8)[0]
    while at + 12 <= end:
        kind, _, size = struct.unpack_from("<2HI", comment, at)
        # Clear (0x4009) to DrawString (0x401c), and DrawDriverString.
        if 0x4009 <= kind <= 0x401C or kind == 0x4036 or size < 12:
            return True
        at += size
    return False


def _rgb(color: int) -> str:
    red, green, blue = color & 0xFF, color >> 8 & 0xFF, color >> 16 & 0xFF
    return f"{red:02x}{green:02x}{blue:02x}"


def read(content: bytes) -> tuple[list[Text], list[_Line]]:
    """The texts, hidden ones too, and the black lines of the picture, in its order."""
    if not is_emf(content):
        raise ValueError("not an EMF picture")
    texts: list[Text] = []
    lines: list[_Line] = []
    color, position, pen = "000000", (0, 0), ""
    clip: tuple[int, int, int, int] | None = None
    height = 0  # of the last visible text
    pens: dict[int, str] = {}
    saved: list[tuple] = []
    for kind, record in _records(content):
        if kind == _TEXT:
            left, top, right, bottom = struct.unpack_from("<4i", record, 8)
            length, offset = struct.unpack_from("<2I", record, 44)
            if offset + 2 * length > len(record):
                raise ValueError(f"an EMF text of {length} characters in {len(record)} bytes")
            (options,) = struct.unpack_from("<I", record, 52)
            if options & 0x10:  # ETO_GLYPH_INDEX: numbers of the font's glyphs, not characters
                raise ValueError("an EMF text of glyph numbers")
            text = record[offset : offset + 2 * length].decode("utf-16-le")
            if not text.strip():
                continue
            if left <= right and top <= bottom:
                height = bottom - top
                texts.append(Text(left, top, right, bottom, text, color))
            elif clip is None:
                raise ValueError(f"a hidden text of an EMF picture in no cell: {text!r}")
            else:  # no bounds, as none of it shows: only the point it starts from
                x, y = struct.unpack_from("<2i", record, 36)
                texts.append(Text(x, y, x, y + height, text, color, clip))
        elif kind == _TEXT_COLOR:
            color = _rgb(struct.unpack_from("<I", record, 8)[0])
        elif kind == _MOVE_TO:
            position = struct.unpack_from("<2i", record, 8)
        elif kind == _LINE_TO:
            to = struct.unpack_from("<2i", record, 8)
            if pen == "000000":
                (x0, y0), (x1, y1) = sorted((position, to))
                if x0 != x1 and y0 != y1:
                    raise ValueError(f"a slanted line of an EMF picture: {position} - {to}")
                lines.append(_Line(x0, y0, x1, y1))
            position = to
        elif kind == _PEN:
            number, _, _, _, value = struct.unpack_from("<2I2iI", record, 8)
            pens[number] = _rgb(value)
        elif kind == _SELECT:
            (number,) = struct.unpack_from("<I", record, 8)
            if number in pens:
                pen = pens[number]
            elif number in (0x80000006, 0x80000007, 0x80000008):  # the stock white, black, none
                pen = {0x80000006: "ffffff", 0x80000007: "000000"}.get(number, "")
        elif kind == _DELETE:
            pens.pop(struct.unpack_from("<I", record, 8)[0], None)
        elif kind in (_BRUSH, _FONT):
            # The number may have been a pen's.
            pens.pop(struct.unpack_from("<I", record, 8)[0], None)
            if kind == _FONT and record[34]:
                raise ValueError("struck-out text in an EMF picture")
        elif kind == _CLIP_TO:
            left, top, right, bottom = struct.unpack_from("<4i", record, 8)
            if clip:
                left, top = max(left, clip[0]), max(top, clip[1])
                right, bottom = min(right, clip[2]), min(bottom, clip[3])
            clip = (left, top, right, bottom)
        elif kind == _CLIP_REGION:
            if struct.unpack_from("<2I", record, 8) != (0, 5):  # no region: nothing is clipped
                raise ValueError("an EMF picture clipped to a region")
            clip = None
        elif kind == _FILL:
            if struct.unpack_from("<I", record, 96)[0]:
                raise ValueError("an image in an EMF picture")
        elif kind == _SAVE:
            saved.append((color, position, pen, clip))
        elif kind == _RESTORE:
            (count,) = struct.unpack_from("<i", record, 8)
            if not -len(saved) <= count < 0:
                raise ValueError(f"an EMF picture restores a state it didn't save: {count}")
            color, position, pen, clip = saved[count]
            del saved[count:]
        elif kind == _WINDOW_ORIGIN:
            if struct.unpack_from("<2i", record, 8) != (0, 0):
                raise ValueError("an EMF picture with its origin moved")
        elif kind == _COMMENT and _draws(record):
            raise ValueError("an EMF picture drawn by its EMF+ records")
        elif kind != _END and kind not in _IGNORED:
            raise ValueError(f"an EMF record we don't read: {kind}")
    return texts, lines


def _covered(spans: list[tuple[int, int]], start: int, end: int) -> bool:
    """Whether the spans of a line cover it from `start` to `end`, but for its ends' corners."""
    at = start + 1
    for low, high in sorted(spans):
        if low > at + 1:
            break
        at = max(at, high)
    return at >= end - 1


def cells(content: bytes) -> list[Cell]:
    """The cells of the picture's table that the lines close off, from the top, left to right, with
    the texts in them. A line of text outside the table (a title over it) is a cell of its own."""
    texts, lines = read(content)
    across: dict[int, list[tuple[int, int]]] = {}
    down: dict[int, list[tuple[int, int]]] = {}
    for line in lines:
        if line.y0 == line.y1:
            across.setdefault(line.y0, []).append((line.x0, line.x1))
        else:
            down.setdefault(line.x0, []).append((line.y0, line.y1))
    xs, ys = sorted(down), sorted(across)
    # The squares between neighbouring lines, joined where no line parts them.
    parent = {(i, j): (i, j) for i in range(len(xs) - 1) for j in range(len(ys) - 1)}

    def root(square: tuple[int, int]) -> tuple[int, int]:
        while parent[square] != square:
            square = parent[square]
        return square

    for i, j in parent:
        if i + 2 < len(xs) and not _covered(down[xs[i + 1]], ys[j], ys[j + 1]):
            parent[root((i + 1, j))] = root((i, j))
        if j + 2 < len(ys) and not _covered(across[ys[j + 1]], xs[i], xs[i + 1]):
            parent[root((i, j + 1))] = root((i, j))
    groups: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for square in parent:
        groups.setdefault(root(square), []).append(square)
    found: list[Cell] = []
    for squares in groups.values():
        columns, rows = {i for i, _ in squares}, {j for _, j in squares}
        if len(squares) != len(columns) * len(rows):
            raise ValueError(f"a cell of an EMF table that isn't a rectangle, at {squares[0]}")
        found.append(Cell(xs[min(columns)], ys[min(rows)], xs[max(columns) + 1], ys[max(rows) + 1]))
    inside: dict[int, list[Text]] = {}
    outside: list[Text] = []
    for text in texts:
        x, y = text.middle
        at = next(
            (n for n, c in enumerate(found) if c.left <= x <= c.right and c.top <= y <= c.bottom),
            None,
        )
        if at is None and text.clip:
            raise ValueError(f"a hidden text of an EMF picture in no cell: {text.text!r}")
        if at is None:
            outside.append(text)
        else:
            inside.setdefault(at, []).append(text)
    for n, mine in inside.items():
        lines = _by_line(mine)
        _write(found[n], lines)
        used = max(t.bottom for t in mine) - min(t.top for t in mine)
        found[n].full = found[n].bottom - found[n].top - used < min(
            t.bottom - t.top for t in lines[-1]
        )
    for line in _by_line(outside):
        left, right = min(t.left for t in line), max(t.right for t in line)
        found.append(Cell(left, min(t.top for t in line), right, max(t.bottom for t in line)))
        _write(found[-1], [line])
    return sorted(found, key=lambda c: (c.top, c.left))


def _by_line(texts: list[Text]) -> list[list[Text]]:
    """The texts line by line, from the top, each line's from the left."""
    lines: list[list[Text]] = []
    for text in sorted(texts, key=lambda t: (t.top + t.bottom, t.left)):
        middle = (text.top + text.bottom) / 2
        if lines and lines[-1][0].top <= middle <= lines[-1][0].bottom:
            lines[-1].append(text)
        else:
            lines.append([text])
    return [sorted(line, key=lambda t: t.left) for line in lines]


def _write(cell: Cell, lines: list[list[Text]]) -> None:
    """Puts the texts of a cell together, the words of two lines a space apart."""
    for line in lines:
        before = None
        for text in line:
            if cell.text and (before is None or text.left > before.right + _GAP):
                cell.text += " "
                cell.colors.append(cell.colors[-1])
            cell.text += text.text
            cell.colors += [text.color] * len(text.text)
            before = text
