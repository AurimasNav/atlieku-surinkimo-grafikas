"""Marijampolės AATC: the pages of five municipalities, the PDFs of Ecoservice and Ekonovus,
their routes, and the one folder for the five."""

import dataclasses
import json
import re
from collections import defaultdict
from datetime import date
from urllib.parse import unquote

import pytest
from test_parsers import FIXTURES, fixture

from schedule_pipeline import build, maatc, status
from schedule_pipeline.build import build_dataset, merge_parts
from schedule_pipeline.locations import Index, street_key
from schedule_pipeline.model import Area, ParseResult, SourceFile
from schedule_pipeline.registry import Registry, Street

TODAY = date(2026, 11, 21)
UPLOADS = "https://maatc.lt/wp-content/uploads/"
# The files the pages link, by the name in their link, and their copies in fixtures/maatc.
COPIES = {
    "2026-m.-Marijampoles-sav.-individualiu-valdu-misriu-komunaliniu-atlieku-pakuociu-ir-"
    "antriniu-zaliavu-konteineriu-aptarnavimo-grafikas.pdf": "marijampole-household.pdf",
    "2026-m.-Marijampoles-sav.-individualiu-maisto-surinkimo-grafikas.pdf": (
        "marijampole-food.pdf"
    ),
    "2026-m.-Vilkaviskio-raj.-sav.-individualiu-valdu-misriu-komunaliniu-atlieku-"
    "konteineriu-aptarnavimo-grafikas-.pdf": "vilkaviskis-household.pdf",
    "2026-m.-Vilkaviskio-raj.-sav.-individualiu-valdu-antriniu-zaliavu-ir-pakuociu-"
    "konteineriu-aptarnavimo-grafikas.pdf": "vilkaviskis-packaging.pdf",
    "2026-m.-Vilkaviskio-raj.sav_.-individualiu-maisto-surinkimo-grafikas.pdf": (
        "vilkaviskis-food.pdf"
    ),
    "2026-m.-Kalvarijos-sav.-individualiu-valdu-misriu-komunaliniu-atlieku-pakuociu-ir-"
    "antriniu-zaliavu-konteineriu-aptarnavimo-grafikas-.pdf": "kalvarija-household.pdf",
    "2026-m.-Kalvarijos-sav.-individualiu-maisto-surinkimo-grafikas.pdf": "kalvarija-food.pdf",
    "2026-m.-Kazlu-Rudos-sav.-individualiu-valdu-misriu-komunaliniu-atlieku-pakuociu-ir-"
    "antriniu-zaliavu-konteineriu-aptarnavimo-grafikas.pdf": "kazluruda-household.pdf",
    "2026-m.-Kazlu-Rudos-sav.-individualiu-maisto-surinkimo-grafikas.pdf": "kazluruda-food.pdf",
    "2026-m.-Sakiu-rajono-sav.-individualiu-valdu-misriu-komunaliniu-atlieku-konteineriu-"
    "aptarnavimo-grafikas-.pdf": "sakiai-household.pdf",
    "2026-m.-Sakiu-rajono-sav.-misriu-pakuociu-atlieku-surinkimo-is-individualiu-"
    "konteineriu-grafikas-.pdf": "sakiai-packaging.pdf",
    "2026-m.-Sakiu-rajono-sav.-stiklo-pakuociu-atlieku-surinkimo-is-individualiu-"
    "konteineriu-grafikas-.pdf": "sakiai-glass.pdf",
    "2026-m.-Sakiu-raj.sav_.-individualiu-maisto-surinkimo-grafikas.pdf": "sakiai-food.pdf",
}
REGISTRIES = {
    "marijampole": "registry-marijampoles-sav-2026-11-21.json",
    "vilkaviskis": "registry-vilkaviskio-r-2026-11-21.json",
    "kalvarija": "registry-kalvarijos-sav-2026-11-21.json",
    "kazluruda": "registry-kazlu-rudos-sav-2026-11-21.json",
    "sakiai": "registry-sakiu-r-2026-11-21.json",
}


def serve(url, timeout=0):
    """The saved pages and files, as maatc.http.get."""
    for municipality in maatc.MUNICIPALITIES:
        if url == municipality.provider.url:
            return fixture(f"maatc/page-{municipality.provider.id}.html")
    return fixture(f"maatc/{COPIES[unquote(url.rsplit('/', 1)[-1])]}")


def registry(key):
    return Registry.load(FIXTURES / "maatc" / REGISTRIES[key])


def parsed(copy, kind, municipality, name=None):
    file = SourceFile(kind, f"{UPLOADS}2025/12/{copy}", name or f"2026-m.-{copy}")
    return maatc.parse_file(file, fixture(f"maatc/{copy}"), municipality).areas


@pytest.fixture(scope="module")
def parts():
    """Each municipality's part as the daily job builds it from its page, with every date of
    the year kept."""
    built = {}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(maatc.http, "get", serve)
        for municipality in maatc.MUNICIPALITIES:
            key = municipality.provider.id
            files, warnings = maatc.download(municipality, TODAY, 366)
            data, more = build_dataset(files, registry(key), TODAY, 366, maatc.source(municipality))
            built[key] = (files, data, warnings + more)
    return built


def place(data, name, kind=None, district=None):
    return next(
        loc
        for loc in data["locations"]
        if loc["name"] == name
        and kind in (None, loc["type"])
        and district in (None, loc["district"])
    )


def schedule_of(data, name, waste="household", kind=None, district=None):
    return place(data, name, kind, district)["schedule"][waste]


def row(data, area_id):
    return next(a for a in data["areas"] if a["id"] == area_id)


def street_rows(data, settlement, waste, label, kind=None, district=None):
    """The rows of a street; None if it's left to the app."""
    location = place(data, settlement, kind, district)
    key = next(key for key, text in location["streets"] if text == label)
    return location["schedule"][waste]["streets"].get(key)


# --- the pages ---------------------------------------------------------------


def test_finds_the_files_of_individual_houses_on_each_page():
    found = {}
    for municipality in maatc.MUNICIPALITIES:
        page = fixture(f"maatc/page-{municipality.provider.id}.html").decode("utf-8")
        files = maatc.find_files(page, municipality.provider.url)
        found[municipality.provider.id] = sorted(f.kind for f in files)
        for file in files:
            assert file.file_name in COPIES
            assert file.url.startswith(UPLOADS)
    assert found == {
        "marijampole": ["food", "household"],
        "vilkaviskis": ["food", "household", "packaging"],
        "kalvarija": ["food", "household"],
        "kazluruda": ["food", "household"],
        "sakiai": ["food", "glass", "household", "packaging"],
    }


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        (
            "2026 m. Marijampolės sav. individualių valdų mišrių komunalinių atliekų, pakuočių "
            "ir antrinių žaliavų konteinerių aptarnavimo grafikas",
            "household",
        ),
        (
            "2026 m. Vilkaviškio raj. sav. individualių valdų antrinių žaliavų ir pakuočių "
            "konteinerių aptarnavimo grafikas",
            "packaging",
        ),
        (
            "2026 m. Šakių rajono sav. mišrių pakuočių atliekų surinkimo iš individualių "
            "konteinerių grafikas",
            "packaging",
        ),
        (
            "2026 m. Šakių rajono sav. stiklo pakuočių atliekų surinkimo iš individualių "
            "konteinerių grafikas",
            "glass",
        ),
        ("2026 m. Kalvarijos sav. maisto atliekų iš individualių konteinerių", "food"),
        ("Stambiagabaričių atliekų surinkimo grafikas", None),
    ],
)
def test_the_kind_of_a_file_by_its_text(text, kind):
    assert maatc.file_kind(text) == kind


