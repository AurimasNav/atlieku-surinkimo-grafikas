"""Telšių RATC: the pages of Mažeikių r., Telšių r., Plungės r. and Rietavo sav., the yearly
spreadsheets, the routes and the joined years."""

import dataclasses
import io
import json
import re
from collections import defaultdict, namedtuple
from datetime import date
from urllib.parse import unquote

import openpyxl
import pytest
from test_parsers import FIXTURES, fixture

from schedule_pipeline import raseiniai, status, tratc
from schedule_pipeline.build import PartResult, ValidationError, build_dataset, merge_parts
from schedule_pipeline.locations import Clause, Index, MixedRoutes, RouteList, SectionRoutes
from schedule_pipeline.model import Area, ParseResult, SourceFile
from schedule_pipeline.registry import Registry

REGISTRY = Registry.load(FIXTURES / "tratc" / "registry-mazeikiu-r-2026-11-17.json")
TODAY = date(2026, 11, 17)
HOUSEHOLD_2026 = "Mazeikiai_-misriu-grafikas-_2026-1.xlsx"
HOUSEHOLD_2027 = "2027-MKA-grafikas-MAZEIKIAI.xlsx"
FOOD_2026 = "Mazeikiai-biologiskai-skaidzios-ir-maisto-atl.-grafikas-2026.xlsx"
FOOD_2027 = "2027-bioskaidzios-atliekos-MAZEIKIAI.xlsx"
PACKAGING_2026 = "Mazeikiai_pakuociu-grafikas-_2026.xlsx"


def test_one_annotation_preserves_each_failed_municipality_and_reason(capsys):
    results = [
        PartResult(m.provider, {"generatedAt": "2026-12-22T04:30:00Z"}, [])
        for m in tratc.MUNICIPALITIES
    ]
    tratc.annotate_failures(results)
    assert not capsys.readouterr().out

    results[0].error = "connection timed out"
    results[1].error = results[2].error = "tratc.lt not asked again"
    results[2].part = None
    tratc.annotate_failures(results)
    output = capsys.readouterr().out
    assert output.count("::warning::") == 1
    assert "Mažeikių r. (kept 2026-12-22): connection timed out" in output
    assert "Telšių r. (kept 2026-12-22)" in output
    assert "Plungės r. (omitted, no published data)" in output
    assert output.count("tratc.lt not asked again") == 1
    assert "Rietavo sav." not in output


def page_files():
    return tratc.find_files(fixture("tratc/page.html").decode("utf-8"))


def sources(today=TODAY):
    files, _ = tratc.select_files(page_files(), today)
    return [(f, fixture(f"tratc/{f.file_name}")) for f in files]


@pytest.fixture(scope="module")
def part():
    data, warnings = build_dataset(sources(), REGISTRY, TODAY, 31, tratc.SOURCE)
    return data, warnings


def place(data, name, district=None):
    return next(
        loc
        for loc in data["locations"]
        if loc["name"] == name and district in (None, loc["district"])
    )


def row(data, area_id):
    return next(a for a in data["areas"] if a["id"] == area_id)


# --- the page ----------------------------------------------------------------


def test_finds_the_spreadsheets_on_the_page():
    files = page_files()
    assert {(f.kind, f.file_name) for f in files} == {
        ("household", HOUSEHOLD_2026),
        ("household", HOUSEHOLD_2027),
        ("food", FOOD_2026),
        ("food", FOOD_2027),
        ("packaging", PACKAGING_2026),
    }
    assert all(f.url.startswith("https://tratc.lt/wp-content/uploads/") for f in files)


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        (HOUSEHOLD_2026, "household"),
        (HOUSEHOLD_2027, "household"),
        ("2027-MKA-Plunge-exel.xlsx", "household"),
        ("2028_MKA_grafikas_MAZEIKIAI.xlsx", "household"),
        (FOOD_2026, "food"),
        (FOOD_2027, "food"),
        (PACKAGING_2026, "packaging"),
        ("2027-Pakuociu-stiklo-Plunge-exel.xlsx", "packaging"),
        # Bulky waste is collected by registration.
        ("2027-Stambiagabariciu-grafikas-MAZEIKIAI.xlsx", None),
        ("DGA-surinkimo-grafikas-2026-m.-Plunges-raj.-sav.xlsx", None),
        # Apartment buildings alone: their shared containers, no list of places.
        ("2027-m.-daugiabuciai-bioskaidzios-grafikas-Plunge.xlsx", None),
        ("2027-m.-indiv-bioskaidzios-grafikas-PLUNGE.xlsx", "food"),
        ("2028-indiv-ir-daugiabuciu-maisto-grafikas.xlsx", "food"),
        ("mazeikiai.png", None),
    ],
)
def test_classifies_by_file_name(name, kind):
    assert tratc.classify(name) == kind


def test_unknown_spreadsheets_are_reported(monkeypatch):
    html = fixture("tratc/page.html").decode("utf-8")
    html += '<a href="/wp-content/uploads/2027/10/2028-komunaliniu-atlieku-grafikas.xlsx">x</a>'
    unknown = []
    assert len(tratc.find_files(html, unknown=unknown)) == 5
    # Bulky waste is known and left out on purpose.
    assert unknown == ["2028-komunaliniu-atlieku-grafikas.xlsx"]

    monkeypatch.setattr(
        tratc.http, "get", lambda url, timeout=0: html.encode() if url == tratc.PAGE_URL else b""
    )
    # Its name says nothing and its content isn't a schedule.
    _, warnings = tratc.download(tratc.MAZEIKIAI, TODAY, 31)
    assert warnings == [
        "2028-komunaliniu-atlieku-grafikas.xlsx: a spreadsheet of no kind we know; not read"
    ]


def test_year_from_the_file_name():
    assert tratc.file_year(HOUSEHOLD_2026) == 2026
    assert tratc.file_year(HOUSEHOLD_2027) == 2027
    assert tratc.file_year("grafikas.xlsx") is None
    assert tratc.file_year("grafikas-2026-2027.xlsx") is None


def test_reads_this_year_and_later():
    files, warnings = tratc.select_files(page_files(), TODAY)
    assert len(files) == 5 and warnings == []

    # In January last year's files are done; packaging for the new year isn't published yet, so
    # the newest one is still read, with a warning.
    files, warnings = tratc.select_files(page_files(), date(2027, 1, 5))
    assert {f.file_name for f in files} == {HOUSEHOLD_2027, FOOD_2027, PACKAGING_2026}
    assert warnings == ["no packaging schedule for 2027 on the page"]


def test_a_corrected_file_replaces_the_original():
    base = "https://tratc.lt/wp-content/uploads"
    old = SourceFile("household", f"{base}/2025/10/misriu-2026.xlsx", "misriu-2026.xlsx")
    new = SourceFile("household", f"{base}/2026/04/misriu-2026-1.xlsx", "misriu-2026-1.xlsx")
    for linked in ([old, new], [new, old]):
        files, warnings = tratc.select_files(linked, TODAY)
        assert files == [new]
        assert warnings == [
            "misriu-2026.xlsx: not read, misriu-2026-1.xlsx is a newer household schedule for 2026"
        ]


# --- the spreadsheets ----------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [(28, [28]), (28.0, [28]), ("5; 19", [5, 19]), ("3;31", [3, 31]), ("3; 17;31", [3, 17, 31])]
    + [(None, []), ("  ", [])]
    # Two days typed with a dot: a number, or as its cell shows it (pratc._as_shown).
    + [(14.28, [14, 28]), ("6.20", [6, 20]), ("14.28", [14, 28])],
)
def test_parse_days(value, expected):
    assert tratc.parse_days(value) == expected


@pytest.mark.parametrize(
    "value", ["antradienis", "32", 2.5, "5-19", date(2027, 1, 5), "6.2", "20.10", "6.200"]
)
def test_parse_days_rejects_anything_else(value):
    with pytest.raises(ValueError):
        tratc.parse_days(value)


def test_household_file():
    file = SourceFile("household", "https://x/h.xlsx", HOUSEHOLD_2027)
    result = tratc.parse_file(file, fixture(f"tratc/{HOUSEHOLD_2027}"))
    assert len(result.areas) == 21 and result.warnings == []
    town = next(a for a in result.areas if a.name == "Viekšniai")
    assert len(town.dates) == 26
    assert {date(2027, 1, 4), date(2027, 1, 18), date(2027, 12, 20)} <= town.dates
    # The notes and signatures under the table aren't routes.
    assert not any("SUDERINTA" in a.name or "PASTABOS" in a.name for a in result.areas)


def test_packaging_file_has_two_rows_per_route():
    file = SourceFile("packaging", "https://x/p.xlsx", PACKAGING_2026)
    result = tratc.parse_file(file, fixture(f"tratc/{PACKAGING_2026}"))
    packaging = [a for a in result.areas if a.kind == "packaging"]
    glass = [a for a in result.areas if a.kind == "glass"]
    assert len(packaging) == len(glass) == 17
    town = next(a for a in packaging if a.name == "Viekšniai")
    assert town.weekday == "Antradienis"
    assert {date(2026, 1, 27), date(2026, 12, 1), date(2026, 12, 29)} <= town.dates
    assert len(town.dates) == 13
    # The glass row has no route text of its own: it is the route of the row above.
    town_glass = next(a for a in glass if a.name == "Viekšniai")
    assert town_glass.weekday == "Ketvirtadienis"
    assert town_glass.dates == {
        date(2026, 3, 19),
        date(2026, 6, 11),
        date(2026, 9, 3),
        date(2026, 11, 26),
    }
    # Shared containers of apartment buildings have weekday rules, not dates.
    assert len(result.warnings) == 1 and "shared containers" in result.warnings[0]


def workbook(rows, hidden=()):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "2027"
    for cells in rows:
        sheet.append(cells)
    for letter in hidden:
        sheet.column_dimensions[letter].hidden = True
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


MONTHS = ["Sausis", "Vasaris", "Kovas", "Balandis", "Gegužė", "Birželis", "Liepa"]
MONTHS += ["Rugpjūtis", "Rugsėjis", "Spalis", "Lapkritis", "Gruodis"]
TEST_FILE = SourceFile("household", "https://x/h.xlsx", "h-2027.xlsx")


def test_hidden_columns_are_not_read():
    # Seen in this publisher's files: stale numbers left in columns hidden from the reader.
    content = workbook(
        [["Nr.", "Maršrutas", *MONTHS], [1, "Viekšniai", 31, 31, "9; 23", *[None] * 9]],
        hidden=("C", "D"),
    )
    result = tratc.parse_file(TEST_FILE, content)
    assert result.areas[0].dates == {date(2027, 3, 9), date(2027, 3, 23)}


def test_hidden_rows_are_not_read():
    book = openpyxl.Workbook()
    sheet = book.active
    for cells in (["Nr.", "Maršrutas", *MONTHS], [1, "Viekšniai", 5], [2, "Seda", 6]):
        sheet.append(cells)
    sheet.title = "2027"
    sheet.row_dimensions[3].hidden = True
    buffer = io.BytesIO()
    book.save(buffer)
    result = tratc.parse_file(TEST_FILE, buffer.getvalue())
    assert [a.name for a in result.areas] == ["Viekšniai"]


