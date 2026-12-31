"""Entry point: scrape each provider's page, parse every schedule file, validate, write
schedule.json and addresses.json.

Vilniaus rajonas has two companies, each with its own part of schedule.json (model.Provider):
UAB „Nemenčinės komunalininkas“ (scrape.py) and UAB „Nemėžio komunalininkas“ (nemezio.py). A
part whose source is down or changed its format is replaced with the same part of the data
published yesterday, so one company's problem doesn't hold back the other's data.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import urllib.error
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from functools import cache
from pathlib import Path

from . import address_list, failure, http, nemezio, not_posted, scrape, snapshot
from . import addresses as address_points
from . import registry as address_register
from .handover import hand_over
from .locations import build_locations
from .model import (
    SCHEMA_VERSION,
    Area,
    Kind,
    ListedPlace,
    ParseResult,
    Provider,
    SourceFile,
    interval_days,
)
from .pdf_parser import parse_pdf
from .registry import Registry
from .scrape import PAGE_URL, fetch, find_schedule_files
from .xlsx_parser import DEFAULT_GROUP, parse_xlsx

# Fewer areas than this means the format changed and the parser missed rows.
MIN_AREAS: dict[Kind, int] = {"household": 100, "packaging": 10, "glass": 10}
KINDS: tuple[Kind, ...] = ("household", "packaging", "glass", "food", "green")
# Share of household rows that must link to a register settlement; below it, matching broke.
MIN_LINKED_HOUSEHOLD = 0.85
# Served settlements had ~50k addresses in 2026; far fewer means the download went wrong.
MIN_ADDRESS_POINTS = 20_000
# Yesterday's data, for the part of a provider whose build fails today.
PUBLISHED_URL = "https://aurimasnav.github.io/atlieku-surinkimo-grafikas"


class ValidationError(Exception):
    pass


def parse_file(source: SourceFile, content: bytes) -> ParseResult:
    if source.file_name.lower().endswith(".xlsx"):
        return parse_xlsx(content, source.kind, source.file_name)
    if source.file_name.lower().endswith(".pdf"):
        return parse_pdf(content, source.kind, source.file_name)
    raise ValueError(f"unsupported file type: {source.file_name}")


Download = Callable[[date, int], tuple[list[tuple[SourceFile, bytes]], list[str]]]


def download_nemencine(today: date, keep_days: int) -> tuple[list[tuple[SourceFile, bytes]], list]:
    html = fetch(PAGE_URL).decode("utf-8", errors="replace")
    return [(f, fetch(f.url)) for f in find_schedule_files(html)], []


@dataclass(frozen=True)
class Source:
    """How to build one provider's part of the data."""

    provider: Provider
    download: Download
    parse: Callable[[SourceFile, bytes], ParseResult]
    min_areas: dict[Kind, int]
    # Settlements that must get a household schedule.
    min_household_places: int = 0
    # Kinds of schedule in a file of each kind, where a file has more than one.
    file_kinds: dict[Kind, tuple[Kind, ...]] = field(default_factory=dict)
    # Joins the parsed files' rows in place before they are merged (tratc.combine: this year's
    # routes and the next's); returns warnings.
    combine: Callable[[list[tuple[SourceFile, ParseResult]], Registry, date], list[str]] | None = (
        None
    )


NEMENCINE = Source(scrape.PROVIDER, download_nemencine, parse_file, MIN_AREAS)
NEMEZIO = Source(
    nemezio.PROVIDER,
    nemezio.download,
    nemezio.parse_file,
    nemezio.MIN_AREAS,
    nemezio.MIN_HOUSEHOLD_PLACES,
    nemezio.FILE_KINDS,
)
SOURCES = (NEMENCINE, NEMEZIO)


