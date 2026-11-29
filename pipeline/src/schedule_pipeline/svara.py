"""Kauno r.: schedules from the open-data file of UAB „Kauno švara“.

The company shares one CSV with every container it empties (nine municipalities, ~390k rows,
refreshed nightly). A row is one container at one address with its next pickup date and how
often it is emptied:

    Kauno r. sav.;Ringaudų sen.;Karkiškių k.;Ganyklų g.;2;52-MK-042246;2026-11-25;
    kas 14 dienų;Mišrios komunalinės   (one line in the file)

One of the municipalities is read (MUNICIPALITIES): Kauno r. The file can carry more, published
together with it (elderships of another municipality say so, `municipality`); until November
2026 Kaišiadorių r. was one, where UAB „Švara ID“ emptied only mixed waste. The others are left
out on purpose: Kauno m., Vilniaus m. and Alytaus m. are cities, which the project doesn't
cover; Alytaus r. has only packaging and glass here; Prienų r., Birštonas and Druskininkai come
from the schedules of Alytaus RATC (FROM_ALYTAUS_RATC); and Kaišiadorių r. from its new
operator, SĮ „Kaišiadorių paslaugos“ (FROM_KAISIADORIU_PASLAUGOS; schedule_pipeline.kaisiadorys).
A municipality of MUNICIPALITIES whose rows can't be read fails the build, and the daily job
keeps yesterday's files: its addresses never silently vanish from the site.

Only a few hundred distinct schedules hide behind the tens of thousands of containers, so the
output is the same shape as for Nemenčinė: a short list of schedules ("areas") with dates, and
an index from address to schedules. The index is split by eldership (seniūnija), because the
app only needs the user's own.

The file writes one place in several ways ("Akademija" and "Akademijos mstl.", "Vynuogyno" and
"Vynuogyno g.", "S. Žukausko g." and "Silvestro Žukausko g."), and lists the containers of one
building under several house numbers (house 8 has the food bin, flats 8-1 and 8-2 the mixed
ones). Spellings of one place are merged under the spelling most addresses use, checked
against the Address Register, and every address gets the containers of its building. The other
spellings stay in the address files as hidden aliases, so addresses saved under them keep
working. The list of towns gives each town its name in the Address Register too
("Akademijos mstl." is "Akademija"), which is what people type in the search.

Packaging and glass of Kauno r. are UAB „Ekonovus“'s (schedule_pipeline.ekonovus). Its
containers are matched to the addresses of this file the way spellings are merged (match_ekonovus),
and an address gets their schedules next to Kauno švara's: those rows carry `provider`
"ekonovus", and `providers` lists both companies. Addresses only Ekonovus has are added with
its schedules only, if the Address Register has them (the user sets the other kinds). If
Ekonovus can't be read, the addresses keep the glass and packaging of the published files, and
those only Ekonovus had stay (kept_ekonovus); Kauno švara's part is built as usual; --strict
(the live check of a pull request) fails instead.

Writes <out>/schedule.json, <out>/addresses/<eldership>.json and <out>/points.json. Run:
    python -m schedule_pipeline.svara --out ../site/kauno-r
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import http.cookiejar
import io
import json
import os
import re
import sys
import time
import traceback
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from . import ekonovus, snapshot

# Not `http`: that is the standard library's here (http.cookiejar, for fetch).
from . import http as web
from .addresses import AddressPoint
from .http import ATTEMPTS, USER_AGENT
from .model import SCHEMA_VERSION, clean_text
from .registry import ATTRIBUTION, Registry, Settlement, fold

# The anonymous sharing link of the file, and the download address of the same document.
SHARE_URL = (
    "https://kaunosvara.sharepoint.com/:x:/s/Atviriduomenys/"
    "IQAoxJ77_IFQTqsKRL7G5bhvAQS-Vo2yqMaFOgJerhsreP8"
)
DOWNLOAD_URL = (
    "https://kaunosvara.sharepoint.com/sites/Atviriduomenys/_layouts/15/download.aspx"
    "?UniqueId=fb9ec428-81fc-4e50-ab0a-44bec6e5b86f"
)
PROVIDER = {
    "id": "kauno-svara",
    "name": "UAB „Kauno švara“",
    "url": "https://grafikai.svara.lt/",
}
# The folder published yesterday: Ekonovus' part of it is kept when Ekonovus can't be read.
PUBLISHED_URL = "https://aurimasnav.github.io/atlieku-surinkimo-grafikas/kauno-r"


@dataclass(frozen=True)
class Municipality:
    """A municipality of the file whose addresses are published."""

    # As the app shows it ("Kaišiadorių r.").
    name: str
    # Its source in monitoring (status.py).
    id: str
    # The first column of its rows: some municipalities are written two ways.
    spellings: tuple[str, ...]
    # Fewer than this means the file or its format changed.
    min_rows: int
    min_addresses: int
    # Its Address Register snapshot (snapshot.py).
    registry_file: Path
    addresses_file: Path


# Kauno r. first. Its file names, schedule positions, `stats` and `warnings` stay what they were
# when it was alone in the files, for the app versions and monitoring that know only Kauno r.;
# elderships of the others (none now) have a `municipality`. If the rows of any of them can't be
# read, the build fails and yesterday's files are kept.
MUNICIPALITIES: tuple[Municipality, ...] = (
    # 2026: 63k rows, 39k addresses.
    Municipality(
        "Kauno r.",
        "kauno",
        ("Kauno r. sav.",),
        min_rows=30_000,
        min_addresses=20_000,
        registry_file=snapshot.KAUNO_REGISTRY_FILE,
        addresses_file=snapshot.KAUNO_ADDRESSES_FILE,
    ),
)
# In the file too, but never read here: their schedules come from UAB „Alytaus regiono atliekų
# tvarkymo centras“ (aratc.lt), the official source for them. Reading them here as well would
# give their addresses two sources. Their rules in this file ("pirmąjį mėnesyje ketvirtadienį",
# "30 mėnesio dieną, spalį") aren't all understood either.
FROM_ALYTAUS_RATC = frozenset({"Prienų r. sav.", "Birštono sav.", "Druskininkų sav."})
# Read here until November 2026 (8,738 containers at 7,726 addresses on 23 November, mixed waste
# only), never since: SĮ „Kaišiadorių paslaugos“ took over its collection from UAB „Švara ID“ on
# 16 November 2026, its rows left the file on 24 November, and schedule_pipeline.kaisiadorys
# reads the new operator's schedules (site/kaisiadoriu-r, the same source id, "kaisiadorys").
# Reading rows of it here too, should they come back, would give its addresses two sources.
FROM_KAISIADORIU_PASLAUGOS = frozenset({"Kaišiadorių r. sav.", "Kaišiadorių rajono sav."})

KINDS = {
    "Mišrios komunalinės": "household",
    "Maistinės atliekos": "food",
    "Žaliosios atliekos": "green",
    "Antrinės žaliavos": "packaging",
    "Antrinės žaliavos (popierius/plastikas)": "packaging",
    "Antrinės žaliavos (pakuotės)": "packaging",
    "Antrinės žaliavos (popierius)": "packaging",
    "Antrinės žaliavos (stiklas)": "glass",
}
MONTHS = {
    "sausį": 1,
    "vasarį": 2,
    "kovą": 3,
    "balandį": 4,
    "gegužę": 5,
    "birželį": 6,
    "liepą": 7,
    "rugpjūtį": 8,
    "rugsėjį": 9,
    "spalį": 10,
    "lapkritį": 11,
    "gruodį": 12,
}
# Days of the week as date.weekday() numbers them.
WEEKDAYS = {
    "pirmadienį": 0,
    "antradienį": 1,
    "trečiadienį": 2,
    "ketvirtadienį": 3,
    "penktadienį": 4,
    "šeštadienį": 5,
    "sekmadienį": 6,
}
# "pirmąjį mėnesyje trečiadienį": the first Wednesday of the month.
ORDINALS = {"pirmąjį": 1, "antrąjį": 2, "trečiąjį": 3, "ketvirtąjį": 4}
EVERY_DAY = ["kiekvieną mėnesio dieną", "kiekvieną mėnesį"]

# Dates are calculated this far ahead. The file is read again every day, so the phase of every
# schedule is always taken from its real next date.
HORIZON_DAYS = 180
KEEP_DAYS = 31
# Share of rows of a municipality whose waste type or frequency we may fail to understand.
MAX_SKIPPED = 0.05

# Types of settlements and streets as the file writes them (folded, without the dot), and the
# abbreviation the Address Register uses.
TOWN_TYPES = {
    "k": "k.",
    "km": "k.",
    "kaimas": "k.",
    "mstl": "mstl.",
    # Ekonovus writes "Akademijos mst." too.
    "mst": "mstl.",
    "miestelis": "mstl.",
    "m": "m.",
    "miestas": "m.",
    "vs": "vs.",
    "viensedis": "vs.",
}
STREET_TYPES = {
    "g": "g.",
    "gt": "g.",
    "gatve": "g.",
    "al": "al.",
    "aleja": "al.",
    "tak": "tak.",
    "takas": "tak.",
    "kel": "kel.",
    "kelias": "kel.",
    "pl": "pl.",
    "plentas": "pl.",
    "skg": "skg.",
    "skrg": "skg.",
    "skersgatvis": "skg.",
    "pr": "pr.",
    "prospektas": "pr.",
    "a": "a.",
    "aikste": "a.",
    "akl": "aklg.",
    "aklg": "aklg.",
    "aklagatvis": "aklg.",
}
# A town that was a miestelis is still written so after the register made it a miestas:
# "Žiežmarių mstl." is the town Žiežmariai.
FORMER_TYPES = {("mstl.", "m.")}
# Share of a town's addresses that must be on streets of a settlement elsewhere in the
# district to move it there (see merge_spellings).
MOVE_SHARE = 0.9
# A house number and what follows it: "8", "8A", "8-1", "20S-K1-2", "20S K2" (blocks are
# written with and without a dash). The containers of "8-1" and "8-2" are those of building 8.
BUILDING = re.compile(r"(\d+[A-Z]?)(?:-.+|-?K-?\d.*)?")


class ValidationError(Exception):
    pass


@dataclass(frozen=True)
class Rule:
    """Emptied every `every` days, in `months` only (all year if empty). Or on days of the week
    (`weekdays`, 0 = Monday): every week on each of them, or with `nth` on the nth of that day
    in every month (`every` is then 0); `nth` -1 is the last of that day in the month (not in
    this file: zarasai.Rule's "paskutinį mėnesio pirmadienį")."""

    every: int
    months: tuple[int, ...] = ()
    weekdays: tuple[int, ...] = ()
    nth: int = 0

    @property
    def gap(self) -> int:
        """The most days between two pickups (outside the months it skips)."""
        return 35 if self.nth else self.every

    def allows(self, day: date) -> bool:
        """Whether `day` can be a pickup: the file's next date is checked with it."""
        if self.weekdays and day.weekday() not in self.weekdays:
            return False
        if self.nth < 0:
            return (day + timedelta(days=7)).month != day.month
        return not self.nth or (day.day - 1) // 7 + 1 == self.nth


def parse_rule(text: str) -> Rule | None:
    """Understands the frequency texts of the file, e.g. "kas 14 dienų", "kas 28 dienas,
    balandį, gegužę, …, lapkritį" and "kiekvieną mėnesio dieną, kiekvieną mėnesį, penktadienį"
    (every Friday), "…, pirmadienį, penktadienį" (every Monday and Friday) and "…, pirmąjį
    mėnesyje trečiadienį" (the first Wednesday of every month). Returns None for anything
    else."""
    parts = [clean_text(p).casefold() for p in text.split(",") if clean_text(p)]
    if not parts:
        return None
    interval = re.fullmatch(r"kas (\d+) dien\w+", parts[0])
    if interval:
        months = []
        for part in parts[1:]:
            if part not in MONTHS:
                return None
            months.append(MONTHS[part])
        return Rule(int(interval.group(1)), tuple(sorted(months)))
    days = parts[2:] if parts[:2] == EVERY_DAY else []
    if len(days) == 1 and days[0] in WEEKDAYS:
        # One day a week: weekly, with the phase of its next date.
        return Rule(7)
    if len(days) > 1 and all(day in WEEKDAYS for day in days):
        return Rule(7, weekdays=tuple(sorted({WEEKDAYS[day] for day in days})))
    nth = re.fullmatch(r"(\w+) mėnesyje (\w+)", days[0]) if len(days) == 1 else None
    if nth and nth.group(1) in ORDINALS and nth.group(2) in WEEKDAYS:
        return Rule(0, weekdays=(WEEKDAYS[nth.group(2)],), nth=ORDINALS[nth.group(1)])
    return None


@dataclass(frozen=True)
class Schedule:
    """Containers emptied on the same days: same waste type, rule and phase."""

    kind: str
    rule: Rule
    # Day number of a pickup modulo `rule.every`: identical for every date of the schedule, so
    # the id stays the same from day to day and the app keeps the user's choice.
    phase: int
    text: str
    # Set when the next pickup is more than one interval away (green waste in winter): there
    # are no pickups before it.
    resumes: date | None = None

    @property
    def id(self) -> str:
        key = f"{self.kind}|{self.rule.every}|{self.phase}|{','.join(map(str, self.rule.months))}"
        if self.rule.nth:
            key += f"|{self.rule.nth}.{self.rule.weekdays[0]}"
        if self.resumes:
            key += f"|{self.resumes.isoformat()}"
        return f"k{self.kind[0]}-{hashlib.sha1(key.encode()).hexdigest()[:10]}"

    def dates(self, start: date, end: date) -> list[date]:
        start = max(start, self.resumes) if self.resumes else start
        if self.rule.nth:
            days = (start + timedelta(days=n) for n in range((end - start).days + 1))
            result = [d for d in days if self.rule.allows(d)]
        else:
            first = start + timedelta(days=(self.phase - start.toordinal()) % self.rule.every)
            days = range((end - first).days + 1)
            result = [first + timedelta(days=n) for n in days[:: self.rule.every]]
        return [d for d in result if not self.rule.months or d.month in self.rule.months]

    def to_json(self, start: date, end: date) -> dict:
        data: dict = {"id": self.id, "kind": self.kind, "rule": self.text}
        if self.rule.nth:
            # The nth weekday (0 = Monday) of every month. Added later; the app reads `dates`.
            data |= {"nth": self.rule.nth, "weekday": self.rule.weekdays[0]}
        else:
            data["every"] = self.rule.every
        if self.rule.months:
            data["months"] = list(self.rule.months)
        if self.resumes:
            data["resumes"] = self.resumes.isoformat()
        data["dates"] = [d.isoformat() for d in self.dates(start, end)]
        return data


def schedules_for(kind: str, rule: Rule, pickup: date, text: str, today: date) -> list[Schedule]:
    """The schedules of a container with this rule and next pickup. Several days a week are a
    weekly schedule each, so containers emptied on any of those days share them."""
    # The next pickup is more than one interval away (green waste in winter).
    resumes = pickup if pickup > today + timedelta(days=rule.gap) else None
    if rule.nth:
        return [Schedule(kind, rule, 0, text, resumes)]
    if rule.weekdays:
        # 1 January of the year 1, day 1, was a Monday: a weekday's days are (weekday + 1) % 7.
        weekly = Rule(7, rule.months)
        return [Schedule(kind, weekly, (day + 1) % 7, text, resumes) for day in rule.weekdays]
    return [Schedule(kind, rule, pickup.toordinal() % rule.every, text, resumes)]


def _order(schedule: Schedule) -> tuple:
    rule = schedule.rule
    return (
        schedule.kind,
        rule.every,
        rule.months,
        rule.nth,
        rule.weekdays,
        schedule.phase,
        schedule.resumes or date.min,
    )


def slug(name: str) -> str:
    """ "Užliedžių sen." -> "uzliedziu": a file name for an eldership."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    ascii_name = re.sub(r"\bsen\.?$", "", ascii_name.strip(), flags=re.IGNORECASE)
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.casefold()).strip("-") or "kita"


def house_key(value: str) -> tuple:
    """Sorts house numbers like people do: 2, 2A, 10, 10-1."""
    return tuple(int(p) if p.isdigit() else p.casefold() for p in re.findall(r"\d+|\D+", value))


# eldership -> town -> street -> house number -> schedule ids
Index = dict[str, dict[str, dict[str, dict[str, set[str]]]]]
# (eldership, town, street, house number)
Address = tuple[str, str, str, str]


def split_type(name: str, types: dict[str, str]) -> tuple[str, str | None]:
    """ "Vynuogyno g" -> ("vynuogyno", "g."), "Akademija" -> ("akademija", None): the folded
    name and the register's abbreviation of its type, if the name ends with one. Of two types
    ("Liepų al. g."), the first is the one."""
    words = name.split()
    if len(words) > 2 and fold(words[-2]) in types and fold(words[-1]) in types:
        return fold(" ".join(words[:-2])), types[fold(words[-2])]
    if len(words) > 1 and fold(words[-1]) in types:
        return fold(" ".join(words[:-1])), types[fold(words[-1])]
    return fold(name), None


def find_settlements(settlements: Iterable[Settlement], town: str) -> list[Settlement]:
    """The settlements `town` may be: the file mostly writes the genitive and the type
    ("Akademijos mstl."), sometimes the plain name ("Akademija"), a type without its dot or a
    former type (FORMER_TYPES)."""
    base, kind = split_type(town, TOWN_TYPES)
    return [
        s
        for s in settlements
        if base in (fold(s.name), fold(s.genitive))
        and (kind in (None, s.abbr) or (kind, s.abbr) in FORMER_TYPES)
    ]


def find_street(settlement: Settlement, street: str) -> int | None:
    """The register code of `street` in `settlement`, or None if it isn't there or could be
    several streets. "J. Biliūno g." is "Jono Biliūno g.", and "Vynuogyno" is "Vynuogyno g." if
    no other street has that name."""
    base, kind = split_type(street, STREET_TYPES)
    codes = set()
    for candidate in settlement.streets:
        words = fold(candidate.name).split()
        # Any number of first names may be shortened to their initials.
        forms = {" ".join([w[0] for w in words[:k]] + words[k:]) for k in range(len(words))}
        if base in forms and kind in (None, candidate.abbr):
            codes.add(candidate.code)
    return codes.pop() if len(codes) == 1 else None


def _district(eldership: str) -> str:
    """ "Garliavos apylinkių sen." -> "garliavos apylinkiu", as the register names it."""
    return re.sub(r"\s+sen$", "", fold(eldership))


def _by_district(settlements: Iterable[Settlement]) -> dict[str, list[Settlement]]:
    result: dict[str, list[Settlement]] = defaultdict(list)
    for settlement in settlements:
        result[fold(settlement.district)].append(settlement)
    return result


def register_names(index: Index, registry: Registry | None) -> dict[str, dict[str, str]]:
    """eldership -> town -> the town's name in the Address Register, for towns the file writes
    otherwise: "Akademijos mstl." -> "Akademija". People search for that name (the nominative),
    and the genitive doesn't contain it. The settlement is looked up in the town's eldership,
    then in the whole district; a town with no settlement of that name, or with settlements of
    different names, gets none."""
    if not registry:
        return {}
    in_district = _by_district(registry.settlements)
    result: dict[str, dict[str, str]] = {}
    for eldership, towns in index.items():
        for town in towns:
            found = find_settlements(in_district.get(_district(eldership), []), town)
            names = {s.name for s in found or find_settlements(registry.settlements, town)}
            if len(names) == 1 and (name := names.pop()) != town:
                result.setdefault(eldership, {})[town] = name
    return result


def _same_places(
    names: dict[str, int], resolve: Callable[[str], int | None], types: dict[str, str]
) -> dict[str, str]:
    """Maps each spelling to the spelling of its place. `names` counts the addresses written
    with each spelling. Two spellings are one place if the register gives them the same code,
    or, for names it doesn't have, if they differ only in case, spaces, dots or a missing type
    ("Žiedo g", "Žiedo") and no other place has that name. "Darbininkų g." and "Darbininkų
    skg." stay apart. The spelling with the most addresses is kept: most phones saved it."""
    keys: dict[str, tuple] = {}
    for name in names:
        code = resolve(name)
        keys[name] = ("code", code) if code is not None else ("name", *split_type(name, types))
    places_named: dict[str, set[tuple]] = defaultdict(set)
    for name, key in keys.items():
        places_named[split_type(name, types)[0]].add(key)
    for name, key in keys.items():
        if key[0] == "name" and key[2] is None:
            others = places_named[key[1]] - {key}
            if len(others) == 1:
                keys[name] = next(iter(others))
    groups: dict[tuple, list[str]] = defaultdict(list)
    for name, key in keys.items():
        groups[key].append(name)
    result = {}
    for members in groups.values():
        # On a tie, the spelling with its type, then the first in alphabetical order.
        best = min(members, key=lambda n: (-names[n], split_type(n, types)[1] is None, n))
        result.update(dict.fromkeys(members, best))
    return result


@dataclass
class Merged:
    index: Index
    # Addresses as the file writes them -> the same address in `index`, for every spelling that
    # was merged into another one. Phones may have saved them.
    aliases: dict[Address, Address]
    counts: Counter[str]


def merge_spellings(index: Index, registry: Registry | None) -> Merged:
    """Merges the spellings of one town, street or house number into one: "Akademija" and
    "Akademijos mstl.", "Vynuogyno" and "Vynuogyno g.", "21 A" and "21A". A town listed under
    an eldership the register doesn't put it in moves to the register's eldership when that is
    certain (one settlement of that name in the district, and nine in ten of its addresses are
    on its streets); otherwise it stays, and is counted."""
    settlements = registry.settlements if registry else []
    in_district = _by_district(settlements)
    elderships = {_district(name): name for name in index}
    counts: Counter[str] = Counter()

    def settlement_of(eldership: str, town: str) -> Settlement | None:
        found = find_settlements(in_district.get(_district(eldership), []), town)
        return found[0] if len(found) == 1 else None

    moved: dict[tuple[str, str], str] = {}
    for eldership, towns in index.items():
        for town, streets in towns.items():
            if not settlements or settlement_of(eldership, town):
                continue
            found = find_settlements(settlements, town)
            if not found:
                continue
            target = elderships.get(fold(found[0].district)) if len(found) == 1 else None
            known = sum(len(h) for s, h in streets.items() if find_street(found[0], s) is not None)
            if target and known >= MOVE_SHARE * sum(len(h) for h in streets.values()):
                moved[(eldership, town)] = target
                counts["movedTowns"] += 1
            else:
                counts["otherEldership"] += 1

    staged: Index = {}
    origin: dict[Address, Address] = {}
    for eldership, towns in index.items():
        for town, streets in towns.items():
            target = moved.get((eldership, town), eldership)
            for street, houses in streets.items():
                for house, ids in houses.items():
                    place = staged.setdefault(target, {}).setdefault(town, {})
                    place.setdefault(street, {}).setdefault(house, set()).update(ids)
                    origin[(eldership, town, street, house)] = (target, town, street, house)

    merged: Index = {}
    final: dict[Address, Address] = {}
    for eldership, towns in staged.items():

        def town_code(town: str, eldership: str = eldership) -> int | None:
            settlement = settlement_of(eldership, town)
            return settlement.code if settlement else None

        town_sizes = {t: sum(len(h) for h in s.values()) for t, s in towns.items()}
        town_of = _same_places(town_sizes, town_code, TOWN_TYPES)
        for town in set(town_of.values()):
            members = [t for t in towns if town_of[t] == town]
            counts["towns"] += len(members) - 1
            settlement = settlement_of(eldership, town)
            street_sizes: Counter[str] = Counter()
            for member in members:
                for street, houses in towns[member].items():
                    street_sizes[street] += len(houses)

            def street_code(street: str, settlement: Settlement | None = settlement) -> int | None:
                return find_street(settlement, street) if settlement else None

            street_of = _same_places(dict(street_sizes), street_code, STREET_TYPES)
            counts["streets"] += len(street_of) - len(set(street_of.values()))
            # Spellings of one house number: "21 A" and "21A", "2e" and "2E".
            numbers: dict[tuple[str, str], set[str]] = defaultdict(set)
            for member in members:
                for street, houses in towns[member].items():
                    for house in houses:
                        numbers[(street_of[street], _house(house))].add(house)
            house_of = {
                (street, house): min(spellings, key=lambda h: (" " in h, h != h.upper(), h))
                for (street, _), spellings in numbers.items()
                for house in spellings
            }
            counts["houses"] += sum(len(spellings) - 1 for spellings in numbers.values())
            target = merged.setdefault(eldership, {}).setdefault(town, {})
            for member in members:
                for street, houses in towns[member].items():
                    for house, ids in houses.items():
                        key = (street_of[street], house_of[(street_of[street], house)])
                        target.setdefault(key[0], {}).setdefault(key[1], set()).update(ids)
                        final[(eldership, member, street, house)] = (eldership, town, *key)

    aliases = {}
    for address, staged_address in origin.items():
        if final[staged_address] != address:
            aliases[address] = final[staged_address]
    return Merged(merged, aliases, counts)


def fill_buildings(index: Index, kind_of: dict[str, str]) -> int:
    """Gives every house number the waste types of its building: the file may list the food
    bin of house 8 under "8" and the mixed waste bins under "8-1" and "8-2". A missing type is
    taken from the house itself (8). If the house doesn't have it either, it comes from the
    flats or blocks that do (8-1, 8-2): the schedules most of them have, or all of the most
    common ones on a tie. Types a house number already has are kept as they are. Returns how
    many house numbers got something."""
    changed = 0
    for streets in (s for towns in index.values() for s in towns.values()):
        for houses in streets.values():
            buildings: dict[str, list[str]] = defaultdict(list)
            for house in houses:
                match = BUILDING.fullmatch(_house(house).upper())
                buildings[match.group(1) if match else house].append(house)
            for building, members in buildings.items():
                if len(members) < 2:
                    continue
                of_kind = {
                    (h, kind): frozenset(i for i in houses[h] if kind_of[i] == kind)
                    for h in members
                    for kind in {kind_of[i] for i in houses[h]}
                }
                main = next((h for h in members if _house(h).upper() == building), None)
                added: dict[str, set[str]] = defaultdict(set)
                for kind in {kind for _, kind in of_kind}:
                    if main is not None and (main, kind) in of_kind:
                        ids = set(of_kind[(main, kind)])
                    else:
                        votes = Counter(of_kind[(h, kind)] for h in members if (h, kind) in of_kind)
                        top = max(votes.values())
                        ids = set().union(*(s for s, n in votes.items() if n == top))
                    for house in members:
                        if (house, kind) not in of_kind:
                            added[house] |= ids
                for house, ids in added.items():
                    houses[house] |= ids
                changed += len(added)
    return changed


@dataclass
class Part:
    """The schedules and addresses of one municipality."""

    municipality: Municipality
    rows: int
    schedules: dict[str, Schedule]
    merged: Merged
    filled: int
    addresses: int
    registry: Registry | None
    warnings: list[str]


def read_part(
    municipality: Municipality, rows: list[list[str]], today: date, registry: Registry | None
) -> Part:
    """Reads the rows of one municipality. With the Address Register (`registry`), spellings
    are merged by the register's codes; without it only spellings that differ in case, spaces,
    dots or a missing type are."""
    if len(rows) < municipality.min_rows:
        raise ValidationError(f"only {len(rows)} rows for {municipality.name}")

    def eldership_of(row: list[str]) -> str:
        # A few rows have the municipality in the place of the eldership.
        return "" if row[1] in municipality.spellings else row[1]

    # Some rows have no eldership: take it from other rows of the same town.
    town_eldership = {row[2]: name for row in rows if (name := eldership_of(row))}
    schedules: dict[str, Schedule] = {}
    index: Index = {}
    skipped: Counter[str] = Counter()
    # Containers whose only date is long past have no pickup announced (not in service, or the
    # season is over): continuing their rhythm would invent dates.
    stale: Counter[str] = Counter()
    for row in rows:
        _, _, town, street, house, _container, next_date, frequency, service = row
        kind = KINDS.get(service)
        rule = parse_rule(frequency)
        try:
            pickup = date.fromisoformat(next_date)
        except ValueError:
            pickup = None
        if not kind:
            skipped[f"waste type „{service}“"] += 1
            continue
        # The next date must be one the rule has: "pirmąjį mėnesyje trečiadienį" is the first
        # Wednesday of a month.
        if not rule or not pickup or not rule.allows(pickup):
            skipped[f"frequency „{frequency}“ / date „{next_date}“"] += 1
            continue
        if pickup < today - timedelta(days=rule.gap):
            stale[kind] += 1
            continue
        eldership = eldership_of(row) or town_eldership.get(town, "")
        houses = index.setdefault(eldership, {}).setdefault(town, {}).setdefault(street, {})
        for schedule in schedules_for(kind, rule, pickup, frequency, today):
            schedules.setdefault(schedule.id, schedule)
            houses.setdefault(house, set()).add(schedule.id)

    warnings = [f"{count} rows skipped: {reason}" for reason, count in skipped.most_common()]
    warnings += [
        f"{count} {kind} containers without an upcoming pickup left out"
        for kind, count in stale.most_common()
    ]
    if sum(skipped.values()) > MAX_SKIPPED * len(rows):
        raise ValidationError("too many rows not understood: " + "; ".join(warnings))
    merged = merge_spellings(index, registry)
    filled = fill_buildings(merged.index, {i: s.kind for i, s in schedules.items()})
    address_count = sum(
        len(houses)
        for towns in merged.index.values()
        for streets in towns.values()
        for houses in streets.values()
    )
    if address_count < municipality.min_addresses:
        raise ValidationError(f"only {address_count} addresses for {municipality.name}")
    return Part(
        municipality, len(rows), schedules, merged, filled, address_count, registry, warnings
    )


def read(
    content: bytes, today: date, registries: dict[str, Registry] | None = None
) -> tuple[list[Part], list[str], Counter[str]]:
    """The parts of MUNICIPALITIES, Kauno r. first; `registries` are their Address Register
    snapshots by municipality id. Also returns how many rows each municipality that isn't read
    has. Raises ValidationError if the rows of one can't be read."""
    reader = csv.reader(io.StringIO(content.decode("utf-8-sig")), delimiter=";")
    rows = [[clean_text(c) for c in row] for row in reader if len(row) == 9]
    municipality_of = {name: m for m in MUNICIPALITIES for name in m.spellings}
    rows_of: dict[str, list[list[str]]] = defaultdict(list)
    not_read: Counter[str] = Counter()
    for row in rows:
        if row[0] in municipality_of:
            rows_of[municipality_of[row[0]].id].append(row)
        else:
            not_read[row[0]] += 1

    registries = registries or {}
    # A municipality whose rows can't be read fails the build, and the daily job keeps
    # yesterday's files with every municipality's addresses: one published yesterday must not
    # vanish from the site (until November 2026 Kaišiadorių r. was left out with a warning).
    parts = [read_part(m, rows_of[m.id], today, registries.get(m.id)) for m in MUNICIPALITIES]
    return parts, not_read


# --- UAB „Ekonovus“: glass and packaging of the same addresses ----------------------------


@dataclass
class Ekonovus:
    """UAB „Ekonovus“'s glass and packaging at the addresses of Kauno r.: read today
    (match_ekonovus) or kept from the files published before (kept_ekonovus)."""

    # Its schedules as schedule.json lists them (`provider` "ekonovus"), by id.
    areas: dict[str, dict]
    # Addresses of this file (spellings merged) -> the ids of their Ekonovus schedules; with
    # the addresses only Ekonovus has (`added`).
    keys: dict[Address, set[str]]
    # Its entry in `providers`: when it was read, what was matched, its warnings.
    entry: dict
    # Its addresses that aren't in this file, and what the file lacks: "town", "street" or
    # "house" (match_ekonovus).
    unmatched: dict[Address, str] = field(default_factory=dict)
    # Why today's read failed, if it did: the part is then the published one.
    error: str | None = None
    # Addresses of `keys` this file hasn't: Ekonovus' addresses the Address Register has.
    added: set[Address] = field(default_factory=set)
    # Of `unmatched`, those that weren't added, and why (NOT_ADDED).
    left_out: dict[Address, str] = field(default_factory=dict)


# Why an Ekonovus address this file hasn't isn't added (match_ekonovus).
NOT_ADDED = {
    "number": "without a house number",
    "register": "not in the Address Register",
    "flat": "flats with other schedules than the rest of their building",
}


def _building(house: str) -> str:
    """ "8-1" -> "8": the building of a house number (BUILDING), folded like _house."""
    match = BUILDING.fullmatch(_house(house).upper())
    return match.group(1).casefold() if match else _house(house)


def _exists(index: Index, address: Address) -> bool:
    eldership, town, street, house = address
    return house in index.get(eldership, {}).get(town, {}).get(street, {})


def _in_order(words: list[str], full: list[str]) -> bool:
    """Whether `words` are words of `full`, in its order, each written out or shortened to its
    initial ("j" for "jono"); words of `full` may be left out."""
    rest = iter(full)
    return all(any(w == f or (len(w) == 1 and f.startswith(w)) for f in rest) for w in words)


def _one_off(a: str, b: str) -> bool:
    """Whether `a` and `b` differ by at most one letter added, left out or changed."""
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i + (len(a) == len(b)) :] == b[i + 1 :]


