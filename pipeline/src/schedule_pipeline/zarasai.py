"""Zarasų rajonas: the schedules the municipality publishes on its page (zarasai.lt) for the
individual containers of the whole municipality: mixed waste, emptied by UAB „Zarasų būstas“,
packaging and glass, by UAB „Zarasų komunalininkas“, and food waste in Zarasai and Dusetos, by
UAB „Zarasų būstas“.

The page has a table of the kinds of waste, each with its schedules linked by the day they
apply from:

    Atliekų rūšis                                         Išvežimo grafikas
    Komunalinės atliekos                                  Nuo 2026-01-01; Nuo 2027-01-01   scans
    Antrinės žaliavos (stiklas, plastikas, popierius)     Nuo 2026-01-01; Nuo 2027-01-01   PDFs
    Maisto atliekos                                       Nuo 2026-01-01; Nuo 2027-01-01   scans

The files are found by these texts. A file applies from the day its link names until the day
before the next file of its kind starts (select_files); one whose period ended more than
`--keep-days` ago isn't read. Next year's routes continue this year's whose places they cover
(tratc.combine); the others wait until their year starts. Not read: the shared containers
("Kolektyvinio naudojimo konteinerių išvežimo grafikai"), textiles, cooking oil and bulky waste.

**Mixed waste** is a scan of three pages without text: a paragraph per route, the weekdays of
the month it is emptied on, then its places after each eldership, printed in bold:

    2-ą ir paskutinį mėnesio pirmadienį – Zarasų sen. Šaltupės g. nuo 66 nr. iki 70 nr., ...
    PIRMAS MĖN. PIRMADIENIS     Imbrado sen. Avilių mstl., ... Dusetų sen. Antazavės mstl., ...

Each scan is transcribed in pipeline/data/rules-zarasu-r-<day>.json (RULES_DIR, RULES_GLOB;
<day> the one its link names) with its address and two hashes: the SHA-256 of the file
(`sha256`) and that of the images its pages draw (`imagesSha256`, scan_images), what was
transcribed. Every day the build downloads the scans the page links and looks up each one's
transcription by the file's hash, else by its images': the same scan saved again (another PDF
version, a page turned, new metadata; zarasai.lt re-saved both food waste scans so in December
2026) is still read, and a change in any image is not. A page with anything but its images on
it (text, lines, boxes, comments) gives no images hash (`imagesSha256` null): that scan is
found by its file's hash alone. The rules become dates
(Rule, with svara.Rule's nth weekday of the month) from `--keep-days` ago (or the day the scan
applies from) to the day before the next scan applies, the last one to HORIZON_DAYS ahead: rules
don't end, so mixed waste never runs out. A scan no transcription has (a new or a changed one)
fails the build ("the published scan … changed or is new (hash …, images …); transcribe it in
pipeline/data/rules-zarasu-r-<day>.json") and the workflow keeps yesterday's folder, so
ScheduleDataStale tells the owner to transcribe it (CONTRIBUTING.md). The scans say nothing
about holidays: a pickup on a public holiday stays where its rule puts it.

**Food waste** is a scan of one page without text: a table of the days of each month ("8 ir
18": the 8th and the 18th) and the addresses, the streets of Zarasai with individual houses
("Zarasų miestas: Aukštaičių g., ...") and then a paragraph of settlements ("Dusetų m., Dusetų
vs., ..."). Each scan is transcribed in pipeline/data/food-zarasu-r-<day>.json (FOOD_GLOB),
found by its hashes as the mixed waste scans are. Each paragraph of streets and each settlement
is a row of its own: next year's scan continues this year's rows of the places it still names
(tratc.combine), so they get next year's dates before 1 January, and a place it no longer names
keeps this year's dates only. A food waste scan no transcription has gives a warning ("... the
food waste scan changed or is new (hash ..., images ...); transcribe it in
pipeline/data/food-zarasu-r-<day>.json"), new to monitoring, so ScheduleDataNewWarnings tells
the owner to transcribe it; its rows are left out and the other kinds are still built. So does
a page without a food waste file to read. The page says the food waste fee is part of the waste
charge of the residents of Zarasų m., Dusetų m. and Užtiltės k.: other places have no food
waste collection.

**Packaging and glass** are one table of six schedules ("1 grafikas" to "6 grafikas"), each a
row of a day a month for packaging (the blue containers) and one for glass (the green ones, "-"
for none that month), and its addresses ("Zarasų miestas: Aukštaičių g., ... Kaimai: Dimitriškių
k., ..."). A file a year, made in December (the 2026 one on 29 December 2025).

The companies are one provider, the publisher, as for Širvintų r.: the app takes a settlement's
schedules from one location, so two providers can't share the municipality's settlements. A
scan without its transcription therefore holds back a new packaging file too, until it is
transcribed.

zarasai.lt answers GitHub's runners 403. Where it doesn't answer, the page and its files are read
from their copy in pipeline/data/schedules-zarasu-r/ (COPY_DIR, save_copy, refreshed daily from a
machine in Lithuania by snapshot.py --copies), with a warning that says how old it is, as for
Širvintų r.: the hash check then compares the copy's scan, so a new scan stops the build the day
after it is posted.

The places are read by Routes (aratc.Routes, as utena.Routes): in the rules, a village with its
streets ("Užtiltės k. Vasaknų g. 12, 14, ...": some houses, one more choice for that street next
to the village's other route), and the streets of the eldership's town (Zarasai, Dusetos): the
town's routes list the streets of its private houses, a street with some of its houses
("Aušros g. 7, 8, 10, ...", "Vilniaus g. nuo Salos g. iki Vytauto g. sankryžos") being that
street, as sirvintos.Routes reads Širvintos'. A settlement with another in brackets ("Dusetų m.
(Padustėlio k.) Vytauto Striogos g. 1, 2, ...", 2027: a part of a village the register now has
in the town) names streets of either: each street goes to those of the two that have it; one
written with some of its houses, to those of the two whose address points in the register
(POINTS_FILE) have one of its numbers, or to both if neither has any, one more choice there;
one neither has is reported. No street gets "no pickup": the shared containers of apartment
buildings have a file of their own, and a street no route names is left to the app, which
offers the town's routes.

Writes <out>/schedule.json and <out>/addresses.json in the format of the Vilniaus r. files.
Run: python -m schedule_pipeline.zarasai --out ../site/zarasu-r
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from functools import cache, partial
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from typing import NamedTuple
from urllib.parse import unquote, urljoin, urlsplit

import pdfplumber
from pdfminer.pdftypes import resolve1

from . import aratc, build, failure, http, maatc, raseiniai, snapshot, svara, tratc
from .dates import WEEKDAY_NAMES, month_end
from .locations import _SECTION_ITEM, Index
from .model import Area, Kind, ParseResult, Provider, SourceFile, clean_text
from .registry import Settlement, fold

PAGE_URL = "https://www.zarasai.lt/veiklos-sritys/aplinkos-apsauga/atlieku-tvarkymas/269"
PUBLISHER = "Zarasų rajono savivaldybė"
LABEL = "Zarasų r."
# The elderships of the municipality (register names); Zarasai is in Zarasų sen., Dusetos in
# Dusetų sen.
ELDERSHIPS = frozenset({"Dusetų", "Imbrado", "Salako", "Turmanto", "Zarasų"})
# The transcriptions of the mixed waste scans, a file per scan named by the day its link says
# it applies from (rules-zarasu-r-2026-01-01.json), found by the scan's hashes (scan_of).
RULES_DIR = snapshot.DATA_DIR
RULES_GLOB = "rules-zarasu-r-*.json"
RULES_PATH = "pipeline/data/rules-zarasu-r-<day>.json"
# The rules' dates are calculated this far ahead (about 13 months), from `--keep-days` ago.
HORIZON_DAYS = 400
# The transcriptions of the food waste scans, as those of the mixed waste scans
# (food-zarasu-r-2027-01-01.json).
FOOD_GLOB = "food-zarasu-r-*.json"
FOOD_PATH = "pipeline/data/food-zarasu-r-<day>.json"
# The rows of the page's table that are read, by the start of their first cell (folded).
ROWS: dict[str, Kind] = {
    "komunalines atliekos": "household",
    "antrines zaliavos": "packaging",
    "maisto atliekos": "food",
}


# --- the rules -------------------------------------------------------------------

# "1-ą", ..., "4-ą" and "paskutinį" (the last) of "1-ą ir 3-ą mėnesio antradienį"; "PIRMAS" to
# "TREČIAS" of "PIRMAS MĖN. PIRMADIENIS" (folded to lower case). -1: the last of the month.
_WEEKS_ACCUSATIVE = {"paskutinį": -1} | {f"{n}-ą": n for n in range(1, 6)}
_WEEKS_NOMINATIVE = {
    "pirmas": 1,
    "antras": 2,
    "trečias": 3,
    "ketvirtas": 4,
    "penktas": 5,
    "paskutinis": -1,
}
_WEEKDAYS_NOMINATIVE = {name.casefold(): n for n, name in enumerate(WEEKDAY_NAMES)}
_RULE = re.compile(r"(?P<weeks>.+?)\s+(?:mėnesio|mėn\.)\s+(?P<day>\w+)")


@dataclass(frozen=True)
class Rule:
    """Mixed waste on the `weeks`-th `weekday` (0 = Monday) of every month; -1 is the last."""

    weekday: int
    weeks: tuple[int, ...]

    def dates(self, start: date, end: date) -> set[date]:
        """The pickups from `start` to `end`, by svara.Rule's nth weekday of the month."""
        return {
            day
            for week in self.weeks
            for day in svara.Schedule(
                "household", svara.Rule(0, weekdays=(self.weekday,), nth=week), 0, ""
            ).dates(start, end)
        }