def page(*links):
    return "".join(f'<a href="{UPLOADS}{href}">{text}</a>' for href, text in links)


def test_shared_containers_washing_and_bulky_waste_are_not_read():
    html = page(
        ("2025/12/a.pdf", "2026 m. Kazlų Rūdos sav. bendro naudojimo konteinerių grafikas"),
        ("2025/12/b.pdf", "2026 m. Kazlų Rūdos sav. 1,1 m3 bendro naudojimo ... plovimo grafikas"),
        (
            "2025/12/c.pdf",
            "2026 m. Kazlų Rūdos sav. gyventojų daugiabučiuose bei individualiuose valdose "
            "susidariusių didelių gabaritų atliekų ... surinkimo grafikas",
        ),
        ("2025/12/d.pdf", "2026 m. Kazlų Rūdos sav. juridinių antrinių žaliavų grafikas"),
        ("2026/06/e.pdf", "2026 m. Bendro naudojimo maisto atliekų konteinerių plovimo grafikas"),
        ("2026/06/f.pdf", "2026 m. Kazlų Rūdos sav. maisto atliekų iš individualių konteinerių"),
    )
    assert [f.url for f in maatc.find_files(html, maatc.KAZLU_RUDA.provider.url)] == [
        f"{UPLOADS}2026/06/f.pdf"
    ]


def test_next_years_files_are_read_next_to_this_years():
    html = page(
        ("2025/12/2026-m.-misriu.pdf", "2026 m. individualių valdų mišrių komunalinių grafikas"),
        ("2026/12/2027-m.-misriu.pdf", "2027 m. individualių valdų mišrių komunalinių grafikas"),
        ("2024/12/2025-m.-misriu.pdf", "2025 m. individualių valdų mišrių komunalinių grafikas"),
    )
    files = maatc.find_files(html, maatc.SAKIAI.provider.url)
    chosen, _ = maatc.tratc.select_files(files, TODAY)
    assert [f.file_name for f in chosen] == ["2026-m.-misriu.pdf", "2027-m.-misriu.pdf"]


# --- the tables ------------------------------------------------------------------


def test_ecoservice_blocks_with_mixed_waste_packaging_and_glass():
    areas = parsed("kazluruda-household.pdf", "household", maatc.KAZLU_RUDA)
    assert len(areas) == 39  # 13 routes, each with three waste types
    town = [a for a in areas if a.name.startswith("KAZLŲ RŪDOS M.: Alyvų g., Gedimino g.")]
    by_kind = {a.kind: sorted(a.dates) for a in town}
    # "Mišrios komunalinės atliekos/Pakuočių (mėlynas) konteineris/Stiklo konteineris" and
    # "Mišrios komunalinės atliekos/Pakuočių (mėlynas) konteineris": every two weeks, glass
    # every four.
    assert len(by_kind["household"]) == len(by_kind["packaging"]) == 26
    assert by_kind["household"][:3] == [date(2026, 1, 5), date(2026, 1, 19), date(2026, 2, 2)]
    assert by_kind["glass"][:4] == [
        date(2026, 1, 5),
        date(2026, 2, 2),
        date(2026, 3, 2),
        date(2026, 3, 30),
    ]
    assert by_kind["glass"][-1] == date(2026, 12, 7) and len(by_kind["glass"]) == 13
    # A village: mixed waste every two weeks, packaging and glass every four.
    village = {a.kind: a for a in areas if a.name.startswith("KAZLŲ RŪDOS SEN.: Kazlų I k.")}
    assert len(village["household"].dates) == 26 and len(village["packaging"].dates) == 13
    assert village["glass"].dates == village["packaging"].dates
    # The elderships written bottom to top on the left aren't in the places.
    assert all("seniūnija" not in a.name for a in areas)
    assert {a.district for a in areas} == {"Kazlų Rūdos sav."}
    assert {a.provider for a in areas} == {"kazluruda"}


def test_rows_without_a_waste_type_are_the_titles():
    areas = parsed("vilkaviskis-household.pdf", "household", maatc.VILKAVISKIS)
    assert len(areas) == 29 and {a.kind for a in areas} == {"household"}
    town = next(a for a in areas if a.name.startswith("VILKAVIŠKIO M.: Akmenų g."))
    assert len(town.dates) == 26 and town.weekday == "Pirmadienis"


def test_packaging_and_glass_with_weekdays_and_dashes():
    areas = parsed("vilkaviskis-packaging.pdf", "packaging", maatc.VILKAVISKIS)
    assert len(areas) == 36
    pilviskiai = {a.kind: a for a in areas if a.name == "PILVIŠKIŲ SEN.: Pilviškių mstl."}
    assert len(pilviskiai["packaging"].dates) == 26
    # "Stiklas | Pirmadienis I | - | 23 | - | 20 | ...".
    assert sorted(pilviskiai["glass"].dates) == [
        date(2026, 2, 23),
        date(2026, 4, 20),
        date(2026, 6, 15),
        date(2026, 8, 10),
        date(2026, 10, 5),
        date(2026, 11, 30),
    ]


def test_ekonovus_tables():
    areas = parsed("sakiai-packaging.pdf", "packaging", maatc.SAKIAI)
    assert len(areas) == 13 and {a.kind for a in areas} == {"packaging"}
    town = next(a for a in areas if a.name == "Šakių sen.: Šakių m.")
    # "2; 16; 30" in June, "08,22" in September.
    assert {date(2026, 6, 2), date(2026, 6, 16), date(2026, 6, 30)} <= town.dates
    assert {date(2026, 9, 8), date(2026, 9, 22)} <= town.dates
    assert len(town.dates) == 26 and town.weekday == "Antradienis"
    # Food waste from July: the months before are empty.
    food = parsed("marijampole-food.pdf", "food", maatc.MARIJAMPOLE)
    assert len(food) == 8 and min(d for a in food for d in a.dates) == date(2026, 7, 1)
    assert food[0].name.startswith("Marijampolės m. (A. Civinsko g., Alytaus g.")


def test_the_title_must_agree_with_the_file_name_and_the_link():
    with pytest.raises(ValueError, match="the title says 2026, the file name 2027"):
        parsed("kalvarija-food.pdf", "food", maatc.KALVARIJA, name="2027-m.-maisto.pdf")
    with pytest.raises(ValueError, match="a glass schedule, its link says packaging"):
        parsed("sakiai-glass.pdf", "packaging", maatc.SAKIAI)


def test_a_waste_type_the_municipalitys_files_dont_have_fails():
    # Šakių r.: packaging and glass are Ekonovus' files of their own.
    with pytest.raises(ValueError, match="glass dates in a household file"):
        parsed("kazluruda-household.pdf", "household", maatc.SAKIAI)


@pytest.mark.parametrize(
    ("text", "days"),
    [
        ("5", [5]),
        ("2, 30", [2, 30]),
        ("2; 16; 30", [2, 16, 30]),
        ("08,22", [8, 22]),
        ("-", []),
        # 2027: a full stop and a space for a comma (April of a row every four weeks, "7 | 4 |
        # 4 | 1. 29 | 27"), "_" for no pickup that month.
        ("1. 29", [1, 29]),
        ("_", []),
    ],
)
def test_days_of_a_month(text, days):
    assert maatc._days(text, "x") == days


@pytest.mark.parametrize("text", ["2, a", "Pirmadienis", "1.15", "1 .29", "__"])
def test_anything_else_in_a_months_cell_fails(text):
    with pytest.raises(ValueError, match="not days"):
        maatc._days(text, "x")