def find_street_loosely(settlement: Settlement, street: str) -> int | None:
    """find_street, or else the only street of `settlement` with the last word and the type of
    `street` whose other words `street` has in their order, written out, shortened to initials
    or left out: Ekonovus writes "J. ir J. Vailokaičių g." for "Jono ir Juozo Vailokaičių g.",
    "Knygnešio P. Varkalos g." for "Knygnešio Petro Varkalos g." and "Biliūno g." for "J.
    Biliūno g.". Only for Ekonovus' streets: Kauno švara's spellings aren't merged this way."""
    code = find_street(settlement, street)
    if code is not None:
        return code
    base, kind = split_type(street, STREET_TYPES)
    words = base.split()
    codes = set()
    for candidate in settlement.streets:
        full = fold(candidate.name).split()
        if (
            words
            and full
            and words[-1] == full[-1]
            and kind in (None, candidate.abbr)
            and _in_order(words[:-1], full[:-1])
        ):
            codes.add(candidate.code)
    return codes.pop() if len(codes) == 1 else None


def _entry(stats: dict, warnings: list[str], refreshed: str, url: str) -> dict:
    return {
        **ekonovus.PROVIDER,
        # The report the schedules are read from.
        "source": url or ekonovus.PAGE_URL,
        # Its source in monitoring (status.py).
        "monitoringSource": ekonovus.SOURCE,
        "kinds": ["glass", "packaging"],
        "generatedAt": datetime.now(UTC).isoformat(timespec="seconds"),
        # When Ekonovus last refreshed the report's data.
        "refreshedAt": refreshed,
        "stats": stats,
        "warnings": len(warnings),
        "warningTexts": list(warnings),
    }


