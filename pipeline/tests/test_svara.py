# ruff: noqa: E501 (rows of the source file are long)
from collections import Counter
from dataclasses import replace
from datetime import date

import pytest

from schedule_pipeline import snapshot, svara
from schedule_pipeline.svara import Rule, parse_rule

TODAY = date(2026, 11, 16)  # a Monday

CSV = """\
Kauno r. sav.;Ringaudų sen.;Karkiškių k.;Ganyklų g.;2;52-MK-1;2026-11-25;kas 14 dienų;Mišrios komunalinės
Kauno r. sav.;Ringaudų sen.;Karkiškių k.;Ganyklų g.;10;52-MK-2;2026-11-11;kas 14 dienų;Mišrios komunalinės
Kauno r. sav.;Ringaudų sen.;Karkiškių k.;Ganyklų g.;2A;52-MK-3;2026-11-18;kas 14 dienų;Mišrios komunalinės
Kauno r. sav.;Ringaudų sen.;Karkiškių k.;Ganyklų g.;2;52-MA-1;2026-11-20;kas 7 dienas;Maistinės atliekos
Kauno r. sav.;;Karkiškių k.;Parko g. ;;52-MK-4;2026-11-25;kas 14 dienų;Mišrios komunalinės
Kauno r. sav.;Užliedžių sen.;Sausinės k.;Vanagynės g.;1;52-ZA-1;2027-04-20;kas 28 dienas, balandį, gegužę, birželį, liepą, rugpjūtį, rugsėjį, spalį, lapkritį;Žaliosios atliekos
Kauno r. sav.;Užliedžių sen.;Sausinės k.;Vanagynės g.;1;52-MA-2;2025-04-22;kas 14 dienų;Maistinės atliekos
Kauno r. sav.;Užliedžių sen.;Sausinės k.;Vanagynės g.;3;52-AT-1;2026-11-20;kas 7 dienas;Atliekų tvarkymas
Kauno r. sav.;Užliedžių sen.;Sausinės k.;Vanagynės g.;5;52-AZ-1;2026-11-20;kiekvieną mėnesio dieną, kiekvieną mėnesį, penktadienį;Antrinės žaliavos
Kauno m. sav.;Šančių sen.;Kauno m.;Švenčionių g.;16;MK-000002;2026-11-18;kas 14 dienų;Mišrios komunalinės
"""


def relax(monkeypatch, max_skipped=0.05):
    """Small test files are enough data."""
    monkeypatch.setattr(
        svara,
        "MUNICIPALITIES",
        tuple(replace(m, min_rows=1, min_addresses=1) for m in svara.MUNICIPALITIES),
    )
    monkeypatch.setattr(svara, "MAX_SKIPPED", max_skipped)


@pytest.fixture
def built(monkeypatch):
    relax(monkeypatch, max_skipped=0.5)
    return svara.build(("﻿" + CSV).encode("utf-8"), TODAY)


def test_parse_rule():
    assert parse_rule("kas 14 dienų") == Rule(14)
    assert parse_rule("kas 21 dieną") == Rule(21)
    assert parse_rule("kas 7 dienas") == Rule(7)
    assert parse_rule("kas 28 dienas, balandį, gegužę, lapkritį") == Rule(28, (4, 5, 11))
    assert parse_rule("kiekvieną mėnesio dieną, kiekvieną mėnesį, penktadienį") == Rule(7)
    # Several days a week, and one day a month (Kaišiadorių r.).
    assert parse_rule(
        "kiekvieną mėnesio dieną, kiekvieną mėnesį, pirmadienį, trečiadienį, penktadienį"
    ) == Rule(7, weekdays=(0, 2, 4))
    assert parse_rule(
        "kiekvieną mėnesio dieną, kiekvieną mėnesį, trečiąjį mėnesyje trečiadienį"
    ) == Rule(0, weekdays=(2,), nth=3)
    assert parse_rule("kas 14 dienų, kartais") is None
    assert parse_rule("kiekvieną mėnesio dieną, kiekvieną mėnesį, pirmadienį, kartais") is None
    assert parse_rule("30 mėnesio dieną, spalį") is None
    assert parse_rule("") is None


def test_only_the_district_and_understood_rows(built):
    dataset, files, warnings = built
    assert dataset["municipality"] == "Kauno r. sav."
    assert set(files) == {"ringaudu", "uzliedziu"}
    assert "Kauno m." not in str(files)
    assert any("Atliekų tvarkymas" in w for w in warnings)


def test_containers_on_the_same_days_share_a_schedule(built):
    dataset, files, _ = built
    areas = dataset["areas"]
    street = files["ringaudu"]["towns"]["Karkiškių k."]["Ganyklų g."]
    # Houses in the order people expect.
    assert list(street) == ["2", "2A", "10"]
    household = {
        house: [areas[i] for i in ids if areas[i]["kind"] == "household"]
        for house, ids in street.items()
    }
    # 11 and 25 November are two weeks apart: one schedule. 18 November is the other week.
    assert household["2"][0]["id"] == household["10"][0]["id"]
    assert household["2"][0]["id"] != household["2A"][0]["id"]
    assert household["2"][0]["dates"][:3] == ["2026-10-28", "2026-11-11", "2026-11-25"]
    # The same address has mixed and food waste.
    assert sorted(areas[i]["kind"] for i in street["2"]) == ["food", "household"]


def test_a_missing_eldership_comes_from_the_town(built):
    _, files, _ = built
    # No eldership, a trailing space in the street and no house number in the source row.
    assert list(files["ringaudu"]["towns"]["Karkiškių k."]["Parko g."]) == [""]


def test_paused_schedules_resume_on_their_next_date(built):
    dataset, _, _ = built
    green = next(a for a in dataset["areas"] if a["kind"] == "green")
    assert green["resumes"] == "2027-04-20"
    assert green["months"] == [4, 5, 6, 7, 8, 9, 10, 11]
    # Nothing in winter, although November is one of its months.
    assert green["dates"][0] == "2027-04-20"


def test_containers_without_an_upcoming_pickup_are_left_out(built):
    dataset, files, warnings = built
    house = files["uzliedziu"]["towns"]["Sausinės k."]["Vanagynės g."]["1"]
    assert [dataset["areas"][i]["kind"] for i in house] == ["green"]
    assert "1 food containers without an upcoming pickup left out" in warnings


def test_every_weekday_rule_is_weekly(built):
    dataset, _, _ = built
    packaging = next(a for a in dataset["areas"] if a["kind"] == "packaging")
    assert packaging["every"] == 7
    assert "2026-11-20" in packaging["dates"]


def test_ids_stay_the_same_the_next_day(monkeypatch):
    relax(monkeypatch, max_skipped=0.5)
    content = CSV.encode("utf-8")

    def ids(day):
        areas = svara.build(content, day)[0]["areas"]
        return {a["id"] for a in areas if a["kind"] == "household"}

    assert ids(TODAY) == ids(date(2026, 11, 17))


def test_too_little_data_fails():
    with pytest.raises(svara.ValidationError, match="only 9 rows"):
        svara.build(CSV.encode("utf-8"), TODAY)


def test_addresses_get_coordinates_from_the_register(built):
    from schedule_pipeline.addresses import AddressPoint
    from schedule_pipeline.registry import Registry, Settlement, Street

    _, files, _ = built
    registry = Registry(
        [
            Settlement(
                1, "Karkiškės", "Karkiškių", "k.", "Ringaudų", [Street(10, "Ganyklų", "g.")]
            ),
            Settlement(
                2, "Sausinė", "Sausinės", "k.", "Užliedžių", [Street(20, "Vanagynės", "g.")]
            ),
        ]
    )
    points = [
        AddressPoint(1, 10, "2", 54.85, 23.75),
        AddressPoint(1, 10, "2A", 54.851, 23.751),
        AddressPoint(2, 20, "1", 54.95, 23.85),
    ]
    table, missing = svara.locate_table(files, registry, points, "now")
    assert table["places"] == [
        ["ringaudu", "Ringaudų sen.", "Karkiškių k.", "Ganyklų g."],
        ["uzliedziu", "Užliedžių sen.", "Sausinės k.", "Vanagynės g."],
    ]
    assert table["points"] == [
        [5485000, 2375000, 0, "2"],
        [5485100, 2375100, 0, "2A"],
        [5495000, 2385000, 1, "1"],
    ]
    # Ganyklų g. 10, Parko g. (no number) and Vanagynės g. 5 aren't in this register.
    assert missing == 3