def merge_areas(areas: list[Area]) -> list[Area]:
    """Combines rows with identical text from different periods (e.g. two quarterly PDFs)."""
    merged: dict[str, Area] = {}
    for area in areas:
        existing = merged.get(area.id)
        if existing:
            existing.dates |= area.dates
            existing.note = existing.note or area.note
            existing.interval_days = _shortest(existing.interval_days, area.interval_days)
            existing.listed = existing.listed or area.listed
            existing.from_addresses = existing.from_addresses or area.from_addresses
        else:
            merged[area.id] = area
    return list(merged.values())


def current_rows(parsed: list[tuple[SourceFile, ParseResult]], today: date) -> set[str]:
    """Ids of the rows in the newest schedule of each kind: the files that still run past today,
    or, between the end of one period and the publication of the next, the latest ones."""
    ends: dict[tuple[Kind, str, str], list[tuple[date, ParseResult]]] = {}
    for source, result in parsed:
        dates = [d for a in result.areas for d in a.dates]
        if dates:
            # Each municipality's files on their own (sratc: one is late with next year's), and
            # each group's (aratc: Druskininkai's farmsteads).
            key = (source.kind, source.municipality, source.group)
            ends.setdefault(key, []).append((max(dates), result))
    ids: set[str] = set()
    for files in ends.values():
        latest = max(end for end, _ in files)
        for end, result in files:
            if end >= today or end == latest:
                ids |= {a.id for a in result.areas}
    return ids


def _shortest(*days: int | None) -> int | None:
    return min((d for d in days if d), default=None)


def drop_old_dates(areas: list[Area], cutoff: date, keep: set[str] = frozenset()) -> list[Area]:
    """Drops dates before `cutoff`. Rows in `keep` stay with at least their last date, so the
    app can tell their place is served and when the last pickup was.

    First each row gets the days between its last pickups (`interval_days`), from all its dates:
    the published ones go back a month only, so a row collected once a month would soon have one
    date left, and status.next_due couldn't tell when its next pickup is due. A row kept from the
    published data (published_rows) has its dates cut already: it keeps the interval it was
    published with, unless its dates give a shorter one."""
    result = []
    for area in areas:
        area.interval_days = _shortest(interval_days(area.dates), area.interval_days)
        recent = {d for d in area.dates if d >= cutoff}
        if not recent and area.id in keep and area.dates:
            recent = {max(area.dates)}
        area.dates = recent
        if area.dates or area.note:
            result.append(area)
    return result


def validate(areas: list[Area], kinds: set[str], min_areas: dict[Kind, int] = MIN_AREAS) -> None:
    """`kinds`: the kinds of schedule the files found on the page have."""
    problems = []
    for kind, minimum in min_areas.items():
        if kind not in kinds:
            problems.append(f"no {kind} schedule file found on the page")
            continue
        count = sum(1 for a in areas if a.kind == kind)
        if count < minimum:
            problems.append(f"only {count} {kind} areas parsed (expected at least {minimum})")
    if problems:
        raise ValidationError("; ".join(problems))


def coverage(areas: list[dict]) -> dict[str, dict[str, str]]:
    result = {}
    for kind in KINDS:
        dates = [d for a in areas if a["kind"] == kind for d in a["dates"]]
        if dates:
            result[kind] = {"from": min(dates), "to": max(dates)}
    return result


def _area_order(area: dict) -> tuple:
    # Individual houses first: most users live in one, and the picker shows rows in this order.
    group = area.get("group") or DEFAULT_GROUP
    return (
        area["kind"],
        group != DEFAULT_GROUP,
        area.get("district") or "",
        area["name"].casefold(),
    )


