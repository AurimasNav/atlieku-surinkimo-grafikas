"""Telšių regionas: schedules published by the regional waste centre, UAB „Telšių regiono
atliekų tvarkymo centras“ (TRATC), for Mažeikių r., Telšių r., Plungės r. and Rietavo sav.

Its page for each municipality links one spreadsheet per waste type and calendar year, agreed
with the companies that do the collecting (2026 in Mažeikių r.: UAB „Ecoservice“ mixed and
food waste, UAB „Virginijus ir Ko“ packaging and glass):

    2027-MKA-grafikas-MAZEIKIAI.xlsx              mixed household waste
    2027-bioskaidzios-atliekos-MAZEIKIAI.xlsx     food and green waste (one container)
    Mazeikiai_pakuociu-grafikas-_2026.xlsx        packaging and glass
    2027-Stambiagabariciu-grafikas-MAZEIKIAI.xlsx bulky waste: by registration, not read
    2026-misriu_KP_SP_viesinimui-07.xlsx          Telšių r.: mixed waste, packaging ("KP") and
                                                  glass ("SP") in one file
    Kopija-Plunge-2026-grafikas-003-3.xlsx        a name that says nothing: the title above its
                                                  table does ("... pakuočių ir stiklo atliekų
                                                  išvežimo paslaugos grafikas 2026 m.")
    2027-m.-indiv-bioskaidzios-grafikas-PLUNGE.xlsx
                                                  Plungės r.: food and green waste of private
                                                  houses
    2027-m.-daugiabuciai-bioskaidzios-grafikas-Plunge.xlsx
                                                  and of apartment buildings: not read (below)
    Telsiu_maisto_atlieku_grafikas_2027_Tinklapiui.xlsx
                                                  Telšių r.: food and green waste of Telšiai's
                                                  streets, two villages and five garden
                                                  communities

Telšių r.'s green and food waste schedule for 2026 is a calendar PDF, which isn't read; the one
for 2027 is a spreadsheet like the others.

A spreadsheet for apartment buildings alone ("daugiabučiai" in its name, not "indiv") is the
schedule of their shared containers: Plungės r. 2027 has one column, "Plungės miesto
daugiabučiai", with the months in rows and a day or a weekday rule ("1/sav pirmad.") for no
list of places. It is left out by its name, as bulky waste is, without a warning when a file of
the same kind and year is linked next to it: a warning about a file keeps its name, so it would
come back with every year's file. Next to that file of private houses, it would otherwise be
taken for a correction of it. Alone, it may be the only schedule of that kind for its year (or a
combined one named oddly), so it is not read with a warning.

A sheet is a table of routes with the days of every month:

    Nr. | Maršrutas                              | Sausis | Vasaris | Kovas     | ...
    1   | Žagarėlės g. miesto sen., Neries g., ... | 5; 19  | 2; 16   | 2; 16; 30 | ...
    7   | Lendriškiai, Laižuva, Barystės, ...     | 11     | 8       | 8         | ...

Files with several waste types have a row per type and route (the next ones without the
route's text), told apart by a column "Atliekų rūšis" ("Pakuočių atliekos", "Stiklo pakuotė",
"Mišrios komunalinės atliekos") or "Atliekos" ("mišrios", "KP", "SP"). Routes of the shared
containers of apartment buildings (weekdays instead of dates, and no list of places) and of
businesses aren't read.

A route is a list of streets of the municipality's town and of villages (locations.RouteList),
or of the villages of each eldership after its name, "Šateikių sen.: Aleksandravo k., ..."
(locations.SectionRoutes): the mixed waste files of Plungės r. and Rietavo sav. Next year's
files appear in autumn with the routes renumbered and reworded: a route that covers the same
places as one of this year's continues it, as does one that covers all of its places and more
(combine).

The four municipalities are written to one <out>/schedule.json and <out>/addresses.json, in
the format of the Vilniaus r. files, a part (model.Provider) each: the app downloads one file
for the region, and a municipality whose build fails keeps its part of yesterday's file.
Run: python -m schedule_pipeline.tratc --out ../site/mazeikiu-r
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import re
import zipfile
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import cache, partial
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from typing import NamedTuple
from urllib.parse import unquote, urljoin, urlsplit

import openpyxl

from . import addresses as address_points
from . import build, failure, http, snapshot
from .dates import MONTH_NAMES, WEEKDAY_NAMES, parse_month, parse_weekdays
from .locations import Index, MixedRoutes, RouteList, SectionRoutes, _typo
from .model import Area, Kind, ParseResult, Provider, SourceFile, clean_text
from .registry import Registry, fold

PAGES = "https://tratc.lt/atlieku-surinkimo-grafikai/"
PAGE_URL = f"{PAGES}atlieku-surinkimo-grafikai-mazeikiai/"
# Yesterday's data, for the part of a municipality whose build fails today.
PUBLISHED_URL = f"{build.PUBLISHED_URL}/mazeikiu-r"
COMPANY = "UAB „Telšių regiono atliekų tvarkymo centras“"
# Food waste is collected from the bins handed out to the private houses that ask for one
# (https://tratc.lt/telsiu-gyventojams-jau-pradeti-dalinti-nauji-konteineriai,
# https://tratc.lt/plungiskiams-jau-pradeti-dalinti-nauji-konteineriai) and from shared
# containers at apartment buildings, which have a schedule of their own or none (Plungės r.'s
# page links its 2027 routes as "INDIVIDUALŪS NAMAI", next to one for "DAUGIABUČIAI" that names
# no street). So the food waste routes name every street they serve, also in the towns whose
# routes of other kinds leave served streets out (locations.MixedRoutes): a street of Telšiai or
# Plungė that no food waste route names has none of them, as in Mažeikiai.
LISTED_KINDS: tuple[Kind, ...] = ("food",)


@dataclass(frozen=True)
class Municipality:
    """What differs per municipality: its page, whom its schedules serve, and how much of
    them to expect."""

    provider: Provider
    register: tuple[str, int]  # the Address Register's name and code
    registry_file: Path
    addresses_file: Path
    # Fewer routes of a kind than this, this year or in next year's file, means the format
    # changed and the parser or the matching missed rows.
    min_areas: dict[Kind, int]
    # Settlements that must get a mixed waste schedule.
    min_household_places: int
    min_address_points: int
    # Kinds of schedule in a file of each kind, where a file has more than one.
    file_kinds: dict[Kind, tuple[Kind, ...]] = field(
        default_factory=lambda: {"packaging": ("packaging", "glass")}
    )

    @property
    def label(self) -> str:
        """Its name, for the job summary."""
        return self.provider.municipality


MAZEIKIAI = Municipality(
    Provider(
        id="mazeikiai",
        name=COMPANY,
        url=PAGE_URL,
        municipality="Mažeikių r.",
        # Every eldership of the municipality (register names).
        elderships=frozenset(
            {
                "Laižuvos",
                "Mažeikių",
                "Mažeikių apylinkės",
                "Reivyčių",
                "Sedos",
                "Šerkšnėnų",
                "Tirkšlių",
                "Viekšnių",
                "Židikų",
            }
        ),
        route_town="Mažeikiai",
        kinds=("household", "packaging", "glass", "food"),
        listed_kinds=LISTED_KINDS,
    ),
    snapshot.MAZEIKIAI_MUNICIPALITY,
    snapshot.MAZEIKIAI_REGISTRY_FILE,
    snapshot.MAZEIKIAI_ADDRESSES_FILE,
    # The 2026 and 2027 files had 21-22 mixed waste routes, 17 packaging and 17 glass routes
    # and 4 food waste routes (Mažeikiai town only), and gave a mixed waste schedule to 131 of
    # the 190 settlements.
    min_areas={"household": 15, "packaging": 12, "glass": 12, "food": 3},
    min_household_places=100,
    # About 19,900 addresses in 2026.
    min_address_points=10_000,
)
TELSIAI = Municipality(
    Provider(
        id="telsiai",
        name=COMPANY,
        url=f"{PAGES}atlieku-surinkimo-grafikai-telsiai/",
        municipality="Telšių r.",
        elderships=frozenset(
            {
                "Degaičių",
                "Gadūnavo",
                "Luokės",
                "Nevarėnų",
                "Ryškėnų",
                "Telšių miesto",
                "Tryškių",
                "Upynos",
                "Varnių",
                "Viešvėnų",
                "Žarėnų",
            }
        ),
        route_town="Telšiai",
        section_town="Telšiai",
        # The register's D. Poškos g. (Dionizo Poškos), which the files write "D.Poškaus".
        aliases=(("Poškaus", "Poškos"),),
        kinds=("household", "packaging", "glass", "food"),
        listed_kinds=LISTED_KINDS,
    ),
    snapshot.TELSIAI_MUNICIPALITY,
    snapshot.TELSIAI_REGISTRY_FILE,
    snapshot.TELSIAI_ADDRESSES_FILE,
    # 2026: 20 routes, each with mixed waste, packaging and glass dates, which gave a mixed
    # waste schedule to 232 of the 393 settlements (16,100 of the 16,700 addresses). 2027 also
    # has 4 food waste routes, from 21 January: Telšiai's streets, Siraičiai and Berkinėnai, and
    # five garden communities.
    min_areas={"household": 15, "packaging": 15, "glass": 15, "food": 3},
    min_household_places=200,
    # About 16,700 addresses in 2026.
    min_address_points=9_000,
    file_kinds={"household": ("household", "packaging", "glass")},
)
PLUNGE = Municipality(
    Provider(
        id="plunge",
        name=COMPANY,
        url=f"{PAGES}atlieku-surinkimo-grafikai-plunge/",
        municipality="Plungės r.",
        elderships=frozenset(
            {
                "Alsėdžių",
                "Babrungo",
                "Kulių",
                "Nausodžio",
                "Paukštakių",
                "Platelių",
                "Plungės miesto",
                "Stalgėnų",
                "Šateikių",
                "Žemaičių Kalvarijos",
                "Žlibinų",
            }
        ),
        route_town="Plungė",
        section_town="Plungė",
        kinds=("household", "packaging", "glass", "food"),
        listed_kinds=LISTED_KINDS,
    ),
    snapshot.PLUNGE_MUNICIPALITY,
    snapshot.PLUNGE_REGISTRY_FILE,
    snapshot.PLUNGE_ADDRESSES_FILE,
    # 2026: 12 mixed waste routes (13 in 2027), 13 packaging and 13 glass routes and 5 food
    # waste routes (Plungė and a few villages), which gave a mixed waste schedule to 185 of the
    # 201 settlements.
    min_areas={"household": 9, "packaging": 10, "glass": 10, "food": 3},
    min_household_places=150,
    # About 14,100 addresses in 2026.
    min_address_points=8_000,
)
RIETAVAS = Municipality(
    Provider(
        id="rietavas",
        name=COMPANY,
        url=f"{PAGES}atlieku-surinkimo-grafikai-rietavas/",
        municipality="Rietavo sav.",
        elderships=frozenset({"Daugėdų", "Medingėnų", "Rietavo", "Rietavo miesto", "Tverų"}),
        route_town="Rietavas",
        section_town="Rietavas",
        listed_kinds=LISTED_KINDS,
    ),
    snapshot.RIETAVAS_MUNICIPALITY,
    snapshot.RIETAVAS_REGISTRY_FILE,
    snapshot.RIETAVAS_ADDRESSES_FILE,
    # 2026: 4 mixed waste, 4 packaging and 4 glass routes, which gave a mixed waste schedule
    # to 88 of the 108 settlements.
    min_areas={"household": 3, "packaging": 3, "glass": 3},
    min_household_places=60,
    # About 3,500 addresses in 2026.
    min_address_points=2_000,
)
MUNICIPALITIES = (MAZEIKIAI, TELSIAI, PLUNGE, RIETAVAS)
PROVIDER = MAZEIKIAI.provider


# --- the page ----------------------------------------------------------------


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        href = dict(attrs).get("href")
        if tag == "a" and href:
            self.links.append(href)


def _name_words(name: str) -> tuple[str, list[str]]:
    folded = fold(name.replace("_", " "))  # "2028_MKA_grafikas.xlsx"
    return folded, folded.split()


def is_bulky(name: str) -> bool:
    """Bulky waste ("stambiagabaritės", "didelių gabaritų", "DGA") is collected by registration
    and isn't read. Any word starting "stambi": Rietavo sav. 2027 is
    "2027-stambiagariciu-atlieku-grafikas-Rietavas.xlsx". A name or title that also names a kind
    we read ("2028-MKA-ir-dideliu-gabaritu-grafikas.xlsx", a mixed waste title with a note on
    bulky waste) is that kind's."""
    _, words = _name_words(name)
    bulky = "dga" in words or any(w.startswith("stambi") or "gabarit" in w for w in words)
    return bulky and _by_name(name) is None