def parse_rule(text: str) -> Rule | None:
    """Understands "2-ą ir paskutinį mėnesio pirmadienį" (the second and the last Monday of the
    month), "Paskutinį mėn. trečiadienį", "1-ą i 3-ą mėnesio ketvirtadienį" ("i" for "ir", as the
    scan has it) and "PIRMAS MĖN. PIRMADIENIS" (the first Monday). None for anything else."""
    found = _RULE.fullmatch(clean_text(text).casefold())
    if not found:
        return None
    words = re.split(r"\s+(?:ir|i)\s+", found["weeks"])
    if (weekday := svara.WEEKDAYS.get(found["day"])) is not None:
        weeks = [_WEEKS_ACCUSATIVE.get(w) for w in words]
    elif (weekday := _WEEKDAYS_NOMINATIVE.get(found["day"])) is not None:
        weeks = [_WEEKS_NOMINATIVE.get(w) for w in words]
    else:
        return None
    if None in weeks or len(set(weeks)) != len(weeks):
        return None
    return Rule(weekday, tuple(weeks))


# --- the rules' places -----------------------------------------------------------

_UPPER = "A-ZĄČĘĖĮŠŲŪŽ"
_WORD = rf"[{_UPPER}][\wąčęėįšųūž-]*"
# A settlement: "Padustėlio k.", "Apkartų I k.", "Avilių mstl.", "Veselavos k" (without its dot).
_SETTLEMENT = rf"{_WORD}(?:\s+{_WORD})?(?:\s+I{{1,3}})?\s+(?:k|vs|mstl|m)\b\.?"
# A settlement and what follows it in the same place: its street, its houses, a place after a
# missing comma ("Kartašovkos vs. Suvieko k."), or another settlement in brackets and its
# streets ("Dusetų m. (Padustėlio k.) Alyvų g.").
_PLACE = re.compile(rf"(?P<place>{_SETTLEMENT})(?:\s+(?P<rest>.+))?")
_BRACKET = re.compile(rf"\((?P<place>{_SETTLEMENT})\)\s+(?P<rest>.+)")
# A street: "Šaltupės g.", "K. Būgos g.", "Dariaus ir Girėno g.", "Suvieko kel.", and what follows.
_STREET = re.compile(rf"(?P<street>[{_UPPER}][^,]*?\s(?:g|skg|kel|al|pl|a)\.)(?:\s+(?P<rest>.+))?")
# Some houses: "7, 8, 10, 10A", "nuo 66 nr. iki 70 nr.", "6, 8, 10, 12 nr. ir nuo 17 nr. iki 47
# nr.", "1, 2, 3, 4, 5, 7, 9, 11 ir 15 nr.", "15,16." (a full stop after them, 2027).
_HOUSE = r"\d+[A-Z]?(?:\s*nr\.)?"
_HOUSES = re.compile(
    rf"(?:nuo\s+)?{_HOUSE}(?:(?:\s*,\s*|\s+ir\s+(?:nuo\s+)?|\s+iki\s+){_HOUSE})*\.?"
)
# A part of a street: "nuo Salos g. iki Vytauto g. sankryžos".
_BETWEEN = re.compile(r"nuo\s+[^,]+?\s(?:g|skg)\.\s+iki\s+[^,]+?\s(?:g|skg)\.\s+sankryžos")
# "Kauno g. išskyrus nurodytus ketvirtadienį ir pirmadienį": the street but the houses the
# other routes name.
_EXCEPT = re.compile(r"išskyrus\s+nurodytus\s+\w+(?:\s+ir\s+\w+)*")
# Where the places of a row split: a comma before a capital (house numbers are digits).
_SPLIT = re.compile(rf",\s+(?=[{_UPPER}])")
_SECTIONS = re.compile(rf"\b({'|'.join(sorted(ELDERSHIPS))}) sen\. ")


class _Token(NamedTuple):
    """A settlement ("place"), a settlement in brackets after another ("part": "Dusetų m.
    (Padustėlio k.)", the streets after it are either's) or a street of a rule's places. A
    street's `houses`: only some of its houses, `listed` their numbers as written ("12, 14,
    24", "nuo 17 nr. iki 47 nr."; empty for a part named in words); `attached`: written after
    its settlement without a comma ("Vencavų k. Vencavo g. 13")."""

    kind: str
    text: str
    houses: bool = False
    attached: bool = False
    listed: str = ""


def _street(text: str, attached: bool) -> _Token:
    found = _STREET.fullmatch(text)
    rest = found["rest"] if found else None
    if not found or (rest and not any(p.fullmatch(rest) for p in (_HOUSES, _BETWEEN, _EXCEPT))):
        raise ValueError(f"places of no known kind: {text!r}")
    houses = bool(rest) and not _EXCEPT.fullmatch(rest)
    listed = rest if rest and _HOUSES.fullmatch(rest) else ""
    return _Token("street", found["street"], houses, attached, listed)


# A house number of a list, and whether it ends a range ("nuo 17 nr. iki 47 nr.").
_LISTED = re.compile(r"(?:\b(iki)\s+)?(\d+)")