def build_dataset(
    sources: list[tuple[SourceFile, bytes]],
    registry: Registry,
    today: date,
    keep_days: int,
    source: Source = NEMENCINE,
    before: Callable[[], dict | None] | None = None,
) -> tuple[dict, list[str]]:
    """One provider's part: the same shape as schedule.json, with only its rows and places.
    `before`: the data published before, for the last dates of a file the next one has replaced
    before it ended (LastDates; None: they aren't kept)."""
    provider = source.provider
    parsed = [(file, source.parse(file, content)) for file, content in sources]
    warnings = [warning for _, result in parsed for warning in result.warnings]
    kept = LastDates(provider, today, before)
    warnings += kept.stand_in(parsed)
    if source.combine:
        warnings += source.combine(parsed, registry, today)
    kept.finish()

    def published(keep: Callable[[dict], bool]) -> list[Area]:
        data = before() if before else None
        return published_rows(data, provider, keep) if data else []

    kept_rows, notes = address_list.join(parsed, registry, provider, published)
    warnings += notes
    if provider.place_lists:
        kept_rows |= hand_over(parsed, registry, provider, today)
    for file, result in parsed:
        for area in result.areas:
            area.files = file.file_group
    areas = [area for _, result in parsed for area in result.areas]

    current_ids = current_rows(parsed, today) | kept_rows
    areas = drop_old_dates(merge_areas(areas), today - timedelta(days=keep_days), current_ids)
    for area in areas:
        area.current = area.id in current_ids
    files = [file for file, _ in sources]
    kinds = {k for f in files for k in source.file_kinds.get(f.kind, (f.kind,))}
    validate(areas, kinds, source.min_areas)

    # Only rows of the newest schedules take part in matching, so old periods can't create
    # ambiguity, and places stay linked between two pickups.
    current = [a for a in areas if a.current]
    locations, report = build_locations(registry, current, provider)
    household = [a for a in current if a.kind == "household"]
    unmatched_household = sum(1 for u in report["unmatched"] if u.startswith("household:"))
    if household and 1 - unmatched_household / len(household) < MIN_LINKED_HOUSEHOLD:
        raise ValidationError(
            f"only {len(household) - unmatched_household}/{len(household)} household rows "
            "matched an Address Register settlement"
        )
    places = sum(1 for loc in locations if "household" in loc.get("schedule", {}))
    if places < source.min_household_places:
        raise ValidationError(
            f"only {places} settlements got a household schedule "
            f"(expected at least {source.min_household_places})"
        )
    warnings += [f"not linked to any settlement: {u}" for u in report["unmatched"]]
    whole_municipality = provider.route_town or provider.settlement_rows or provider.section_town
    whole_municipality = whole_municipality or provider.reader
    unknown = "a settlement or a street" if whole_municipality else "a settlement of the eldership"
    warnings += [f"not {unknown}: {u}" for u in report.get("unknownPlaces", [])]

    rows = sorted((a.to_json() for a in areas), key=_area_order)
    dataset = {
        "schemaVersion": SCHEMA_VERSION,
        "generatedAt": datetime.now(UTC).isoformat(timespec="seconds"),
        "source": provider.url,
        "addressSource": address_register.ATTRIBUTION,
        "files": [_file_json(f, provider) for f in files],
        "coverage": coverage(rows),
        "matching": report["stats"],
        "areas": rows,
        "locations": locations,
        **({"notPosted": waiting} if (waiting := not_posted.kinds(parsed)) else {}),
    }
    return dataset, warnings


def _file_json(file: SourceFile, provider: Provider) -> dict:
    data = {"kind": file.kind, "name": file.file_name, "url": file.url}
    if not provider.legacy:
        data["provider"] = provider.id
    return data


# --- several providers in one file -----------------------------------------------


def _is_mine(item: dict, provider: Provider) -> bool:
    """Rows, places and files of the first provider have no `provider` field."""
    return item.get("provider") == (None if provider.legacy else provider.id)


