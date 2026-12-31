"""Schedules that list addresses instead of places: Nemenčinės komunalininkas' files of 2027.

One sheet, a line per address with a container, ~14,500 of them (scrape.py finds the files,
xlsx_parser.parse_xlsx hands them over):

    Teritorija | Seniūnija      | Gyvenvietė      | Gatvė     | Namo nr. | Gruodis '2026 | Sausis
    ...        | Avižienių sen. | Aleksandravo k. |           | 11       | 10d., 24d.,   | 7d.,
    ...        | Avižienių sen. | Avižienių mstl. | Durpių g. | 9A       | 1d., 15d.,    | 12d.,

The app shows rows, each with its dates, and asks for a street only where a settlement has several
(locations.py). So the addresses are joined (`join`) into the rows the company's schedules had
before: one for a settlement whose addresses all have the same dates, "Aleksandravas", else one for
each of its schedules with the streets, or the houses of a street that has several:
"Avižieniai (Durpių g. 1, 2, 3, Lubinų g.)". A settlement of one schedule keeps the id of its row
in the 2026 file, and with it the user's choice between a house and an apartment building.

An address that isn't listed gets the schedule of its street, or of its settlement, as in the
company's own calendar of these files; where there are several, the app asks.

What the list doesn't say anything about keeps its row of the schedule before (`_Before`), with the
last dates it had: small villages without a listed address, apartment buildings (the lists have
private houses only), and garden communities on a route no listed address of their village has.
Without that, an apartment building would get the days of the houses around it without a word.

When the next list replaces one before it ends, the published rows of that one stand in for it
(build.LastDates). They are read back as the addresses they were joined from (`_read_back`), so the
rows are the same as with both lists on the page.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date

from .dates import (
    WEEKDAY_NAMES,
    assign_years,
    find_year,
    months_period,
    parse_days,
    parse_month,
)
from .locations import _typo, build_locations, street_key, streets_in, variant_key
from .model import Area, Kind, ListedPlace, ParseResult, Provider, SourceFile
from .registry import Registry, Settlement, Street, fold

# The lists of 2027 have 14,463 (mixed waste) and 14,680 addresses. Far fewer means that a part of
# the file is missing: its places would keep last year's rows without a word.
MIN_ADDRESSES = 10_000
HOUSES = "Individualūs namai"
APARTMENTS = "Daugiabučiai namai"
NO_STREET = "be gatvės"  # before the houses without a street in a row's name

# The columns by their folded titles; the months are found by their names.
_COLUMNS = {
    "seniunija": "eldership",
    "gyvenviete": "settlement",
    "gatve": "street",
    "namo nr": "number",
}
_UNUSED = {"teritorija"}
_TYPE = re.compile(r"(?P<name>.+?)\s+(?P<type>k|vs|mstl|m|glž\. st)\.?")


@dataclass(frozen=True)
class Address:
    eldership: str  # "Avižienių"
    settlement: str  # "Aleksandravo k."
    street: str  # "Aleksandravo g."; "" in a village without streets
    number: str  # "9A"; "" for a line of a whole street or settlement
    dates: frozenset[date]


@dataclass
class AddressList(ParseResult):
    """`areas` are the dates only, a row for each settlement and its dates, until `join` replaces
    them with the rows to publish. Without addresses they are the published rows of a list that is
    gone from the page."""

    addresses: list[Address] = field(default_factory=list)


# --- the file ------------------------------------------------------------------


def _header(row: list[str]) -> dict[str, int] | None:
    columns = {_COLUMNS[fold(c)]: i for i, c in enumerate(row) if fold(c) in _COLUMNS}
    return columns if len(columns) == len(_COLUMNS) else None


def is_address_list(rows: list[list[str]]) -> bool:
    """Whether the first line of a sheet is the header of a list of addresses."""
    first = next((row for row in rows if any(row)), [])
    return _header(first) is not None


def _month_columns(row: list[str], year: int | None, where: str) -> list[tuple[int, int, int]]:
    """(column, year, month). `year`: the first month's, from the file's name. A month can name
    its year itself ("Gruodis '2026"): it must be the same one."""
    months: list[tuple[int, int]] = []
    for i, title in enumerate(row):
        if month := parse_month(title):
            months.append((i, month))
        elif title and fold(title) not in _COLUMNS.keys() | _UNUSED:
            raise ValueError(f"{where}: unknown column {title!r}")
    if not months:
        raise ValueError(f"{where}: no months in the header")
    if year is None:
        raise ValueError(f"{where}: cannot determine the year")
    years = assign_years([m for _, m in months], year)
    for (i, _), y in zip(months, years, strict=True):
        named = re.search(r"20\d{2}", row[i])
        if named and int(named[0]) != y:
            raise ValueError(f"{where}: {row[i]!r} is not of {y}, the year the file's name gives")
    return [(i, y, m) for (i, m), y in zip(months, years, strict=True)]


def parse(sheets: list[tuple[str, list[list[str]]]], kind: Kind, file_name: str) -> AddressList:
    """`sheets`: the title and the lines of each sheet, cells as text."""
    addresses: list[Address] = []
    warnings: list[str] = []
    period: list[tuple[int, int]] = []
    for title, rows in sheets:
        columns: dict[str, int] = {}
        months: list[tuple[int, int, int]] = []
        for line_no, row in enumerate(rows, start=1):
            where = f"{file_name} row {line_no}"
            if not any(row):
                continue
            if not columns:
                found = _header(row)
                if found is None:
                    raise ValueError(f"{where}: sheet {title!r} is no list of addresses")
                columns = found
                months = _month_columns(row, find_year(title) or find_year(file_name), where)
                period += [(year, month) for _, year, month in months]
                continue
            cell = {name: row[i] if i < len(row) else "" for name, i in columns.items()}
            if not cell["eldership"] or not cell["settlement"]:
                warnings.append(f"{where}: no eldership or settlement; not read")
                continue
            dates = set()
            for i, year, month in months:
                try:
                    days = parse_days(row[i] if i < len(row) else "")
                    dates |= {date(year, month, day) for day in days}
                except ValueError as error:
                    raise ValueError(f"{where}, {year}-{month:02}: {error}") from error
            if not dates:
                warnings.append(f"{where}: no dates for an address of {cell['settlement']!r}")
                continue
            eldership = re.sub(r"\s+sen\.?$", "", cell["eldership"])
            addresses.append(
                Address(
                    eldership, cell["settlement"], cell["street"], cell["number"], frozenset(dates)
                )
            )
    if len(addresses) < MIN_ADDRESSES:
        raise ValueError(
            f"{file_name}: only {len(addresses)} addresses (expected at least {MIN_ADDRESSES})"
        )
    rows_of = dict.fromkeys((a.eldership, a.settlement, a.dates) for a in addresses)
    areas = [
        Area(kind=kind, name=settlement, district=eldership, dates=set(dates))
        for eldership, settlement, dates in rows_of
    ]
    return AddressList(areas, warnings, months_period(period), addresses)


# --- the register's places -------------------------------------------------------


class _Places:
    """The settlements and streets of the Address Register that the list means."""

    def __init__(self, registry: Registry, provider: Provider) -> None:
        self.settlements = {
            s.code: s for s in registry.settlements if s.district in provider.elderships
        }
        self._by_name: dict[tuple[str, str], list[Settlement]] = defaultdict(list)
        for s in self.settlements.values():
            self._by_name[fold(s.district), fold(s.genitive)].append(s)
        self._streets: dict[tuple[int, str], Street | None] = {}

    def street(self, settlement: Settlement, name: str) -> Street | None:
        """The street the register calls `name`, or, if it writes the name in full, the one the
        name with its initial or its surname alone can only be."""
        key = settlement.code, name
        if key not in self._streets:
            exact = [t for t in settlement.streets if fold(t.label) == fold(name)]
            if not exact:
                named = streets_in(name, settlement, loose=True)
                exact = [t for t in settlement.streets if street_key(t) in named]
            self._streets[key] = exact[0] if len(exact) == 1 else None
        return self._streets[key]

    def find(self, eldership: str, settlement: str, streets: set[str]) -> list[Settlement]:
        """The settlements of the eldership the list calls `settlement`, `streets` the streets it
        names there. A name of another eldership's place is not that place: the list's
        Ąžuolynės k. of Bezdonių sen. isn't Ąžuolynė of Maišiagalos sen."""
        match = _TYPE.fullmatch(settlement)
        name, kind = (match["name"], f"{match['type']}.") if match else (settlement, "")
        district = fold(eldership)
        hits = self._by_name.get((district, fold(name)), [])
        if hits:
            # "Klevinės vs." and "Klevinės k." are one village in the register; Bezdonių k. and
            # Bezdonių mstl. are two.
            return [s for s in hits if s.abbr == kind] or hits
        mine = [s for s in self.settlements.values() if fold(s.district) == district]
        # "Platiniškių k." is the register's Platiniškės I and II.
        numbered = re.compile(re.escape(fold(name)) + r" [ivx]+")
        if hits := [s for s in mine if numbered.fullmatch(fold(s.genitive))]:
            return hits
        # A misspelt name, where the streets show which one is meant: "Žudiškių k." with
        # Žodiškės' Ežero, Draugystės and Plačioji g.
        return [
            s
            for s in mine
            if streets
            and _typo(fold(name), fold(s.genitive))
            and all(self.street(s, street) for street in streets)
        ]

    def name(self, settlement: Settlement) -> str:
        """As the 2026 schedules named the row of a settlement: "Aleksandravas"; with its type
        where the eldership has two of the name."""
        same = self._by_name[fold(settlement.district), fold(settlement.genitive)]
        return f"{settlement.name} {settlement.abbr}" if len(same) > 1 else settlement.name