def listed_numbers(text: str) -> set[int]:
    """The numbers of the houses a street is written with, without their letters: "12, 14, 24"
    -> {12, 14, 24}; "6, 8 nr. ir nuo 17 nr. iki 21 nr." -> {6, 8, 17, 18, 19, 20, 21} (a range
    is every number in it: the scans don't say which side of the street); "10A" -> {10}."""
    numbers: set[int] = set()
    last: int | None = None
    for until, digits in _LISTED.findall(text):
        number = int(digits)
        if until and last is not None:
            numbers.update(range(last, number + 1))
        numbers.add(number)
        last = number
    return numbers


def _dotted(settlement: str) -> str:
    return settlement if settlement.endswith(".") else f"{settlement}."


def tokens(place: str) -> list[_Token]:
    """The settlements and streets of one place of a rule (rules-zarasu-r-*.json): "Padustėlio
    k. Vytauto Striogos g. 1, 2, ...", "Likančių k. 1, 2" (houses of a village without streets:
    the village), "Kauno g. nuo 44 nr. iki 90 nr.", "Dusetų m. (Padustėlio k.) Alyvų g." (a
    settlement in brackets, then a street). Places of no known kind raise ValueError."""
    if found := _PLACE.fullmatch(place):
        head = [_Token("place", _dotted(found["place"]))]
        rest = found["rest"]
        if rest is None or _HOUSES.fullmatch(rest):
            return head
        if bracket := _BRACKET.fullmatch(rest):
            part = _Token("part", _dotted(bracket["place"]))
            return [*head, part, _street(bracket["rest"], attached=True)]
        if _PLACE.fullmatch(rest):
            return head + tokens(rest)
        return [*head, _street(rest, attached=True)]
    return [_street(place, attached=False)]


def sections(name: str) -> list[tuple[str, list[str]]]:
    """The elderships of a rule's row and their places: "Zarasų sen. Šaltupės g. nuo 66 nr. iki
    70 nr., Magutiškių vs., ..." -> [("Zarasų", ["Šaltupės g. nuo 66 nr. iki 70 nr.", ...])]."""
    parts = _SECTIONS.split(name)
    if parts[0].strip() or len(parts) < 3:
        raise ValueError(f"no eldership at the start of {name[:60]!r}")
    pairs = zip(parts[1::2], parts[2::2], strict=True)
    return [(eldership, _SPLIT.split(body.strip())) for eldership, body in pairs]


# --- the scans -------------------------------------------------------------------

# A hash as the transcriptions write it: SHA-256 in 64 lower-case hex digits.
_HASH = re.compile(r"[0-9a-f]{64}")


def scan_images(content: bytes) -> str | None:
    """The SHA-256 of what a scan's transcription is read from: the images its pages draw,
    page by page in order, each by its size in pixels and its data as pdfminer decodes it (a
    JPEG's bytes as stored; a lossless packing such as Flate undone, so packing it again
    changes nothing). The page's turn (/Rotate), its boxes, the PDF's version, its metadata and
    the way its objects are stored are not part of it: the same scan saved again keeps the
    hash, while a change in any image, or a page added, left out or moved, changes it. None for
    a file that isn't a PDF, without pages, with a page that draws no image (not a scan) or
    anything besides its images (text, lines, boxes) or has annotations (what was transcribed
    may then be more than the images, e.g. a date typed over the scan), or with an image that
    can't be read: such a file is found by its own SHA-256 only."""
    try:
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            if not pdf.pages:
                return None
            digest = hashlib.sha256()
            for page in pdf.pages:
                drawn = {kind for kind, objects in page.objects.items() if objects}
                if drawn != {"image"} or page.annots:
                    return None
                images = page.images
                digest.update(f"page {page.page_number}: {len(images)} images\n".encode())
                for image in images:
                    stream = image["stream"]
                    data = stream.get_data()
                    width = resolve1(stream.get_any(("W", "Width")))
                    height = resolve1(stream.get_any(("H", "Height")))
                    digest.update(f"{width}x{height}, {len(data)} bytes\n".encode())
                    digest.update(data)
            return digest.hexdigest()
    except Exception:  # a file it can't read (pdfminer raises many kinds): no scan
        return None


def scan_of[T](found: dict[str, T], content: bytes) -> tuple[T | None, str]:
    """The transcription of a scan in `found` (transcriptions() or food_transcriptions(), by
    both hashes of each scan): by the file's SHA-256, else by that of its images (scan_images,
    the same scan saved again), or None; and the scan's hashes, as the error that asks for a
    transcription names them ("hash <file's>, images <its images'>")."""
    digest = hashlib.sha256(content).hexdigest()
    if digest in found:
        return found[digest], f"hash {digest}"
    images = scan_images(content)
    if images is None:
        return None, f"hash {digest}"
    return found.get(images), f"hash {digest}, images {images}"


def _hashes(data: dict, name: str) -> tuple[str, str | None]:
    """A transcription's hashes of its scan: the file's (`sha256`) and its images'
    (`imagesSha256`, scan_images; null for a scan it gives none for, whose error names the
    file's hash alone). Strict: either missing, of other digits, or the two the same (the
    file's hash written twice) raise ValueError."""
    file, images = data.get("sha256"), data.get("imagesSha256")
    if (
        "imagesSha256" not in data
        or not isinstance(file, str)
        or not _HASH.fullmatch(file)
        or (images is not None and (not isinstance(images, str) or not _HASH.fullmatch(images)))
        or file == images
    ):
        raise ValueError(f"{name}: sha256 {file!r}, imagesSha256 {images!r}")
    return file, images


def _add[T: (Transcription, FoodTranscription)](
    found: dict[str, T], transcription: T, path: Path
) -> None:
    """Adds a transcription to `found` by both its hashes (the file's alone if its images have
    none). Two of the same scan (either hash) raise ValueError."""
    keys = [h for h in (transcription.sha256, transcription.images_sha256) if h is not None]
    if any(key in found for key in keys):
        url = transcription.url
        raise ValueError(f"pipeline/data/{path.name}: a second transcription of {url}")
    for key in keys:
        found[key] = transcription


@dataclass(frozen=True)
class MixedRule:
    """A rule of the transcription: its words, what they mean, and its row's name, its places
    after each eldership ("Zarasų sen. Šaltupės g. nuo 66 nr. iki 70 nr., Magutiškių vs., ...")."""

    text: str
    rule: Rule
    name: str


@dataclass(frozen=True)
class Transcription:
    url: str
    sha256: str
    # None: a scan scan_images gives no hash for, found by the file's alone.
    images_sha256: str | None
    rules: tuple[MixedRule, ...]


_TOP_KEYS = {"url", "sha256", "imagesSha256", "title", "approved", "transcribed", "notes", "rules"}
_RULE_KEYS = {"rule", "weekday", "weeks", "places"}


def rules_files() -> list[Path]:
    """The transcriptions of the mixed waste scans (RULES_GLOB in RULES_DIR)."""
    return sorted(RULES_DIR.glob(RULES_GLOB))


