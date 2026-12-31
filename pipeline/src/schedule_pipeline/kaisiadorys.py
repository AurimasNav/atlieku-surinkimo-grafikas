"""Kaišiadorių rajonas: the schedules of SĮ „Kaišiadorių paslaugos“ (kaisiadoriupaslaugos.lt),
which empties the containers of the whole municipality since 16 November 2026: mixed waste,
packaging, glass and green waste. Until then UAB „Švara ID“ did, whose containers were in Kauno
švara's open-data file (svara.py read Kaišiadorių r. from it); the company took over for three
months, or until a tender picks the next operator.

Its schedules page is a WordPress plugin („tobalt-waste“) that asks the site for the year's data
as JSON: the page has a nonce (`var tobaltWaste = {"ajaxUrl": ..., "nonce": ...}`), and

    POST /wp-admin/admin-ajax.php  action=tobalt_waste_get_data&nonce=<nonce>&year=2026

answers (403 without the nonce)

    {"success": true, "data": {
      "year": 2026,
      "wasteTypes": [{"id": 1, "name": "Mišrios atliekos", ...}, ...],
      "locations": [{"id": 1125, "name": "Navasodų k.", "seniunija_name": "Kaišiadorių
                     apylinkės", "display_name": ..., "lat": ..., "lng": ...}, ...],
      "schedules": {"1125": {"1": {"1": [8, 22], "2": [5, 19], ...}, "3": {...}}, ...}}}

`schedules` is location id -> waste type id -> month -> days of the year asked for (an empty
list, not an object, when the year has none). The waste types are read by their names (KINDS):
mixed waste, packaging (paper, plastic and metal), glass and green waste. A type of another
name is left out, with a warning. Each location with a schedule is a row of each waste type it
has, with the eldership the data gives it (the register's names). A year's answer is read as a
file per waste type it has, so each type's newest schedule is its own: next year's answer may
come with mixed waste only, and this year's packaging, glass and green rows must stay current
until next year's appear. This year and the next are
read (and last year in January, while its dates are kept), so next year's dates are read on the
day they appear; the site asks for at most one page every 10 seconds (robots.txt), so the
requests wait for each other. A year whose data has no schedules is left out.

Food waste isn't in that data. The places where it is collected (from November 2026: Kaišiadorys,
Žiežmariai, Rumšiškės, Gudiena, Pravieniškės, Aviliai, Stasiūnai) have it in a PDF the page links
as „Kaišiadorių rajono maisto (virtuvės) ir žaliųjų atliekų iš individualių konteinerių surinkimo
grafikas 2026/2027 m.“ (FoodFile, found by the link's text: the file names change). Its one table
has a row per eldership and places, and the days of each month under the year's heading:

    Seniūnija            Vietovės pavadinimas         2026 m. ... Gruodis | 2027 m. Sausis ...
    Kaišiadorių m. sen.  Kaišiadorių m., SB Girelė.                17     |         14

The annual PDF has the year in its title and a single January–December header. Both PDFs
can be linked at once. build.merge_areas combines their overlapping dates by place.

Each place of a row is a food waste row of its own („Kaišiadorių m.“ and „SB Girelė“), with the
row's eldership; the places are read as the data's rows are. The food and the green waste of
those places go in one bin; the data's green waste rows have the same December dates, so the
PDF's dates are read as food waste only (no second green waste row the app would ask about).
The PDF may be missing, fail to download or be unreadable: the rest is still read, and the food
waste rows are yesterday's (parse_or_keep, from the published folder), with a warning; --strict
(the live check of a pull request) fails instead.

Next year's mixed waste may be on the page as PDFs before it is in that data (31 December 2026:
„2027 m. Kaišiadorių rajono mišrių komunalinių atliekų grafikas kas 2 savaites.“ and „… kas 4
savaites.“, while the 2027 answer had packaging and glass only). They are read too (MixedFile,
found by the links' texts, with the year these name): a table of an eldership, its places, the
day of the week and the days of each month,

    Seniūnija          Gyvenvietė                  Savaitės diena   Sausis   Vasaris ...
    Kruonio seniūnija  Kazokų k., Kovaičių k.      ketvirtadienis   7; 21    4; 18

each place a row, as the data's are. Households choose a container emptied every two weeks or
every four; the four weeks' days are among the two weeks', so a place in both PDFs has the days of
every two weeks, as in the data of 2026, and one only in the second (the towns) every four. A
place whose data has other days than the PDFs is a warning, and it gets both. The PDFs name fewer
places than the data: one that had mixed waste the year before and that they don't name keeps its
last dates, with a warning (keep_unlisted). A PDF that can't be read keeps yesterday's rows, as
the food waste PDF's.

The places (Rows, as locations.SettlementRows reads one settlement a row):

    Navasodų k.                                     a village of the row's eldership
    Anglinikų k., Vadžionių k., Anupravos k         typos, if one village of it is that close
    Vaidžionys, Žuvys, Lomeniai, Palomenės          a village in the nominative (or genitive)
    Mankuviškių k.                                  the villages numbered after it (I, II)
    Užtakų k. (Nedėjos g.)                          only these streets
    Užtakų k. (išskyrus Nedėjos g.).                the rest of the village
    Rumšiškių miestelis, Žiežmarių miestas          the towns (mstl., m.)
    Žaslių g., Liepų al., Geležinkeliečių takas     streets of Kaišiadorys (its eldership)
    Visos Žiežmarių seniūnijos gyvenamosios         every settlement of an eldership that no row
      vietovės; Kaišiadorių apylinkės               names: a fallback

A street of Kaišiadorys whose rows of a kind all have the dates of the town's row needs none
of its own (the app doesn't ask for the street); only the streets with other dates keep theirs.

Strict to the row's eldership: a village the row's eldership hasn't ("Mičiūnų k." of Paparčių)
is a warning, as is a garden community without an eldership (SB „Marios“) and a street
Kaišiadorys hasn't. Rows that aren't homes (cemeteries, the shared semi-underground containers)
are left out, with a warning each. Rows of one name and eldership are one row with the dates of
both (Kaišiadorys has some streets twice). So are rows that write one village in two ways
("Lomeniai" and "Lomenių k.", "Vadžionių k." and "Vaidžionys"; same_village) or a street of
Kaišiadorys without the initial the register gives it ("Kudirkos g." for V. Kudirkos g.;
same_street), when each kind's dates of the one are among the other's: a village on two glass
routes has a row with both routes' days and one with a route's, and the app can't ask which of
two spellings of the village a house is in. With days of its own in both rows (Zauliškių and
Ziauliškių k.: packaging on other Tuesdays) both stay: the app asks which, and a warning says so.

A day of the data that doesn't exist in its month (day 119 of January, 30 February, a day that
isn't a whole number, null) is the provider's typo: that date is left out of its row, with a
warning that names the place, the kind, the month and the day as given. It is never guessed (119
isn't read as 19): the row's other dates and every other row are read as every day. Impossible
days that aren't such isolated typos are another format, and fail the build: more than one in
IMPOSSIBLE_SHARE of a kind's days of a year, or a row none of whose days exist. The last
includes a row of one date (every green waste row is one): leaving it out would take the place's
schedule of that kind away without the data saying so, or let a row of its whole eldership
("Visos … seniūnijos gyvenamosios vietovės") give it other dates. A month's days that aren't a
list fail the build too (a text "119" would otherwise be read as the days 1, 1 and 9).

Strict: a page without the nonce, an answer that isn't the year's data, impossible days that
aren't isolated and too few rows or places fail the build; the daily job then keeps yesterday's
folder.

Writes <out>/schedule.json and <out>/addresses.json in the format of the Vilniaus r. files.
Run: python -m schedule_pipeline.kaisiadorys --out ../site/kaisiadoriu-r
(--saved <folder>: the page, the years' answers and the PDF saved before, for comparing builds).
"""