# --- the rows ------------------------------------------------------------------

# A settlement of the register, or one it doesn't have: (eldership, name).
_Where = int | tuple[str, str]
_House = tuple[str, str]  # (street key or "", house number or "")
# The dates of an address in each of the lists, None where a list doesn't have it.
_Schedule = tuple[frozenset[date] | None, ...]


def _natural(number: str) -> list:
    return [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.findall(r"\d+|\D+", number)]


def _by_schedule(houses: dict[_House, dict[int, set[date]]], lists: int) -> dict:
    """The houses of a settlement by their dates. One that only some of the lists have (added or
    left out from one quarter to the next) goes with the only schedule its dates agree with."""
    # A line of a whole street or settlement says nothing about the houses that are listed.
    streets = {street for street, number in houses if number}
    useful = {
        house: dates
        for house, dates in houses.items()
        if house[1] or (house[0] and house[0] not in streets) or len(houses) == 1
    } or houses
    schedules: dict[_Schedule, list[_House]] = defaultdict(list)
    for house, dates in useful.items():
        found = tuple(frozenset(dates[i]) if i in dates else None for i in range(lists))
        schedules[found].append(house)
    for partial in [s for s in schedules if None in s]:
        full = [
            other
            for other in schedules
            if None not in other
            and all(p is None or p == o for p, o in zip(partial, other, strict=True))
        ]
        if len(full) == 1:
            schedules[full[0]] += schedules.pop(partial)
    return schedules


