"""The last pickups of a file that the next one has replaced before it ended: next year's before 31
December, the next quarter's before the end of March (build.LastDates)."""

import ast
import copy
import dataclasses
import json
import urllib.error
from datetime import date
from functools import cache
from pathlib import Path

import pytest
from test_ukmerge import DISTRICT_2027, DISTRICT_H2, REGISTRY, TOWN_2027, TOWN_H2, content

import schedule_pipeline
from schedule_pipeline import (
    anyksciai,
    build,
    http,
    ignalina,
    jonava,
    kretinga,
    moletai,
    raseiniai,
    sirvintos,
    status,
    ukmerge,
    utena,
    zarasai,
)
from schedule_pipeline.build import LAST_DATES_KEPT, LastDates
from schedule_pipeline.model import Area, ParseResult, Provider, SourceFile

TODAY = date(2026, 12, 23)
YEAR_END = "2026-12-31"

# --- real files: Ukmergės r.'s, the town's and the district's, each of both years ---------


@cache
def read(url):
    return ukmerge.parse_file(FILES[url], content(FILES[url]))


FILES = {f.url: f for f in (TOWN_H2, TOWN_2027, DISTRICT_H2, DISTRICT_2027)}
# Each file is read once: the builds change the rows.
SOURCE = dataclasses.replace(ukmerge.SOURCE, parse=lambda f, _: copy.deepcopy(read(f.url)))


def ukmerge_build(files, today, published=None):
    before = published and (lambda: published)
    sources = [(f, b"") for f in files]
    return build.build_dataset(sources, REGISTRY, today, 31, SOURCE, before)


def as_published(part):
    return json.loads(json.dumps(build.merge_parts([(ukmerge.PROVIDER, part)])))


@cache
def with_both_years():
    return ukmerge_build([TOWN_H2, TOWN_2027, DISTRICT_H2, DISTRICT_2027], TODAY)


def left_by_row(part, today=TODAY):
    """The rows' pickups left this year, for those that have any."""
    left = {
        a["id"]: [d for d in a["dates"] if today.isoformat() <= d <= YEAR_END]
        for a in part["areas"]
    }
    return {row: days for row, days in left.items() if days}


def pickups_left(part):
    return sum(map(len, left_by_row(part).values()))


def kept(warnings):
    return [w for w in warnings if w.endswith(LAST_DATES_KEPT)]


def test_the_page_without_this_years_files_gives_the_same_december_as_with_them():
    both, _ = with_both_years()
    assert pickups_left(both) > 0
    alone, _ = ukmerge_build([TOWN_2027, DISTRICT_2027], TODAY)
    assert pickups_left(alone) == 0  # what the app would have without the data published before

    part, warnings = ukmerge_build([TOWN_2027, DISTRICT_2027], TODAY, as_published(both))
    assert part["areas"] == both["areas"]
    assert part["locations"] == both["locations"]
    assert kept(warnings) == [
        "household||district: the schedule from 2027-01-01 has replaced the one before it; the "
        "pickups of its 42 rows until 2026-12-29 are kept from the data published before",
        "household||town: the schedule from 2027-01-01 has replaced the one before it; the pickups "
        "of its 15 rows until 2026-12-23 are kept from the data published before",
    ]
    assert not any("no schedule of the" in w for w in warnings)


def test_the_days_after_keep_them_from_the_day_before():
    both = with_both_years()[0]
    published = as_published(both)
    for day in (date(2026, 12, 24), date(2026, 12, 28)):
        part, warnings = ukmerge_build([TOWN_2027, DISTRICT_2027], day, published)
        assert left_by_row(part, day) == left_by_row(both, day) != {}
        # The town's last pickups were on the 23rd: its next year's routes take over.
        assert [w.split(":")[0] for w in kept(warnings)] == ["household||district"]
        published = as_published(part)
    # From 1 January next year's file is the one in force, whatever was published before.
    new_year = date(2027, 1, 1)
    part, warnings = ukmerge_build([TOWN_2027, DISTRICT_2027], new_year, published)
    alone, _ = ukmerge_build([TOWN_2027, DISTRICT_2027], new_year)
    assert (part["areas"], kept(warnings)) == (alone["areas"], [])


