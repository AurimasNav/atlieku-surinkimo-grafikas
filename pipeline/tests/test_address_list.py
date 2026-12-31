"""Nemenčinės komunalininkas' files of 2027, which list addresses, and what they leave out."""

import copy
import dataclasses
import io
import json
import re
from datetime import date, timedelta
from functools import cache

import openpyxl
import pytest
from test_parsers import REGISTRY, fixture

from schedule_pipeline import address_list, build, status
from schedule_pipeline.address_list import Address, AddressList
from schedule_pipeline.build import NEMENCINE, build_dataset, merge_parts
from schedule_pipeline.locations import build_locations
from schedule_pipeline.model import Area, ListedPlace, ParseResult, SourceFile
from schedule_pipeline.registry import Street

HOUSEHOLD = (
    "2026 m gruodis\xa0 \xa0 \xa0 \xa0 2027 m- sausis-birželis mėn  \xa0Buitinių atliekų surinkimo "
    "grafikas\xa0.xlsx"
)
PACKAGING = "2027 m - sausio, vasario, kovo mėn- Pakuočių atliekų surinkimo grafikas.xlsx"
GLASS = "2027 m- Sausio, vasario, kovo mėn- Stiklo pakuočių atliekų surinkimo grafikas-.xlsx"
LISTS = {"household": HOUSEHOLD, "packaging": PACKAGING, "glass": GLASS}
YEAR_END = date(2026, 12, 31)
APARTMENTS = "Daugiabučiai namai"
HOUSES = "Individualūs namai"


@pytest.fixture(autouse=True)
def _samples(monkeypatch):
    # The fixtures have the lines of 19 settlements.
    monkeypatch.setattr(address_list, "MIN_ADDRESSES", 700)


@cache
def read(kind, name, file_name):
    return build.parse_file(SourceFile(kind, "", file_name), fixture(name))


def lists():
    return [(SourceFile(k, k, n), f"addresses-{k}-2027.xlsx") for k, n in LISTS.items()]


def last_quarter():
    """The October-December PDFs, still on the page next to the lists."""
    name = "2026 m- spalio, lapkričio, gruodžio mėn- atliekų surinkimo grafikas.pdf"
    return [(SourceFile(k, f"{k}4", name), f"{k}-2026-q4.pdf") for k in ("packaging", "glass")]


def village_rows():
    name = "2026 m- birželis-gruodis mėn  Buitinių atliekų surinkimo grafikasP.xlsx"
    return [(SourceFile("household", "h", name), "household-2026-11-09.xlsx")]


def dataset(files, today, published=None, **changes):
    # Each file is parsed once: the builds change the rows.
    contents = {file.url: name for file, name in files}
    source = dataclasses.replace(
        NEMENCINE,
        parse=lambda f, _: copy.deepcopy(read(f.kind, contents[f.url], f.file_name)),
        **changes,
    )
    sources = [(copy.copy(file), b"") for file, _ in files]
    before = published and (lambda: published)
    return build_dataset(sources, REGISTRY, today, 31, source, before)


def as_published(part):
    return json.loads(json.dumps(merge_parts([(NEMENCINE.provider, part)])))


@cache
def december():
    """The data published before the lists: village rows and last quarter's PDFs."""
    return dataset(village_rows() + last_quarter(), date(2026, 12, 28))[0]


@cache
def new_year():
    return dataset(lists() + last_quarter(), YEAR_END, as_published(december()))


@cache
def january():
    """A later day: last quarter's files are gone from the page, and the data published before
    is a build with the lists."""
    return dataset(lists(), date(2027, 1, 20), as_published(new_year()[0]))


def rows(part, name, eldership, kind="household", street=None, house_type=None):
    """The rows the app offers at a place, as lib/resolve.ts picks them."""
    place = next(
        p
        for p in part["locations"]
        if (p["name"], p["district"]) == (name, eldership) and house_type in (None, p["type"])
    )
    return offered(part, place, kind, street)


def offered(part, place, kind, street=None):
    areas = {a["id"]: a for a in part["areas"]}
    schedule = place.get("schedule", {}).get(kind)
    if schedule is None:
        return []
    key = next((k for k, label in place.get("streets", []) if label == street), None)
    by_street = schedule.get("streets", {})
    if key in by_street:
        ids = by_street[key]
    elif "area" in schedule:
        ids = [schedule["area"]]
    else:
        ids = schedule.get("candidates") or sorted({i for v in by_street.values() for i in v})
    return [areas[i] for i in ids]


def workbook(*lines, title="Objektai"):
    book = openpyxl.Workbook()
    book.active.title = title
    for line in lines:
        book.active.append(line)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


HEADER = ["Teritorija", "Seniūnija", "Gyvenvietė", "Gatvė", "Namo nr."]
LINE = ["Nemenčinės Mišrios", "Avižienių sen.", "Aleksandravo k.", "Aleksandravo g.", 11]


def parse(header, *lines, name="2027 m- sausis.xlsx"):
    return build.parse_file(SourceFile("household", "", name), workbook(header, *lines))


# --- the file ------------------------------------------------------------------


def test_the_mixed_waste_list_goes_on_into_the_next_year():
    result = read("household", "addresses-household-2027.xlsx", HOUSEHOLD)
    assert len(result.addresses) == 770 and not result.warnings
    assert result.period == (date(2026, 12, 1), date(2027, 6, 30))
    first = result.addresses[0]
    assert (first.eldership, first.settlement) == ("Avižienių", "Aleksandravo k.")
    assert (first.street, first.number) == ("Aleksandravo g.", "12")
    assert min(first.dates) == date(2026, 12, 10) and max(first.dates) == date(2027, 6, 24)
    # Every two weeks, over the New Year too: December is of 2026.
    for address in result.addresses:
        days = sorted(address.dates)
        assert {b - a for a, b in zip(days, days[1:], strict=False)} == {timedelta(days=14)}