def _name(houses: list[_House], labels: dict[str, str], split: set[str]) -> str:
    """The streets of a row, and the houses of a street that is in several rows."""
    numbers: dict[str, list[str]] = defaultdict(list)
    for street, number in houses:
        numbers[street].append(number)
    parts = []
    for street in sorted(numbers, key=lambda key: fold(labels.get(key, ""))):
        if not street:
            parts.append(f"{NO_STREET} " + ", ".join(sorted(numbers[street], key=_natural)))
        elif street in split:
            listed = ", ".join(sorted(filter(None, numbers[street]), key=_natural))
            parts.append(f"{labels[street]} {listed}".strip())
        else:
            parts.append(labels[street])
    return ", ".join(part.strip() for part in parts)


def _lines(row: Area, base: str, labels: dict[str, str]) -> list[_House]:
    """The lines of a list that a published row stands for, by its name (`_name`): the houses it
    names of a street that is in several rows, the streets it has whole, or the settlement."""
    if row.name == base:
        return [("", "")]
    lines: list[_House] = []
    street = ""
    longest_first = sorted(labels.items(), key=lambda item: -len(item[1]))
    for part in row.name.removeprefix(f"{base} (").removesuffix(")").split(", "):
        key = next((k for k, name in longest_first if f"{part} ".startswith(f"{name} ")), None)
        if key is not None:
            street, part = key, part[len(labels[key]) :].strip()
        lines.append((street, part))
    return lines


