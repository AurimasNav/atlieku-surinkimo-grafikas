"""Checks the location matching against hand-verified cases from the real schedules."""

from collections import defaultdict
from datetime import date

import pytest
from test_parsers import REGISTRY, all_sources

from schedule_pipeline.build import build_dataset
from schedule_pipeline.locations import (
    Clause,
    Index,
    SectionRoutes,
    _near,
    _Stop,
    build_locations,
    house_numbers,
    household_clauses,
    listed_clauses,
    resolve,
    street_key,
)
from schedule_pipeline.model import Area
from schedule_pipeline.registry import Registry, fold


@pytest.fixture(scope="module")
def dataset():
    data, _ = build_dataset(all_sources(), REGISTRY, today=date(2026, 10, 11), keep_days=31)
    return data


@pytest.fixture(scope="module")
def find(dataset):
    areas = {a["id"]: a for a in dataset["areas"]}
    locations = {(loc["name"], loc["district"]): loc for loc in dataset["locations"]}

    def lookup(name, district):
        loc = locations[(name, district)]
        rows = {
            kind: areas[r["area"]]["name"] if "area" in r else r
            for kind, r in loc.get("schedule", {}).items()
        }
        return loc, rows

    return lookup


def test_simple_village_links_all_three_schedules(find):
    loc, rows = find("Aleksandravas", "Avižienių")
    assert rows["household"] == "Aleksandravas"
    assert "Aleksandravo k." in rows["packaging"]
    assert "Aleksandravo k." in rows["glass"]
    assert "streets" not in loc  # no street question needed


def test_town_split_by_street(find):
    loc, rows = find("Avižieniai", "Avižienių")
    streets = dict(loc["streets"])
    akacijos = next(k for k, label in streets.items() if label.startswith("Akacijų"))
    durpiu = next(k for k, label in streets.items() if label.startswith("Durpių"))
    household = loc["schedule"]["household"]["streets"]
    # The two household rows for Avižieniai list Akacijų and Durpių streets separately.
    assert household[akacijos] != household[durpiu]
    assert len(household[akacijos]) == 1


def test_whole_district_rule_with_exceptions(find):
    # "Sužionių sen. kaimai iškyrus Pakryžės k., Veriškių k." covers other Sužionių villages
    # and not Pakryžė, which another row lists explicitly.
    _, sužionys = find("Sužionys", "Sužionių")
    _, pakryze = find("Pakryžė", "Sužionių")
    assert "iškyrus Pakryžės" in sužionys["glass"]
    assert "Sužionių sen. kaimai: Pakryžės k." in pakryze["glass"]


def test_numbered_settlements_share_a_row(find):
    # The schedule says "Akmena (k.)"; the register has "Akmena I" and "Akmena II".
    _, first = find("Akmena I", "Paberžės")
    _, second = find("Akmena II", "Paberžės")
    assert first["household"] == second["household"] == "Akmena (k.)"


def test_village_missing_from_a_schedule_is_not_guessed(find):
    _, rows = find("Ažunerė", "Bezdonių")
    assert "household" in rows
    assert "packaging" not in rows and "glass" not in rows


def test_house_or_apartment_is_left_to_the_user(dataset, find):
    loc, _ = find("Maišiagala", "Maišiagalos")
    candidates = loc["schedule"]["household"]["candidates"]
    groups = {a["group"] for a in dataset["areas"] if a["id"] in candidates}
    assert groups == {"Individualūs namai", "Daugiabučiai namai"}


def test_only_served_districts_are_listed(dataset):
    districts = {loc["district"] for loc in dataset["locations"]}
    assert "Avižienių" in districts
    assert "Rudaminos" not in districts  # not served by this operator


def test_district_spellings():
    index = Index(REGISTRY)
    assert index.district("Sužionys") == "Sužionių"
    assert index.district("Nemenčinės mst.") == "Nemenčinės miesto"
    assert index.district("Bezdonių.") == "Bezdonių"


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ("Kalikstiškiai", "Kalikstiškės", True),
        ("Mėlenai", "Mėleniai", True),
        ("Akmena", "Akmenėlė", False),
        ("Bajorai", "Bendoriai", False),
    ],
)
def test_near_names(a, b, expected):
    assert _near(fold(a), fold(b)) is expected