def test_the_lists_of_packaging_and_glass():
    packaging = read("packaging", "addresses-packaging-2027.xlsx", PACKAGING)
    assert packaging.addresses[0].dates == {
        date(2027, 1, 16),
        date(2027, 2, 16),
        date(2027, 3, 15),
    }
    glass = read("glass", "addresses-glass-2027.xlsx", GLASS)
    assert all(len(a.dates) == 1 for a in glass.addresses)
    assert {d.year for a in glass.addresses for d in a.dates} == {2027}


def test_a_month_that_names_another_year_fails():
    header = [*HEADER, "Gruodis '2026", "Sausis"]
    line = [*LINE, "10d., 24d.,", "7d., 21d.,"]
    with pytest.raises(ValueError, match="is not of 2027"):
        parse(header, line, name="2027 m- gruodis-sausis.xlsx")


def test_a_list_without_a_year_fails():
    with pytest.raises(ValueError, match="cannot determine the year"):
        parse([*HEADER, "Sausis"], [*LINE, "7d.,"], name="grafikas.xlsx")


def test_an_unknown_column_fails():
    # A month spelt in a way we don't know would otherwise be left out without a word.
    with pytest.raises(ValueError, match="unknown column 'Sasis'"):
        parse([*HEADER, "Sasis", "Vasaris"], [*LINE, "7d.,", "4d.,"])


def test_a_day_the_month_does_not_have_fails():
    with pytest.raises(ValueError, match="row 2, 2027-02"):
        parse([*HEADER, "Vasaris"], [*LINE, "29d.,"])


def test_a_list_cut_short_fails():
    with pytest.raises(ValueError, match="only 1 addresses"):
        parse([*HEADER, "Sausis"], [*LINE, "7d.,"])


def test_a_line_without_a_place_is_left_out_with_a_warning(monkeypatch):
    monkeypatch.setattr(address_list, "MIN_ADDRESSES", 1)
    nowhere = [LINE[0], "", "", "Aleksandravo g.", 14, "7d.,"]
    result = parse([*HEADER, "Sausis"], [*LINE, "7d.,"], nowhere, [*LINE[:4], 12, ""])
    assert len(result.addresses) == 1
    assert result.warnings == [
        "2027 m- sausis.xlsx row 3: no eldership or settlement; not read",
        "2027 m- sausis.xlsx row 4: no dates for an address of 'Aleksandravo k.'",
    ]


# --- the rows ------------------------------------------------------------------


def test_a_village_of_one_schedule_keeps_the_id_of_its_row():
    part, _ = new_year()
    [row] = rows(part, "Aleksandravas", "Avižienių")
    assert row["name"] == "Aleksandravas" and row["weekday"] == "Ketvirtadienis"
    assert row["dates"][:3] == ["2026-12-10", "2026-12-24", "2027-01-07"]
    assert row["dates"][-1] == "2027-06-24"
    [before] = rows(december(), "Aleksandravas", "Avižienių")
    assert row["id"] == before["id"]
    assert row["fromAddresses"] and "fromAddresses" not in before


def test_streets_with_their_own_schedules():
    part, _ = january()
    # Packaging on Kelpių g.: 19A and 19B one day, 25, 25A and 29 another. The app asks, and the
    # names of the rows tell the houses.
    both = rows(part, "Tarandė", "Avižienių", "packaging", "Kelpių g.")
    assert sorted(row["name"] for row in both) == [
        "Tarandė (Kelpių g. 19A, 19B, Ryto g.)",
        "Tarandė (Kelpių g. 25, 25A, 29, Lubinų g.)",
    ]
    [ryto] = rows(part, "Tarandė", "Avižienių", "packaging", "Ryto g.")
    assert ryto in both


def test_a_street_the_list_does_not_have_gets_every_row_of_its_settlement():
    part, _ = january()
    place = next(p for p in part["locations"] if p["name"] == "Tarandė")
    listed = place["schedule"]["packaging"]
    assert set(listed["candidates"]) == {i for ids in listed["streets"].values() for i in ids}
    assert len(listed["candidates"]) == 3


def test_a_settlement_the_register_has_as_one():
    # "Raisteniškių k." and "Raisteniškių vs." are Raisteniškės k. of the register. Mixed waste
    # has two schedules there, packaging three.
    part, _ = january()
    names = {
        a["name"]
        for a in part["areas"]
        if a["kind"] == "household" and a["name"].startswith("Raistenišk")
    }
    assert len(names) == 2
    assert "Raisteniškių vs." not in " ".join(names)


def test_two_settlements_of_one_name():
    part, _ = january()
    [village] = [
        r
        for r in rows(part, "Bezdonys", "Bezdonių", "packaging", house_type="k.")
        if r.get("fromAddresses")
    ]
    [town] = [
        r
        for r in rows(part, "Bezdonys", "Bezdonių", "packaging", house_type="mstl.")
        if r.get("fromAddresses")
    ]
    assert (village["name"], town["name"]) == ("Bezdonys k.", "Bezdonys mstl.")
    # The type decides, also for a line without a street.
    places = address_list._Places(REGISTRY, NEMENCINE.provider)
    for kind in ("k.", "mstl."):
        [found] = places.find("Bezdonių", f"Bezdonių {kind}", set())
        assert found.abbr == kind