from __future__ import annotations

import argparse
import io
import json
import re
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, timedelta
from functools import cache, partial
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urljoin, urlsplit

import pdfplumber

from . import build, failure, http, maatc, raseiniai, snapshot
from .dates import WEEKDAY_NAMES, assign_years, find_year, parse_month, parse_weekdays
from .locations import (
    _ROW_HEAD,
    Clause,
    Index,
    SettlementRows,
    _near,
    _typo,
    street_key,
    typed_streets,
)
from .model import Area, Kind, ParseResult, Provider, SourceFile, clean_text
from .registry import Registry, Settlement, fold

PAGE_URL = "https://www.kaisiadoriupaslaugos.lt/kaisiadoriu-atlieku-isvezimo-grafikai/"
COMPANY = "SĮ „Kaišiadorių paslaugos“"
LABEL = "Kaišiadorių r."
ACTION = "tobalt_waste_get_data"
# robots.txt: Crawl-delay: 10.
CRAWL_DELAY = 10
# The elderships of the municipality (register names), as the data names them.
ELDERSHIPS = frozenset(
    {
        "Kaišiadorių apylinkės",
        "Kaišiadorių miesto",
        "Kruonio",
        "Nemaitonių",
        "Palomenės",
        "Paparčių",
        "Pravieniškių",
        "Rumšiškių",
        "Žaslių",
        "Žiežmarių",
        "Žiežmarių apylinkės",
    }
)
# The town whose rows are streets: its eldership has no other settlement.
TOWN_ELDERSHIP = "Kaišiadorių miesto"
# The waste types by the words of their names (folded): "Mišrios atliekos", "Popierius/plastikas/
# metalas", "Stiklo pakuotės", "Biologiškai skaidžios (žaliosios)".
KINDS: tuple[tuple[str, Kind], ...] = (
    ("misri", "household"),
    ("popier", "packaging"),
    ("plastik", "packaging"),
    ("stikl", "glass"),
    ("zaliosios", "green"),
    ("biologiskai skaid", "green"),
    ("maist", "food"),
)
# The kinds in the order a year's files are listed.
KIND_ORDER: tuple[Kind, ...] = ("household", "packaging", "glass", "green", "food")
# Rows that aren't homes: cemeteries, the shared semi-underground containers, the washing of the
# containers.
_NOT_HOMES = re.compile(r"(?i:\bkapin\w*|\bpusiau\s+požemin\w*|\bplovim\w*|\bdezinfek\w*)")
# "Visos Žiežmarių seniūnijos gyvenamosios vietovės": every settlement of the eldership.
_WHOLE_ELDERSHIP = re.compile(r"Visos\s+(?P<name>.+?)\s+seniūnijos\s+gyvenamosios\s+vietovės", re.I)
# The rows' spellings, as the register writes them: "Rumšiškių miestelis", "Kaišiadorių
# miestas", "Anupravos k" (no dot), a trailing dot after a bracket.
_SPELLINGS = (
    (re.compile(r"\bmiestelis\b", re.I), "mstl."),
    (re.compile(r"\bmiestas\b", re.I), "m."),
    (re.compile(r"\b(k|vs|mstl|m)$"), r"\1."),
    (re.compile(r"\)\s*\.$"), ")"),
    # Typos the typo match can't settle: a street of Kaišiadorys ("Vladiškių g." is
    # Vladikiškių g.), and "S. Gegužinės k." of Palomenės (the dates of its Gegužinės k. row).
    (re.compile(r"^Vladiškių g\.$"), "Vladikiškių g."),
    (re.compile(r"^S\. Gegužinės k\.$"), "Gegužinės k."),
)
_TAG = re.compile(r"var\s+tobaltWaste\s*=\s*(\{.*?\});", re.S)
# The link to the food waste PDF, by its text (folded): „Kaišiadorių rajono maisto (virtuvės) ir
# žaliųjų atliekų iš individualių konteinerių surinkimo grafikas 2026/2027 m.“; not the shared
# containers' („bendrojo naudojimo (antžeminių) maisto/virtuvės atliekų konteinerių …“).
_FOOD_LINK = re.compile(r"\bmaisto\b.*\bindividualiu konteineriu\b")
# The links to the mixed waste PDFs, by their texts (folded): „2027 m. Kaišiadorių rajono mišrių
# komunalinių atliekų grafikas kas 2 savaites.“; and the title of each (folded): „Mišrių
# komunalinių atliekų surinkimo grafikas 2027 m. Aptarnavimas kas 2 savaites“.
_MIXED_LINK = re.compile(
    r"\b(?P<year>20\d{2}) m\b.*\bmisriu komunaliniu atlieku\b.*\bgrafikas kas (?P<weeks>\d) "
    r"savaites\b"
)
_MIXED_TITLE = re.compile(
    r"\bmisriu komunaliniu atlieku surinkimo grafikas (?P<year>20\d{2}) m aptarnavimas kas "
    r"(?P<weeks>\d) savaites\b"
)
# The header of their tables (folded), before the months.
_MIXED_HEAD = ["seniunija", "gyvenviete", "savaites diena"]
# The weeks between the pickups of the containers a household chooses from: a PDF for each.
MIXED_WEEKS = (2, 4)
# Rows of homes in one of them, at least: in 2027, 25 every two weeks and 28 every four.
MIN_MIXED_ROWS = 15
# Of a row's dates, at least this share on the day of the week it names (holidays may move a
# few): those of the wrong year fall on another day.
SAME_WEEKDAY = 0.75
# The name of the food waste schedule when the page links none.
FOOD_FILE = "maisto atliekų grafikas"
MIXED_FILE = "mišrių atliekų grafikas"
# The header of the PDF's table (folded): the eldership, then the places.
_FOOD_HEAD = ["seniunija", "vietoves pavadinimas"]
# An eldership as the PDF writes it (folded, without "sen"): "Kaišiadorių m.", "Žiežmarių apyl.".
_ELDERSHIP_WORDS = {"m": ("miesto", ""), "apyl": ("apylinkes",)}
# A place's type at its end ("Gudienos k."), whose dot stays.
_TYPE_AT_END = re.compile(r"\b(?:k|vs|mstl|m)\.$")
# Places of a cell, comma-separated, not inside brackets.
_PLACE_SEPARATOR = re.compile(r"\s*,\s*(?![^()]*\))")
# Impossible days of a year's answer are typos, left out with a warning, while they are at most
# one in this many of a kind's days of the year (at least one is a typo however few the days,
# unless it is its row's only day): the 18 December 2026 answers have 1 of 2,892 (2027,
# packaging: day 119 of January) and 0 of 14,852 (2026). More is another format, which fails the
# build: months counted from 0 make every January and every 31st impossible (over 8 %), days of
# the year or dates as text nearly all of them. A green waste row has one day, so an impossible
# one fails the build (the row would have none).
IMPOSSIBLE_SHARE = 100
_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


class Year(SourceFile):
    """One kind of the data of one year, as the site answers it: a file per kind, so each kind's
    newest schedule is its own (build.current_rows). Next year's answer may have only some kinds
    at first; with one file for the year, its kinds would make this year's others old in
    January. The year's own warnings (waste types not read, rows that aren't homes) come with
    its first file (`first`)."""

    def __init__(self, year: int, url: str, kind: Kind = "household", first: bool = True):
        super().__init__(kind, url, f"{year} m. atliekų išvežimo grafikai")
        self.year = year
        self.first = first