def test_year_in_the_sheet_must_be_the_year_of_the_file():
    # A date above the table ("SUDERINTA 2026-09-15") must not turn 2027 into 2026.
    content = workbook(
        [["SUDERINTA 2026-09-15"], ["Nr.", "Maršrutas", *MONTHS], [1, "Viekšniai", 5]]
    )
    with pytest.raises(ValueError, match="the file name says 2027"):
        tratc.parse_file(TEST_FILE, content)


def test_unreadable_cell_fails_loudly():
    content = workbook([["Nr.", "Maršrutas", *MONTHS], [1, "Viekšniai", "kas savaitę"]])
    with pytest.raises(ValueError, match="row 2: unrecognised day list"):
        tratc.parse_file(TEST_FILE, content)


def test_file_without_a_table_fails():
    with pytest.raises(ValueError, match="no schedule table"):
        tratc.parse_file(TEST_FILE, workbook([["Grafikas"]]))


# --- routes --------------------------------------------------------------------


def test_counts(part):
    data, _ = part
    kinds = [a["kind"] for a in data["areas"]]
    assert {k: kinds.count(k) for k in set(kinds)} == {
        "household": 21,
        "packaging": 17,
        "glass": 17,
        "food": 4,
    }
    stats = data["matching"]
    assert stats["locations"] == 190 and stats["unmatchedRows"] == 0
    assert stats["household.single"] >= 130 and stats["packaging.single"] >= 150
    # Food waste is collected in Mažeikiai town only.
    assert stats["food.byStreet"] == 1 and stats["food.none"] == 189
    assert all(loc["provider"] == "mazeikiai" for loc in data["locations"])


def test_town_is_split_by_street(part):
    data, _ = part
    town = place(data, "Mažeikiai")
    streets = {label: key for key, label in town["streets"]}
    household = town["schedule"]["household"]["streets"]
    first = row(data, household[streets["Žemaitės g."]][0])
    assert first["name"].startswith("Žagarėlės g. miesto sen.")
    assert {"2026-11-10", "2026-11-24"} <= set(first["dates"])
    # A street written with a typo ("Zastaičių g."), and one with a full first name in the
    # register ("K. Kavecko g." is "Konrado Kavecko g.").
    assert household[streets["Zastaučių g."]]
    assert household[streets["Konrado Kavecko g."]]
    # Another route on another street.
    other = row(data, household[streets["Vilniaus g."]][0])
    assert other["id"] != first["id"]
    # A street no route names (apartment buildings with shared containers) has no pickups,
    # instead of a choice between all the routes of the town.
    assert household[streets["Draugystės g."]] == []
    assert town["schedule"]["food"]["streets"][streets["Rasos 3-ioji g."]] == []
    # All four kinds of waste for a street of private houses.
    kinds = tratc.MAZEIKIAI.min_areas
    assert all(town["schedule"][k]["streets"][streets["Žemaitės g."]] for k in kinds)


def test_garden_communities_are_choices_of_the_town(part):
    data, _ = part
    town = place(data, "Mažeikiai")
    streets = {label: key for key, label in town["streets"]}
    household = town["schedule"]["household"]["streets"]
    garden = household[streets["SB „Rasa“"]]
    assert "SB Rasa" in row(data, garden[0])["name"]
    # Its numbered streets lead to the same row; the ordinary street of a similar name
    # ("Ašvos g." next to SB „Ašva“) keeps its own.
    assert household[streets["Rasos 3-ioji g."]] == garden
    assert household[streets["Ašvos Sodo 2-oji g."]] == household[streets["SB „Ašva“"]]
    assert household[streets["Ašvos g."]] != household[streets["SB „Ašva“"]]


def test_villages_get_the_row_of_their_route(part):
    data, _ = part
    village = place(data, "Laižuva")
    assert "streets" not in village
    household = row(data, village["schedule"]["household"]["area"])
    assert household["name"].startswith("Lendriškiai, Laižuva")
    assert row(data, village["schedule"]["packaging"]["area"])["weekday"] == "Antradienis"
    assert "food" not in village["schedule"]
    # "Tučiai I ir II" are two villages.
    one, two = place(data, "Tučiai I"), place(data, "Tučiai II")
    assert one["schedule"]["household"] == two["schedule"]["household"]
    # A typo: "Padvarnikai" is Padvarninkai.
    assert "household" in place(data, "Padvarninkai")["schedule"]


def test_villages_of_the_same_name(part):
    data, _ = part
    # Packaging names the eldership: "Lėlaičiai (Tirkšlių sen.)", "Lėlaičiai (Šerkšnėnų sen.)".
    north = place(data, "Lėlaičiai", "Tirkšlių")["schedule"]
    south = place(data, "Lėlaičiai", "Šerkšnėnų")["schedule"]
    assert row(data, north["packaging"]["area"])["name"].startswith("Gauryliai")
    assert row(data, south["packaging"]["area"])["name"].startswith("Rubikai")
    # Mixed waste only says "Užlieknė, Lėlaičiai, Žibikai, ...": the one where its neighbours
    # in the row are.
    assert row(data, north["household"]["area"])["name"].startswith("Užlieknė")
    assert "household" not in south


def test_names_that_match_nothing_are_reported(part):
    _, warnings = part
    unknown = [w for w in warnings if w.startswith("not a settlement or a street")]
    assert any("Lūšė" in w for w in unknown)
    assert len(unknown) <= 6


# --- this year and the next ------------------------------------------------------


def test_next_year_continues_the_same_routes(part):
    data, warnings = part
    # 2027 renumbers the routes and writes some differently (SB „Obuoliukas“ / SB Obuoliukas):
    # still one row per route, with the dates of both years.
    assert data["coverage"]["household"]["to"] == "2027-12-31"
    assert data["coverage"]["food"]["to"] > "2027-12-01"
    assert data["coverage"]["packaging"]["to"] == "2026-12-31"  # 2027 isn't published yet
    village = row(data, place(data, "Urvikiai")["schedule"]["household"]["area"])
    assert {"2026-11-26", "2026-12-24", "2027-01-21", "2027-12-23"} <= set(village["dates"])
    assert not any("covers other places" in w for w in warnings)
    assert all(a["current"] for a in data["areas"])


def routes(*rows):
    return ParseResult(
        [Area("household", name, dates={day}, provider="mazeikiai") for name, day in rows]
    )


NO_MINIMUM = dataclasses.replace(tratc.MAZEIKIAI, min_areas={})


def test_two_routes_never_continue_one():
    this_year = routes(("Viekšniai", date(2026, 12, 7)), ("Seda", date(2026, 12, 8)))
    # A route split in two with wording that reads as the same places.
    next_year = routes(("Viekšniai", date(2027, 1, 4)), ("Viekšniai (dalis)", date(2027, 1, 11)))
    file = SourceFile("household", "https://x/h.xlsx", "h.xlsx")
    parsed = [(file, this_year), (file, next_year)]
    warnings = tratc.combine(parsed, REGISTRY, date(2026, 12, 1), NO_MINIMUM)
    assert this_year.areas[0].dates == {date(2026, 12, 7)}
    assert sum("doesn't match one 2026 route" in w for w in warnings) == 2
    # Routes of this year that end with it are named too.
    assert sum("has no dates for 2027" in w for w in warnings) == 2


TODAY_2026 = date(2026, 12, 1)


def test_two_routes_of_the_same_places_continue_by_their_texts():
    def combined(*next_year):
        this_year = routes(
            ("Viekšniai", date(2026, 12, 7)), ("Viekšniai (dalis)", date(2026, 12, 8))
        )
        file = SourceFile("household", "https://x/h.xlsx", "h.xlsx")
        parsed = [(file, this_year), (file, routes(*next_year))]
        warnings = tratc.combine(parsed, REGISTRY, date(2026, 12, 1), NO_MINIMUM)
        return [max(a.dates) for a in this_year.areas], len(warnings)

    first, second = date(2027, 1, 4), date(2027, 1, 11)
    both = combined(("Viekšniai (dalis)", second), ("Viekšniai", first))
    assert both == ([first, second], 0)
    # One of them reworded or gone: nothing tells which places each has now.
    december = [date(2026, 12, 7), date(2026, 12, 8)]
    assert combined(("Viekšniai", first), ("Viekšnių m.", second)) == (december, 4)
    assert combined(("Viekšniai", first)) == (december, 3)
    # One of the texts twice (in two files), in either year: neither does it.
    parts = ("Viekšniai", first), ("Viekšniai (dalis)", second)
    assert combined(*parts, ("Viekšniai", second)) == (december, 5)

    def twice(*texts):
        this_year = routes(*((text, date(2026, 12, 7 + i)) for i, text in enumerate(texts)))
        file = SourceFile("household", "https://x/h.xlsx", "h.xlsx")
        next_year = routes(*((text, date(2027, 1, 4 + i)) for i, text in enumerate(texts)))
        tratc.combine([(file, this_year), (file, next_year)], REGISTRY, TODAY_2026, NO_MINIMUM)
        return {d.year for a in this_year.areas for d in a.dates}

    assert twice("Viekšniai", "Viekšniai") == {2026}
    # Nor places we don't recognise.
    assert twice("Nežinomi", "Nesami") == {2026}


def test_next_year_is_checked_when_it_appears():
    this_year = routes(("Viekšniai", date(2026, 12, 7)))
    next_year = routes(("Viekšniai", date(2027, 1, 4)))
    file = SourceFile("household", "https://x/h.xlsx", "h.xlsx")
    with pytest.raises(ValueError, match="only 1 household routes in the 2027 file"):
        tratc.combine([(file, this_year), (file, next_year)], REGISTRY, date(2026, 12, 1))


def test_a_changed_route_waits_for_its_year():
    this_year = ParseResult(
        [
            Area("household", "Viekšniai", dates={date(2026, 12, 7)}, provider="mazeikiai"),
            Area("household", "Seda, Užežerė", dates={date(2026, 12, 8)}, provider="mazeikiai"),
        ]
    )
    next_year = ParseResult(
        [
            Area("household", "Viekšniai.", dates={date(2027, 1, 4)}, provider="mazeikiai"),
            Area("household", "Seda", dates={date(2027, 1, 5)}, provider="mazeikiai"),
        ]
    )
    file = SourceFile("household", "https://x/h.xlsx", "h.xlsx")
    parsed = [(file, this_year), (file, next_year)]
    warnings = tratc.combine(parsed, REGISTRY, date(2026, 12, 1), NO_MINIMUM)
    assert this_year.areas[0].dates == {date(2026, 12, 7), date(2027, 1, 4)}
    assert this_year.areas[1].dates == {date(2026, 12, 8)}
    assert next_year.areas == []
    assert len(warnings) == 2 and "the 2027 route 'Seda'" in warnings[0]
    assert "the 2026 route 'Seda, Užežerė' has no dates for 2027" in warnings[1]


# --- next year's route with all the places of this year's, and more ---------------------

DECEMBER, JANUARY = date(2026, 12, 6), date(2027, 1, 1)


def joined(this_year, next_year, today=DECEMBER):
    file = SourceFile("household", "https://x/h.xlsx", "h.xlsx")
    return tratc.combine([(file, this_year), (file, next_year)], REGISTRY, today, NO_MINIMUM)