def parsed_2027(copy, municipality, kind="household"):
    """A 2027 file of individual houses (fixtures/maatc/<copy>), under its name on the page."""
    names = {
        "marijampole-household-2027.pdf": "2027-m.-Marijampoles-sav.-individualiu-valdu-misriu-"
        "komunaliniu-atlieku-pakuociu-ir-antriniu-zaliavu-konteineriu-aptarnavimo-grafikas.pdf",
        "kazluruda-household-2027.pdf": "2027-m.-Kazlu-Rudos-sav.-individualiu-valdu-misriu-"
        "komunaliniu-atlieku-pakuociu-ir-antriniu-zaliavu-konteineriu-aptarnavimo-grafikas-.pdf",
        "sakiai-household-2027.pdf": "2027-m.-Sakiu-rajono-sav.-individualiu-valdu-misriu-"
        "komunaliniu-atlieku-konteineriu-aptarnavimo-grafikas.pdf",
        "sakiai-glass-2027.pdf": "2027-m.-Sakiu-rajono-sav.-stiklo-pakuociu-atlieku-surinkimo-is-"
        "individualiu-konteineriu-grafikas.pdf",
    }
    file = SourceFile(kind, f"{UPLOADS}2026/12/{names[copy]}", names[copy])
    return file, maatc.parse_file(file, fixture(f"maatc/{copy}"), municipality)


def on_5_january(file, copy, municipality):
    """The places of one 2027 file on 5 January, when its year's schedules are in force (the
    file alone: no minimum of routes of the other kinds)."""
    alone = dataclasses.replace(municipality, min_areas={}, min_household_places=0)
    key = municipality.provider.id
    return build_dataset(
        [(file, fixture(f"maatc/{copy}"))], registry(key), date(2027, 1, 5), 31, maatc.source(alone)
    )


def test_2027_files_with_full_stops_and_underscores_in_their_days():
    _, marijampole = parsed_2027("marijampole-household-2027.pdf", maatc.MARIJAMPOLE)
    assert len(marijampole.areas) == 96 and not marijampole.warnings  # 32 routes, 3 kinds
    # "1. 29": the 1st and the 29th of April, four weeks after 4 March and before 27 May.
    town = {a.kind: a for a in marijampole.areas if "Aukštaičių g., Gedimino g." in a.name}
    assert {date(2027, 3, 4), date(2027, 4, 1), date(2027, 4, 29), date(2027, 5, 27)} <= town[
        "household"
    ].dates
    _, kazluruda = parsed_2027("kazluruda-household-2027.pdf", maatc.KAZLU_RUDA)
    assert len(kazluruda.areas) == 39
    # "8 | _ | 5 | 30 | _ | 25 | ...": glass every eight weeks, none in the months of a "_".
    jure = next(
        a
        for a in kazluruda.areas
        if a.kind == "glass" and a.name.startswith("KAZLŲ RŪDOS SEN.: Jūrės k.")
    )
    assert sorted(jure.dates) == [
        date(2027, 1, 8),
        date(2027, 3, 5),
        date(2027, 4, 30),
        date(2027, 6, 25),
        date(2027, 8, 20),
        date(2027, 10, 15),
        date(2027, 12, 10),
    ]


def test_two_digit_days_over_a_run_of_spaces():
    # Šakių r.'s 2027 glass file: Excel filled the cells of its days with a run of spaces in a
    # smaller font under the digits, and a space between "1" and "2" read the 12th as "1 2".
    _, sakiai = parsed_2027("sakiai-glass-2027.pdf", maatc.SAKIAI, "glass")
    assert len(sakiai.areas) == 32 and not sakiai.warnings
    town = sakiai.areas[0]
    # The spaces between words, beside the letters, stay.
    assert town.name.startswith("Šakių sen.: Šakių m. (Bažnyčios g., Birutės g., Griškabūdžio g.")
    assert sorted(town.dates) == [
        date(2027, 1, 12),
        date(2027, 3, 9),
        date(2027, 5, 4),
        date(2027, 6, 29),
        date(2027, 8, 24),
        date(2027, 10, 19),
        date(2027, 12, 14),
    ]
    # Every route every eight weeks, on one weekday: no day read as two.
    for area in sakiai.areas:
        days = sorted(area.dates)
        assert {(b - a).days for a, b in zip(days, days[1:], strict=False)} == {56}, area.name[:60]


@pytest.mark.parametrize(
    ("text", "read", "warned"),
    [
        # A section added: it stays, without the mark.
        (
            "MARIJAMPOLĖS M.: Upės g., Vyšnių g. PAKEITIMAS PRIDĖTA MARIJAMPOLĖS M.: Kalno g.",
            "MARIJAMPOLĖS M.: Upės g., Vyšnių g. MARIJAMPOLĖS M.: Kalno g.",
            False,
        ),
        # A section removed: up to the next section's mark.
        (
            "PAKEITIMAS NUIMTA MARIJAMPOLĖS M.: Algimanto g., Kalno g. (nuo 16 iki 66A "
            "lyginiai). MOKOLŲ SEN.: Mokolų k. (tik Mokyklos g.).",
            "MOKOLŲ SEN.: Mokolų k. (tik Mokyklos g.).",
            False,
        ),
        (
            "IGLIAUKOS SEN.: Daukšių mstl. Pakeitimas nuimta LIUDVINAVO SEN: Gyviškių k., "
            "Balaikų k. KAZLŲ RŪDOS SEN.: Jūrės mstl.",
            "IGLIAUKOS SEN.: Daukšių mstl. KAZLŲ RŪDOS SEN.: Jūrės mstl.",
            False,
        ),
        # The last section removed; the town's section with a part in a bracket.
        (
            "Šakių sen.: Giedručių k. PAKEITIMAS NUIMTA Šakių m.: Beržų g.",
            "Šakių sen.: Giedručių k.",
            False,
        ),
        (
            "MOKOLŲ SEN.: Mokolų k. PAKEITIMAS NUIMTA MARIJAMPOLĖS M.(Šakališkių sodai): "
            "Ramybės g.",
            "MOKOLŲ SEN.: Mokolų k.",
            False,
        ),
        # A removal without a section's mark after it: what it takes off isn't clear.
        (
            "MARIJAMPOLĖS M.: Upės g. PAKEITIMAS NUIMTA Kalno g.",
            "MARIJAMPOLĖS M.: Upės g. Kalno g.",
            True,
        ),
        ("MARIJAMPOLĖS M.: Upės g.", "MARIJAMPOLĖS M.: Upės g.", False),
        # Two edits in one route: a removed section ends at the next edit's mark too.
        (
            "MOKOLŲ SEN.: Mokolų k. PAKEITIMAS NUIMTA MARIJAMPOLĖS M.: Algimanto g. PAKEITIMAS "
            "NUIMTA LIUDVINAVO SEN.: Liudvinavo mstl. SASNAVOS SEN.: Bitikų k.",
            "MOKOLŲ SEN.: Mokolų k. SASNAVOS SEN.: Bitikų k.",
            False,
        ),
        (
            "MOKOLŲ SEN.: Mokolų k. PAKEITIMAS NUIMTA MARIJAMPOLĖS M.: Algimanto g. PAKEITIMAS "
            "PRIDĖTA LIUDVINAVO SEN.: Liudvinavo mstl.",
            "MOKOLŲ SEN.: Mokolų k. LIUDVINAVO SEN.: Liudvinavo mstl.",
            False,
        ),
        # A name without its type before the next mark is the removed section's, not the mark's.
        (
            "PAKEITIMAS NUIMTA MARIJAMPOLĖS M.: Algimanto g., Kumelionys MOKOLŲ SEN.: Mokolų k.",
            "MOKOLŲ SEN.: Mokolų k.",
            False,
        ),
    ],
)
def test_the_marks_of_a_routes_edits(text, read, warned):
    places, warnings = maatc._changes(text, "x page 5")
    assert places == read
    assert bool(warnings) == warned