class FoodFile(SourceFile):
    """The food waste PDF the page links (_FOOD_LINK), or why it can't be read before parsing
    (`error`: no link on the page, the download failed); its rows are then yesterday's
    (parse_or_keep)."""

    def __init__(self, url: str, error: str | None = None):
        name = unquote(PurePosixPath(urlsplit(url).path).name) if url != PAGE_URL else FOOD_FILE
        super().__init__("food", url, name)
        self.error = error


class MixedFile(SourceFile):
    """A mixed waste PDF the page links (_MIXED_LINK), with the year and the weeks between its
    pickups its link names, or why it can't be read before parsing (`error`), as FoodFile."""

    def __init__(self, url: str, year: int, weeks: int, error: str | None = None):
        name = unquote(PurePosixPath(urlsplit(url).path).name) if url != PAGE_URL else MIXED_FILE
        super().__init__("household", url, name)
        self.year = year
        self.weeks = weeks
        self.error = error


@dataclass(frozen=True)
class _Tag:
    ajax_url: str
    nonce: str


def read_tag(html: str) -> _Tag:
    """The address and nonce the page's script asks the data with."""
    match = _TAG.search(html)
    if not match:
        raise ValueError(f"{PAGE_URL}: no tobaltWaste settings on the page")
    settings = json.loads(match.group(1))
    if not settings.get("nonce") or not settings.get("ajaxUrl"):
        raise ValueError(f"{PAGE_URL}: tobaltWaste has no nonce or ajaxUrl")
    return _Tag(settings["ajaxUrl"], settings["nonce"])


def years(today: date, keep_days: int) -> list[int]:
    """The years to read: this one and the next, and last year while its dates are kept."""
    return list(range((today - timedelta(days=keep_days)).year, today.year + 2))


def _get(url: str) -> bytes:
    return http.get(url, timeout=60)


def _post(url: str, form: dict[str, str]) -> bytes:
    return http.post(url, form, timeout=60)


def _wait(seconds: float) -> None:
    time.sleep(seconds)


def download(
    today: date,
    keep_days: int,
    get: Callable[[str], bytes] | None = None,
    post: Callable[[str, dict[str, str]], bytes] | None = None,
    sleep: Callable[[float], None] | None = None,
    tolerant: bool = False,
) -> tuple[list[tuple[SourceFile, bytes]], list[str]]:
    """The data of each year that has schedules (years), a file per kind it has; a year
    without is left out. While this year's mixed waste isn't in the data or is in PDFs too,
    last year's is read as well: the places the PDFs don't name keep its last dates
    (keep_unlisted). Then the mixed waste PDFs (_mixed) and the food waste PDF (food_links).
    `tolerant`: a PDF the page should link and doesn't, or that can't be downloaded, is passed on
    empty, with why (`error`), and keeps yesterday's rows (parse_or_keep); otherwise it fails the
    build."""
    get, post, sleep = get or _get, post or _post, sleep or _wait
    html = get(PAGE_URL).decode("utf-8")
    tag = read_tag(html)
    sources: list[tuple[SourceFile, bytes]] = []
    asked = years(today, keep_days)
    linked = mixed_links(html)
    in_data = False
    for year in asked:
        sleep(CRAWL_DELAY)
        content = post(tag.ajax_url, {"action": ACTION, "nonce": tag.nonce, "year": str(year)})
        data = _data(content, year)
        if data["schedules"]:
            kinds: list[Kind] = _kinds(data) or ["household"]
            sources += [
                (Year(year, PAGE_URL, kind, first=i == 0), content) for i, kind in enumerate(kinds)
            ]
        if year == today.year:
            in_data = any(f.year == year and f.kind == "household" for f, _ in sources)
            in_pdfs = any(of == year for _, of, _ in linked)
            if (in_pdfs or not in_data) and year - 1 not in asked:
                asked.append(year - 1)
    if not sources:
        raise build.ValidationError(
            f"no schedules for {', '.join(map(str, years(today, keep_days)))}"
        )
    sources += _mixed(linked, today, in_data, get, sleep, tolerant)
    return sources + _food(html, get, sleep, tolerant), []


def _mixed(
    linked: list[tuple[str, int, int]],
    today: date,
    in_data: bool,
    get: Callable[[str], bytes],
    sleep: Callable[[float], None],
    tolerant: bool,
) -> list[tuple[SourceFile, bytes]]:
    """The mixed waste PDFs of last year (for the places the next ones leave out), this year and
    later. A year's come in two, of each of MIXED_WEEKS: one without the other, or none of this
    year while its data has no mixed waste (`in_data`) either, is a link that is missing or
    written otherwise."""
    files: list[tuple[SourceFile, bytes]] = []
    expected = {year for _, year, _ in linked if year >= today.year}
    if not in_data:
        expected.add(today.year)
    found = {(year, weeks) for _, year, weeks in linked}
    for year, weeks in sorted({(y, w) for y in expected for w in MIXED_WEEKS} - found):
        error = f"the page links no mixed waste schedule of {year} every {weeks} weeks"
        if not tolerant:
            raise ValueError(f"{PAGE_URL}: {error}")
        files.append((MixedFile(PAGE_URL, year, weeks, error), b""))
    for url, year, weeks in linked:
        if year < today.year - 1:
            continue
        sleep(CRAWL_DELAY)
        try:
            files.append((MixedFile(url, year, weeks), get(url)))
        except OSError as error:
            if not tolerant:
                raise
            files.append((MixedFile(url, year, weeks, f"couldn't be downloaded ({error})"), b""))
    return files


def _food(
    html: str, get: Callable[[str], bytes], sleep: Callable[[float], None], tolerant: bool
) -> list[tuple[SourceFile, bytes]]:
    urls = food_links(html)
    if not urls:
        error = "the page links no food waste schedule"
        if not tolerant:
            raise ValueError(f"{PAGE_URL}: {error}")
        return [(FoodFile(PAGE_URL, error), b"")]
    files: list[tuple[SourceFile, bytes]] = []
    for url in urls:
        sleep(CRAWL_DELAY)
        try:
            files.append((FoodFile(url), get(url)))
        except OSError as error:
            if not tolerant:
                raise
            files.append((FoodFile(url, f"couldn't be downloaded ({error})"), b""))
    return files


class _Links(HTMLParser):
    """The page's links, with their texts."""

    def __init__(self) -> None:
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self.href: str | None = None
        self.text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self.href, self.text = dict(attrs).get("href") or "", []

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self.href is not None:
            self.links.append((self.href, clean_text("".join(self.text))))
            self.href = None

    def handle_data(self, data: str) -> None:
        if self.href is not None:
            self.text.append(data)


def food_links(html: str) -> list[str]:
    """The food waste PDFs the page links, by the links' text (the file names change)."""
    parser = _Links()
    parser.feed(html)
    urls: list[str] = []
    for href, text in parser.links:
        url = urljoin(PAGE_URL, href)
        if href and _FOOD_LINK.search(fold(text)) and url not in urls:
            urls.append(url)
    return urls


def mixed_links(html: str) -> list[tuple[str, int, int]]:
    """The mixed waste PDFs the page links, by the links' texts, with the year and the weeks
    between pickups these name."""
    parser = _Links()
    parser.feed(html)
    found: dict[str, tuple[str, int, int]] = {}
    for href, text in parser.links:
        url = urljoin(PAGE_URL, href)
        if href and (match := _MIXED_LINK.search(fold(text))):
            found.setdefault(url, (url, int(match["year"]), int(match["weeks"])))
    return list(found.values())