def test_a_route_that_only_gained_places_continues():
    # 2027's route has Viekšniai and Užežerė: Viekšniai gets its 2027 dates in December, so a
    # pickup on 1 January shows and has its reminder on 31 December.
    this_year = routes(("Viekšniai", date(2026, 12, 7)), ("Seda", date(2026, 12, 8)))
    next_year = routes(("Viekšniai, Užežerė", JANUARY), ("Seda", date(2027, 1, 5)))
    assert joined(this_year, next_year) == []
    assert this_year.areas[0].dates == {date(2026, 12, 7), JANUARY}
    assert this_year.areas[1].dates == {date(2026, 12, 8), date(2027, 1, 5)}
    assert next_year.areas == []
    # From 1 January it is the route in force, as before.
    this_year = routes(("Viekšniai", date(2026, 12, 7)), ("Seda", date(2026, 12, 8)))
    next_year = routes(("Viekšniai, Užežerė", JANUARY), ("Seda", date(2027, 1, 5)))
    assert joined(this_year, next_year, date(2027, 1, 5)) == []
    assert [a.name for a in next_year.areas] == ["Viekšniai, Užežerė", "Seda"]


def test_two_routes_merged_into_one_both_continue():
    this_year = routes(
        ("Viekšniai", date(2026, 12, 7)),
        ("Užežerė", date(2026, 12, 9)),
        ("Seda", date(2026, 12, 8)),
    )
    next_year = routes(("Viekšniai, Užežerė, Laižuva", JANUARY), ("Seda", date(2027, 1, 5)))
    assert joined(this_year, next_year) == []
    assert [max(a.dates) for a in this_year.areas] == [JANUARY, JANUARY, date(2027, 1, 5)]


def test_a_route_that_lost_a_place_waits_and_the_one_that_got_it_continues():
    this_year = routes(("Viekšniai, Užežerė", date(2026, 12, 7)), ("Seda", date(2026, 12, 8)))
    next_year = routes(("Viekšniai, Laižuva", JANUARY), ("Seda, Užežerė", date(2027, 1, 5)))
    assert joined(this_year, next_year) == [
        "household: the 2027 route 'Viekšniai, Laižuva' doesn't match one 2026 route; its dates "
        "are left out until 2027",
        "household: the 2026 route 'Viekšniai, Užežerė' has no dates for 2027",
    ]
    assert this_year.areas[0].dates == {date(2026, 12, 7)}
    # Seda's route has all of Seda in 2027 too, alone.
    assert this_year.areas[1].dates == {date(2026, 12, 8), date(2027, 1, 5)}


def test_a_place_another_changed_route_takes_waits():
    # From 1 January Seda is on the Laižuva route too, which changed: Seda's houses could be
    # on either, so the Viekšniai route waits. Laižuva's route has all of Laižuva, alone.
    this_year = routes(("Viekšniai, Seda", date(2026, 12, 7)), ("Laižuva", date(2026, 12, 8)))
    next_year = routes(("Viekšniai, Seda, Užežerė", JANUARY), ("Seda, Laižuva", date(2027, 1, 5)))
    assert len(joined(this_year, next_year)) == 2
    assert this_year.areas[0].dates == {date(2026, 12, 7)}
    assert this_year.areas[1].dates == {date(2026, 12, 8), date(2027, 1, 5)}


def test_a_place_shared_the_same_way_both_years_continues():
    # Seda is on the Laižuva route in both years (Igliaukos k. and the Gudeliai route's
    # "Igliaukos k. (tik Simno g. 2)" in Marijampolės sav.): those choosing the Viekšniai
    # route for it have it next year too.
    this_year = routes(("Viekšniai, Seda", date(2026, 12, 7)), ("Seda, Laižuva", date(2026, 12, 8)))
    next_year = routes(("Viekšniai, Seda, Užežerė", JANUARY), ("Seda, Laižuva", date(2027, 1, 5)))
    assert joined(this_year, next_year) == []
    assert this_year.areas[0].dates == {date(2026, 12, 7), JANUARY}


def test_a_place_shared_the_same_way_with_a_route_that_changed_continues():
    # The other route that has Seda gained Židikai but has Seda as before (Zarasų r.'s
    # "Kiviškių k. Suvieko kel. 21, 22" on a route that gained Knipiškės): both go on.
    this_year = routes(("Viekšniai, Seda", date(2026, 12, 7)), ("Seda, Laižuva", date(2026, 12, 8)))
    next_year = routes(
        ("Viekšniai, Seda, Užežerė", JANUARY), ("Seda, Laižuva, Židikai", date(2027, 1, 5))
    )
    assert joined(this_year, next_year) == []
    assert [max(a.dates) for a in this_year.areas] == [JANUARY, date(2027, 1, 5)]


def test_a_route_two_routes_of_next_year_have_waits():
    # Viekšniai is on three routes this year and on two next year, each the same route as this
    # year's: which one goes on from the one that has only Viekšniai can't be told.
    this_year = routes(
        ("Viekšniai", date(2026, 12, 7)),
        ("Viekšniai, Seda", date(2026, 12, 8)),
        ("Viekšniai, Laižuva", date(2026, 12, 9)),
    )
    next_year = routes(("Viekšniai, Seda", JANUARY), ("Viekšniai, Laižuva", date(2027, 1, 5)))
    assert joined(this_year, next_year) == [
        "household: the 2026 route 'Viekšniai' has no dates for 2027"
    ]
    assert this_year.areas[0].dates == {date(2026, 12, 7)}


def test_routes_of_this_year_read_as_the_same_places_wait():
    # One per river bank, both read as all of Viekšniai (Anykščiai's two town routes).
    this_year = routes(("Viekšniai", date(2026, 12, 7)), ("Viekšniai (dalis)", date(2026, 12, 8)))
    next_year = routes(("Viekšniai, Užežerė", JANUARY))
    assert len(joined(this_year, next_year)) == 3
    assert [len(a.dates) for a in this_year.areas] == [1, 1]


def test_a_settlement_a_route_alone_names_some_streets_of_waits_for_another_naming_it():
    # Only the Viekšniai route names Viekšniai this year, by one street: the app gives it all of
    # Viekšniai, without asking for the street. Next year another route names another street of
    # it, which goes to that route from 1 January.
    this_year = routes(("Viekšniai (Ventos g.)", date(2026, 12, 7)), ("Seda", date(2026, 12, 8)))
    next_year = routes(
        ("Viekšniai (Ventos g.), Užežerė", JANUARY),
        ("Viekšniai (Akmenės g.), Seda", date(2027, 1, 5)),
    )
    assert joined(this_year, next_year) == [
        "household: the 2027 route 'Viekšniai (Ventos g.), Užežerė' doesn't match one 2026 "
        "route; its dates are left out until 2027",
        "household: the 2026 route 'Viekšniai (Ventos g.)' has no dates for 2027",
    ]
    # Seda's route has all of Seda next year too, alone.
    assert [len(a.dates) for a in this_year.areas] == [1, 2]
    # Alone next year too: it goes on.
    this_year = routes(("Viekšniai (Ventos g.)", date(2026, 12, 7)), ("Seda", date(2026, 12, 8)))
    next_year = routes(("Viekšniai (Ventos g.), Užežerė", JANUARY), ("Seda", date(2027, 1, 5)))
    assert joined(this_year, next_year) == []
    assert this_year.areas[0].dates == {date(2026, 12, 7), JANUARY}


def test_a_place_another_elderships_file_takes_waits():
    # raseiniai.combine joins each eldership's files on their own; next year's file of another
    # eldership names a street of Viekšniai, which goes to that route from 1 January.
    def files(group):
        return SourceFile("household", f"https://x/{group}.xlsx", f"{group}.xlsx", group=group)

    def join(other_next_year):
        this_year = routes(("Viekšniai", date(2026, 12, 7)))
        next_year = routes(("Viekšniai, Užežerė", JANUARY))
        parsed = [
            (files("a"), this_year),
            (files("a"), next_year),
            (files("b"), routes(("Seda", date(2026, 12, 8)))),
            (files("b"), routes(other_next_year)),
        ]
        warnings = raseiniai.combine(parsed, REGISTRY, DECEMBER, NO_MINIMUM)
        return this_year.areas[0].dates, warnings

    dates, warnings = join(("Seda, Viekšniai (Ventos g.)", date(2027, 1, 5)))
    assert dates == {date(2026, 12, 7)}
    assert "household: the 2026 route 'Viekšniai' has no dates for 2027" in warnings
    dates, warnings = join(("Seda, Laižuva", date(2027, 1, 5)))
    assert dates == {date(2026, 12, 7), JANUARY}
    assert not [w for w in warnings if "Viekšniai" in w]


def test_an_unrecognised_route_never_continues():
    # Places we don't recognise: nothing tells which route of next year has them.
    this_year = routes(("Nežinomas kaimas", date(2026, 12, 7)))
    next_year = routes(("Viekšniai", JANUARY))
    assert len(joined(this_year, next_year)) == 2
    assert this_year.areas[0].dates == {date(2026, 12, 7)}


class Clauses:
    """A reader that reads each route as written in `read`: {name: {code: [Clause]}}."""

    def __init__(self, read):
        self.read = read

    def clauses(self, area):
        found = self.read[area.name]
        return [(Settlement(code), c) for code, clauses in found.items() for c in clauses], False


Settlement = namedtuple("Settlement", "code")


def area(name, day):
    return Area("household", name, dates={day}, provider="mazeikiai")


def test_how_routes_read_decides_what_continues():
    def gained(read, this_year, next_year):
        reader = Clauses(read)
        old = [area(name, date(2026, 12, 7)) for name in this_year]
        new = [area(name, JANUARY) for name in next_year]
        return [(a.name, b.name) for a, b in tratc.gained_places(reader, old, old[:1], new)]

    def clause(streets=None, **kwargs):
        return Clause("x", None if streets is None else set(streets), **kwargs)

    # All of X this year, all of it but s1 next year: s1 isn't on it.
    read = {"A": {1: [clause()]}, "A'": {1: [clause(excluded=frozenset({"s1"}))], 2: [clause()]}}
    assert gained(read, ["A"], ["A'"]) == []
    read["A'"] = {1: [clause()], 2: [clause()]}
    assert gained(read, ["A"], ["A'"]) == [("A", "A'")]
    # Streets of X we don't recognise: read the same next year only.
    read = {"A": {1: [clause(set())]}, "A'": {1: [clause({"s5"})], 2: [clause()]}}
    assert gained(read, ["A"], ["A'"]) == []
    read["A'"] = {1: [clause(set())], 2: [clause()]}
    assert gained(read, ["A"], ["A'"]) == [("A", "A'")]
    # s1 of X: all of X next year, but another route has all of it but s1, so s1 has no route
    # from 1 January.
    read = {
        "A": {1: [clause({"s1"})]},
        "B": {1: [clause(excluded=frozenset({"s1"}))]},
        "A'": {1: [clause()], 2: [clause()]},
    }
    assert gained(read, ["A", "B"], ["A'", "B"]) == []
    assert gained(read, ["A", "B"], ["A'"]) == [("A", "A'")]


def reading(streets=None, *, extra=False, excluded=(), bound=False, fallback=False):
    streets = None if streets is None else frozenset(streets)
    return tratc._Reading(streets, extra, frozenset(excluded), bound, False, fallback)