def published_part(published: dict, provider: Provider) -> dict | None:
    """A provider's part of the data published before, or None if it had none."""
    entry = next((p for p in published.get("providers", []) if p["id"] == provider.id), None)
    if entry is None and provider.legacy:
        entry = published  # published before there were several providers
    if entry is None:
        return None
    areas = [a for a in published["areas"] if _is_mine(a, provider)]
    if not areas:
        return None
    part = {
        "schemaVersion": published["schemaVersion"],
        "generatedAt": entry["generatedAt"],
        "source": provider.url,
        "addressSource": published.get("addressSource", address_register.ATTRIBUTION),
        "files": [f for f in published.get("files", []) if _is_mine(f, provider)],
        "coverage": entry.get("coverage", {}),
        "matching": entry.get("matching", {}),
        "areas": areas,
        "locations": [loc for loc in published.get("locations", []) if _is_mine(loc, provider)],
        "warnings": entry.get("warnings", 0),
    }
    # Data published before the texts were (status.py: none of its warnings count as new).
    if "warningTexts" in entry:
        part["warningTexts"] = entry["warningTexts"]
    # Of the day it was built: too old to be evidence of today (status.drop_unproven).
    if "notPosted" in entry:
        part["notPosted"] = entry["notPosted"]
    return part


def _published_places(part: dict) -> dict[str, list[ListedPlace]]:
    """The places of the rows that know them (Area.listed), by row id."""
    listed = {row["id"] for row in part["areas"] if row.get("listed")}
    places: dict[str, list[ListedPlace]] = {}
    for location in part["locations"] if listed else []:
        labels = dict(location.get("streets", []))
        for schedule in location.get("schedule", {}).values():
            whole = {schedule.get("area"), *schedule.get("candidates", [])}
            streets_of: dict[str, set[str]] = {id: set() for id in whole}
            for street, ids in schedule.get("streets", {}).items():
                for id in ids:
                    streets_of.setdefault(id, set()).add(street)
            for id in streets_of.keys() & listed:
                streets = streets_of[id]
                own = {s: labels[s] for s in streets if s.startswith("v")}
                place = ListedPlace(int(location["id"][1:]), frozenset(streets), id in whole, own)
                places.setdefault(id, []).append(place)
    return places


def published_rows(published: dict, provider: Provider, keep: Callable[[dict], bool]) -> list[Area]:
    """The rows of a provider's part of the data published before that `keep` selects, as they
    were: for a file of a source that can't be read today, so its places keep yesterday's rows
    and the other files are still updated (raseiniai, jonava)."""
    part = published_part(published, provider)
    places = _published_places(part) if part else {}
    rows: list[Area] = []
    for row in part["areas"] if part else []:
        area = Area(
            kind=row["kind"],
            name=row["name"],
            district=row.get("district"),
            group=row.get("group"),
            weekday=row.get("weekday"),
            note=row.get("note"),
            dates={date.fromisoformat(d) for d in row["dates"]},
            provider=row.get("provider"),
            interval_days=row.get("intervalDays"),
            files=row.get("files", row["kind"]),
            from_document=row.get("fromDocument", False),
            listed=places.get(row["id"], []) if row.get("listed") else None,
            from_addresses=row.get("fromAddresses", False),
        )
        # The same id, or it isn't the same row.
        if keep(row) and area.id == row["id"]:
            rows.append(area)
    return rows


# --- the last dates of a file that is gone ------------------------------------------


def _place(file_group: str) -> str:
    """The municipality and eldership of a file group: "packaging||Betygalos" -> "|Betygalos"."""
    return file_group.partition("|")[2]


_Period = tuple[date, date]  # the first and the last day


def _whole_years(dates: set[date]) -> _Period | None:
    """The period of a file that states none: the calendar years its dates are of."""
    return (date(min(dates).year, 1, 1), date(max(dates).year, 12, 31)) if dates else None


def _is_whole_years(period: _Period) -> bool:
    start, end = period
    return (start.month, start.day, end.month, end.day) == (1, 1, 12, 31)