def load_rules(path: Path) -> Transcription:
    """The transcription of one mixed waste scan. Strict: other keys, hashes of other digits
    (_hashes), a rule in other words or whose words aren't its weekday and weeks, an eldership
    the municipality doesn't have, places of no known kind, a place that would be read as two,
    and two rules of the same places raise ValueError."""
    data = json.loads(path.read_text(encoding="utf-8"))
    name = f"pipeline/data/{path.name}"
    if set(data) - _TOP_KEYS:
        raise ValueError(f"{name}: keys {sorted(data)}")
    file, images = _hashes(data, name)
    rules: list[MixedRule] = []
    for entry in data["rules"]:
        where = f"{name}: {entry.get('rule')!r}"
        if set(entry) != _RULE_KEYS:
            raise ValueError(f"{where}: keys {sorted(entry)}")
        rule = parse_rule(entry["rule"])
        written = Rule(_WEEKDAYS_NOMINATIVE.get(entry["weekday"], -1), tuple(entry["weeks"]))
        if rule is None or rule != written:
            raise ValueError(f"{where}: not {entry['weekday']} of weeks {entry['weeks']}")
        texts: list[str] = []
        seen: set[str] = set()
        for section in entry["places"]:
            eldership, places = section["eldership"], section["places"]
            if set(section) != {"eldership", "places"} or eldership not in ELDERSHIPS:
                raise ValueError(f"{where}: a section of {section}")
            if eldership in seen or not places:
                raise ValueError(f"{where}: {eldership} sen. twice or without places")
            seen.add(eldership)
            for place in places:
                if _SPLIT.search(place) or place != clean_text(place):
                    raise ValueError(f"{where}: {place!r} would be read as two places")
                tokens(place)  # raises for places of no known kind
            texts.append(f"{eldership} sen. {', '.join(places)}")
        rules.append(MixedRule(entry["rule"], rule, " ".join(texts)))
    if len({r.name for r in rules}) != len(rules):
        raise ValueError(f"{name}: two rules of the same places")
    return Transcription(data["url"], file, images, tuple(rules))


def transcriptions(paths: list[Path] | None = None) -> dict[str, Transcription]:
    """The transcriptions of the scans (rules_files()), by both hashes of each scan (the file's
    and its images', scan_of). Each is checked (load_rules); two of the same scan raise
    ValueError."""
    found: dict[str, Transcription] = {}
    for path in rules_files() if paths is None else paths:
        _add(found, load_rules(path), path)
    return found


# --- the food waste scans --------------------------------------------------------

# "MAISTO ATLIEKŲ IŠVEŽIMO GRAFIKAS 2027 M." (folded).
_FOOD_TITLE = re.compile(r"maisto atlieku isvezimo grafikas (?P<year>20\d{2}) m")
# A day cell of the table: "12", "8 ir 18".
_FOOD_DAYS = re.compile(r"\d{1,2}(?: ir \d{1,2})*")
# A paragraph of the address cell: the streets of a town ("Zarasų miestas: Aukštaičių g., ...")
# or settlements ("Dusetų m., Dusetų vs., Užtiltės k.").
_TOWN_STREETS = re.compile(rf"{_WORD}\s+miestas:\s+(?P<streets>.+)")
_FOOD_KEYS = {
    "url",
    "sha256",
    "imagesSha256",
    "title",
    "approved",
    "transcribed",
    "notes",
    "schedules",
}
_FOOD_SCHEDULE_KEYS = {"schedule", "kind", "months", "days", "addresses"}


@dataclass(frozen=True)
class FoodSchedule:
    """A food waste schedule of a scan: its dates, and the names of its rows (a paragraph of a
    town's streets as printed, "Zarasų miestas: Aukštaičių g., ...", or a settlement, "Dusetų
    m.")."""

    dates: frozenset[date]
    places: tuple[str, ...]


@dataclass(frozen=True)
class FoodTranscription:
    url: str
    sha256: str
    # None: a scan scan_images gives no hash for, found by the file's alone.
    images_sha256: str | None
    year: int
    schedules: tuple[FoodSchedule, ...]


def _food_places(paragraph: str, where: str) -> list[str]:
    """The rows of a paragraph of the address cell (see FoodSchedule). Strict: a street or a
    settlement of no known form raises ValueError."""
    if paragraph != clean_text(paragraph):
        raise ValueError(f"{where}: {paragraph!r} isn't one paragraph")
    if town := _TOWN_STREETS.fullmatch(paragraph):
        for street in re.split(r",\s+", town["streets"]):
            found = _STREET.fullmatch(street)
            if not found or found["rest"]:
                raise ValueError(f"{where}: {street!r} isn't a whole street")
        return [paragraph]
    places = re.split(r",\s+", paragraph)
    for place in places:
        if not re.fullmatch(_SETTLEMENT, place) or not place.endswith("."):
            raise ValueError(f"{where}: {place!r} isn't a settlement")
    return places


def _food_dates(months: list[str], days: list[str], year: int, where: str) -> set[date]:
    """The dates of a schedule: its months, sausis to gruodis as printed, and the cell of days
    under each ("8 ir 18"). Strict: other months, a cell of other words and a day the month
    doesn't have raise ValueError."""
    if [aratc.MONTHS.get(fold(m)) for m in months] != list(range(1, 13)) or len(days) != 12:
        raise ValueError(f"{where}: months {months}, days {days}")
    dates: set[date] = set()
    for month, cell in enumerate(days, start=1):
        numbers = [int(d) for d in cell.split(" ir ")] if _FOOD_DAYS.fullmatch(cell) else []
        if not numbers or numbers != sorted(set(numbers)):
            raise ValueError(f"{where}: not days of {year}-{month:02}: {cell!r}")
        if numbers[-1] > month_end(year, month).day or numbers[0] < 1:
            raise ValueError(f"{where}: not days of {year}-{month:02}: {cell!r}")
        dates |= {date(year, month, number) for number in numbers}
    return dates


def load_food(path: Path) -> FoodTranscription:
    """The transcription of one food waste scan. Strict: other keys, hashes of other digits
    (_hashes), a title of another kind, schedules out of order, months or days of other words
    (_food_dates), addresses of no known form (_food_places) and a place in two schedules raise
    ValueError."""
    data = json.loads(path.read_text(encoding="utf-8"))
    name = f"pipeline/data/{path.name}"
    if set(data) - _FOOD_KEYS:
        raise ValueError(f"{name}: keys {sorted(data)}")
    file, images = _hashes(data, name)
    title = _FOOD_TITLE.fullmatch(fold(data["title"]))
    if not title or not data["schedules"]:
        raise ValueError(f"{name}: not a food waste schedule: {data['title']!r}")
    year = int(title["year"])
    schedules: list[FoodSchedule] = []
    seen: set[str] = set()
    for number, entry in enumerate(data["schedules"], start=1):
        where = f"{name}: {entry.get('schedule')!r}"
        if set(entry) != _FOOD_SCHEDULE_KEYS or entry["schedule"] != f"{number} grafikas":
            raise ValueError(f"{where}: keys {sorted(entry)} (schedule {number})")
        if not fold(entry["kind"]).startswith("maisto atliekos"):
            raise ValueError(f"{where}: not food waste: {entry['kind']!r}")
        dates = _food_dates(entry["months"], entry["days"], year, where)
        places = [p for paragraph in entry["addresses"] for p in _food_places(paragraph, where)]
        if not places or seen & set(places) or len(set(places)) != len(places):
            raise ValueError(f"{where}: no places, or a place named twice")
        seen |= set(places)
        schedules.append(FoodSchedule(frozenset(dates), tuple(places)))
    return FoodTranscription(data["url"], file, images, year, tuple(schedules))