def readings(*found):
    return frozenset(found)


def test_what_next_years_route_has_of_a_settlement():
    covers, whole = tratc._covers, readings(reading())
    # All of it, leaving out no street this year's has.
    assert covers(whole, whole, alone=False)
    assert covers(readings(reading(excluded={"s1"})), whole, alone=False)
    assert not covers(whole, readings(reading(excluded={"s1"})), alone=False)
    # Its streets: named, or all of the settlement where no other route names a part of it.
    street = readings(reading({"s1"}))
    assert covers(street, readings(reading({"s1", "s2"})), alone=False)
    assert covers(street, whole, alone=True)
    assert not covers(street, whole, alone=False)
    assert not covers(street, readings(reading(excluded={"s1"})), alone=True)
    assert not covers(street, readings(reading({"s1"}, extra=True)), alone=True)
    # Some houses of a street: each house this year's names, or all of the street.
    houses = readings(reading({"s1"}, extra=True))
    numbers = {"s1": frozenset({"64", "7a..65 odd"})}
    assert covers(houses, houses, alone=False, houses=(numbers, numbers))
    more = {"s1": frozenset({"64", "7a..65 odd", "66"})}
    assert covers(houses, houses, alone=False, houses=(numbers, more))
    assert not covers(houses, houses, alone=False, houses=(numbers, {"s1": frozenset({"64"})}))
    assert not covers(houses, houses, alone=False, houses=(numbers, {"s2": numbers["s1"]}))
    assert covers(houses, readings(reading({"s1", "s2"})), alone=False, houses=(numbers, {}))
    assert covers(houses, whole, alone=True, houses=(numbers, {}))
    assert not covers(houses, whole, alone=False, houses=(numbers, {}))
    # Numbers the reader doesn't keep, or of streets we don't recognise: never.
    assert not covers(houses, houses, alone=True)
    assert not covers(houses, houses, alone=True, houses=({}, numbers))
    unknown = readings(reading(set(), extra=True))
    assert not covers(unknown, unknown, alone=True, houses=(numbers, numbers))
    # The rest of the settlement as without them: a stretch the same, a street named.
    stretch_houses = readings(reading({"s2"}, bound=True), reading({"s1"}, extra=True))
    assert covers(stretch_houses, stretch_houses, alone=False, houses=(numbers, numbers))
    gained = readings(*stretch_houses, reading({"s3"}, extra=True))
    assert not covers(stretch_houses, gained, alone=False, houses=(numbers, numbers))
    streets_houses = readings(reading({"s2"}), reading({"s1"}, extra=True))
    assert not covers(streets_houses, houses, alone=False, houses=(numbers, numbers))
    assert covers(streets_houses, readings(reading({"s2", "s4"}), *houses), False, (numbers, more))
    # A stretch of a street (its ends), the eldership's villages: read the same only.
    stretch = readings(reading({"s1"}), reading({"s2", "s3"}, bound=True))
    assert covers(stretch, stretch, alone=False)
    assert not covers(stretch, readings(reading({"s1"}), reading({"s2"}, bound=True)), alone=True)
    villages = readings(reading(fallback=True))
    assert covers(villages, villages, alone=False)
    assert not covers(villages, whole, alone=True)
    assert not covers(whole, villages, alone=True)


def test_what_another_route_can_take():
    takes = tratc._takes
    # A street named beats all of the settlement; the end of a stretch goes to its route only
    # if nothing else names it; some houses of the street are one more choice for it.
    street = readings(reading({"s1"}))
    assert not takes(street, readings(reading()))
    assert not takes(street, readings(reading({"s2"})))
    assert not takes(street, readings(reading({"s1"}, bound=True)))
    assert takes(street, readings(reading({"s1"})))
    assert takes(street, readings(reading({"s1"}, extra=True)))
    # All of a settlement but s9: any other part of it, but s9 or the end of a stretch.
    village = readings(reading(excluded={"s9"}))
    assert takes(village, readings(reading()))
    assert takes(village, readings(reading({"s1"})))
    assert takes(village, readings(reading(set(), extra=True)))
    assert not takes(village, readings(reading({"s9"})))
    assert not takes(village, readings(reading({"s1"}, bound=True)))
    # Anything, of a settlement read other than plainly.
    assert takes(readings(reading(fallback=True)), readings(reading({"s9"}, bound=True)))


def test_a_reader_of_sections_keeps_the_numbers_of_some_houses():
    # Plungės r.'s mixed waste routes (MixedRoutes' SectionRoutes), for gained_places; the
    # Telšių r. lists of places (RouteList) keep none ("Užgirių g. 21" reads as the street).
    registry = Registry.load(FIXTURES / "tratc" / "registry-plunges-r-2026-11-21.json")
    index, provider, variants = Index(registry), tratc.PLUNGE.provider, defaultdict(dict)
    sections = SectionRoutes(index, provider, variants)
    reader = MixedRoutes(RouteList(index, provider, variants), sections)
    text = "Plungės miesto sen.: Plungė, Ryto g. 15, 16; Aušros g. 20, 22"
    area = Area("household", text, district="Plungės r.", provider="plunge")
    _, houses = tratc._readings(reader, area)
    numbers = sorted(sorted(v) for town in houses.values() for v in town.values())
    assert numbers == [["15", "16"], ["20", "22"]]
    assert not sections.numbering
    text = "Ryškėnų seniūnija: Galkančiai, Užgirių g. 21, Telšiai"
    list_area = Area("household", text, provider="telsiai")
    telsiai = Registry.load(FIXTURES / "tratc" / "registry-telsiu-r-2026-11-21.json")
    routes = RouteList(Index(telsiai), tratc.TELSIAI.provider, defaultdict(dict))
    read, houses = tratc._readings(routes, list_area)
    assert read and not houses


PACKAGING_2027 = "2027-pakuotes-stiklas-grafikas-MAZEIKAI.xlsx"


def test_a_garden_written_sb_continues_its_route():
    # Mažeikių r. 2027 packaging and glass, linked after the page of 17 Nov: route 4 writes
    # "Sb „Šaltinėlis“" (2026: "SB „Šaltinėlis“"), "SB Ąžuolas" without quotes and
    # "Hipodromo g.,Troškučių g." without a space. The same places: its 2027 dates join the
    # 2026 route, of packaging and of glass.
    url = f"https://tratc.lt/wp-content/uploads/2026/11/{PACKAGING_2027}"
    files = [
        *sources(),
        (SourceFile("packaging", url, PACKAGING_2027), fixture(f"tratc/{PACKAGING_2027}")),
    ]
    data, warnings = build_dataset(files, REGISTRY, TODAY, 31, tratc.SOURCE)
    assert not [w for w in warnings if w.startswith(("packaging:", "glass:"))]
    town = place(data, "Mažeikiai")
    streets = {label: key for key, label in town["streets"]}
    for kind in ("packaging", "glass"):
        rows = data["areas"]
        assert sum(a["kind"] == kind for a in rows) == 17
        # Every route of 2026 continues into 2027.
        assert all(a["dates"][-1] > "2027" for a in rows if a["kind"] == kind)
        (garden,) = town["schedule"][kind]["streets"][streets["SB „Šaltinėlis“"]]
        route = row(data, garden)
        assert route["name"].startswith("Kalnėnų g., Kaštonų g.")
        assert route["dates"][0] < "2027" < route["dates"][-1]
        assert town["schedule"][kind]["streets"][streets["Kalnėnų g."]] == [garden]
        assert row(data, place(data, "Troškučiai")["schedule"][kind]["area"]) == route


def test_january_without_the_new_packaging_file():
    today = date(2027, 1, 5)
    data, _ = build_dataset(sources(today), REGISTRY, today, 31, tratc.SOURCE)
    # The places stay linked to last year's rows, which keep their last dates.
    village = place(data, "Laižuva")["schedule"]
    assert row(data, village["packaging"]["area"])["dates"] == ["2026-12-15"]
    assert row(data, village["household"]["area"])["dates"][0] == "2027-01-11"


def test_missing_kind_fails():
    household = [s for s in sources() if s[0].kind != "packaging"]
    with pytest.raises(ValidationError, match="no packaging schedule file"):
        build_dataset(household, REGISTRY, TODAY, 31, tratc.SOURCE)


# --- the published file ------------------------------------------------------------


def test_published_file_and_its_metrics(part, tmp_path):
    data, warnings = part
    data = {**data, "warnings": len(warnings)}
    dataset = merge_parts([(tratc.PROVIDER, data)], tratc.PAGE_URL)
    assert dataset["source"] == tratc.PAGE_URL
    assert [p["id"] for p in dataset["providers"]] == ["mazeikiai"]
    assert all(a["provider"] == "mazeikiai" for a in dataset["areas"])

    (tmp_path / "mazeikiu-r").mkdir()
    (tmp_path / "mazeikiu-r" / "schedule.json").write_text(json.dumps(dataset), encoding="utf-8")
    assert status.main(["--site", str(tmp_path)]) == 0
    text = (tmp_path / "metrics.txt").read_text(encoding="utf-8")
    assert 'siuksliaveze_data_areas{source="mazeikiai",kind="food"} 4' in text
    # Settlements with a schedule, not all 190 of the municipality.
    assert 'siuksliaveze_data_places{source="mazeikiai"} 157' in text
    # 2027-12-31: the last mixed waste pickup published.
    last = 'siuksliaveze_data_last_date_timestamp_seconds{source="mazeikiai",kind="household"}'
    assert f"{last} 1830211200" in text


# --- Telšių r., Plungės r. and Rietavo sav. ----------------------------------------------

DAY = date(2026, 11, 21)  # when the pages and files of the other municipalities were saved
REGISTRIES = {
    "telsiai": "registry-telsiu-r-2026-11-21.json",
    "plunge": "registry-plunges-r-2026-11-21.json",
    "rietavas": "registry-rietavo-sav-2026-11-21.json",
}
OTHERS = {m.provider.id: m for m in tratc.MUNICIPALITIES if m.provider.id in REGISTRIES}


def serve(url, timeout=0):
    """The saved pages and files of the other municipalities, as tratc.http.get."""
    for municipality in OTHERS.values():
        if url == municipality.provider.url:
            return fixture(f"tratc/page-{municipality.provider.id}.html")
    return fixture(f"tratc/{unquote(url.rsplit('/', 1)[-1])}")


@pytest.fixture(scope="module")
def parts():
    """Each municipality's part, built as the daily job does from its page. Telšių r. also has
    the food waste file its page links since December 2026 (TELSIAI_FOOD): without one, its
    build fails, as Mažeikių r.'s and Plungės r.'s do."""
    built = {}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tratc.http, "get", serve)
        for key, municipality in OTHERS.items():
            files, warnings = tratc.download(municipality, DAY, 31)
            if key == "telsiai":
                files = [*files, telsiai_food()]
            registry = Registry.load(FIXTURES / "tratc" / REGISTRIES[key])
            data, more = build_dataset(files, registry, DAY, 31, tratc.source(municipality))
            built[key] = (files, data, warnings + more)
    return built