def test_street_written_with_an_initial():
    from schedule_pipeline.locations import street_key, streets_in
    from schedule_pipeline.registry import Settlement, Street

    bulhako, tijunu = Street(1, "Jano Bulhako", "g."), Street(2, "Tijūnų", "g.")
    village = Settlement(9, "Buivydiškės", "Buivydiškių", "k.", "Zujūnų", [bulhako, tijunu])
    assert streets_in("tik J.Bulhako g.", village) == {street_key(bulhako)}
    assert streets_in("tik J. Bulhako g., Tijūnų g.", village) == {
        street_key(bulhako),
        street_key(tijunu),
    }


def test_a_street_written_without_its_initial_but_with_its_type():
    from schedule_pipeline.locations import street_key, streets_in
    from schedule_pipeline.registry import Settlement, Street

    lane, street = Street(1, "A. Jucio", "skg."), Street(2, "A. Jucio", "g.")
    town = Settlement(9, "Plungė", "Plungės", "m.", "Plungės miesto", [lane, street])
    # Two streets end with "Jucio": its type says which ("Jucio skg." is A. Jucio skg.).
    assert streets_in("Laisvės g., Jucio skg.", town, loose=True) == {street_key(lane)}
    assert streets_in("Jucio g.", town, loose=True) == {street_key(street)}
    assert streets_in("Jucio sk.", town, loose=True) == {street_key(lane)}
    # Without a type, or not `loose`, it says nothing.
    assert streets_in("Laisvės g., Jucio", town, loose=True) == set()
    assert streets_in("Jucio skg.", town) == set()
    # Nor after another initial: "P. Jucio skg." isn't A. Jucio skg.
    assert streets_in("Laisvės g., P. Jucio skg.", town, loose=True) == set()
    person = Street(3, "P. Jucio", "g.")
    two = Settlement(9, "Plungė", "Plungės", "m.", "Plungės miesto", [lane, person])
    assert streets_in("P. Jucio skg.", two, loose=True) == {street_key(person)}
    assert streets_in("Plungės m. - Jucio skg.", two, loose=True) == {street_key(lane)}
    # Two streets of that type end with it: neither.
    other = Street(3, "P. Jucio", "skg.")
    both = Settlement(9, "Plungė", "Plungės", "m.", "Plungės miesto", [lane, street, other])
    assert streets_in("Jucio skg.", both, loose=True) == set()
    # With a street called by the surname alone, its type doesn't pick another street: that
    # street, as before.
    plain = Street(4, "Jucio", "g.")
    named = Settlement(9, "Plungė", "Plungės", "m.", "Plungės miesto", [lane, plain])
    assert streets_in("Jucio skg.", named, loose=True) == {street_key(plain)}


REGISTRY_BY_NAME = defaultdict(list)
for _settlement in REGISTRY.settlements:
    REGISTRY_BY_NAME[_settlement.name].append(_settlement)


def listed(text):
    """The places a packaging row names: (settlement, eldership) -> its streets' names, None for
    all of it."""
    clauses, *_ = listed_clauses(Index(REGISTRY), Area("packaging", text))
    return {
        (s.name, s.district): None
        if c.streets is None
        else {t.name for t in s.streets if f"s{t.code}" in c.streets}
        for s, c in clauses
    }