def food_transcriptions(paths: list[Path] | None = None) -> dict[str, FoodTranscription]:
    """The transcriptions of the food waste scans (FOOD_GLOB in RULES_DIR), by both hashes of
    each scan, as transcriptions(). Each is checked (load_food); two of the same scan raise
    ValueError."""
    found: dict[str, FoodTranscription] = {}
    for path in sorted(RULES_DIR.glob(FOOD_GLOB)) if paths is None else paths:
        _add(found, load_food(path), path)
    return found


# --- the places ------------------------------------------------------------------

# The publisher's spellings, as aratc.Routes reads them.
_FIXES: tuple[tuple[re.Pattern[str], str], ...] = (
    # "Avilių.mstl." (packaging).
    (re.compile(r"(?<=\w)\.(?=mstl\.)"), " "),
    # "Rokėnų k.,Gipėnų k." (packaging, 2027): no space after the comma.
    (re.compile(rf",(?=[{_UPPER}])"), ", "),
)
# The owner of a street of the eldership's town (Routes._section).
_TOWN = -1
# The Address Register's address points of the municipality, the snapshot the daily build reads
# (get.data.gov.lt refuses GitHub's runners; refreshed weekly with the register's settlements):
# which settlement of a pair has the houses a street is written with (Routes._owners).
POINTS_FILE = snapshot.ZARASAI_ADDRESSES_FILE


@cache
def house_numbers(path: Path) -> dict[tuple[int, int], frozenset[int]]:
    """The house numbers of each street in the address points of `path`, without their letters
    or flats ("18A", "3-1" -> 18, 3), by settlement and street code."""
    points, _ = snapshot.load_points(path)
    found: dict[tuple[int, int], set[int]] = defaultdict(set)
    for point in points:
        if point.street and (number := re.match(r"\d+", point.number)):
            found[point.settlement, point.street].add(int(number[0]))
    return {key: frozenset(numbers) for key, numbers in found.items()}


# The packaging schedules' addresses: "Zarasų miestas: Aukštaičių g., ... Kaimai: Dimitriškių
# k., ...", "Kaimai ir miesteliai: Juodalaukių k., ...".
_ADDRESSES = re.compile(
    rf"(?:(?P<town>{_WORD})\s+miestas:\s*(?P<streets>[^:]+?)\s*)?"
    r"(?:Kaimai(?:\s+ir\s+miesteliai)?:\s*(?P<villages>[^:]+))?"
)


class Routes(aratc.Routes):
    """Reads the places of the rows as aratc.Routes reads those of Alytus county, after writing
    them as it reads them (spellings):

        Zarasų sen. Šaltupės g. nuo 66 nr. iki 70 nr., Magutiškių vs., Statybininkų g., ...
          -> Zarasų sen.: Zarasų m. (Šaltupės g., Statybininkų g., ...), Magutiškių vs.
        Dusetų sen. ... Užtiltės k. Vasaknų g. 12, 14, 24, 26, 30, Vasaknų k., ...
          -> Dusetų sen.: ..., Užtiltės k. (Vasaknų g. 0), Vasaknų k., ...
        Zarasų miestas: Aukštaičių g., ... Kaimai: Dimitriškių k., ...
          -> Zarasų m. (Aukštaičių g., ...), Dimitriškių k., ...  (the whole municipality's)

    A street of a rule's places is its settlement's: the one it is written after, with the
    streets after it ("Padustėlio k. Alyvų g., Beržų g., ..."), or the one before it that has
    it ("Didžiadvario k., Pasartės g. 1, 3, 5"), or the one after it that has it ("Kloviškių
    k., Senųjų Baibių g., Baibių k."), else the eldership's town's ("Magutiškių vs.,
    Statybininkų g."). A village with streets is those streets in that route, not the whole
    village, as an address writes a street and its village: Didžiadvaris and Baibiai, named
    whole by other routes, keep those. A village's street with some of its houses is one more
    choice for that street ("0", a house number to aratc.Routes); a town's is the street.

    No street gets "no pickup" (build_locations): the routes list the streets of private
    houses and nothing says a street has none. The app offers the town's routes instead."""

    def __init__(self, index: Index, provider: Provider, variants: dict[int, dict[str, str]]):
        self.municipalities = (MUNICIPALITY,)
        super().__init__(index, provider, variants)
        self.towns_by_street: set[int] = set()

    def spellings(self, text: str) -> str:
        try:
            if _SECTIONS.match(text):  # a rule's places
                return " ".join(self._section(e, places) for e, places in sections(text))
            return self._addresses(text)  # a packaging schedule's
        except ValueError:
            return text  # reported as places the reader doesn't know

    def _addresses(self, text: str) -> str:
        """A packaging schedule's addresses, or a food waste row's paragraph of streets
        ("Zarasų miestas: ..."; one settlement, "Dusetų m.", isn't of this form and is read as
        it is). They name no elderships: a village of a name several elderships have
        ("Sniegiškių k.") is the one in an eldership of the row's other places (Zarasų sen.'s,
        with Štadviliai and Gružtai), or is reported."""
        for pattern, replacement in _FIXES:
            text = pattern.sub(replacement, text)
        found = _ADDRESSES.fullmatch(text)
        if not found or not (found["streets"] or found["villages"]):
            raise ValueError(text)
        lead = [f"{found['town']} m. ({found['streets']})"] if found["streets"] else []
        villages = _SPLIT.split(found["villages"]) if found["villages"] else []
        named = {v: {s.district for s in self._named(_Token("place", v), "")} for v in villages}
        here = {d for districts in named.values() if len(districts) == 1 for d in districts}
        sections: dict[str, list[str]] = {}
        for village, districts in named.items():
            if len(districts) <= 1:
                lead.append(village)
            elif len(districts & here) == 1:
                sections.setdefault(min(districts & here), []).append(village)
            else:
                self.unknown.append(f"{village} (in {len(districts)} elderships)")
        texts = [", ".join(lead)] + [f"{d} sen.: {', '.join(vs)}" for d, vs in sections.items()]
        return " ".join(t for t in texts if t)

    def _named(self, token: _Token, district: str) -> list[Settlement]:
        found = _SECTION_ITEM.fullmatch(token.text)
        if not found:
            return []
        return self.settlements(*found.group("name", "numerals", "type"), district)

    def _has(self, settlements: list[Settlement], street: str) -> bool:
        found = _SECTION_ITEM.fullmatch(street)
        return bool(found) and any(
            self.streets(s, street, found["name"], found["type"]) for s in settlements
        )

    def _numbers(self, settlements: list[Settlement], street: str) -> set[int]:
        """The house numbers the register has on `street` in `settlements` (house_numbers)."""
        found = _SECTION_ITEM.fullmatch(street)
        if not found:
            return set()
        houses = house_numbers(POINTS_FILE)
        return {
            number
            for s in settlements
            for key in self.streets(s, street, found["name"], found["type"])
            for number in houses.get((s.code, int(key.removeprefix("s"))), ())
        }

    def _owners(
        self,
        found: list[_Token],
        named: dict[int, list[Settlement]],
        owner: int | None,
        token: _Token,
    ) -> list[int | None]:
        """The settlements a street of `owner` goes to: one in brackets after another
        ("Dusetų m. (Padustėlio k.) Alyvų g.") shares its streets with it, so each of the two
        that has the street. A street written with its houses ("Vasaknų g. 12, 14, 24") goes to
        those of the two whose address points have one of those numbers (listed_numbers,
        house_numbers), or to both if neither has any. One neither has is reported and goes to
        neither: the pair is only its streets, never a whole settlement."""
        if owner is None or owner == _TOWN or found[owner].kind != "part":
            return [owner]
        having = [j for j in (owner - 1, owner) if self._has(named[j], token.text)]
        if not having:
            self.unknown.append(f"{found[owner].text}: {token.text}")
        if token.listed and len(having) > 1:
            listed = listed_numbers(token.listed)
            with_house = [j for j in having if listed & self._numbers(named[j], token.text)]
            return with_house or having
        return having

    def _section(self, eldership: str, places: list[str]) -> str:
        """One eldership's places, as aratc.Routes reads them (see the class)."""
        found = [t for place in places for t in tokens(place)]
        named = {i: self._named(t, eldership) for i, t in enumerate(found) if t.kind != "street"}
        town = [
            s
            for s in self.places[self.municipality.label]
            if s.district == eldership and s.abbr == "m."
        ]
        # Each street's settlement, by its index; _TOWN: the town's; None: no one's.
        owners: dict[int, int | None] = {}
        before: int | None = None
        for i, token in enumerate(found):
            if token.kind != "street":
                before = i
                continue
            after = next((j for j in named if j > i), None)
            # "Padustėlio k. Alyvų g., Beržų g., Pušų g., ...": the list of its streets goes on.
            listed = before is not None and owners.get(i - 1, _TOWN) == before
            if token.attached or listed or self._has(named.get(before, []), token.text):
                owners[i] = before
            elif after is not None and self._has(named[after], token.text):
                owners[i] = after
            elif town and self._has(town, token.text):
                owners[i] = _TOWN
            else:
                owners[i] = before  # reported as a street the settlement doesn't have
        streets: dict[int | None, list[str]] = {i: [] for i in [*named, _TOWN, None]}
        for i, owner in owners.items():
            token = found[i]
            for one in self._owners(found, named, owner, token):
                if token.houses and one not in (_TOWN, None):
                    # A village's street with some of its houses (Routes.mark).
                    streets[one].append(f"{token.text} {self.mark(token.listed)}")
                else:
                    streets[one].append(token.text)
        parts = [f"{town[0].genitive} m. ({', '.join(streets[_TOWN])})"] if streets[_TOWN] else []
        for i in named:
            text = found[i].text
            # A settlement with another in brackets, and that one, are only their streets there.
            paired = found[i].kind == "part" or (i + 1 in named and found[i + 1].kind == "part")
            if streets[i]:
                parts.append(f"{text} ({', '.join(streets[i])})")
            elif not paired:
                parts.append(text)
        return f"{eldership} sen.: {', '.join(parts + streets[None])}"