def test_only_the_group_whose_file_is_gone():
    both = with_both_years()[0]
    # The town's file of this year is still there, corrected: its days count, not yesterday's.
    part, warnings = ukmerge_build([TOWN_H2, TOWN_2027, DISTRICT_2027], TODAY, as_published(both))
    assert part["areas"] == both["areas"]
    assert [w.split(":")[0] for w in kept(warnings)] == ["household||district"]


def test_a_folder_keeps_them_from_the_site_even_where_a_failure_raises(
    monkeypatch, tmp_path, on_day
):
    on_day(TODAY)
    # raseiniai.run, without --published: the site's folder of the same name.
    published = json.dumps(as_published(with_both_years()[0])).encode()
    asked = []

    def get(url, timeout):
        asked.append(url)
        return published

    files = [(f, b"") for f in (TOWN_2027, DISTRICT_2027)]
    monkeypatch.setattr(http, "get", get)
    source = dataclasses.replace(SOURCE, download=lambda today, keep_days: (files, []))
    monkeypatch.setattr(ukmerge, "SOURCE", source)
    assert ukmerge.main(["--out", str(tmp_path / "ukmerges-r")]) == 0
    data = json.loads((tmp_path / "ukmerges-r" / "schedule.json").read_text(encoding="utf-8"))
    assert pickups_left(data) == pickups_left(with_both_years()[0])
    assert asked == [f"{build.PUBLISHED_URL}/ukmerges-r/schedule.json"]


# --- the rows that are kept ----------------------------------------------------------------

PROVIDER = Provider("acme", "Acme", "https://acme.lt", frozenset({"Beržų"}))


def area(kind, name, *days, **fields):
    dates = {date.fromisoformat(d) for d in days}
    return Area(kind, name, dates=dates, provider="acme", current=True, **fields)


def published(*areas):
    """The data published with these rows, each of the file group its `files` names."""
    part = {
        "schemaVersion": 1,
        "generatedAt": "2026-12-22T04:20:00+00:00",
        "files": [],
        "coverage": {},
        "matching": {},
        "areas": [a.to_json() for a in areas],
        "locations": [],
    }
    return json.loads(json.dumps(build.merge_parts([(PROVIDER, part)])))


def stood_in(parsed, before, today=TODAY):
    """The rows added to `parsed` for a file that is gone: {name: dates}, and the warnings."""
    read = [id(result) for _, result in parsed]
    dates = LastDates(PROVIDER, today, before)
    warnings = dates.stand_in(parsed)
    added = [a for _, result in parsed if id(result) not in read for a in result.areas]
    return {a.name: sorted(map(str, a.dates)) for a in added}, warnings, dates


def next_year(kind="household", *days, **fields):
    days = days or ("2027-01-04", "2027-01-18")
    file = SourceFile(kind, "https://acme.lt/2027.pdf", "2027.pdf", **fields)
    return file, ParseResult([area(kind, "Beržų k.", *days)])


def test_only_this_years_dates_and_only_of_the_schedules_in_force():
    old = area("household", "Senasis k.", "2026-12-28")
    old.current = False
    before = published(
        area("household", "Beržų k.", "2026-12-07", "2026-12-28", "2027-01-05"),
        area("household", "Pagal sutartį", note="paskambinus"),
        area("packaging", "Beržų k.", "2026-12-29"),
        old,
    )
    rows, warnings, _ = stood_in([next_year()], lambda: before)
    # 5 January was in an older version of next year's file.
    assert rows == {"Beržų k.": ["2026-12-07", "2026-12-28"], "Pagal sutartį": []}
    assert len(warnings) == 1 and "its 2 rows until 2026-12-28" in warnings[0]


def test_a_row_with_next_years_dates_alone_is_joined_as_this_years():
    before = published(
        area("household", "Beržų k.", "2026-12-28"),
        area("glass", "Beržų k.", "2027-01-20", files="household"),
    )
    parsed = [next_year()]
    rows = LastDates(PROVIDER, TODAY, lambda: before)
    rows.stand_in(parsed)
    (_, kept_rows), _ = parsed
    glass, household = kept_rows.areas
    assert (glass.kind, glass.dates) == ("glass", {date(2026, 12, 31)})
    glass.dates |= {date(2027, 1, 20)}  # what the joining does (tratc.combine)
    rows.finish()
    assert glass.dates == {date(2027, 1, 20)}
    assert household.dates == {date(2026, 12, 28)}