TELSIAI_FOOD = "Telsiu_maisto_atlieku_grafikas_2027_Tinklapiui.xlsx"
# Streets of Telšiai and Plungė with food waste routes, and without (the registers of the
# fixtures).
TELSIAI_NAMED, TELSIAI_NONE = 177, 86
PLUNGE_NAMED, PLUNGE_NONE = 131, 28


def telsiai_food() -> tuple[SourceFile, bytes]:
    url = f"https://tratc.lt/wp-content/uploads/2026/12/{TELSIAI_FOOD}"
    return SourceFile("food", url, TELSIAI_FOOD), fixture(f"tratc/{TELSIAI_FOOD}")


def schedule_of(data, name, kind="household", district=None):
    return place(data, name, district)["schedule"][kind]


def street_rows(data, town, kind, label):
    """The rows of a street; None if it's left to the app."""
    location = place(data, town)
    key = next(key for key, text in location["streets"] if text == label)
    return location["schedule"][kind]["streets"].get(key)


def test_a_name_that_says_nothing_is_read_by_its_title():
    for name in ("Kopija-Plunge-2026-grafikas-003-3.xlsx", "Kopija-Rietavas-2026-grafikas.xlsx"):
        assert tratc.classify(name) is None
        assert tratc.classify_content(fixture(f"tratc/{name}")) == "packaging"
    assert tratc.classify_content(fixture("tratc/Rietavo-MKA-2026-Grafikas-2.xlsx")) == "household"
    assert tratc.classify_content(b"<html>Not found</html>") is None


def test_the_schedules_of_each_municipality(parts):
    names = {key: {(f.kind, f.file_name) for f, _ in files} for key, (files, *_) in parts.items()}
    assert names["telsiai"] == {
        ("household", "2026-misriu_KP_SP_viesinimui-07.xlsx"),
        ("food", TELSIAI_FOOD),
    }
    # This year's and next year's files; bulky waste ("DGA", "stambiagabarites") isn't read.
    assert names["plunge"] == {
        ("household", "MKA-atlieku-surinkimo-grafikas-Plunges-raj.sav_.-2026-03-12-men.xlsx"),
        ("household", "2027-MKA-Plunge-exel.xlsx"),
        ("packaging", "Kopija-Plunge-2026-grafikas-003-3.xlsx"),
        ("packaging", "2027-Pakuociu-stiklo-Plunge-exel.xlsx"),
        ("food", "Kopija-2026-m.-maisto-atliekos-Plunge.xlsx"),
    }
    # The 2027 mixed waste file of Rietavo sav. isn't out yet.
    assert names["rietavas"] == {
        ("household", "Rietavo-MKA-2026-Grafikas-2.xlsx"),
        ("packaging", "Kopija-Rietavas-2026-grafikas.xlsx"),
        ("packaging", "2027-pakuociu-stiklo-grafikas-RIETAVAS.xlsx"),
    }


@pytest.mark.parametrize(("value", "expected"), [(14.28, [14, 28]), (1.15, [1, 15])])
def test_two_days_typed_with_a_dot(value, expected):
    # Rietavo sav.: "14.28" in December, which the spreadsheet stores as a number.
    assert tratc.parse_days(value) == expected


@pytest.mark.parametrize("value", [5.1, 28.14, 14.285])
def test_numbers_that_are_no_two_days(value):
    with pytest.raises(ValueError):
        tratc.parse_days(value)


def parse(name, kind, key):
    return tratc.parse_file(
        SourceFile(kind, f"https://x/{name}", name), fixture(f"tratc/{name}"), OTHERS[key].provider
    )


def test_one_file_with_three_kinds_of_waste():
    # Telšių r.: a row per kind ("mišrios", "KP", "SP") under each route.
    result = parse("2026-misriu_KP_SP_viesinimui-07.xlsx", "household", "telsiai")
    kinds = [a.kind for a in result.areas]
    assert {k: kinds.count(k) for k in set(kinds)} == {
        "household": 20,
        "packaging": 20,
        "glass": 20,
    }
    assert result.warnings == []
    # The routes of shared containers are in hidden rows.
    assert not any(a.name.startswith("Didieji") for a in result.areas)
    route = [a for a in result.areas if a.name.startswith("Tryškių seniūnijos: Bėdakiai")]
    household = next(a for a in route if a.kind == "household")
    assert len(household.dates) == 26
    assert min(household.dates) == date(2026, 1, 6) and max(household.dates) == date(2026, 12, 22)
    glass = next(a for a in route if a.kind == "glass")
    assert glass.dates == {
        date(2026, 1, 19),
        date(2026, 4, 20),
        date(2026, 7, 13),
        date(2026, 10, 26),
    }


def test_routes_of_shared_containers_and_businesses_are_not_read():
    result = parse("2027-MKA-Plunge-exel.xlsx", "household", "plunge")
    assert len(result.areas) == 13
    assert not any(re.search(r"juridin|daugiabu", a.name) for a in result.areas)
    assert result.warnings == [
        "2027-MKA-Plunge-exel.xlsx [MKA] row 33: shared containers; not read"
    ]
    assert all(a.kind == "household" and a.weekday for a in result.areas)


PLUNGE_FOOD_2027 = "2027-m.-indiv-bioskaidzios-grafikas-PLUNGE.xlsx"
APARTMENTS_FOOD_2027 = "2027-m.-daugiabuciai-bioskaidzios-grafikas-Plunge.xlsx"


def test_notes_under_the_table_are_not_routes():
    # Plungės r. 2027 food waste: two notes in the route column under the table (in 2026 they
    # were above it).
    result = parse(PLUNGE_FOOD_2027, "food", "plunge")
    assert len(result.areas) == 5 and result.warnings == []
    assert {min(a.dates) for a in result.areas} == {date(2027, 1, 14), date(2027, 1, 15)}
    # Only those notes: another route without dates is still reported.
    content = workbook(
        [
            ["Nr.", "Maršrutas", *MONTHS],
            [1, "Viekšniai", 5],
            [None, "Prašome konteinerius išstumti iki 8 val. ryto. Jei dėl techninių kliūčių"],
            [None, "Raudonai pažymėti - perkeltas iš kito maršruto."],
            [2, "Seda"],
        ]
    )
    result = tratc.parse_file(TEST_FILE, content)
    assert [a.name for a in result.areas] == ["Viekšniai"]
    assert result.warnings == ["h-2027.xlsx [2027] row 5: no dates for 'Seda'"]


def test_food_waste_of_apartment_buildings_is_left_out(monkeypatch):
    # Plungės r. 2027: food waste in two files uploaded the same month, the one for apartment
    # buildings linked last. It isn't a correction of the other: one column for the town's
    # apartment buildings, the months in rows, no list of places.
    plunge = OTHERS["plunge"]
    links = "".join(
        f'<a href="https://tratc.lt/wp-content/uploads/2026/11/{name}">xlsx</a>'
        for name in (PLUNGE_FOOD_2027, APARTMENTS_FOOD_2027)
    )
    page = fixture("tratc/page-plunge.html") + links.encode()
    asked = []

    def get(url, timeout=0):
        asked.append(url)
        return page if url == plunge.provider.url else serve(url)

    monkeypatch.setattr(tratc.http, "get", get)
    files, warnings = tratc.download(plunge, DAY, 31)
    food = sorted(f.file_name for f, _ in files if f.kind == "food")
    assert food == [PLUNGE_FOOD_2027, "Kopija-2026-m.-maisto-atliekos-Plunge.xlsx"]
    # Left out by its name, without a warning, and not even downloaded.
    assert warnings == []
    assert not any(APARTMENTS_FOOD_2027 in url for url in asked)
    with pytest.raises(ValueError, match="no schedule table found"):
        parse(APARTMENTS_FOOD_2027, "food", "plunge")
    # The 2027 routes continue the five of 2026.
    registry = Registry.load(FIXTURES / "tratc" / REGISTRIES["plunge"])
    data, more = build_dataset(files, registry, DAY, 31, tratc.source(plunge))
    rows = [a for a in data["areas"] if a["kind"] == "food"]
    assert len(rows) == 5
    assert all(a["dates"][0] < "2027" and a["dates"][-1] > "2027-12" for a in rows)
    assert not [w for w in more if w.startswith("food:") or PLUNGE_FOOD_2027 in w]
    dates = row(data, schedule_of(data, "Babrungas", "food")["area"])["dates"]
    assert {"2026-12-17", "2027-01-14", "2027-12-16"} <= set(dates)


def test_an_apartment_buildings_file_alone_is_reported(monkeypatch):
    # The same file, but no other food schedule for 2027 next to it: not read, said so.
    plunge = OTHERS["plunge"]
    link = f'<a href="https://tratc.lt/wp-content/uploads/2026/11/{APARTMENTS_FOOD_2027}">x</a>'
    page = fixture("tratc/page-plunge.html") + link.encode()
    monkeypatch.setattr(
        tratc.http, "get", lambda url, timeout=0: page if url == plunge.provider.url else serve(url)
    )
    files, warnings = tratc.download(plunge, DAY, 31)
    assert not any(f.file_name == APARTMENTS_FOOD_2027 for f, _ in files)
    assert warnings == [
        f"{APARTMENTS_FOOD_2027}: for apartment buildings alone, and no other food schedule for"
        " 2027; not read"
    ]


RIETAVAS_BULKY_2027 = "2027-stambiagariciu-atlieku-grafikas-Rietavas.xlsx"


def edited(name, sheet, title=None, note=None, bulky_sheet=False):
    """A fixture spreadsheet with its first sheet renamed, its title (A1) replaced, a note (A2)
    above the table, or a bulky waste sheet added."""
    workbook = openpyxl.load_workbook(io.BytesIO(fixture(f"tratc/{name}")))
    first = workbook.worksheets[0]
    first.title = sheet
    if title:
        first["A1"] = title
    if note:
        first["A2"] = note
    if bulky_sheet:
        workbook.create_sheet("Rietavo raj. DGA")["A1"] = "DIDELIŲ GABARITŲ ATLIEKŲ GRAFIKAS"
    out = io.BytesIO()
    workbook.save(out)
    return out.getvalue()