# Spellings of one place, as Kauno švara's file has them (2026-11). Each row: eldership, town,
# street, house, waste type.
SPELLINGS = [
    ("Akademijos sen.", "Akademijos mstl.", "Forto g.", "8", "Maistinės atliekos"),
    ("Akademijos sen.", "Akademijos mstl.", "Forto g.", "8-1", "Mišrios komunalinės"),
    ("Akademijos sen.", "Akademijos mstl.", "Forto g.", "8-2", "Mišrios komunalinės"),
    ("Akademijos sen.", "Akademijos mstl.", "Vynuogyno g.", "9", "Mišrios komunalinės"),
    ("Akademijos sen.", "Akademijos mstl.", "Vynuogyno g.", "11", "Mišrios komunalinės"),
    ("Akademijos sen.", "Akademijos mstl.", "Vynuogyno", "13", "Mišrios komunalinės"),
    ("Akademijos sen.", "Akademija", "Vynuogyno g.", "9", "Žaliosios atliekos"),
    ("Akademijos sen.", "Akademijos mstl.", "S. Žukausko g.", "1", "Mišrios komunalinės"),
    ("Akademijos sen.", "Akademijos mstl.", "S. Žukausko g.", "3", "Mišrios komunalinės"),
    ("Akademijos sen.", "Akademijos mstl.", "Silvestro Žukausko g.", "5", "Mišrios komunalinės"),
    ("Akademijos sen.", "Akademijos mstl.", "Darbininkų g.", "1", "Mišrios komunalinės"),
    ("Akademijos sen.", "Akademijos mstl.", "Darbininkų skg.", "1", "Mišrios komunalinės"),
    ("Akademijos sen.", "Akademijos mstl.", "Kadagių g.", "3A", "Mišrios komunalinės"),
    ("Akademijos sen.", "Akademijos mstl.", "Kadagių g.", "3a", "Maistinės atliekos"),
    # Not in the register: merged only by name.
    ("Akademijos sen.", "Akademijos mstl.", "Kaštonų g.", "1", "Mišrios komunalinės"),
    ("Akademijos sen.", "Akademijos mstl.", "Kaštonų g.", "2", "Mišrios komunalinės"),
    ("Akademijos sen.", "Akademijos mstl.", "Kaštonų g", "4", "Mišrios komunalinės"),
    ("Akademijos sen.", "Akademijos mstl.", "Beržų g.", "1", "Mišrios komunalinės"),
    ("Akademijos sen.", "Akademijos mstl.", "Beržų al.", "1", "Mišrios komunalinės"),
    ("Akademijos sen.", "Akademijos mstl.", "Beržų", "2", "Mišrios komunalinės"),
    # Under the wrong eldership: Domeikavos k. is in Domeikavos sen.
    ("Vandžiogalos sen.", "Domeikavos k.", "Rugio g.", "1", "Mišrios komunalinės"),
    ("Domeikavos sen.", "Domeikavos k.", "Rugio g.", "2", "Mišrios komunalinės"),
    # Two settlements of that name: stays where it is.
    ("Domeikavos sen.", "Jonučių k.", "Bičiulių g.", "1", "Mišrios komunalinės"),
]
REGISTRY_FOR_SPELLINGS = [
    (1, "Akademija", "Akademijos", "mstl.", "Akademijos", [
        (11, "Forto", "g."),
        (12, "Vynuogyno", "g."),
        (13, "Silvestro Žukausko", "g."),
        (14, "Darbininkų", "g."),
        (15, "Darbininkų", "skg."),
        (16, "Kadagių", "g."),
    ]),
    (2, "Domeikava", "Domeikavos", "k.", "Domeikavos", [(21, "Rugio", "g.")]),
    (3, "Jonučiai", "Jonučių", "k.", "Alšėnų", [(31, "Bičiulių", "g.")]),
    (4, "Jonučiai", "Jonučių", "k.", "Garliavos apylinkių", [(41, "Bičiulių", "g.")]),
]  # fmt: skip


def build_spellings(monkeypatch, registry=True):
    from schedule_pipeline.registry import Registry, Settlement, Street

    relax(monkeypatch)
    frequency = {"Maistinės atliekos": "kas 7 dienas"}
    rows = [
        f"Kauno r. sav.;{e};{t};{s};{h};C-{n};2026-11-20;{frequency.get(w, 'kas 14 dienų')};{w}"
        for n, (e, t, s, h, w) in enumerate(SPELLINGS)
    ]
    settlements = [
        Settlement(code, name, genitive, abbr, district, [Street(*s) for s in streets])
        for code, name, genitive, abbr, district, streets in REGISTRY_FOR_SPELLINGS
    ]
    return svara.build(
        "\n".join(rows).encode("utf-8"), TODAY, {"kauno": Registry(settlements)} if registry else {}
    )


def kinds(dataset, ids):
    return sorted(dataset["areas"][i]["kind"] for i in ids)


def test_a_town_written_two_ways_is_listed_once(monkeypatch):
    dataset, files, _ = build_spellings(monkeypatch)
    akademija = next(e for e in dataset["elderships"] if e["name"] == "Akademijos sen.")
    assert akademija["towns"] == ["Akademijos mstl."]
    # The one "Akademija" row had only a green waste bin of Vynuogyno g. 9; now it is one
    # address with everything the town has there.
    town = files["akademijos"]["towns"]["Akademijos mstl."]
    assert kinds(dataset, town["Vynuogyno g."]["9"]) == ["green", "household"]
    assert "Forto g." in town
    # Phones that saved "Akademija" find their address again.
    aliases = files["akademijos"]["aliases"]
    assert aliases["Akademija"]["Vynuogyno g."]["9"] == [
        "akademijos",
        "Akademijos mstl.",
        "Vynuogyno g.",
        "9",
    ]
    assert dataset["stats"]["merged"]["towns"] == 1


def test_street_spellings_with_one_register_code_are_merged(monkeypatch):
    dataset, files, _ = build_spellings(monkeypatch)
    town = files["akademijos"]["towns"]["Akademijos mstl."]
    # The spelling with the most addresses stays, not the register's full name.
    assert list(town["S. Žukausko g."]) == ["1", "3", "5"]
    assert "Silvestro Žukausko g." not in town
    assert list(town["Vynuogyno g."]) == ["9", "11", "13"]
    assert "Vynuogyno" not in town
    aliases = files["akademijos"]["aliases"]["Akademijos mstl."]
    assert aliases["Silvestro Žukausko g."]["5"][2:] == ["S. Žukausko g.", "5"]
    assert aliases["Vynuogyno"]["13"][2:] == ["Vynuogyno g.", "13"]
    # "3a" and "3A" are one house.
    assert list(town["Kadagių g."]) == ["3A"]
    assert kinds(dataset, town["Kadagių g."]["3A"]) == ["food", "household"]


def test_streets_of_different_types_stay_apart(monkeypatch):
    for registry in (True, False):
        _, files, _ = build_spellings(monkeypatch, registry)
        town = files["akademijos"]["towns"]["Akademijos mstl."]
        assert {"Darbininkų g.", "Darbininkų skg."} <= set(town)
        # Not in the register: "Beržų" could be either of them, so it stays as it is.
        assert {"Beržų g.", "Beržų al.", "Beržų"} <= set(town)


def test_streets_not_in_the_register_merge_by_name(monkeypatch):
    for registry in (True, False):
        _, files, _ = build_spellings(monkeypatch, registry)
        town = files["akademijos"]["towns"]["Akademijos mstl."]
        assert list(town["Kaštonų g."]) == ["1", "2", "4"]
        assert "Kaštonų g" not in town


def test_without_the_register_only_names_are_merged(monkeypatch):
    dataset, files, _ = build_spellings(monkeypatch, registry=False)
    akademija = next(e for e in dataset["elderships"] if e["name"] == "Akademijos sen.")
    assert akademija["towns"] == ["Akademija", "Akademijos mstl."]
    town = files["akademijos"]["towns"]["Akademijos mstl."]
    assert {"S. Žukausko g.", "Silvestro Žukausko g."} <= set(town)
    assert list(town["Vynuogyno g."]) == ["9", "11", "13"]


def test_a_town_moves_to_its_eldership_only_if_certain(monkeypatch):
    dataset, files, _ = build_spellings(monkeypatch)
    assert list(files["domeikavos"]["towns"]["Domeikavos k."]["Rugio g."]) == ["1", "2"]
    # Its old place keeps the alias, though no town is listed there any more.
    assert files["vandziogalos"]["towns"] == {}
    assert files["vandziogalos"]["aliases"]["Domeikavos k."]["Rugio g."]["1"] == [
        "domeikavos",
        "Domeikavos k.",
        "Rugio g.",
        "1",
    ]
    vandziogala = next(e for e in dataset["elderships"] if e["name"] == "Vandžiogalos sen.")
    assert vandziogala["towns"] == []
    # Two Jonučiai elsewhere, none in Domeikavos sen.: left where it is, and counted.
    assert "Jonučių k." in files["domeikavos"]["towns"]
    merged = dataset["stats"]["merged"]
    assert (merged["townsMovedToTheirEldership"], merged["townsInAnotherEldership"]) == (1, 1)


def test_every_house_number_gets_the_waste_types_of_its_building(monkeypatch):
    dataset, files, warnings = build_spellings(monkeypatch)
    forto = files["akademijos"]["towns"]["Akademijos mstl."]["Forto g."]
    # The food bin was listed under 8, the mixed waste bins under 8-1 and 8-2.
    for house in ("8", "8-1", "8-2"):
        assert kinds(dataset, forto[house]) == ["food", "household"]
    assert dataset["stats"]["merged"]["filledFromBuilding"] == 3
    # Counted in the stats, not as warnings.
    assert not any("merged" in w for w in warnings)


def test_fill_buildings_keeps_what_a_house_number_has():
    index = {
        "E": {
            "T": {
                "S": {
                    "8": {"food-a"},
                    "8-1": {"mixed-a"},
                    "8-2": {"mixed-a"},
                    "8-3": {"mixed-b", "food-b"},
                    "10-1": {"mixed-a"},
                    "10-2": {"mixed-b"},
                    "12": {"mixed-a"},
                }
            }
        }
    }
    kind_of = {"food-a": "food", "food-b": "food", "mixed-a": "household", "mixed-b": "household"}
    assert svara.fill_buildings(index, kind_of) == 3
    houses = index["E"]["T"]["S"]
    # 8 has no mixed waste of its own: it gets what most of its flats have.
    assert houses["8"] == {"food-a", "mixed-a"}
    # Food comes from the house; a flat that has its own keeps it.
    assert houses["8-1"] == houses["8-2"] == {"food-a", "mixed-a"}
    assert houses["8-3"] == {"mixed-b", "food-b"}
    # Without the house and without a majority, nothing is added to what they have.
    assert houses["10-1"] == {"mixed-a"}
    assert houses["10-2"] == {"mixed-b"}
    assert houses["12"] == {"mixed-a"}


def test_towns_get_their_register_name_for_the_search(monkeypatch):
    dataset, _, _ = build_spellings(monkeypatch)
    names = {e["name"]: e.get("registerNames") for e in dataset["elderships"]}
    # People type "Akademija"; the file writes the genitive and the type.
    assert names["Akademijos sen."] == {"Akademijos mstl.": "Akademija"}
    # Jonučiai isn't in Domeikavos sen.: both Jonučiai of the district have that name.
    assert names["Domeikavos sen."] == {"Domeikavos k.": "Domeikava", "Jonučių k.": "Jonučiai"}
    # No towns, no names; the list of towns stays as it was.
    assert names["Vandžiogalos sen."] is None
    assert next(e for e in dataset["elderships"] if e["name"] == "Akademijos sen.")["towns"] == [
        "Akademijos mstl."
    ]