def test_a_name_without_its_number():
    part, _ = january()
    # The register has Akmena I and II, and Platiniškės I, whose streets the list names, and II.
    for name in ("Akmena I", "Akmena II"):
        [row] = rows(part, name, "Paberžės")
        assert row["fromAddresses"] and row["name"] == name
    [row] = rows(part, "Platiniškės I", "Zujūnų", street="Rūtų g.")
    assert "Rūtų g." in row["name"]
    [row] = rows(part, "Platiniškės II", "Zujūnų", "glass")
    assert row["name"] == "Platiniškės II"


def test_a_misspelt_name_is_read_by_its_streets():
    # "Žudiškių k." with Žodiškės' Ežero, Draugystės and Plačioji g.: its addresses are there.
    part, _ = january()
    both = rows(part, "Žodiškės", "Riešės", "packaging", "Draugystės g.")
    assert sorted(row["name"] for row in both) == [
        "Žodiškės (Draugystės g. 26)",
        "Žodiškės (Draugystės g. 8, 12A, Ežero g., Plačioji g.)",
    ]


def test_a_misspelt_name_needs_all_its_streets_there():
    places = address_list._Places(REGISTRY, NEMENCINE.provider)

    def find(*streets):
        return [s.name for s in places.find("Riešės", "Žudiškių k.", set(streets))]

    assert find("Ežero g.", "Plačioji g.") == ["Žodiškės"]
    assert find("Ežero g.", "Ryto g.") == []
    assert find() == []


def test_a_name_the_eldership_does_not_have_is_not_guessed():
    part, warnings = january()
    # Bezdonių sen.'s Ąžuolynės k. is not Maišiagalos sen.'s, nor Kalnuotės II k. Kalnuotė I.
    for place in ("Ąžuolynės k. (Bezdonių sen.)", "Kalnuotės II k. (Nemenčinės sen.)"):
        assert f"not linked to any settlement: household: {place}" in warnings
    assert all("fromAddresses" not in r for r in rows(part, "Ąžuolynė", "Maišiagalos"))
    assert all("fromAddresses" not in r for r in rows(part, "Kalnuotė I", "Nemenčinės"))
    # Its dates can still be picked by hand.
    assert any(a["name"] == "Kalnuotės II k." and a["dates"] for a in part["areas"])


def test_a_line_without_street_and_number_says_nothing_beside_addresses():
    # Skersabaliai: two houses of one schedule, and a line for no address with another.
    [row] = rows(january()[0], "Skersabaliai", "Bezdonių", "packaging")
    assert row["name"] == "Skersabaliai"
    assert row["dates"] == ["2027-01-06", "2027-02-03", "2027-03-03"]


def test_a_village_without_streets():
    # Šarkiškės: houses 1 to 7, three schedules, no streets to ask for.
    found = rows(january()[0], "Šarkiškės", "Nemenčinės")
    assert sorted(row["name"] for row in found) == [
        "Šarkiškės (be gatvės 1)",
        "Šarkiškės (be gatvės 2, 3, 4, 5)",
        "Šarkiškės (be gatvės 7)",
    ]


def test_an_address_listed_twice_gets_the_dates_of_both():
    part, warnings = january()
    note = "packaging: Raisteniškės has addresses listed twice with other dates; the dates of both"
    assert any(w.startswith(note) for w in warnings)
    twice = [r for r in rows(part, "Raisteniškės", "Avižienių", "packaging") if len(r["dates"]) > 3]
    assert len(twice) == 1 and "Raisteniškių g. 10, 11, 17, 17B" in twice[0]["name"]


# --- what the lists leave out ------------------------------------------------------


@pytest.mark.parametrize("build_of", [new_year, january])
def test_apartment_buildings_stay_a_choice(build_of):
    # The lists have private houses only. Without its row an apartment building in Arvydai would
    # get the days of the houses.
    part, _ = build_of()
    found = {row["group"]: row for row in rows(part, "Arvydai", "Bezdonių")}
    assert set(found) == {HOUSES, APARTMENTS}
    assert found[HOUSES]["dates"][-1] > "2027-06"
    assert found[APARTMENTS]["dates"][-1] == "2026-12-30"
    assert found[APARTMENTS]["current"] and found[APARTMENTS]["weekday"] == "Trečiadienis"
    # The ids of both are those the user chose from in December.
    before = {row["group"]: row["id"] for row in rows(december(), "Arvydai", "Bezdonių")}
    assert {group: row["id"] for group, row in found.items()} == before


@pytest.mark.parametrize("build_of", [new_year, january])
@pytest.mark.parametrize("kind", ["household", "packaging", "glass"])
def test_a_village_the_list_does_not_have_keeps_its_row(build_of, kind):
    part, _ = build_of()
    [before] = rows(december(), "Blūdikalnis", "Bezdonių", kind)
    [kept] = rows(part, "Blūdikalnis", "Bezdonių", kind)
    assert kept["current"] and kept["dates"][-1] == before["dates"][-1] <= "2026-12-31"
    # Last quarter's row of packaging and glass has many villages: this one gets its own.
    assert kept["name"] == "Blūdikalnis" and kept["district"] == "Bezdonių"
    assert (kept["id"] == before["id"]) == (kind == "household")


@pytest.mark.parametrize("build_of", [new_year, january])
def test_a_row_chosen_before_is_gone_where_the_list_has_others(build_of):
    # The app keeps showing a chosen row while it is current. If it stayed for another village,
    # the person who chose it here would get no dates of 2027 and wouldn't be asked again.
    def offered(part):
        apartments = {a["id"] for a in part["areas"] if a.get("group") == APARTMENTS}
        result = {}
        for place in part["locations"]:
            for schedule in place.get("schedule", {}).values():
                for id in set(re.findall(r"[hpg]-\w{10}", json.dumps(schedule))) - apartments:
                    result.setdefault(id, set()).add(place["id"])
        return result

    before, after = offered(december()), offered(build_of()[0])
    old = {a["id"] for a in build_of()[0]["areas"] if not a.get("fromAddresses")}
    assert before.keys() & old
    for id in before.keys() & old:
        assert before[id] <= after.get(id, set())