def test_a_settlement_written_with_an_initial():
    # Didžioji Riešė, not the two places called Riešė, of other elderships.
    assert listed("Riešės sen. kaimai: D. Riešės mstl. Alyvų g., Ateities g. Kalino k.") == {
        ("Didžioji Riešė", "Riešės"): {"Alyvų", "Ateities"},
        ("Kalinas", "Riešės"): None,
    }
    assert listed("Riešės sen. kaimai: D.Gulbinų k.") == {("Didieji Gulbinai", "Riešės"): None}
    # Avižienių sen. has a Riešė too: the initial goes first.
    assert listed("Avižienių sen. kaimai: M. Riešės k. Kalno g.") == {
        ("Mažoji Riešė", "Avižienių"): {"Kalno"}
    }
    assert listed("Avižienių sen. kaimai: Riešės k.") == {("Riešė", "Avižienių"): None}
    # Riešės sen. has no Mažoji Riešė, Avižienių sen. no Didžioji Riešė: neither is the place
    # called Riešė, or the one of another first letter.
    assert listed("Riešės sen. kaimai: M. Riešės mstl.") == {}
    assert listed("Avižienių sen. kaimai: D. Riešės k.") == {}
    assert listed("D. Riešės mstl.") == {("Didžioji Riešė", "Riešės"): None}
    assert listed("Avižienių sen. kaimai: M. Riešė k.") == {("Mažoji Riešė", "Avižienių"): None}
    # The letter of a house number isn't an initial, also where a settlement would fit it.
    assert listed("Avižienių sen. kaimai: Gilužių k. Perkūno g. 47M. Riešės k.") == {
        ("Gilužiai", "Avižienių"): {"Perkūno"},
        ("Riešė", "Avižienių"): None,
    }
    assert listed("Avižienių sen. kaimai: Gilužių k. Perkūno g. 47 A. Tarandės k.") == {
        ("Gilužiai", "Avižienių"): {"Perkūno"},
        ("Tarandė", "Avižienių"): None,
    }


def test_an_initial_of_places_in_two_elderships():
    from schedule_pipeline.registry import Settlement

    here = Settlement(1, "Mažieji Kabiškiai", "Mažųjų Kabiškių", "k.", "Nemenčinės", [])
    there = Settlement(2, "Mažieji Kabiškiai", "Mažųjų Kabiškių", "k.", "Sužionių", [])
    area = Area("glass", "Nemenčinės sen. kaimai: M. Kabiškių k. Sužionių sen. kaimai: Skirlėnų k.")
    clauses, *_ = listed_clauses(Index(Registry([here, there])), area)
    assert [s for s, _ in clauses] == [here]


def test_a_place_the_rows_eldership_doesnt_have():
    # The register has one Ąžuolynė, of Maišiagalos sen., 19 km from Bezdonys.
    assert listed("Bezdonių sen. kaimai: Ąžuolynės k., Tapelių k.") == {
        ("Tapeliai", "Bezdonių"): None
    }
    assert listed("Maišiagalos sen. kaimai: Ąžuolynės k.") == {("Ąžuolynė", "Maišiagalos"): None}
    # A village of the next eldership: the row names that eldership too ...
    row = "Avižienių sen. kaimai: Pikutiškių k. Sudervės sen. kaimai: Švedų k."
    assert listed(row)["Švedai", "Avižienių"] is None
    assert ("Švedai", "Avižienių") not in listed("Sudervės sen. kaimai: Švedų k.")
    # ... or the village's streets.
    assert listed("Zujūnų sen. kaimai: Saldenės k. tik Kankorėžių g.") == {
        ("Saldenė", "Avižienių"): {"Kankorėžių"}
    }
    # The name still ends the streets of the place before it.
    assert listed("Zujūnų sen. kaimai: Papiškių k. tik Gandrų g. Ąžuolynės k. Dagilių g.") == {
        ("Papiškės", "Zujūnų"): {"Gandrų"}
    }


def test_a_place_left_out_of_a_row_is_reported():
    # The row's other places are linked, so the row itself isn't reported.
    row = Area("glass", "Bezdonių sen. kaimai: Ąžuolynės k. (išskyrus SB), Tapelių k.")
    _, report = build_locations(REGISTRY, [row])
    assert report["unmatched"] == ["glass: Ąžuolynės k. (Bezdonių sen.)"]