def test_register_names_only_where_they_are_certain_and_differ():
    from schedule_pipeline.registry import Registry, Settlement

    registry = Registry(
        [
            Settlement(1, "Akademija", "Akademijos", "mstl.", "Akademijos"),
            Settlement(2, "Babtai", "Babtų", "mstl.", "Babtų"),
            Settlement(3, "Babtai", "Babtų", "k.", "Babtų"),
            # Two names with one genitive, both outside the town's eldership.
            Settlement(4, "Pagiriai", "Pagirių", "k.", "Kulautuvos"),
            Settlement(5, "Pagirys", "Pagirių", "k.", "Zapyškio"),
            Settlement(6, "Pagiriai", "Pagirių", "k.", "Babtų"),
        ]
    )
    index = {
        "Akademijos sen.": {"Akademija": {}, "Kauno raj.": {}},
        "Babtų sen.": {"Babtų mstl.": {}, "Babtų k.": {}, "Pagirių k.": {}},
        "Lapių sen.": {"Pagirių k.": {}},
    }
    assert svara.register_names(index, registry) == {
        # "Akademija" is the register's name already; "Kauno raj." is no settlement.
        "Babtų sen.": {"Babtų mstl.": "Babtai", "Babtų k.": "Babtai", "Pagirių k.": "Pagiriai"},
        # Not in Lapių sen., and the district has a Pagiriai and a Pagirys: no name.
    }
    assert svara.register_names(index, None) == {}


def test_without_the_register_no_names_are_published(monkeypatch):
    dataset, _, _ = build_spellings(monkeypatch, registry=False)
    assert not any("registerNames" in e for e in dataset["elderships"])


# Rows of the other municipalities, as the file had them (2026-11-21; Kauno švara's container
# numbers). Kaišiadorių r. was written two ways, and a few rows had it as their eldership.
KAISIADORYS = """\
Kaišiadorių r. sav.;Kaišiadorių miesto sen.;Kaišiadorių m.;Beržyno g.;23;49-MK-000002;2026-12-03;kas 14 dienų;Mišrios komunalinės
Kaišiadorių r. sav.;Kaišiadorių miesto sen.;Kaišiadorių m.;Laisvės g.;6;49-MK-000003;2026-12-03;kas 14 dienų;Mišrios komunalinės
Kaišiadorių rajono sav.;Kaišiadorių rajono sav.;Kaišiadorių m.;Dobilų g.;5;49-MK-009927;2026-12-03;kas 14 dienų;Mišrios komunalinės
Kaišiadorių rajono sav.;Paparčių sen.;Neravų k.;Ąžuolo g.;8;49-MK-000288;2026-12-01;kas 28 dienas;Mišrios komunalinės
Kaišiadorių r. sav.;Žiežmarių apylinkės sen.;Stasiūnų k.;Ateities g.;6;MK-000986;2026-12-01;kiekvieną mėnesio dieną, kiekvieną mėnesį, pirmąjį mėnesyje antradienį;Mišrios komunalinės
Kaišiadorių r. sav.;Žiežmarių apylinkės sen.;Stasiūnų k.;Ateities g.;6;MK-000986;2026-12-18;kiekvieną mėnesio dieną, kiekvieną mėnesį, trečiąjį mėnesyje penktadienį;Mišrios komunalinės
Kaišiadorių r. sav.;Rumšiškių sen.;Rusonių k.;Topolių g.;26;49-MK-000101;2026-12-02;kiekvieną mėnesio dieną, kiekvieną mėnesį, pirmąjį mėnesyje trečiadienį;Mišrios komunalinės
Kaišiadorių r. sav.;Kaišiadorių miesto sen.;Kaišiadorių m.;Gedimino g.;92;49-MK-003602;2026-11-23;kiekvieną mėnesio dieną, kiekvieną mėnesį, pirmadienį, trečiadienį, penktadienį;Mišrios komunalinės
"""
ALYTAUS_RATC = """\
Prienų r. sav.;Jiezno sen.;Jiezno m.;Vytauto g.;1;PR-1;2026-11-26;kas 14 dienų;Mišrios komunalinės
Birštono sav.;Birštono sen.;Birštono m.;Jaunimo g.;2;BI-1;2026-11-26;kas 14 dienų;Mišrios komunalinės
Druskininkų sav.;Leipalingio sen.;Leipalingio mstl.;Ežero g.;3;DR-1;2026-11-26;kas 14 dienų;Mišrios komunalinės
"""
NOVEMBER_21 = date(2026, 11, 21)
# A second municipality of the file, published with Kauno r., as Kaišiadorių r. was until its
# operator changed in November 2026 (svara.FROM_KAISIADORIU_PASLAUGOS): the tests of reading
# several municipalities read its rows of then.
KAISIADORIU_R = svara.Municipality(
    "Kaišiadorių r.",
    "kaisiadorys",
    ("Kaišiadorių r. sav.", "Kaišiadorių rajono sav."),
    min_rows=4_000,
    min_addresses=3_500,
    registry_file=snapshot.KAISIADORIU_REGISTRY_FILE,
    addresses_file=snapshot.KAISIADORIU_ADDRESSES_FILE,
)


def with_kaisiadorys(monkeypatch):
    monkeypatch.setattr(svara, "MUNICIPALITIES", (*svara.MUNICIPALITIES, KAISIADORIU_R))


def build_all(monkeypatch, csv=CSV + KAISIADORYS + ALYTAUS_RATC, registries=None, both=True):
    if both:
        with_kaisiadorys(monkeypatch)
    relax(monkeypatch, max_skipped=0.5)
    return svara.build(csv.encode("utf-8"), NOVEMBER_21, registries)


def test_kaisiadorys_is_never_read_here(monkeypatch):
    # Kaišiadorių paslaugos empties its containers since 16 November 2026, read by
    # schedule_pipeline.kaisiadorys: rows of it here would give its addresses two sources.
    read = {name for m in svara.MUNICIPALITIES for name in m.spellings}
    assert not read & svara.FROM_KAISIADORIU_PASLAUGOS
    assert [m.id for m in svara.MUNICIPALITIES] == ["kauno"]
    relax(monkeypatch, max_skipped=0.5)
    dataset, files, warnings = svara.build((CSV + KAISIADORYS).encode("utf-8"), NOVEMBER_21)
    assert "otherMunicipalities" not in dataset
    assert set(files) == {"ringaudu", "uzliedziu"}
    assert not [w for w in warnings if "Kaišiadorių" in w]


def dates_of(dataset, ids):
    return sorted({d for i in ids for d in dataset["areas"][i]["dates"]})


def test_another_municipality_is_published_with_kauno_r(monkeypatch):
    dataset, files, warnings = build_all(monkeypatch)
    kaisiadorys = [e for e in dataset["elderships"] if e.get("municipality") == "Kaišiadorių r."]
    assert [e["name"] for e in kaisiadorys] == [
        "Kaišiadorių miesto sen.",
        "Paparčių sen.",
        "Rumšiškių sen.",
        "Žiežmarių apylinkės sen.",
    ]
    # Kauno r. elderships say nothing: apps that don't know the field take them as they are.
    assert {e["name"] for e in dataset["elderships"] if "municipality" not in e} == {
        "Ringaudų sen.",
        "Užliedžių sen.",
    }
    street = files["kaisiadoriu-miesto"]["towns"]["Kaišiadorių m."]["Beržyno g."]
    assert dates_of(dataset, street["23"])[2:5] == ["2026-11-19", "2026-12-03", "2026-12-17"]
    # A row with the municipality as its eldership: the eldership of its town.
    assert "Dobilų g." in files["kaisiadoriu-miesto"]["towns"]["Kaišiadorių m."]
    # Monitoring counts it apart (status.py); Kauno r.'s own numbers stay at the top.
    assert dataset["otherMunicipalities"] == [
        {
            "id": "kaisiadorys",
            "name": "Kaišiadorių r.",
            "stats": {
                "rows": 8,
                "addresses": 7,
                "towns": 4,
                "areas": {"household": 8},
                "merged": dict.fromkeys(
                    [
                        "towns",
                        "streets",
                        "houses",
                        "townsMovedToTheirEldership",
                        "townsInAnotherEldership",
                        "aliases",
                        "filledFromBuilding",
                    ],
                    0,
                ),
            },
            "warnings": 0,
            "warningTexts": [],
        }
    ]
    assert dataset["stats"]["rows"] == 9
    assert not [w for w in warnings if w.startswith("Kaišiadorių r.")]


def test_the_warnings_are_published_with_their_count(monkeypatch):
    # For monitoring: status.py compares the texts with pipeline/known-warnings.json.
    other = "Kaišiadorių r. sav.;Paparčių sen.;Neravų k.;Ąžuolo g.;9;49-AT-1;2026-12-01;kas 7 dienas;Atliekų tvarkymas\n"
    dataset, _, warnings = build_all(monkeypatch, csv=CSV + KAISIADORYS + other)
    assert dataset["warnings"] == len(dataset["warningTexts"]) > 0
    assert any("Atliekų tvarkymas" in w for w in dataset["warningTexts"])
    (kaisiadorys,) = dataset["otherMunicipalities"]
    assert kaisiadorys["warningTexts"] == ["1 rows skipped: waste type „Atliekų tvarkymas“"]
    assert kaisiadorys["warnings"] == 1
    # build() returns them all, the other municipalities' with their name.
    named = [f"Kaišiadorių r.: {w}" for w in kaisiadorys["warningTexts"]]
    assert warnings == dataset["warningTexts"] + named