def _data(content: bytes, year: int) -> dict:
    answer = json.loads(content)
    # WordPress answers a refused nonce or an unknown action with a bare -1 or 0.
    data = answer.get("data") if isinstance(answer, dict) else None
    if not isinstance(answer, dict) or not answer.get("success") or not isinstance(data, dict):
        raise ValueError(f"the data of {year}: not a successful answer: {content[:200]!r}")
    if int(data.get("year", 0)) != year:
        raise ValueError(f"the data of {year}: the answer is of {data.get('year')}")
    for key in ("locations", "wasteTypes", "schedules"):
        if not isinstance(data.get(key), list | dict):
            raise ValueError(f"the data of {year}: no {key}")
    return data


def kind_of(name: str) -> Kind | None:
    folded = fold(name)
    return next((kind for words, kind in KINDS if words in folded), None)


def _kinds(data: dict) -> list[Kind]:
    """The kinds the year's schedules have, in KIND_ORDER."""
    schedules = data["schedules"] if isinstance(data["schedules"], dict) else {}
    types = {str(t["id"]): t["name"] for t in data["wasteTypes"]}
    found = {kind_of(types.get(t, t)) for by in schedules.values() for t in by if by[t]}
    return [kind for kind in KIND_ORDER if kind in found]


def _weekday(dates: set[date]) -> str | None:
    days = {d.weekday() for d in dates}
    return WEEKDAY_NAMES[days.pop()] if len(days) == 1 else None


def _number(value: object) -> int | None:
    """A month or a day as the answer gives it: a whole number (19, "19", 19.0); None for
    anything else (19.5, true, "19a"), which is no day of any month."""
    if isinstance(value, bool):
        return None
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    if not isinstance(value, int | str):
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _date(year: int, month: object, day: object) -> date | None:
    """The date of a day of a month of the answer; None if there is no such date."""
    number, of = _number(day), _number(month)
    if number is None or of is None:
        return None
    try:
        return date(year, of, number)
    except ValueError:
        return None


def _impossible(year: int, month: object, day: object) -> str:
    """An impossible day as the answer gives it: "day 119 of January 2027"."""
    of = _number(month)
    period = (
        f"{_MONTHS[of - 1]} {year}"
        if of is not None and 1 <= of <= 12
        else f"month {json.dumps(month, ensure_ascii=False)} of {year}"
    )
    return f"day {json.dumps(day, ensure_ascii=False)} of {period}"


