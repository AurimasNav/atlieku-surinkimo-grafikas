from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

Kind = Literal["household", "packaging", "glass", "food", "green"]

# Bump only for breaking changes: installed apps refuse data newer than they understand.
# Additive fields (like `locations`) keep the version.
SCHEMA_VERSION = 1


def clean_text(value: object) -> str:
    """Collapses whitespace (including newlines and non-breaking spaces) to single spaces."""
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def interval_days(dates: Iterable[date]) -> int | None:
    """The days between a schedule's last pickups: the shorter of its last two intervals. One
    pickup moved for a holiday doesn't make the next one look later than it is, and a route that
    goes from twice a month in summer to monthly in winter counts the winter's interval once it
    has two of them (the third last would still be summer's). None: fewer than two dates."""
    last = sorted(set(dates))[-3:]
    gaps = [(b - a).days for a, b in zip(last, last[1:], strict=False)]
    return min(gaps) if gaps else None


@dataclass(frozen=True)
class ListedPlace:
    """What a row has of a settlement, by the register's codes (address_list.py)."""

    settlement: int
    # Street keys (locations.street_key).
    streets: frozenset[str] = frozenset()
    # Also for the streets that no row names: all of the settlement, or a choice there.
    whole: bool = True
    # The names of its streets that the register doesn't have, by their keys.
    labels: dict[str, str] = field(default_factory=dict, compare=False)


@dataclass
class Area:
    """One row of a schedule: a group of addresses that share the same pickup dates."""

    kind: Kind
    name: str
    district: str | None = None
    group: str | None = None
    weekday: str | None = None
    # Free-text rule from the source when it can't be turned into exact dates.
    note: str | None = None
    dates: set[date] = field(default_factory=set)
    # Part of the newest published schedule for its kind, even if its dates have passed (glass
    # is collected once a quarter, so most rows are between pickups most of the time).
    current: bool = False
    # Provider.id of a company added after the first one (Nemenčinė, None), whose rows were
    # published before providers existed: their ids must not change.
    provider: str | None = None
    # The days between its last pickups (interval_days), set before old dates are dropped
    # (build.drop_old_dates): the published dates go back a month, too little for a row
    # collected once a month or a quarter. With its last date, when its next pickup is due
    # (status.next_due). None: fewer than two dates.
    interval_days: int | None = None
    # Read from a Word document whose routes name their places in words (Panevėžio r.'s mixed
    # waste, pratc_word: "Paliūniškio, Klimbalės ... gyvenviečių"), which its provider's reader
    # reads otherwise than a spreadsheet's rows (pratc.DocumentRoutes). Published, as the row
    # is read again from yesterday's data when its file is gone (build.LastDates), and
    # no part of its id.
    from_document: bool = field(default=False, compare=False, repr=False)
    # The files it comes from, as file_group names them (build.build_dataset sets it), so the
    # build knows whose rows to keep when this year's file is gone (build.LastDates).
    # No part of the row's id. Published when it isn't the kind alone.
    files: str | None = field(default=None, compare=False, repr=False)
    # A row that knows its places (address_list.py), so they aren't read from its name; empty for
    # a settlement the register doesn't have. Only that it does is published: the places are read
    # back from the published ones (build.published_rows). `from_addresses`: joined from a list of
    # addresses; published, so that yesterday's rows of a list aren't taken for the schedule
    # before it. Neither is a part of the id.
    listed: list[ListedPlace] | None = field(default=None, compare=False, repr=False)
    from_addresses: bool = field(default=False, compare=False, repr=False)

    @property
    def id(self) -> str:
        # Stable across runs as long as the source text doesn't change, so the app can
        # keep the user's selection when a new period is published.
        key = "|".join([self.kind, self.group or "", self.district or "", self.name.casefold()])
        if self.provider:
            key += f"|{self.provider}"
        return f"{self.kind[0]}-{hashlib.sha1(key.encode()).hexdigest()[:10]}"

    def to_json(self) -> dict:
        data: dict = {"id": self.id, "kind": self.kind, "name": self.name}
        for key in ("district", "group", "weekday", "note"):
            if getattr(self, key):
                data[key] = getattr(self, key)
        data["dates"] = [d.isoformat() for d in sorted(self.dates)]
        if self.interval_days and self.dates:
            data["intervalDays"] = self.interval_days
        if self.current:
            data["current"] = True
        if self.provider:
            data["provider"] = self.provider
        if self.files and self.files != self.kind:
            data["files"] = self.files
        if self.from_document:
            data["fromDocument"] = True
        if self.listed is not None:
            data["listed"] = True
        if self.from_addresses:
            data["fromAddresses"] = True
        return data