def test_kauno_r_stays_as_it_was_alone(monkeypatch):
    alone, alone_files, _ = build_all(monkeypatch, csv=CSV, both=False)
    both, both_files, _ = build_all(monkeypatch)
    assert "otherMunicipalities" not in alone
    # Same file names and contents, schedules at the same positions, the same numbers.
    for name, data in alone_files.items():
        assert both_files[name] == data
    assert both["areas"][: len(alone["areas"])] == alone["areas"]
    assert [e for e in both["elderships"] if "municipality" not in e] == alone["elderships"]
    for key in ("municipality", "stats", "warnings", "warningTexts"):
        assert both[key] == alone[key]


def test_alytaus_ratc_municipalities_are_never_read(monkeypatch):
    # Their schedules come from Alytaus RATC; reading them here too would give their addresses
    # two sources.
    read = {name for m in svara.MUNICIPALITIES for name in m.spellings}
    assert not read & svara.FROM_ALYTAUS_RATC
    dataset, files, _ = build_all(monkeypatch)
    text = str(dataset) + str(files)
    for place in ("Jiezno", "Birštono", "Leipalingio"):
        assert place not in text


def test_a_municipality_that_cant_be_read_fails_the_build(monkeypatch, tmp_path, capsys, on_day):
    # Not published without it: the daily job keeps yesterday's files, its addresses with them,
    # so a municipality published yesterday never silently vanishes from the site.
    relax(monkeypatch, max_skipped=0.5)
    (kauno,) = svara.MUNICIPALITIES
    monkeypatch.setattr(svara, "MUNICIPALITIES", (kauno, replace(KAISIADORIU_R, min_rows=100)))
    with pytest.raises(svara.ValidationError, match="only 8 rows for Kaišiadorių r."):
        svara.build((CSV + KAISIADORYS).encode("utf-8"), NOVEMBER_21)
    source = tmp_path / "svara.csv"
    source.write_text(CSV + KAISIADORYS, encoding="utf-8")
    out = tmp_path / "kauno-r"
    on_day(NOVEMBER_21)  # months later the file's next dates are long past: no addresses
    assert svara.main(["--out", str(out), "--csv", str(source)]) == 1
    assert not out.exists()
    assert "only 8 rows for Kaišiadorių r." in capsys.readouterr().err


def test_one_day_of_the_month(monkeypatch):
    dataset, files, _ = build_all(monkeypatch)
    house = files["rumsiskiu"]["towns"]["Rusonių k."]["Topolių g."]["26"]
    (area,) = (dataset["areas"][i] for i in house)
    # The first Wednesday of every month.
    assert area["dates"][:4] == ["2026-11-04", "2026-12-02", "2027-01-06", "2027-02-03"]
    assert (area["nth"], area["weekday"]) == (1, 2)
    assert "every" not in area
    # One container emptied on the first Tuesday and the third Friday: both are pickups.
    stasiunai = files["ziezmariu-apylinkes"]["towns"]["Stasiūnų k."]["Ateities g."]["6"]
    assert dates_of(dataset, stasiunai)[2:6] == [
        "2026-12-01",
        "2026-12-18",
        "2027-01-05",
        "2027-01-15",
    ]


def test_several_days_a_week(monkeypatch):
    dataset, files, _ = build_all(monkeypatch)
    house = files["kaisiadoriu-miesto"]["towns"]["Kaišiadorių m."]["Gedimino g."]["92"]
    # Monday, Wednesday and Friday: a weekly schedule each, shared with other containers.
    assert len(house) == 3
    assert all(dataset["areas"][i]["every"] == 7 for i in house)
    assert [d for d in dates_of(dataset, house) if "2026-11-23" <= d <= "2026-11-29"] == [
        "2026-11-23",
        "2026-11-25",
        "2026-11-27",
    ]


def test_a_next_date_the_rule_doesnt_have_is_not_used(monkeypatch):
    # 9 December is the second Wednesday.
    row = "Kaišiadorių r. sav.;Rumšiškių sen.;Rusonių k.;Topolių g.;28;C-1;2026-12-09;kiekvieną mėnesio dieną, kiekvieną mėnesį, pirmąjį mėnesyje trečiadienį;Mišrios komunalinės\n"
    _, files, warnings = build_all(monkeypatch, csv=CSV + KAISIADORYS + row)
    assert "28" not in files["rumsiskiu"]["towns"]["Rusonių k."]["Topolių g."]
    assert any(w.startswith("Kaišiadorių r.: 1 rows skipped: frequency") for w in warnings)


def test_a_town_written_with_its_former_type(monkeypatch):
    from schedule_pipeline.registry import Registry, Settlement, Street

    # The register has the town Žiežmariai (its own eldership), and a village and a homestead
    # of that name in Žiežmarių apylinkės sen.
    registry = Registry(
        [
            Settlement(1, "Žiežmariai", "Žiežmarių", "m.", "Žiežmarių", [
                Street(11, "Vytauto", "g."),
                Street(12, "Kauno", "g."),
                Street(13, "Tvenkinių", "aklg."),
            ]),
            Settlement(2, "Žiežmariai", "Žiežmarių", "k.", "Žiežmarių apylinkės", [
                Street(21, "Linų", "g."),
            ]),
            Settlement(3, "Žiežmariai", "Žiežmarių", "vs.", "Žiežmarių apylinkės"),
        ]
    )  # fmt: skip

    def row(eldership, town, street, house):
        return f"Kaišiadorių r. sav.;{eldership};{town};{street};{house};C;2026-12-03;kas 14 dienų;Mišrios komunalinės\n"

    # Most of the town is "Žiežmarių mstl." under the eldership around it, with one house of
    # a street the town doesn't have.
    rows = [
        row("Žiežmarių apylinkės sen.", "Žiežmarių mstl.", "Vytauto g.", n) for n in range(1, 10)
    ]
    rows.append(row("Žiežmarių apylinkės sen.", "Žiežmarių mstl.", "Tvenkinių akl. g.", 1))
    rows.append(row("Žiežmarių apylinkės sen.", "Žiežmarių mstl.", "Linų g.", 1))
    rows.append(row("Žiežmarių sen.", "Žiežmarių m.", "Kauno g.", 2))
    dataset, files, _ = build_all(
        monkeypatch, csv=CSV + "".join(rows), registries={"kaisiadorys": registry}
    )
    # One town, in its own eldership, found by its name in the register.
    entry = next(e for e in dataset["elderships"] if e["name"] == "Žiežmarių sen.")
    assert entry["towns"] == ["Žiežmarių mstl."]
    assert entry["registerNames"] == {"Žiežmarių mstl.": "Žiežmariai"}
    town = files["ziezmariu"]["towns"]["Žiežmarių mstl."]
    assert list(town) == ["Kauno g.", "Linų g.", "Tvenkinių akl. g.", "Vytauto g."]
    assert files["ziezmariu"]["aliases"]["Žiežmarių m."]["Kauno g."]["2"][1] == "Žiežmarių mstl."
    stats = dataset["otherMunicipalities"][0]["stats"]["merged"]
    assert (stats["towns"], stats["townsMovedToTheirEldership"]) == (1, 1)


def test_streets_with_two_types():
    from schedule_pipeline.registry import Settlement, Street

    assert svara.split_type("Liepų al. g.", svara.STREET_TYPES) == ("liepu", "al.")
    assert svara.split_type("Tvenkinių aklg.", svara.STREET_TYPES) == ("tvenkiniu", "aklg.")
    pakertai = Settlement(1, "Pakertai", "Pakertų", "k.", "Žiežmarių apylinkės", [
        Street(11, "Liepų", "al."),
        Street(12, "Liepų", "g."),
    ])  # fmt: skip
    assert svara.find_street(pakertai, "Liepų al. g.") == 11


def test_the_location_tables_of_several_municipalities_are_joined():
    kauno = {
        "generatedAt": "now",
        "source": "AR",
        "places": [["ringaudu", "Ringaudų sen.", "Karkiškių k.", "Ganyklų g."]],
        "points": [[5485000, 2375000, 0, "2"]],
    }
    kaisiadorys = {
        "generatedAt": "now",
        "source": "AR",
        "places": [["ziezmariu", "Žiežmarių sen.", "Žiežmarių mstl.", "Vytauto g."]],
        "points": [[5480000, 2445000, 0, "1"]],
    }
    table = svara.join_tables([kauno, kaisiadorys])
    # Kauno r.'s places keep their index; the points stay sorted by latitude.
    assert table["places"] == kauno["places"] + kaisiadorys["places"]
    assert table["points"] == [[5480000, 2445000, 1, "1"], [5485000, 2375000, 0, "2"]]


# --- UAB „Ekonovus“: glass and packaging ---------------------------------------------------


def ekonovus_data(*containers):
    """Ekonovus' containers: (eldership, town, street, house, schedule id); ep-1 packaging every
    21 days, eg-2 and eg-3 glass every 84 and 28 days."""
    from schedule_pipeline import ekonovus

    def every(first, days, n=12):
        return tuple(
            date.fromordinal(date.fromisoformat(first).toordinal() + k * days) for k in range(n)
        )

    schedules = {
        "ep-1": ekonovus.Schedule("ep-1", "packaging", "kas 21 dieną", every("2026-11-04", 21)),
        "eg-2": ekonovus.Schedule("eg-2", "glass", "kas 84 dienas", every("2026-11-04", 84, 4)),
        "eg-3": ekonovus.Schedule("eg-3", "glass", "kas 28 dienas", every("2026-11-10", 28, 8)),
    }
    model = ekonovus.Model("key", 1, "db", "report", "2026-11-16T03:02:45+00:00", "https://app/")
    found = [ekonovus.Container(*c, f"52-{n}") for n, c in enumerate(containers)]
    return ekonovus.Data(model, found, schedules, ["2 containers of other waste left out: …"])