def test_the_rest_of_a_settlement_a_row_leaves_streets_out_of():
    rows = [
        Area("glass", "Avižienių sen. kaimai: Mažosios Riešės vs. (išskyrus Kalno g.)"),
        Area("glass", "Avižienių sen. kaimai: M. Riešės k. Kalno g."),
    ]
    (village,) = REGISTRY_BY_NAME["Mažoji Riešė"]
    (kalno,) = (street_key(t) for t in village.streets if t.name == "Kalno")

    def schedule(*areas):
        clauses = [
            c for area in areas for s, c in listed_clauses(Index(REGISTRY), area)[0] if s is village
        ]
        return resolve(clauses)

    # The other streets have the row that leaves Kalno g. out. Kalno g. has both: the row may
    # leave out only some of its houses ("Pievų g. 50-50I").
    rest, own = (area.id for area in rows)
    assert schedule(*rows) == {"area": rest, "streets": {kalno: sorted([rest, own])}}
    # A row of all of the village comes first, by name or as one of its eldership's.
    whole = Area("glass", "Avižienių sen. kaimai: Mažosios Riešės vs.")
    assert schedule(*rows, whole)["area"] == whole.id
    clauses = [Clause("rest", {kalno}, rest=True), Clause("eldership", None, fallback=True)]
    assert resolve(clauses) == {"area": "eldership", "streets": {kalno: ["rest"]}}
    # A row of some streets says nothing about the others, whatever it leaves out later on.
    some = Area("glass", "Avižienių sen. kaimai: Mažosios Riešės vs. Kalno g. (išskyrus 2C)")
    assert schedule(some) == {"streets": {kalno: [some.id]}}


def test_places_of_one_name_in_a_row_without_an_eldership():
    assert listed("Riešės k. tik. Aušros g., Dvaro g.") == {
        ("Riešė", "Avižienių"): {"Aušros", "Dvaro"}
    }
    # Nothing says which.
    assert listed("Riešės k.") == {("Riešė", "Avižienių"): None, ("Riešė", "Sudervės"): None}


def test_a_household_row_of_a_place_its_eldership_doesnt_have():
    def linked(name, district):
        variants = defaultdict(dict)
        area = Area("household", name, district)
        clauses = household_clauses(Index(REGISTRY), area, variants)
        return [(s.name, s.district) for s, _ in clauses], dict(variants)

    assert linked("Ąžuolynė", "Bezdonių") == ([], {})
    assert linked("Ąžuolynė (S/B Beržas)", "Bezdonių") == ([], {})
    assert linked("Ąžuolynė", "Maišiagalos") == ([("Ąžuolynė", "Maišiagalos")], {})
    assert linked("Saldenė (Kankorėžių g.)", "Zujūnų") == ([("Saldenė", "Avižienių")], {})


def test_a_row_for_some_streets_is_not_the_row_of_the_whole_village():
    from schedule_pipeline.locations import Clause, resolve

    # "Buivydiškių k." in one row, "Buivydiškių k. tik <unrecognised street>" in another.
    assert resolve([Clause("whole", None), Clause("part", set())]) == {"area": "whole"}
    # Alone, the partial row is still the best guess.
    assert resolve([Clause("part", set())]) == {"area": "part"}