PROVIDER = Provider(
    id="zarasai",
    name=PUBLISHER,
    url=PAGE_URL,
    municipality=LABEL,
    elderships=ELDERSHIPS,
    # Food waste after the kinds it had before it was read, in the same order.
    kinds=("household", "packaging", "glass", "food"),
    # Names too far from the register's for the reader to tell: Žalioji g. of Zarasai; Bartkiškė
    # I, Turmanto sen.'s only Bartkiškė ("Bartkiškės I k." in the packaging file); Boleslovava,
    # Imbrado sen., by Konecpolis and Meiriškėlės, the places next to it in the scan.
    aliases=(
        ("Žaliosios g.", "Žalioji g."),
        ("Bartkiškių k.", "Bartkiškės I k."),
        ("Boleslavovos k.", "Boleslovavos k."),
    ),
    reader=Routes,
)
MUNICIPALITY = maatc.Municipality(
    PROVIDER,
    snapshot.ZARASAI_MUNICIPALITY,
    snapshot.ZARASAI_REGISTRY_FILE,
    snapshot.ZARASAI_ADDRESSES_FILE,
    # 2026: 26 mixed waste rules, which gave a mixed waste schedule to 297 of the 762
    # settlements (8,188 of the 9,660 addresses: the scan leaves out many small villages), and
    # 6 packaging and glass schedules (66 settlements); food waste, 4 places (rows) in Zarasai
    # and Dusetos.
    min_areas={"household": 20, "packaging": 5, "glass": 5, "food": 1},
    min_household_places=250,
    # About 9,700 addresses in 2026, 1,700 of them in Zarasai.
    min_address_points=6_500,
    file_kinds={"household": ("household",), "packaging": ("packaging", "glass")},
)


# --- the page ----------------------------------------------------------------


@dataclass
class ScheduleFile(SourceFile):
    """A file of the page, from the day its link names (`since`) until the day before the next
    file of its kind starts (`until`; None: no later file). A mixed waste scan's rules give the
    dates from `start` to `end`. `started`: its period has started (a food waste scan in force,
    which parse_food must read, select_files)."""

    since: date | None = None
    until: date | None = None
    start: date | None = None
    end: date | None = None
    started: bool = True

    @property
    def period(self) -> tuple[date, date] | None:
        return (self.since, self.until or date.max) if self.since else None