# At the addresses of SPELLINGS, written otherwise, and a few Kauno švara's file hasn't.
EKONOVUS = [
    # The town as the register names it, the street without its type.
    ("Akademijos sen.", "Akademija", "Vynuogyno", "9", "ep-1"),
    # No eldership, the street's full name.
    ("", "Akademijos mstl.", "Silvestro Žukausko g.", "1", "eg-2"),
    # A building whose flats the file lists apart: 8, 8-1 and 8-2.
    ("Akademijos sen.", "Akademijos mstl.", "Forto g.", "8", "ep-1"),
    # The house number written with a space, the street not in the register.
    ("Akademijos sen.", "Akademijos mstl.", "Kadagių g.", "3 a", "eg-2"),
    ("Akademijos sen.", "Akademijos mstl.", "Kaštonų", "2", "ep-1"),
    # A flat of a house the file lists as a whole: Rugio g. 2.
    ("Domeikavos sen.", "Domeikavos k.", "Rugio g.", "2-1", "eg-3"),
    # Not in the file: a house number, a street, a town.
    ("Akademijos sen.", "Akademijos mstl.", "Forto g.", "20", "ep-1"),
    ("Akademijos sen.", "Akademijos mstl.", "Naujoji g.", "1", "ep-1"),
    ("Lapių sen.", "Lapių mstl.", "Ulonų g.", "1", "ep-1"),
]


def build_with_ekonovus(monkeypatch, containers=EKONOVUS):
    from schedule_pipeline.registry import Registry, Settlement, Street

    relax(monkeypatch)
    frequency = {"Maistinės atliekos": "kas 7 dienas"}
    rows = [
        f"Kauno r. sav.;{e};{t};{s};{h};C-{n};2026-11-20;{frequency.get(w, 'kas 14 dienų')};{w}"
        for n, (e, t, s, h, w) in enumerate(SPELLINGS)
    ]
    settlements = [
        Settlement(code, name, genitive, abbr, district, [Street(*s) for s in streets])
        for code, name, genitive, abbr, district, streets in REGISTRY_FOR_SPELLINGS
    ]
    content = "\n".join(rows).encode("utf-8")
    registries = {"kauno": Registry(settlements)}
    return svara.build(content, TODAY, registries, ekonovus_data(*containers))


def by_provider(dataset, ids):
    return sorted(
        (dataset["areas"][i].get("provider", "kauno-svara"), dataset["areas"][i]["kind"])
        for i in ids
    )


def test_ekonovus_glass_and_packaging_join_kauno_svaras_addresses(monkeypatch):
    dataset, files, _ = build_with_ekonovus(monkeypatch)
    town = files["akademijos"]["towns"]["Akademijos mstl."]
    assert by_provider(dataset, town["Vynuogyno g."]["9"]) == [
        ("ekonovus", "packaging"),
        ("kauno-svara", "green"),
        ("kauno-svara", "household"),
    ]
    assert ("ekonovus", "glass") in by_provider(dataset, town["S. Žukausko g."]["1"])
    assert ("ekonovus", "glass") in by_provider(dataset, town["Kadagių g."]["3A"])
    assert ("ekonovus", "packaging") in by_provider(dataset, town["Kaštonų g."]["2"])
    # Its building: the flats of house 8 get its packaging; house 2 the glass of its flat 2-1.
    for house in ("8", "8-1", "8-2"):
        assert ("ekonovus", "packaging") in by_provider(dataset, town["Forto g."][house])
    rugio = files["domeikavos"]["towns"]["Domeikavos k."]["Rugio g."]
    assert ("ekonovus", "glass") in by_provider(dataset, rugio["2"])
    assert by_provider(dataset, rugio["1"]) == [("kauno-svara", "household")]
    # Without the Address Register's house numbers, addresses only Ekonovus has aren't added.
    assert "20" not in town["Forto g."]
    assert "Naujoji g." not in town
    assert "lapiu" not in files
    # An address saved with a merged spelling finds the same address, Ekonovus' schedules too.
    assert files["akademijos"]["aliases"]["Akademija"]["Vynuogyno g."]["9"][2:] == [
        "Vynuogyno g.",
        "9",
    ]


def test_ekonovus_schedules_are_its_dates_after_kauno_svaras(monkeypatch):
    alone, alone_files, _ = build_spellings(monkeypatch)
    dataset, _, warnings = build_with_ekonovus(monkeypatch)
    # Kauno švara's schedules keep their positions, its numbers and warnings stay its own.
    assert dataset["areas"][: len(alone["areas"])] == alone["areas"]
    for key in ("provider", "source", "stats", "warnings", "warningTexts", "elderships"):
        assert dataset[key] == alone[key]
    assert warnings == alone["warningTexts"]
    added = dataset["areas"][len(alone["areas"]) :]
    assert [a["id"] for a in added] == ["eg-2", "eg-3", "ep-1"]
    assert added[2] == {
        "id": "ep-1",
        "kind": "packaging",
        "rule": "kas 21 dieną",
        "every": 21,
        # From 31 days back (KEEP_DAYS) to 180 ahead (HORIZON_DAYS) of 16 November.
        "dates": ["2026-11-04", "2026-11-25", "2026-12-16", "2027-01-06", "2027-01-27"]
        + ["2027-02-17", "2027-03-10", "2027-03-31", "2027-04-21", "2027-05-12"],
        "provider": "ekonovus",
    }


def test_the_data_names_both_companies(monkeypatch):
    dataset, _, _ = build_with_ekonovus(monkeypatch)
    svara_entry, ekonovus_entry = dataset["providers"]
    assert svara_entry == {**svara.PROVIDER, "source": svara.SHARE_URL}
    assert {k: ekonovus_entry[k] for k in ("id", "name", "url", "source", "monitoringSource")} == {
        "id": "ekonovus",
        "name": "UAB „Ekonovus“",
        "url": "https://www.ekonovus.lt/aptarnavimo-grafikai/",
        "source": "https://app/",
        "monitoringSource": "kauno-ekonovus",
    }
    assert ekonovus_entry["refreshedAt"] == "2026-11-16T03:02:45+00:00"
    assert ekonovus_entry["stats"] == {
        "containers": {"glass": 3, "packaging": 6},
        "ekonovusAddresses": 9,
        "matched": 6,
        "notMatched": {"town": 1, "street": 1, "house": 1},
        # Without the register's house numbers (see test_ekonovus_addresses_the_register_has_are_added).
        "added": 0,
        "notAdded": {"number": 0, "register": 3, "flat": 0},
        # Vynuogyno g. 9, Forto g. 8, 8-1, 8-2, Kaštonų g. 2; S. Žukausko g. 1, Kadagių g. 3A
        # and Rugio g. 2.
        "addresses": 8,
        "addressesWith": {"glass": 3, "packaging": 5},
        "areas": {"glass": 2, "packaging": 1},
    }
    assert ekonovus_entry["warningTexts"] == [
        "2 containers of other waste left out: …",
        "3 of 9 Ekonovus addresses are neither in Kauno švara's file nor added from the Address"
        " Register, so they get no schedule: 0 without a house number, 3 not in the Address"
        " Register, 0 flats with other schedules than the rest of their building",
    ]
    assert ekonovus_entry["warnings"] == 2


def test_a_town_of_two_elderships_without_one_is_told_by_its_street(monkeypatch):
    # Two Jonučiai in the register, neither in Domeikavos sen., where the file lists one.
    containers = [("", "Jonučių k.", "Bičiulių g.", "1", "ep-1")]
    dataset, files, _ = build_with_ekonovus(monkeypatch, containers)
    jonuciai = files["domeikavos"]["towns"]["Jonučių k."]["Bičiulių g."]["1"]
    assert ("ekonovus", "packaging") in by_provider(dataset, jonuciai)


def test_one_town_of_a_name_in_two_elderships_with_the_street_is_not_guessed():

    part = svara.Part(
        svara.MUNICIPALITIES[0],
        rows=2,
        schedules={},
        merged=svara.Merged(
            {
                "Alšėnų sen.": {"Poderiškių k.": {"Lietuvių g.": {"1": set()}}},
                "Ringaudų sen.": {"Poderiškių k.": {"Lietuvių g.": {"1": set()}}},
            },
            {},
            Counter(),
        ),
        filled=0,
        addresses=2,
        registry=None,
        warnings=[],
    )
    data = ekonovus_data(("", "Poderiškių k.", "Lietuvių g.", "1", "ep-1"))
    found = svara.match_ekonovus(part, data, TODAY)
    assert found.keys == {}
    assert found.unmatched == {("", "Poderiškių k.", "Lietuvių g.", "1"): "town"}
    # With its eldership, it is that one.
    data = ekonovus_data(("Ringaudų sen.", "Poderiškių k.", "Lietuvių g.", "1", "ep-1"))
    found = svara.match_ekonovus(part, data, TODAY)
    assert found.keys == {("Ringaudų sen.", "Poderiškių k.", "Lietuvių g.", "1"): {"ep-1"}}


def test_ekonovus_streets_are_read_with_initials_and_without_first_names():
    from schedule_pipeline.registry import Settlement, Street

    village = Settlement(1, "Tolivardžiai", "Tolivardžių", "k.", "Batniavos", [
        Street(11, "Jono ir Juozo Vailokaičių", "g."),
        Street(12, "Knygnešio Petro Varkalos", "g."),
        Street(13, "J. Biliūno", "g."),
        Street(14, "Jono Basanavičiaus", "g."),
        Street(15, "Antano Basanavičiaus", "al."),
        Street(16, "Liepų", "g."),
        Street(17, "Mažoji Liepų", "g."),
    ])  # fmt: skip
    assert svara.find_street(village, "J. ir J. Vailokaičių g.") is None
    assert svara.find_street_loosely(village, "J. ir J. Vailokaičių g.") == 11
    assert svara.find_street_loosely(village, "Knygnešio P. Varkalos g.") == 12
    assert svara.find_street_loosely(village, "Biliūno g.") == 13
    # The type tells them apart; without it either may be meant.
    assert svara.find_street_loosely(village, "Basanavičiaus g.") == 14
    assert svara.find_street_loosely(village, "Basanavičiaus") is None
    # The street of that very name first.
    assert svara.find_street_loosely(village, "Liepų g.") == 16
    assert svara.find_street_loosely(village, "Vailokaičių pr.") is None
    assert svara.find_street_loosely(village, "Petro Vailokaičių g.") is None