def _read_back(
    rows: list[Area],
    places: _Places,
    houses: dict[_Where, dict[_House, dict[int, set[date]]]],
    labels: dict[_Where, dict[str, str]],
) -> None:
    """Adds the first list, which is gone from the page, to the addresses of the others: the
    lines its published rows stand for."""
    for row in rows:
        if not row.listed:  # a settlement the register doesn't have
            where = row.district or "", row.name
            houses[where].setdefault(("", ""), {})[0] = set(row.dates)
        for place in row.listed or []:
            settlement = places.settlements[place.settlement]
            streets = {street_key(t): t.label for t in settlement.streets} | place.labels
            for line in _lines(row, places.name(settlement), {"": NO_STREET, **streets}):
                houses[settlement.code].setdefault(line, {})[0] = set(row.dates)
            for key, label in streets.items():
                labels[settlement.code].setdefault(key, label)


def _fill_whole(houses: dict[_House, dict[int, set[date]]], lists: int) -> None:
    """One list can have a line for a whole settlement or street and the next one its houses, or
    the other way round. A list's only line there is for each house that the others name."""
    for i in range(lists):
        mine = {house: dates[i] for house, dates in houses.items() if i in dates}
        lines = Counter(street for street, _ in mine)
        for (street, _), dates in houses.items():
            whole = mine.get((street, "")) if lines[street] == 1 else None
            if whole is None and len(mine) == 1:
                whole = mine.get(("", ""))
            if whole is not None:
                dates.setdefault(i, set(whole))


def _rows(kind: Kind, lists: list[AddressList], places: _Places) -> list[str]:
    """Replaces the `areas` of the lists of one waste type with the rows to publish, each in the
    newest list that has it; returns warnings. Of the lists, only the first can be one that is
    gone from the page."""
    streets_of: dict[tuple[str, str], set[str]] = defaultdict(set)
    for result in lists:
        for a in result.addresses:
            streets_of[a.eldership, a.settlement] |= {a.street} - {""}
    found = {key: places.find(*key, streets) for key, streets in streets_of.items()}

    houses: dict[_Where, dict[_House, dict[int, set[date]]]] = defaultdict(dict)
    labels: dict[_Where, dict[str, str]] = defaultdict(dict)
    twice: set[_Where] = set()
    for i, result in enumerate(lists):
        for a in result.addresses:
            hits = found[a.eldership, a.settlement]
            if a.street and len(hits) > 1:
                hits = [s for s in hits if places.street(s, a.street)] or hits
            wheres: list[tuple[_Where, Settlement | None]] = [(s.code, s) for s in hits]
            for where, settlement in wheres or [((a.eldership, a.settlement), None)]:
                street = settlement and a.street and places.street(settlement, a.street)
                key = street_key(street) if street else variant_key(a.street) if a.street else ""
                if key:
                    labels[where].setdefault(key, street.label if street else a.street)
                dates = houses[where].setdefault((key, a.number.upper()), {})
                if i in dates and dates[i] != a.dates:
                    twice.add(where)
                dates.setdefault(i, set()).update(a.dates)
    if not lists[0].addresses:
        _read_back(lists[0].areas, places, houses, labels)

    for result in lists:
        result.areas = []
    for where, listed in houses.items():
        _fill_whole(listed, len(lists))
        settlement = places.settlements[where] if isinstance(where, int) else None
        base = places.name(settlement) if settlement else where[1]
        schedules = _by_schedule(listed, len(lists))
        rows_of = defaultdict(set)
        for schedule, group in schedules.items():
            for street, _ in group:
                rows_of[street].add(schedule)
        split = {street for street, rows in rows_of.items() if len(rows) > 1}
        for schedule, group in schedules.items():
            if not any(schedule):
                # A house of a list that is gone, whose pickups are too old to be in the published
                # data, and that the next list doesn't have.
                continue
            place = []
            if settlement:
                keys = {street for street, _ in group if street}
                # Of several rows each is a choice for the streets the list doesn't have.
                place = [ListedPlace(settlement.code)]
                if len(schedules) > 1:
                    variants = {k: labels[where][k] for k in keys if k.startswith("v")}
                    place = [ListedPlace(settlement.code, frozenset(keys), labels=variants)]
            name = base
            if len(schedules) > 1:
                name += f" ({_name(group, labels[where], split)})"
            area = Area(
                kind=kind,
                name=name,
                district=settlement.district if settlement else where[0],
                group=HOUSES if kind == "household" else None,
                dates=set().union(*filter(None, schedule)),
                listed=place,
                from_addresses=True,
            )
            weekdays = {d.weekday() for d in area.dates}
            if kind == "household" and len(weekdays) == 1:
                area.weekday = WEEKDAY_NAMES[weekdays.pop()]
            newest = max(i for i, dates in enumerate(schedule) if dates)
            lists[newest].areas.append(area)
    names = sorted(
        places.name(places.settlements[w]) if isinstance(w, int) else w[1] for w in twice
    )
    return [
        f"{kind}: {name} has addresses listed twice with other dates; the dates of both are kept"
        for name in names
    ]