@pytest.mark.parametrize(
    "parsed",
    [
        # A file of this year, whatever dates it has: a correction.
        [next_year("household", "2026-01-05", "2026-12-14")],
        # Next year's first pickup was moved in January: no file of last year is missing.
        [next_year("household", "2027-01-11")],
    ],
    ids=["this year's file", "in January"],
)
def test_nothing_is_kept_while_the_years_own_file_is_there(parsed):
    today = TODAY if len(parsed[0][1].areas[0].dates) > 1 else date(2027, 1, 4)
    before = published(area("household", "Beržų k.", "2026-12-28", "2027-01-05"))
    assert stood_in(parsed, lambda: before, today)[:2] == ({}, [])


def test_nothing_is_kept_when_the_year_has_no_pickup_left():
    before = published(area("household", "Beržų k.", "2026-12-21", "2027-01-04"))
    assert stood_in([next_year()], lambda: before)[:2] == ({}, [])


def test_a_schedule_never_published_is_said():
    before = published(area("household", "Beržų k.", "2026-12-28"))
    rows, warnings, _ = stood_in([next_year("packaging")], lambda: before)
    assert rows == {}
    assert warnings == ["packaging: no schedule until 2027-01-01, and none was published before"]
    assert not status.routine(warnings[0])


def test_each_groups_rows_are_told_apart():
    before = published(
        area("packaging", "Betygalos sen.: A k.", "2026-12-28", files="packaging||Betygalos"),
        area("glass", "Betygalos sen.: A k.", "2026-12-29", files="packaging||Betygalos"),
        area("packaging", "Šiluvos sen.: B k.", "2026-12-30", files="packaging||Šiluvos"),
    )
    parsed = [
        next_year("packaging", group="Betygalos"),
        next_year("packaging", "2026-01-04", group="Šiluvos"),
    ]
    rows, _, _ = stood_in(parsed, lambda: before)
    assert set(rows) == {"Betygalos sen.: A k."}
    (file, result), *_ = parsed
    assert (file.kind, file.group) == ("packaging", "Betygalos")
    assert [(a.kind, *map(str, a.dates)) for a in result.areas] == [
        ("glass", "2026-12-29"),
        ("packaging", "2026-12-28"),
    ]


def test_a_waste_type_that_moved_to_another_file():
    # Panevėžio r.: 2026's glass has a file of its own, 2027's is in the packaging file.
    before = published(
        area("glass", "Beržų k.", "2026-12-28", files="glass"),
        area("packaging", "Beržų k.", "2026-12-29", files="packaging"),
    )

    def packaging(*glass):
        file, result = next_year("packaging")
        result.areas.append(area("glass", "Beržų k.", *glass))
        return [(file, result)]

    parsed = packaging("2027-01-20")
    _, warnings, _ = stood_in(parsed, lambda: before)
    kept_files = {
        f.file_group: [(a.kind, *map(str, a.dates)) for a in r.areas] for f, r in parsed[:2]
    }
    assert kept_files == {
        "glass": [("glass", "2026-12-28")],
        "packaging": [("packaging", "2026-12-29")],
    }
    assert len(kept(warnings)) == len(warnings) == 2
    # Its days of this year are in the file it moved to: those count.
    rows, warnings, _ = stood_in(packaging("2026-12-30", "2027-01-20"), lambda: before)
    assert (rows, warnings) == ({}, [])


def test_a_type_of_another_place_doesnt_stand_for_it():
    before = published(area("glass", "Beržų k.", "2026-12-28", files="glass|Biržų r."))
    parsed = [next_year("glass", municipality="Pasvalio r.")]
    rows, warnings, _ = stood_in(parsed, lambda: before)
    assert rows == {}
    assert warnings == [
        "glass|Pasvalio r.: no schedule until 2027-01-01, and none was published before"
    ]