# Kauno švara's file and the Address Register at Ekonovus' addresses that the file hasn't
# (November 2026): eldership, town, street, house.
ONLY_EKONOVUS_FILE = [
    ("Batniavos sen.", "Tolivardžių k.", "Jono ir Juozo Vailokaičių g.", "3"),
    ("Alšėnų sen.", "Mastaičių k.", "Samanų g.", "23-1"),
    ("Alšėnų sen.", "Mastaičių k.", "Samanų g.", "23-2"),
    ("Alšėnų sen.", "Mastaičių k.", "Samanų g.", "25"),
    # The file lists Vaitiškių g. under both Čebeliškės; the register has it in Ringaudų sen.
    ("Alšėnų sen.", "Čebeliškės k.", "Vaitiškių g.", "7"),
    ("Ringaudų sen.", "Čebeliškės k.", "Vaitiškių g.", "2"),
    # The register has Gimtinės g. 4 in both.
    ("Alšėnų sen.", "Čebeliškės k.", "Gimtinės g.", "4"),
    # One street written two ways, which the file doesn't merge.
    ("Rokų sen.", "Girininkų k.", "Knygnešio P. Varkalos g.", "10"),
    ("Rokų sen.", "Girininkų k.", "Knygnešio Petro Varkalos g.", "16"),
    ("Akademijos sen.", "Akademijos mstl.", "Pilėnų g.", "3"),
    ("Alšėnų sen.", "Narsiečių k.", "Uogų g.", "8"),
]
ONLY_EKONOVUS_REGISTRY = [
    (1, "Tolivardžiai", "Tolivardžių", "k.", "Batniavos", [(11, "Jono ir Juozo Vailokaičių", "g.")]),
    (2, "Mastaičiai", "Mastaičių", "k.", "Alšėnų", [(21, "Samanų", "g.")]),
    (3, "Čebeliškė", "Čebeliškės", "k.", "Alšėnų", [(31, "Gimtinės", "g.")]),
    (4, "Čebeliškė", "Čebeliškės", "k.", "Ringaudų", [(41, "Vaitiškių", "g."), (42, "Gimtinės", "g.")]),
    (5, "Girininkai", "Girininkų", "k.", "Rokų", [(51, "Knygnešio Petro Varkalos", "g.")]),
    (6, "Akademija", "Akademijos", "mstl.", "Akademijos", [(61, "Pilėnų", "g.")]),
    (7, "Narsiečiai", "Narsiečių", "k.", "Alšėnų", [(71, "Uogų", "g."), (72, "Artūro Sakalausko", "g.")]),
    (8, "Bliovai", "Bliovų", "k.", "Alšėnų", [(81, "Stasio Baltrušio", "g.")]),
]  # fmt: skip
# House numbers of the register: settlement, street, number.
ONLY_EKONOVUS_POINTS = [
    (2, 21, "25"), (3, 31, "4"), (4, 41, "2"), (4, 41, "7"), (4, 41, "8"), (4, 42, "4"),
    (5, 51, "16"), (5, 51, "17"), (6, 61, "5"), (7, 71, "8"), (7, 71, "9"), (7, 72, "56"),
    (8, 81, "8"),
]  # fmt: skip
ONLY_EKONOVUS = [
    # Matched: a street with its first names shortened.
    ("Batniavos sen.", "Tolivardžių k.", "J. ir J. Vailokaičių g.", "3", "ep-1"),
    # Matched: flats 23-3 and 23-4 of a building whose flats 23-1 and 23-2 the file has, on
    # their schedules.
    ("Alšėnų sen.", "Mastaičių k.", "Samanų g.", "23-1", "ep-1"),
    ("Alšėnų sen.", "Mastaičių k.", "Samanų g.", "23-3", "ep-1"),
    ("Alšėnų sen.", "Mastaičių k.", "Samanų g.", "23-4", "ep-1"),
    # Not added: a flat of house 25 on another glass schedule than house 25's.
    ("Alšėnų sen.", "Mastaičių k.", "Samanų g.", "25", "eg-2"),
    ("Alšėnų sen.", "Mastaičių k.", "Samanų g.", "25-4", "eg-3"),
    # No eldership: the Čebeliškės whose street the register has; 8 is added there. 7 is the
    # file's address in Alšėnų sen. (the register has it in Ringaudų sen.'s): it goes there,
    # not to a second address of the house.
    ("", "Čebeliškės k.", "Vaitiškių g.", "2", "ep-1"),
    ("", "Čebeliškės k.", "Vaitiškių g.", "7", "eg-2"),
    ("", "Čebeliškės k.", "Vaitiškių g.", "8", "ep-1"),
    # Ringaudų sen.'s 7 is the same house: no address of its own in Ringaudų sen. Its Gimtinės
    # g. 4 is another house than Alšėnų sen.'s, and is added.
    ("Ringaudų sen.", "Čebeliškės k.", "Vaitiškių g.", "7", "ep-1"),
    ("Ringaudų sen.", "Čebeliškės k.", "Gimtinės g.", "4", "ep-1"),
    # 16 is the file's other spelling's; 17 is added to Ekonovus' spelling of the street.
    ("Rokų sen.", "Girininkų k.", "Knygnešio P. Varkalos g.", "16", "ep-1"),
    ("Rokų sen.", "Girininkų k.", "Knygnešio P. Varkalos g.", "17", "ep-1"),
    # Added: "mst." for "mstl.".
    ("Akademijos sen.", "Akademijos mst.", "Pilėnų g.", "5", "eg-2"),
    # Added: flats of a building the register has and the file hasn't.
    ("Alšėnų sen.", "Narsiečių k.", "Uogų g.", "9-1", "ep-1"),
    ("Alšėnų sen.", "Narsiečių k.", "Uogų g.", "9-2", "ep-1"),
    # Not added: 8A isn't house 8, and the register hasn't it.
    ("Alšėnų sen.", "Narsiečių k.", "Uogų g.", "8A", "ep-1"),
    # Added: a street the file hasn't, written two ways.
    ("Alšėnų sen.", "Narsiečių k.", "A. Sakalausko g.", "56", "ep-1"),
    ("Alšėnų sen.", "Narsiečių k.", "Artūro Sakalausko g.", "56", "eg-2"),
    # Added: a town the file hasn't.
    ("Alšėnų sen.", "Bliovų k.", "S. Baltrušio g.", "8", "ep-1"),
    # Not added: no house number; a garden the register hasn't.
    ("Alšėnų sen.", "Narsiečių k.", "Uogų g.", "", "eg-2"),
    ("", 'SB "Eglė"', "", "183", "ep-1"),
]


def only_ekonovus_registry():
    from schedule_pipeline.addresses import AddressPoint
    from schedule_pipeline.registry import Registry, Settlement, Street

    settlements = [
        Settlement(code, name, genitive, abbr, district, [Street(*s) for s in streets])
        for code, name, genitive, abbr, district, streets in ONLY_EKONOVUS_REGISTRY
    ]
    points = [
        AddressPoint(g, s, n, 54.9 + g / 100, 23.9 + s / 1000) for g, s, n in ONLY_EKONOVUS_POINTS
    ]
    return Registry(settlements), points


def only_ekonovus_rows():
    return "\n".join(
        f"Kauno r. sav.;{e};{t};{s};{h};C-{n};2026-11-20;kas 14 dienų;Mišrios komunalinės"
        for n, (e, t, s, h) in enumerate(ONLY_EKONOVUS_FILE)
    ).encode("utf-8")


def build_only_ekonovus(monkeypatch, points=True):
    relax(monkeypatch)
    registry, found = only_ekonovus_registry()
    data = ekonovus_data(*ONLY_EKONOVUS)
    return svara.build(
        only_ekonovus_rows(), TODAY, {"kauno": registry}, data, found if points else ()
    )


def test_more_of_ekonovus_addresses_are_matched(monkeypatch):
    dataset, files, _ = build_only_ekonovus(monkeypatch)

    def at(name, town, street, house):
        return by_provider(dataset, files[name]["towns"][town][street][house])

    vailokaiciu = at("batniavos", "Tolivardžių k.", "Jono ir Juozo Vailokaičių g.", "3")
    assert vailokaiciu == [("ekonovus", "packaging"), ("kauno-svara", "household")]
    assert ("ekonovus", "packaging") in at("ringaudu", "Čebeliškės k.", "Vaitiškių g.", "2")
    assert at("alsenu", "Čebeliškės k.", "Vaitiškių g.", "7") == [
        ("ekonovus", "glass"),
        ("ekonovus", "packaging"),
        ("kauno-svara", "household"),
    ]
    assert "7" not in files["ringaudu"]["towns"]["Čebeliškės k."]["Vaitiškių g."]
    assert at("ringaudu", "Čebeliškės k.", "Gimtinės g.", "4") == [("ekonovus", "packaging")]
    assert at("alsenu", "Čebeliškės k.", "Gimtinės g.", "4") == [("kauno-svara", "household")]
    varkalos = at("roku", "Girininkų k.", "Knygnešio Petro Varkalos g.", "16")
    assert ("ekonovus", "packaging") in varkalos
    # Ekonovus' flats 23-3 and 23-4 are on the schedule the file's 23-1 and 23-2 got: no
    # address of their own.
    samanu = files["alsenu"]["towns"]["Mastaičių k."]["Samanų g."]
    assert sorted(samanu) == ["23-1", "23-2", "25"]
    for house in ("23-1", "23-2"):
        assert ("ekonovus", "packaging") in at("alsenu", "Mastaičių k.", "Samanų g.", house)
    stats = next(p for p in dataset["providers"] if p["id"] == "ekonovus")["stats"]
    # Of 22 addresses: the seven above (Ringaudų sen.'s 7 too), and 23-1 and 25 as they are
    # written.
    assert stats["matched"] == 9
    assert stats["notMatched"] == {"town": 2, "street": 3, "house": 8}