@dataclass
class LastDates:
    """The last pickups of a file the provider has replaced with the next one before it ended: next
    year's before 31 December, April-June's before 31 March. The page has the next schedule only,
    and the dates until it starts would be gone.

    The rows published before stand in for the file (stand_in), with their dates before the next
    one's first day, before the files' rows are joined (Source.combine): everything after works as
    with both files on the page, and the next file's rows continue them. They are published again,
    so they are there the next day too, until the next file is the one in force.

    Only when no file of the group (SourceFile.file_group) is for today. That is what the files
    say of themselves, the months of a table or a link (ParseResult.period, SourceFile.period), or
    else the years of their dates; never when their first pickup is. A corrected file of
    January-March is for January-March, whatever days it has left: its dates count, not
    yesterday's. A group without any file is gone too if its waste type is in another file that
    starts later. And only dates before the next file: the later ones are its own, whatever an
    older version of it said."""

    provider: Provider
    today: date
    before: Callable[[], dict | None] | None
    # Rows whose published dates are all the next file's (glass, collected last in October): the
    # day before it, taken off again (finish), tells the joining which period they are of.
    marked: list[tuple[Area, date]] = field(default_factory=list)

    def _next_start(self, periods: list[_Period]) -> date | None:
        """The first day of the next of these files, if none of them is for today."""
        if any(start <= self.today <= end for start, end in periods):
            return None
        return min((start for start, _ in periods if start > self.today), default=None)

    def _over(self, periods: list[_Period]) -> bool:
        """Whether these files have all ended. Without a period nothing tells."""
        return bool(periods) and all(end < self.today for _, end in periods)

    def stand_in(self, parsed: list[tuple[SourceFile, ParseResult]]) -> list[str]:
        """Adds a file of the rows to keep before each next one that needs it; returns a
        warning for each. Data published before that can't be downloaded raises: without it we
        can't tell whether pickups are lost, and the part published yesterday has them."""
        if self.before is None:
            return []
        # The files' periods: of each file group, and of each waste type of its place (a
        # municipality, an eldership), whichever file has it.
        groups: dict[str, list[_Period]] = {}
        kinds: dict[tuple[str, str], list[_Period]] = {}
        parts: set[tuple[str, date]] = set()  # groups with a file of a part of a year, from a day
        for file, result in parsed:
            stated = result.period or file.period
            dates: dict[str, set[date]] = {}
            for area in result.areas:
                dates.setdefault(area.kind, set()).update(area.dates)
            found = groups.setdefault(file.file_group, [])
            if period := stated or _whole_years(set().union(*dates.values())):
                found.append(period)
            if stated and not _is_whole_years(stated):
                parts.add((file.file_group, stated[0]))
            for kind, days in dates.items():
                if period := stated or _whole_years(days):
                    kinds.setdefault((kind, _place(file.file_group)), []).append(period)
        ahead = {g: start for g, periods in groups.items() if (start := self._next_start(periods))}
        kinds_ahead = {k: start for k, spans in kinds.items() if (start := self._next_start(spans))}
        if not ahead and not kinds_ahead:
            return []
        published = self.before()
        if published is None:
            return []
        # The rows whose file is gone, and when the next one starts: the group has a later file,
        # or none but files that have ended and the waste type is in another, later one (Panevėžio
        # r.'s glass, in 2027 with the packaging).
        gone: dict[str, list[Area]] = {}
        starts: dict[str, date] = {}
        for row in published_rows(published, self.provider, lambda r: r.get("current", False)):
            group = row.files or row.kind
            own = group in groups and not self._over(groups[group])
            start = ahead.get(group) if own else kinds_ahead.get((row.kind, _place(group)))
            if start:
                gone.setdefault(group, []).append(row)
                starts[group] = min(start, starts.get(group, start))
        warnings = [
            f"{group}: no schedule until {start}, and none was published before"
            for group, start in ahead.items()
            if group not in gone and not _is_season(group, start)
        ]
        for group, rows in sorted(gone.items()):
            end = starts[group] - timedelta(days=1)
            last = max((d for a in rows for d in a.dates if self.today <= d <= end), default=None)
            if last is None:  # none of them has a pickup left before the next file's
                if (group, starts[group]) in parts and self._misses_pickups(
                    parsed, group, starts[group]
                ):
                    warnings.append(
                        f"{group}: no schedule for today; the next starts on {starts[group]}"
                    )
                continue
            for area in rows:
                recent = {d for d in area.dates if d <= end}
                if area.dates and not recent:
                    recent = {end}
                    self.marked.append((area, end))
                area.dates = recent
            own_files = [i for i, (file, _) in enumerate(parsed) if file.file_group == group]
            at = own_files[0] if own_files else self._with_type(parsed, rows[0].kind, _place(group))
            file = self._file(parsed[at][0], group, groups.get(group, []), end)
            parsed.insert(at, (file, ParseResult(rows)))
            warnings.append(
                f"{group}: the schedule from {starts[group]} has replaced the one before it; the "
                f"pickups of its {len(rows)} rows until {last} {LAST_DATES_KEPT}"
            )
        return warnings

    def _misses_pickups(
        self, parsed: list[tuple[SourceFile, ParseResult]], group: str, start: date
    ) -> bool:
        """Whether a file before the next one, which is for a part of a year, is missing: there is
        time for two pickups until it starts. For one there can be, days after the last pickup."""
        intervals = sorted(
            days
            for file, result in parsed
            if file.file_group == group
            for area in result.areas
            if (days := interval_days(area.dates))
        )
        return (
            bool(intervals)
            and not _is_season(group, start)
            and (start - self.today).days > 2 * intervals[len(intervals) // 2]
        )

    def _file(self, like: SourceFile, group: str, periods: list[_Period], end: date) -> SourceFile:
        """The file that stands in until `end`: of its group and this year, after any file of it
        that has ended, as each provider's own SourceFile says its period, where it does."""
        file = copy.copy(like)
        file.kind = group.partition("|")[0]
        file.file_name = f"{group} until {end}"
        ended = [last for _, last in periods if last < self.today]
        start = max([date(self.today.year, 1, 1), *(last + timedelta(days=1) for last in ended)])
        months = start.month, end.month if end.year == self.today.year else 12
        period = {
            "year": self.today.year,
            "months": months if months != (1, 12) else None,
            "start": start,
            "end": end,
        }
        for name in period.keys() & vars(file).keys():
            setattr(file, name, period[name])
        return file

    @staticmethod
    def _with_type(parsed: list[tuple[SourceFile, ParseResult]], kind: str, place: str) -> int:
        """The first file of the place that has the waste type."""
        return next(
            i
            for i, (file, result) in enumerate(parsed)
            if _place(file.file_group) == place and any(a.kind == kind for a in result.areas)
        )

    def finish(self) -> None:
        for area, day in self.marked:
            area.dates.discard(day)


def _is_season(file_group: str, start: date) -> bool:
    """Green waste collected from April to November: nothing is missing before its file starts."""
    return file_group.startswith("green") and (start.month, start.day) != (1, 1)


# The end of the warning about them. Nobody has to act on it: never new (status.new_warnings).
LAST_DATES_KEPT = "are kept from the data published before"


def merge_parts(parts: list[tuple[Provider, dict]], source: str = PAGE_URL) -> dict:
    """schedule.json from the providers' parts. `source`, `files`, `coverage` and `matching`
    keep their meaning for the first provider's data; `providers` has each part's own.

    `warnings` is how many warnings the part's build gave and `warningTexts` what they said, for
    monitoring (status.py compares them with pipeline/known-warnings.json). A part kept from data
    published before there were texts has the count only. `notPosted`: the waste types whose
    next period the provider hadn't posted when the part was built (not_posted.py)."""
    providers = [
        {
            **provider.to_json(),
            "generatedAt": part["generatedAt"],
            "coverage": part["coverage"],
            "matching": part["matching"],
            "warnings": part.get("warnings", 0),
            **({"warningTexts": part["warningTexts"]} if "warningTexts" in part else {}),
            **({"notPosted": part["notPosted"]} if "notPosted" in part else {}),
        }
        for provider, part in parts
    ]
    areas = sorted((a for _, part in parts for a in part["areas"]), key=_area_order)
    # Each part is in the register's order; a stable sort keeps it for places of the same name.
    locations = sorted(
        (loc for _, part in parts for loc in part["locations"]),
        key=lambda loc: (loc["district"], loc["name"]),
    )
    matching: dict[str, int] = {}
    for _, part in parts:
        for key, value in part["matching"].items():
            matching[key] = matching.get(key, 0) + value
    return {
        "schemaVersion": SCHEMA_VERSION,
        "generatedAt": datetime.now(UTC).isoformat(timespec="seconds"),
        "source": source,
        "addressSource": address_register.ATTRIBUTION,
        "providers": providers,
        "files": [f for _, part in parts for f in part["files"]],
        "coverage": coverage(areas),
        "matching": dict(sorted(matching.items())),
        "areas": areas,
        "locations": locations,
        "warnings": sum(p["warnings"] for p in providers),
    }


@dataclass
class PartResult:
    provider: Provider
    part: dict | None
    warnings: list[str]
    # Why today's build of this part failed; the part is then yesterday's (or missing).
    error: str | None = None


def build_parts(
    sources: tuple[Source, ...],
    registry: Registry,
    today: date,
    keep_days: int,
    load_published: Callable[[], dict] | None,
    before: Callable[[], dict | None] | None = None,
) -> list[PartResult]:
    """Builds each provider's part. One that fails is replaced with its part of the published
    data (`load_published`; None: fail instead). Raises if a part can't be built or replaced
    and dropping it would take published data away from users. `before`: the published data
    for the last dates of a file that is gone (LastDates), also where a failure
    isn't replaced (published_before)."""
    results: list[PartResult] = []
    published: dict | None = None
    for source in sources:
        provider = source.provider
        try:
            files, download_warnings = source.download(today, keep_days)
            part, warnings = build_dataset(files, registry, today, keep_days, source, before)
            warnings = download_warnings + warnings
            part["warnings"] = len(warnings)
            part["warningTexts"] = list(warnings)
            results.append(PartResult(provider, part, warnings))
            continue
        except Exception as error:  # any failure of one source must not stop the others
            if load_published is None:
                raise
            failure.traceback_group(error, f"Traceback: the {provider.name} build")
            reason = f"{type(error).__name__}: {error}"
        if published is None:
            # Without yesterday's data we can't tell whether dropping the part takes data
            # away from users: fail, and the site keeps everything it has.
            published = load_published()
        kept = published_part(published, provider)
        if kept is None and provider.legacy:
            raise ValidationError(f"{provider.name}: {reason}; no published data to keep")
        results.append(PartResult(provider, kept, [], reason))
    return results


def load_published(base_url: str) -> Callable[[], dict]:
    def load() -> dict:
        return json.loads(http.get(f"{base_url}/schedule.json", timeout=60))

    return load


def published_before(base_url: str) -> Callable[[], dict | None]:
    """load_published for LastDates: downloaded once, when it is needed; None for a folder
    that isn't published yet."""

    @cache
    def load() -> dict | None:
        try:
            return load_published(base_url)()
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            raise

    return load


def write_summary(
    dataset: dict,
    results: list[PartResult],
    notes: list[str],
    title: str = "Schedule data",
    file_name: str = "schedule.json",
) -> None:
    lines = [f"## {title}", ""]
    for result in results:
        lines += _part_summary(result)
    if notes:
        lines += ["### Notes", ""] + [f"- {n}" for n in notes] + [""]
    lines.append(
        f"{file_name}: {len(dataset['locations'])} settlements, {len(dataset['areas'])} rows"
    )
    text = "\n".join(lines) + "\n"
    print(text)
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as fh:
            fh.write(text)


def _part_summary(result: PartResult) -> list[str]:
    provider, part = result.provider, result.part
    lines = [f"### {provider.name}", ""]
    if result.error:
        state = f"published data from {part['generatedAt']} kept" if part else "left out"
        lines += [f"**Today's build failed ({state}):** {failure.markdown(result.error)}", ""]
    if part is None:
        return lines
    counts: dict[str, int] = {}
    for area in part["areas"]:
        counts[area["kind"]] = counts.get(area["kind"], 0) + 1
    for kind, count in counts.items():
        span = part["coverage"].get(kind, {})
        lines.append(f"- **{kind}**: {count} areas, {span.get('from')} → {span.get('to')}")
    stats = part["matching"]
    lines += ["", f"#### Locations ({stats.get('locations', 0)} settlements)", ""]
    lines += ["| | single row | by street | ask user | not in schedule |", "|---|---|---|---|---|"]
    for kind in provider.kinds:
        cells = [
            str(stats.get(f"{kind}.{s}", 0)) for s in ("single", "byStreet", "ambiguous", "none")
        ]
        lines.append(f"| {kind} | " + " | ".join(cells) + " |")
    if result.warnings:
        lines += ["", f"#### {len(result.warnings)} warnings", ""]
        lines += [f"- {w}" for w in result.warnings]
    return lines + [""]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--out", type=Path, required=True, help="where to write schedule.json")
    parser.add_argument(
        "--keep-days",
        type=int,
        default=31,
        help="drop pickup dates older than this many days",
    )
    parser.add_argument(
        "--published",
        default=PUBLISHED_URL,
        help="site with yesterday's schedule.json, for the part of a provider whose build fails",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="fail if any provider's build fails instead of keeping its published part",
    )
    args = parser.parse_args(argv)

    registry, registry_note = from_snapshot("Address Register", snapshot.load_registry)
    points, points_note = from_snapshot("Address points", snapshot.load_points)
    loader = None if args.strict else load_published(args.published)
    try:
        before = published_before(args.published)
        results = build_parts(SOURCES, registry, date.today(), args.keep_days, loader, before)
        parts = [(r.provider, r.part) for r in results if r.part]
        dataset = merge_parts(parts)
        served = {loc["id"] for loc in dataset["locations"]}
        addresses = address_points.build_addresses(points, registry, served, dataset["generatedAt"])
        if len(addresses["points"]) < MIN_ADDRESS_POINTS:
            raise ValidationError(f"only {len(addresses['points'])} address points")
    except (ValidationError, OSError, ValueError) as error:
        return failure.report(error)

    for r in results:
        if r.error:
            if r.part:
                kept = f"the data published on {r.part['generatedAt'][:10]} is kept"
            else:
                kept = "there is no published data to keep, so it is left out"
            # An annotation on the workflow run.
            failure.annotate(f"The {r.provider.name} build failed; {kept}. {r.error}")

    notes = [n for n in (registry_note, points_note) if n]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(dataset, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    # Downloaded by the app only when the user asks to find their address by GPS.
    (args.out.parent / "addresses.json").write_text(
        json.dumps(addresses, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    write_summary(dataset, results, notes)
    return 0


def from_snapshot(name, load_snapshot):
    """The committed snapshot of the Address Register's data in pipeline/data, and a note with
    its date and age for the job summary. The register's sites refuse GitHub's runners (every
    try since October 2026 got HTTP 500 or 403 after its retries), so the build doesn't ask
    them; a CronJob in Lithuania refreshes the snapshots weekly (snapshot.py)."""
    data, taken_at = load_snapshot()
    age = snapshot.age_days(taken_at, date.today())
    note = f"{name}: the snapshot from {taken_at} ({age} days old)"
    if age >= snapshot.MAX_AGE_DAYS:  # ScheduleDataRegisterOld fires from the same day
        note += (
            " - the weekly refresh hasn't landed; check the address-register CronJob, or "
            "refresh it by hand: cd pipeline && uv run python -m schedule_pipeline.snapshot "
            "--register"
        )
    print(note, file=sys.stderr)
    return data, note


if __name__ == "__main__":
    raise SystemExit(failure.run(main))
