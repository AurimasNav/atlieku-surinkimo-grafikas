"""The days when a company's next schedule is on its page and the one before it still runs.

Nemėžio komunalininkas posts a quarter's file a few days early, with many of the rows worded a
little differently: "Juodšilių k. (Durpių g. 7, 10)" became "Juodšiliai (Durpių g. 7, 10)". Both
quarters are in force then (build.current_rows), so a place would have two rows, and the app would
ask the user which one is theirs, although only one of them goes on.

So the new row takes the last pickups of the old one, and the old one goes, wherever the new row's
places all had those pickups. An old row stays until its schedule ends for a place the new file
doesn't name, and for one whose last pickups the new row can't take: its other places don't have
them.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from .locations import build_locations
from .model import Area, ParseResult, Provider, SourceFile
from .registry import Registry

_Slot = tuple[str, str, str | None]  # settlement, street ("" for all of it), housing type


def _slots(rows: list[Area], registry: Registry, provider: Provider) -> dict[_Slot, set[str]]:
    """The rows of each place the app asks for, private houses and apartment buildings apart."""
    group = {row.id: row.group for row in rows}
    slots: dict[_Slot, set[str]] = defaultdict(set)
    for location in build_locations(registry, rows, provider)[0]:
        for schedule in location.get("schedule", {}).values():
            whole = [schedule["area"]] if "area" in schedule else schedule.get("candidates", [])
            for street, ids in {"": whole, **schedule.get("streets", {})}.items():
                for id in ids:
                    slots[location["id"], street, group[id]].add(id)
    return slots


def hand_over(
    parsed: list[tuple[SourceFile, ParseResult]],
    registry: Registry,
    provider: Provider,
    today: date,
) -> set[str]:
    """Joins the files in place, each waste type on its own. Returns the ids of the old rows that
    stay: they are in force until their schedule ends, whatever the rest of it."""
    stay: set[str] = set()
    for kind in provider.kinds:
        spans = []
        for _, result in parsed:
            rows = [area for area in result.areas if area.kind == kind]
            if dates := [d for area in rows for d in area.dates]:
                spans.append((min(dates), max(dates), result, rows))
        if len(spans) < 2:
            continue
        start, _, newest, new = max(spans, key=lambda span: span[0])
        old = [
            row
            for _, end, result, rows in spans
            if result is not newest and end >= today
            for row in rows
        ]
        if start <= today or not old:
            continue
        was, will_be = _slots(old, registry, provider), _slots(new, registry, provider)
        dates_of: dict[str, set[date]] = defaultdict(set)
        for row in old:
            dates_of[row.id] |= {d for d in row.dates if d < start}
        shared: dict[str, set[date]] = {}
        for slot, ids in will_be.items():
            # A street with a row of its own now had the row of the whole place before.
            place, _, group = slot
            for before in was.get(slot) or was.get((place, "", group), ()):
                for id in ids:
                    dates = dates_of[before]
                    shared[id] = shared[id] & dates if id in shared else set(dates)
        for row in new:
            row.dates |= shared.get(row.id, set())
        needed = {
            id
            for slot, ids in was.items()
            for id in ids
            if slot not in will_be
            or any(
                d >= today and any(d not in shared.get(after, ()) for after in will_be[slot])
                for d in dates_of[id]
            )
        }
        stay |= needed
        for _, _, result, _ in spans:
            if result is not newest:
                result.areas = [a for a in result.areas if a.kind != kind or a.id in needed]
    return stay