def test_bulky_waste_is_left_out_misspelt_or_by_its_title(monkeypatch):
    # Rietavo sav. 2027, linked on 3 Dec 2026: "stambiagariciu" for "stambiagabariciu".
    assert tratc.is_bulky(RIETAVAS_BULKY_2027)
    assert tratc.is_bulky("2028-dideliu-gabaritu-atlieku-grafikas.xlsx")
    for name in (HOUSEHOLD_2027, FOOD_2027, PACKAGING_2026, PLUNGE_FOOD_2027):
        assert not tratc.is_bulky(name)
    # Its table has two months (April and September), so no title for classify_content; its
    # sheet ("Rietavo raj. DGA") and the text above the table say bulky waste.
    content = fixture(f"tratc/{RIETAVAS_BULKY_2027}")
    assert tratc.classify_content(content) is None
    assert tratc.bulky_content(content)
    for name in ("Rietavo-MKA-2026-Grafikas-2.xlsx", "Kopija-Rietavas-2026-grafikas.xlsx"):
        assert not tratc.bulky_content(fixture(f"tratc/{name}"))
    assert not tratc.bulky_content(b"<html>Not found</html>")

    # A name or title that names a kind we read stays that kind's, bulky waste or not.
    assert tratc.classify("2028-MKA-ir-dideliu-gabaritu-grafikas.xlsx") == "household"
    assert tratc.classify("2028-pakuociu-stiklo-ir-stambiuju-grafikas.xlsx") == "packaging"
    assert tratc.classify("2028-stambios-atliekos.xlsx") is None  # "bio" only starting a word
    assert tratc.left_out("2028-stambios-atliekos.xlsx")
    note = edited(
        "Rietavo-MKA-2026-Grafikas-2.xlsx",
        sheet="2027",
        note="Didelių gabaritų atliekos surenkamos pagal registraciją",
    )
    assert tratc.classify_content(note) == "household"
    assert not tratc.bulky_content(note)
    # A schedule whose title names no kind, next to a bulky waste sheet: reported, not left out.
    untitled = edited(
        "Rietavo-MKA-2026-Grafikas-2.xlsx",
        sheet="2026",
        title="RIETAVO SAVIVALDYBĖS GYVENTOJŲ ATLIEKŲ SURINKIMO GRAFIKAS 2026 M.",
        bulky_sheet=True,
    )
    assert tratc.classify_content(untitled) is None
    assert not tratc.bulky_content(untitled)

    rietavas = OTHERS["rietavas"]
    nameless = "Kopija-Rietavas-2027.xlsx"
    links = "".join(
        f'<a href="https://tratc.lt/wp-content/uploads/2026/12/{name}">xlsx</a>'
        for name in (RIETAVAS_BULKY_2027, nameless)
    )
    page = fixture("tratc/page-rietavas.html") + links.encode()
    asked = []

    def get(url, timeout=0):
        asked.append(url)
        if url == rietavas.provider.url:
            return page
        return fixture(f"tratc/{RIETAVAS_BULKY_2027}") if url.endswith(nameless) else serve(url)

    monkeypatch.setattr(tratc.http, "get", get)
    files, warnings = tratc.download(rietavas, DAY, 31)
    # Neither is read nor reported; the misspelt name isn't even downloaded.
    assert warnings == []
    assert sorted(f.file_name for f, _ in files) == [
        "2027-pakuociu-stiklo-grafikas-RIETAVAS.xlsx",
        "Kopija-Rietavas-2026-grafikas.xlsx",
        "Rietavo-MKA-2026-Grafikas-2.xlsx",
    ]
    assert not any(RIETAVAS_BULKY_2027 in url for url in asked)


def test_a_second_line_of_a_row():
    # Plungės r. 2026: a second date of January or February in the line below ("3" over "23"),
    # the route's other cells merged. Those months are hidden: the file is for March-December.
    result = parse(
        "MKA-atlieku-surinkimo-grafikas-Plunges-raj.sav_.-2026-03-12-men.xlsx",
        "household",
        "plunge",
    )
    route = next(a for a in result.areas if a.name.startswith("Alsėdžių sen.:"))
    assert min(route.dates) == date(2026, 3, 9) and max(route.dates) == date(2026, 12, 28)
    assert not any(d.month < 3 for a in result.areas for d in a.dates)
    title = ["Nr.", "Maršrutas", "Diena", "Atliekų rūšis", *MONTHS]
    rows = [title, [1, "Seda", "", "Mišrios komunalinės atliekos", 3], [None, None, None, None, 23]]
    second = tratc.parse_file(TEST_FILE, workbook(rows)).areas
    assert [(a.kind, sorted(a.dates)) for a in second] == [
        ("household", [date(2027, 1, 3), date(2027, 1, 23)])
    ]
    assert result.warnings == [
        "MKA-atlieku-surinkimo-grafikas-Plunges-raj.sav_.-2026-03-12-men.xlsx [MKA] row 31: "
        "shared containers; not read"
    ]


def test_telsiai_villages_streets_and_gardens(parts):
    _, data, warnings = parts["telsiai"]
    kinds = [a["kind"] for a in data["areas"]]
    assert {k: kinds.count(k) for k in set(kinds)} == {
        "household": 20,
        "packaging": 20,
        "glass": 20,
        "food": 4,
    }
    assert sum(1 for loc in data["locations"] if "household" in loc.get("schedule", {})) >= 230
    # "Degaičių" in a list of streets of Telšiai is Degaičių g., not the village.
    village = row(data, schedule_of(data, "Degaičiai")["area"])
    assert village["name"].startswith("Degaičių seniūnijos:")
    assert row(data, street_rows(data, "Telšiai", "household", "Degaičių g.")[0])[
        "name"
    ].startswith("Telšių miesto Aguonų")
    # A street without its type is the "g.", "Ežero skg." the other one.
    first = street_rows(data, "Telšiai", "household", "Degaičių skg.")
    assert row(data, first[0])["name"].startswith("Telšių miesto Aukštoji")
    assert street_rows(data, "Telšiai", "household", "Ežero skg.") == first
    # A street no route names isn't "no pickup": the file leaves out streets of private houses
    # (Išdegos Pušies g.). The app offers the town's routes.
    assert street_rows(data, "Telšiai", "household", "Išdegos Pušies g.") is None
    assert street_rows(data, "Telšiai", "household", "Luokės skg.") is None
    assert all(schedule_of(data, "Telšiai")["streets"].values())
    # Gardens after "Sodai :": the streets named after them ("Austelės g." of Siraičiai is
    # named in the same route).
    gardens = street_rows(data, "Siraičiai", "household", "Austelės g.")
    assert row(data, gardens[0])["name"].startswith("Sodai : Aitvaras")
    assert row(data, schedule_of(data, "Siraičiai")["area"])["name"].startswith("Ryškėnų seniūnija")
    # "D.Palūkstis", "Sarakai I-II", and "Viešvėnai" next to "Viešvėnai II" in another route.
    assert schedule_of(data, "Didysis Palūkstis")["area"]
    assert schedule_of(data, "Sarakai I") == schedule_of(data, "Sarakai II")
    assert schedule_of(data, "Viešvėnai I") != schedule_of(data, "Viešvėnai II")
    assert any("not a settlement or a street: household: Jampolė" in w for w in warnings)


TELSIAI_2027 = "2027-misriu_KP_SP_26-grafikas-Telsiai.xlsx"


def test_telsiai_2027_continues_the_routes_of_the_same_places(parts):
    # Linked on 30 Nov 2026. Most routes end with a slash; with it, the gardens' route
    # ("..., Siraičiai)/") reads differently. Read as in 2026, it continues into 2027.
    files, *_ = parts["telsiai"]
    url = f"https://tratc.lt/wp-content/uploads/2026/11/{TELSIAI_2027}"
    files = [*files, (SourceFile("household", url, TELSIAI_2027), fixture(f"tratc/{TELSIAI_2027}"))]
    registry = Registry.load(FIXTURES / "tratc" / REGISTRIES["telsiai"])
    data, warnings = build_dataset(files, registry, DAY, 31, tratc.source(tratc.TELSIAI))
    for kind in ("household", "packaging", "glass"):
        rows = [a for a in data["areas"] if a["kind"] == kind]
        gardens = next(a for a in rows if a["name"].startswith("Sodai : Aitvaras"))
        assert gardens["name"].endswith("Siraičiai)")
        assert gardens["dates"][-1] > "2027"
        # 11 of the 20 routes cover the same places in 2027, and Ryškėnų and Viešvėnų sen.'s
        # gained some ("..., Išdegos Pušies g., Užgirių g. 21, Telšiai", Sakalai I): those 13 go
        # on into 2027. The other 7 changed theirs (Luokės sen. is two routes now); their 2027
        # dates wait for 1 January.
        assert sum(a["dates"][-1] > "2027" for a in rows) == 13
        for name in ("Ryškėnų seniūnija:", "Viešvėnų seniūnija:"):
            assert next(a for a in rows if a["name"].startswith(name))["dates"][-1] > "2027"
        assert sum(w.startswith(f"{kind}: the 2027 route") for w in warnings) == 8
        assert sum(w.startswith(f"{kind}: the 2026 route") for w in warnings) == 7


def test_a_part_without_a_name_after_sodai_is_unknown():
    # Before the slash was taken off: "(...)/" is no "(...)" of streets, and its name is empty.
    registry = Registry.load(FIXTURES / "tratc" / REGISTRIES["telsiai"])
    reader = RouteList(Index(registry), tratc.TELSIAI.provider, defaultdict(dict))
    area = Area("household", "Sodai : Aitvaras, (Austelės g., Siraičiai)/", provider="telsiai")
    reader.clauses(area)
    assert reader.unknown == ["(Austelės g., Siraičiai)/"]


@pytest.fixture(scope="module")
def telsiai_2027(parts):
    """Telšių r. built as on 5 January 2027, when the 2027 file is the schedule in force."""
    files, *_ = parts["telsiai"]
    url = f"https://tratc.lt/wp-content/uploads/2026/11/{TELSIAI_2027}"
    files = [*files, (SourceFile("household", url, TELSIAI_2027), fixture(f"tratc/{TELSIAI_2027}"))]
    registry = Registry.load(FIXTURES / "tratc" / REGISTRIES["telsiai"])
    return build_dataset(files, registry, date(2027, 1, 5), 31, tratc.source(tratc.TELSIAI))


def route_names(data, ids):
    return sorted(row(data, i)["name"].split(",")[0] for i in ids or ())


def test_telsiai_2027_names_the_town_after_some_of_its_streets(telsiai_2027):
    data, warnings = telsiai_2027
    # "Ryškėnų seniūnija: ..., Išdegos Pušies g., Užgirių g. 21, Telšiai" and "Viešvėnų
    # seniūnija: ..., Mastupio g., Luokės 106A, Telšiai, ...": the town's name says whose streets
    # they are, it isn't the whole town. Read as the whole town, it made the app offer these two
    # village routes for every street no route names.
    for kind in ("household", "packaging", "glass"):
        assert set(schedule_of(data, "Telšiai", kind)) == {"streets"}
    assert route_names(data, street_rows(data, "Telšiai", "household", "Išdegos Pušies g.")) == [
        "Ryškėnų seniūnija: Galkančiai"
    ]
    assert route_names(data, street_rows(data, "Telšiai", "household", "Mastupio g.")) == [
        "Viešvėnų seniūnija: Nakrošiškiai"
    ]
    # A house number makes the route one more choice for the street: Luokės g. is the Algirdo
    # route's, its house 106A the Viešvėnų route's. No route names the rest of Užgirių g., so
    # the town's routes are offered for it, as for a street no route names.
    assert route_names(data, street_rows(data, "Telšiai", "household", "Luokės g.")) == [
        "Telšių miesto Algirdo",
        "Viešvėnų seniūnija: Nakrošiškiai",
    ]
    uzgiriu = route_names(data, street_rows(data, "Telšiai", "household", "Užgirių g."))
    assert "Ryškėnų seniūnija: Galkančiai" in uzgiriu and "Telšių miesto Algirdo" in uzgiriu
    # "Šaltinėlio 2, 4 Kveiliai": houses 2 and 4 of Šaltinėlio g. of Kveiliai, not the town's
    # Šaltinėlio g. Kveiliai is another route's; that street is one more choice.
    kveiliai = schedule_of(data, "Kveiliai")
    assert route_names(data, [kveiliai["area"]]) == ["Viešvėnų seniūnija: Dargvainiai"]
    assert route_names(data, street_rows(data, "Kveiliai", "household", "Šaltinėlio g.")) == [
        "Viešvėnų seniūnija: Dargvainiai",
        "Viešvėnų seniūnija: Nakrošiškiai",
    ]
    assert street_rows(data, "Telšiai", "household", "Šaltinėlio g.") is None
    # The parts no settlement or street has are those of 2026 and the gardens of no place.
    unknown = {w.rsplit(": ", 1)[1] for w in warnings if w.startswith("not a settlement")}
    assert unknown == {"Jampolė", "Dobilas", "Draugystė", "Pavasaris", "Žemaitija"}