def for_apartment_blocks(name: str) -> bool:
    """A schedule of the shared containers of apartment buildings alone ("2027-m.-daugiabuciai-
    bioskaidzios-grafikas-Plunge.xlsx"): no list of places, so it isn't read (as the _SHARED
    routes aren't). Not one that is for private houses too ("indiv")."""
    folded, _ = _name_words(name)
    return "daugiabu" in folded and "indiv" not in folded


def left_out(name: str) -> bool:
    """A spreadsheet that isn't read, by its name. Without a warning, but for a file for
    apartment buildings that no other file of its kind and year is linked next to (download)."""
    return is_bulky(name) or for_apartment_blocks(name)


def classify(name: str) -> Kind | None:
    """By file name, or by the title above a table. "MKA" is "mišrios komunalinės
    atliekos"."""
    return None if left_out(name) else _by_name(name)


def _by_name(name: str) -> Kind | None:
    folded, words = _name_words(name)
    if "pakuo" in folded or "stikl" in folded:
        return "packaging"
    # "bioskaidžių", "biologiškai"; not inside a word ("stambios").
    if any(w.startswith("bio") for w in words) or "maist" in folded:
        return "food"
    if "misri" in folded or "mka" in words:
        return "household"
    return None


def file_year(name: str) -> int | None:
    years = {int(y) for y in re.findall(r"(?<!\d)(20\d{2})(?!\d)", name)}
    return years.pop() if len(years) == 1 else None