def test_a_route_whose_places_are_all_removed_is_left_out(monkeypatch):
    dates = [(frozenset({"household"}), {date(2027, 1, 4)})]
    rows = [
        maatc._Route("PAKEITIMAS NUIMTA KAZLŲ RŪDOS SEN.: Jūrės k.", "x.pdf page 2", dates),
        maatc._Route("JANKŲ SEN.: Jankų k.", "x.pdf page 2", dates),
    ]
    monkeypatch.setattr(maatc, "_routes", lambda source, content: rows)
    file = SourceFile("household", f"{UPLOADS}x.pdf", "x.pdf")
    result = maatc.parse_file(file, b"", maatc.KAZLU_RUDA)
    assert [a.name for a in result.areas] == ["JANKŲ SEN.: Jankų k."]
    assert result.warnings == ["x.pdf page 2: every place of a route is marked removed"]


def test_some_houses_of_a_street_after_tik_in_any_case():
    # "(Tik 1, 3)" as "(tik 1, 3)": one more choice for the street, next to the routes of the
    # rest of it; the other street is the route's.
    reader = maatc.Routes(
        Index(registry("kazluruda")), maatc.KAZLU_RUDA.provider, defaultdict(dict)
    )
    area = Area(
        "household",
        "KAZLŲ RŪDOS M.: Atžalyno g. (Tik 1, 3), Gedimino g.",
        district="Kazlų Rūdos sav.",
        dates={date(2027, 1, 4)},
        provider="kazluruda",
    )
    reader.prepare([area])
    found, _ = reader.clauses(area)
    assert not reader.unknown
    assert sorted((len(c.streets), c.extra) for _, c in found) == [(1, False), (1, True)]


@pytest.fixture(scope="module")
def marijampole_2027():
    """Marijampolė's 2027 file, read, and its places as on 5 January."""
    file, result = parsed_2027("marijampole-household-2027.pdf", maatc.MARIJAMPOLE)
    data, warnings = on_5_january(file, "marijampole-household-2027.pdf", maatc.MARIJAMPOLE)
    return result, data, warnings


def test_marijampole_2027_reads_the_marks_of_its_edits(marijampole_2027):
    # "... Vyšnių g. PAKEITIMAS PRIDĖTA MARIJAMPOLĖS M.: Algimanto g., ..." and "PAKEITIMAS
    # NUIMTA MARIJAMPOLĖS M.: Algimanto g., ... MOKOLŲ SEN.: Mokolų k. (tik ...)": those streets
    # moved from one route to the other.
    result, data, warnings = marijampole_2027
    assert not any("PAKEITIMAS" in a.name.upper() for a in result.areas)
    names = {a.name for a in result.areas}
    added = next(n for n in names if n.startswith("MARIJAMPOLĖS M.: A. Tatarės g."))
    assert "Vyšnių g. MARIJAMPOLĖS M.: Algimanto g., K. Donelaičio g." in added
    assert any(n.startswith("MOKOLŲ SEN.: Mokolų k. (tik Mokyklos g.") for n in names)
    # As on 5 January, when the 2027 file is the schedule in force.
    assert not any("PAKEITIMAS" in w.upper() or "Mokolų k.: " in w for w in warnings)
    for waste in ("household", "packaging", "glass"):
        (algimanto,) = street_rows(data, "Marijampolė", waste, "Algimanto g.")
        assert row(data, algimanto)["name"] == added
        (mokyklos,) = street_rows(data, "Mokolai", waste, "Mokyklos g.")
        assert row(data, mokyklos)["name"].startswith("MOKOLŲ SEN.: Mokolų k.")
        # Vilkaviškio g., of which both routes have some houses, as it was in 2026: one more
        # choice next to each of the town's routes ("(nuo 16 iki 66A lyginiai)." ends the text).
        vilkaviskio = street_rows(data, "Marijampolė", waste, "Vilkaviškio g.")
        assert algimanto in vilkaviskio and len(vilkaviskio) > 2


def test_a_village_street_that_goes_on_from_the_town(marijampole_2027):
    # MOKOLŲ SEN.: "Skaisčiūnų k. (..., Tarpučių g. (nuo Ajerų g. iki A5), ...)" is some houses of
    # Skaisčiūnai's Tarpučių g., one more choice next to the town's route, whose "Tarpučių g.
    # (nuo Šermukšnių g. iki Ajerų g. ...)" goes on to Skaisčiūnai's Ajerų g. Read with its
    # bounds, as a town's street is, the street would have the Mokolai route only
    # (aratc._some_houses and Routes.section).
    _, data, _ = marijampole_2027
    for waste in ("household", "packaging", "glass"):
        rows = street_rows(data, "Skaisčiūnai", waste, "Tarpučių g.")
        assert sorted(row(data, r)["name"][:30] for r in rows) == [
            "MARIJAMPOLĖS M.: Šermukšnių g.",
            "MOKOLŲ SEN.: Bliūdžiškių k. Ka",
        ]


def test_sakiai_2027_some_houses_of_a_villages_street():
    # "Šakių m.: ... Aržuolupių k (Striūpų g. Tik nr. 64, 65, 67, 69, 71, 73)": one more choice
    # for Striūpų g., next to the route of the rest of Aržuolupiai.
    file, _ = parsed_2027("sakiai-household-2027.pdf", maatc.SAKIAI)
    data, warnings = on_5_january(file, "sakiai-household-2027.pdf", maatc.SAKIAI)
    assert not any("Tik nr." in w for w in warnings)
    rows = [
        row(data, r)["name"] for r in street_rows(data, "Aržuolupiai", "household", "Striūpų g.")
    ]
    assert sorted(name[:12] for name in rows) == ["Šakių m.: Be", "Šakių sen.: "]


@pytest.fixture(scope="module")
def sakiai_glass_2027():
    """Šakių r.'s 2027 glass file, its places as on 5 January."""
    file, _ = parsed_2027("sakiai-glass-2027.pdf", maatc.SAKIAI, "glass")
    return on_5_january(file, "sakiai-glass-2027.pdf", maatc.SAKIAI)


def test_sakiai_2027_glass_houses_with_their_flats(sakiai_glass_2027):
    # "Kudirkos Naumiesčio m.(..., Vytauto g.1, 2-3, 3, ..., 47-6, 47C, ...)", "Kudirkos
    # Naumiesčio m.Bažnyčios g.2, ..., Dariaus ir Girėno g.2, 3-1, 6, ...", "Šakių m. (...,
    # Vasario 16-osios g.2, ..., 37, 37-2, 41, 45, ...)": a house with its flat is one more
    # house of the street, as "3" is, not a street the town doesn't have.
    data, warnings = sakiai_glass_2027
    assert not [w for w in warnings if re.search(r": \d+[A-Z]?-\d+$", w)]
    whole = "Kudirkos Naumiesčio sen.: Kudirkos Naumiesčio m.(Baltkalnio g."
    for street, houses in (
        ("Vytauto g.", "Kudirkos Naumiesčio sen.: Kudirkos Naumiesčio m.(J. Bagdono g."),
        ("Dariaus ir Girėno g.", "Kudirkos Naumiesčio sen.: Kudirkos Naumiesčio m.Bažnyčios g."),
    ):
        names = [
            row(data, r)["name"] for r in street_rows(data, "Kudirkos Naumiestis", "glass", street)
        ]
        assert sorted(next(p for p in (whole, houses) if n.startswith(p)) for n in names) == sorted(
            [whole, houses]
        )