def test_telsiai_streets_named_inside_others_and_misspelled(parts, telsiai_2027):
    data, warnings = telsiai_2027
    # "Lipskio Kalno g." isn't also Kalno g., which is the Birutės route's.
    assert route_names(data, street_rows(data, "Telšiai", "household", "Kalno g.")) == [
        "Telšių miesto Birutės"
    ]
    assert route_names(data, street_rows(data, "Telšiai", "household", "Lipskio Kalno g.")) == [
        "Telšių miesto A. Kulviečio"
    ]
    # "P. Genio (38-55)" is some of Prano Genio g., not also P. Genio skg.
    assert route_names(data, street_rows(data, "Telšiai", "household", "P. Genio skg.")) == [
        "Telšių miesto A. Kulviečio"
    ]
    assert route_names(data, street_rows(data, "Telšiai", "household", "Prano Genio g.")) == [
        "Telšių miesto A. Baranausko",
        "Telšių miesto A. Kulviečio",
    ]
    # "D.Poškaus" (2026) and "D. Poškaus" (2027) are the register's D. Poškos g.
    _, today, before = parts["telsiai"]
    for built in (today, data):
        route = street_rows(built, "Telšiai", "household", "D. Poškos g.")
        assert route_names(built, route) in (
            ["Telšių miesto A.Baranausko"],
            ["Telšių miesto A. Baranausko"],
        )
    assert not any("Poškaus" in w for w in before + warnings)


def read_route(registry_file, provider, text, reader=RouteList, precise=True):
    """What RouteList (or SectionRoutes), with the rules of Telšių r., Plungės r. and Rietavo
    sav. (`precise`), reads in a row."""
    registry = Registry.load(FIXTURES / "tratc" / registry_file)
    reader = reader(Index(registry), provider, defaultdict(dict))
    reader.precise = precise
    labels = {f"s{t.code}": t.label for s in registry.settlements for t in s.streets}
    clauses, _ = reader.clauses(Area("household", text, provider=provider.id))

    def streets(clause):
        return (
            "all"
            if clause.streets is None
            else ", ".join(sorted(labels[k] for k in clause.streets))
        )

    read = [
        f"{s.name}: {streets(c)}"
        + (" (some houses)" if c.extra else "")
        + (" (where a part starts or ends)" if c.bound else "")
        for s, c in clauses
    ]
    return sorted(read), reader.unknown


def test_the_town_after_its_streets_and_house_numbers():
    def read(text):
        return read_route(REGISTRIES["telsiai"], tratc.TELSIAI.provider, text)

    # The town alone is all of it.
    assert read("Ryškėnų seniūnija: Galkančiai, Telšiai") == (
        ["Galkančiai: all", "Telšiai: all"],
        [],
    )
    # After its streets, its name; more house numbers of a street.
    assert read("Galkančiai, Mastupio g., Luokės 106A, 108, Telšiai") == (
        ["Galkančiai: all", "Telšiai: Luokės g. (some houses)", "Telšiai: Mastupio g."],
        [],
    )
    # "4 Kveiliai": more houses of the street before, of that village.
    assert read("Galkančiai, Šaltinėlio 2, 4 Kveiliai") == (
        ["Galkančiai: all", "Kveiliai: Šaltinėlio g. (some houses)"],
        [],
    )
    # A village without such a street: the town's street, and the part is reported.
    assert read("Galkančiai, Šaltinėlio 2, 4 Galkančiai") == (
        ["Galkančiai: all", "Telšiai: Šaltinėlio g. (some houses)"],
        ["4 Galkančiai"],
    )
    # A range of houses, and a numbered street with a house number.
    assert read("Galkančiai, Mastupio g. 5-7, Ramunės Sodų 1-oji g. 3, Telšiai") == (
        [
            "Galkančiai: all",
            "Telšiai: Mastupio g., Ramunės Sodų 1-oji g. (some houses)",
        ],
        [],
    )


def test_the_town_named_after_villages_starts_its_streets():
    # Telšių r. 2027 food waste: "..., Berkinėnai, Siraičiai. Telšių m.: A. Kulviečio g., ...".
    # Read with the village, the town's name gave the town's Telšių g. and lost Siraičiai.
    def read(text):
        return read_route(REGISTRIES["telsiai"], tratc.TELSIAI.provider, text)

    both = (["Berkinėnai: all", "Siraičiai: all", "Telšiai: A. Kulviečio g., Alyvų g."], [])
    assert read("Berkinėnai, Siraičiai. Telšių m.: A. Kulviečio g., Alyvų g.") == both
    assert read("Berkinėnai, Siraičiai, Telšių m.: A. Kulviečio g., Alyvų g.") == both
    assert read("Berkinėnai, Siraičiai. Telšių m. A. Kulviečio g., Alyvų g.") == both
    assert read("1. Telšių m.: Alyvų g.") == (["Telšiai: Alyvų g."], [])
    # Whatever follows it, the town's name isn't its Telšių g.: what no place has is reported.
    assert read("Galkančiai, Telšių m. sodai") == (["Galkančiai: all"], ["sodai"])


def test_telsiai_food_waste(parts):
    # The 2027 food and green waste file (linked in December 2026): four routes from 21-22
    # January 2027, of Telšiai's streets, two villages and five garden communities.
    _, data, warnings = parts["telsiai"]
    rows = {a["id"]: a for a in data["areas"] if a["kind"] == "food"}
    assert sorted((a["dates"][0], a["dates"][-1]) for a in rows.values()) == [
        ("2027-01-21", "2027-12-02"),
        ("2027-01-21", "2027-12-02"),
        ("2027-01-22", "2027-12-03"),
        ("2027-01-22", "2027-12-03"),
    ]

    def food(label):
        return route_names(data, street_rows(data, "Telšiai", "food", label))

    assert food("Aguonų g.") == ["Telšių m.: Aguonų g."]
    assert food("Respublikos g.") == ["Telšių m.: A. Baranausko g."]
    assert food("Alyvų g.") == ["SB „Aitvaras“"]
    assert food("SB „Žemaitija“") == ["SB „Aitvaras“"]
    # A street split between two routes ("Geležinkelio g. dalis (nuo S. Daukanto iki S. Nėries
    # g.)" and "... (nuo S. Nėries iki Gulbių g.)"): the app asks which part.
    assert food("Geležinkelio g.") == ["Telšių m.: Aguonų g.", "Telšių m.: Algirdo g."]
    # Not the town's Telšių g. from "Telšių m.:", which no route names: no food waste there, as
    # on any street no food route names (tratc.LISTED_KINDS).
    assert street_rows(data, "Telšiai", "food", "Telšių g.") == []
    assert set(schedule_of(data, "Telšiai", "food")) == {"streets"}
    # The villages the route names are all of them; no other village has food waste.
    for village in ("Siraičiai", "Berkinėnai"):
        assert route_names(data, [schedule_of(data, village, "food")["area"]]) == ["SB „Aitvaras“"]
    has_food = {loc["name"] for loc in data["locations"] if "food" in loc.get("schedule", {})}
    assert has_food == {"Telšiai", "Siraičiai", "Berkinėnai"}
    assert not [w for w in warnings if w.startswith("not a settlement or a street: food")]


def test_a_street_no_food_route_names_has_no_food_waste(parts):
    # TRATC's food waste routes name the streets of the private houses with a bin, and apartment
    # buildings share containers with a schedule of their own (tratc.LISTED_KINDS). So a street
    # of Telšiai or Plungė that none of them names has no food waste route, as in Mažeikiai:
    # before, the app offered all of the town's food routes there. The routes of the other kinds
    # leave out streets they serve (MixedRoutes): the app still offers the town's routes of those.
    for key, town, unnamed, counts in (
        ("telsiai", "Telšiai", ("Išdegos Pušies g.", "Telšių g."), (TELSIAI_NAMED, TELSIAI_NONE)),
        ("plunge", "Plungė", ("Luknos g.", "Pramonės pr."), (PLUNGE_NAMED, PLUNGE_NONE)),
    ):
        _, data, _ = parts[key]
        for street in unnamed:
            assert street_rows(data, town, "food", street) == []
        assert street_rows(data, town, "household", unnamed[0]) is None
        # Each street of the town: its food routes, or none.
        food = schedule_of(data, town, "food")["streets"]
        assert len(food) == len(place(data, town)["streets"])
        assert (sum(bool(v) for v in food.values()), sum(not v for v in food.values())) == counts
        # The other kinds: only the streets their routes name.
        for kind in ("household", "packaging", "glass"):
            rows = schedule_of(data, town, kind).get("streets", {})
            assert all(rows.values())


def test_telsiai_without_a_food_waste_file_fails(parts):
    # As in Mažeikių r. and Plungės r.: a page without the file, or a file read to fewer routes
    # than expected, means the page or the file's format changed.
    files, *_ = parts["telsiai"]
    registry = Registry.load(FIXTURES / "tratc" / REGISTRIES["telsiai"])
    source = tratc.source(tratc.TELSIAI)
    others = [(f, content) for f, content in files if f.kind != "food"]
    with pytest.raises(ValidationError, match="no food schedule file found on the page"):
        build_dataset(others, registry, DAY, 31, source)

    def without(*routes):
        """The file without the routes starting with these words."""
        file, content = telsiai_food()
        workbook = openpyxl.load_workbook(io.BytesIO(content))
        sheet = workbook.worksheets[0]
        lines = [c.row for c in sheet["B"] if str(c.value or "").startswith(routes)]
        assert len(lines) == len(routes)
        for line in reversed(lines):
            sheet.delete_rows(line)
        out = io.BytesIO()
        workbook.save(out)
        return file, out.getvalue()

    build_dataset([*others, without("SB")], registry, DAY, 31, source)  # 3 routes: enough
    with pytest.raises(ValidationError, match="only 2 food areas"):
        build_dataset([*others, without("SB", "Telšių m.: Algirdo")], registry, DAY, 31, source)


def test_plunge_streets_named_inside_others_and_after_the_town(parts):
    # Plungės r.: "Europos parko al." isn't also Parko al.; 2027 packaging writes "Plungės m.
    # Žilvyčių g." for Žilvičių g.; "Pakerai (Rietavo Kelio g., ...)" isn't also Pakerai's
    # Rietavo g.
    read = read_route(
        REGISTRIES["plunge"],
        OTHERS["plunge"].provider,
        "Maceniai, Europos parko al., Plungės m. Žilvyčių g., Žilvyčių skg., "
        "Pakerai (Rietavo Kelio g., Medingėnų Kelio g.)",
    )
    assert read == (
        [
            "Maceniai: all",
            "Pakerai: Medingėnų Kelio g., Rietavo Kelio g.",
            "Plungė: Europos Parko al., Žilvičių g., Žilvičių skg.",
        ],
        [],
    )
    # Nor in the eldership sections of the mixed waste file: Parko al. has the route that
    # names it, not also the one that names Europos parko al.
    _, data, _ = parts["plunge"]
    (only,) = street_rows(data, "Plungė", "household", "Parko al.")
    assert re.search(r"(?<!Europos )Parko al\.", row(data, only)["name"])