def _kinds_of(keys: dict[Address, set[str]], kind_of: dict[str, str]) -> dict[str, int]:
    """How many addresses have a schedule of each kind."""
    counts = Counter(kind for ids in keys.values() for kind in {kind_of[i] for i in ids})
    return dict(sorted(counts.items()))


def match_ekonovus(
    part: Part, data: ekonovus.Data, today: date, points: Iterable[AddressPoint] = ()
) -> Ekonovus:
    """Gives the addresses of this file the glass and packaging containers Ekonovus has at them,
    matched as merge_spellings merges spellings. The town: its settlement in the Address
    Register, in the town's eldership or the only one of its name in the district (Ekonovus
    writes "Garliava" or "Garliavos m.", the eldership sometimes not at all), else its name in
    the same eldership. Of two places of that name with the street, the one whose street in the
    file has the house number, else whose street the register has, or else whose house number
    it has (Ekonovus' Čebeliškės k. without an eldership). The street: its register code ("S.
    Lozoraičio g." is "Stasio Lozoraičio g."),
    else its name ("Vynuogyno" is "Vynuogyno g."), else the register street it shortens
    (find_street_loosely). The house number, kind by kind: as written ("21 A" is "21A"), else
    its building's (Ekonovus' "8" for the flats "8-1" and "8-2" of the file, and its "8-1" and
    "8-2" for the file's "8"), else the other flats of the building Ekonovus has (its "56E-2"
    for the file's "56E-3", "98-2" for "98-12"), all of them when they differ: as
    fill_buildings() gives a flat the kinds of its building's other flats (in November 2026, 75
    addresses got Ekonovus' schedules only from another flat, and 18 address and kind pairs the
    schedules of several flats). A number of Ekonovus' whose building the file lists under other
    numbers (its flats 23-3 and 23-4, the file's 23-1 and 23-2) is matched when those addresses
    have its schedules already.

    Ekonovus' addresses this file hasn't are added with Ekonovus' schedules only, when the
    Address Register (`points`, its snapshot's house numbers) has the house number or its
    building on that street of that settlement: under the file's spelling of the town and
    street if it has them, else the register's town ("Bliovų k.") and Ekonovus' street. Kauno
    švara doesn't empty containers there, or not under that number; the app lets the user set
    those schedules. A house the file lists in a town of the same name in another eldership,
    whose settlement the register hasn't the number in, isn't added: it is the file's address
    (Alšėnų sen.'s Armaniškių k. Tiesioji g. 16 is Ringaudų sen.'s). The others get no schedule,
    and are counted by what the file lacks and why they weren't added (NOT_ADDED)."""
    index = part.merged.index
    settlements = part.registry.settlements if part.registry else []
    in_district = _by_district(settlements)
    # The house numbers of the register, by settlement and street code.
    house_numbers: dict[tuple[int, int | None], set[str]] = defaultdict(set)
    for point in points:
        house_numbers[(point.settlement, point.street)].add(_house(point.number))

    def settlement(eldership: str, town: str) -> Settlement | None:
        found = find_settlements(in_district.get(_district(eldership), []), town)
        if len(found) != 1:
            found = find_settlements(settlements, town)
        return found[0] if len(found) == 1 else None

    def registered(place: Settlement | None, street: str, house: str) -> bool:
        """Whether the register has the house number (or its building) on the street."""
        code = find_street_loosely(place, street) if place and street else None
        if not place or not house or (street and code is None):
            return False
        known = house_numbers.get((place.code, code), set())
        return _house(house) in known or _building(house) in known

    # The towns of the file, by their settlement's register code and by their name.
    place_of: dict[tuple[str, str], Settlement | None] = {}
    towns_at: dict[int, list[tuple[str, str]]] = defaultdict(list)
    towns_named: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for eldership, towns in index.items():
        for town in towns:
            place = place_of[(eldership, town)] = settlement(eldership, town)
            if place:
                towns_at[place.code].append((eldership, town))
            towns_named[split_type(town, TOWN_TYPES)[0]].append((eldership, town))

    def towns_of(eldership: str, town: str) -> list[list[tuple[str, str]]]:
        """The places the town may be, each with its towns of the file (spellings of one
        place, or one place under two elderships)."""
        place = settlement(eldership, town)
        if place and towns_at.get(place.code):
            return [towns_at[place.code]]
        named = towns_named.get(split_type(town, TOWN_TYPES)[0], [])
        mine = [t for t in named if _district(t[0]) == _district(eldership)]
        if mine:
            return [mine]
        # Without its eldership (or with one that has no town of that name): each place of
        # that name, and the street decides.
        places: dict[object, list[tuple[str, str]]] = defaultdict(list)
        for found in named:
            places[place_of[found].code if place_of[found] else found].append(found)
        return list(places.values())

    codes: dict[tuple[str, str], dict[str, int | None]] = {}
    loose: dict[tuple[str, str], dict[str, int | None]] = {}

    def code_of(town: tuple[str, str], street: str) -> int | None:
        """The register code of a street of the file."""
        if town not in codes:
            place = place_of[town]
            codes[town] = {
                s: find_street(place, s) if place and s else None for s in index[town[0]][town[1]]
            }
        return codes[town].get(street)

    def loose_code_of(town: tuple[str, str], street: str) -> int | None:
        """The register code of a street of the file, read as Ekonovus' streets are."""
        if town not in loose:
            place = place_of[town]
            loose[town] = {
                s: find_street_loosely(place, s) if place and s else None
                for s in index[town[0]][town[1]]
            }
        return loose[town].get(street)

    def streets_of(town: tuple[str, str], street: str) -> list[str]:
        streets, place = index[town[0]][town[1]], place_of[town]
        if not street:
            return [s for s in streets if not s]
        same = []
        if place:
            code = find_street(place, street)
            same = [s for s in streets if code is not None and code_of(town, s) == code]
        if not same:
            base, kind = split_type(street, STREET_TYPES)
            for other in streets:
                other_base, other_kind = split_type(other, STREET_TYPES)
                if (
                    other
                    and other_base == base
                    and (kind == other_kind or None in (kind, other_kind))
                ):
                    same.append(other)
        if not place:
            return same
        # And the spellings of the same register street the file has apart (its 35 addresses
        # on "Knygnešio P. Varkalos g." and 2 on "Knygnešio Petro Varkalos g."), or a shortened
        # name of a street the file writes in full ("Gustaičio g." for its "Andriaus Gustaičio
        # g.").
        code = find_street_loosely(place, street)
        same += [
            s
            for s in streets
            if s not in same and code is not None and loose_code_of(town, s) == code
        ]
        if code is None:
            return same
        # And the only spelling of the file the register can't read that is one letter off
        # Ekonovus' street or the register's name of it ("Viesulio g." for "Viesulo g.",
        # "Andriaus Gustaičo g." for "Andriaus Gustaičio g.") or the same name and type
        # ("Kranto.g" for "Kranto g."): the same street, so its houses get the containers
        # instead of a second address of the house. Never a bare name that may be either of two
        # types ("J. Biliūno").
        base, kind = split_type(fold(street), STREET_TYPES)
        names = {base} | {fold(r.name) for r in place.streets if r.code == code}
        near = []
        for other in streets:
            if not other or other in same or loose_code_of(town, other) is not None:
                continue
            other_base, other_kind = split_type(fold(other), STREET_TYPES)
            if (
                other_base not in names
                and any(_one_off(name, other_base) for name in names)
                and other_kind in (None, kind)
            ) or (other_base in names and other_kind == kind is not None):
                near.append(other)
        return same + (near if len(near) == 1 else [])

    by_address: dict[Address, list[ekonovus.Container]] = defaultdict(list)
    for container in data.containers:
        address = (container.eldership, container.town, container.street, container.house)
        by_address[address].append(container)
    # The streets of the file Ekonovus' streets may be, by place, or why there are none: all of
    # them, and those of places whose register settlement has the street.
    streets_at: dict[
        tuple[str, str, str],
        tuple[list[list[tuple[str, str, str]]], list[list[tuple[str, str, str]]]] | str,
    ] = {}
    # The streets of the file each of Ekonovus' addresses is on.
    street_of: dict[Address, list[tuple[str, str, str]]] = {}
    # A street of the file -> kind -> Ekonovus' house numbers on it -> their schedules.
    found_at: dict[tuple[str, str, str], dict[str, dict[str, set[str]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(set))
    )
    why: dict[Address, str] = {}
    for address, containers in by_address.items():
        eldership, town, street, house = address
        if (eldership, town, street) not in streets_at:
            places = towns_of(eldership, town)
            found = [[(*t, s) for t in towns for s in streets_of(t, street)] for towns in places]
            found = [streets for streets in found if streets]
            listed = found
            if len(found) > 1 and street:
                # Places of one name that both have the street: the one the register has it in.
                listed = [
                    streets
                    for streets in found
                    if any(
                        (found_place := place_of[key[:2]]) is not None
                        and find_street_loosely(found_place, street) is not None
                        for key in streets
                    )
                ] or found
            # Places of one name that both have the street: which one is unknown.
            reason = "street" if len(places) == 1 else "town"
            streets_at[(eldership, town, street)] = (found, listed) if found else reason
        target = streets_at[(eldership, town, street)]
        if isinstance(target, str):
            why[address] = target
            continue
        found, target = target
        if len(found) > 1:
            # Places of one name that both have the street: the one whose street in the file
            # has the house number first. The file puts some houses in the other place's
            # eldership (Alšėnų sen.'s Armaniškių k. Tiesioji g. 16, which the register has in
            # Ringaudų sen.'s Armaniškiai), and a second address of the house would split its
            # schedules.
            have = [
                streets
                for streets in found
                if any(
                    _house(house) in {_house(h) for h in index[k[0]][k[1]][k[2]]} for k in streets
                )
            ]
            if len(have) == 1:
                target = have
        if len(target) > 1:
            # Still both: the one the register has the house number in.
            target = [
                s for s in target if any(registered(place_of[k[:2]], street, house) for k in s)
            ]
            if len(target) != 1:
                why[address] = "town"
                continue
        street_of[address] = target[0]
        for key in target[0]:
            for container in containers:
                found_at[key][data.kind(container)][_house(house)].add(container.schedule)

    keys: dict[Address, set[str]] = defaultdict(set)
    taken: set[tuple[tuple[str, str, str], str]] = set()
    for key, kinds in found_at.items():
        eldership, town, street = key
        for house in index[eldership][town][street]:
            for houses in kinds.values():
                if _house(house) in houses:
                    numbers = [_house(house)]
                elif _building(house) in houses:
                    numbers = [_building(house)]
                elif "," in house:
                    # One key for several houses ("11,13,15"): each of them Ekonovus has.
                    numbers = [n for n in map(_house, house.split(",")) if n in houses]
                else:
                    numbers = [n for n in houses if _building(n) == _building(house)]
                for number in numbers:
                    keys[(eldership, town, street, house)] |= houses[number]
                    taken.add((key, number))
    # Ekonovus' numbers of a building the file lists under other numbers: matched when its
    # addresses have their schedules already (an address takes the schedules of its own
    # number, see above, so another flat's are often the same ones).
    for key, kinds in found_at.items():
        of_building: dict[str, set[str]] = defaultdict(set)
        for house in index[key[0]][key[1]][key[2]]:
            of_building[_building(house)] |= keys.get((*key, house), set())
        for number in {n for houses in kinds.values() for n in houses}:
            ids = set().union(*(houses.get(number, set()) for houses in kinds.values()))
            if (key, number) not in taken and ids <= of_building.get(_building(number), set()):
                taken.add((key, number))
    for address, streets in street_of.items():
        if not any((k, _house(address[3])) in taken for k in streets):
            why[address] = "house"

    added, left_out, moved = _add_ekonovus_only(
        part,
        by_address,
        why,
        street_of,
        towns_of,
        place_of,
        towns_at,
        loose_code_of,
        registered,
        streets_of,
    )
    for address, key in moved.items():
        # The house the file lists under another eldership: matched there.
        keys[key] |= {c.schedule for c in by_address[address]}
        del why[address]
    for address, ids in added.items():
        keys[address] |= ids

    start, end = today - timedelta(days=KEEP_DAYS), today + timedelta(days=HORIZON_DAYS)
    used = {i for ids in keys.values() for i in ids}
    areas = {i: data.schedules[i].to_json(start, end) for i in sorted(used)}
    kind_of = {i: s.kind for i, s in data.schedules.items()}
    missing = Counter(why.values())
    not_added = Counter(left_out.values())
    stats = {
        "containers": data.counts(),
        "ekonovusAddresses": len(by_address),
        "matched": len(by_address) - len(why),
        # Ekonovus' addresses this file hasn't, by what it lacks: their town, their street (in
        # a town it has) or their house number (on a street it has).
        "notMatched": {reason: missing[reason] for reason in ("town", "street", "house")},
        # Of those, the addresses added from the Address Register (new addresses of the files,
        # with Ekonovus' schedules only), and why the others weren't.
        "added": len(added),
        "notAdded": {reason: not_added[reason] for reason in NOT_ADDED},
        # The addresses that got Ekonovus' schedules (with the added ones), and of which kind.
        "addresses": len(keys),
        "addressesWith": _kinds_of(keys, kind_of),
        "areas": dict(sorted(Counter(a["kind"] for a in areas.values()).items())),
    }
    warnings = list(data.warnings)
    if left_out:
        warnings.append(
            f"{len(left_out)} of {len(by_address)} Ekonovus addresses are neither in Kauno švara's"
            " file nor added from the Address Register, so they get no schedule: "
            + ", ".join(f"{not_added[reason]} {text}" for reason, text in NOT_ADDED.items())
        )
    entry = _entry(stats, warnings, data.model.refreshed, data.model.url)
    return Ekonovus(areas, dict(keys), entry, why, added=set(added), left_out=left_out)


def _add_ekonovus_only(
    part: Part,
    by_address: dict[Address, list[ekonovus.Container]],
    why: dict[Address, str],
    street_of: dict[Address, list[tuple[str, str, str]]],
    towns_of: Callable[[str, str], list[list[tuple[str, str]]]],
    place_of: dict[tuple[str, str], Settlement | None],
    towns_at: dict[int, list[tuple[str, str]]],
    code_of: Callable[[tuple[str, str], str], int | None],
    registered: Callable[[Settlement | None, str, str], bool],
    streets_of: Callable[[tuple[str, str], str], list[str]],
) -> tuple[dict[Address, set[str]], dict[Address, str], dict[Address, Address]]:
    """The addresses Ekonovus' addresses this file hasn't (`why`) are added as, with their
    schedules, why the others aren't, and those that are the file's addresses in another
    eldership (see match_ekonovus)."""
    index = part.merged.index
    settlements = part.registry.settlements if part.registry else []
    elderships = {_district(name): name for name in index}

    def in_register(eldership: str, town: str, street: str, house: str) -> Settlement | None:
        """The settlement of a town the file hasn't: of its name (and type, if one fits), in
        its eldership if it has one of that name there, with the street and the house number."""
        base, kind = split_type(town, TOWN_TYPES)
        named = [s for s in settlements if base in (fold(s.name), fold(s.genitive))]
        typed = [s for s in named if kind in (None, s.abbr) or (kind, s.abbr) in FORMER_TYPES]
        mine = [s for s in typed or named if _district(eldership) == fold(s.district)]
        found = [s for s in mine or typed or named if registered(s, street, house)]
        return found[0] if len(found) == 1 else None

    def own(towns: list[tuple[str, str]], place: Settlement | None) -> tuple[str, str]:
        """Of the file's towns of one place, the one in the place's eldership."""
        return min(
            towns, key=lambda t: (bool(place) and _district(t[0]) != fold(place.district), t)
        )

    def lacks(other: str, town: str, street: str, house: str, place: Settlement) -> bool:
        """Whether the register hasn't the house number in the file's town of another
        eldership: in its settlement, or, for a town the register can't place, in any
        settlement of that name but Ekonovus' (`place`)."""
        found = place_of.get((other, town))
        if found is not None:
            return not registered(found, street, house)
        base = split_type(town, TOWN_TYPES)[0]
        return not any(
            s.code != place.code
            and base in (fold(s.name), fold(s.genitive))
            and registered(s, street, house)
            for s in settlements
        )

    def listed_elsewhere(
        home: tuple[str, str], street: str, house: str, place: Settlement
    ) -> Address | None:
        """The file's address of the house in a town of the same name in another eldership,
        whose register settlement hasn't the house number: the house the file lists under
        another eldership (Alšėnų sen.'s Armaniškių k. Tiesioji g. 16, which the register has in
        Ringaudų sen.'s Armaniškiai only). Two villages that both have it are two houses."""
        hits = [
            (other, home[1], s, h)
            for other, towns in index.items()
            if other != home[0] and home[1] in towns
            if lacks(other, home[1], street, house, place)
            for s in streets_of((other, home[1]), street)
            for h in towns[home[1]][s]
            if _house(h) == _house(house)
        ]
        return hits[0] if len(hits) == 1 else None

    # Ekonovus' address -> where it goes: (eldership, town, the file's spellings of its street,
    # none for a street the file hasn't, the register code of the street, the settlement).
    found: dict[Address, tuple[str, str, list[str], int | None, Settlement]] = {}
    left_out: dict[Address, str] = {}
    # Ekonovus' address -> the file's address of the house in another eldership.
    moved: dict[Address, Address] = {}
    for address in sorted(why):
        eldership, town, street, house = address
        if not house:
            left_out[address] = "number"
            continue
        on_street, places = street_of.get(address), towns_of(eldership, town)
        if on_street:
            # On a street of the file, at a house number it hasn't.
            place = place_of[on_street[0][:2]]
            home = own([key[:2] for key in on_street], place)
            file_streets = [key[2] for key in on_street if key[:2] == home]
        elif len(places) == 1 and place_of[places[0][0]]:
            # In a town of the file, on a street it hasn't.
            place = place_of[places[0][0]]
            home, file_streets = own(places[0], place), []
        else:
            # In a town the file hasn't, or in one of several of that name.
            place = in_register(eldership, town, street, house)
            known = towns_at.get(place.code) if place else None
            home, file_streets = (own(known, place) if known else None), []
        if not place or not registered(place, street, house):
            left_out[address] = "register"
            continue
        if home is None:
            # The register's town, written as the file writes towns.
            name = elderships.get(fold(place.district))
            if not name:
                left_out[address] = "register"
                continue
            home = (name, f"{place.genitive} {place.abbr}")
        if street and (key := listed_elsewhere(home, street, house, place)):
            moved[address] = key
            continue
        code = find_street_loosely(place, street) if street else None
        found[address] = (*home, file_streets, code, place)

    # A street the file hasn't: Ekonovus' spelling of it that most of its addresses there use,
    # if the register reads it as that street, or else the register's.
    spellings: dict[tuple[str, str, int | None], Counter[str]] = defaultdict(Counter)
    for address, (eldership, town, file_streets, code, _) in found.items():
        if not file_streets:
            spellings[(eldership, town, code)][address[2]] += 1

    def streets_named(eldership: str, town: str, code: int | None, place: Settlement) -> list[str]:
        if code is None:
            return [""]
        if (eldership, town) in place_of:
            on_file = [s for s in index[eldership][town] if code_of((eldership, town), s) == code]
            if on_file:
                return sorted(on_file, key=lambda s: (-len(index[eldership][town][s]), s))
        counts = spellings[(eldership, town, code)]
        best = min(counts, key=lambda s: (-counts[s], s))
        if find_street(place, best) == code:
            return [best]
        return [next(f"{s.name} {s.abbr}" for s in place.streets if s.code == code)]

    # The street of each, and the spellings of one house number ("21 A" and "21A").
    target: dict[Address, tuple[str, str, str]] = {}
    spelled: dict[tuple[str, str, str, str], set[str]] = defaultdict(set)
    for address, (eldership, town, file_streets, code, place) in found.items():
        streets = file_streets or streets_named(eldership, town, code, place)
        on_file = index.get(eldership, {}).get(town, {})
        if any(_building(h) == _building(address[3]) for s in streets for h in on_file.get(s, {})):
            # A flat of a building the file has, with other schedules than its other numbers.
            left_out[address] = "flat"
            continue
        target[address] = (eldership, town, streets[0])
        spelled[(eldership, town, streets[0], _house(address[3]))].add(address[3])
    added: dict[Address, set[str]] = defaultdict(set)
    for address, (eldership, town, street) in target.items():
        forms = spelled[(eldership, town, street, _house(address[3]))]
        house = min(forms, key=lambda h: (" " in h, h != h.upper(), h))
        added[(eldership, town, street, house)] |= {c.schedule for c in by_address[address]}
    return dict(added), left_out, moved


def kept_ekonovus(
    part: Part, published: dict | None, files: dict[str, dict], today: date, error: str
) -> Ekonovus | None:
    """Ekonovus' part of the files published before (`published`, schedule.json, and `files`,
    its address files by name), at the addresses this file still has (or has merged into
    another spelling), and at those it had added that only Ekonovus has (match_ekonovus): when
    Ekonovus can't be read today, the glass and packaging stay as they were, as every
    provider's part does. None if they had none."""
    mine = ekonovus.PROVIDER["id"]
    entry = next((p for p in (published or {}).get("providers", []) if p.get("id") == mine), None)
    if not published or not entry:
        return None
    areas = published["areas"]
    index, aliases = part.merged.index, part.merged.aliases
    keys: dict[Address, set[str]] = defaultdict(set)
    added: set[Address] = set()
    for data in files.values():
        for town, streets in data["towns"].items():
            for street, houses in streets.items():
                for house, positions in houses.items():
                    ids = {areas[p]["id"] for p in positions if areas[p].get("provider") == mine}
                    address: Address | None = (data["eldership"], town, street, house)
                    if not ids or not address:
                        continue
                    if not _exists(index, address) and address in aliases:
                        address = aliases[address]
                    if _exists(index, address):
                        keys[address] |= ids
                    elif len(ids) == len(positions):
                        # Only Ekonovus had it.
                        keys[address] |= ids
                        added.add(address)
    if not keys:
        return None
    start = (today - timedelta(days=KEEP_DAYS)).isoformat()
    used = {i for ids in keys.values() for i in ids}
    kept = {
        area["id"]: {**area, "dates": [d for d in area["dates"] if d >= start]}
        for area in areas
        if area.get("provider") == mine and area["id"] in used
    }
    kind_of = {i: area["kind"] for i, area in kept.items()}
    stats = {**entry["stats"], "addresses": len(keys), "addressesWith": _kinds_of(keys, kind_of)}
    if "added" in stats:
        stats["added"] = len(added)
    return Ekonovus(kept, dict(keys), {**entry, "stats": stats}, error=error, added=added)


def add_ekonovus(part: Part, found: Ekonovus) -> None:
    """Adds Ekonovus' schedules to the addresses of the part, and the addresses only Ekonovus
    has (`found.added`) to it."""
    for (eldership, town, street, house), ids in found.keys.items():
        streets = part.merged.index.setdefault(eldership, {}).setdefault(town, {})
        streets.setdefault(street, {}).setdefault(house, set()).update(ids)


def load_published(base: str) -> tuple[dict | None, dict[str, dict]]:
    """schedule.json of the published folder `base` and, if it has Ekonovus' schedules, its
    address files by name; (None, {}) if nothing is published there."""
    try:
        published = json.loads(web.get(f"{base}/schedule.json", timeout=60))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None, {}
        raise
    if not any(a.get("provider") == ekonovus.PROVIDER["id"] for a in published["areas"]):
        return published, {}
    files = {}
    for entry in published["elderships"]:
        url = f"{base}/addresses/{urllib.parse.quote(entry['id'])}.json"
        files[entry["id"]] = json.loads(web.get(url, timeout=60))
    return published, files


def _stats(part: Part) -> dict:
    merged, counts = part.merged, Counter(s.kind for s in part.schedules.values())
    return {
        "rows": part.rows,
        "addresses": part.addresses,
        # Towns with Kauno švara's containers: not those of addresses only Ekonovus has.
        "towns": sum(
            any(
                i in part.schedules
                for houses in streets.values()
                for ids in houses.values()
                for i in ids
            )
            for towns in merged.index.values()
            for streets in towns.values()
        ),
        "areas": dict(sorted(counts.items())),
        # Spellings of one place merged into one, and house numbers that got waste types from
        # the rest of their building (see merge_spellings and fill_buildings).
        "merged": {
            "towns": merged.counts["towns"],
            "streets": merged.counts["streets"],
            "houses": merged.counts["houses"],
            "townsMovedToTheirEldership": merged.counts["movedTowns"],
            "townsInAnotherEldership": merged.counts["otherEldership"],
            "aliases": len(merged.aliases),
            "filledFromBuilding": part.filled,
        },
    }


def _files(
    part: Part, position: dict[str, int], taken: set[str], label: str | None
) -> tuple[dict[str, dict], list[dict]]:
    """The address files of one municipality and its entries in the list of elderships, which
    say `label` as their municipality. `taken` are file names other municipalities use."""
    index, merged = part.merged.index, part.merged
    # File names stay the same as long as the elderships do: phones saved them.
    file_of: dict[str, str] = {}
    for eldership in sorted(set(index) | {a[0] for a in merged.aliases}, key=str.casefold):
        name = slug(eldership)
        while name in taken:  # two elderships with the same ASCII name
            name += "-2"
        file_of[eldership] = name
        taken.add(name)
    # Spellings merged into another one, by the eldership they were written under: town ->
    # street -> house -> [eldership file, town, street, house] of the address to use. Not shown
    # in the app's lists; they keep addresses saved with these spellings working.
    aliases: dict[str, dict] = {}
    for (eldership, town, street, house), target in sorted(merged.aliases.items()):
        streets = aliases.setdefault(eldership, {}).setdefault(town, {})
        streets.setdefault(street, {})[house] = [file_of[target[0]], *target[1:]]

    files: dict[str, dict] = {}
    elderships = []
    names = register_names(index, part.registry)
    for eldership, name in file_of.items():
        towns = index.get(eldership, {})
        files[name] = {
            "eldership": eldership,
            "towns": {
                town: {
                    street: {
                        house: sorted(position[i] for i in ids)
                        for house, ids in sorted(houses.items(), key=lambda kv: house_key(kv[0]))
                    }
                    for street, houses in sorted(streets.items(), key=lambda kv: kv[0].casefold())
                }
                for town, streets in sorted(towns.items(), key=lambda kv: kv[0].casefold())
            },
        }
        if eldership in aliases:
            files[name]["aliases"] = aliases[eldership]
        entry: dict = {"id": name, "name": eldership}
        # Added later: apps that don't know it take every eldership to be in Kauno r.
        if label:
            entry["municipality"] = label
        entry["towns"] = sorted(towns, key=str.casefold)
        # Added later: apps that don't know it search the town names only.
        if eldership in names:
            entry["registerNames"] = dict(sorted(names[eldership].items()))
        elderships.append(entry)
    return files, elderships


def assemble(
    parts: list[Part], today: date, found: Ekonovus | None = None
) -> tuple[dict, list[dict[str, dict]]]:
    """schedule.json and the address files of each part (by file name, in the order of
    `parts`), with Ekonovus' schedules (`found`, already added to the addresses)."""
    start, end = today - timedelta(days=KEEP_DAYS), today + timedelta(days=HORIZON_DAYS)
    # Address files refer to schedules by their position in this list, to stay small. Those of
    # Kauno r. come first, in their order, so its files are the same as when it was alone; the
    # schedules only the others have follow, then Ekonovus'.
    ordered: list[Schedule] = []
    for part in parts:
        known = {s.id for s in ordered}
        ordered += sorted((s for s in part.schedules.values() if s.id not in known), key=_order)
    position = {s.id: i for i, s in enumerate(ordered)}
    added = sorted(found.areas.values(), key=lambda a: (a["kind"], a["id"])) if found else []
    position |= {area["id"]: len(ordered) + n for n, area in enumerate(added)}

    taken: set[str] = set()
    files_of: list[dict[str, dict]] = []
    elderships: list[dict] = []
    for n, part in enumerate(parts):
        files, entries = _files(part, position, taken, part.municipality.name if n else None)
        files_of.append(files)
        elderships += entries

    first, *others = parts
    dataset: dict = {
        "schemaVersion": SCHEMA_VERSION,
        "generatedAt": datetime.now(UTC).isoformat(timespec="seconds"),
        "provider": PROVIDER,
        "source": SHARE_URL,
        "municipality": first.municipality.spellings[0],
        "stats": _stats(first),
        # For monitoring (status.py): how many warnings, and what they said.
        "warnings": len(first.warnings),
        "warningTexts": list(first.warnings),
    }
    if others:
        # The same for the other municipalities: a source each in monitoring.
        dataset["otherMunicipalities"] = [
            {
                "id": part.municipality.id,
                "name": part.municipality.name,
                "stats": _stats(part),
                "warnings": len(part.warnings),
                "warningTexts": list(part.warnings),
            }
            for part in others
        ]
    # Added with Ekonovus: the companies of the data, with the pages their schedules come from.
    # Rows without a `provider` are Kauno švara's.
    dataset["providers"] = [{**PROVIDER, "source": SHARE_URL}, *([found.entry] if found else [])]
    dataset["areas"] = [s.to_json(start, end) for s in ordered] + added
    dataset["elderships"] = elderships
    return dataset, files_of


def build(
    content: bytes,
    today: date,
    registries: dict[str, Registry] | None = None,
    glass_and_packaging: ekonovus.Data | None = None,
    points: Iterable[AddressPoint] = (),
) -> tuple[dict, dict[str, dict], list[str]]:
    """Returns (schedule.json, {eldership file: addresses file}, warnings); warnings of the
    municipalities after Kauno r. start with their name. `registries`: see read().
    `glass_and_packaging`: Ekonovus' containers, matched to the addresses of Kauno r. (and
    `points`, Kauno r.'s house numbers in the Address Register, tell which of those only
    Ekonovus has are added)."""
    parts, _ = read(content, today, registries)
    found = None
    if glass_and_packaging:
        found = match_ekonovus(parts[0], glass_and_packaging, today, points)
        add_ekonovus(parts[0], found)
    dataset, files_of = assemble(parts, today, found)
    files = {name: data for files in files_of for name, data in files.items()}
    first, *others = parts
    warnings = first.warnings + [
        f"{part.municipality.name}: {warning}" for part in others for warning in part.warnings
    ]
    return dataset, files, warnings


def _house(number: str) -> str:
    return re.sub(r"\s+", "", number).casefold()


def locate_table(
    files: dict[str, dict], registry: Registry, points: list[AddressPoint], generated_at: str
) -> tuple[dict, int]:
    """Coordinates for "use my location": the addresses of `files` found in the Address
    Register. `places` are [eldership file, eldership, town, street]; each point is
    [lat * 1e5, lon * 1e5, place index, house number]. Also returns how many addresses
    weren't found (they can still be picked by hand)."""
    by_settlement: dict[int, dict[tuple[int | None, str], AddressPoint]] = {}
    for point in points:
        by_settlement.setdefault(point.settlement, {})[(point.street, _house(point.number))] = point

    places: list[list[str]] = []
    rows = []
    missing = 0
    for file_name, data in files.items():
        for town, streets in data["towns"].items():
            candidates = find_settlements(registry.settlements, town)
            # Two villages of one name: the one in this eldership.
            same = [
                c
                for c in candidates
                if fold(c.district) and fold(c.district) in fold(data["eldership"])
            ]
            for street, houses in streets.items():
                place = None
                for house in houses:
                    found = None
                    for settlement in same or candidates:
                        code = find_street(settlement, street) if street else None
                        if street and code is None:
                            continue
                        known = by_settlement.get(settlement.code, {})
                        # "10-2" may be a flat or a building of house 10.
                        base = re.match(r"\d+[a-z]?", _house(house))
                        found = known.get((code, _house(house))) or (
                            known.get((code, base.group())) if base else None
                        )
                        if found:
                            break
                    if not found:
                        missing += 1
                        continue
                    if place is None:
                        place = len(places)
                        places.append([file_name, data["eldership"], town, street])
                    rows.append([round(found.lat * 1e5), round(found.lon * 1e5), place, house])
    rows.sort()
    table = {"generatedAt": generated_at, "source": ATTRIBUTION, "places": places, "points": rows}
    return table, missing


def join_tables(tables: list[dict]) -> dict:
    """One table of the tables of several municipalities: the places of the first keep their
    index, and the points stay sorted."""
    places: list[list[str]] = []
    rows: list[list] = []
    for table in tables:
        offset = len(places)
        places += table["places"]
        rows += [[lat, lon, place + offset, house] for lat, lon, place, house in table["points"]]
    rows.sort()
    return {**tables[0], "places": places, "points": rows}


def fetch(sleep=time.sleep) -> bytes:
    """Downloads the CSV: opening the sharing link sets an anonymous cookie, which the download
    address then accepts."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            opener = urllib.request.build_opener(
                urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
            )
            opener.addheaders = [("User-Agent", USER_AGENT)]
            with opener.open(SHARE_URL, timeout=120) as response:
                response.read()
            with opener.open(DOWNLOAD_URL, timeout=300) as response:
                return response.read()
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == ATTEMPTS:
                raise
            sleep(2**attempt)
    raise AssertionError("unreachable")


def write(out: Path, dataset: dict, files: dict[str, dict]) -> None:
    def dump(path: Path, data: dict) -> None:
        path.write_text(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
        )

    addresses = out / "addresses"
    addresses.mkdir(parents=True, exist_ok=True)
    for old in addresses.glob("*.json"):
        old.unlink()
    for name, data in files.items():
        dump(addresses / f"{name}.json", data)
    dump(out / "schedule.json", dataset)


def _summary(part: Part, files: dict[str, dict], folder: Path, located: str) -> list[str]:
    """The job summary of one municipality."""
    stats = _stats(part)
    named = sum(len(names) for names in register_names(part.merged.index, part.registry).values())
    sizes = sorted((folder / f"{name}.json" for name in files), key=lambda p: p.stat().st_size)
    lines = [
        f"## {part.municipality.name} (Kauno švara)",
        "",
        f"- {stats['rows']} containers at {stats['addresses']} addresses in {stats['towns']} towns",
        f"- {named} towns can also be searched by their name in the Address Register",
        f"- schedules: {', '.join(f'{count} {kind}' for kind, count in stats['areas'].items())}",
        f"- {len(files)} address files, largest {sizes[-1].stat().st_size // 1024} KB"
        f" ({sizes[-1].name})",
        "- spellings merged: {towns} towns, {streets} streets, {houses} house numbers;"
        " {townsMovedToTheirEldership} towns moved to their eldership,"
        " {townsInAnotherEldership} left under another one; {aliases} old spellings kept as"
        " aliases; {filledFromBuilding} house numbers got waste types of their building".format(
            **stats["merged"]
        ),
    ]
    lines += [located] if located else []
    lines += [f"- warning: {w}" for w in part.warnings]
    return [*lines, ""]


def _ekonovus_summary(found: Ekonovus | None, error: str | None, addresses: int) -> list[str]:
    """The job summary of Ekonovus' part; `addresses`: how many Kauno r. has."""
    lines = ["## Kauno r. glass and packaging (Ekonovus)", ""]
    if error:
        state = f"published data from {found.entry['generatedAt']} kept" if found else "left out"
        lines += [f"**Today's read failed ({state}):** {error}", ""]
    if not found:
        return lines
    stats = found.entry["stats"]

    def listed(counts: dict[str, int]) -> str:
        return ", ".join(f"{n} {kind}" for kind, n in counts.items())

    # Of the file's addresses and those added.
    addresses += stats.get("added", 0)
    share = f"{stats['addresses'] / addresses:.1%}" if addresses else "-"
    missing = stats["notMatched"]
    lines += [
        f"- {stats['addresses']} of the {addresses} addresses got Ekonovus' schedules ({share}):"
        f" {listed(stats['addressesWith'])}; schedules: {listed(stats['areas'])}",
        f"- {sum(stats['containers'].values())} containers ({listed(stats['containers'])}) at"
        f" {stats['ekonovusAddresses']} addresses, {stats['matched']} of them in Kauno švara's"
        f" file; not in it: {missing['town']} in towns, {missing['street']} on streets,"
        f" {missing['house']} at house numbers it doesn't have",
    ]
    if "added" in stats:
        lines.append(
            f"- {stats['added']} addresses only Ekonovus"
            " has added from the Address Register (glass and packaging only); not added: "
            + ", ".join(f"{stats['notAdded'].get(r, 0)} {text}" for r, text in NOT_ADDED.items())
        )
    lines.append(f"- the report's data was refreshed {found.entry['refreshedAt']}")
    lines += [
        f"- added: {', '.join(part for part in address if part)}"
        for address in sorted(found.added)[:5]
    ]
    lines += [
        f"- not added ({NOT_ADDED[reason]}): " + ", ".join(part for part in address if part)
        for reason in NOT_ADDED
        for address in sorted(a for a, r in found.left_out.items() if r == reason)[:5]
    ]
    lines += [f"- warning: {w}" for w in found.entry["warningTexts"]]
    return [*lines, ""]


def read_ekonovus(
    part: Part, saved: Path | None, today: date, points: Iterable[AddressPoint] = ()
) -> Ekonovus:
    """Ekonovus' glass and packaging at the addresses of the part, from its report (or from an
    answer kept with python -m schedule_pipeline.ekonovus --save); `points`: see match_ekonovus."""
    answer = ekonovus.Answer.load(saved) if saved else ekonovus.fetch()
    return match_ekonovus(part, ekonovus.read(answer, today), today, points)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, required=True, help="directory for the output files")
    parser.add_argument("--csv", type=Path, help="read this file instead of downloading")
    parser.add_argument(
        "--ekonovus",
        type=Path,
        help="read this answer of Ekonovus' report (ekonovus --save) instead of asking it",
    )
    parser.add_argument(
        "--published",
        default=PUBLISHED_URL,
        help="the published Kauno r. folder, for Ekonovus' part if it can't be read today",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="fail if Ekonovus' part can't be read instead of keeping its published part",
    )
    args = parser.parse_args(argv)

    content = args.csv.read_bytes() if args.csv else fetch()
    # The snapshots of the Address Register (see snapshot.py) tell which spellings are one place
    # and give the addresses coordinates. Without one the app still works: fewer spellings are
    # merged, and "use my location" doesn't find the addresses of that municipality.
    registries = {
        m.id: snapshot.load_registry(m.registry_file)[0]
        for m in MUNICIPALITIES
        if m.registry_file.exists()
    }
    today = date.today()
    try:
        parts, not_read = read(content, today, registries)
    except ValidationError as error:
        print(f"Validation failed: {error}", file=sys.stderr)
        return 1
    # The house numbers of the Address Register: coordinates for "use my location", and which of
    # the addresses only Ekonovus has are real ones.
    points_of = {
        part.municipality.id: snapshot.load_points(part.municipality.addresses_file)
        for part in parts
        if part.registry and part.municipality.addresses_file.exists()
    }
    # Ekonovus' glass and packaging. Its failure must not hold back Kauno švara's data: its
    # published part is kept instead, as the daily job keeps every provider's.
    error = None
    try:
        kauno = points_of.get(parts[0].municipality.id)
        found = read_ekonovus(parts[0], args.ekonovus, today, kauno[0] if kauno else ())
    except Exception as failure:
        if args.strict:
            print(f"Validation failed: Ekonovus: {failure}", file=sys.stderr)
            return 1
        traceback.print_exc()
        error = f"{type(failure).__name__}: {failure}"
        try:
            found = kept_ekonovus(parts[0], *load_published(args.published), today, error)
        except (OSError, ValueError, KeyError, TypeError) as problem:
            # Without yesterday's files we can't tell whether leaving the part out takes
            # schedules away from users: fail, and the daily job keeps yesterday's folder.
            print(
                f"Validation failed: Ekonovus can't be read ({error}), nor its published part"
                f" ({type(problem).__name__}: {problem})",
                file=sys.stderr,
            )
            return 1
        if found:
            kept = f"the data published on {found.entry['generatedAt'][:10]} is kept"
        else:
            kept = "there is no published data to keep, so it is left out"
        # An annotation on the workflow run.
        print(f"::warning::The Ekonovus part of the Kauno r. build failed; {kept}. {error}")
    if found:
        add_ekonovus(parts[0], found)
    dataset, files_of = assemble(parts, today, found)
    write(args.out, dataset, {name: data for files in files_of for name, data in files.items()})

    lines: list[str] = []
    tables = []
    for part, files in zip(parts, files_of, strict=True):
        located = ""
        if part.registry and part.municipality.id in points_of:
            points, taken_at = points_of[part.municipality.id]
            table, missing = locate_table(files, part.registry, points, dataset["generatedAt"])
            tables.append(table)
            located = (
                f'- {len(table["points"])} addresses with coordinates for "use my location" '
                f"({missing} not found in the Address Register snapshot of {taken_at})"
            )
        lines += _summary(part, files, args.out / "addresses", located)
    lines += _ekonovus_summary(found, error, parts[0].addresses)
    if tables:
        (args.out / "points.json").write_text(
            json.dumps(join_tables(tables), ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
    elsewhere = {
        **dict.fromkeys(FROM_ALYTAUS_RATC, "Alytaus RATC"),
        **dict.fromkeys(FROM_KAISIADORIU_PASLAUGOS, "Kaišiadorių paslaugos"),
    }
    lines += [
        "",
        "Not read: "
        + ", ".join(
            f"{name or '(no municipality)'} ({count} rows"
            + (f", from {elsewhere[name]})" if name in elsewhere else ")")
            for name, count in not_read.most_common()
        ),
    ]
    text = "\n".join(lines) + "\n"
    print(text)
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as fh:
            fh.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