def test_no_place_loses_a_waste_type():
    for part in (new_year()[0], january()[0]):
        after = {p["id"]: set(p.get("schedule", {})) for p in part["locations"]}
        for place in december()["locations"]:
            assert set(place.get("schedule", {})) <= after[place["id"]], place["name"]


@pytest.mark.parametrize("build_of", [new_year, january])
def test_a_garden_community_on_a_route_of_its_own_keeps_it(build_of):
    part, _ = build_of()
    # S/B Žalesėlis was collected on other days than Pikeliškės, whose addresses the list has;
    # SB "Žaluma" likewise. Skersabaliai's station on the village's days: its row goes on there.
    for village, eldership, garden in (
        ("Pikeliškės", "Riešės", "S/B Žalesėlis"),
        ("Brinkiškės", "Dūkštų", "SB Žaluma"),
    ):
        [row] = rows(part, village, eldership, street=garden)
        assert garden in row["name"] and row["dates"][-1] < "2027"
        assert any(r["dates"][-1] > "2027-06" for r in rows(part, village, eldership))
    station = rows(part, "Skersabaliai", "Bezdonių", street="geležinkelio stotis")
    assert any(r.get("fromAddresses") for r in station)
    assert not any("stotis" in r["name"] for r in station)


@pytest.mark.parametrize("build_of", [new_year, january])
def test_a_village_without_a_list_has_the_same_streets_as_before(build_of):
    # Its rows are published under its own name, some of them for a few streets only: a street
    # that had no row doesn't get one of those.
    def shape(part, id, kind):
        dates = {a["id"]: max(a["dates"], default="") for a in part["areas"]}
        place = next(p for p in part["locations"] if p["id"] == id)
        schedule = place.get("schedule", {}).get(kind, {})
        whole = [schedule["area"]] if "area" in schedule else schedule.get("candidates", [])
        streets = schedule.get("streets", {}).items()
        return sorted(dates[i] for i in whole), {s: sorted(dates[i] for i in v) for s, v in streets}

    part, _ = build_of()
    lists = {a["id"] for a in part["areas"] if a.get("fromAddresses")}
    checked = 0
    for place in part["locations"]:
        for kind, schedule in place.get("schedule", {}).items():
            if any(id in json.dumps(schedule) for id in lists):
                continue
            assert shape(part, place["id"], kind) == shape(december(), place["id"], kind)
            whole = {schedule.get("area"), *schedule.get("candidates", [])}
            for id in {i for ids in schedule.get("streets", {}).values() for i in ids} - whole:
                row = next(a for a in part["areas"] if a["id"] == id)
                if row.get("listed"):  # its streets are in its name, for the choice of a row
                    assert row["name"].startswith(f"{place['name']} (")
                    checked += 1
    assert checked


def test_rows_no_place_needs_are_not_published():
    part, _ = january()
    names = {a["name"] for a in part["areas"] if a["kind"] == "household"}
    # Aleksandravas is in the list; so are all the houses of Bezdonys.
    assert not any("Arklių g., Geležinkelio" in n and n.startswith("Bezdonys (") for n in names)
    old = [a for a in part["areas"] if not a.get("fromAddresses")]
    used = json.dumps(part["locations"])
    assert old and all(a["id"] in used for a in old)


def test_the_last_pickups_before_the_list_stay():
    # Packaging of 31 December is in last quarter's PDF, the list starts in January.
    before = december()
    after, _ = new_year()
    checked = 0
    for place in before["locations"]:
        schedule = place.get("schedule", {}).get("packaging", {})
        if set(schedule) != {"area"}:
            continue
        old = next(a for a in before["areas"] if a["id"] == schedule["area"])
        left = {d for d in old["dates"] if d >= "2026-12-28"}
        for row in rows(after, place["name"], place["district"], "packaging"):
            assert left <= set(row["dates"]), place["name"]
            checked += bool(left)
    assert checked


def test_the_rows_of_a_list_are_not_the_schedule_before_it():
    # A list's row whose streets changed since yesterday would otherwise be kept beside its
    # successor, for ever.
    published = as_published(new_year()[0])
    gone = next(a for a in published["areas"] if a["name"].startswith("Tarandė ("))
    gone["name"] = "Tarandė (Kelpių g. 1)"
    part, _ = dataset(lists(), date(2027, 1, 20), published)
    assert not any(a["name"] == "Tarandė (Kelpių g. 1)" for a in part["areas"])


def test_the_last_pickups_of_a_list_the_next_years_has_replaced():
    # 28 December 2027: the page has only the first quarter of 2028. The rows published before
    # stand in for the list (build.LastDates) and are read by their names.
    published = as_published(january()[0])
    for row in published["areas"]:
        if row["kind"] == "packaging" and row.get("fromAddresses"):
            first = "Draugystės g. 8," in row["name"] or row["name"] == "Bezdonys k."
            row["dates"] = ["2027-12-29" if first else "2027-12-30"]
    household, (packaging, name), _ = lists()
    packaging.file_name = PACKAGING.replace("2027", "2028")
    part, _ = dataset([household, (packaging, name)], date(2027, 12, 28), published, min_areas={})
    [row] = rows(part, "Žodiškės", "Riešės", "packaging", "Ežero g.")
    assert row["dates"][0] == "2027-12-29" and row["dates"][-1] > "2028-03"
    # A settlement of one schedule, which a row of the 2026 PDF names too.
    [row] = rows(part, "Pikeliškės", "Riešės", "packaging", "Beržų g.")
    assert row["dates"][0] == "2027-12-30" and row["dates"][-1] > "2028-03"
    # The rows know their places: a name doesn't tell the village from the town.
    for house_type, last in (("k.", "2027-12-29"), ("mstl.", "2027-12-30")):
        found = rows(part, "Bezdonys", "Bezdonių", "packaging", house_type=house_type)
        assert [row["dates"][0] for row in found if row["dates"][-1] > "2028"] == [last]
    # The apartment buildings of 2026 are still a choice of their own.
    assert APARTMENTS in {row.get("group") for row in rows(part, "Arvydai", "Bezdonių")}