def test_sakiai_2027_glass_a_village_its_town_lists_as_a_street(sakiai_glass_2027):
    # "Lukšių sen.: Lepšių k., Lukšių mstl.(Beržų g., ..., Lukšių g., ...)": the town has no
    # Lukšių g.; the houses of its namesake Lukšiai k., which has no streets, get the route.
    data, warnings = sakiai_glass_2027
    # The only part of the file not read: Šakiai has no P. Cvirkos g.
    assert [w for w in warnings if w.startswith("not a settlement")] == [
        "not a settlement or a street: glass: Šakių m.: P. Cvirkos g."
    ]
    route = row(data, schedule_of(data, "Lukšiai", "glass", kind="k.")["area"])["name"]
    assert route.startswith("Lukšių sen.: Lepšių k., Lukšių mstl.(Beržų g.")
    # The town keeps the streets of each route: Lauciškių g. is its own, though Laučiškiai k.
    # has no streets either.
    (lauciskiu,) = street_rows(data, "Lukšiai", "glass", "Lauciškių g.", kind="mstl.")
    assert row(data, lauciskiu)["name"] == route
    assert "glass" not in place(data, "Laučiškiai").get("schedule", {})


def read_places(text, changed=None):
    """What maatc.Routes reads of one Šakių r. glass route: (settlement, type, its streets or
    None for all, some houses only) per place, and the parts it doesn't know. `changed`
    edits the register first."""
    found_in = registry("sakiai")
    if changed:
        changed({(s.genitive, s.abbr): s for s in found_in.settlements})
    reader = maatc.Routes(Index(found_in), maatc.SAKIAI.provider, defaultdict(dict))
    area = Area(kind="glass", name=text, district="Šakių r.", provider="sakiai")
    reader.prepare([area])
    clauses, _ = reader.clauses(area)
    labels = {street_key(t): t.label for s, _ in clauses for t in s.streets}
    places = sorted(
        (
            s.name,
            s.abbr,
            None if c.streets is None else sorted(labels[key] for key in c.streets),
            c.extra,
        )
        for s, c in clauses
    )
    return places, reader.unknown


@pytest.mark.parametrize(
    "text",
    [
        # In the town's bracket (SectionRoutes.spec) and after the town (aratc.Routes.section).
        "Kudirkos Naumiesčio sen.: Kudirkos Naumiesčio m.(Vytauto g.1, 2-3, 3, 47-6, 47C)",
        "Kudirkos Naumiesčio sen.: Kudirkos Naumiesčio m.Vytauto g.1, 2-3, 3, 47 - 6, 47C",
    ],
)
def test_a_house_with_its_flat_is_a_house_of_the_street(text):
    assert read_places(text) == ([("Kudirkos Naumiestis", "m.", ["Vytauto g."], True)], [])


def _street_of_its_own(places):
    town = places[("Lukšių", "mstl.")]
    town.streets = [*town.streets, Street(1, "Lukšių", "g.")]


def _village_elsewhere(places):
    places[("Lukšių", "k.")].district = "Sintautų"


@pytest.mark.parametrize(
    ("text", "changed", "places", "unknown"),
    [
        (
            "Lukšių sen.: Lukšių mstl.(Beržų g., Lukšių g.)",
            None,
            [("Lukšiai", "k.", None, False), ("Lukšiai", "mstl.", ["Beržų g."], False)],
            [],
        ),
        # Only the village's houses: none of the town's, but the streets after the bracket.
        ("Lukšių sen.: Lukšių mstl.(Lukšių g.)", None, [("Lukšiai", "k.", None, False)], []),
        (
            "Lukšių sen.: Lukšių mstl.(Lukšių g.), Parko g.",
            None,
            [("Lukšiai", "k.", None, False), ("Lukšiai", "mstl.", ["Parko g."], False)],
            [],
        ),
        # The house numbers after it are the village's, not the street's before it.
        (
            "Lukšių sen.: Lukšių mstl.(Beržų g., Lukšių g. 1, 3, Parko g.)",
            None,
            [("Lukšiai", "k.", None, False), ("Lukšiai", "mstl.", ["Beržų g.", "Parko g."], False)],
            [],
        ),
        # The town's own street of that name.
        (
            "Lukšių sen.: Lukšių mstl.(Lukšių g.)",
            _street_of_its_own,
            [("Lukšiai", "mstl.", ["Lukšių g."], False)],
            [],
        ),
        # Left out of the town's route; a village with streets of its own, or of another
        # eldership; another village's name; another type of street: the bracket's, unknown.
        (
            "Lukšių sen.: Lukšių mstl.(išskyrus Beržų g., Lukšių g.)",
            None,
            [("Lukšiai", "mstl.", None, False)],
            ["Lukšių mstl.: Lukšių g."],
        ),
        (
            "Lekėčių sen.: Lekėčių mstl.(Lekėčių g.)",
            None,
            [("Lekėčiai", "mstl.", None, False)],
            ["Lekėčių mstl.: Lekėčių g."],
        ),
        (
            "Lukšių sen.: Lukšių mstl.(Lukšių g.)",
            _village_elsewhere,
            [("Lukšiai", "mstl.", None, False)],
            ["Lukšių mstl.: Lukšių g."],
        ),
        (
            "Lukšių sen.: Lukšių mstl.(Beržų g., Kuprių g.)",
            None,
            [("Lukšiai", "mstl.", ["Beržų g."], False)],
            ["Lukšių mstl.: Kuprių g."],
        ),
        # A village's street named as the village itself: not the village again.
        (
            "Lukšių sen.: Kuprių k.(Kuprių g.)",
            None,
            [("Kupriai", "k.", None, False)],
            ["Kuprių k.: Kuprių g."],
        ),
        (
            "Lukšių sen.: Lukšių mstl.(Lukšių tak.)",
            None,
            [("Lukšiai", "mstl.", None, False)],
            ["Lukšių mstl.: Lukšių tak."],
        ),
    ],
)
def test_a_street_named_as_its_town_for_the_village_of_that_name(text, changed, places, unknown):
    assert read_places(text, changed) == (places, unknown)


def test_months_out_of_order_fail():
    months = "sausis vasaris balandis kovas gegužė birželis liepa".split()
    with pytest.raises(ValueError, match="months out of order"):
        maatc._header(["", "", *months], 2026, "x")
    in_order = "sausis vasaris kovas balandis gegužė birželis liepa".split()
    with pytest.raises(ValueError, match="columns"):
        maatc._header(["Grafikas", "Adresas", *in_order], 2026, "x")


# --- the places ----------------------------------------------------------------


def test_counts(parts):
    counts = {}
    for key, (_, data, warnings) in parts.items():
        stats = data["matching"]
        counts[key] = (
            stats["locations"],
            stats["household.single"] + stats["household.byStreet"],
            stats.get("household.ambiguous", 0),
            stats["household.none"],
            len(warnings),
        )
    assert counts == {
        "marijampole": (279, 265, 4, 10, 12),
        "vilkaviskis": (360, 357, 0, 3, 17),
        "kalvarija": (160, 133, 0, 27, 0),
        "kazluruda": (183, 144, 1, 38, 0),
        "sakiai": (507, 450, 9, 48, 7),
    }
    kinds = {key: sorted({a["kind"] for a in data["areas"]}) for key, (_, data, _) in parts.items()}
    assert set(map(tuple, kinds.values())) == {("food", "glass", "household", "packaging")}