def spreadsheets(html: str, page_url: str = PAGE_URL) -> list[tuple[str, str]]:
    """(url, file name) of the spreadsheets the page links to (the PDFs next to them are the
    same tables, harder to read)."""
    collector = _Links()
    collector.feed(html)
    found: dict[str, str] = {}
    for href in collector.links:
        url = urljoin(page_url, href)
        path = PurePosixPath(unquote(urlsplit(url).path))
        if path.suffix.lower() == ".xlsx" and "/uploads/" in path.as_posix():
            found.setdefault(url, path.name)
    return list(found.items())


def find_files(
    html: str, page_url: str = PAGE_URL, unknown: list[str] | None = None
) -> list[SourceFile]:
    """The schedule spreadsheets linked from the page, by their names. Names of spreadsheets
    that are no kind of schedule we know are added to `unknown`."""
    files: list[SourceFile] = []
    for url, name in spreadsheets(html, page_url):
        kind = classify(name)
        if kind is not None:
            files.append(SourceFile(kind=kind, url=url, file_name=name))
        elif unknown is not None and not left_out(name):
            unknown.append(name)
    return files


def classify_content(content: bytes) -> Kind | None:
    """By the title above the table of the first sheet that has one."""
    try:
        workbook = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
    except (zipfile.BadZipFile, KeyError, ValueError, OSError):  # not a spreadsheet
        return None
    for sheet in workbook.worksheets:
        if sheet.sheet_state != "visible":
            continue
        texts = [[clean_text(c) for c in row] for row in _visible_rows(sheet)]
        header = _month_row(texts)
        if header is not None:
            return classify(" ".join(c for row in texts[:header] for c in row if c))
    return None


def bulky_content(content: bytes) -> bool:
    """Bulky waste under a name that doesn't say so, by a sheet's name and the title above its
    table ("Rietavo raj. DGA": "RIETAVO SAVIVALDYBĖS DIDELIŲ GABARITŲ SURINKIMO GRAFIKAS",
    rounds in April and September), naming no other kind. Not a file with a table of 6 months
    or more on any sheet: that is a schedule whose title classify_content couldn't name, and it
    must not go unnoticed."""
    try:
        workbook = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
    except (zipfile.BadZipFile, KeyError, ValueError, OSError):  # not a spreadsheet
        return False
    sheets = [
        (sheet.title, _visible_rows(sheet))
        for sheet in workbook.worksheets
        if sheet.sheet_state == "visible"
    ]
    if any(
        _month_row([[clean_text(c) for c in row] for row in rows]) is not None for _, rows in sheets
    ):
        return False
    for name, rows in sheets:
        title = [name]
        for row in rows[:8]:
            cells = [clean_text(c) for c in row if c is not None]
            if any("marsrut" in fold(c) for c in cells):  # the table's header
                break
            title += cells
        text = " ".join(title)
        if is_bulky(text):
            return True
    return False


def _uploaded(file: SourceFile) -> str:
    """ "2026/09" from ".../uploads/2026/09/name.xlsx": when the file was put on the site."""
    match = re.search(r"/uploads/(\d{4}/\d{2})/", file.url)
    return match.group(1) if match else ""


def select_files(files: list[SourceFile], today: date) -> tuple[list[SourceFile], list[str]]:
    """Per kind, the files of this year and later; if there are none, the newest one. Of two
    files for the same year (a correction linked next to the original), the one uploaded
    last, or linked last."""
    selected: list[SourceFile] = []
    warnings: list[str] = []
    for kind in sorted({f.kind for f in files}):
        years = {f.url: file_year(f.file_name) for f in files if f.kind == kind}
        mine = [f for f in files if f.kind == kind and years[f.url]]
        warnings += [
            f"{f.file_name}: no year in the file name; not read"
            for f in files
            if f.kind == kind and not years[f.url]
        ]
        running = [f for f in mine if years[f.url] >= today.year]
        if not running and mine:
            newest = max(years[f.url] for f in mine)
            running = [f for f in mine if years[f.url] == newest]
        if mine and max(years[f.url] for f in running) < today.year:
            warnings.append(f"no {kind} schedule for {today.year} on the page")
        for year in sorted({years[f.url] for f in running}):
            same = [f for f in running if years[f.url] == year]
            newest = max(enumerate(same), key=lambda item: (_uploaded(item[1]), item[0]))[1]
            warnings += [
                f"{f.file_name}: not read, {newest.file_name} is a newer {kind} schedule for {year}"
                for f in same
                if f is not newest
            ]
            selected.append(newest)
    return selected, warnings