def test_published_rows_have_the_places_they_were_published_with():
    data = as_published(january()[0])
    rows = build.published_rows(data, NEMENCINE.provider, lambda row: True)
    published = {row["id"]: row for row in data["areas"]}
    assert len(rows) == len(published)
    known = {(p["id"], k): s for p in data["locations"] for k, s in p.get("schedule", {}).items()}
    again, _ = build_locations(REGISTRY, rows, NEMENCINE.provider)
    assert {(p["id"], k): s for p in again for k, s in p.get("schedule", {}).items()} == known
    assert {row.id for row in rows if row.from_addresses} == {
        id for id, row in published.items() if row.get("fromAddresses")
    }


def test_the_first_day_without_published_data():
    part, warnings = dataset(lists() + last_quarter(), YEAR_END, min_areas={})
    assert rows(part, "Blūdikalnis", "Bezdonių") == []
    # It would stay so: a warning, or nobody would know.
    assert [w.partition(";")[0] for w in warnings if "no schedule before" in w] == [
        "household: no schedule before the list of addresses found"
    ]


# --- two lists, a quarter each ---------------------------------------------------------


def quarter(*addresses):
    result = AddressList(areas=[], addresses=list(addresses))
    return SourceFile("packaging", "", ""), result


def address(street, number, *days, settlement="Tarandės k."):
    return Address("Avižienių", settlement, street, number, frozenset(days))


JAN, FEB = date(2027, 1, 5), date(2027, 2, 2)
APR, MAY = date(2027, 4, 6), date(2027, 5, 4)


def joined(*files):
    parsed = list(files)
    address_list.join(parsed, REGISTRY, NEMENCINE.provider, lambda keep: [])
    return [{a.name: sorted(a.dates) for a in result.areas} for _, result in parsed]


def test_the_next_quarter_continues_the_rows():
    first = quarter(address("Ryto g.", "1", JAN), address("Ryto g.", "2", JAN))
    # Number 3 is new, number 2 is gone: neither makes a second row for the street.
    second = quarter(address("Ryto g.", "1", APR), address("Ryto g.", "3", APR))
    assert joined(second, first) == [{"Tarandė": [JAN, APR]}, {}]


def test_an_address_of_one_quarter_that_fits_two_schedules_is_its_own_row():
    first = quarter(address("Ryto g.", "1", JAN), address("Lubinų g.", "1", JAN))
    second = quarter(
        address("Ryto g.", "1", APR), address("Lubinų g.", "1", MAY), address("Kelpių g.", "1", MAY)
    )
    third = quarter(address("Gailašių g.", "7", JAN))
    third[1].addresses += first[1].addresses
    assert joined(third, second)[1] == {
        "Tarandė (Ryto g.)": [JAN, APR],
        "Tarandė (Kelpių g., Lubinų g.)": [JAN, MAY],
    }
    assert joined(third, second)[0] == {"Tarandė (Gailašių g.)": [JAN]}


# --- the next list in place of the one in force --------------------------------------------


@cache
def next_list(kind):
    """April-June's list: the lines of January-March's, 13 weeks later."""
    result = copy.deepcopy(read(kind, f"addresses-{kind}-2027.xlsx", LISTS[kind]))
    result.period = date(2027, 4, 1), date(2027, 6, 30)
    for row in [*result.areas]:
        row.dates = {d + timedelta(weeks=13) for d in row.dates}
    result.addresses = [
        dataclasses.replace(a, dates=frozenset(d + timedelta(weeks=13) for d in a.dates))
        for a in result.addresses
    ]
    return result


def shorter_list(kind):
    """The next list without every tenth line."""
    result = copy.deepcopy(next_list(kind))
    result.addresses = [a for i, a in enumerate(result.addresses) if i % 10]
    return result


def spring(day, *quarters, published, following=next_list):
    """The part built on a day of 2027 from the mixed waste list, which runs to June, and the
    lists of packaging and glass of these quarters."""
    files = {"household": read("household", "addresses-household-2027.xlsx", HOUSEHOLD)}
    for kind in ("packaging", "glass"):
        if 1 in quarters:
            files[f"{kind} 1"] = read(kind, f"addresses-{kind}-2027.xlsx", LISTS[kind])
        if 2 in quarters:
            files[f"{kind} 2"] = following(kind)
    source = dataclasses.replace(NEMENCINE, parse=lambda f, _: copy.deepcopy(files[f.url]))
    sources = [(SourceFile(url.split()[0], url, f"{url}.xlsx"), b"") for url in files]
    return build_dataset(sources, REGISTRY, day, 31, source, lambda: published)


def without_intervals(part):
    # A quarter's one pickup of glass has no interval but with the quarter before, and that one's
    # is no longer in the published data.
    return [{k: v for k, v in a.items() if k != "intervalDays"} for a in part["areas"]]