def test_streets_where_a_part_of_another_starts_or_ends():
    # Plungės r. food waste: a street with the part of it the route serves. The streets that
    # part starts or ends at say where it is; they aren't streets of the route.
    def plunge(text):
        return read_route(REGISTRIES["plunge"], OTHERS["plunge"].provider, text)

    assert plunge("Laisvės g. (nuo Telšių g. iki Rietavo g.)., Liepų g.") == (
        [
            "Plungė: Laisvės g., Liepų g.",
            "Plungė: Rietavo g., Telšių g. (where a part starts or ends)",
        ],
        [],
    )
    # Without brackets; a street the route also names as its own is the route's.
    assert plunge(
        "Dariaus ir Girėno g. nuo Stoties g.., Birutės g. (nuo Vytauto g. iki Stoties g.)., "
        "Vytauto g."
    ) == (
        [
            "Plungė: Birutės g., Dariaus ir Girėno g., Vytauto g.",
            "Plungė: Stoties g. (where a part starts or ends)",
        ],
        [],
    )
    # Telšių r. 2027: the same up to a crossing; a range of house numbers is the street's.
    assert read_route(
        REGISTRIES["telsiai"],
        tratc.TELSIAI.provider,
        "Telšių miesto Žarėnų (nuo 45 iki 70), P. Genio (iki sankryžos su Miško g.)",
    ) == (
        ["Telšiai: Miško g. (where a part starts or ends)", "Telšiai: Prano Genio g., Žarėnų g."],
        [],
    )


def test_a_part_of_a_street_in_a_village_s_brackets_and_in_sections():
    # The same reading in a village's brackets and in the eldership sections of the mixed waste
    # files (SectionRoutes, which other providers' readers build on too). No TRATC file has
    # such a text yet; Kalvarijos sav.'s has one (test_maatc).
    def plunge(text, reader=RouteList, precise=True):
        return read_route(REGISTRIES["plunge"], OTHERS["plunge"].provider, text, reader, precise)

    bound = " (where a part starts or ends)"
    assert plunge("Paežerė, Pakerai (Rietavo g. (nuo Rietavo Kelio g. iki Skalsos g.))") == (
        ["Paežerė: all", f"Pakerai: Rietavo Kelio g., Skalsos g.{bound}", "Pakerai: Rietavo g."],
        [],
    )
    # A street the bracket also names as its own is the route's.
    assert plunge("Pakerai (Skalsos g. (nuo Rietavo g. iki Medingėnų g.), Rietavo g.)") == (
        [f"Pakerai: Medingėnų g.{bound}", "Pakerai: Rietavo g., Skalsos g."],
        [],
    )
    # A range of house numbers is the street's, as before.
    assert plunge("Pakerai (Skalsos g. (nuo 1 iki 45))") == (["Pakerai: Skalsos g."], [])
    for precise in (True, False):
        assert plunge(
            "Plungės miesto sen.: Plungės m. - Dariaus ir Girėno g. nuo Stoties g., Liepų g.",
            SectionRoutes,
            precise,
        ) == (
            ["Plungė: Dariaus ir Girėno g., Liepų g.", f"Plungė: Stoties g.{bound}"],
            [],
        )
    sections = [
        (
            "Plungės miesto sen.: Laisvės g. (nuo Telšių g. iki Rietavo g.), Rietavo g.",
            ["Plungė: Laisvės g., Rietavo g.", f"Plungė: Telšių g.{bound}"],
        ),
        (
            "Babrungo sen.: Pakerai (Rietavo g. (nuo Rietavo Kelio g. iki Skalsos g.))",
            [f"Pakerai: Rietavo Kelio g., Skalsos g.{bound}", "Pakerai: Rietavo g."],
        ),
        # Some houses: no street after "nuo", as before.
        ("Plungės miesto sen.: Stoties g. nuo 5 iki 20", ["Plungė: Stoties g. (some houses)"]),
        ("Plungės miesto sen.: Stoties g. (nuo 5 iki 20)", ["Plungė: Stoties g."]),
    ]
    for text, expected in sections:
        assert plunge(text, SectionRoutes) == (expected, [])


def test_plunge_food_streets_where_a_part_of_another_starts_or_ends(parts):
    _, data, _ = parts["plunge"]

    def food(label):
        """The street's food routes, by the first place each names."""
        rows = street_rows(data, "Plungė", "food", label)
        return sorted(row(data, i)["name"].split(",")[0] for i in rows)

    # "Laisvės g. (nuo Rietavo g. iki A. Jucio g.)" in the route that also names "Rietavo g.";
    # "Dariaus ir Girėno g. nuo Stoties g." in a route other than the one with "Stoties g.";
    # "Birutės g. (nuo Stoties g. iki J. Pabrėžos g.)" in a route other than the one with "J.
    # Pabrėžos g.". Each of those streets has the route that names it, not also the other.
    nuo_stoties = "Dariaus ir Girėno g. nuo Stoties g.."
    assert food("Rietavo g.") == [nuo_stoties]
    assert food("Stoties g.") == ["Babrungo k."]
    assert food("J. Pabrėžos g.") == ["1. Plungės m.: Aronijų skg."]
    # No food route names A. Jucio g. as a street of its own: the route whose part of Laisvės
    # g. ends there.
    assert food("A. Jucio g.") == [nuo_stoties]
    # The streets of the parts keep the routes of each part.
    assert food("Laisvės g.") == ["Aguonų g.", nuo_stoties]
    assert food("Dariaus ir Girėno g.") == ["Babrungo k.", nuo_stoties]
    assert food("Telšių g.") == ["Aguonų g."]


def test_plunge_food_a_street_written_without_its_initial(parts):
    # "Jucio skg." in the route of "Dariaus ir Girėno g. nuo Stoties g.": Plungė has A. Jucio
    # skg. and A. Jucio g., and only one of them is a lane.
    _, data, warnings = parts["plunge"]
    (only,) = street_rows(data, "Plungė", "food", "A. Jucio skg.")
    assert row(data, only)["name"].startswith("Dariaus ir Girėno g. nuo Stoties g.")
    assert "not a settlement or a street: food: Jucio skg" not in warnings


def test_plunge_sections_lists_and_next_year(parts):
    _, data, warnings = parts["plunge"]
    # "Žemaičių Kalvarijos sen.:" is one eldership; its town and village of one name.
    for kind in ("mstl.", "k."):
        location = next(
            loc
            for loc in data["locations"]
            if loc["name"] == "Žemaičių Kalvarija" and loc["type"] == kind
        )
        assert row(data, location["schedule"]["household"]["area"])["name"].startswith(
            "Žemaičių Kalvarijos sen.:"
        )
    # The 2027 route continues the 2026 one: the dates of both years.
    dates = row(data, schedule_of(data, "Šateikiai")["area"])["dates"]
    assert {"2026-11-03", "2026-12-29", "2027-01-12", "2027-12-28"} <= set(dates)
    # A route that changed waits for its year.
    assert any("the 2026 route 'Babrungo sen.: Babrungėnų k." in w for w in warnings)
    # Two parts of Medsėdžiai in two routes: the app asks.
    assert len(schedule_of(data, "Medsėdžiai")["candidates"]) == 2
    # Food waste: "Pakerai (Skalsos g.)" in one route, "Pakerai (išskyrus Skalsos g.)" in another.
    food = schedule_of(data, "Pakerai", "food")
    assert row(data, food["area"])["name"].startswith("Dariaus ir Girėno g. nuo Stoties g.")
    assert street_rows(data, "Pakerai", "food", "Skalsos g.") != [food["area"]]
    # The other streets have the village's row, not "no food waste" (tratc.LISTED_KINDS fills
    # only a schedule that is by street alone).
    assert food["streets"] and all(food["streets"].values())
    # Streets of Plungė in the packaging routes, with their types.
    both = street_rows(data, "Plungė", "packaging", "Žemaitės skg.")
    assert street_rows(data, "Plungė", "packaging", "Žemaitės g.") == both
    assert row(data, both[0])["name"].startswith("Plungės m.individualių namų: Žemaitės g.")


def test_rietavas_villages_of_one_name_and_the_town(parts):
    _, data, _ = parts["rietavas"]
    # Patyris of Medingėnų sen. and of Rietavo sen., in two sections of two routes.
    east = row(data, schedule_of(data, "Patyris", district="Medingėnų")["area"])
    west = row(data, schedule_of(data, "Patyris", district="Rietavo")["area"])
    assert east["name"].startswith("Daugėdų sen.:") and west["name"].startswith(
        "Rietavo miesto sen.:"
    )
    # "14.28": the last two pickups of the year.
    village = row(data, schedule_of(data, "Kungiai")["area"])
    assert village["dates"][-2:] == ["2026-12-14", "2026-12-28"]
    # "Sauslaukis (Rasos g.)" in one packaging route, "Sauslaukis" in another.
    packaging = schedule_of(data, "Sauslaukis", "packaging")
    assert street_rows(data, "Sauslaukis", "packaging", "Rasos g.") != [packaging["area"]]
    # The town: by street for mixed waste, a street no route names left to the app; one route
    # for packaging.
    assert street_rows(data, "Rietavas", "household", "Atgimimo g.")
    assert street_rows(data, "Rietavas", "household", "Lankų g.") is None
    packaging = row(data, schedule_of(data, "Rietavas", "packaging")["area"])
    assert packaging["name"].startswith("Rietavo m.individualių namų")


def test_one_file_for_the_four_municipalities(part, parts, tmp_path):
    mazeikiai, warnings = part
    built = [(tratc.PROVIDER, {**mazeikiai, "warnings": len(warnings)})]
    built += [
        (OTHERS[key].provider, {**data, "warnings": len(more)})
        for key, (_, data, more) in parts.items()
    ]
    dataset = merge_parts(built, tratc.PAGES)
    assert [p["id"] for p in dataset["providers"]] == ["mazeikiai", "telsiai", "plunge", "rietavas"]
    # Mažeikių r.'s part is as it was published on its own.
    assert [a for a in dataset["areas"] if a["provider"] == "mazeikiai"] == sorted(
        mazeikiai["areas"], key=lambda a: (a["kind"], a["name"].casefold())
    )
    (tmp_path / "mazeikiu-r").mkdir()
    (tmp_path / "mazeikiu-r" / "schedule.json").write_text(json.dumps(dataset), encoding="utf-8")
    assert status.main(["--site", str(tmp_path)]) == 0
    text = (tmp_path / "metrics.txt").read_text(encoding="utf-8")
    # A source each, by its provider.
    assert 'siuksliaveze_data_places{source="mazeikiai"} 157' in text
    for key in ("telsiai", "plunge", "rietavas"):
        assert f'siuksliaveze_data_areas{{source="{key}",kind="household"}}' in text
    assert 'siuksliaveze_data_areas{source="plunge",kind="food"} 5' in text