def test_ekonovus_addresses_the_register_has_are_added(monkeypatch):
    dataset, files, warnings = build_only_ekonovus(monkeypatch)
    alone, _, _ = svara.build(only_ekonovus_rows(), TODAY, {"kauno": only_ekonovus_registry()[0]})

    def at(name, town, street, house):
        return by_provider(dataset, files[name]["towns"][town][street][house])

    # With Ekonovus' schedules only: the app shows mixed, food and green waste greyed out, for
    # the user's own schedules.
    assert at("ringaudu", "Čebeliškės k.", "Vaitiškių g.", "8") == [("ekonovus", "packaging")]
    assert at("roku", "Girininkų k.", "Knygnešio P. Varkalos g.", "17") == [
        ("ekonovus", "packaging")
    ]
    assert at("akademijos", "Akademijos mstl.", "Pilėnų g.", "5") == [("ekonovus", "glass")]
    narsieciu = files["alsenu"]["towns"]["Narsiečių k."]
    assert sorted(narsieciu["Uogų g."]) == ["8", "9-1", "9-2"]
    # One street of its two spellings.
    assert "Artūro Sakalausko g." not in narsieciu
    assert at("alsenu", "Narsiečių k.", "A. Sakalausko g.", "56") == [
        ("ekonovus", "glass"),
        ("ekonovus", "packaging"),
    ]
    # A town the file hasn't: as the file writes towns, searchable by its register name.
    assert list(files["alsenu"]["towns"]["Bliovų k."]) == ["S. Baltrušio g."]
    assert at("alsenu", "Bliovų k.", "S. Baltrušio g.", "8") == [("ekonovus", "packaging")]
    alsenu = next(e for e in dataset["elderships"] if e["id"] == "alsenu")
    assert "Bliovų k." in alsenu["towns"]
    assert alsenu["registerNames"]["Bliovų k."] == "Bliovai"
    # Kauno švara's own numbers stay its own.
    assert dataset["stats"] == alone["stats"]
    assert dataset["warningTexts"] == alone["warningTexts"] == warnings
    entry = next(p for p in dataset["providers"] if p["id"] == "ekonovus")
    assert entry["stats"]["added"] == 8
    assert entry["stats"]["notAdded"] == {"number": 1, "register": 2, "flat": 1}
    # The addresses that got Ekonovus' schedules, those added too.
    assert entry["stats"]["addresses"] == 7 + 8
    assert entry["warningTexts"][-1] == (
        "4 of 22 Ekonovus addresses are neither in Kauno švara's file nor added from the Address"
        " Register, so they get no schedule: 1 without a house number, 2 not in the Address"
        " Register, 1 flats with other schedules than the rest of their building"
    )
    # "Use my location" finds them.
    registry, points = only_ekonovus_registry()
    table, _ = svara.locate_table(files, registry, points, "now")
    places = {tuple(table["places"][p][2:]) + (h,) for *_, p, h in table["points"]}
    assert ("Bliovų k.", "S. Baltrušio g.", "8") in places
    assert ("Narsiečių k.", "Uogų g.", "9-1") in places


def test_the_files_houses_on_a_misspelt_street_get_ekonovus_containers(monkeypatch):
    """A street the file spells so that the register can't read it, one letter off the
    register's name ("Viesulio g." for Viesulo g., "Andriaus Gustaičo g." for Andriaus
    Gustaičio g.) or with its type glued on ("Kranto.g"), and a number of several houses
    ("11,13,15"): the file's house gets Ekonovus' containers, not a second address on the
    register's spelling. A street the register reads is another street, however close."""
    from schedule_pipeline.addresses import AddressPoint
    from schedule_pipeline.registry import Registry, Settlement, Street

    relax(monkeypatch)
    streets = [
        (11, "Viesulo", "g."), (12, "Vieversių", "g."), (13, "Kranto", "g."),
        (14, "Andriaus Gustaičio", "g."), (15, "Lanko", "g."), (16, "Lauko", "g."),
    ]  # fmt: skip
    registry = Registry(
        [Settlement(1, "Kumpiai", "Kumpių", "k.", "Domeikavos", [Street(*s) for s in streets])]
    )
    numbers = [(11, "6"), (12, "11"), (13, "22"), (14, "61"), (15, "5"), (16, "5")]
    points = [AddressPoint(1, s, n, 54.9, 23.9 + s / 1000) for s, n in numbers]
    town = ("Domeikavos sen.", "Kumpių k.")
    rows = "\n".join(
        f"Kauno r. sav.;{town[0]};{town[1]};{s};{h};C-{n};2026-11-20;kas 14 dienų;"
        "Mišrios komunalinės"
        for n, (s, h) in enumerate(
            [
                ("Viesulio g.", "6"),
                ("Vieversių g.", "11,13,15"),
                ("Kranto.g", "22"),
                ("Andriaus Gustaičo g.", "61"),
                ("Lauko g.", "5"),
            ]
        )
    ).encode("utf-8")
    data = ekonovus_data(
        (*town, "Viesulo g.", "6", "ep-1"),
        (*town, "Vieversių g.", "11", "ep-1"),
        (*town, "Kranto g.", "22", "eg-2"),
        (*town, "A. Gustaičio g.", "61", "ep-1"),
        (*town, "Lanko g.", "5", "ep-1"),
    )
    dataset, files, _ = svara.build(rows, TODAY, {"kauno": registry}, data, points)
    kumpiu = files["domeikavos"]["towns"]["Kumpių k."]

    def at(street, house):
        return by_provider(dataset, kumpiu[street][house])

    assert sorted(kumpiu) == [
        "Andriaus Gustaičo g.",
        "Kranto.g",
        "Lanko g.",
        "Lauko g.",
        "Viesulio g.",
        "Vieversių g.",
    ]
    assert at("Viesulio g.", "6") == [("ekonovus", "packaging"), ("kauno-svara", "household")]
    assert at("Vieversių g.", "11,13,15") == [
        ("ekonovus", "packaging"),
        ("kauno-svara", "household"),
    ]
    assert at("Kranto.g", "22") == [("ekonovus", "glass"), ("kauno-svara", "household")]
    assert at("Andriaus Gustaičo g.", "61") == [
        ("ekonovus", "packaging"),
        ("kauno-svara", "household"),
    ]
    # Lauko g. is a street of the register: Lanko g. 5 is another house, added.
    assert at("Lauko g.", "5") == [("kauno-svara", "household")]
    assert at("Lanko g.", "5") == [("ekonovus", "packaging")]
    entry = next(p for p in dataset["providers"] if p["id"] == "ekonovus")
    assert entry["stats"]["matched"] == 4
    assert entry["stats"]["added"] == 1


def test_without_the_registers_house_numbers_nothing_is_added(monkeypatch):
    dataset, files, _ = build_only_ekonovus(monkeypatch, points=False)
    entry = next(p for p in dataset["providers"] if p["id"] == "ekonovus")
    assert entry["stats"]["added"] == 0
    assert "Bliovų k." not in files["alsenu"]["towns"]
    assert "Pilėnų g." in files["akademijos"]["towns"]["Akademijos mstl."]
    assert "5" not in files["akademijos"]["towns"]["Akademijos mstl."]["Pilėnų g."]


# --- the build when Ekonovus can't be read --------------------------------------------------


class Published:
    """The published kauno-r folder of a site in a directory, for svara.web.get."""

    def __init__(self, folder, code=None):
        self.folder, self.code, self.asked = folder, code, []

    def get(self, url, timeout=120):
        import urllib.error

        self.asked.append(url)
        path = self.folder / url.removeprefix(svara.PUBLISHED_URL + "/")
        if self.code or not path.exists():
            raise urllib.error.HTTPError(url, self.code or 404, "error", {}, None)
        return path.read_bytes()


def run_main(monkeypatch, tmp_path, out, *args, ekonovus_fails=False):
    """svara.main on SPELLINGS, with Ekonovus' answer for EKONOVUS (or failing)."""
    from schedule_pipeline import ekonovus

    relax(monkeypatch)
    monkeypatch.setattr(
        svara,
        "MUNICIPALITIES",
        tuple(replace(m, registry_file=tmp_path / "none.json") for m in svara.MUNICIPALITIES),
    )
    rows = [
        f"Kauno r. sav.;{e};{t};{s};{h};C-{n};2026-11-20;kas 14 dienų;{w}"
        for n, (e, t, s, h, w) in enumerate(SPELLINGS)
    ]
    source = tmp_path / "svara.csv"
    source.write_text("\n".join(rows), encoding="utf-8")

    def read(answer, today):
        if ekonovus_fails:
            raise ekonovus.ValidationError("no Power BI report on the page")
        return ekonovus_data(*EKONOVUS)

    class Today(date):
        @classmethod
        def today(cls):
            return TODAY

    monkeypatch.setattr(svara, "date", Today)
    monkeypatch.setattr(ekonovus, "fetch", lambda: None)
    monkeypatch.setattr(ekonovus, "read", read)
    return svara.main(["--out", str(out), "--csv", str(source), *args])


def schedule(folder):
    import json

    return json.loads((folder / "schedule.json").read_text(encoding="utf-8"))


def test_without_ekonovus_its_published_part_is_kept(monkeypatch, tmp_path, capsys):
    yesterday = tmp_path / "site" / "kauno-r"
    assert run_main(monkeypatch, tmp_path, yesterday) == 0
    published = schedule(yesterday)
    site = Published(yesterday)
    monkeypatch.setattr(svara.web, "get", site.get)
    today = tmp_path / "today"
    assert run_main(monkeypatch, tmp_path, today, ekonovus_fails=True) == 0
    built = schedule(today)
    # Kauno švara's part is today's; Ekonovus' is yesterday's, at the same addresses.
    assert built["generatedAt"] >= published["generatedAt"]
    assert built["providers"] == published["providers"]
    assert built["areas"] == published["areas"]
    for name in ("akademijos", "domeikavos"):
        path = f"addresses/{name}.json"
        assert (today / path).read_text(encoding="utf-8") == (yesterday / path).read_text(
            encoding="utf-8"
        )
    assert site.asked[0] == f"{svara.PUBLISHED_URL}/schedule.json"
    out = capsys.readouterr().out
    assert "::warning::The Ekonovus part of the Kauno r. build failed; the data published on" in out
    assert "Today's read failed (published data from" in out
    # Its traceback in a collapsed group of the log.
    assert "::group::Traceback: the Ekonovus part of the Kauno r. build\n::stop-commands::" in out