def test_a_file_without_dates_is_no_file_of_next_year():
    # Its rows are rules ("each Monday"): nothing says of which year.
    file, result = next_year()
    for row in result.areas:
        row.dates = set()
    before = published(area("household", "Beržų k.", "2026-12-28"))
    assert stood_in([(file, result)], lambda: before)[:2] == ({}, [])


@pytest.mark.parametrize("module", [sirvintos, ignalina])
def test_the_file_that_stands_in_is_of_this_year(module):
    """Širvintų r.'s and Ignalinos r.'s files are joined by the period each says it has."""
    file = module.ScheduleFile("household", "https://acme.lt/2027.pdf", "2027.pdf")
    file.start, file.end = date(2027, 1, 1), date(2027, 12, 31)
    before = published(area("household", "Beržų k.", "2026-12-28"))
    parsed = [(file, next_year()[1])]
    stood_in(parsed, lambda: before)
    (kept_file, _), (next_file, _) = parsed
    assert (kept_file.start, kept_file.end) == (date(2026, 1, 1), date(2026, 12, 31))
    assert (next_file.start, next_file.end) == (date(2027, 1, 1), date(2027, 12, 31))


# --- within a year -------------------------------------------------------------------------

MARCH = date(2027, 3, 25)
Q4, Q1, Q2 = (
    (date(2026, 10, 1), date(2026, 12, 31)),
    (date(2027, 1, 1), date(2027, 3, 31)),
    (date(2027, 4, 1), date(2027, 6, 30)),
)


def quarter(period, *days, kind="packaging", **fields):
    """A file whose table has the months of `period`."""
    file = SourceFile(kind, "https://acme.lt/q.pdf", "q.pdf", **fields)
    return file, ParseResult([area(kind, "Beržų k.", *days)], period=period)


def first_quarter():
    return published(area("packaging", "Beržų k.", "2027-03-16", "2027-03-30", "2027-04-02"))


def test_the_next_quarter_in_place_of_this_one():
    parsed = [quarter(Q2, "2027-04-13")]
    rows, warnings, _ = stood_in(parsed, first_quarter, MARCH)
    # 2 April was in an older version of the next file.
    assert rows == {"Beržų k.": ["2027-03-16", "2027-03-30"]}
    assert warnings == [
        "packaging: the schedule from 2027-04-01 has replaced the one before it; the pickups of "
        "its 1 rows until 2027-03-30 are kept from the data published before"
    ]
    assert status.new_warnings(warnings, set()) == []


@pytest.mark.parametrize(
    ("files", "today"),
    [
        # Its only pickup left is on the 31st: the 30th was moved, and doesn't come back.
        ([quarter(Q1, "2027-03-31")], MARCH),
        ([quarter(Q1, "2027-03-31"), quarter(Q2, "2027-04-13")], MARCH),
        # Nothing says from when it is: not its first pickup.
        ([quarter(None, "2027-04-13")], MARCH),
        ([quarter(Q2, "2027-04-13")], date(2027, 3, 31)),
        ([quarter(Q2, "2027-04-13")], date(2027, 4, 1)),
    ],
    ids=["corrected", "both", "no period", "no pickup left", "the next one has started"],
)
def test_nothing_is_kept_within_a_year(files, today):
    assert stood_in(copy.deepcopy(files), first_quarter, today)[:2] == ({}, [])


def test_a_file_that_has_ended_says_nothing_about_today():
    # 31 December 2026: nkom.lt had the third quarter's files and the next one's, not the fourth's.
    parsed = [quarter(Q4, "2026-12-29"), quarter(Q2, "2027-04-13")]
    rows, _, _ = stood_in(parsed, first_quarter, MARCH)
    assert rows == {"Beržų k.": ["2027-03-16", "2027-03-30"]}


def test_a_waste_type_that_moves_to_another_file_within_a_year():
    file, result = quarter(Q2, "2027-04-13")
    result.areas.append(area("glass", "Beržų k.", "2027-05-20"))
    before = published(area("glass", "Beržų k.", "2027-03-29", files="glass"))
    rows, warnings, _ = stood_in([(file, result)], lambda: before, MARCH)
    assert rows == {"Beržų k.": ["2027-03-29"]}
    assert [w.split(":")[0] for w in kept(warnings)] == ["glass"]