@pytest.mark.parametrize(
    ("key", "name", "kind", "count", "first", "last"),
    [
        ("marijampole", "Šunskai", "mstl.", 27, "2026-01-01", "2026-12-31"),
        ("vilkaviskis", "Keturvalakiai", "mstl.", 26, "2026-01-14", "2026-12-30"),
        ("kalvarija", "Liubavas", "k.", 27, "2026-01-01", "2026-12-31"),
        ("kazluruda", "Jankai", "k.", 26, "2026-01-08", "2026-12-24"),
        ("sakiai", "Lekėčiai", "mstl.", 27, "2026-01-01", "2026-12-31"),
    ],
)
def test_a_village_of_each_municipality(parts, key, name, kind, count, first, last):
    _, data, _ = parts[key]
    dates = row(data, schedule_of(data, name, kind=kind)["area"])["dates"]
    assert (len(dates), dates[0], dates[-1]) == (count, first, last)


@pytest.mark.parametrize(
    ("key", "town", "street"),
    [
        ("marijampole", "Marijampolė", "R. Juknevičiaus g."),
        ("vilkaviskis", "Vilkaviškis", "Šaltinio g."),
        ("vilkaviskis", "Kybartai", "Putinų g."),
        ("kalvarija", "Kalvarija", "Artojų g."),
        ("kazluruda", "Kazlų Rūda", "Atžalyno g."),
        ("sakiai", "Šakiai", "Jaunystės 2-oji g."),
        ("sakiai", "Gelgaudiškis", "Obelų 2-oji g."),
    ],
)
def test_a_town_street_no_route_names_is_left_to_the_app(parts, key, town, street):
    _, data, _ = parts[key]
    assert street_rows(data, town, "household", street, kind="m.") is None
    # No street is "no pickup": nothing in the files says a street has none.
    for waste, schedule in place(data, town, "m.")["schedule"].items():
        assert all(schedule.get("streets", {}).values()), waste


def test_marijampole(parts):
    _, data, warnings = parts["marijampole"]
    # The town in another eldership's section: "MOKOLŲ SEN.: ... MARIJAMPOLĖS M.: Vytauto g.
    # (nuo Geležinkelio g. iki Vingio g.)", that part of the street.
    vytauto = street_rows(data, "Marijampolė", "household", "Vytauto g.")
    assert any(row(data, r)["name"].startswith("MOKOLŲ SEN.: Kumelionių k.") for r in vytauto)
    # "Panoramos g. (Liepynų k.)" in the town's list is Liepynai's street.
    liepynai = street_rows(data, "Liepynai", "household", "Panoramos g.")
    assert row(data, liepynai[0])["name"].startswith("MARIJAMPOLĖS M.: Fabriko g.")
    # Numbered streets of the gardens: "Šakališkių (nuo 1-oji iki 18-oji) g.", "Tylioji 1, 3,
    # 5, 7-oji g.".
    for street in ("Šakališkių 18-oji g.", "Tylioji 7-oji g."):
        rows = street_rows(data, "Marijampolė", "household", street)
        assert row(data, rows[0])["name"].startswith("MARIJAMPOLĖS M.(Šakališkių sodai)")
    # "Liudvinavo k. (tik Paparčio sodai)": the streets named after the gardens.
    gardens = street_rows(data, "Liudvinavas", "household", "Paparčio 23-oji g.")
    assert row(data, gardens[0])["name"].startswith("MARIJAMPOLĖS M.: Fabriko g.")
    assert row(data, schedule_of(data, "Liudvinavas", kind="k.")["area"])["name"].startswith(
        "LIUDVINAVO SEN.: Liudvinavo mstl."
    )
    # "Putriškių k." in Liudvinavo sen.'s section is Putriškiai of Patašinės sen., not
    # Petriškiai.
    putriskiai = row(data, schedule_of(data, "Putriškiai")["area"])
    assert putriskiai["name"].startswith("LIUDVINAVO SEN.: Narto k.")
    # Some houses of a village in another route: the app asks.
    assert len(schedule_of(data, "Balaikai")["candidates"]) == 2
    # Food waste of Triobiškiai of Patašinės sen., which has the streets, not of Liudvinavo sen.
    food = street_rows(data, "Triobiškiai", "food", "Krėvos g.", district="Patašinės")
    assert row(data, food[0])["name"].startswith("Marijampolės m. (Algirdo g.")
    assert "food" not in place(data, "Triobiškiai", district="Liudvinavo").get("schedule", {})
    assert "not a settlement or a street: household: Igliaukos sen.: Popojų k." in warnings


def test_vilkaviskis(parts):
    _, data, warnings = parts["vilkaviskis"]
    # "visa Klausučių seniūnija", "Pilviškių seniūnijos kaimai išskyrus ...": a fallback.
    whole = row(data, schedule_of(data, "Rumokai")["area"])
    assert whole["name"] == "KLAUSUČIŲ SEN.: visa Klausučių seniūnija"
    villages = row(data, schedule_of(data, "Alksnėnai", district="Pilviškių")["area"])
    assert villages["name"].startswith("PILVIŠKIŲ SEN.: Pilviškių seniūnijos kaimai")
    gabriske = row(data, schedule_of(data, "Gabriškė")["area"])
    assert gabriske["name"].startswith("PILVIŠKIŲ SEN.: Pilviškių mstl.")
    # Antupiai, of Gižų sen. ("visa Gižų seniūnija"), named in Keturvalakių sen.'s section.
    antupiai = row(data, schedule_of(data, "Antupiai")["area"])
    assert antupiai["name"].startswith("KETURVALAKIŲ SEN.: Antupių k.")
    # "PAVEJONIO SEN.:" is Pajevonio sen.
    pajevonys = row(data, schedule_of(data, "Ančlaukys")["area"])
    assert pajevonys["name"].startswith("PAVEJONIO SEN.: Ančlaukio k.")
    assert not any("PAVEJONIO" in w or "PAVEVONIO" in w for w in warnings)


def test_kalvarija_and_kazlu_ruda(parts):
    _, kalvarija, _ = parts["kalvarija"]
    # "Skersabalių II k.": the register has one Skersabaliai.
    assert schedule_of(kalvarija, "Skersabaliai")["area"]
    _, kazluruda, _ = parts["kazluruda"]
    # "KAZLŲ RŪDOS SEN.:", an eldership of two words.
    jure = row(kazluruda, schedule_of(kazluruda, "Jūrė", kind="mstl.")["area"])
    assert jure["name"] == "KAZLŲ RŪDOS SEN.: Jūrės mstl., Čečetų k."
    # "Limarkų k. (tik 4 ir 5)" and "(išskyrus 4 ir 5)": the app asks.
    assert len(schedule_of(kazluruda, "Limarkai")["candidates"]) == 2


def test_marijampole_a_street_where_another_streets_part_ends(parts):
    # "MOKOLŲ SEN.: ... MARIJAMPOLĖS M.: Vytauto g. (nuo Geležinkelio g. iki Vingio g.)": that
    # part of Vytauto g. No route names Vingio g. as a street of its own, so it has this route
    # (it had none: the app offered every route of the town).
    _, data, _ = parts["marijampole"]
    for waste in ("household", "packaging", "glass"):
        (only,) = street_rows(data, "Marijampolė", waste, "Vingio g.")
        assert row(data, only)["name"].startswith("MOKOLŲ SEN.: Kumelionių k.")
        # Vytauto g.: the three routes that name a part of it, not every route of the town.
        vytauto = street_rows(data, "Marijampolė", waste, "Vytauto g.")
        assert len(vytauto) == 3 and only in vytauto
        # Geležinkelio g., where that part starts, has the routes that name it.
        assert only not in street_rows(data, "Marijampolė", waste, "Geležinkelio g.")
    # "Tarpučių g. (nuo Šermukšnių g. iki Ajerų g. ir tik Tarpučių g. 70A).": Tarpučių g., not
    # also Tarpučių skg., which another route names.
    (lane,) = street_rows(data, "Marijampolė", "household", "Tarpučių skg.")
    assert row(data, lane)["name"].startswith("MARIJAMPOLĖS M.: A. Tatarės g.")