@dataclass(frozen=True)
class Provider:
    """A waste company and the elderships (seniūnijos, register names) it serves."""

    id: str
    name: str
    url: str  # the page with its official schedules
    elderships: frozenset[str]
    # Rows list many settlements, comma-separated (locations.PlaceList).
    place_lists: bool = False
    # Rows are routes of the whole municipality: settlements, and streets of this town
    # (locations.RouteList).
    route_town: str | None = None
    # Rows are one settlement each, then which of its streets (locations.SettlementRows).
    settlement_rows: bool = False
    # Rows are routes in sections: the settlements of an eldership after its name ("Šimkaičių
    # sen.:"), or streets of this town (locations.SectionRoutes).
    section_town: str | None = None
    # Places the rows name in a way the register can't tell apart, as the rows write them and
    # as the register's genitive with its type: ("Naukaimio k. (Vytėnų)", "Naukaimio II k.").
    aliases: tuple[tuple[str, str], ...] = ()
    # Reads the rows itself (sratc.Blocks, aratc.Routes): a class called with (index, provider,
    # variants) whose instances have clauses(area), unknown and prepare(areas), like
    # locations.SectionRoutes.
    reader: Callable[..., Any] | None = None
    kinds: tuple[Kind, ...] = ("household", "packaging", "glass")
    # Kinds whose routes name every street they serve, of the provider whose routes of other
    # kinds may leave served streets out (locations.MixedRoutes): a street no route of such a
    # kind names has none of it, not any route of its settlement.
    listed_kinds: tuple[Kind, ...] = ()
    # The first provider, published before there were several: its rows, places and files carry
    # no `provider` field, and its row ids stay as they were.
    legacy: bool = False
    # The municipality of all its places, as the app shows it next to them: "Šilalės r.",
    # "Rietavo sav.".
    municipality: str = ""
    # Or, for one with places in several (sratc, aratc), each one's name and elderships: then
    # the places say themselves which they are in (municipality_of).
    municipalities: tuple[tuple[str, frozenset[str]], ...] = ()

    def municipality_of(self, eldership: str) -> str | None:
        """The one of `municipalities` with a place's eldership. None where no one or more than
        one has it: a place says nothing rather than another municipality's name."""
        names = [name for name, elderships in self.municipalities if eldership in elderships]
        return names[0] if len(names) == 1 else None

    def to_json(self) -> dict:
        data = {"id": self.id, "name": self.name, "url": self.url}
        if self.municipality:
            data["municipality"] = self.municipality
        return data


@dataclass
class SourceFile:
    kind: Kind
    url: str
    file_name: str
    # The municipality the file is for, where one source has files for several (sratc): each
    # one's files run out on their own (build.current_rows).
    municipality: str = ""
    # A group of its places with files of their own (aratc: Druskininkai's farmsteads), which
    # also run out on their own.
    group: str = ""
    # Whether the page that links it was read from the site in this run and nothing else on it
    # may be a later period's schedule (not_posted.py).
    swept: bool = False

    @property
    def period(self) -> tuple[date, date] | None:
        """The first and the last day of the period the file's link or name gives. None: a year at
        most (build.LastDates), or its table says (ParseResult.period)."""
        return None

    @property
    def file_group(self) -> str:
        """The files that follow one another with this one, a period each: "household",
        "packaging||Betygalos". The published rows name theirs (Area.files)."""
        return "|".join((self.kind, self.municipality, self.group)).rstrip("|")


@dataclass
class ParseResult:
    areas: list[Area]
    warnings: list[str] = field(default_factory=list)
    # The first and the last day of the months the file's table has, where its reader says them
    # (SourceFile.period). Never from its dates: the first ones of a corrected file, or of a
    # season, say nothing about when it applies from.
    period: tuple[date, date] | None = None