def test_a_quarter_without_a_file_is_said_until_it_is_nearly_over():
    # January-March's file has ended and the page has July-September's: April-June's is missing.
    fortnightly = "2027-07-06", "2027-07-20", "2027-08-03"
    summer = date(2027, 7, 1), date(2027, 9, 30)
    said = ["packaging: no schedule for today; the next starts on 2027-07-01"]

    def warnings(today, before, *days, kind="packaging"):
        parsed = [quarter(summer, *(days or fortnightly), kind=kind)]
        found = stood_in(parsed, lambda: before, today)
        assert found[0] == {}
        return found[1]

    # The day after, the rows published before are those of the next file: still said.
    following = published(area("packaging", "Beržų k.", *fortnightly))
    for before in (first_quarter(), following):
        assert warnings(date(2027, 4, 5), before) == said
        assert warnings(date(2027, 6, 2), before) == said
        # Time for one pickup, or two: none need be missing.
        assert warnings(date(2027, 6, 3), before) == []
    assert not status.routine(said[0])
    # Collected every two months, or once: nothing says that a pickup is missing.
    assert warnings(date(2027, 4, 5), following, "2027-07-06", "2027-09-07") == []
    assert warnings(date(2027, 4, 5), following, "2027-07-06") == []
    green = published(area("green", "Beržų k.", *fortnightly))
    assert warnings(date(2027, 4, 5), green, kind="green") == []
    # A file for the whole year, or one that says nothing, needs none before it: a service that is
    # new next year, or a season.
    year = date(2027, 1, 1), date(2027, 12, 31)
    new = published(area("food", "Beržų k.", "2027-01-21", "2027-02-04", "2027-02-18"))
    for period in (year, None):
        parsed = [quarter(period, "2027-01-21", "2027-02-04", "2027-02-18", kind="food")]
        assert stood_in(parsed, lambda: new, date(2026, 11, 15))[:2] == ({}, [])
    # Only its own pickups count: those of another file are every two months.
    seldom = quarter(summer, "2027-07-06", "2027-09-07", kind="glass")
    parsed = [seldom, copy.deepcopy(seldom), quarter(summer, *fortnightly)]
    assert stood_in(parsed, lambda: following, date(2027, 4, 5))[1][-1:] == said


def test_a_waste_type_that_moves_while_its_ended_file_is_still_linked():
    file, result = quarter(Q2, "2027-04-13")
    result.areas.append(area("glass", "Beržų k.", "2027-05-20"))
    before = published(area("glass", "Beržų k.", "2027-03-29", files="glass"))
    ended = quarter(Q4, "2026-12-29", kind="glass")
    rows, _, _ = stood_in([ended, (file, result)], lambda: before, MARCH)
    assert rows == {"Beržų k.": ["2027-03-29"]}
    # Not if its own file is for today, or says nothing: what that has counts.
    for period in (Q1, None):
        file, result = quarter(Q2, "2027-04-13")
        result.areas.append(area("glass", "Beržų k.", "2027-05-20"))
        own = quarter(period, kind="glass")
        own[1].areas.clear()
        assert stood_in([own, (file, result)], lambda: before, MARCH)[0] == {}


@pytest.mark.parametrize("later", ["green", "food"])
def test_types_of_one_file_that_go_on_from_different_days(later):
    # They were in one file and are in two now, from April and from May: what is kept ends in March.
    may = date(2027, 5, 1), date(2027, 6, 30)
    kinds = ("green", "food")
    parsed = [
        quarter(may if kind == later else Q2, "2027-05-11", municipality="A", kind=kind)
        for kind in kinds
    ]
    days = "2027-03-29", "2027-04-20"
    before = published(*(area(kind, "Beržų k.", *days, files="packaging|A") for kind in kinds))
    rows, _, _ = stood_in(parsed, lambda: before, MARCH)
    assert rows == {"Beržų k.": ["2027-03-29"]}