def test_the_next_quarter_in_place_of_this_one_gives_the_same_rows_as_both():
    published = as_published(spring(date(2027, 3, 24), 1, published=as_published(january()[0]))[0])
    old_rows = {a["id"]: a["dates"] for a in published["areas"] if not a.get("fromAddresses")}
    for day in (date(2027, 3, 25), date(2027, 3, 26), date(2027, 3, 30)):
        both, _ = spring(day, 1, 2, published=published)
        part, warnings = spring(day, 2, published=published)
        left = [d for a in part["areas"] for d in a["dates"] if str(day) <= d < "2027-04"]
        assert left and without_intervals(part) == without_intervals(both)
        assert part["locations"] == both["locations"]
        assert {w.split(":")[0] for w in warnings if status.routine(w)} == {"packaging", "glass"}
        # The rows of 2026 that the lists leave out aren't taken for the list's, nor the other way.
        now = {a["id"]: a["dates"] for a in part["areas"] if not a.get("fromAddresses")}
        assert now == old_rows
        published = as_published(part)
    # From its first day the next list is alone.
    part, warnings = spring(date(2027, 4, 1), 2, published=published)
    lists = [a for a in part["areas"] if a.get("fromAddresses") and a["kind"] != "household"]
    assert lists and all(a["dates"][0] >= "2027-04-01" for a in lists)
    assert not any(status.routine(w) for w in warnings)
    assert {a["id"] for a in part["areas"]} == {a["id"] for a in published["areas"]}


def rows_of(*files):
    rows = {}
    for mine in joined(*files):
        assert not rows.keys() & mine.keys()  # no row twice
        rows |= mine
    return rows


def test_addresses_the_next_list_leaves_out_day_by_day():
    """From the second day an address whose only pickup of the quarter was over a month ago has no
    date left, neither in the published data nor in the next list."""

    def left(part, day):
        """The pickups until the end of March that each line of January-March's lists is offered."""
        found = {}
        by_id = {place["id"]: place for place in part["locations"]}
        for kind in ("packaging", "glass"):
            for a in read(kind, f"addresses-{kind}-2027.xlsx", LISTS[kind]).addresses:
                own = {str(d) for d in a.dates if day <= d}
                hits = places.find(a.eldership, a.settlement, {a.street} - {""})
                if own and len(hits) == 1:
                    street = places.street(hits[0], a.street) if a.street else None
                    place = by_id[f"g{hits[0].code}"]
                    offers = offered(part, place, kind, street and street.label)
                    found[kind, a] = own <= {d for row in offers for d in row["dates"]}
        return found

    places = address_list._Places(REGISTRY, NEMENCINE.provider)
    published = as_published(spring(date(2027, 3, 24), 1, published=as_published(january()[0]))[0])
    lines = set()
    for day in (date(2027, 3, 25), date(2027, 3, 26), date(2027, 3, 29), date(2027, 3, 31)):
        part, _ = spring(day, 2, published=published, following=shorter_list)
        kept = left(part, day)
        assert all(kept.values())
        lines |= kept.keys()
        published = as_published(part)
    assert len(lines) > 100


def test_a_house_without_a_pickup_left_in_either_list():
    # On the 25th Ryto g. 2 had January's; a day later the published data has it no more.
    file, first = quarter(
        address("Ryto g.", "1", JAN), address("Ryto g.", "2", JAN), address("Lubinų g.", "1", FEB)
    )
    following = address("Ryto g.", "1", APR), address("Lubinų g.", "1", MAY)
    joined((file, first))
    parsed = [(file, ParseResult(first.areas)), quarter(*following)]
    assert rows_of(*parsed) == {"Tarandė (Ryto g.)": [JAN, APR], "Tarandė (Lubinų g.)": [FEB, MAY]}
    for row in first.areas:
        row.dates = set()
    parsed = [(file, ParseResult(first.areas)), quarter(address("Kelpių g.", "1", APR))]
    assert rows_of(*parsed) == {"Tarandė (Kelpių g.)": [APR]}


def replaced(before, after):
    """The rows when the list `after` is in place of `before`, whose rows are the published ones:
    the same as with both on the page."""
    file, first = quarter(*before)
    joined((file, first))
    rows = rows_of((file, ParseResult(first.areas)), quarter(*after))
    assert rows == rows_of(quarter(*before), quarter(*after))
    return rows