def test_kalvarija_a_street_where_another_streets_part_ends(parts):
    # "KALVARIJOS SEN.: ..., Santakos k. (tik Vienkiemių g. iki Vilties g.)": Vienkiemių g. up
    # to Vilties g. The town's route names Vilties g. itself ("Santakos k. (tik Žiedo g.,
    # Ramybės g., Vilties g., ...)"), so Vilties g. has that route only.
    _, kalvarija, _ = parts["kalvarija"]
    for waste in ("household", "packaging", "glass"):
        (only,) = street_rows(kalvarija, "Santaka", waste, "Vilties g.")
        assert row(kalvarija, only)["name"].startswith("KALVARIJOS M.:")
        vienkiemiu = street_rows(kalvarija, "Santaka", waste, "Vienkiemių g.")
        assert any(row(kalvarija, i)["name"].startswith("KALVARIJOS SEN.:") for i in vienkiemiu)


def test_sakiai(parts):
    _, data, warnings = parts["sakiai"]
    # "Kudirkos Naumiesčio sen.:", an eldership of two words; Ekonovus' packaging and glass.
    for waste in ("household", "packaging", "glass"):
        assert schedule_of(data, "Kudirkos Naumiestis", waste)
    town = row(data, schedule_of(data, "Kudirkos Naumiestis", "packaging")["area"])
    assert town["name"].startswith("Kudirkos Naumiesčio sen.: Kudirkos Naumiesčio m.")
    # "Bridžių VS." is the homestead.
    assert schedule_of(data, "Bridžiai", "packaging", kind="vs.")
    assert "not a settlement or a street: household: Šakių m.: Ramybės g." in warnings


# --- next year and the one folder ------------------------------------------------


def routes(year, *names):
    return ParseResult(
        [
            Area(
                "household",
                name,
                district="Kazlų Rūdos sav.",
                dates={date(year, 1, 14 + i)},
                provider="kazluruda",
            )
            for i, name in enumerate(names)
        ]
    )


def test_next_year_continues_routes_of_the_same_places():
    municipality = dataclasses.replace(maatc.KAZLU_RUDA, min_areas={})
    this_year = routes(2026, "KAZLŲ RŪDOS SEN.: Jūrės mstl., Čečetų k.", "JANKŲ SEN.: Jankų k.")
    next_year = routes(2027, "KAZLŲ RŪDOS SEN.: Čečetų k., Jūrės mstl.", "JANKŲ SEN.: Būdos k.")
    file = SourceFile("household", f"{UPLOADS}x.pdf", "x.pdf")
    warnings = maatc.tratc.combine(
        [(file, this_year), (file, next_year)],
        registry("kazluruda"),
        date(2026, 12, 20),
        municipality,
    )
    assert this_year.areas[0].dates == {date(2026, 1, 14), date(2027, 1, 14)}
    assert next_year.areas == []
    assert any("the 2027 route 'JANKŲ SEN.: Būdos k.'" in w for w in warnings)
    # Too few routes in next year's file fail now, not on 1 January.
    with pytest.raises(ValueError, match="only 1 household routes in the 2027 file"):
        maatc.tratc.combine(
            [(file, routes(2026, "JANKŲ SEN.: Jankų k.")), (file, routes(2027, "JANKŲ SEN."))],
            registry("kazluruda"),
            date(2026, 12, 20),
            maatc.KAZLU_RUDA,
        )


@pytest.mark.parametrize(
    ("key", "text", "numbers"),
    [
        # maatc's spellings: in a bracket with "tik", after "Tik nr.", after a comma.
        (
            "sakiai",
            "Šakių m.: Birutės g. (tik Nr. 64), V. Kudirkos g. (tik 11, 11A, 13)",
            {"Birutės g.": {"64"}, "V. Kudirkos g.": {"11", "11a", "13"}},
        ),
        (
            "sakiai",
            "Šakių m.: Beržų g. Šakių sen.: Aržuolupių k (Striūpų g. Tik nr. 64, 65, 67)",
            {"Striūpų g.": {"64", "65", "67"}},
        ),
        ("marijampole", "MARIJAMPOLĖS M.: Kalno g., 1-18, Algimanto g.", {"Kalno g.": {"1-18"}}),
        # aratc's: a range in a bracket, or after the street.
        (
            "marijampole",
            "MARIJAMPOLĖS M.: Vilkaviškio g. (nuo 16 iki 66A lyginiai).",
            {"Vilkaviškio g.": {"16..66a even"}},
        ),
        (
            "marijampole",
            "MARIJAMPOLĖS M.: Algimanto g., Vilkaviškio g. nuo 1 iki 36, Kalno g.",
            {"Vilkaviškio g.": {"1..36"}},
        ),
        # Written as numbers: a house with its flat, a hyphen after the street's type.
        (
            "sakiai",
            "Kudirkos Naumiesčio sen.: Kudirkos Naumiesčio m.(Vytauto g. 2-3, 1, 47 - 6)",
            {"Vytauto g.": {"1", "2-3", "47-6"}},
        ),
        (
            "sakiai",
            "Kudirkos Naumiesčio sen.: Kudirkos Naumiesčio m.Vytauto g.1, 2-3, 47 - 6, 47C",
            {"Vytauto g.": {"1", "2-3", "47-6", "47c"}},
        ),
    ],
)
def test_some_houses_of_a_street_keep_their_numbers(key, text, numbers):
    # For tratc.gained_places (SectionRoutes.numbering): the route reads as without them,
    # its warnings too.
    municipality = maatc.BY_PROVIDER[key]
    reader = maatc.Routes(Index(registry(key)), municipality.provider, defaultdict(dict))
    area = Area("household", text, district=municipality.label, provider=key)
    reader.prepare([area])
    plain, _ = reader.clauses(area)
    unknown = reader.unknown
    reader.numbering = True
    numbered, _ = reader.clauses(area)
    reader.numbering = False
    assert reader.unknown == unknown
    assert [(s, dataclasses.replace(c, numbers=frozenset())) for s, c in numbered] == plain
    assert not any(c.numbers for _, c in plain)
    labels = {street_key(t): t.label for s, _ in plain for t in s.streets}
    _, houses = maatc.tratc._readings(reader, area)
    assert not reader.numbering
    assert {labels[k]: v for found in houses.values() for k, v in found.items()} == numbers


def joined(key, this_year, next_year, kind="household"):
    """The dates each route of this year has in December, its 2027 route's joined
    (tratc.combine), by name."""
    municipality = dataclasses.replace(maatc.BY_PROVIDER[key], min_areas={})

    def read(year, names):
        return ParseResult(
            [
                Area(
                    kind,
                    name,
                    district=municipality.label,
                    dates={date(year, 1, 4 + i)},
                    provider=key,
                )
                for i, name in enumerate(names)
            ]
        )

    before, after = read(2026, this_year), read(2027, next_year)
    file = SourceFile(kind, f"{UPLOADS}x.pdf", "x.pdf")
    maatc.tratc.combine([(file, before), (file, after)], registry(key), DECEMBER, municipality)
    return {a.name: sorted(d.year for d in a.dates) for a in before.areas}