def test_a_file_whose_dates_go_on_into_the_next_year():
    # It says no period: it is for both years, so nothing is missing before 2028's.
    parsed = [
        (SourceFile("household", "", "h"), ParseResult([area("household", "Beržų k.", *days)]))
        for days in (("2026-12-30", "2027-02-03"), ("2028-01-05",))
    ]
    before = published(area("household", "Beržų k.", "2027-01-27"))
    assert stood_in(parsed, lambda: before, date(2027, 1, 20))[:2] == ({}, [])


def test_a_season_that_hasnt_started_misses_nothing():
    season = date(2027, 4, 1), date(2027, 11, 30)
    others = published(area("household", "Beržų k.", "2027-03-29"))
    ended = published(area("green", "Beržų k.", "2026-11-17"))
    for before in (others, ended):
        parsed = [quarter(season, "2027-04-06", kind="green")]
        assert stood_in(parsed, lambda before=before: before, date(2027, 2, 10))[:2] == ({}, [])
    # A file for the whole year is no season's, and any other waste is collected all year.
    year = date(2027, 1, 1), date(2027, 12, 31)
    assert stood_in([quarter(year, "2027-04-06", kind="green")], lambda: others, TODAY)[1] == [
        "green: no schedule until 2027-01-01, and none was published before"
    ]
    parsed = [quarter(Q2, "2027-04-13", kind="glass")]
    assert stood_in(parsed, lambda: others, MARCH)[1] == [
        "glass: no schedule until 2027-04-01, and none was published before"
    ]


def half_year(year, months):
    return kretinga.ScheduleFile("household", "", "", year=year, months=months)


@pytest.mark.parametrize(
    ("files", "today", "year", "months", "period"),
    [
        ([half_year(2027, (7, 12))], "2027-06-22", 2027, (1, 6), ("2027-01-01", "2027-06-30")),
        ([half_year(2027, (1, 6))], "2026-12-22", 2026, None, ("2026-01-01", "2026-12-31")),
        # The first half year has just ended: the file for the second is the one that is gone.
        (
            [half_year(2027, (1, 6)), half_year(2028, (1, 6))],
            "2027-07-20",
            2027,
            (7, 12),
            ("2027-07-01", "2027-12-31"),
        ),
        # Such a file has the months of one year: this one's, whatever is left of the next.
        ([half_year(2027, (4, 9))], "2026-12-22", 2026, None, ("2026-01-01", "2026-12-31")),
    ],
)
def test_the_period_of_the_file_that_stands_in(files, today, year, months, period):
    before = published(area("household", "Beržų k.", "2026-12-28", "2027-06-29", "2027-12-28"))
    parsed = [(f, ParseResult([area("household", "Beržų k.", f"{f.start}")])) for f in files]
    stood_in(parsed, lambda: before, date.fromisoformat(today))
    [file] = [f for f, _ in parsed if all(f is not other for other in files)]
    assert (file.year, file.months) == (year, months)
    assert (str(file.start), str(file.end)) == period
    assert file.end < files[-1].start


def test_a_period_across_the_new_year():
    # Ignalinos r.: May to October is linked in December in place of November to April.
    file = ignalina.ScheduleFile("household", "", "")
    file.start, file.end = date(2027, 5, 1), date(2027, 10, 31)
    before = published(area("household", "Beržų k.", "2026-12-28", "2027-01-11", "2027-04-26"))
    parsed = [(file, ParseResult([area("household", "Beržų k.", "2027-05-10")]))]
    rows, _, _ = stood_in(parsed, lambda: before)
    assert rows == {"Beržų k.": ["2026-12-28", "2027-01-11", "2027-04-26"]}
    assert (parsed[0][0].start, parsed[0][0].end) == (date(2026, 1, 1), date(2027, 4, 30))


def test_the_periods_the_links_name():
    assert half_year(2027, (7, 12)).period == (date(2027, 7, 1), date(2027, 12, 31))
    assert half_year(2027, None).period == (date(2027, 1, 1), date(2027, 12, 31))
    for module in (ignalina, sirvintos):
        file = module.ScheduleFile("household", "", "")
        file.start, file.end = Q2
        assert file.period == Q2
    scan = zarasai.ScheduleFile("household", "", "", since=Q2[0])
    assert scan.period == (Q2[0], date.max)
    assert dataclasses.replace(scan, until=Q2[1]).period == Q2
    assert zarasai.ScheduleFile("household", "", "").period is None
    assert SourceFile("household", "", "").period is None