def run_main_only_ekonovus(monkeypatch, tmp_path, out, ekonovus_fails=False):
    """svara.main on ONLY_EKONOVUS_FILE, with the register's snapshots of ONLY_EKONOVUS_REGISTRY
    and Ekonovus' answer for ONLY_EKONOVUS (or failing)."""
    import json

    from schedule_pipeline import ekonovus

    relax(monkeypatch)
    registry, points = only_ekonovus_registry()
    registry_file, points_file = tmp_path / "registry.json", tmp_path / "points.json"
    snapshot = {"takenAt": "2026-11-16", **registry.to_json()}
    registry_file.write_text(json.dumps(snapshot), encoding="utf-8")
    rows = [
        [p.settlement, p.street, p.number, round(p.lat * 1e6), round(p.lon * 1e6)] for p in points
    ]
    points_file.write_text(json.dumps({"takenAt": "2026-11-16", "points": rows}), encoding="utf-8")
    monkeypatch.setattr(
        svara,
        "MUNICIPALITIES",
        tuple(
            replace(m, registry_file=registry_file, addresses_file=points_file)
            for m in svara.MUNICIPALITIES
        ),
    )
    source = tmp_path / "svara.csv"
    source.write_bytes(only_ekonovus_rows())

    def read(answer, today):
        if ekonovus_fails:
            raise ekonovus.ValidationError("no Power BI report on the page")
        return ekonovus_data(*ONLY_EKONOVUS)

    class Today(date):
        @classmethod
        def today(cls):
            return TODAY

    monkeypatch.setattr(svara, "date", Today)
    monkeypatch.setattr(ekonovus, "fetch", lambda: None)
    monkeypatch.setattr(ekonovus, "read", read)
    return svara.main(["--out", str(out), "--csv", str(source)])


def test_without_ekonovus_the_addresses_only_it_had_stay(monkeypatch, tmp_path, capsys):
    import json

    yesterday = tmp_path / "site" / "kauno-r"
    assert run_main_only_ekonovus(monkeypatch, tmp_path, yesterday) == 0
    assert "8 addresses only Ekonovus has added" in capsys.readouterr().out
    monkeypatch.setattr(svara.web, "get", Published(yesterday).get)
    today = tmp_path / "today"
    assert run_main_only_ekonovus(monkeypatch, tmp_path, today, ekonovus_fails=True) == 0
    # The same files: the added addresses (Bliovų k. among them) stay, with their coordinates.
    for path in sorted((yesterday / "addresses").glob("*.json")):
        assert (today / "addresses" / path.name).read_bytes() == path.read_bytes()
    built, published = schedule(today), schedule(yesterday)
    assert built["areas"] == published["areas"]
    assert built["elderships"] == published["elderships"]
    entry = next(p for p in built["providers"] if p["id"] == "ekonovus")
    assert entry["stats"]["added"] == 8
    assert entry["stats"]["addresses"] == 15
    points = json.loads((today / "points.json").read_text(encoding="utf-8"))
    assert (
        points["places"]
        == json.loads((yesterday / "points.json").read_text(encoding="utf-8"))["places"]
    )
    assert ["alsenu", "Alšėnų sen.", "Bliovų k.", "S. Baltrušio g."] in points["places"]
    assert "published data from" in capsys.readouterr().out


def test_kept_ekonovus_follows_merged_spellings_and_drops_gone_addresses():
    part = svara.Part(
        svara.MUNICIPALITIES[0],
        rows=1,
        schedules={},
        merged=svara.Merged(
            {"Akademijos sen.": {"Akademijos mstl.": {"Vynuogyno g.": {"9": set()}}}},
            {
                ("Akademijos sen.", "Akademija", "Vynuogyno g.", "9"): (
                    "Akademijos sen.",
                    "Akademijos mstl.",
                    "Vynuogyno g.",
                    "9",
                )
            },
            Counter(),
        ),
        filled=0,
        addresses=1,
        registry=None,
        warnings=[],
    )
    areas = [
        {"id": "kh-1", "kind": "household", "dates": ["2026-11-20"]},
        {
            "id": "ep-1",
            "kind": "packaging",
            "dates": ["2026-10-01", "2026-11-25"],
            "provider": "ekonovus",
        },
    ]
    entry = {
        "id": "ekonovus",
        "generatedAt": "2026-11-15T05:00:00+00:00",
        "stats": {"addresses": 3, "added": 7},
    }
    published = {"areas": areas, "providers": [{"id": "kauno-svara"}, entry]}
    files = {
        "akademijos": {
            "eldership": "Akademijos sen.",
            "towns": {
                "Akademija": {"Vynuogyno g.": {"9": [0, 1]}, "Forto g.": {"8": [0, 1]}},
                # Added yesterday: only Ekonovus has it (match_ekonovus).
                "Akademijos mstl.": {"Naujoji g.": {"1": [1]}},
            },
        }
    }
    kept = svara.kept_ekonovus(part, published, files, TODAY, "OSError: down")
    assert kept is not None
    # Kauno švara's Forto g. 8 is gone; the address only Ekonovus had stays.
    naujoji = ("Akademijos sen.", "Akademijos mstl.", "Naujoji g.", "1")
    assert kept.keys == {
        ("Akademijos sen.", "Akademijos mstl.", "Vynuogyno g.", "9"): {"ep-1"},
        naujoji: {"ep-1"},
    }
    assert kept.added == {naujoji}
    # Dates older than KEEP_DAYS go, as they would in today's build.
    assert kept.areas == {"ep-1": {**areas[1], "dates": ["2026-11-25"]}}
    assert kept.entry["generatedAt"] == "2026-11-15T05:00:00+00:00"
    assert kept.entry["stats"] == {"addresses": 2, "added": 1, "addressesWith": {"packaging": 2}}
    assert kept.error == "OSError: down"
    # Nothing of Ekonovus' published: nothing kept.
    assert (
        svara.kept_ekonovus(part, {"areas": areas[:1], "providers": []}, files, TODAY, "") is None
    )
    assert svara.kept_ekonovus(part, None, {}, TODAY, "") is None
    # The added address goes back into the files.
    svara.add_ekonovus(part, kept)
    assert part.merged.index["Akademijos sen."]["Akademijos mstl."]["Naujoji g."] == {"1": {"ep-1"}}


def test_without_ekonovus_nor_its_published_part_kauno_svara_is_built(
    monkeypatch, tmp_path, capsys
):
    monkeypatch.setattr(svara.web, "get", Published(tmp_path / "nothing").get)
    out = tmp_path / "kauno-r"
    assert run_main(monkeypatch, tmp_path, out, ekonovus_fails=True) == 0
    built = schedule(out)
    assert [p["id"] for p in built["providers"]] == ["kauno-svara"]
    assert not [a for a in built["areas"] if a.get("provider")]
    assert "there is no published data to keep, so it is left out" in capsys.readouterr().out


def test_without_ekonovus_and_the_published_files_the_build_fails(monkeypatch, tmp_path, capsys):
    # Leaving Ekonovus' part out could take schedules away: the daily job keeps yesterday's folder.
    monkeypatch.setattr(svara.web, "get", Published(tmp_path, code=503).get)
    out = tmp_path / "kauno-r"
    assert run_main(monkeypatch, tmp_path, out, ekonovus_fails=True) == 1
    assert not out.exists()
    assert "Ekonovus can't be read" in capsys.readouterr().err


def test_strict_fails_without_ekonovus(monkeypatch, tmp_path, capsys):
    # The live check of a pull request: Ekonovus not read is a failure.
    out = tmp_path / "kauno-r"
    assert run_main(monkeypatch, tmp_path, out, "--strict", ekonovus_fails=True) == 1
    assert not out.exists()
    err = capsys.readouterr().err
    assert "Validation failed: Ekonovus: ValidationError: no Power BI report on the page\n" in err
    assert run_main(monkeypatch, tmp_path, out, "--strict") == 0
    assert [p["id"] for p in schedule(out)["providers"]] == ["kauno-svara", "ekonovus"]


def test_a_saved_answer_is_read_instead_of_the_report(monkeypatch, tmp_path):
    from schedule_pipeline import ekonovus

    saved = []
    relax(monkeypatch, max_skipped=0.5)
    monkeypatch.setattr(ekonovus, "fetch", lambda: pytest.fail("asked the report"))
    monkeypatch.setattr(ekonovus.Answer, "load", classmethod(lambda cls, path: saved.append(path)))
    monkeypatch.setattr(ekonovus, "read", lambda answer, today: ekonovus_data(*EKONOVUS))
    part = svara.read(CSV.encode("utf-8"), TODAY)[0][0]
    svara.read_ekonovus(part, tmp_path / "answer.json", TODAY)
    assert saved == [tmp_path / "answer.json"]


def test_the_file_is_downloaded_with_the_cookie_of_its_sharing_link(monkeypatch):
    # fetch() uses the standard library's http.cookiejar, which the pipeline's own http module
    # (imported as `web`) must not hide.
    import http.cookiejar
    import io

    opened = []

    class Opener:
        addheaders: list = []

        def open(self, request, timeout):
            opened.append(request.full_url)
            return io.BytesIO(b"a;b" if request.full_url == svara.DOWNLOAD_URL else b"")

    def build_opener(*handlers):
        (cookies,) = handlers
        assert isinstance(cookies.cookiejar, http.cookiejar.CookieJar)
        return Opener()

    monkeypatch.setattr(svara.urllib.request, "build_opener", build_opener)
    assert svara.fetch(sleep=lambda _: None) == b"a;b"
    assert opened == [svara.SHARE_URL, svara.DOWNLOAD_URL]