def download(
    municipality: Municipality, today: date, keep_days: int
) -> tuple[list[tuple[SourceFile, bytes]], list[str]]:
    page = municipality.provider.url
    html = http.get(page, timeout=60).decode("utf-8", errors="replace")
    files: list[SourceFile] = []
    fetched: dict[str, bytes] = {}
    warnings: list[str] = []
    for url, name in spreadsheets(html, page):
        kind = classify(name)
        if kind is None and not left_out(name):
            # A name that doesn't tell ("Kopija-Plunge-2026-grafikas-003-3.xlsx"): the title
            # of its table does. A new way of naming the files must not go unnoticed.
            # Bulky waste whose name doesn't say so is left out by its title.
            fetched[url] = http.get(url, timeout=60)
            kind = classify_content(fetched[url])
            if kind is None and not bulky_content(fetched[url]):
                warnings.append(f"{name}: a spreadsheet of no kind we know; not read")
        if kind is not None:
            files.append(SourceFile(kind=kind, url=url, file_name=name))
    # A file for apartment buildings alone is left out next to the file of its kind and year
    # that is read; alone, it may be the only schedule of that year: say so.
    for _, name in spreadsheets(html, page):
        if for_apartment_blocks(name) and not is_bulky(name):
            kind, year = _by_name(name), file_year(name)
            if kind and not any(f.kind == kind and file_year(f.file_name) == year for f in files):
                warnings.append(
                    f"{name}: for apartment buildings alone, and no other {kind} schedule"
                    f" for {year}; not read"
                )
    selected, select_warnings = select_files(files, today)
    sources = [(f, fetched.get(f.url) or http.get(f.url, timeout=60)) for f in selected]
    return sources, warnings + select_warnings


# --- the spreadsheets ----------------------------------------------------------


def parse_days(value: object) -> list[int]:
    """A month cell: 28, "5; 19", "3;31" or "3; 17;31", or 14.28, two days typed with a dot
    that the spreadsheet took for a number (or "6.20", such a number as its cell shows it, the
    trailing zero the number lost). Raises ValueError for anything else, so a format change
    fails loudly."""
    if value is None:
        return []
    if isinstance(value, bool | datetime | date):
        raise ValueError(f"unrecognised day list: {value!r}")
    if isinstance(value, int | float):
        two = re.fullmatch(r"(\d{1,2})\.(\d{2})", repr(value))
        if value == int(value):
            days = [int(value)]
        elif two and int(two[1]) < int(two[2]):
            days = [int(two[1]), int(two[2])]
        else:
            raise ValueError(f"unrecognised day list: {value!r}")
    else:
        compact = re.sub(r"\s+", "", str(value))
        if not compact:
            return []
        # "6.20": a number shown with two decimals (pratc._as_shown), read as 14.28 is.
        two = re.fullmatch(r"(\d{1,2})\.(\d{2})", compact)
        if two and int(two[1]) < int(two[2]):
            days = [int(two[1]), int(two[2])]
        elif not re.fullmatch(r"\d{1,2}([;,]\d{1,2})*[;,]?", compact):
            raise ValueError(f"unrecognised day list: {value!r}")
        else:
            days = [int(d) for d in re.split(r"[;,]", compact) if d]
    if not all(1 <= d <= 31 for d in days):
        raise ValueError(f"day out of range in {value!r}")
    return days


def _visible_rows(sheet) -> list[list[object]]:
    """Cell values, with hidden columns and rows emptied: the files of this publisher keep
    stale numbers in columns hidden from the reader."""
    hidden: set[int] = set()
    for dimension in sheet.column_dimensions.values():
        if dimension.hidden:
            hidden |= set(range(dimension.min or 0, (dimension.max or dimension.min or 0) + 1))
    hidden_rows = {i for i, dimension in sheet.row_dimensions.items() if dimension.hidden}
    return [
        [None if i in hidden or line in hidden_rows else value for i, value in enumerate(row, 1)]
        for line, row in enumerate(sheet.iter_rows(values_only=True), start=1)
    ]


def _month_row(texts: list[list[str]]) -> int | None:
    """The row of the months' names, at the top of the table."""
    return next(
        (i for i, row in enumerate(texts) if sum(1 for c in row if parse_month(c)) >= 6), None
    )


def month_columns(cells: list[str], where: str) -> list[tuple[int, int]]:
    """(column, month) of the row of the months' names. A title one letter off is its month
    (Panevėžio r.'s food waste: "Balanadis"), if the name has 7 letters or more (_typo), and so is
    one without its diacritics. Strict: a month twice, out of order or left out between two
    others raises ValueError, or the dates below a title that isn't read would be lost without a
    word. For one left out at an end: _beside_the_months."""
    months = []
    for i, cell in enumerate(cells):
        key = fold(cell)
        close = (m for m, n in enumerate(MONTH_NAMES, 1) if key == fold(n) or _typo(key, fold(n)))
        if month := parse_month(cell) or next(close, None):
            months.append((i, month))
    found = [m for _, m in months]
    if found != list(range(found[0], found[0] + len(found))):
        raise ValueError(f"{where}: unexpected month columns {cells}")
    return months


def _beside_the_months(row: list[object], months: list[tuple[int, int]], others: set[int]) -> str:
    """The days a route's row has in the column just before its first month or just after the
    last, but for the columns of `others`: of a month whose title isn't read ("Leipa"). "" if
    none. A month that is over may be a hidden column, which is empty here (_visible_rows)."""
    for i in (months[0][0] - 1, months[-1][0] + 1):
        if 0 <= i < len(row) and i not in others:
            with contextlib.suppress(ValueError):
                if parse_days(row[i]):
                    return clean_text(row[i])
    return ""