# --- the readers ------------------------------------------------------------------------------

ELDERSHIP_FILES = [
    (anyksciai, [("household", group) for group in anyksciai.KINDS]),
    (jonava, [("household", group) for group in jonava.SECTIONS]),
    (moletai, [("household", group) for group in moletai.ELDERSHIPS | {moletai.TOWN}]),
    (
        raseiniai,
        [(kind, group) for group in raseiniai.ELDERSHIPS for kind in ("household", "packaging")]
        + [("green", "")],
    ),
    (utena, [("household", group) for group in utena.GROUPS.values()]),
]


@pytest.mark.parametrize(("module", "files"), ELDERSHIP_FILES)
def test_a_reader_says_a_schedule_is_missing_only_without_a_newer_one(module, files):
    def warnings(year):
        page = [
            module.ScheduleFile(
                kind, f"https://acme.lt/{kind}{n}", f"{n}.pdf", group=group, year=year
            )
            for n, (kind, group) in enumerate(files)
        ]
        found = module.select_files(page, TODAY)[1]
        return [w for w in found if "schedule" in w and "for 2026 on the page" in w]

    assert len(warnings(2025)) == len(files)  # last year's files alone: this year's is missing
    assert warnings(2026) == []
    assert warnings(2027) == []  # this year's pickups are kept (build.LastDates)


def test_a_published_row_says_whose_it_is():
    row = area("glass", "Beržų k.", "2026-12-28", files="packaging", from_document=True)
    data = row.to_json()
    assert (data["files"], data["fromDocument"]) == ("packaging", True)
    (again,) = build.published_rows(published(row), PROVIDER, lambda r: True)
    assert (again.files, again.from_document, again.id) == ("packaging", True, row.id)
    # Nothing more for a row of its own kind's file: most rows.
    assert "files" not in area("glass", "Beržų k.", "2026-12-28", files="glass").to_json()
    assert SourceFile("glass", "", "", "Prienų r.").file_group == "glass|Prienų r."


# --- the data published before ---------------------------------------------------------------


def answer(monkeypatch, error=None):
    asked = []

    def get(url, timeout):
        asked.append(url)
        if error:
            raise error
        return b"{}"

    monkeypatch.setattr(http, "get", get)
    return asked


def test_a_new_folder_has_nothing_published_before(monkeypatch):
    asked = answer(monkeypatch, urllib.error.HTTPError("u", 404, "Not Found", {}, None))
    before = build.published_before("https://site.lt/nauja-r")
    assert before() is None and before() is None
    assert asked == ["https://site.lt/nauja-r/schedule.json"]
    assert stood_in([next_year()], before)[:2] == ({}, [])


def test_data_that_cant_be_downloaded_fails_the_build(monkeypatch):
    # Publishing without it could take the last pickups away.
    answer(monkeypatch, urllib.error.HTTPError("u", 503, "Unavailable", {}, None))
    with pytest.raises(urllib.error.HTTPError):
        stood_in([next_year()], build.published_before("https://site.lt/x"))


def test_every_build_has_the_data_published_before():
    # A build that calls build_parts without it would lose the dates silently.
    calls = 0
    for path in Path(schedule_pipeline.__file__).parent.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            if getattr(node.func, "attr", getattr(node.func, "id", "")) == "build_parts":
                calls += 1
                assert len(node.args) == 6, f"{path.name}:{node.lineno}"
                assert "before" in ast.unparse(node.args[5]), f"{path.name}:{node.lineno}"
    assert calls >= 12


# --- the warning -----------------------------------------------------------------------------


def test_nobody_has_to_act_on_the_warning():
    before = published(area("household", "Beržų k.", "2026-12-28"))
    _, (warning,), _ = stood_in([next_year()], lambda: before)
    assert status.routine(warning)
    assert status.new_warnings([warning], set()) == []
    assert status.known_from({"acme": [warning, "a.pdf: odd"]}, {}) == {"acme": ["a.pdf: odd"]}
    assert not status.routine("a.pdf: odd")