@pytest.mark.parametrize(
    ("before", "after", "rows"),
    [
        # Number 5 is new: it goes with the houses of its schedule. Number 2 is gone.
        (
            [("Ryto g.", "1", JAN), ("Ryto g.", "2", JAN), ("Ryto g.", "3", FEB)],
            [("Ryto g.", "1", APR), ("Ryto g.", "3", MAY), ("Ryto g.", "5", APR)],
            {"Tarandė (Ryto g. 1, 2, 5)": [JAN, APR], "Tarandė (Ryto g. 3)": [FEB, MAY]},
        ),
        # Lubinų g. goes on another route: neither its last pickup nor Kelpių g.'s is lost, and
        # nobody has to choose.
        (
            [("Ryto g.", "1", JAN), ("Lubinų g.", "1", JAN), ("Kelpių g.", "1", FEB)],
            [("Ryto g.", "1", APR), ("Lubinų g.", "1", MAY), ("Kelpių g.", "1", MAY)],
            {
                "Tarandė (Ryto g.)": [JAN, APR],
                "Tarandė (Lubinų g.)": [JAN, MAY],
                "Tarandė (Kelpių g.)": [FEB, MAY],
            },
        ),
        # One schedule becomes two, and two become one.
        (
            [("Ryto g.", "1", JAN), ("Lubinų g.", "1", JAN)],
            [("Ryto g.", "1", APR), ("Lubinų g.", "1", MAY)],
            {"Tarandė (Ryto g.)": [JAN, APR], "Tarandė (Lubinų g.)": [JAN, MAY]},
        ),
        (
            [("Ryto g.", "1", JAN), ("Lubinų g.", "1", FEB)],
            [("Ryto g.", "1", APR), ("Lubinų g.", "1", APR)],
            {"Tarandė (Ryto g.)": [JAN, APR], "Tarandė (Lubinų g.)": [FEB, APR]},
        ),
        # A street the next list doesn't have keeps its last pickup; so do houses without one, and
        # a street the register doesn't have.
        (
            [("Ryto g.", "1", JAN), ("Lubinų g.", "1", FEB)],
            [("Ryto g.", "1", APR)],
            {"Tarandė (Ryto g.)": [JAN, APR], "Tarandė (Lubinų g.)": [FEB]},
        ),
        (
            [("", "1", JAN), ("", "2", FEB), ("Naujoji 2-oji g.", "7", FEB)],
            [("", "1", APR), ("", "2", MAY), ("Naujoji 2-oji g.", "7", MAY)],
            {
                "Tarandė (be gatvės 1)": [JAN, APR],
                "Tarandė (be gatvės 2, Naujoji 2-oji g.)": [FEB, MAY],
            },
        ),
        # A line for the whole settlement, and then its houses; and the other way round.
        ([("", "", JAN)], [("", "1", APR), ("", "2", APR)], {"Tarandė": [JAN, APR]}),
        (
            [("", "", JAN)],
            [("Ryto g.", "1", APR), ("Lubinų g.", "1", MAY)],
            {"Tarandė (Ryto g.)": [JAN, APR], "Tarandė (Lubinų g.)": [JAN, MAY]},
        ),
        ([("", "1", JAN), ("", "2", JAN)], [("", "", APR)], {"Tarandė": [JAN, APR]}),
        (
            [("Ryto g.", "1", JAN), ("Lubinų g.", "1", FEB)],
            [("", "", APR)],
            {"Tarandė (Ryto g.)": [JAN, APR], "Tarandė (Lubinų g.)": [FEB, APR]},
        ),
        # The same for a street.
        (
            [("Ryto g.", "", JAN), ("Lubinų g.", "1", FEB)],
            [("Ryto g.", "1", APR), ("Ryto g.", "3", MAY), ("Lubinų g.", "1", APR)],
            {
                "Tarandė (Ryto g. 1)": [JAN, APR],
                "Tarandė (Ryto g. 3)": [JAN, MAY],
                "Tarandė (Lubinų g.)": [FEB, APR],
            },
        ),
        (
            [("Ryto g.", "1", JAN), ("Ryto g.", "3", FEB), ("Lubinų g.", "1", FEB)],
            [("Ryto g.", "", APR), ("Lubinų g.", "1", MAY)],
            {
                "Tarandė (Ryto g. 1)": [JAN, APR],
                "Tarandė (Ryto g. 3)": [FEB, APR],
                "Tarandė (Lubinų g.)": [FEB, MAY],
            },
        ),
    ],
)
def test_the_last_pickups_of_each_address(before, after, rows):
    assert replaced([address(*a) for a in before], [address(*a) for a in after]) == rows


@pytest.mark.parametrize(
    ("before", "after", "rows"),
    [
        # One line without a street next to others is a building of its own, not the settlement.
        (
            [("", "", JAN), ("Ryto g.", "1", FEB)],
            [("Ryto g.", "1", APR), ("Lubinų g.", "1", MAY)],
            {"Tarandė (Ryto g.)": [FEB, APR], "Tarandė (Lubinų g.)": [MAY]},
        ),
        (
            [("Ryto g.", "", JAN), ("Ryto g.", "1", FEB)],
            [("Ryto g.", "1", APR), ("Ryto g.", "3", MAY)],
            {"Tarandė (Ryto g. 1)": [FEB, APR], "Tarandė (Ryto g. 3)": [MAY]},
        ),
    ],
)
def test_a_line_without_a_number_next_to_others_says_nothing_about_them(before, after, rows):
    assert (
        rows_of(quarter(*(address(*a) for a in before)), quarter(*(address(*a) for a in after)))
        == rows
    )


def test_the_last_pickups_of_places_the_register_or_the_next_list_lacks():
    def there(*days):
        return address("", "1", *days, settlement="Nesamos k.")

    here = address("Ryto g.", "1", JAN), address("Ryto g.", "1", APR)
    # The rows of a place the register doesn't have can still be chosen from the list of rows.
    assert replaced([here[0], there(FEB)], [here[1], there(MAY)]) == {
        "Tarandė": [JAN, APR],
        "Nesamos k.": [FEB, MAY],
    }
    elsewhere = address("", "1", FEB, settlement="Aleksandravo k.")
    assert replaced([here[0], elsewhere], [here[1]]) == {
        "Tarandė": [JAN, APR],
        "Aleksandravas": [FEB],
    }


def test_a_list_that_is_gone_is_not_the_schedule_before_the_lists():
    file, first = quarter(address("Ryto g.", "1", JAN))
    joined((file, first))
    parsed = [(file, ParseResult(first.areas)), quarter(address("Ryto g.", "1", APR))]
    ids, [warning] = address_list.join(parsed, REGISTRY, NEMENCINE.provider, lambda keep: [])
    assert not ids and "no schedule before the list of addresses found" in warning


def test_the_houses_a_row_names():
    def lines(name, **labels):
        return address_list._lines(Area("glass", name), "Riešė", {"": "be gatvės", **labels})

    assert lines("Riešė") == [("", "")]
    streets = {"s1": "Sodų 5-oji g.", "s2": "Sodų g.", "v1": "Sodų g. takas"}
    name = "Riešė (be gatvės 2, 3, Sodų 5-oji g. 1, 3 K2, 9A, Sodų g., Sodų g. takas 4)"
    assert lines(name, **streets) == [
        ("", "2"),
        ("", "3"),
        ("s1", "1"),
        ("s1", "3 K2"),
        ("s1", "9A"),
        ("s2", ""),
        ("v1", "4"),
    ]