class _Table(HTMLParser):
    """The rows of the page's tables: each cell's text and links (href, text)."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[tuple[str, list[tuple[str, str]]]]] = []
        self.cell: list[str] | None = None
        self.links: list[tuple[str, str]] = []
        self.link: tuple[str, list[str]] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th") and self.rows:
            self.cell, self.links = [], []
        elif tag == "a" and self.cell is not None:
            self.link = (dict(attrs).get("href") or "", [])

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self.link is not None:
            self.links.append((self.link[0], clean_text("".join(self.link[1]))))
            self.link = None
        elif tag in ("td", "th") and self.cell is not None:
            self.rows[-1].append((clean_text("".join(self.cell)), self.links))
            self.cell = None

    def handle_data(self, data: str) -> None:
        if self.cell is not None:
            self.cell.append(data)
        if self.link is not None:
            self.link[1].append(data)


# A link's words: the day its file applies from, with the punctuation between two links of a
# cell around it ("Nuo 2026-01-01;", "Nuo 2027-01-01").
_SINCE = re.compile(r"[\W_]*Nuo\s+(\d{4}-\d{2}-\d{2})[\W_]*")


def find_files(html: str, page_url: str = PAGE_URL) -> list[ScheduleFile]:
    """The PDFs of the rows of mixed waste ("Komunalinės atliekos"), of packaging ("Antrinės
    žaliavos (stiklas, plastikas, popierius)") and of food waste ("Maisto atliekos"), in their
    schedule cell (the second), each linked by the day it applies from ("Nuo 2026-01-01; Nuo
    2027-01-01"). Strict: such a row without a link, or with a link of other words or to another
    kind of file, raises ValueError."""
    table = _Table()
    table.feed(html)
    files: list[ScheduleFile] = []
    for row in table.rows:
        label = fold(row[0][0]) if row else ""
        kind = next((k for words, k in ROWS.items() if label.startswith(words)), None)
        if kind is None:
            continue
        links = row[1][1] if len(row) > 1 else []
        if not links:
            raise ValueError(f"the row {row[0][0]!r} links no schedule")
        for href, text in links:
            since = _SINCE.fullmatch(text)
            url = urljoin(page_url, href)
            name = PurePosixPath(unquote(urlsplit(url).path)).name
            if not since or not name.lower().endswith(".pdf"):
                raise ValueError(f"the row {row[0][0]!r} links {text!r}: {url}")
            files.append(ScheduleFile(kind, url, name, since=date.fromisoformat(since[1])))
    return files


def select_files(files: list[ScheduleFile], today: date, keep_days: int) -> list[ScheduleFile]:
    """The files to read, of each kind in the order of the day they apply from: each until the
    day before the next one of its kind starts (`until`). Left out: a file whose period ended
    more than `keep_days` ago, and one the next file replaces from its own first day (a
    correction linked after it). The mixed waste scans get the window of their rules' dates:
    from `keep_days` ago (or the day the scan applies from) to `until`, the last one to
    HORIZON_DAYS ahead; the other files whether their period has started (`started`). A page
    without a mixed waste scan, a packaging file or a food waste scan to read raises
    ValidationError."""
    cutoff = today - timedelta(days=keep_days)
    horizon = today + timedelta(days=HORIZON_DAYS)
    selected: list[ScheduleFile] = []
    for kind in ROWS.values():
        mine = sorted((f for f in files if f.kind == kind), key=lambda f: f.since or date.min)
        for i, file in enumerate(mine):
            after = mine[i + 1] if i + 1 < len(mine) else None
            since = file.since or date.min
            until = after.since - timedelta(days=1) if after and after.since else None
            if until is not None and (until < since or until < cutoff):
                continue
            if kind == "household":
                start, end = max(since, cutoff), min(until or horizon, horizon)
                if start > end:
                    continue  # it starts after the horizon
                file = replace(file, until=until, start=start, end=end)
            else:
                file = replace(file, until=until, started=since <= today)
            selected.append(file)
    if not any(f.kind == "household" for f in selected):
        raise build.ValidationError("no mixed waste schedule on the page")
    if not any(f.kind == "packaging" for f in selected):
        raise build.ValidationError("no packaging schedule on the page")
    if not any(f.kind == "food" for f in selected):
        raise build.ValidationError("no food waste schedule on the page")
    return selected


def same_day(files: list[ScheduleFile]) -> list[str]:
    """Warnings for files of one kind that apply from the same day: select_files reads the one
    linked last (a correction), and these say which ones it left out."""
    notes = []
    for i, file in enumerate(files):
        later = [f for f in files[i + 1 :] if (f.kind, f.since) == (file.kind, file.since)]
        if later:
            notes.append(
                f"{file.file_name}: not read, {later[-1].file_name} applies from the same day "
                f"({file.since}) and is linked after it"
            )
    return notes


def _get(url: str) -> bytes:
    # With the project's own user agent (http.USER_AGENT). zarasai.lt answers GitHub's runners
    # 403; it serves a machine in Lithuania.
    return http.get(url, timeout=120)


# A copy of the page and the files the daily job reads from it, the scan included, taken from a
# machine in Lithuania (save_copy, run daily by snapshot.py --copies): zarasai.lt answers
# GitHub's runners 403, as sirvintos.lt does. The hash check (scan_of) then reads the copy's
# scan.
COPY_DIR = snapshot.ZARASAI_COPY_DIR
# The page's reCAPTCHA site key, not kept in the copy either (snapshot.save_site_copy leaves out
# Google API keys).
_RECAPTCHA_KEY = re.compile(rb"\b6L[0-9A-Za-z_-]{38}")


def _fetch(
    today: date, keep_days: int, get: Callable[[str], bytes]
) -> tuple[bytes, list[ScheduleFile], dict[str, bytes], list[str]]:
    """The page, the files the build reads from it (select_files), their contents by URL, and
    the warnings of same_day."""
    html = get(PAGE_URL)
    linked = find_files(html.decode("utf-8", errors="replace"))
    files = select_files(linked, today, keep_days)
    return html, files, {f.url: get(f.url) for f in files}, same_day(linked)


def download(today: date, keep_days: int) -> tuple[list[tuple[SourceFile, bytes]], list[str]]:
    """The scans and the packaging files from the page or, where the site doesn't answer and
    there is a copy (COPY_DIR), the copy's, with a warning that says how old it is, as
    sirvintos.download does."""
    try:
        _, files, contents, notes = _fetch(today, keep_days, _get)
        return [(f, contents[f.url]) for f in files], notes
    except OSError as error:
        if not (COPY_DIR / snapshot.SITE_COPY_INDEX).exists():
            raise
        _, files, contents, notes = _fetch(today, keep_days, partial(snapshot.site_copy, COPY_DIR))
        note = snapshot.site_copy_note(PAGE_URL, error, COPY_DIR, today)
        print(note, file=sys.stderr)
        return [(f, contents[f.url]) for f in files], [note, *notes]


def save_copy(folder: Path | None = None, today: date | None = None) -> bool:
    """Saves the page and the files the daily job reads from it in `folder` (COPY_DIR), for
    download when the site doesn't answer: python -m schedule_pipeline.snapshot --copies, daily,
    so a new scan or packaging file comes within a day. False if the files were those of the
    copy already there, which is then left as it is."""
    today = today or snapshot.utc_today()
    html, files, contents, _ = _fetch(today, 31, _get)
    html = _RECAPTCHA_KEY.sub(b"6L_REDACTED", html)
    saved = [(f.url, contents[f.url]) for f in files]
    return snapshot.save_site_copy(folder or COPY_DIR, PAGE_URL, html, saved, today)


# --- the files -------------------------------------------------------------------


def parse_mixed(source: SourceFile, content: bytes) -> ParseResult:
    """The rows of the scan's transcription (transcriptions(), by the scan's hashes: scan_of),
    a row per rule with its dates from `source.start` to `source.end` (a rule without a date in
    them gives none). A scan no transcription has raises ValidationError."""
    rules, hashes = scan_of(transcriptions(), content)
    if rules is None:
        since = getattr(source, "since", None)
        path = RULES_PATH.replace("<day>", since.isoformat()) if since else RULES_PATH
        raise build.ValidationError(
            f"the published scan {source.file_name} changed or is new ({hashes}); "
            f"transcribe it in {path}"
        )
    start, end = getattr(source, "start", None), getattr(source, "end", None)
    if start is None or end is None:
        raise ValueError(f"{source.file_name}: no window for the rules' dates")
    warnings = []
    if source.url != rules.url:
        warnings.append(f"{source.file_name}: the scan transcribed from {rules.url}, now here")
    areas = [
        Area(
            "household",
            rule.name,
            LABEL,
            weekday=WEEKDAY_NAMES[rule.rule.weekday],
            dates=dates,
            provider=PROVIDER.id,
        )
        for rule in rules.rules
        if (dates := rule.rule.dates(start, end))
    ]
    return ParseResult(areas, warnings)


# "Pakuočių ir antrinių žaliavų išvežimo iš individualių valdų GRAFIKAS 2026 M." (folded).
_TITLE = re.compile(
    r"pakuociu ir antriniu zaliavu isvezimo is individualiu valdu grafikas (?P<year>20\d{2}) m"
)
# The rows of a schedule (folded first cells), and of its two kinds.
_HEADING = re.compile(r"(?P<number>\d+) grafikas")
_KINDS: dict[str, Kind] = {
    "melynas konteineris pakuociu popieriaus plastiko ir metalo atliekoms": "packaging",
    "zalias konteineris stiklo atliekoms": "glass",
}


@dataclass
class _Schedule:
    number: int
    dates: dict[Kind, set[date]] = field(default_factory=dict)
    addresses: str = ""


def _days(cells: list[str | None], kind: Kind, year: int, where: str) -> set[date]:
    """A row of a day a month ("19", "-": none that month; glass only)."""
    if len(cells) != 13 or fold(cells[0] or "") != "diena":
        raise ValueError(f"{where}: a row of days of {cells}")
    dates: set[date] = set()
    for month, cell in enumerate(cells[1:], start=1):
        if cell == "-" and kind == "glass":
            continue
        if not cell or not cell.isdigit() or not 1 <= int(cell) <= month_end(year, month).day:
            raise ValueError(f"{where}: not a day of {year}-{month:02}: {cell!r}")
        dates.add(date(year, month, int(cell)))
    return dates


def _schedules(rows: list[list[str | None]], year: int, where: str) -> list[_Schedule]:
    """The schedules of the file's tables. Strict: a row of other words, months out of order, a
    day the month doesn't have, a schedule without packaging, glass or addresses, and numbers out
    of order raise ValueError."""
    found: list[_Schedule] = []
    kind: Kind | None = None
    expect = "heading"
    for cells in rows:
        first = fold(cells[0] or "")
        rest = [c for c in cells[1:] if c]
        if not first and not rest:
            continue  # the empty row between two schedules
        heading = _HEADING.fullmatch(first)
        if heading and expect == "heading":
            if int(heading["number"]) != len(found) + 1:
                raise ValueError(f"{where}: {cells[0]!r} after {len(found)} schedules")
            found.append(_Schedule(len(found) + 1))
            first, rest, expect = fold(rest[0]) if len(rest) == 1 else "", [], "kind"
        # Packaging, then glass.
        wanted = "glass" if found and found[-1].dates else "packaging"
        if expect == "kind" and _KINDS.get(first) == wanted and not rest:
            kind, expect = _KINDS[first], "months"
        elif expect == "months" and first == "menuo":
            if [aratc.MONTHS.get(fold(c or "")) for c in cells[1:]] != list(range(1, 13)):
                raise ValueError(f"{where}: months of {cells}")
            expect = "days"
        elif expect == "days" and kind:
            found[-1].dates[kind] = _days(cells, kind, year, where)
            expect = "kind" if kind == "packaging" else "addresses"
        elif expect == "addresses" and first == "adresas" and len(rest) == 1:
            found[-1].addresses = rest[0]
            expect = "heading"
        else:
            raise ValueError(f"{where}: a row of {cells[:3]} (expected {expect})")
    if expect != "heading" or not found:
        raise ValueError(f"{where}: {len(found)} schedules, the last without its {expect}")
    return found


def parse_packaging(source: SourceFile, content: bytes) -> ParseResult:
    """The rows of the packaging file: a packaging and a glass row per schedule, named after its
    addresses, with the dates from the day the file applies from (`since`) to `until` (none
    after them: no row). Strict (see _schedules): also a title of another kind, a year other
    than its link's, and addresses of no known form raise ValueError."""
    where = source.file_name
    since, until = getattr(source, "since", None), getattr(source, "until", None)
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        title = _TITLE.match(fold(pdf.pages[0].extract_text() or ""))
        if not title:
            raise ValueError(f"{where}: not a packaging schedule of individual houses")
        year = int(title["year"])
        if since and since.year != year:
            raise ValueError(f"{where}: a schedule of {year}, its link says from {since}")
        rows = [
            [clean_text(c) if c is not None else None for c in row]
            for page in pdf.pages
            for table in page.find_tables()
            for row in table.extract()
        ]
    areas: list[Area] = []
    for schedule in _schedules(rows, year, where):
        name = clean_text(schedule.addresses)
        found = _ADDRESSES.fullmatch(name)
        if not found or not (found["streets"] or found["villages"]):
            raise ValueError(f"{where}: addresses of no known form: {name[:60]!r}")
        for kind, all_dates in schedule.dates.items():
            dates = {
                d
                for d in all_dates
                if (since is None or d >= since) and (until is None or d <= until)
            }
            if not dates:
                continue
            area = Area(kind, name, LABEL, dates=dates, provider=PROVIDER.id)
            weekdays = {d.weekday() for d in dates}
            if len(weekdays) == 1:
                area.weekday = WEEKDAY_NAMES[weekdays.pop()]
            if any(a.id == area.id for a in areas):
                raise ValueError(f"{where}: two {kind} schedules of {name[:60]!r}")
            areas.append(area)
    return ParseResult(areas)


def parse_food(source: SourceFile, content: bytes) -> ParseResult:
    """The rows of a food waste scan's transcription (food_transcriptions(), by the scan's
    hashes: scan_of): a row per place of each schedule (FoodSchedule), with its dates from the
    day the scan applies from (`since`) to `until`. A scan no transcription has, or one
    transcribed as a schedule of another year than its link names, fails the build if its
    period has started (`started`), as a mixed waste scan does: the workflow keeps yesterday's
    folder rather than publish food waste without it. Next year's (posted in December) gives a
    warning and no rows instead: this year's rows and the other kinds are still built."""
    food, hashes = scan_of(food_transcriptions(), content)
    since, until = getattr(source, "since", None), getattr(source, "until", None)
    problem = None
    if food is None:
        path = FOOD_PATH.replace("<day>", since.isoformat()) if since else FOOD_PATH
        problem = (
            f"{source.file_name}: the food waste scan changed or is new ({hashes}); "
            f"transcribe it in {path}"
        )
    elif since and since.year != food.year:
        problem = f"{source.file_name}: a food waste schedule of {food.year}, its link says {since}"
    if problem and getattr(source, "started", True):
        raise build.ValidationError(problem)
    if problem or food is None:
        return ParseResult([], [f"{problem}; its food waste is left out"])
    warnings = []
    if source.url != food.url:
        warnings.append(f"{source.file_name}: the scan transcribed from {food.url}, now here")
    areas: list[Area] = []
    for schedule in food.schedules:
        dates = {
            d
            for d in schedule.dates
            if (since is None or d >= since) and (until is None or d <= until)
        }
        for name in schedule.places if dates else ():
            area = Area("food", name, LABEL, dates=set(dates), provider=PROVIDER.id)
            weekdays = {d.weekday() for d in dates}
            if len(weekdays) == 1:
                area.weekday = WEEKDAY_NAMES[weekdays.pop()]
            areas.append(area)
    return ParseResult(areas, warnings)


def parse_file(source: SourceFile, content: bytes) -> ParseResult:
    """The rows of the mixed waste scan (its transcription), of a packaging file or of the
    food waste scan (its transcription)."""
    if source.kind == "food":
        return parse_food(source, content)
    return (parse_mixed if source.kind == "household" else parse_packaging)(source, content)


# --- the source ------------------------------------------------------------------

SOURCE = build.Source(
    PROVIDER,
    download,
    parse_file,
    MUNICIPALITY.min_areas,
    MUNICIPALITY.min_household_places,
    MUNICIPALITY.file_kinds,
    # Next year's routes continue this year's whose places they cover; the others wait for
    # their year, with a warning.
    partial(tratc.combine, municipality=MUNICIPALITY),
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--out", type=Path, required=True, help="directory for the output files")
    parser.add_argument(
        "--keep-days", type=int, default=31, help="drop pickup dates older than this many days"
    )
    args = parser.parse_args(argv)
    # The folder of one provider, as raseiniai.py builds its own. Without published data to
    # fall back on: a build that fails (a changed scan) writes nothing, and the workflow keeps
    # yesterday's folder.
    return raseiniai.run(args.out, args.keep_days, None, MUNICIPALITY, lambda _: SOURCE)


if __name__ == "__main__":
    raise SystemExit(failure.run(main))