def _row_kind(text: str) -> Kind | None:
    folded = fold(text)
    if "stikl" in folded or folded == "sp":
        return "glass"
    if "pakuo" in folded or folded == "kp":
        return "packaging"
    if "misri" in folded:
        return "household"
    return None


# "Plungės m. daugiabučių namų kolektyvinės surinkimo aikštelės": the shared containers of
# apartment buildings, with weekdays ("TREČIADIENIAIS") or dates for no list of places.
_SHARED = re.compile(r"daugiabu|kolektyvin")
# "Plungės raj.sav. juridiniai asmenys (įmonės)": businesses.
_BUSINESSES = re.compile(r"juridin|\bimon")
# Notes in the route column under the table, without dates (Plungės r. 2027 food waste): "Prašome
# konteinerius išstumti iki 8 val. ryto. ...", "Raudonai pažymėti - perkeltas iš kito maršruto."
_NOTE = re.compile(r"(?:prasome|raudonai pazymet)")


def parse_sheet(
    rows: list[list[object]], kind: Kind, title: str, where: str, provider: str = PROVIDER.id
) -> ParseResult:
    texts = [[clean_text(c) for c in row] for row in rows]
    header = _month_row(texts)
    if header is None:
        return ParseResult(areas=[])
    months = month_columns(texts[header], where)
    above = " ".join(c for row in texts[: header + 1] for c in row)
    years = re.findall(r"(?<!\d)(20\d{2})(?!\d)", f"{above} {title}") or re.findall(
        r"(?<!\d)(20\d{2})(?!\d)", where
    )
    if not years:
        raise ValueError(f"{where}: cannot tell the year")
    year = int(years[0])

    # The column titles are in the month row or, with merged cells, in the row above it.
    titles = [
        fold(" ".join(texts[r][i] for r in (header - 1, header) if r >= 0 and i < len(texts[r])))
        for i in range(max(len(row) for row in texts))
    ]
    name_col = next((i for i, t in enumerate(titles) if "marsrutas" in t), None)
    if name_col is None:
        raise ValueError(f"{where}: no route column in {texts[header]}")
    kind_col = next(
        (i for i, t in enumerate(titles) if "atlieku rusis" in t or t == "atliekos"), None
    )
    weekday_col = next((i for i, t in enumerate(titles) if "savaites diena" in t), None)

    areas: dict[str, Area] = {}
    warnings: list[str] = []
    route = ""
    previous: Area | None = None  # the row above
    skipping = False  # the rows of a route that isn't read
    for line_no, (row, cells) in enumerate(
        zip(rows[header + 1 :], texts[header + 1 :], strict=True), start=header + 2
    ):
        # Telšių r. 2027 ends most routes with a slash ("..., Siraičiai)/").
        name = cells[name_col].rstrip(" /")
        if re.match(r"(PASTAB|SUDERINTA)", name) or fold(name).startswith("primename"):
            break
        if fold(name).startswith("kolektyvinio"):
            # Shared containers of apartment buildings: weekday rules for a list of houses.
            warnings.append(f"{where}: the rules for shared containers have no dates; not read")
            break
        values = [row[i] if i < len(row) else None for i, _ in months]
        if not name and not any(clean_text(v) for v in values):
            continue
        if name.isdigit():  # a row that numbers the columns
            continue
        if _NOTE.match(fold(name)) and not any(clean_text(v) for v in values):
            continue  # a note, not a route
        if name:
            shared = bool(_SHARED.search(fold(name)))
            skipping = shared or bool(_BUSINESSES.search(fold(name)))
            if shared:
                warnings.append(f"{where} row {line_no}: shared containers; not read")
        if skipping:
            continue
        if days := _beside_the_months(row, months, {name_col, kind_col, weekday_col} - {None}):
            raise ValueError(
                f"{where} row {line_no}: {days!r} beside the months {texts[header]}: a title that "
                "isn't read"
            )
        row_kind = kind
        # A second line of the row above, for a second date in a month: the other cells are
        # merged with the row above (Plungės r. 2026: "28" over "20" in January).
        more = kind_col is not None and not name and not cells[kind_col] and previous is not None
        if more:
            row_kind = previous.kind
        elif kind_col is not None:
            found = _row_kind(cells[kind_col])
            if found is None:
                raise ValueError(f"{where} row {line_no}: unknown waste type {cells[kind_col]!r}")
            row_kind = found
        elif not name:
            raise ValueError(f"{where} row {line_no}: dates without a route")
        route = name or route
        if not route:
            raise ValueError(f"{where} row {line_no}: dates before the first route")
        area = Area(kind=row_kind, name=route, provider=provider)
        for (_, month), value in zip(months, values, strict=True):
            try:
                for day in parse_days(value):
                    area.dates.add(date(year, month, day))
            except ValueError as error:
                raise ValueError(f"{where} row {line_no}: {error}") from error
        if not area.dates:
            warnings.append(f"{where} row {line_no}: no dates for {route[:60]!r}")
            continue
        if weekday_col is not None:
            weekdays = parse_weekdays(cells[weekday_col])
            if len(weekdays) == 1:
                area.weekday = WEEKDAY_NAMES[weekdays[0]]
        existing = areas.setdefault(area.id, area)
        if existing is not area:
            if not more:
                warnings.append(f"{where} row {line_no}: {route[:60]!r} is listed twice")
            existing.dates |= area.dates
        previous = existing
    return ParseResult(areas=list(areas.values()), warnings=warnings)


def parse_file(source: SourceFile, content: bytes, provider: Provider = PROVIDER) -> ParseResult:
    workbook = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
    result = ParseResult(areas=[])
    for sheet in workbook.worksheets:
        if sheet.sheet_state != "visible":
            continue
        where = f"{source.file_name} [{sheet.title}]"
        rows = _visible_rows(sheet)
        parsed = parse_sheet(rows, source.kind, sheet.title, where, provider.id)
        result.areas += parsed.areas
        result.warnings += parsed.warnings
    if not result.areas:
        raise ValueError(f"{source.file_name}: no schedule table found")
    # The year is read from the sheet; the file was chosen by the year in its name.
    expected = file_year(source.file_name)
    found = {d.year for area in result.areas for d in area.dates}
    if expected and found != {expected}:
        raise ValueError(
            f"{source.file_name}: the dates are of {sorted(found)}, the file name says {expected}"
        )
    return result