def test_from_the_first_day_of_the_list_only_its_dates_count():
    # The old schedule's pickup of 2 January stays, the one of 19 January is the list's to give.
    old = Area(
        kind="household",
        name="Aleksandravas",
        district="Avižienių",
        group=HOUSES,
        dates={date(2027, 1, 2), date(2027, 1, 19)},
    )
    listed = AddressList(
        areas=[],
        addresses=[address("Aleksandravo g.", "11", JAN, settlement="Aleksandravo k.")],
    )
    parsed = [
        (SourceFile("household", "old", ""), ParseResult([old])),
        (SourceFile("household", "new", ""), listed),
    ]
    address_list.join(parsed, REGISTRY, NEMENCINE.provider, pytest.fail)
    [row] = listed.areas
    assert row.id == old.id and row.dates == {date(2027, 1, 2), JAN}


def test_the_row_before_is_the_one_all_the_streets_had():
    schedule = {"candidates": ["a", "b"], "streets": {"s1": ["a"], "s2": ["a", "b"], "s3": ["b"]}}

    def before(*streets, apartments=()):
        return address_list._row_before(schedule, frozenset(streets), set(apartments))

    assert before("s1", "s2") == "a"
    assert before("s1", "s3") is None
    # Two rows, and nothing says which one: neither.
    assert before("s2") is None
    # A street the schedule didn't name had the rows of the settlement.
    assert before("s1", "s9") == "a" and before("s9") is None
    one = {"area": "a", "streets": {"s1": ["b"]}}
    assert address_list._row_before(one, frozenset({"s9"}), set()) == "a"
    assert address_list._row_before(one, frozenset({"s1", "s9"}), set()) is None
    # An apartment building's row isn't the houses'.
    assert before("s2", apartments=["b"]) == "a"
    assert before(apartments=["a"]) == "b" and before() is None


def test_the_newest_older_file_counts():
    def old(name, day):
        area = Area("household", name, district="Bezdonių", group=HOUSES, dates={day})
        return SourceFile("household", name, ""), ParseResult([area])

    summer, autumn = old("Blūdikalnis", date(2026, 9, 1)), old("Blūdikalnis ", date(2026, 12, 1))
    summer[1].areas[0].weekday = "Antradienis"
    summer[1].areas[0].name = "Blūdikalnis (visi)"
    listed = AddressList([], addresses=[address("", "1", JAN, settlement="Aleksandravo k.")])
    parsed = [autumn, summer, (SourceFile("household", "new", ""), listed)]
    ids, _ = address_list.join(parsed, REGISTRY, NEMENCINE.provider, pytest.fail)
    assert ids == {a.id for a in autumn[1].areas} and not summer[1].areas


def test_an_apartment_buildings_row_by_street_keeps_its_id():
    # The list has the street, for its houses: whoever chose the apartment buildings' row there
    # keeps it.
    old = [
        Area("household", "Tarandė", district="Avižienių", group=HOUSES, dates={date(2026, 12, 1)}),
        Area(
            "household",
            "Tarandės k. (Kelpių g.)",
            district="Avižienių",
            group=APARTMENTS,
            dates={date(2026, 12, 2)},
        ),
    ]
    ids = [row.id for row in old]
    listed = AddressList([], addresses=[address("Kelpių g.", "1", JAN)])
    parsed = [
        (SourceFile("household", "old", ""), ParseResult(old)),
        (SourceFile("household", "new", ""), listed),
    ]
    kept, _ = address_list.join(parsed, REGISTRY, NEMENCINE.provider, pytest.fail)
    assert kept == {ids[1]} and [row.id for row in parsed[0][1].areas] == ids[1:]


def test_only_rows_in_force_of_another_schedule_come_from_the_published_data():
    asked = []
    listed = AddressList([], addresses=[address("Ryto g.", "1", JAN)])
    parsed = [(SourceFile("packaging", "", ""), listed)]
    address_list.join(parsed, REGISTRY, NEMENCINE.provider, lambda keep: asked.append(keep) or [])
    [keep] = asked
    row = {"kind": "packaging", "current": True}
    assert keep(row)
    assert not keep({**row, "current": False}) and not keep({**row, "fromAddresses": True})
    assert not keep({**row, "kind": "glass"})


def test_streets_by_the_register():
    places = address_list._Places(REGISTRY, NEMENCINE.provider)
    village = next(s for s in REGISTRY.settlements if s.name == "Tarandė")
    twins = dataclasses.replace(
        village,
        code=1,
        streets=[
            Street(1, "Liepų", "g."),
            Street(2, "Liepų", "g."),
            Street(3, "Adomo Mickevičiaus", "g."),
        ],
    )
    # Two of one name: not one of them at random. An initial can only be the full name.
    assert places.street(twins, "Liepų g.") is None
    assert places.street(twins, "A. Mickevičiaus g.").code == 3


def test_a_row_read_twice_knows_its_places():
    plain = Area("packaging", "Tarandė", district="Avižienių", dates={JAN})
    known = Area("packaging", "Tarandė", district="Avižienių", dates={FEB})
    known.listed, known.from_addresses = [ListedPlace(38686)], True
    [row] = build.merge_areas([plain, known])
    assert row.dates == {JAN, FEB} and row.listed and row.from_addresses


def test_without_a_list_nothing_changes():
    text = ParseResult(areas=[])
    parsed = [(SourceFile("packaging", "", ""), text)]
    assert address_list.join(parsed, REGISTRY, NEMENCINE.provider, pytest.fail) == (set(), [])
    assert parsed == [(SourceFile("packaging", "", ""), text)]