def parse_file(source: SourceFile, content: bytes) -> ParseResult:
    """The rows of one kind of one year: a row per location, with its dates. An impossible day
    is left out of its row with a warning while such days are isolated typos; otherwise the
    file fails (the module's docstring)."""
    assert isinstance(source, Year)
    data = _data(content, source.year)
    schedules = data["schedules"] or {}
    if not isinstance(schedules, dict):
        raise ValueError(f"the data of {source.year}: schedules isn't an object")
    types = {str(t["id"]): t["name"] for t in data["wasteTypes"]}
    locations = {str(loc["id"]): loc for loc in data["locations"]}
    warnings: list[str] = []
    unknown_types = sorted(
        {types.get(t, t) for by in schedules.values() for t in by if not kind_of(types.get(t, t))}
    )
    if source.first:
        warnings += [f"waste type „{name}“ isn't read" for name in unknown_types]
    areas: list[Area] = []
    not_homes: list[str] = []
    impossible: list[str] = []
    days_read = 0
    for location_id, by_type in schedules.items():
        location = locations.get(location_id)
        if location is None:
            raise ValueError(
                f"the data of {source.year}: a schedule of no location ({location_id})"
            )
        name = clean_text(location["name"])
        district = clean_text(location.get("seniunija_name")) or None
        where = name + (f" ({district} sen.)" if district else "")
        if _NOT_HOMES.search(name):
            not_homes.append(where)
            continue
        for type_id, months in by_type.items():
            kind = kind_of(types.get(type_id, type_id))
            if kind != source.kind:
                continue
            dates = set()
            bad = []
            for month, days in months.items():
                if not isinstance(days, list):
                    raise ValueError(
                        f"{where}: {source.kind}: the days of {source.year}-{month} aren't a list:"
                        f" {json.dumps(days, ensure_ascii=False)}"
                    )
                for day in days:
                    days_read += 1
                    if found := _date(source.year, month, day):
                        dates.add(found)
                    else:
                        bad.append(_impossible(source.year, month, day))
            if bad and not dates:
                raise ValueError(
                    f"{where}: {source.kind}: none of the days of {source.year} exists: "
                    + ", ".join(bad)
                )
            impossible += [f"{where}: {source.kind}: {b} doesn't exist; left out" for b in bad]
            if dates:
                areas.append(
                    Area(
                        kind=source.kind,
                        name=name,
                        district=district,
                        weekday=_weekday(dates),
                        dates=dates,
                        provider=PROVIDER_ID,
                    )
                )
    if len(impossible) > max(1, days_read // IMPOSSIBLE_SHARE):
        raise ValueError(
            f"the data of {source.year}: {source.kind}: {len(impossible)} of {days_read} days"
            f" don't exist (more than 1 in {IMPOSSIBLE_SHARE}: not typos); the first: "
            + impossible[0]
        )
    warnings += impossible
    # A warning each: next year's answer gets them one by one, and in one list each new state of
    # it would be a new warning (status.normalise).
    if source.first:
        warnings += [f"not a row of homes; left out: {where}" for where in sorted(set(not_homes))]
    return ParseResult(areas, warnings)


# --- food waste: the PDF ---------------------------------------------------------


def _pdf(name: str, content: bytes) -> tuple[list[list[str]], str]:
    """The rows of every table of a PDF, and the text of its first page."""
    try:
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            tables = [table for page in pdf.pages for table in page.extract_tables()]
            first_page = pdf.pages[0].extract_text() if pdf.pages else ""
    except Exception as error:  # pdfminer's errors: not a PDF, a broken file
        raise ValueError(f"{name}: not a PDF ({type(error).__name__}: {error})") from error
    return [[clean_text(c) for c in row] for table in tables for row in table], first_page


def parse_food(source: SourceFile, content: bytes) -> ParseResult:
    """The food waste rows of the PDF (the module's docstring): a row per place of each row of
    its table, with the row's eldership and the days under each month of a year. A table that
    isn't there or isn't that, an eldership the register hasn't or a day that doesn't exist
    raise ValueError."""
    name = source.file_name
    cells, first_page = _pdf(name, content)
    head = next(
        (i for i, row in enumerate(cells) if [fold(c) for c in row[:2]] == _FOOD_HEAD), None
    )
    if head is None or head + 1 >= len(cells):
        raise ValueError(f"{name}: no table of elderships and places")
    if any(parse_month(cell) for cell in cells[head][2:]):
        columns = _annual_months(cells[head], first_page, name)
        first_row = head + 1
    else:
        columns = _months(cells[head], cells[head + 1], name)
        first_row = head + 2
    areas: list[Area] = []
    warnings: list[str] = []
    eldership = ""
    for row in cells[first_row:]:
        if not any(row):
            continue
        # A merged cell: the eldership of the row above.
        eldership = row[0] or eldership
        dates: set[date] = set()
        for column, (year, month) in columns.items():
            for day in _days(row[column] if column < len(row) else "", f"{name}: {row[1]}"):
                try:
                    dates.add(date(year, month, day))
                except ValueError as error:
                    raise ValueError(f"{name}: {row[1]}: day {day} of {year}-{month}") from error
        if not row[1] or not eldership:
            raise ValueError(f"{name}: a row without its eldership or places: {row[:2]}")
        if not dates:
            warnings.append(f"{name}: {row[1]}: no dates")
            continue
        district = food_eldership(eldership, name)
        for place in food_places(row[1]):
            areas.append(
                Area(
                    kind="food",
                    name=place,
                    district=district,
                    weekday=_weekday(dates),
                    dates=set(dates),
                    provider=PROVIDER_ID,
                )
            )
    if not areas:
        raise ValueError(f"{name}: no rows with dates")
    return ParseResult(areas, warnings)


# --- mixed waste: the PDFs -------------------------------------------------------


def parse_mixed(source: SourceFile, content: bytes) -> ParseResult:
    """The mixed waste rows of a PDF (the module's docstring): a row per place of each row of its
    table. Strict: a title of another year or rhythm than the link's, a table of other columns, a
    row without an eldership, places or dates, an eldership the register hasn't, days that aren't
    days of the month and dates mostly off the row's day of the week raise ValueError; a few off
    it are warnings, as are the rows that aren't homes."""
    assert isinstance(source, MixedFile)
    name = source.file_name
    cells, first_page = _pdf(name, content)
    title = _MIXED_TITLE.search(fold(first_page))
    if not title or (int(title["year"]), int(title["weeks"])) != (source.year, source.weeks):
        raise ValueError(
            f"{name}: no title of {source.year}'s mixed waste every {source.weeks} weeks"
        )
    if not cells or [fold(c) for c in cells[0][:3]] != _MIXED_HEAD:
        raise ValueError(f"{name}: no table of elderships, places and days of the week")
    if [parse_month(c) for c in cells[0][3:]] != list(range(1, 13)):
        raise ValueError(f"{name}: expected January through December in order")
    areas: list[Area] = []
    warnings: list[str] = []
    not_homes: set[str] = set()
    eldership = ""
    rows = 0
    for row in cells[1:]:
        if not any(row) or row == cells[0]:  # the header again on the next page
            continue
        if len(row) != len(cells[0]):
            raise ValueError(f"{name}: a row of {len(row)} columns: {row[:2]}")
        # A merged cell: the eldership of the row above.
        eldership = row[0] or eldership
        if _NOT_HOMES.search(row[1]):
            not_homes.add(row[1])
            continue
        if not row[1] or not eldership:
            raise ValueError(f"{name}: a row without its eldership or places: {row[:2]}")
        weekdays = parse_weekdays(row[2])
        if len(weekdays) != 1:
            raise ValueError(f"{name}: {row[1]}: not a day of the week: {row[2]!r}")
        dates: set[date] = set()
        for month, cell in enumerate(row[3:], start=1):
            for day in _days(cell, f"{name}: {row[1]}"):
                try:
                    dates.add(date(source.year, month, day))
                except ValueError as error:
                    raise ValueError(
                        f"{name}: {row[1]}: day {day} of {source.year}-{month}"
                    ) from error
        if not dates:
            raise ValueError(f"{name}: {row[1]}: no dates")
        off = sorted(d for d in dates if d.weekday() != weekdays[0])
        if len(off) > (1 - SAME_WEEKDAY) * len(dates):
            raise ValueError(
                f"{name}: {row[1]}: the dates aren't on {WEEKDAY_NAMES[weekdays[0]]}: the wrong"
                " year?"
            )
        warnings += [
            f"{name}: {row[1]}: {d} is a {WEEKDAY_NAMES[d.weekday()]}, not "
            f"{WEEKDAY_NAMES[weekdays[0]]}"
            for d in off
        ]
        rows += 1
        district = food_eldership(eldership, name)
        areas += [
            Area(
                kind="household",
                name=place,
                district=district,
                weekday=_weekday(dates),
                dates=set(dates),
                provider=PROVIDER_ID,
            )
            for place in food_places(row[1])
        ]
    if rows < MIN_MIXED_ROWS:
        raise ValueError(f"{name}: only {rows} rows (expected at least {MIN_MIXED_ROWS})")
    warnings += [f"not a row of homes; left out: {where}" for where in sorted(not_homes)]
    return ParseResult(areas, warnings)


def _annual_months(header: list[str], first_page: str, name: str) -> dict[int, tuple[int, int]]:
    """Only use a single year explicitly printed in the individual food waste schedule."""
    text = fold(first_page).partition("seniunija")[0].strip()
    match = re.search(r"\bgrafikas (20\d{2}) m$", text)
    if not match or not _FOOD_LINK.search(text):
        raise ValueError(f"{name}: no annual food waste schedule title")
    if [parse_month(cell) for cell in header[2:]] != list(range(1, 13)):
        raise ValueError(f"{name}: expected January through December in order")
    year = int(match[1])
    return {month + 1: (year, month) for month in range(1, 13)}


def _months(years: list[str], months: list[str], name: str) -> dict[int, tuple[int, int]]:
    """The year and month of each column of days: the months ("Sausis" … "Gruodis") under
    the years ("2026 m.", over the first of its months)."""
    columns: dict[int, tuple[int, int]] = {}
    year = None
    for column in range(2, len(months)):
        year = find_year(years[column] if column < len(years) else "") or year
        if not months[column]:
            continue
        month = parse_month(months[column])
        if month is None or year is None:
            raise ValueError(f"{name}: not a month of a year: {months[column]!r}")
        columns[column] = (year, month)
    if not columns:
        raise ValueError(f"{name}: no months")
    found = list(columns.values())
    # In order, and a new year only after December.
    if [y for y, _ in found] != assign_years([m for _, m in found], found[0][0]):
        raise ValueError(f"{name}: the months aren't in order: {found}")
    return columns


def _days(text: str, where: str) -> list[int]:
    """The days of a cell: "17", "3, 17"; none in an empty one."""
    if not text:
        return []
    if not re.fullmatch(r"\d{1,2}(?:\s*[,;]\s*\d{1,2})*", text):
        raise ValueError(f"{where}: not days: {text!r}")
    return [int(day) for day in re.findall(r"\d+", text)]


def food_eldership(text: str, name: str = "") -> str:
    """The register's name of an eldership as the PDF writes it: "Kaišiadorių m. sen."
    (Kaišiadorių miesto), "Žiežmarių m. sen." (Žiežmarių), "Kaišiadorių apyl.sen."
    (Kaišiadorių apylinkės), "Pravieniškių sen."."""
    words = fold(text).split()
    if words[-1:] in (["sen"], ["seniunija"]):
        words = words[:-1]
    options = [" ".join(words)]
    if len(words) > 1 and words[-1] in _ELDERSHIP_WORDS:
        options = [" ".join([*words[:-1], end]).strip() for end in _ELDERSHIP_WORDS[words[-1]]]
    for option in options:
        if found := next((e for e in ELDERSHIPS if fold(e) == option), None):
            return found
    raise ValueError(f"{name}: an eldership the register doesn't have: {text!r}")


def food_places(text: str) -> list[str]:
    """The places of a cell: "Kaišiadorių m., SB Girelė." is "Kaišiadorių m." and "SB
    Girelė" (the last dot isn't a type's)."""
    places = []
    for part in _PLACE_SEPARATOR.split(text.strip()):
        if part.endswith(".") and not _TYPE_AT_END.search(part):
            part = part[:-1].rstrip()
        if part:
            places.append(part)
    return places


def parse_or_keep(
    source: SourceFile, content: bytes, published: Callable[[], dict] | None = None
) -> ParseResult:
    """parse_file, and parse_food and parse_mixed for the PDFs: one that can't be read keeps the
    rows of its kind of yesterday's data (`published`; None: raise instead), with a warning, so
    the rest is still read. The data of the years isn't kept: it fails the build."""
    if not isinstance(source, FoodFile | MixedFile):
        return parse_file(source, content)
    try:
        if source.error:
            raise ValueError(source.error)
        read = parse_food if isinstance(source, FoodFile) else parse_mixed
        return read(source, content)
    except Exception as error:  # a PDF must not stop the rest
        if published is None:
            raise
        kind = "food" if isinstance(source, FoodFile) else "mixed waste"
        kept = build.published_rows(published(), PROVIDER, lambda row: row["kind"] == source.kind)
        rows = (
            f"yesterday's {len(kept)} {kind} rows are kept" if kept else f"no {kind} rows to keep"
        )
        return ParseResult(
            kept, [f"{source.file_name}: can't be read ({type(error).__name__}: {error}); {rows}"]
        )


# --- the places ------------------------------------------------------------------


class Rows(SettlementRows):
    """Reads the rows' places (see the module's docstring), strict to the row's eldership."""

    def __init__(self, index: Index, provider: Provider, variants: dict[int, dict[str, str]]):
        super().__init__(index, provider, variants)
        self.district: str | None = None
        self.found: dict[str, tuple[list[tuple[Settlement, Clause]], list[str]]] = {}
        # Rows another row says all of, with the same dates: skipped, not unlinked.
        self.same: set[str] = set()

    def settlements(self, name: str, abbr: str | None) -> list[Settlement]:
        """The settlements of the row's eldership of that name (nominative or genitive), those
        numbered after it ("Mankuviškių k.": Mankuviškės I and II), or the one name a typo or
        another ending is close to."""
        key = fold(name)
        places = [s for s in self.places if s.district == self.district]
        hits = [s for s in places if key in (fold(s.genitive), fold(s.name))]
        if not hits:
            numbered = re.compile(re.escape(key) + r" i{1,3}")
            hits = [s for s in places if numbered.fullmatch(fold(s.genitive))]
        if not hits:
            near = [s for s in places if _typo(key, fold(s.genitive)) or _typo(key, fold(s.name))]
            # Another ending ("Pašulų k." for Pašulių k.), too short a name for a typo.
            near = near or [s for s in places if _near(key, fold(s.genitive))]
            if len({s.genitive for s in near}) == 1:
                hits = near
        typed = [s for s in hits if abbr and s.abbr == f"{abbr}."]
        return typed or hits

    def eldership(self, text: str) -> str | None:
        """The eldership a row of a whole eldership names: "Visos Žiežmarių seniūnijos
        gyvenamosios vietovės", "Kaišiadorių apylinkės" (the row's own: "Žiežmarių
        apylinkės" of Žiežmarių sen. is the town's)."""
        if match := _WHOLE_ELDERSHIP.fullmatch(text):
            text = match["name"]
        elif not text.endswith(" apylinkės"):
            return None
        named = next((d for d in self.provider.elderships if fold(d) == fold(text)), None)
        return self.district if named and self.district else named

    def read(self, area: Area) -> tuple[list[tuple[Settlement, Clause]], list[str]]:
        """What a row says about which places, and the parts of it that are no place we know
        (none for a row that names no place at all: build_locations warns about it)."""
        self.unknown = []
        text = clean_text(area.name)
        for pattern, replacement in _SPELLINGS:
            text = pattern.sub(replacement, text)
        self.district = area.district if area.district in self.provider.elderships else None
        if eldership := self.eldership(text):
            places = [s for s in self.places if s.district == eldership]
            return [(s, Clause(area.id, None, fallback=True)) for s in places], []
        if not self.district:
            return [], []
        if self.district == TOWN_ELDERSHIP and not _ROW_HEAD.match(text):
            (town,) = [s for s in self.places if s.district == TOWN_ELDERSHIP]
            streets = typed_streets(text, town)
            return ([(town, Clause(area.id, streets))] if streets else []), []
        head = _ROW_HEAD.match(text)
        if not head:
            # "Vaidžionys", "Palomenės": a village without its type.
            return [(s, Clause(area.id, None)) for s in self.settlements(text, None)], []
        hits = self.settlements(head.group("name"), head.group("type"))
        spec = text[head.end() :].strip(" -–:")
        found = [(s, c) for s in hits for c in self.row_clauses(area, s, spec, False)]
        return found, list(self.unknown)

    def prepare(self, areas: list[Area]) -> None:
        """Reads every row, and keeps one of the rows of a kind that say the same about a place
        with the same dates ("Vaidžionys" and "Vadžionių k.", "Kaišiadorių apylinkės" and
        "Visos Kaišiadorių apylinkės seniūnijos gyvenamosios vietovės"). A street whose rows
        all have the dates of its settlement's row (most streets of Kaišiadorys) needs none of
        its own: the app doesn't ask for the street then."""
        self.found = {area.id: self.read(area) for area in areas}
        self.same = set()
        whole: dict[tuple, set[frozenset]] = defaultdict(set)
        by_street: dict[tuple, set[frozenset]] = defaultdict(set)
        for area in areas:
            for settlement, clause in self.found[area.id][0]:
                place = (area.kind, settlement.code)
                if clause.streets is None and not clause.excluded:
                    whole[place].add(frozenset(area.dates))
                for key in clause.streets or ():
                    by_street[(*place, key)].add(frozenset(area.dates))
        kept: dict[tuple, str] = {}
        for area in areas:
            found, unknown = self.found[area.id]
            mine = []
            for settlement, clause in found:
                place = (area.kind, settlement.code)
                if clause.streets and len(whole[place]) == 1:
                    streets = {
                        key for key in clause.streets if by_street[(*place, key)] != whole[place]
                    }
                    if not streets:
                        continue
                    clause = replace(clause, streets=streets)
                streets = frozenset(clause.streets) if clause.streets is not None else None
                key = (*place, streets, clause.fallback, clause.excluded, frozenset(area.dates))
                if kept.setdefault(key, area.id) == area.id:
                    mine.append((settlement, clause))
            if found and not mine:
                self.same.add(area.id)
            self.found[area.id] = (mine, unknown)

    def clauses(self, area: Area) -> tuple[list[tuple[Settlement, Clause]], bool]:
        found, unknown = self.found.get(area.id) or self.read(area)
        self.unknown = unknown
        return found, area.id in self.same


def twice(areas: list[Area], registry: Registry) -> list[str]:
    """Warnings about places that rows of a kind with other dates name the same way: the app
    asks which."""
    reader = Rows(Index(registry), PROVIDER, defaultdict(dict))
    reader.prepare(areas)
    names: dict[tuple, list[str]] = defaultdict(list)
    for area in areas:
        for settlement, clause in reader.found[area.id][0]:
            # A row of a whole settlement; rows of streets (Kaišiadorys) are other streets.
            if clause.fallback or clause.streets is not None:
                continue
            place = (settlement.name, settlement.abbr, settlement.district, settlement.code)
            names[(area.kind, *place)].append(area.name)
    return [
        f"{name} {abbr} ({district} sen.) is named by {len(rows)} {kind} rows: "
        + "; ".join(sorted(rows))
        for (kind, name, abbr, district, _), rows in sorted(names.items())
        if len(rows) > 1
    ]


def _one_schedule(mine: list[Area], theirs: list[Area]) -> bool:
    """Whether the rows of two names say nothing against each other: they have a kind in common,
    and each such kind's dates of the one are among the other's, in each year both have (next
    year's mixed waste PDF writes a village otherwise than this year's data)."""

    def dates(areas: list[Area]) -> dict[tuple[Kind, int], set[date]]:
        found: dict[tuple[Kind, int], set[date]] = defaultdict(set)
        for area in areas:
            for day in area.dates:
                found[(area.kind, day.year)].add(day)
        return found

    a, b = dates(mine), dates(theirs)
    return bool({a_.kind for a_ in mine} & {b_.kind for b_ in theirs}) and all(
        a[key] <= b[key] or b[key] <= a[key] for key in a.keys() & b.keys()
    )


def same_village(parsed: list[tuple[SourceFile, ParseResult]], registry: Registry) -> None:
    """Rows that name one village of their eldership, the whole of it and nothing else, in two
    ways ("Lomeniai" and "Lomenių k.") take one name, the register's if a row has it, so they are
    one row with the dates of both (build.merge_areas), as rows of one name are: when nothing in
    the one is against the other (_one_schedule). The village has a glass route's days in the one
    row and two routes' in the other; asked "Lomeniai or Lomenių k.?", nobody could tell. With
    days of their own both stay, and the app asks which (twice)."""
    reader = Rows(Index(registry), PROVIDER, defaultdict(dict))
    named: dict[int, dict[str, list[Area]]] = defaultdict(lambda: defaultdict(list))
    villages: dict[int, Settlement] = {}
    for _, result in parsed:
        for area in result.areas:
            found, unknown = reader.read(area)
            if len(found) != 1 or unknown:
                continue
            ((settlement, clause),) = found
            if clause.streets is not None or clause.excluded or clause.fallback:
                continue
            villages[settlement.code] = settlement
            named[settlement.code][area.name].append(area)
    for code, rows in named.items():
        village = villages[code]
        spellings = [fold(f"{village.genitive} {village.abbr}"), fold(village.name)]
        first, *others = sorted(
            rows, key=lambda n: spellings.index(fold(n)) if fold(n) in spellings else 2
        )
        for name in others:
            if _one_schedule(rows[name], rows[first]):
                for area in rows[name]:
                    area.name = first
                rows[first] += rows[name]


def same_street(parsed: list[tuple[SourceFile, ParseResult]], registry: Registry) -> None:
    """Rows of Kaišiadorys that write one of its streets without the initial the register gives
    it ("Kudirkos g." for V. Kudirkos g.) take the name of the rows that write it out, so they
    are one row with the dates of both (build.merge_areas), as rows of one name are: when each
    kind's dates of the one are among the other's ("Kudirkos g." has the dates of one of the two
    "V. Kudirkos g." rows in every kind). With other dates both stay, and the app asks which."""
    towns = [s for s in registry.settlements if s.district == TOWN_ELDERSHIP]
    if len(towns) != 1:
        return
    (town,) = towns
    rows: dict[str, list[Area]] = defaultdict(list)
    for _, result in parsed:
        for area in result.areas:
            if area.district == TOWN_ELDERSHIP:
                rows[area.name].append(area)
    names = {fold(name): name for name in rows}
    for name, areas in list(rows.items()):
        keys = typed_streets(name, town)
        if len(keys) != 1:
            continue
        (street,) = [t for t in town.streets if street_key(t) in keys]
        label, short = fold(street.label), fold(name)
        initials = label.removesuffix(f" {short}").split() if label.endswith(f" {short}") else []
        full = names.get(label)
        if not full or not initials or any(len(word) != 1 for word in initials):
            continue
        if _one_schedule(areas, rows[full]):
            for area in areas:
                area.name = full


def keep_unlisted(parsed: list[tuple[SourceFile, ParseResult]], registry: Registry) -> list[str]:
    """The mixed waste PDFs name fewer places than the data of the year before (2027: 228 of its
    277), and say nothing of the others. Until the year's data has them, those keep the row and
    the last dates they had: added to the PDFs' rows, so they are current next to them
    (build.current_rows) after the year before has ended. A warning for each, and for a place whose
    data of the PDFs' year has other days than the PDFs. So for each year that has PDFs: the
    year before may be in the data or in PDFs itself."""
    reader = Rows(Index(registry), PROVIDER, defaultdict(dict))
    warnings: dict[str, None] = {}
    for year in sorted({file.year for file, _ in parsed if isinstance(file, MixedFile)}):
        warnings |= dict.fromkeys(_keep_unlisted(parsed, year, reader))
    return list(warnings)


# Numbered villages: "Būtkiemis II" of the name "Būtkiemis".
_NUMBERED = re.compile(r"(?P<name>.+) I{1,3}")


def _keep_unlisted(
    parsed: list[tuple[SourceFile, ParseResult]], year: int, reader: Rows
) -> list[str]:
    """keep_unlisted for the PDFs of a year. Two ways to leave a place out that aren't:

    - The PDFs name it only with its eldership ("Visos Žaslių seniūnijos gyvenamosios
      vietovės") and the data by itself: its own row gets the eldership's days. While the year
      before runs that row is current, and it alone would be the place's.
    - They name a numbered village without its number: "Būtkiemio k.", where the data has
      Būtkiemio II k. and no Būtkiemio k. It gets their days if these go on from its last ones
      (_goes_on)."""
    household = [
        (file, result)
        for file, result in parsed
        if isinstance(file, Year | MixedFile) and file.kind == "household" and file.year <= year
    ]
    pdfs = [
        result for file, result in household if isinstance(file, MixedFile) and file.year == year
    ]

    def places(area: Area) -> tuple[dict[int, Settlement], bool]:
        found = reader.read(area)[0]
        return {s.code: s for s, _ in found}, any(clause.fallback for _, clause in found)

    listed: dict[int, set[date]] = defaultdict(set)
    named: dict[int, set[date]] = defaultdict(set)  # by the PDFs' rows of the place itself
    shared: dict[int, set[date]] = defaultdict(set)  # by those of its eldership
    for result in pdfs:
        for area in result.areas:
            found, eldership = places(area)
            for code in found:
                listed[code] |= area.dates
                (shared if eldership else named)[code] |= area.dates
    own = set(named)  # the places with a row of their own for the year
    in_data: set[int] = set()  # and those with one in the data of any year
    rows_of_data: set[int] = set()  # and those with one in the year's
    for file, result in household:
        if isinstance(file, Year) and file.year == year:
            for area in result.areas:
                found, eldership = places(area)
                rows_of_data |= set() if eldership else found.keys()
    warnings: list[str] = []
    before: list[tuple[int, Area, dict[int, Settlement], bool]] = []
    for file, result in household:
        if file.year == year and isinstance(file, MixedFile):
            continue
        for area in result.areas:
            found, eldership = places(area)
            if not eldership:
                in_data |= found.keys()
            if file.year < year:
                before.append((file.year, area, found, eldership))
                continue
            for code, place in found.items():
                if eldership and code in rows_of_data:
                    continue  # the data's row of the place itself is what it says about it
                theirs = {d for d in named[code] if d.year == year}
                if theirs and not (area.dates <= theirs or theirs <= area.dates):
                    warnings.append(
                        f"{place.name} {place.abbr} ({place.district} sen.): the {year} data"
                        " has other mixed waste days than the PDF; both are given"
                    )
                listed[code] |= area.dates
                if not eldership:
                    own.add(code)
    by_name = {(s.district, s.name): s.code for s in reader.places}

    def unnumbered(place: Settlement) -> int | None:
        """The village the PDFs name instead of a numbered one."""
        match = _NUMBERED.fullmatch(place.name)
        code = by_name.get((place.district, match["name"])) if match else None
        return code if code in named and code not in in_data else None

    latest = max((of for of, *_ in before), default=0)
    for of, area, found, eldership in before:
        if of != latest or not found:
            continue
        days: set[date] = set()
        if not eldership and not found.keys() & own:
            if found.keys() <= shared.keys() and len({frozenset(shared[c]) for c in found}) == 1:
                days = shared[next(iter(found))]
            elif len(found) == 1:
                ((code, place),) = found.items()
                other = unnumbered(place) if code not in listed else None
                if other is not None and _goes_on(area.dates, named[other]):
                    days = listed[code] = set(named[other])
        if days:
            pdfs[-1].areas.append(replace(area, dates=set(days)))
        unlisted = [place for code, place in found.items() if code not in listed]
        if not unlisted or (len(unlisted) < len(found) and not eldership) or not area.dates:
            continue
        pdfs[-1].areas.append(replace(area, dates=set(area.dates)))
        warnings += [
            f"{place.name} {place.abbr} ({place.district} sen.): no mixed waste days for"
            f" {year} yet; its last ones of {max(area.dates).year} are kept"
            for place in unlisted
        ]
    return warnings


def _goes_on(before: set[date], after: set[date]) -> bool:
    """Whether a year's days go on from the last ones of the year before: every two weeks (or
    four), the last three days of the one and the first three of the other."""
    days = sorted(before)[-3:] + sorted(after)[:3]
    return len(days) == 6 and all((d - days[0]).days % 14 == 0 for d in days)


# The eldership in a location's name: "Kriaučiškių k. (Kruonio seniūnija)".
_ELDERSHIP_IN_NAME = re.compile(r"(?P<name>.+?)\s*\((?P<eldership>[^()]+ seniūnija)\)\.?")


def give_eldership(parsed: list[tuple[SourceFile, ParseResult]], registry: Registry) -> None:
    """The locations added with 2027's mixed waste (31 December 2026) have no eldership in its
    field. Those whose name has it in brackets get that one; the others that of the only
    eldership with a place of the name ("Kruonio mstl."), or, if none has one, with a place that
    close to it ("Pašulų k."). A name two elderships have stays without: not linked."""
    reader = Rows(Index(registry), PROVIDER, defaultdict(dict))
    exact: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for place in reader.places:
        for name in (place.name, place.genitive):
            exact[fold(name)].add((place.district, place.abbr))
    for _, result in parsed:
        for area in result.areas:
            if area.district is not None:
                continue
            if match := _ELDERSHIP_IN_NAME.fullmatch(area.name):
                try:
                    area.district = food_eldership(match["eldership"])
                except ValueError:
                    continue
                area.name = match["name"]
                continue
            head = _ROW_HEAD.match(area.name)
            of_name = exact.get(fold(head["name"] if head else area.name), set())
            # "Žiežmarių m." is the town, not the village of the eldership around it.
            of_type = {p for p in of_name if head and p[1] == f"{head['type']}."}
            found = {district for district, _ in of_type or of_name} or {
                district
                for district in ELDERSHIPS
                if any(not c.fallback for _, c in reader.read(replace(area, district=district))[0])
            }
            if len(found) == 1:
                (area.district,) = found


def combine(
    parsed: list[tuple[SourceFile, ParseResult]], registry: Registry, today: date
) -> list[str]:
    """Gives the rows without an eldership theirs (give_eldership), and the rows of a street
    written without its initial, and of a village written in two ways, one name (same_street,
    same_village). Warns about the places rows of the newest year with other dates name the same
    way, with the dates the build keeps (the daily job's 31 days). Rows of one name of every year
    are one (build.merge_areas). Places the mixed waste PDFs leave out keep their last dates
    (keep_unlisted)."""
    give_eldership(parsed, registry)
    same_street(parsed, registry)
    same_village(parsed, registry)
    warnings = keep_unlisted(parsed, registry)
    current = build.current_rows(parsed, today)
    areas = [replace(a, dates=set(a.dates)) for _, r in parsed for a in r.areas]
    areas = build.drop_old_dates(build.merge_areas(areas), today - timedelta(KEEP_DAYS), current)
    return warnings + twice([a for a in areas if a.id in current], registry)


# The days of old dates the daily job keeps (main's --keep-days).
KEEP_DAYS = 31
# Yesterday's folder, for the food waste rows when the PDF can't be read.
PUBLISHED_URL = f"{build.PUBLISHED_URL}/kaisiadoriu-r"


PROVIDER_ID = "kaisiadorys"
PROVIDER = Provider(
    id=PROVIDER_ID,
    name=COMPANY,
    url=PAGE_URL,
    municipality=LABEL,
    elderships=ELDERSHIPS,
    kinds=("household", "packaging", "glass", "green", "food"),
    reader=Rows,
)
MUNICIPALITY = maatc.Municipality(
    PROVIDER,
    snapshot.KAISIADORIU_MUNICIPALITY,
    snapshot.KAISIADORIU_REGISTRY_FILE,
    snapshot.KAISIADORIU_ADDRESSES_FILE,
    # The data has 370 or so rows of each; the mixed waste PDFs of 2027 have 156, all there is if
    # the site drops the year before while the data has no mixed waste.
    min_areas={"household": 150, "packaging": 200, "glass": 200},
    min_household_places=200,
    min_address_points=10_000,
    # A file per kind (Year, FoodFile): none has more than one.
    file_kinds={},
)


def source(
    published: Callable[[], dict] | None = None,
    get: Callable[[str], bytes] | None = None,
    post: Callable[[str, dict[str, str]], bytes] | None = None,
    sleep: Callable[[float], None] | None = None,
) -> build.Source:
    """`published`: yesterday's data, for the food waste rows if the PDF can't be read (None:
    fail instead). `get`, `post`, `sleep`: instead of the site's (saved)."""
    return build.Source(
        PROVIDER,
        partial(download, get=get, post=post, sleep=sleep, tolerant=published is not None),
        partial(parse_or_keep, published=published),
        MUNICIPALITY.min_areas,
        MUNICIPALITY.min_household_places,
        {},
        combine,
    )


SOURCE = source()


def saved(folder: Path) -> tuple[Callable[[str], bytes], Callable[[str, dict[str, str]], bytes]]:
    """get and post that answer with the files saved in `folder` instead of the site: the page
    (page.html), each year's answer (data-<year>.json; a year without one has no schedules) and
    any other file by its name."""

    def get(url: str) -> bytes:
        name = "page.html" if url == PAGE_URL else PurePosixPath(urlsplit(url).path).name
        return (folder / unquote(name)).read_bytes()

    def post(url: str, form: dict[str, str]) -> bytes:
        year = int(form["year"])
        path = folder / f"data-{year}.json"
        if path.exists():
            return path.read_bytes()
        data = {"year": year, "wasteTypes": [], "locations": [], "schedules": []}
        return json.dumps({"success": True, "data": data}).encode()

    return get, post


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--out", type=Path, required=True, help="directory for the output files")
    parser.add_argument(
        "--keep-days",
        type=int,
        default=KEEP_DAYS,
        help="drop pickup dates older than this many days",
    )
    parser.add_argument(
        "--published",
        default=PUBLISHED_URL,
        help="site folder with yesterday's schedule.json, for the food waste rows if the PDF"
        " can't be read",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="fail if the food waste PDF can't be read instead of keeping its published rows",
    )
    parser.add_argument(
        "--saved",
        type=Path,
        help="read the page (page.html), the years' answers (data-<year>.json) and the food"
        " waste PDF from this folder instead of the site",
    )
    args = parser.parse_args(argv)
    published = None if args.strict else cache(build.load_published(args.published))
    get, post = saved(args.saved) if args.saved else (None, None)
    sleep = (lambda seconds: None) if args.saved else None
    # The folder of one provider, as raseiniai.py builds its own; a build that fails writes
    # nothing (the daily job keeps yesterday's folder). Only the food waste rows are kept from
    # yesterday's data, when the PDF can't be read.
    return raseiniai.run(
        args.out,
        args.keep_days,
        None,
        MUNICIPALITY,
        lambda _: source(published, get, post, sleep),
    )


if __name__ == "__main__":
    raise SystemExit(failure.run(main))