# --- the schedule before -----------------------------------------------------------


def _whole(schedule: dict) -> set[str]:
    """The rows for a street that a settlement's schedule of a waste type (locations.resolve)
    doesn't name."""
    return {schedule["area"]} if "area" in schedule else set(schedule.get("candidates", []))


def _all(schedule: dict) -> set[str]:
    return _whole(schedule).union(*schedule.get("streets", {}).values())


def _row_before(schedule: dict, streets: frozenset[str], apartments: set[str]) -> str | None:
    """The one row that all these streets had, or without streets the whole settlement. A street
    that had none doesn't count."""
    by_street = schedule.get("streets", {})
    places = (
        [set(by_street.get(street, _whole(schedule))) for street in streets]
        if streets
        else [_all(schedule)]
    )
    rows = [ids - apartments for ids in places if ids - apartments]
    common = set.intersection(*rows) if rows else set()
    return common.pop() if len(common) == 1 else None


def _keep_before(
    lists: dict[Kind, list[AddressList]],
    rows: list[Area],
    registry: Registry,
    provider: Provider,
    places: _Places,
) -> list[Area]:
    """The rows of the schedule before the lists that are still needed. The list's rows get the
    dates from before its first one, where all their streets had the same row in that schedule.

    A row that also served places the list has now is replaced by a row for each settlement that
    still needs it. Under its old id it would stay in force for everyone who once chose it, and
    the app would go on showing it instead of the list's."""
    before: dict[str, list[Area]] = defaultdict(list)
    for row in rows:
        before[row.id].append(row)
    dates = {id: set().union(*(row.dates for row in same)) for id, same in before.items()}
    apartments = {id for id, same in before.items() if same[0].group == APARTMENTS}
    locations, _ = build_locations(registry, rows, provider)
    schedules = {int(place["id"][1:]): place.get("schedule", {}) for place in locations}
    labels = {int(place["id"][1:]): dict(place.get("streets", [])) for place in locations}
    kept: list[Area] = []
    for kind, results in lists.items():
        needed: dict[str, set[int]] = defaultdict(set)
        elsewhere: set[str] = set()
        areas = [area for result in results for area in result.areas]
        start = min(d for area in areas for d in area.dates)
        listed: dict[int, set[date]] = defaultdict(set)
        for area in areas:
            for place in area.listed or []:
                listed[place.settlement] |= area.dates
                schedule = schedules.get(place.settlement, {}).get(kind, {})
                if was := _row_before(schedule, place.streets, apartments):
                    area.dates |= {d for d in dates[was] if d < start}
        for code, by_kind in schedules.items():
            schedule = by_kind.get(kind, {})
            stay = _all(schedule)
            if code in listed:
                # A garden community, which has no street of the register: "S/B Žalesėlis".
                gardens: set[str] = set()
                streets: set[str] = set()
                for street, ids in schedule.get("streets", {}).items():
                    (gardens if street.startswith("v") else streets).update(ids)
                own = {id for id in gardens if dates[id] and max(dates[id]) not in listed[code]}
                stay = (stay & apartments) | own
                elsewhere |= streets | (_all(schedule) - stay)
            for id in sorted(stay):  # the same names every day (_own_rows)
                needed[id].add(code)
        names: Counter[tuple[int, str]] = Counter()
        for id, codes in needed.items():
            if id in elsewhere - apartments:
                for code in sorted(codes):
                    kept += _own_rows(
                        before[id], code, schedules[code][kind], labels[code], places, names
                    )
            else:
                kept += before[id]
    return kept