def test_a_street_named_only_where_a_part_of_another_starts_or_ends():
    from schedule_pipeline.locations import Clause, resolve

    # "Laisvės g. (nuo Telšių g. iki Rietavo g.)" in row "a", "Rietavo g." in row "b": Rietavo
    # g. is row b's; Telšių g., which no row names as a street of its own, row a's.
    clauses = [
        Clause("a", {"laisves"}),
        Clause("a", {"telsiu", "rietavo"}, bound=True),
        Clause("b", {"rietavo"}),
    ]
    assert resolve(clauses) == {"streets": {"laisves": ["a"], "rietavo": ["b"], "telsiu": ["a"]}}
    # Named as a street of the same row too: that row's.
    assert resolve([Clause("a", {"telsiu"}), Clause("a", {"telsiu"}, bound=True)]) == {
        "streets": {"telsiu": ["a"]}
    }
    # Where two parts meet, with no row of its own: both rows, as for the street of the parts.
    assert resolve(
        [Clause("a", {"rietavo"}, bound=True), Clause("b", {"rietavo"}, bound=True)]
    ) == {"streets": {"rietavo": ["a", "b"]}}
    # A row of the whole settlement has it too: not the row that names it only as a bound
    # ("Papušynės k. Žalioji g. 1-17 (nuo Vizbutų g. iki Šilalės g.)" next to all of Papušynė).
    assert resolve(
        [Clause("a", {"zalioji"}), Clause("a", {"silales"}, bound=True), Clause("b", None)]
    ) == {"area": "b", "streets": {"zalioji": ["a"]}}
    # ... unless that row leaves it out.
    assert resolve(
        [
            Clause("a", {"zalioji"}),
            Clause("a", {"silales"}, bound=True),
            Clause("b", None, frozenset({"silales"})),
        ]
    ) == {"area": "b", "streets": {"silales": ["a"], "zalioji": ["a"]}}


@pytest.mark.parametrize(
    ("text", "numbers"),
    [
        # One way of writing, whatever the file's: the words, the order, a letter's case.
        (". (tik Nr. 64)", {"64"}),
        ("Tik nr. 64, 65, 67", {"64", "65", "67"}),
        ("(tik 13, 11 A, 11)", {"11", "11a", "13"}),
        ("6, 8 nr. ir nuo 17 nr. iki 47 nr.", {"6", "8", "17..47"}),
        ("15,16.", {"15", "16"}),
        # Ranges with their side of the street, or one end; a hyphen stays a hyphen (a range, or
        # a house and its flat: "47-6").
        ("(nuo 16 iki 66A lyginiai)", {"16..66a even"}),
        ("41 iki 87 nelyginiai", {"41..87 odd"}),
        ("g. (nuo Nr. 54 iki Nr. 186 visi lyginiai)", {"54..186 even"}),
        ("nuo Nr. 36", {"36.."}),
        ("Nr. 1-21 ir 2-14", {"1-21", "2-14"}),
        ("47-6", {"47-6"}),
        ("lyginiai", {"even"}),
        ("g. (tik lyginė pusė)", {"even"}),
        # Not known: a part named in words, or a stretch to another street or a road (its own
        # type, "g.", first, as the readers' marks write it).
        ("nuo Salos g. iki Vytauto g. sankryžos", set()),
        ("g. (nuo Ajerų g. iki A5)", set()),
        ("skg. (nuo Beržų g. iki Nr. 15)", set()),
        ("(nuo Salos g. iki Vytauto g. lyginė pusė)", set()),
        ("lyginė pusė nuo bažnyčios", set()),
    ],
)
def test_house_numbers(text, numbers):
    assert house_numbers(text) == numbers


def test_numbers_of_some_houses():
    # A reader of sections keeps them only when numbering, its marks read back ("0" when not).
    reader = SectionRoutes.__new__(SectionRoutes)
    assert reader.mark("(tik Nr. 64)") == "0" and reader.numbers("15,16") is None
    reader.numbering = True
    reader._marks = {}
    assert reader.mark("(tik Nr. 64)") == "00" and reader.mark("nuo 1 iki 5") == "01"
    assert reader.numbers("00") == {"64"} and reader.numbers("01, 7") == {"1..5", "7"}
    assert reader.numbers("15,16") == {"15", "16"}
    # A "0" no mark gave, or no numbers: not known.
    assert reader.numbers("0") is None and reader.numbers("nuo Salos g.") is None
    # A street whose houses are known in one part and not in another: not known.
    stop = _Stop(None)
    stop.add({"s1", "s2"}, houses=True, numbers=frozenset({"64"}))
    stop.add({"s2"}, houses=True)
    (clause,) = stop.clauses("a")
    assert clause.extra and clause.streets == {"s1", "s2"}
    assert clause.numbers == {("s1", "64")}