# --- this year and the next ------------------------------------------------------


def combine(
    parsed: list[tuple[SourceFile, ParseResult]],
    registry: Registry,
    today: date,
    municipality: Municipality = MAZEIKIAI,
    others: Sequence[Area] = (),
) -> list[str]:
    """Joins next year's routes to this year's, in place.

    A place has one row per waste type, with all its dates. Next year's file words and numbers
    the routes differently, so its rows are other rows: one that covers exactly the same streets
    and settlements as a row of this year gives that row its dates. So does one that covers all
    of a row's places and more (gained_places). A row with a group continues only a row of its
    group (_key: Jonavos r.'s mixed waste twice and once a month, as a contract says, all of
    the same places). Several routes of the same places continue those of this year with the same
    texts, if both years have the same ones. The rest is left out, with a warning, until its year
    starts and it becomes the schedule in force.

    `others`: the routes of the provider's other files, joined on their own (raseiniai.combine:
    one eldership's files at a time), which can share places with these.

    Next year's file is checked now, not on 1 January when it takes over: too few routes in
    it raise ValueError."""
    provider = municipality.provider
    index, variants = Index(registry), defaultdict(dict)
    if provider.reader:
        # A reader of the provider's own (maatc.Routes).
        reader = provider.reader(index, provider, variants)
    else:
        reader = RouteList(index, provider, variants)
        if provider.section_town:
            reader = MixedRoutes(reader, SectionRoutes(index, provider, variants))
    warnings: list[str] = []
    by_kind: dict[Kind, dict[int, list[tuple[ParseResult, Area]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for _, result in parsed:
        for area in result.areas:
            by_kind[area.kind][min(area.dates).year].append((result, area))
    beside: dict[Kind, dict[int, list[Area]]] = defaultdict(lambda: defaultdict(list))
    for area in others:
        beside[area.kind][min(area.dates).year].append(area)
    for kind, years in by_kind.items():
        started = [year for year in years if year <= today.year]
        base = max(started) if started else min(years)
        # A route of this year by what it covers and its group (_key).
        current: dict[tuple[frozenset, str | None], list[Area]] = defaultdict(list)
        for _, area in years[base]:
            current[_key(reader, area)].append(area)
        for year in sorted(years):
            if year == base:
                continue
            minimum = municipality.min_areas.get(kind, 0)
            if year > base and len(years[year]) < minimum:
                raise ValueError(
                    f"only {len(years[year])} {kind} routes in the {year} file "
                    f"(expected at least {minimum})"
                )
            keys = {id(area): _key(reader, area) for _, area in years[year]}
            texts: dict[tuple[frozenset, str | None], Counter[str]] = defaultdict(Counter)
            for _, area in years[year]:
                texts[keys[id(area)]][area.name] += 1
            times = Counter(keys.values())
            continued: set[int] = set()
            continuing: set[int] = set()  # next year's routes that continue one of this year's
            for _, area in years[year]:
                key = keys[id(area)]
                same = current.get(key, [])
                # One route of each year, and places we recognise: anything else could give
                # a place the dates of another route. Several with the same texts in both years
                # (Skuodas's old and new town, Anykščiai's river banks) are told apart by them.
                one = len(same) == 1 and times[key] == 1
                if not one and Counter(route.name for route in same) == texts[key]:
                    same = [route for route in same if route.name == area.name]
                    one = len(same) == 1
                if year > base and key[0] and one:
                    same[0].dates |= area.dates
                    continued.add(id(same[0]))
                    continuing.add(id(area))
            if year > base:
                waiting = [
                    area
                    for (signature, _), same in current.items()
                    for area in same
                    if signature and len(same) == 1 and id(area) not in continued
                ]
                this_year = [area for _, area in years[base]]
                later = [area for _, area in years[year]]
                found = gained_places(
                    reader, this_year, waiting, later, beside[kind][base], beside[kind][year]
                )
                for old, new in found:
                    old.dates |= new.dates
                    continued.add(id(old))
                    continuing.add(id(new))
            for result, area in years[year]:
                if year > base and id(area) not in continuing:
                    warnings.append(
                        f"{kind}: the {year} route {area.name[:60]!r} doesn't match one "
                        f"{base} route; its dates are left out until {year}"
                    )
                result.areas.remove(area)
            if year > base:
                warnings += [
                    f"{kind}: the {base} route {area.name[:60]!r} has no dates for {year}"
                    for _, area in years[base]
                    if id(area) not in continued
                ]
    return warnings


def _key(reader, area: Area) -> tuple[frozenset, str | None]:
    """What a route covers (_signature), and its group: Jonavos r.'s files have a row of mixed
    waste for each contract (twice and once a month), all of the same places, and next year's
    row of a contract continues this year's of that contract. Rows without a group (None)
    match by what they cover alone, as before."""
    return _signature(reader, area), area.group


def _signature(reader, area: Area) -> frozenset:
    """What the route covers (the reader's signature), and the numbers of the houses of the
    streets it has some houses of (_readings): a route of next year that reads the same but
    names other houses of a street is not this year's (gained_places decides)."""
    signature = reader.signature(area)
    if not signature or getattr(reader, "numbering", None) is None:
        return signature
    _, houses = _readings(reader, area)
    return signature | {
        ("houses", code, street, number)
        for code, found in houses.items()
        for street, numbers in found.items()
        for number in numbers
    }


class _Reading(NamedTuple):
    """What a route says about one settlement: a locations.Clause without its row."""

    streets: frozenset[str] | None  # None: all of the settlement
    extra: bool
    excluded: frozenset[str]
    bound: bool
    part: bool
    fallback: bool

    @property
    def plain(self) -> bool:
        """All of the settlement but `excluded`, or all of the `streets`, as written."""
        some = self.extra or self.bound or self.part or self.fallback
        return not some and (self.streets is None or bool(self.streets))


# The numbers of the houses of the streets a route has some houses of, of one settlement:
# {street key: numbers} (locations.house_numbers).
_Houses = dict[str, frozenset[str]]


def _readings(reader, area: Area) -> tuple[dict[int, frozenset[_Reading]], dict[int, _Houses]]:
    """What the route says about each settlement it names, and the numbers of the houses of
    the streets it has some houses of (Clause.numbers; a reader that keeps them reads with
    `numbering`), by the settlement's code."""
    numbering = getattr(reader, "numbering", None)
    if numbering is not None:
        reader.numbering = True
    try:
        clauses, _ = reader.clauses(area)
    finally:
        if numbering is not None:
            reader.numbering = numbering
    readings: dict[int, set[_Reading]] = defaultdict(set)
    numbers: dict[int, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    unknown: dict[int, set[str]] = defaultdict(set)
    for settlement, c in clauses:
        streets = None if c.streets is None else frozenset(c.streets)
        reading = _Reading(streets, c.extra, frozenset(c.excluded), c.bound, c.part, c.fallback)
        readings[settlement.code].add(reading)
        for street, number in c.numbers:
            numbers[settlement.code][street].add(number)
        if c.extra:
            # Some houses of a street whose numbers this clause doesn't keep: not known, even
            # where another clause of the settlement names some ("Šakių m.: Birutės g. (tik Nr.
            # 64), Šakių m. (Birutės g. (nuo Beržų g. iki Pievų g.))").
            unknown[settlement.code] |= set(c.streets or ()) - {s for s, _ in c.numbers}
    return (
        {code: frozenset(found) for code, found in readings.items()},
        {
            code: {k: frozenset(v) for k, v in found.items() if k not in unknown[code]}
            for code, found in numbers.items()
        },
    )


def _covers(
    old: frozenset[_Reading],
    new: frozenset[_Reading],
    alone: bool,
    houses: tuple[_Houses, _Houses] = ({}, {}),
) -> bool:
    """Whether a route that reads a settlement as `new` has each place of it that a route
    reading it as `old` has. `alone`: no other route of its year names the settlement.
    `houses`: the numbers of the houses of the streets each has some houses of (_readings)."""
    wholes = [r for r in new if r.plain and r.streets is None]
    streets = {s for r in new if r.plain and r.streets for s in r.streets}

    def street(s: str) -> bool:
        # The street named, or all of the settlement where no other route has a part.
        return s in streets or (alone and any(s not in w.excluded for w in wholes))

    some = [r for r in old if r.extra]
    if some:
        # Some houses of a street ("Birutės g. (tik Nr. 64)"): all of the street, or each of its
        # houses this year's names (house_numbers: "Nr. 64" and "64" are one). Numbers the reader
        # doesn't keep, or houses of a street we don't recognise: nothing tells.
        before, after = houses
        for r in some:
            if not r.streets or not all(
                street(s) or (bool(before.get(s)) and before[s] <= after.get(s, frozenset()))
                for s in r.streets
            ):
                return False
        # The rest as below; next year's houses of those streets are compared above.
        named = {s for r in some for s in r.streets or ()}
        old = frozenset(r for r in old if not r.extra)
        new = frozenset(r for r in new if not (r.extra and r.streets and r.streets <= named))
        if not old:
            return True
    if not all(r.plain for r in old):
        # A stretch of a street (its ends), the eldership's villages: the same reading only.
        return new == old
    for r in old:
        if r.streets is None:
            # All of it, leaving out no street this year's has.
            if not any(w.excluded <= r.excluded for w in wholes):
                return False
        elif not all(street(s) for s in r.streets):
            return False
    return True


def _takes(old: frozenset[_Reading], other: frozenset[_Reading]) -> bool:
    """Whether a route that reads a settlement as `other` can take a place a route reading it as
    `old` has (locations.resolve: a street named beats all of the settlement, the ends of a
    stretch go to it only if nothing else names them, houses of a street are one more choice)."""
    if not all(r.plain for r in old):
        return True
    named = {s for r in old if r.streets for s in r.streets}
    for r in other:
        if r.streets and not r.bound and r.streets & named:
            return True
        for whole in (w for w in old if w.streets is None):
            if r.streets is None or (r.extra and not r.streets):
                return True
            if r.streets and not r.bound and not r.streets <= whole.excluded:
                return True
    return False


def gained_places(
    reader,
    this_year: list[Area],
    waiting: list[Area],
    next_year: list[Area],
    others_this_year: Sequence[Area] = (),
    others_next_year: Sequence[Area] = (),
) -> list[tuple[Area, Area]]:
    """The routes of this year `waiting` (no route of next year has the same places; their
    places are recognised and no other route of this year of their group reads as the same, as
    Anykščiai's two town routes, one per river bank, both read as all of it) that a route of
    next year of their group (_key) continues because it has all their places, and more: pairs
    of this year's route and next year's.

    Zarasų r.'s 2027 route of the first Friday of the month is 2026's with Salaviškis added; the
    2026 route gets the 2027 dates now, not on 1 January, so its places show them in December
    and a reminder for a pickup on 1 or 2 January can fire. Those dates are right if from 1
    January the reading of 2027 gives each place of the 2026 route that route, alone or next to
    the same other routes as now. So next year's route continues this year's only if
    - it has each settlement this year's has in whole, leaving out no other street, and each
      street this year's names (_covers); other parts of a settlement (a stretch of a street,
      the eldership's villages) are read the same in both years;
    - of a street this year's has some houses of, it has all, or each house this year's names:
      Šakių r.'s 2027 Šakių m. route lists "Birutės g. (tik Nr. 64)" as 2026's does, and
      Marijampolė's merged town route both sides of Vilkaviškio g. that its two 2026 routes have
      (locations.house_numbers: "nuo 7A iki 65 nelyginiai"). The readers of sections keep the
      numbers (Clause.numbers, SectionRoutes.numbering); with a reader that doesn't, or houses
      of a street we don't recognise, the route waits;
    - the other routes of next year that can take one of those places (_takes) read that
      settlement as other routes of this year do: a village shared with another route stays
      shared the same way ("Kiviškių k. Suvieko kel. 21, 22" on another Zarasų r. route,
      "Igliaukos k. (tik Simno g. 2)" in Marijampolės sav.);
    - it is the only route of next year that does both (a route split in two waits).
    A settlement this year's route names only some streets of, and no other route of this year
    reads plainly, can be all its own (locations.resolve, `simplify`: the app asks for no street
    when every street named leads to one route): there, every other route of next year that
    names the settlement can take one of its places.
    `others_this_year`, `others_next_year`: the routes of the provider's other files of each year
    (raseiniai.combine), which take places as these do but continue none of them.
    A route of this year that lost a place waits for its year, as before; two routes merged into
    one are both continued."""
    if not waiting:
        return []
    before_all = [*this_year, *others_this_year]
    after_all = [*next_year, *others_next_year]
    read: dict[int, dict[int, frozenset[_Reading]]] = {}
    houses: dict[int, dict[int, _Houses]] = {}
    for area in [*before_all, *after_all]:
        read[id(area)], houses[id(area)] = _readings(reader, area)
    # The routes of each year that name a settlement, by its code.
    before: dict[int, list[Area]] = defaultdict(list)
    after: dict[int, list[Area]] = defaultdict(list)
    for routes, naming in ((before_all, before), (after_all, after)):
        for area in routes:
            for code in read[id(area)]:
                naming[code].append(area)

    def everything(old: Area, code: int) -> bool:
        """Whether `old` may have all of the settlement, naming only some of its streets."""
        return all(r.plain and r.streets for r in read[id(old)][code]) and not any(
            r.plain or r.fallback
            for other in before[code]
            if other is not old
            for r in read[id(other)][code]
        )

    def shared(naming: dict[int, list[Area]], route: Area, code: int, places, every) -> Counter:
        """How the routes but `route` that can take a place of `places` read the settlement
        (`every`: each route that names it)."""
        return Counter(
            read[id(other)][code]
            for other in naming[code]
            if other is not route and (every or _takes(places, read[id(other)][code]))
        )

    def continues(old: Area, new: Area) -> bool:
        for code, places in read[id(old)].items():
            alone = all(other is new for other in after[code])
            numbers = houses[id(old)].get(code, {}), houses[id(new)].get(code, {})
            if not _covers(places, read[id(new)].get(code, frozenset()), alone, numbers):
                return False
            every = everything(old, code)
            if not shared(after, new, code, places, every) <= shared(
                before, old, code, places, every
            ):
                return False
        return True

    pairs: list[tuple[Area, Area]] = []
    for old in waiting:
        # A route of next year of the same group (_key).
        found = [new for new in next_year if new.group == old.group and continues(old, new)]
        if len(found) == 1:
            pairs.append((old, found[0]))
    return pairs


def source(municipality: Municipality) -> build.Source:
    return build.Source(
        municipality.provider,
        partial(download, municipality),
        partial(parse_file, provider=municipality.provider),
        municipality.min_areas,
        municipality.min_household_places,
        municipality.file_kinds,
        partial(combine, municipality=municipality),
    )


SOURCE = source(MAZEIKIAI)


# --- the output ------------------------------------------------------------------


def annotate_failures(results: list[build.PartResult]) -> None:
    """One run annotation for the shared site. Keep the per-municipality summaries below."""
    failures: dict[str, list[str]] = defaultdict(list)
    for municipality, result in zip(MUNICIPALITIES, results, strict=True):
        if result.error:
            kept = (
                f"kept {result.part['generatedAt'][:10]}"
                if result.part
                else "omitted, no published data"
            )
            failures[result.error].append(f"{municipality.label} ({kept})")
    if failures:
        details = [f"{', '.join(places)}: {error}" for error, places in failures.items()]
        failure.annotate("TRATC schedule refresh failed for " + "\n".join(details))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--out", type=Path, required=True, help="directory for the output files")
    parser.add_argument(
        "--keep-days", type=int, default=31, help="drop pickup dates older than this many days"
    )
    parser.add_argument(
        "--published",
        default=PUBLISHED_URL,
        help="site folder with yesterday's schedule.json, for a municipality whose build fails",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="fail if any municipality's build fails instead of keeping its published part",
    )
    args = parser.parse_args(argv)

    loader = None if args.strict else cache(build.load_published(args.published))
    before = build.published_before(args.published)
    results: list[build.PartResult] = []
    registries: list[tuple[Municipality, Registry]] = []
    points: list[address_points.AddressPoint] = []
    notes: list[str] = []
    try:
        for municipality in MUNICIPALITIES:
            registry, registry_note = build.from_snapshot(
                f"Address Register ({municipality.label})",
                partial(snapshot.load_registry, municipality.registry_file),
            )
            found, points_note = build.from_snapshot(
                f"Address points ({municipality.label})",
                partial(snapshot.load_points, municipality.addresses_file),
            )
            notes += [n for n in (registry_note, points_note) if n]
            registries.append((municipality, registry))
            points += found
            results += build.build_parts(
                (source(municipality),), registry, date.today(), args.keep_days, loader, before
            )
        dataset = build.merge_parts([(r.provider, r.part) for r in results if r.part], PAGES)
        served = {loc["id"] for loc in dataset["locations"]}
        everything = Registry([s for _, registry in registries for s in registry.settlements])
        addresses = address_points.build_addresses(
            points, everything, served, dataset["generatedAt"]
        )
        places = Counter(addresses["places"][point[2]][0] for point in addresses["points"])
        for municipality, registry in registries:
            count = sum(places[f"g{s.code}"] for s in registry.settlements)
            if any(r.part for r in results if r.provider == municipality.provider) and (
                count < municipality.min_address_points
            ):
                raise build.ValidationError(f"{municipality.label}: only {count} address points")
    except (build.ValidationError, OSError, ValueError) as error:
        return failure.report(error)

    annotate_failures(results)

    args.out.mkdir(parents=True, exist_ok=True)
    for file_name, data in (("schedule.json", dataset), ("addresses.json", addresses)):
        (args.out / file_name).write_text(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
        )
    # A section per municipality: the company's name is the same in each.
    for municipality, r in zip(MUNICIPALITIES, results, strict=True):
        part = r.part or {"locations": [], "areas": []}
        title, file_name = f"{municipality.label} (TRATC)", f"{args.out.name}/schedule.json"
        build.write_summary(part, [r], [], title, f"{municipality.label} in {file_name}")
    build.write_summary(dataset, [], notes, "Telšių RATC", f"{args.out.name}/schedule.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(failure.run(main))