def _own_rows(
    rows: list[Area],
    code: int,
    schedule: dict,
    labels: dict[str, str],
    places: _Places,
    names: Counter[tuple[int, str]],
) -> list[Area]:
    """A row of the schedule before for one settlement on its own: "Blūdikalnis", with the
    streets where only some of them had it. A second one of that name is "Blūdikalnis (2)": they
    are different routes (`names`: how many each name has)."""
    settlement = places.settlements[code]
    streets = {s for s, ids in schedule.get("streets", {}).items() if rows[0].id in ids}
    name = places.name(settlement)
    if streets:
        name += f" ({', '.join(sorted((labels[s] for s in streets), key=fold))})"
    names[code, name] += 1
    if (count := names[code, name]) > 1:
        name += f" ({count})"
    own = {s: labels[s] for s in streets if s.startswith("v")}
    place = ListedPlace(code, frozenset(streets), rows[0].id in _whole(schedule), own)
    return [
        replace(row, name=name, district=settlement.district, dates=set(row.dates), listed=[place])
        for row in rows
    ]


def join(
    parsed: list[tuple[SourceFile, ParseResult]],
    registry: Registry,
    provider: Provider,
    published: Callable[[Callable[[dict], bool]], list[Area]],
) -> tuple[set[str], list[str]]:
    """Joins the lists of addresses among a provider's parsed files into rows, in place, and
    leaves of the other files of their waste types the rows they are still needed for; those are
    the published ones (`published` selects them, build.published_rows) once the file is gone from
    the page. Of a file that stands in for one that is gone (build.LastDates), the rows of a list
    are that list, and the others those of the schedule before it. Returns the ids of the rows of
    the schedule before, which are in force whenever they end, and warnings. Without such a list
    nothing changes."""
    lists: dict[Kind, list[tuple[SourceFile, AddressList]]] = defaultdict(list)
    for file, result in parsed:
        if isinstance(result, AddressList):
            lists[file.kind].append((file, result))
    if not lists:
        return set(), []
    places = _Places(registry, provider)
    warnings: list[str] = []
    results: dict[Kind, list[AddressList]] = {}
    for kind, files in lists.items():
        results[kind] = sorted(
            (result for _, result in files),
            key=lambda result: min(d for a in result.addresses for d in a.dates),
        )
        for file, result in list(parsed):
            if file.kind == kind and (gone := [a for a in result.areas if a.from_addresses]):
                result.areas = [a for a in result.areas if not a.from_addresses]
                results[kind].insert(0, AddressList(gone))
                parsed.append((file, results[kind][0]))
        warnings += _rows(kind, results[kind], places)

    rows: list[Area] = []
    newest: dict[Kind, ParseResult] = {}
    for kind in lists:
        files = [
            result
            for file, result in parsed
            if file.kind == kind and not isinstance(result, AddressList) and result.areas
        ]
        # The newest one: a quarter ago's rows are the same places on other days.
        ends = [max((d for a in r.areas for d in a.dates), default=date.min) for r in files]
        if files:
            newest[kind] = files[ends.index(max(ends))]
        else:
            newest[kind] = ParseResult(
                published(
                    lambda row, kind=kind: (
                        row["kind"] == kind and row.get("current") and not row.get("fromAddresses")
                    )
                )
            )
            if newest[kind].areas:
                source = SourceFile(kind=kind, url="", file_name=f"{kind} before")
                parsed.append((source, newest[kind]))
        if not newest[kind].areas:
            # They would stay away for good: nothing else has these rows any more.
            warnings.append(
                f"{kind}: no schedule before the list of addresses found; places and apartment "
                "buildings it doesn't have are left out"
            )
        rows += newest[kind].areas
    kept = _keep_before(results, rows, registry, provider, places)
    ids = {row.id for row in kept}
    for kind in lists:
        for file, result in parsed:
            if result is newest[kind]:
                result.areas = [row for row in kept if row.kind == kind]
            elif file.kind == kind and not isinstance(result, AddressList):
                result.areas = [area for area in result.areas if area.id in ids]
        if count := len({row.id for row in kept if row.kind == kind}):
            warnings.append(
                f"{kind}: {count} rows of the schedule before the list of addresses stay, for "
                "places and apartment buildings it doesn't have"
            )
    return ids, warnings