DECEMBER = date(2026, 12, 9)
SAKIU_M = "Šakių m.: Beržų g., Birutės g. (tik Nr. 64), V. Kudirkos g. (tik 11, 11A, 13)"


@pytest.mark.parametrize(
    ("houses", "continues"),
    [
        # Šakių r. 2027: the same houses. Written otherwise counts the same.
        ("Birutės g. (tik Nr. 64), V. Kudirkos g. (tik 11, 11A, 13)", True),
        ("Birutės g. (Nr. 64), V. Kudirkos g. (tik 13, 11 A, 11)", True),
        # More houses of the street, or all of it: each of this year's houses is on it.
        ("Birutės g. (tik Nr. 64, 66), V. Kudirkos g. (tik 11, 11A, 13)", True),
        ("Birutės g., V. Kudirkos g. (tik 11, 11A, 13)", True),
        # Another house, or one fewer: a house of this year's may be another route's from 1
        # January.
        ("Birutės g. (tik Nr. 66), V. Kudirkos g. (tik 11, 11A, 13)", False),
        ("Birutės g. (tik Nr. 64), V. Kudirkos g. (tik 11, 13)", False),
        ("Birutės g. (tik Nr. 64), V. Kudirkos g. (tik 11, 11B, 13)", False),
    ],
)
@pytest.mark.parametrize("gained", ["", ", Pievų g."])
def test_next_year_continues_a_route_with_the_same_houses_of_a_street(houses, continues, gained):
    # Next year's route has the same streets, or Pievų g. more.
    other = "Šakių m.: Žalgirio g."
    dates = joined("sakiai", [SAKIU_M, other], [f"Šakių m.: Beržų g., {houses}{gained}", other])
    assert dates[SAKIU_M] == ([2026, 2027] if continues else [2026])
    assert dates[other] == [2026, 2027]


def test_next_year_continues_routes_with_the_same_ranges_of_houses():
    # Marijampolė's 2027 file merges two town routes, each with one side of Vilkaviškio g.: both
    # go on. A side that changed waits.
    odd = "MARIJAMPOLĖS M.: A. Tatarės g., Vilkaviškio g. (nuo 7A iki 65 nelyginiai)"
    even = "MARIJAMPOLĖS M.: Algimanto g., Vilkaviškio g. (nuo 16 iki 66A lyginiai)."
    assert joined("marijampole", [odd, even], [f"{odd}, Kalno g. {even}"]) == {
        odd: [2026, 2027],
        even: [2026, 2027],
    }
    changed = odd.replace("nelyginiai", "lyginiai")
    assert joined("marijampole", [odd, even], [f"{changed}, Kalno g. {even}"]) == {
        odd: [2026],
        even: [2026, 2027],
    }


@pytest.mark.parametrize(
    ("key", "this_year", "next_year"),
    [
        # Next year's route has the even side only ("visi lyginiai"): the odd houses may be
        # another route's from 1 January.
        (
            "marijampole",
            "MARIJAMPOLĖS M.: Algimanto g., Vasaros g. (nuo Nr. 54 iki Nr. 186)",
            "MARIJAMPOLĖS M.: Algimanto g., Kalno g., "
            "Vasaros g. (nuo Nr. 54 iki Nr. 186 visi lyginiai)",
        ),
        # A stretch to a road ("iki A5") is no house 5.
        (
            "marijampole",
            "MOKOLŲ SEN.: Skaisčiūnų k. (Ajerų g., Tarpučių g. (nuo Ajerų g. iki A5))",
            "MOKOLŲ SEN.: Skaisčiūnų k. (Ajerų g., Tarpučių g. 5), Mokolų k.",
        ),
        # Birutės g.: house 64, and a stretch whose houses aren't known, in another part.
        (
            "sakiai",
            "Šakių m.: Beržų g., Birutės g. (tik Nr. 64), "
            "Šakių m. (Birutės g. (nuo Beržų g. iki Pievų g.))",
            "Šakių m.: Beržų g., Rasų g., Birutės g. (tik Nr. 64)",
        ),
    ],
)
def test_next_year_doesnt_continue_a_route_whose_houses_are_not_known(key, this_year, next_year):
    assert joined(key, [this_year], [next_year]) == {this_year: [2026]}


def test_next_year_continues_a_route_with_the_same_houses_and_flats():
    # "47-6" (house 47, flat 6: Šakių r. 2027 glass) is a house as any other: the route that
    # gained Pušų g. goes on; with another flat, it waits.
    route = "Kudirkos Naumiesčio sen.: Kudirkos Naumiesčio m.(Vytauto g.1, 2-3, 47-6)"
    same = "Kudirkos Naumiesčio sen.: Kudirkos Naumiesčio m.(Pušų g., Vytauto g. 2-3, 1, 47 - 6)"
    other = "Kudirkos Naumiesčio sen.: Kudirkos Naumiesčio m.(Pušų g., Vytauto g.1, 2-3, 47-7)"
    assert joined("sakiai", [route], [same], "glass") == {route: [2026, 2027]}
    assert joined("sakiai", [route], [other], "glass") == {route: [2026]}


def test_one_folder_for_the_five(parts, tmp_path):
    built = [
        (maatc.BY_PROVIDER[key].provider, {**data, "warnings": len(warnings)})
        for key, (_, data, warnings) in parts.items()
    ]
    dataset = merge_parts(built, maatc.PAGES)
    assert [p["id"] for p in dataset["providers"]] == list(REGISTRIES)
    (tmp_path / "maatc").mkdir()
    (tmp_path / "maatc" / "schedule.json").write_text(json.dumps(dataset), encoding="utf-8")
    assert status.main(["--site", str(tmp_path)]) == 0
    text = (tmp_path / "metrics.txt").read_text(encoding="utf-8")
    # A source each, by its provider; the places with a schedule.
    assert 'siuksliaveze_data_places{source="kalvarija"} 133' in text
    for key in REGISTRIES:
        assert f'siuksliaveze_data_areas{{source="{key}",kind="food"}}' in text


def test_a_municipality_that_fails_keeps_its_published_part(parts, tmp_path, monkeypatch):
    two = (maatc.KALVARIJA, maatc.KAZLU_RUDA)
    published = merge_parts(
        [
            (m.provider, {**parts[m.provider.id][1], "warnings": 0, "generatedAt": "2026-11-20"})
            for m in two
        ],
        maatc.PAGES,
    )

    def get(url, timeout=0):
        if url == maatc.KAZLU_RUDA.provider.url:
            raise OSError("HTTP Error 503: Service Unavailable")
        return serve(url)

    def blocked(*args):
        raise OSError("HTTP Error 403: Forbidden")

    monkeypatch.setattr(maatc, "MUNICIPALITIES", two)
    monkeypatch.setattr(maatc.http, "get", get)
    monkeypatch.setattr(maatc.address_register, "fetch", blocked)
    monkeypatch.setattr(maatc.address_points, "fetch", blocked)
    monkeypatch.setattr(build, "load_published", lambda url: lambda: published)
    assert maatc.main(["--out", str(tmp_path)]) == 0
    data = json.loads((tmp_path / "schedule.json").read_text(encoding="utf-8"))
    providers = {p["id"]: p["generatedAt"] for p in data["providers"]}
    assert providers["kazluruda"] == "2026-11-20" and providers["kalvarija"] > "2026-11-21"
    assert {a["provider"] for a in data["areas"]} == {"kalvarija", "kazluruda"}
    assert (tmp_path / "addresses.json").exists()
