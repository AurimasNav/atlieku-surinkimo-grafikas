"""Panevėžio RATC: the page, the three layouts of its spreadsheets, the places of Pasvalio r.,
Rokiškio r., Biržų r. and Panevėžio r., next year and the published file."""

import copy
import dataclasses
import hashlib
import io
import json
from collections import Counter, defaultdict
from datetime import date
from functools import cache
from urllib.parse import unquote, urlsplit

import openpyxl
import pytest
from test_parsers import FIXTURES, fixture

from schedule_pipeline import pratc, pratc_word, status, tratc
from schedule_pipeline.build import build_dataset, merge_parts
from schedule_pipeline.locations import Index
from schedule_pipeline.model import Area, ParseResult, SourceFile
from schedule_pipeline.registry import Registry

TODAY = date(2026, 11, 21)
PAGE = fixture("pratc/page.html").decode("utf-8")
# The files the page links, as saved in fixtures/pratc/.
FILES = {
    "Bendro ir individualaus naudojimo mišrių kom- atliekų kont- aptarnavimo grafikas.xlsx": (
        "pasvalio-r-mka.xlsx"
    ),
    "Individualaus naudojimo pakuočių konteinerių aptarnavimo grafikas.xlsx": (
        "pasvalio-r-pakuotes.xlsx"
    ),
    "Maisto atliekų konteinerių aptarnavimo grafikas_Pasvalio r-.xlsx": "pasvalio-r-maistas.xlsx",
    "Mišrių komunalinių atliekų surinkimo grafikas.xlsx": "rokiskio-r-mka.xlsx",
    "Pakuočių konteinerių (individualių valdų) aptarnavimo grafikas.xlsx": (
        "rokiskio-r-pakuotes.xlsx"
    ),
    "Maisto atliekų surinkimo grafikas_Rokiškio r-.xlsx": "rokiskio-r-maistas.xlsx",
    "INDIVIDUALIŲ VALDŲ mišrių kom- ir pakuočių atliekų kont- aptarnavimo grafikas.xlsx": (
        "birzu-r-individualios.xlsx"
    ),
    "NAUJAS Maisto atliekų konteinerių aptranavimo grafikas_Biržų r-.xlsx": "birzu-r-maistas.xlsx",
    "Pakuočių konteinerių (individualių valdų) aptarnavimo grafikas1.xlsx": (
        "panevezio-r-pakuotes.xlsx"
    ),
    "Pakuočių stiklo konteinerių (individualių valdų) aptarnavimo grafikas.xlsx": (
        "panevezio-r-stiklas.xlsx"
    ),
    "Mišrių komunalinių grafikas1.doc": "panevezio-r-mka.doc",
    "2027 m- mišrių komunalinių atliekų išvežimo grafikas (iki 2027-07).xlsx": (
        "panevezio-r-mka-2027.xlsx"
    ),
    "Maisto atliekų surinkimo ir BN konteinerių plovimo grafikas Biržų r-.xlsx": (
        "birzu-r-maistas-2027.xlsx"
    ),
    "Maisto atliekų konteinerių aptarnavimo grafikas Panevėžio r-.xlsx": "panevezio-r-maistas.xlsx",
    "Maisto atliekų surinkimo ir BN konteinerių plovimo grafikas Panevėžio r-.xlsx": (
        "panevezio-r-maistas-2027.xlsx"
    ),
}
REGISTRIES = {
    "pasvalys": "registry-pasvalio-r-2026-11-21.json",
    "rokiskis": "registry-rokiskio-r-2026-11-21.json",
    "birzai": "registry-birzu-r-2026-11-21.json",
    "panevezio-r": "registry-panevezio-r-2026-11-21.json",
}
# The page in December 2026: Panevėžio r.'s mixed waste for January to July 2027, a spreadsheet,
# linked above the 2026 Word document.
MKA_2027 = "panevezio-r-mka-2027.xlsx"
DOC_ITEM = (
    '<li>Mišrių komunalinių atliekų surinkimo <a href="/uploads/rinkliava/pan_raj/2026%20grafikai/'
    'Mi%C5%A1ri%C5%B3%20komunalini%C5%B3%20grafikas1.doc">grafikas</a></li>'
)
PAGE_2027 = PAGE.replace(
    DOC_ITEM,
    '<li>Mišrių komunalinių atliekų surinkimo <a href="/uploads/2027%20m-%20mi%C5%A1ri%C5%B3%20'
    'komunalini%C5%B3%20atliek%C5%B3%20i%C5%A1ve%C5%BEimo%20grafikas%20(iki%202027-07).xlsx">'
    f"grafikas</a></li>\n{DOC_ITEM}",
)

# The page on 1 January 2027: the food waste files also say when shared containers are washed.
FOOD_2027 = "birzu-r-maistas-2027.xlsx"
FOOD_ITEM = (
    "<li>Maisto atliekų konteinerių aptarnavimo ir bendro naudojimo konteinerių plovimo ir "
    'dezinfekavimo <a href="/uploads/Maisto%20atliek%C5%B3%20surinkimo%20ir%20BN%20konteineri%C5%B3'
    '%20plovimo%20grafikas%20Bir%C5%BE%C5%B3%20r-.xlsx">grafikas</a></li>'
)


def with_item(heading, item):
    """The page with one more item at the start of a municipality's section."""
    at = PAGE.index("<li", PAGE.index(heading))
    return PAGE[:at] + item + PAGE[at:]


def serve(url, timeout=0):
    """The saved files, as pratc.http.get."""
    return fixture(f"pratc/{FILES[unquote(urlsplit(url).path).rsplit('/', 1)[-1]]}")


def saved(municipality, name, page=PAGE):
    """A saved file as the page links it."""
    files, _ = pratc.find_files(page)
    source = next(f for m, f, _ in files if m is municipality and FILES[f.file_name] == name)
    return source, fixture(f"pratc/{name}")


def parsed(municipality, name):
    """A file's rows; read only, shared by the tests."""
    return _parsed(municipality.provider.id, name)


@cache
def _parsed(key, name):
    municipality = pratc.BY_ID[key]
    return pratc.parse_file(*saved(municipality, name), municipality)


def registry(municipality):
    return Registry.load(FIXTURES / "pratc" / REGISTRIES[municipality.provider.id])


def build(municipality, today=TODAY, keep_days=31, page=PAGE):
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(pratc.http, "get", serve)
        source = pratc.source(municipality, lambda: page)
        files, warnings = source.download(today, keep_days)
        data, more = build_dataset(files, registry(municipality), today, keep_days, source)
    return files, data, warnings + more


@pytest.fixture(scope="module")
def parts():
    return {m.provider.id: build(m) for m in pratc.MUNICIPALITIES}


@pytest.fixture(scope="module")
def whole_year():
    """Every date of 2026 kept."""
    return {m.provider.id: build(m, keep_days=366)[1] for m in pratc.MUNICIPALITIES}


def place(data, name, kind=None, district=None):
    return next(
        loc
        for loc in data["locations"]
        if loc["name"] == name
        and kind in (None, loc["type"])
        and district in (None, loc["district"])
    )


def row(data, area_id):
    return next(a for a in data["areas"] if a["id"] == area_id)


def area_of(data, location, kind="household"):
    return row(data, location["schedule"][kind]["area"])


def street_rows(data, town, kind, label):
    """The rows of a street of a town; None if the app is left to offer the town's rows."""
    location = place(data, town, "m.")
    key = next(key for key, text in location["streets"] if text == label)
    return location["schedule"][kind]["streets"].get(key)


# --- the page ----------------------------------------------------------------------------


def test_finds_the_files_of_individual_houses():
    files, warnings = pratc.find_files(PAGE)
    found = {(m.label, f.kind, FILES[f.file_name], year) for m, f, year in files}
    assert found == {
        ("Pasvalio r.", "household", "pasvalio-r-mka.xlsx", 2026),
        ("Pasvalio r.", "packaging", "pasvalio-r-pakuotes.xlsx", 2026),
        ("Pasvalio r.", "food", "pasvalio-r-maistas.xlsx", 2026),
        ("Rokiškio r.", "household", "rokiskio-r-mka.xlsx", 2026),
        ("Rokiškio r.", "packaging", "rokiskio-r-pakuotes.xlsx", 2026),
        ("Rokiškio r.", "food", "rokiskio-r-maistas.xlsx", 2026),
        ("Biržų r.", "household", "birzu-r-individualios.xlsx", 2026),
        # Linked from /uploads/ without a year: read from its title.
        ("Biržų r.", "food", "birzu-r-maistas.xlsx", None),
        # Panevėžio r.: its mixed waste is a Word document.
        ("Panevėžio r.", "household", "panevezio-r-mka.doc", 2026),
        ("Panevėžio r.", "packaging", "panevezio-r-pakuotes.xlsx", 2026),
        ("Panevėžio r.", "glass", "panevezio-r-stiklas.xlsx", 2026),
        ("Panevėžio r.", "food", "panevezio-r-maistas.xlsx", 2026),
    }
    assert warnings == []
    assert all(f.url.startswith("https://www.pratc.lt/uploads/") for _, f, _ in files)
    # Not the link without text next to Biržų r.'s food waste file (an old file, which
    # answers 403), nor shared containers, businesses, textiles, cemeteries or bulky waste.
    assert not any("atnaujintas" in f.file_name for _, f, _ in files)


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("Mišrių komunalinių atliekų surinkimo grafikas", "household"),
        ("Pakuočių (individualių valdų) konteinerių aptarnavimo grafikas", "packaging"),
        ("Pakuočių (stiklo) atliekų konteinerių aptarnavimo grafikas", "glass"),
        ("Pakuočių ir stiklo atliekų iš INDIVIDUALIŲ VALDŲ išvežimo grafikas", "packaging"),
        ("Mišrių komunalinių ir pakuočių atliekų konteinerių grafikas", "household"),
        ("Maisto atliekų surinkimo grafikas", "food"),
        ("Didelių gabaritų atliekų surinkimo grafikas apvažiavimo būdu", None),
    ],
)
def test_the_kind_of_a_file_by_its_item(text, kind):
    assert pratc.file_kind(text) == kind


def test_a_file_of_pickups_that_also_says_when_containers_are_washed():
    """The items of 2027: the washing is of shared containers, the pickups of everyone's."""

    def found(item):
        files, warnings = pratc.find_files(with_item("Biržų r. atliekų", item))
        assert warnings == []
        return len(files) - len(pratc.find_files(PAGE)[0])

    files, _ = pratc.find_files(with_item("Biržų r. atliekų", FOOD_ITEM))
    assert ("Biržų r.", "food", FOOD_2027) in {
        (m.label, f.kind, FILES[f.file_name]) for m, f, _ in files
    }
    link = '<li>{} <a href="/uploads/x.xlsx">grafikas</a></li>'
    for item in (
        "Maisto atliekų surinkimo ir bendro naudojimo konteinerių plovimo",
        "Maisto atliekų išvežimo ir bendro naudojimo konteinerių plovimo (dezinfekavimo)",
        "Maisto atliekų surinkimo ir bendro naudojimo konteinerių plovimo, dezinfekavimo",
    ):
        assert found(link.format(item)) == 1, item
    for other in (
        # The washing alone, and the pickups of what isn't read.
        "Maisto atliekų konteinerių plovimo ir dezinfekavimo",
        "Maisto atliekų surinkimo bendro naudojimo konteinerių plovimo",
        "Bendro naudojimo pakuočių atliekų surinkimo konteinerių plovimo ir dezinfekavimo",
        "Bendro naudojimo maisto atliekų surinkimo ir bendro naudojimo konteinerių plovimo",
        "Tekstilės ir pakuočių atliekų surinkimo ir bendro naudojimo konteinerių plovimo",
        "Kapinių mišrių atliekų surinkimo ir bendro naudojimo konteinerių plovimo (dezinfekavimo)",
        # Panevėžio r.'s item as the page has it, and shared containers in other words.
        "Bendro naujdojimo mišrių komunalinių atliekų surinkimo konteinerių plovimo ir "
        "dezinfekavimo",
        "Daugiabučių namų maisto atliekų surinkimo ir konteinerių plovimo",
    ):
        assert found(link.format(other)) == 0, other


def test_a_word_document_of_a_kind_that_is_read_is_reported():
    html = PAGE.replace("Pasvalio%20r-.xlsx", "Pasvalio%20r-.docx")  # Pasvalio r.'s food waste file
    _, warnings = pratc.find_files(html)
    assert warnings == [
        "Pasvalio r.: Maisto atliekų konteinerių aptarnavimo grafikas_Pasvalio r-.docx: "
        "not a spreadsheet; not read"
    ]
    # Panevėžio r.'s mixed waste in another format than the Word 97-2003 document or the
    # spreadsheet it reads.
    html = PAGE.replace("grafikas1.doc", "grafikas1.docx")
    files, warnings = pratc.find_files(html)
    assert warnings == [
        "Panevėžio r.: Mišrių komunalinių grafikas1.docx: not a Word 97-2003 document or a "
        "spreadsheet; not read"
    ]
    assert not any(f.kind == "household" for m, f, _ in files if m is pratc.PANEVEZIO_R)


def test_a_spreadsheet_of_a_kind_published_as_a_document():
    """Panevėžio r.'s mixed waste: a Word document for 2026, a spreadsheet for January to July
    2027, each read in its own format (parse_file)."""
    files, warnings = pratc.find_files(PAGE_2027)
    mixed = [
        (FILES[f.file_name], year, pratc.is_document(f))
        for m, f, year in files
        if m is pratc.PANEVEZIO_R and f.kind == "household"
    ]
    assert mixed == [(MKA_2027, 2027, False), ("panevezio-r-mka.doc", 2026, True)]
    assert not [w for w in warnings if w.startswith("Panevėžio r.")]


def test_the_year_of_a_file_without_one_in_its_link():
    assert pratc.content_year(fixture("pratc/birzu-r-maistas.xlsx")) == 2026
    assert pratc.content_year(fixture("pratc/birzu-r-individualios.xlsx")) == 2026
    assert pratc.content_year(fixture("pratc/panevezio-r-mka.doc")) == 2026
    assert pratc.content_year(b"<html>Not found</html>") is None


def test_reads_this_year_and_later():
    def file(kind, name):
        return SourceFile(kind, f"https://www.pratc.lt/uploads/{name}", name)

    files = [
        (file("household", "a.xlsx"), 2025),
        (file("household", "b.xlsx"), 2026),
        (file("household", "c.xlsx"), 2027),
        (file("packaging", "d.xlsx"), 2026),
        (file("packaging", "e.xlsx"), 2026),  # a correction linked after the first
        (file("food", "f.xlsx"), None),
    ]
    selected, warnings = pratc.select_files(files, pratc.PASVALYS, TODAY)
    assert [f.file_name for f in selected] == ["b.xlsx", "c.xlsx", "e.xlsx"]
    assert warnings == [
        "Pasvalio r.: f.xlsx: no year in its link or titles; not read",
        "Pasvalio r.: d.xlsx: not read, e.xlsx is a newer packaging schedule for 2026",
    ]
    # In January, before next year's files: the newest (combine warns).
    selected, warnings = pratc.select_files(files[:2], pratc.PASVALYS, date(2027, 1, 5))
    assert [f.file_name for f in selected] == ["b.xlsx"]
    assert warnings == []


def test_a_waste_type_without_a_schedule_of_this_year():
    """By the rows: Panevėžio r.'s glass had a file of its own in 2026 and is in the packaging
    file in 2027."""

    def file(kind, *years):
        rows = [
            Area(k, f"{k} {year}", dates={date(year, 1, 5), date(year, 12, 21)})
            for k, year in years
        ]
        return SourceFile(kind, "", f"{kind}.xlsx"), ParseResult(rows)

    def said(municipality, *files, day=date(2027, 1, 1)):
        bare = dataclasses.replace(municipality, min_areas={})
        found = pratc.combine(copy.deepcopy(list(files)), registry(municipality), day, bare)
        return [w for w in found if "on the page" in w]

    glass = file("glass", ("glass", 2026))
    both = file("packaging", ("packaging", 2027), ("glass", 2027))
    assert said(pratc.PANEVEZIO_R, glass, both) == []
    missing = ["Panevėžio r.: no glass schedule for 2027 on the page"]
    # The packaging file of 2027 without its glass, or with one of 2026 only.
    assert said(pratc.PANEVEZIO_R, glass, file("packaging", ("packaging", 2027))) == missing
    old = file("packaging", ("packaging", 2027), ("glass", 2026))
    assert said(pratc.PANEVEZIO_R, old) == missing
    # Until the year starts there is nothing to report, nor is there with next year's.
    december = date(2026, 12, 31)
    assert (
        said(pratc.PANEVEZIO_R, glass, file("packaging", ("packaging", 2026)), day=december) == []
    )
    food = file("food", ("food", 2026))
    assert said(pratc.PASVALYS, food, both) == [
        "Pasvalio r.: no food schedule for 2027 on the page"
    ]


# --- the spreadsheets --------------------------------------------------------------------


def test_routes_of_a_whole_year():
    result = parsed(pratc.PASVALYS, "pasvalio-r-mka.xlsx")
    assert len(result.areas) == 31
    assert {a.kind for a in result.areas} == {"household"}
    first = result.areas[0]
    assert first.name == "Pasvalio apylinkių sen.: Diliauskų k., Kiemelių k., Papyvesių k."
    assert min(first.dates) == date(2026, 1, 5) and max(first.dates) == date(2026, 12, 21)
    assert len(first.dates) == 26 and first.weekday == "Pirmadienis"
    # The last row, "BENDRO NAUDOJIMO KONTEINERIAI: ..." with weekdays for dates.
    assert result.warnings == [
        "Bendro ir individualaus naudojimo mišrių kom- atliekų kont- aptarnavimo grafikas.xlsx "
        "[Pasvalio raj. MKA 2026] row 34: shared containers; not read"
    ]


def test_a_sheet_per_waste_type_named_by_its_title():
    result = parsed(pratc.PASVALYS, "pasvalio-r-pakuotes.xlsx")
    kinds = [a.kind for a in result.areas]
    # The sheets are "... AŽ ind. mišri pak" (mixed packaging) and "... AŽ ind. stiklas".
    assert kinds.count("packaging") == 10 and kinds.count("glass") == 30
    result = parsed(pratc.ROKISKIS, "rokiskio-r-pakuotes.xlsx")
    kinds = [a.kind for a in result.areas]
    assert kinds.count("packaging") == 14 and kinds.count("glass") == 42
    # The notes under the tables ("Taip pat ... galite rasti ...") are no routes.
    assert result.warnings == []
    result = parsed(pratc.PANEVEZIO_R, "panevezio-r-stiklas.xlsx")
    assert {a.kind for a in result.areas} == {"glass"} and len(result.areas) == 48
    # Nor the waste code under the table ("KODAS | 20 01 02 02").
    assert result.warnings == []


def test_a_rule_and_a_row_of_days_per_route():
    result = parsed(pratc.ROKISKIS, "rokiskio-r-mka.xlsx")
    assert len(result.areas) == 18
    first = result.areas[0]
    assert first.name.startswith("Degenių k., Rumpiškėnų, Rimgaudiškio k.")
    # "Pirmą mėnesio ketvirtadienį": the first Thursday of each month.
    assert sorted(first.dates)[:3] == [date(2026, 1, 1), date(2026, 2, 5), date(2026, 3, 5)]
    assert len(first.dates) == 12 and first.weekday == "Ketvirtadienis"
    # The routes of shared containers have a rule ("Kiekvieną mėnesio pirmadienį") and no days.
    assert [w.rsplit(": ", 1)[-1] for w in result.warnings] == ["shared containers; not read"] * 4


def test_a_day_the_rule_does_not_allow_is_reported():
    workbook = openpyxl.load_workbook(io.BytesIO(fixture("pratc/rokiskio-r-mka.xlsx")))
    workbook.active["C10"] = 2  # 2 January 2026 is a Friday, the rule says Thursday
    content = io.BytesIO()
    workbook.save(content)
    source, _ = saved(pratc.ROKISKIS, "rokiskio-r-mka.xlsx")
    result = pratc.parse_file(source, content.getvalue(), pratc.ROKISKIS)
    assert any(
        w.endswith("row 10: 2026-01-02 isn't a day of the rule 'Pirmą mėnesio ketvirtadienį'")
        for w in result.warnings
    )


def test_days_typed_with_a_dot_as_their_cell_shows_them():
    """Rokiškio r. 2027: "6.20" for the first and the third Tuesday, which the spreadsheet
    keeps as the number 6.2 and shows as 6.20 (its format "0.00"), as 14.28 is 14.28."""
    source, _ = saved(pratc.ROKISKIS, "rokiskio-r-mka.xlsx")

    def route(number_format):
        workbook = openpyxl.load_workbook(io.BytesIO(fixture("pratc/rokiskio-r-mka.xlsx")))
        cell = workbook.active["C12"]  # January of "Pirmą ir trečią antradienį": "6,20"
        cell.value, cell.number_format = 6.2, number_format
        content = io.BytesIO()
        workbook.save(content)
        result = pratc.parse_file(source, content.getvalue(), pratc.ROKISKIS)
        found = next(a for a in result.areas if a.name.startswith("Sinagogų-Mikėno"))
        return found, result.warnings

    found, warnings = route("0.00")
    assert sorted(d for d in found.dates if d.month == 1) == [date(2026, 1, 6), date(2026, 1, 20)]
    assert not [w for w in warnings if "isn't a day of the rule" in w]
    # Shown as 6.2, it is no list of days.
    with pytest.raises(ValueError, match="unrecognised day list: 6.2"):
        route("General")
    # A whole number stays a number: 7 under "0.00" is the 7th.
    sheet = openpyxl.Workbook().active
    sheet["A1"], sheet["B1"] = 7.0, 6.2
    sheet["A1"].number_format = sheet["B1"].number_format = "0.00"
    assert pratc._as_shown(sheet, [[7.0, 6.2]]) == [[7.0, "6.20"]]


def test_a_block_of_twelve_months_per_place():
    result = parsed(pratc.BIRZAI, "birzu-r-individualios.xlsx")
    assert len(result.areas) == 46 * 3
    papilys = [a for a in result.areas if a.name.startswith("Papilys, Valkiškiai")]
    assert {a.kind: len(a.dates) for a in papilys} == {"household": 13, "packaging": 13, "glass": 5}
    household = next(a for a in papilys if a.kind == "household")
    assert min(household.dates) == date(2026, 1, 14) and max(household.dates) == date(2026, 12, 16)
    # A town's route: twice a month for mixed waste, once for packaging.
    town = [a for a in result.areas if a.name.startswith("Biržų miestas: Alyvų g.")]
    assert {a.kind: len(a.dates) for a in town} == {"household": 26, "packaging": 13, "glass": 4}


def test_the_individual_part_of_a_cell_with_shared_containers():
    result = parsed(pratc.ROKISKIS, "rokiskio-r-maistas.xlsx")
    names = [a.name for a in result.areas]
    # "Individualūs: ... Bendro naudojimo: ...": only the first part; a row of shared
    # containers only isn't read.
    assert len(names) == 2
    assert names[0].startswith("Kavoliškio k., Parokiškės k., Serapiniškio k. Rokiškio m. - ")
    assert not any("Bendro" in name or "Individual" in name for name in names)
    assert result.warnings[-1].endswith("row 5: shared containers; not read")
    result = parsed(pratc.PASVALYS, "pasvalio-r-maistas.xlsx")
    assert [a.name for a in result.areas] == [
        "Ąžuolynės kaimas, Aukštikalnių kaimas, Pasvalio miestas"
    ]
    # Biržų r.: its shared containers' rows have days that aren't days ("1, 8, 22 29").
    assert len(parsed(pratc.BIRZAI, "birzu-r-maistas.xlsx").areas) == 3


def edited(name, cell, value):
    workbook = openpyxl.load_workbook(io.BytesIO(fixture(f"pratc/{name}")))
    workbook.active[cell] = value
    content = io.BytesIO()
    workbook.save(content)
    return content.getvalue()


@pytest.mark.parametrize(
    ("municipality", "name", "cell"),
    [
        (pratc.PASVALYS, "pasvalio-r-mka.xlsx", "D3"),
        (pratc.ROKISKIS, "rokiskio-r-mka.xlsx", "D10"),
        (pratc.BIRZAI, "birzu-r-individualios.xlsx", "C16"),
    ],
)
def test_unreadable_days_fail_loudly(municipality, name, cell):
    source, _ = saved(municipality, name)
    with pytest.raises(ValueError):
        pratc.parse_file(source, edited(name, cell, "kas antrą savaitę"), municipality)


def test_the_year_of_the_link_must_be_the_year_of_the_dates():
    source, content = saved(pratc.PASVALYS, "pasvalio-r-mka.xlsx")
    source = SourceFile(source.kind, source.url.replace("2026%20grafikai", "2027%20grafikai"), "x")
    with pytest.raises(ValueError, match="the link says 2027"):
        pratc.parse_file(source, content, pratc.PASVALYS)


def test_a_waste_type_the_file_does_not_have_fails():
    source, content = saved(pratc.PANEVEZIO_R, "panevezio-r-pakuotes.xlsx")
    source = SourceFile("glass", source.url, source.file_name)
    with pytest.raises(ValueError, match="packaging in a glass file"):
        pratc.parse_file(source, content, pratc.PANEVEZIO_R)


def test_a_packaging_file_with_a_sheet_of_glass():
    """Panevėžio r. 2027: one packaging file with a sheet per waste type, as Pasvalio r.'s and
    Rokiškio r.'s, instead of a file of each."""
    source, content = saved(pratc.PANEVEZIO_R, "panevezio-r-pakuotes.xlsx")
    workbook = openpyxl.load_workbook(io.BytesIO(content))
    glass = openpyxl.load_workbook(io.BytesIO(fixture("pratc/panevezio-r-stiklas.xlsx"))).active
    sheet = workbook.create_sheet(glass.title)
    for values in glass.iter_rows(values_only=True):
        sheet.append(values)
    both = io.BytesIO()
    workbook.save(both)
    result = pratc.parse_file(source, both.getvalue(), pratc.PANEVEZIO_R)
    assert Counter(a.kind for a in result.areas) == {"packaging": 16, "glass": 48}


# --- Panevėžio r.'s mixed waste in 2027: a spreadsheet ---------------------------------------


def mixed_2027(**cells):
    """The rows of Panevėžio r.'s 2027 mixed waste spreadsheet, with some cells changed."""
    source, content = saved(pratc.PANEVEZIO_R, MKA_2027, PAGE_2027)
    if cells:
        workbook = openpyxl.load_workbook(io.BytesIO(content))
        for cell, value in cells.items():
            workbook.active[cell] = value
        changed = io.BytesIO()
        workbook.save(changed)
        content = changed.getvalue()
    return pratc.parse_file(source, content, pratc.PANEVEZIO_R)


def test_the_mixed_waste_spreadsheet_of_panevezio_r():
    """22 routes from January to July 2027, in the layout of the other spreadsheets, with notes
    on lines of their own in two route cells (_route_notes)."""
    result = mixed_2027()
    assert result.warnings == []
    assert {a.kind for a in result.areas} == {"household"}
    assert {d.year for a in result.areas for d in a.dates} == {2027}
    rows = {a.name: a for a in result.areas}
    # Route 3, and "Panevėžio aplinkl. 201, Šeškų k., aptarnaujamas 01.14; 02.11; ...; 07.01,29;"
    # under it: a house of the route with days of its own, a row of its own (23 rows).
    assert len(rows) == 23
    route = next(a for name, a in rows.items() if name.startswith("Paįstrio sen.: Šeškų k."))
    assert route.name.endswith(
        "Velžio sen.: Dembavos k., Karužiškių k., Keravos k., Oželių k., "
        "Pakalnių k., Velželio k., Vyčių k."
    )
    assert len(route.dates) == 15 and route.weekday == "Ketvirtadienis"
    house = rows["Panevėžio aplinkl. 201, Šeškų k."]
    assert sorted(house.dates) == [
        date(2027, month, day)
        for month, day in ((1, 14), (2, 11), (3, 11), (4, 8), (5, 6), (6, 3), (7, 1), (7, 29))
    ]
    assert house.dates < route.dates and house.weekday == "Ketvirtadienis"
    # Route 5: "* Vietoje 2027m. sausio 1d. aptarnausime sausio 2d.*", which its days have.
    route = next(a for name, a in rows.items() if name.startswith("Panevėžio sen.: Piniavos k."))
    assert route.name.endswith("Velžio seniūnija: Kirkūnų k., Liūdynės k., Staniūnų k., Velžio k.")
    assert sorted(d for d in route.dates if d.month == 1) == [
        date(2027, 1, 2),
        date(2027, 1, 15),
        date(2027, 1, 29),
    ]


def test_notes_in_a_route_cell():
    def route_5(result):
        return next(a for a in result.areas if a.name.startswith("Panevėžio sen.: Piniavos k."))

    def january(area):
        return sorted(d.day for d in area.dates if d.month == 1)

    # The day a note moves is taken out of the route's days, the other put in.
    assert january(route_5(mixed_2027(C7="1; 15; 29"))) == [2, 15, 29]
    # A note for some of the route's places isn't applied: it stays in the route's places,
    # where it is reported as a part not read.
    note = "* Vietoje 2027m. sausio 1d. Velžio gyvenvietę aptarnausime sausio 2d.*"
    text = f"Panevėžio sen.: Piniavos k., Skynimų k.\nVelžio sen.: Velžio k.\n{note}"
    route = route_5(mixed_2027(B7=text, C7="1; 15; 29"))
    assert january(route) == [1, 15, 29] and route.name.endswith(note)
    unknown: list[str] = []
    read_row(route.name, pratc.PANEVEZIO_R, unknown)
    assert unknown and all("Vietoje" in u or "aptarnausime" in u for u in unknown)
    # Days of a note that aren't days fail the file.
    note = "Panevėžio aplinkl. 201, Šeškų k., aptarnaujamas 02.30"
    with pytest.raises(ValueError, match="row 5: can't read the note"):
        mixed_2027(B5=f"Paįstrio sen.: Šeškų k.\n{note}")
    # So does one place with days of its own under two routes.
    note = "Panevėžio aplinkl. 201, Šeškų k., aptarnaujamas 01.07"
    with pytest.raises(ValueError, match="row 6: 'Panevėžio aplinkl. 201, Šeškų k.' twice"):
        mixed_2027(B6=f"Panevėžio sen.: Paežerio I k.\n{note}")


ROUTE_5 = "Panevėžio sen.: Piniavos k., Skynimų k.\nVelžio sen.: Velžio k."


def test_a_pickup_moved_across_the_new_year():
    """The day a pickup moves to is in the year nearest the day it moves from; a note of
    another year than the file's, or a move by more than a week, fails it."""
    with pytest.raises(ValueError, match=r"the dates are of \[2026, 2027\]"):
        mixed_2027(B7=f"{ROUTE_5}\n* Vietoje 2027m. sausio 1d. aptarnausime gruodžio 31d.*")
    with pytest.raises(ValueError, match=r"the dates are of \[2027, 2028\]"):
        mixed_2027(B7=f"{ROUTE_5}\n* Vietoje 2028m. sausio 1d. aptarnausime sausio 2d.*")
    with pytest.raises(ValueError, match="row 7: can't read the note .*more than a week"):
        mixed_2027(B7=f"{ROUTE_5}\n* Vietoje 2027m. sausio 1d. aptarnausime sausio 20d.*")


def test_a_note_without_its_route_is_reported():
    note = "* Vietoje 2027m. sausio 1d. aptarnausime sausio 2d.*"
    # A note on a row of its own, below the table: reported as a row without dates, as before.
    result = mixed_2027(B28=note)
    assert [w.split("] ", 1)[1] for w in result.warnings] == [f"row 28: no dates for {note!r}"]
    # In place of a route: read as one (its places reported, build), as before.
    assert note in {a.name for a in mixed_2027(B8=note).areas}
    # Under a route without dates: the route and its note.
    house = "Panevėžio aplinkl. 201, Šeškų k., aptarnaujamas 01.14; 02.11"
    cells = {f"{column}5": None for column in "CDEFGHI"}
    result = mixed_2027(B5=f"Paįstrio sen.: Šeškų k.\n{house}", **cells)
    assert [w.split("] ", 1)[1] for w in result.warnings] == [
        "row 5: no dates for 'Paįstrio sen.: Šeškų k.'",
        f"row 5: {house!r}: the note of a route not read; not read",
    ]
    assert not [a for a in result.areas if a.name.startswith("Panevėžio aplinkl.")]


# --- Panevėžio r.'s mixed waste: a Word document ------------------------------------------

DOC = "panevezio-r-mka.doc"
DOC_TEXT = pratc_word.worddoc.text(fixture(f"pratc/{DOC}"))


def document_text(*replacements):
    """The document's text with `replacements` ((old, new), each found once), for
    pratc_word.worddoc.text."""
    text = DOC_TEXT
    for old, new in replacements:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    return lambda content: text


def test_the_routes_of_the_document():
    document = pratc_word.read(fixture(f"pratc/{DOC}"))
    assert document.year == 2026
    numbers = [r.number for r in document.routes]
    # Routes 8 and 9 share a cell; 3* is a part of route 3's village with a route of its own.
    assert numbers == ["1", "2", "3", "3*", *map(str, range(4, 26))]
    first = document.routes[0]
    assert first.places == (
        "Geležių, Karsakiškio, Sodelių, Prūselių, Tiltagalių ir kitų Karsakiškio seniūnijos "
        "gyvenviečių"
    )
    assert first.rule == "ketvirtadieniai" and first.plain
    assert sorted(first.dates(2026))[:4] == [
        date(2026, 1, 8),
        date(2026, 2, 5),
        date(2026, 3, 5),
        date(2026, 4, 2),
    ]
    # A list of streets over two lines without a comma between them.
    assert "Birutės, Ievų, Laisvės, Liaudies" in document.routes[6].places
    # Days without "d.", or with a stray full stop: "Kovas 13 27d", "Spalis . 16 d.".
    assert {d for d in document.routes[4].dates(2026) if d.month == 3} == {
        date(2026, 3, 13),
        date(2026, 3, 27),
    }
    assert document.routes[24].rule == "pirmadieniai-antradieniai"
    # Notes under four routes; marks in the days of three.
    assert [r.number for r in document.routes if not r.plain] == ["3", "4", "13", "14"]
    assert document.routes[2].first_note().startswith("*Vietoje 2026m. sausio 1d. Šeškų")
    assert document.routes[2].days[1] == [("*", 2, 3), ("", 15, 15), ("", 29, 29)]
    assert document.texts == [
        "Nurodytomis dienomis, prašome gyventojų, konteinerius išstumti prie gatvės nuo 7 val. "
        "ryto. Dėl iškilusių klausimų skambinti į UAB „Švaros komanda“ tel. : 0 652 75772 ."
    ]


def test_routes_with_notes_are_read_from_their_transcription():
    result = parsed(pratc.PANEVEZIO_R, DOC)
    rows = {a.name: a for a in result.areas}
    assert len(rows) == 29 and {a.kind for a in result.areas} == {"household"}
    # Route 3: 1 January moved to the 2nd for some villages, to the 3rd for others; one house
    # every four weeks.
    seskai = rows["Šeškų, Tičkūnų, Ūtos, Senamiesčio, Maksvytiškių gyvenviečių"]
    dembava = rows["Dembavos, Oželių, Vyčių, Keravos, Vaivadų, Velželio gyvenviečių"]
    assert min(seskai.dates) == date(2026, 1, 2) and min(dembava.dates) == date(2026, 1, 3)
    assert seskai.dates - {date(2026, 1, 2)} == dembava.dates - {date(2026, 1, 3)}
    house = rows["Šeškų k. (Panevėžio aplinkl. 201)"]
    assert len(house.dates) == 13 and house.dates < seskai.dates
    assert house.weekday == "Ketvirtadienis" and seskai.weekday is None
    # Route 4: "Vietoje 2027m. sausio 1d. aptarnausime sausio 2d.".
    piniava = rows["Piniavos, Staniūnų, Velžio, Liūdynės, Skynimų gyvenviečių"]
    assert max(piniava.dates) == date(2027, 1, 2)
    # A route without notes, from its days: 2026-09-27 (a Sunday) is reported, and kept.
    assert result.warnings == [
        "Mišrių komunalinių grafikas1.doc route 3*: 2026-09-27 isn't a day of the rule "
        "'ketvirtadieniai'"
    ]
    assert date(2026, 9, 27) in rows["Paežerio I k. (Miglės, Kedrų ir Medeinos gatvės)"].dates


def test_the_transcription_agrees_with_the_days_of_its_routes():
    """The committed transcription is of this file, and differs from the routes' days only as
    their notes say."""
    document = pratc_word.read(fixture(f"pratc/{DOC}"))
    transcription = pratc_word.load_transcription()
    routes = {r.text: r for r in document.routes}
    assert all(entry["text"] in routes for entry in transcription["routes"])
    for entry in transcription["routes"]:
        days = {d.isoformat() for d in routes[entry["text"]].dates(2026)}
        dates = [set(row["dates"]) for row in entry["rows"]]
        if entry["number"] == "3":
            assert set.union(*dates) == days and dates[3] < days
        elif entry["number"] == "4":
            assert dates == [days | {"2027-01-02"}]
        else:
            assert dates == [days]
    assert transcription["files"] == [
        {
            "url": saved(pratc.PANEVEZIO_R, DOC)[0].url,
            "sha256": hashlib.sha256(fixture(f"pratc/{DOC}")).hexdigest(),
        }
    ]
    # As the draft command writes it.
    assert pratc_word.TRANSCRIPTION.read_text(encoding="utf-8") == pratc_word.dump(transcription)


def test_a_changed_route_with_notes_must_be_transcribed_again(monkeypatch):
    source, content = saved(pratc.PANEVEZIO_R, DOC)
    monkeypatch.setattr(
        pratc_word.worddoc, "text", document_text(("Gruodis            *26 d.", "Gruodis  *28 d."))
    )
    with pytest.raises(
        ValueError,
        match=r"notes that schedule-panevezio-r-mixed.json doesn't "
        r"have: route 13 \('\*Vietoje 2026m\. gruodžio 25d",
    ):
        pratc.parse_file(source, content, pratc.PANEVEZIO_R)
    # A route without notes is read from the file: no transcription needed.
    monkeypatch.setattr(
        pratc_word.worddoc,
        "text",
        document_text(("Gruodis           07 d.\x07", "Gruodis 14 d.\x07")),
    )
    rows = {a.name: a for a in pratc.parse_file(source, content, pratc.PANEVEZIO_R).areas}
    raguva = next(a for name, a in rows.items() if name.startswith("Raguvos, Nevėžio"))
    assert max(raguva.dates) == date(2026, 12, 14)


def test_a_route_with_new_notes_or_a_new_text_after_the_table_fails():
    source, content = saved(pratc.PANEVEZIO_R, DOC)
    transcription = pratc_word.load_transcription()
    without = {**transcription, "routes": transcription["routes"][1:]}  # not route 3
    with pytest.raises(ValueError, match=r"route 3 \('\*Vietoje 2026m\. sausio 1d\."):
        pratc_word.parse(source, content, "panevezio-r", without)
    without = {**transcription, "texts": []}
    with pytest.raises(ValueError, match="text after the table that .* doesn't have"):
        pratc_word.parse(source, content, "panevezio-r", without)


@pytest.mark.parametrize(
    ("old", "new", "error"),
    [
        ("Sausis              08 d.", "Sausis   kas antrą savaitę", "not days of Sausis"),
        ("Vasaris            05 d.", "Vasaris            30 d.", "day 30 of Vasaris"),
        ("Vasaris            05 d.                   Rugpjūtis", "Rugpjūtis", "no days of vasaris"),
        ("Vasaris            05 d.", "               05 d.", "'05 d.' before the months"),
        ("Gegužė            28 d.", "Kovas  28 d.", "Kovas twice"),
        ("(ketvirtadieniai)\rSausis", "\rSausis", "route 1: no weekdays in brackets"),
        ("grafikai 2026 m.", "grafikai", "no title with the year"),
    ],
)
def test_unreadable_routes_fail_loudly(monkeypatch, old, new, error):
    source, content = saved(pratc.PANEVEZIO_R, DOC)
    monkeypatch.setattr(pratc_word.worddoc, "text", document_text((old, new)))
    with pytest.raises(ValueError, match=error):
        pratc.parse_file(source, content, pratc.PANEVEZIO_R)


def test_the_year_of_the_link_must_be_the_year_of_the_document():
    source, content = saved(pratc.PANEVEZIO_R, DOC)
    source = SourceFile(source.kind, source.url.replace("2026%20grafikai", "2027%20grafikai"), "x")
    with pytest.raises(ValueError, match=r"a schedule of 2026, the link says \[2027\]"):
        pratc.parse_file(source, content, pratc.PANEVEZIO_R)


def test_a_document_that_cannot_be_read_keeps_yesterdays_mixed_waste(parts):
    _, data, _ = parts["panevezio-r"]
    published = merge_parts([(pratc.PANEVEZIO_R.provider, {**data, "warnings": 0})])
    source, content = saved(pratc.PANEVEZIO_R, DOC)
    damaged = content[:4096]
    result = pratc.parse_file(source, damaged, pratc.PANEVEZIO_R, lambda: published)
    household = [a for a in data["areas"] if a["kind"] == "household"]
    assert sorted(a.id for a in result.areas) == sorted(a["id"] for a in household)
    [warning] = result.warnings
    assert warning.startswith(
        "Mišrių komunalinių grafikas1.doc: can't be read (ValueError: a damaged Word document"
    )
    assert warning.endswith("yesterday's 29 household rows of Panevėžio r. are kept")
    # Without published data (--strict), it fails.
    with pytest.raises(ValueError):
        pratc.parse_file(source, damaged, pratc.PANEVEZIO_R)


def test_a_draft_of_the_transcription():
    url = saved(pratc.PANEVEZIO_R, DOC)[0].url
    content = fixture(f"pratc/{DOC}")
    committed = pratc_word.load_transcription()
    # Nothing to add: the committed entries are kept as they are.
    data, todo = pratc_word.draft([(url, content)], committed)
    assert data == committed and todo == []
    # From nothing: a draft of each route with notes, its dates its days.
    data, todo = pratc_word.draft([(url, content)], {})
    assert [e["number"] for e in data["routes"]] == ["3", "4", "13", "14"]
    route3 = data["routes"][0]["rows"]
    assert len(route3) == 1 and route3[0]["dates"][:3] == ["2026-01-02", "2026-01-03", "2026-01-15"]
    assert len(todo) == 5 and todo[-1].startswith("a text after the table")


@pytest.mark.parametrize(
    ("name", "text", "rest"),
    [
        (
            "Geležių, Karsakiškio, Sodelių, Prūselių, Tiltagalių ir kitų Karsakiškio seniūnijos "
            "gyvenviečių",
            "Geležių, Karsakiškio, Sodelių, Prūselių, Tiltagalių",
            "Karsakiškio",
        ),
        (
            # "Sodų" is a street here (Sodų g.), not gardens.
            "Naujarodžių gyvenvietės ir Krekenavos gatvių: Akmenės, Antanaičio, Sodų, Žibučių",
            "Naujarodžių, Krekenavos m., Akmenės g., Antanaičio g., Sodų g., Žibučių g.",
            None,
        ),
        (
            "Ramygalos gatvių: Biliūno, Dariaus ir Girėno, Malūno sk., Laisvės a., Vienkiemio "
            "taip pat Daniūnų, Barklainių ir Butkiškio gyvenviečių",
            "Ramygalos m., Biliūno g., Dariaus ir Girėno g., Malūno sk., Laisvės a., Vienkiemio "
            "g., Daniūnų, Barklainių, Butkiškio",
            None,
        ),
        (
            "Vaivadų, Paežerio I (visos išskyrus Miglės, Kedrų ir Medeinos gatvės), Šeškų",
            "Vaivadų, Paežerio I (išskyrus Miglės g., Kedrų g., Medeinos g.), Šeškų",
            None,
        ),
        (
            "Bernatonių ir Bernatonių sodų, Klevečkinės, gyvenviečių",
            "Bernatonių, Bernatonių, Klevečkinės",
            None,
        ),
        ("Plukių sodų gyventojų", "Plukių", None),
        (
            "Ragaudžių km., ir Vaišvilčių km., Tarnagalos km., gyvenviečių",
            "Ragaudžių k., Vaišvilčių k., Tarnagalos k.",
            None,
        ),
        (
            "Naujamiesčio, Berčiūnų, Liberiškio, gyventojams",
            "Naujamiesčio, Berčiūnų, Liberiškio",
            None,
        ),
    ],
)
def test_the_places_of_a_route(name, text, rest):
    assert pratc_word.places(name) == (text, rest)


# --- the places --------------------------------------------------------------------------


def test_counts(parts):
    counts = {}
    for key, (_, data, warnings) in parts.items():
        kinds = {}
        for area in data["areas"]:
            kinds[area["kind"]] = kinds.get(area["kind"], 0) + 1
        served = {
            kind: sum(1 for loc in data["locations"] if kind in loc.get("schedule", {}))
            for kind in kinds
        }
        counts[key] = (kinds, served, len(warnings))
    assert counts == {
        "pasvalys": (
            {"household": 31, "packaging": 10, "glass": 30, "food": 1},
            {"household": 259, "packaging": 233, "glass": 230, "food": 3},
            9,
        ),
        "rokiskis": (
            {"household": 18, "packaging": 14, "glass": 42, "food": 2},
            {"household": 249, "packaging": 352, "glass": 350, "food": 6},
            19,
        ),
        "birzai": (
            {"household": 46, "packaging": 46, "glass": 46, "food": 3},
            {"household": 292, "packaging": 292, "glass": 292, "food": 4},
            24,
        ),
        "panevezio-r": (
            {"household": 29, "packaging": 16, "glass": 48, "food": 1},
            {"household": 248, "packaging": 398, "glass": 397, "food": 2},
            7,
        ),
    }


@pytest.mark.parametrize(
    ("key", "name", "district", "kind", "count", "first", "last", "weekday"),
    [
        # As the files have them.
        ("pasvalys", "Diliauskai", "Pasvalio apylinkių", "household", 26, "01-05", "12-21", 0),
        ("rokiskis", "Kazliškis", "Kazliškio", "household", 12, "01-01", "12-03", 3),
        ("birzai", "Papilys", "Papilio", "household", 13, "01-14", "12-16", 2),
        ("panevezio-r", "Raguva", "Raguvos", "glass", 4, "03-03", "11-10", 1),
        ("panevezio-r", "Smilgiai", "Smilgių", "household", 13, "01-20", "12-22", 1),
    ],
)
def test_a_place_of_each_municipality(
    whole_year, key, name, district, kind, count, first, last, weekday
):
    data = whole_year[key]
    dates = area_of(data, place(data, name, district=district), kind)["dates"]
    assert (len(dates), dates[0], dates[-1]) == (count, f"2026-{first}", f"2026-{last}")
    assert {date.fromisoformat(d).weekday() for d in dates} == {weekday}


def test_sections_of_elderships(parts):
    _, data, _ = parts["pasvalys"]
    # "Daujėnų sen.: Vytautų k. Krinčino sen.: Aukštuolių k., ...": each in its eldership.
    assert area_of(data, place(data, "Vytautai", district="Daujėnų"))["name"].startswith(
        "Daujėnų sen.: Vytautų k."
    )
    # "Pasvalio apylinkių sen.: Medinių k., Vytartų k., Vaškų sen., Dovydų k., ...": a comma
    # after an eldership's name.
    assert area_of(data, place(data, "Dovydai", district="Vaškų"))["name"].startswith(
        "Joniškėlio apylinkių sen.: Gailionių k."
    )
    # "Namišių sen.: Kiemėnai. Saločių sen.: ...": nominative, "Pagojis II".
    assert "packaging" in place(data, "Pagojis II")["schedule"]
    _, data, _ = parts["panevezio-r"]
    # "Krekenavos mstl. (išskyrus Beržytės g., ...)" and "(tik Beržytės g., ...)".
    krekenava = place(data, "Krekenava", "mstl.")["schedule"]["glass"]
    assert len(krekenava["streets"]) == 6 and "area" in krekenava


def test_town_streets_after_the_town(parts):
    _, data, _ = parts["pasvalys"]
    # "Pasvalio m. - Atžalyno g., ...", "Pasvalys - Ajerų g., ...",
    # "Pasvalio miesto sen., Pasvalys: Ajerų g., ...".
    assert street_rows(data, "Pasvalys", "household", "Atžalyno g.")
    assert street_rows(data, "Pasvalys", "packaging", "Ajerų g.")
    # A street of two words with a hyphen is one street, not two places.
    assert street_rows(data, "Joniškėlis", "glass", "G. Petkevičaitės-Bitės g.")
    _, data, _ = parts["rokiskis"]
    # "Rokiškio m. (Alyvų g., Aušros g., ...)".
    assert street_rows(data, "Rokiškis", "packaging", "Alyvų g.")


def test_streets_no_route_names_are_left_to_the_app(parts):
    for key, town in (("pasvalys", "Pasvalys"), ("rokiskis", "Rokiškis"), ("birzai", "Biržai")):
        _, data, _ = parts[key]
        for schedule in place(data, town, "m.")["schedule"].values():
            # No street gets an empty list ("no pickup"): the app offers the town's routes.
            assert all(schedule.get("streets", {}).values())
    _, data, _ = parts["pasvalys"]
    assert len(place(data, "Pasvalys", "m.")["schedule"]["household"]["streets"]) == 83


def test_dashed_lists_of_villages_and_streets(parts):
    _, data, _ = parts["rokiskis"]
    # "Miliūnų-Miegonių-Lauciūnų-Vyžūnos-Sodelių-Iciūnų kaimai".
    name = area_of(data, place(data, "Miegonys"))["name"]
    assert name.startswith("Miliūnų-Miegonių-Lauciūnų")
    # "Sinagogų-Mikėno-...-Pirties Respublikos-...-Jūžintų (už geležinkelio) gatvės": streets
    # of Rokiškis, the last some of its houses.
    route = street_rows(data, "Rokiškis", "household", "Sinagogų g.")
    assert route and row(data, route[0])["name"].startswith("Sinagogų-Mikėno")
    assert street_rows(data, "Rokiškis", "household", "Respublikos g.") == route
    # "Jūžintų (už geležinkelio)" and "Jūžintų (iki gel.pervažos)": the street's two routes.
    assert len(street_rows(data, "Rokiškis", "household", "Jūžintų g.")) == 2
    # "Obelių miestas ir priemiestis".
    assert area_of(data, place(data, "Obelių Priemiestis"))["name"].startswith("Antanašės-")


def read_row(text, municipality=pratc.ROKISKIS, unknown=None):
    """Each settlement's streets a municipality's reader (Rokiškio r.'s) reads in a row;
    `unknown`: a list for the parts it doesn't recognise."""
    reader = pratc.Places(
        pratc.Index(registry(municipality)), municipality.provider, defaultdict(dict)
    )
    labels = {f"s{t.code}": t.label for s in reader.index.registry.settlements for t in s.streets}
    clauses, _ = reader.clauses(Area("household", text, provider=municipality.provider.id))
    if unknown is not None:
        unknown += reader.unknown
    return sorted(
        f"{s.name}: "
        + ("all" if c.streets is None else ", ".join(sorted(labels[k] for k in c.streets)))
        + (" (some houses)" if c.extra else "")
        + (" (where a part starts or ends)" if c.bound else "")
        for s, c in clauses
    )


def test_a_part_of_a_town_street():
    # A street with the part of it a route serves, in a list of the town's streets or in its
    # section: the street, and the streets where its part starts or ends (Clause.bound), as
    # SectionRoutes reads them. "Respubl. G." isn't read as a street.
    bound = " (where a part starts or ends)"
    for text in (
        "Riomerio-Aušros g (nuo Respubl. G. iki Ąžuolų g.)-Jūžintų gatvės",
        "Riomerio-Aušros g (Nuo Respubl. G. iki Ąžuolų g.)-Jūžintų gatvės",
    ):
        assert read_row(text) == [
            "Rokiškis: Aušros g., Jūžintų g., M. Riomerio g.",
            f"Rokiškis: Ąžuolų g.{bound}",
        ]
    assert read_row(
        "Rokiškio miesto sen.: Rokiškio m. - Aušros g. (nuo Respublikos g. iki Ąžuolų g.), "
        "Respublikos g."
    ) == ["Rokiškis: Aušros g., Respublikos g.", f"Rokiškis: Ąžuolų g.{bound}"]
    # Anything else in the bracket goes, as before: "Jūžintų (už geležinkelio)".
    assert read_row("Jūžintų (už geležinkelio)-Aušros gatvės") == [
        "Rokiškis: Aušros g., Jūžintų g."
    ]


def test_a_bracket_after_a_comma_and_a_full_stop_for_a_space():
    """Panevėžio r. 2027: "Vaivadų k., Vabalų k., (Agluonos g., ...)", 2026's "Vaivadų k.
    (Agluonos g., ...)" with Vabalai added: the streets are Vaivadai's (Vabalai has none in the
    register). "Vabalų.k." is Vabalai."""
    unknown: list[str] = []
    assert read_row(
        "Panevėžio sen.: Vaivadų k., Vabalų k., (Agluonos g., Bobkalnio g.)",
        pratc.PANEVEZIO_R,
        unknown,
    ) == ["Vabalai: all", "Vaivadai: Agluonos g., Bobkalnio g."]
    assert read_row(
        "Panevėžio sen.: Bobkalnio k.,Vabalų.k., Vaivadų k.", pratc.PANEVEZIO_R, unknown
    ) == ["Bobkalnis: all", "Vabalai: all", "Vaivadai: all"]
    # The nearest of two settlements that have the street (Molainiai and Vaivadai: Beržyno g.).
    assert read_row(
        "Panevėžio sen.: Molainių k., Vaivadų k., (Beržyno g.)", pratc.PANEVEZIO_R, unknown
    ) == ["Molainiai: all", "Vaivadai: Beržyno g."]
    assert unknown == []
    # 2027's mixed waste route 4 of Paežerys I, "(Medeinos, Miglės, Kedrų g. )": a type written
    # once after a list of streets is each one's (_shared_type), also in a bracket right after
    # the village, where the untyped names were left out unread before.
    for text in (
        "Panevėžio sen.: Paežerio I k., (Medeinos, Miglės, Kedrų g. )",
        "Panevėžio sen.: Paežerio I k. (Medeinos, Miglės, Kedrų g.)",
    ):
        assert read_row(text, pratc.PANEVEZIO_R, unknown) == [
            "Paežerys I: Kedrų g., Medeinos g., Miglės g."
        ]
    # Not when the names before the last aren't bare names: a house stays a house.
    assert read_row(
        "Panevėžio sen.: Paežerio I k. (Medeinos g. 1, Kedrų g.)", pratc.PANEVEZIO_R, unknown
    ) == ["Paežerys I: Kedrų g.", "Paežerys I: Medeinos g. (some houses)"]
    assert unknown == []
    # A bracket with names it can't read as streets of one settlement stays unknown, rather
    # than giving the village some of them (Paežerys I has no Ievų g.).
    assert read_row(
        "Panevėžio sen.: Paežerio I k., (Medeinos, Ievų, Kedrų g. )", pratc.PANEVEZIO_R, unknown
    ) == ["Paežerys I: all"]
    assert unknown == ["Panevėžio sen.: "]


def test_the_lists_of_panevezio_r_2027():
    """The ways the 2027 mixed waste spreadsheet writes its places."""
    unknown: list[str] = []
    # A town's streets without their type, up to a full stop or the next eldership's part.
    assert read_row(
        "Krekenavos sen.: Dobrovolės k. Krekenavos gatvių: Akmenės, Sodų, Žibučių. "
        "Naujamiesčio sen.: Dailidiškio k.",
        pratc.PANEVEZIO_R,
        unknown,
    ) == ["Dailidiškis: all", "Dobrovolė: all", "Krekenava: Akmenės g., Sodų g., Žibučių g."]
    assert read_row(
        "Krekenavos sen.: Krekenavos gatvių: Akmenės, Sodų. Dobrovolės k.",
        pratc.PANEVEZIO_R,
        unknown,
    ) == ["Dobrovolė: all", "Krekenava: Akmenės g., Sodų g."]
    assert read_row(
        "Krekenavos sen.: Krekenavos gatvių: Akmenės, Sodų Naujamiesčio sen.: Dailidiškio k.",
        pratc.PANEVEZIO_R,
        unknown,
    ) == ["Dailidiškis: all", "Krekenava: Akmenės g., Sodų g."]
    assert read_row(
        "Ramygalos sen.: Uliūnų k. Ramygalos gatvių: Dariaus ir Girėno, J.Biliūno, Laisvės a., "
        "Malūno sk., S. Nėries, Sporto g.",
        pratc.PANEVEZIO_R,
        unknown,
    ) == [
        "Ramygala: Dariaus ir Girėno g., J. Biliūno g., Laisvės a., Malūno skg., S. Nėries g., "
        "Sporto g.",
        "Uliūnai: all",
    ]
    # An eldership's part written in full.
    assert read_row(
        "Panevėžio sen.: Piniavos k. Velžio seniūnija: Kirkūnų k.", pratc.PANEVEZIO_R, unknown
    ) == ["Kirkūnai: all", "Piniava: all"]
    assert read_row("Panevėžio seniūnijos: Piniavos k.", pratc.PANEVEZIO_R, unknown) == [
        "Piniava: all"
    ]
    # A type's full stop ends a town's street list when a space follows it, not a comma.
    assert read_row(
        "Ramygalos sen.: Ramygalos gatvių: Malūno skg., Sporto, Pašto. Uliūnų k.",
        pratc.PANEVEZIO_R,
        unknown,
    ) == ["Ramygala: Malūno skg., Pašto g., Sporto g.", "Uliūnai: all"]
    assert read_row(
        "Ramygalos sen.: Ramygalos gatvių: Sporto, Malūno skg. Uliūnų k.",
        pratc.PANEVEZIO_R,
        unknown,
    ) == ["Ramygala: Malūno skg., Sporto g.", "Uliūnai: all"]
    # An address, the street and house before the village: some houses of the street.
    assert read_row("Panevėžio aplinkl. 201, Šeškų k.", pratc.PANEVEZIO_R, unknown) == [
        "Šeškai: Panevėžio aplinkl. (some houses)"
    ]
    assert unknown == []
    # Only a whole text: one in a list doesn't stand for the list.
    assert read_row(
        "Paįstrio sen.: Daukniškių k., Panevėžio aplinkl. 201, Šeškų k.", pratc.PANEVEZIO_R, unknown
    ) == ["Daukniškiai: all", "Šeškai: all"]
    assert unknown == ["Daukniškių k.: Panevėžio aplinkl. 201"]
    unknown.clear()
    # "(visos išskyrus Miglės, Kedrų ir Medeinos gatves)": all but these.
    reader = pratc.Places(
        pratc.Index(registry(pratc.PANEVEZIO_R)), pratc.PANEVEZIO_R.provider, defaultdict(dict)
    )
    text = "Panevėžio sen.: Paežerio I k. (visos išskyrus Miglės, Kedrų ir Medeinos gatves)"
    [(village, clause)] = reader.clauses(Area("household", text, provider="panevezio-r"))[0]
    labels = {f"s{t.code}": t.label for t in village.streets}
    assert village.name == "Paežerys I" and clause.streets is None
    assert sorted(labels[k] for k in clause.excluded) == ["Kedrų g.", "Medeinos g.", "Miglės g."]


def test_a_village_a_row_names_twice(parts):
    """ "Vadoklių sen.: ..., Mėtytinių vs. ... Ramygalos sen.: Mėtytinių vs." (2027's route 20):
    Vadoklių sen. has no Mėtytiniai, and the row names Ramygalos sen.'s in its own part: the
    same village, not a place to report. Named in the wrong part only, while another row of the
    kind names it in its own, it stays reported (Places.settlements)."""
    # Rokiškio r.'s glass "Jūžintų sen.: Karveliškio k., Palūšnių k. ... Rokiškio kaimiškoji
    # sen.: ..., Palūšnių k., ...", the same.
    _, _, warnings = parts["rokiskis"]
    assert not [w for w in warnings if "Palūšnių" in w]
    reader = pratc.Places(
        pratc.Index(registry(pratc.PANEVEZIO_R)), pratc.PANEVEZIO_R.provider, defaultdict(dict)
    )
    twice = Area(
        "household",
        "Vadoklių sen.: Mikėnų k., Mėtytinių vs. Ramygalos sen.: Mėtytinių vs.",
        provider="panevezio-r",
    )
    wrong = Area("household", "Vadoklių sen.: Mėtytinių vs., Mikėnų k.", provider="panevezio-r")
    other = Area("household", "Ramygalos sen.: Mėtytinių vs.", provider="panevezio-r")
    reader.prepare([twice, wrong, other])
    found, _ = reader.clauses(twice)
    assert sorted({(s.name, s.district) for s, _ in found}) == [
        ("Mikėnai", "Vadoklių"),
        ("Mėtytiniai", "Ramygalos"),
    ]
    assert reader.unknown == []
    found, _ = reader.clauses(wrong)
    assert {s.name for s, _ in found} == {"Mikėnai"}
    assert reader.unknown == ["Vadoklių sen.: Mėtytinių vs."]


def test_an_eldership_after_a_settlement_tells_which(parts):
    _, data, _ = parts["rokiskis"]
    # "Obeliai- Pandėlio sen.-Buivėnai": the village of Pandėlio sen., not the town.
    village = place(data, "Obeliai", "k.", "Pandėlio")
    assert area_of(data, village)["name"].startswith("Moškėnų-Ilgalaukių")
    assert not area_of(data, place(data, "Obeliai", "m."))["name"].startswith("Moškėnų")
    _, data, _ = parts["birzai"]
    # "Papilys, ..., Parovėja (Papilio sen.)" and "Juodžioniai, Parovėja.": two villages.
    assert area_of(data, place(data, "Parovėja", district="Papilio"))["name"].startswith("Papilys")
    assert area_of(data, place(data, "Parovėja", district="Parovėjos"))["name"].startswith(
        "Juodžioniai"
    )


def test_villages_of_one_name_in_several_elderships(parts):
    _, data, _ = parts["rokiskis"]
    # Food waste "Bajorų k., Rokiškio m. - Aguonų g., ...": the Bajorai around Rokiškis, not
    # the one of Kriaunų sen.
    assert "food" in place(data, "Bajorai", district="Rokiškio kaimiškoji")["schedule"]
    assert "food" not in place(data, "Bajorai", district="Kriaunų")["schedule"]
    # Mixed waste: each in the route of the villages around it.
    kriaunu = area_of(data, place(data, "Bajorai", district="Kriaunų"))["name"]
    assert kriaunu.startswith("Rokiškėlių-Meldučių")
    # A name the list can't tell is reported, not given to both.
    reader = pratc.Places(
        pratc.Index(registry(pratc.ROKISKIS)), pratc.ROKISKIS.provider, defaultdict(dict)
    )
    area = Area("household", "Bajorų k.", provider="rokiskis")
    assert reader.clauses(area)[0] == []
    assert reader.unknown == ["Rokiškio r.: Bajorų k. (in Kriaunų sen., Rokiškio kaimiškoji sen.)"]


def test_gardens_are_streets_of_the_settlements_that_have_them(parts):
    _, data, _ = parts["birzai"]
    route = "Biržų miestas: Agaro g."
    # "Liepų sodai: Rožių takas, ..., Samanų tak., ...": of Biržai and of Ruoliškis.
    assert row(data, street_rows(data, "Biržai", "household", "Rožių tak.")[0])["name"].startswith(
        route
    )
    ruoliskis = place(data, "Ruoliškis")
    assert area_of(data, ruoliskis)["name"].startswith(route)
    # "Rinkuškių sodai: Rožių aklg., ...": Rinkuškiai's, which the route names whole too.
    assert area_of(data, place(data, "Rinkuškiai"))["name"].startswith("Daudžgiriai")


def test_villages_of_one_name(parts):
    _, data, _ = parts["rokiskis"]
    # Named in two routes: the app asks.
    assert len(place(data, "Stanikūnai")["schedule"]["household"]["candidates"]) == 2
    _, data, _ = parts["birzai"]
    # "N. Radviliškis": the small town and the village of that name.
    for kind in ("mstl.", "k."):
        location = place(data, "Nemunėlio Radviliškis", kind)
        assert area_of(data, location)["name"].startswith("N. Radviliškis")


def test_names_that_match_nothing_are_reported(parts):
    _, _, warnings = parts["birzai"]
    unknown = sorted({w.split(": ", 2)[-1] for w in warnings if w.startswith("not a settlement")})
    assert unknown == [
        "Biržų m.: Bokšto g.",
        "Biržų m.: Karklų g.",
        "Biržų m.: S. Nėries g.",
        "Biržų m.: Sodo g.",
        "Biržų m.: Stirnų g.",
        "Biržų r.: Gerultiškis",
        "Biržų r.: Spalviškių girink.",
    ]
    _, _, warnings = parts["rokiskis"]
    assert "not a settlement or a street: household: Rokiškio r.: Klodnikų" in warnings
    _, _, warnings = parts["panevezio-r"]
    unknown = sorted({w.split(": ", 2)[-1] for w in warnings if w.startswith("not a settlement")})
    assert unknown == [
        "Panevėžio r.: Dvareliškių",
        "Panevėžio r.: Pučiakų",
        "Ramygalos m.: Lauko g.",
        "Ramygalos m.: Maironio g.",
        "Ramygalos m.: Šilo g.",
    ]


def mixed_waste(data, location):
    """The names of a place's mixed waste rows: (the row of the whole, {street: rows})."""
    schedule = location["schedule"]["household"]
    labels = dict(location.get("streets", []))
    streets = {
        labels[key]: [row(data, i)["name"] for i in ids]
        for key, ids in schedule.get("streets", {}).items()
    }
    return row(data, schedule["area"])["name"] if "area" in schedule else None, streets


def test_the_mixed_waste_routes_of_panevezio_r(parts):
    _, data, _ = parts["panevezio-r"]
    first = "Geležių, Karsakiškio, Sodelių, Prūselių, Tiltagalių ir kitų Karsakiškio"
    # "... ir kitų Karsakiškio seniūnijos gyvenviečių": every settlement of the eldership that
    # no other route names.
    karsakiskio = [loc for loc in data["locations"] if loc["district"] == "Karsakiškio"]
    assert all("household" in loc["schedule"] for loc in karsakiskio)
    assert mixed_waste(data, place(data, "Akmeniai", district="Karsakiškio"))[0].startswith(first)
    assert mixed_waste(data, place(data, "Paliūniškis"))[0].startswith("Paliūniškio, Klimbalės")
    # "Naujarodžių gyvenvietės ir Krekenavos gatvių: ...", "Krekenavos gatvių: ...": the
    # small town by street; a street no route names is left to the app.
    whole, streets = mixed_waste(data, place(data, "Krekenava", "mstl."))
    assert whole is None and len(streets) == 24
    assert streets["Akmenės g."] == streets["Vytauto g."]
    assert streets["Akmenės g."][0].startswith("Naujarodžių gyvenvietės ir Krekenavos gatvių")
    assert streets["Bažnyčios g."][0].startswith("Krekenavos gatvių: Bažnyčios")
    assert "Maironio g." not in streets
    assert "household" not in place(data, "Krekenava", "vs.").get("schedule", {})
    # Ramygala: "Vienkiemio" in two routes, "Laisvės" and "Laisvės a." (the register's only
    # Laisvės) too.
    _, streets = mixed_waste(data, place(data, "Ramygala", "m."))
    assert len(streets["Vienkiemio g."]) == 2 and len(streets["Laisvės a."]) == 2
    assert streets["Dariaus ir Girėno g."][0].startswith("Ramygalos gatvių: Biliūno")
    # Paežerys I: route 3 but three streets, which have route 3* ("3.* Paežerio I k. ...").
    whole, streets = mixed_waste(data, place(data, "Paežerys I"))
    assert whole.startswith("Paežerio I (visos išskyrus")
    assert set(streets) == {"Miglės g.", "Kedrų g.", "Medeinos g."}
    assert streets["Miglės g."] == ["Paežerio I k. (Miglės, Kedrų ir Medeinos gatvės)"]
    # Šeškai: one house of Panevėžio aplinkl. has a route of its own, one more choice.
    whole, streets = mixed_waste(data, place(data, "Šeškai"))
    assert whole.startswith("Šeškų, Tičkūnų")
    assert sorted(streets["Panevėžio aplinkl."]) == [
        "Šeškų k. (Panevėžio aplinkl. 201)",
        "Šeškų, Tičkūnų, Ūtos, Senamiesčio, Maksvytiškių gyvenviečių",
    ]
    # Oželiai, named only in route 3's note about 1 January.
    assert mixed_waste(data, place(data, "Oželiai"))[0].startswith("Dembavos, Oželių")
    # "Plukių sodų", "Bernatonių ir Bernatonių sodų": the villages, whose streets the gardens'
    # are in the register.
    assert mixed_waste(data, place(data, "Plukiai"))[0] == "Plukių sodų gyventojų"
    assert mixed_waste(data, place(data, "Bernatoniai", "k."))[0].startswith("Bernatonių ir")


# --- next year ---------------------------------------------------------------------------


def next_year(result: ParseResult, rename=None) -> ParseResult:
    """The same routes a year later; `rename`: a route worded otherwise."""
    shifted = copy.deepcopy(result)
    for area in shifted.areas:
        area.dates = {d.replace(year=2027) for d in area.dates if not (d.month, d.day) == (2, 29)}
        if rename and area.name.startswith(rename[0]):
            area.name = rename[1]
    return shifted


def test_next_year_continues_the_same_routes():
    source, _ = saved(pratc.PASVALYS, "pasvalio-r-mka.xlsx")
    this = parsed(pratc.PASVALYS, "pasvalio-r-mka.xlsx")
    later = next_year(this, ("Pušaloto sen.", "Pušaloto sen.: Mikoliškio k."))
    results = [(source, copy.deepcopy(this)), (source, later)]
    warnings = pratc.combine(results, registry(pratc.PASVALYS), TODAY, pratc.PASVALYS)
    joined = results[0][1].areas
    first = next(a for a in joined if a.name.startswith("Pasvalio apylinkių sen.: Diliauskų"))
    assert max(first.dates).year == 2027 and min(first.dates).year == 2026
    assert results[1][1].areas == []
    # Pušalotas' route covers fewer places in 2027: its dates wait for 1 January.
    assert warnings == [
        "household: the 2027 route 'Pušaloto sen.: Mikoliškio k.' doesn't match one 2026 route; "
        "its dates are left out until 2027",
        "household: the 2026 route 'Pušaloto sen.: Mikoliškio k., Pušaloto mstl., Pušaloto vs.' "
        "has no dates for 2027",
    ]
    # On 1 January, 2027 is the schedule in force.
    results = [(source, copy.deepcopy(this)), (source, next_year(this))]
    pratc.combine(results, registry(pratc.PASVALYS), date(2027, 1, 1), pratc.PASVALYS)
    assert results[0][1].areas == [] and len(results[1][1].areas) == 31


def test_a_route_of_next_year_with_one_more_place_continues():
    """Pasvalio r. 2027: Kliuokmaniškis moves from the route of Baluškiai, ... (Daujėnų and
    Pumpėnų sen.) to the route of Aukštagojis, ...: that one has each of its 2026 places and one
    more, so its places get the 2027 dates now (tratc.gained_places); the one that lost a place
    waits for 1 January."""
    source, _ = saved(pratc.PASVALYS, "pasvalio-r-mka.xlsx")
    this = parsed(pratc.PASVALYS, "pasvalio-r-mka.xlsx")
    later = next_year(this)
    for area in later.areas:
        if area.name.startswith("Pumpėnų sen.: Aukštagojo k."):
            area.name = area.name.replace("Kalno k.,", "Kalno k., Kliuokmaniškio k.,")
        elif area.name.startswith("Daujėnų sen.: Baluškių k."):
            area.name = area.name.replace("Kliuokmaniškio k., ", "")
    old, new = (
        next(a for a in result.areas if a.name.startswith("Pumpėnų sen.: Aukštagojo k."))
        for result in (this, later)
    )
    results = [(source, copy.deepcopy(this)), (source, later)]
    warnings = pratc.combine(results, registry(pratc.PASVALYS), TODAY, pratc.PASVALYS)
    rows = results[0][1].areas
    gained = next(a for a in rows if a.name.startswith("Pumpėnų sen.: Aukštagojo k."))
    assert gained.dates == old.dates | new.dates
    lost = next(a for a in rows if a.name.startswith("Daujėnų sen.: Baluškių k."))
    assert {d.year for d in lost.dates} == {2026}
    assert [w[:60] for w in warnings] == [
        "household: the 2027 route 'Daujėnų sen.: Baluškių k., Barkla",
        "household: the 2026 route 'Daujėnų sen.: Baluškių k., Barkla",
    ]


def test_next_year_is_checked_when_it_appears():
    source, _ = saved(pratc.PASVALYS, "pasvalio-r-mka.xlsx")
    this = parsed(pratc.PASVALYS, "pasvalio-r-mka.xlsx")
    later = next_year(this)
    later.areas = later.areas[:5]
    with pytest.raises(ValueError, match="only 5 household routes in the 2027 file"):
        pratc.combine(
            [(source, copy.deepcopy(this)), (source, later)],
            registry(pratc.PASVALYS),
            TODAY,
            pratc.PASVALYS,
        )


def test_next_years_document_continues_the_same_routes():
    """Panevėžio r.'s routes are told apart by the places DocumentRoutes reads in their names,
    the house of route 3 and the eldership of route 1 too."""
    source, _ = saved(pratc.PANEVEZIO_R, DOC)
    this = parsed(pratc.PANEVEZIO_R, DOC)
    results = [(source, copy.deepcopy(this)), (source, next_year(this))]
    warnings = pratc.combine(results, registry(pratc.PANEVEZIO_R), TODAY, pratc.PANEVEZIO_R)
    assert warnings == [] and results[1][1].areas == []
    rows = {a.name: a for a in results[0][1].areas}
    for name in ("Šeškų k. (Panevėžio aplinkl. 201)", "Plukių sodų gyventojų"):
        assert {d.year for d in rows[name].dates} == {2026, 2027}


JANUARY = date(2027, 1, 5)


@pytest.fixture(scope="module")
def mixed_years():
    """Panevėžio r. with its 2026 document and 2027 spreadsheet of mixed waste linked: as on 21
    November 2026 and on 5 January 2027."""
    return {day: build(pratc.PANEVEZIO_R, day, page=PAGE_2027) for day in (TODAY, JANUARY)}


def test_the_document_and_the_spreadsheet_are_read_each_their_way():
    """DocumentRoutes reads the document's rows (Area.from_document) through
    pratc_word.places, the spreadsheet's as lists."""
    reader = pratc.DocumentRoutes(
        pratc.Index(registry(pratc.PANEVEZIO_R)), pratc.PANEVEZIO_R.provider, defaultdict(dict)
    )
    sheet = Area(
        "household",
        "Krekenavos sen.: Dobrovolės k. Krekenavos gatvių: Akmenės, Sodų. "
        "Naujamiesčio sen.: Dailidiškio k.",
        provider="panevezio-r",
    )
    found, _ = reader.clauses(sheet)
    assert {s.name for s, _ in found} == {"Dobrovolė", "Krekenava", "Dailidiškis"}
    assert reader.unknown == []
    document = Area(
        "household",
        "Naujarodžių gyvenvietės ir Krekenavos gatvių: Akmenės, Sodų",
        provider="panevezio-r",
        from_document=True,
    )
    found, _ = reader.clauses(document)
    assert {s.name for s, _ in found} == {"Naujarodžiai", "Krekenava"}
    assert reader.unknown == []


def test_the_2027_spreadsheet_continues_the_documents_routes(mixed_years):
    """Before 1 January the document's 29 rows are in force; the spreadsheet's routes that cover
    the same places (or more) give them their dates to July 2027, so RunsOut doesn't fire on 2
    January's last date; the rest wait for 1 January, with a warning."""
    _, data, warnings = mixed_years[TODAY]
    household = {a["name"]: a for a in data["areas"] if a["kind"] == "household"}
    assert len(household) == 29
    assert max(d for a in household.values() for d in a["dates"]) == "2027-07-30"
    # The house of route 3: 2026's transcribed "Šeškų k. (Panevėžio aplinkl. 201)", 2027's
    # "Panevėžio aplinkl. 201, Šeškų k., aptarnaujamas ...".
    assert household["Šeškų k. (Panevėžio aplinkl. 201)"]["dates"][-1] == "2027-07-29"
    joins = [w for w in warnings if w.startswith("household: the 202")]
    assert Counter(w.split()[2] for w in joins) == {"2026": 7, "2027": 5}
    assert not [w for w in warnings if w.startswith("not a settlement") and "2027" in w]


def test_the_2027_spreadsheet_from_1_january(mixed_years):
    _, data, warnings = mixed_years[JANUARY]
    household = [a for a in data["areas"] if a["kind"] == "household"]
    assert len(household) == 23 and {a["dates"][-1][:4] for a in household} == {"2027"}
    # "Krekenavos gatvių: Akmenės, ...": Krekenava by street.
    whole, streets = mixed_waste(data, place(data, "Krekenava", "mstl."))
    assert whole is None and len(streets) == 24
    assert streets["Akmenės g."][0].startswith("Krekenavos sen.: Ąžuolytės k.")
    assert streets["Bažnyčios g."][0].startswith("Krekenavos sen.: Baibokų k.")
    # Paežerys I: route 3 but three streets, which have route 4.
    whole, streets = mixed_waste(data, place(data, "Paežerys I"))
    assert whole.startswith("Paįstrio sen.: Šeškų k.")
    assert set(streets) == {"Miglės g.", "Kedrų g.", "Medeinos g."}
    assert streets["Miglės g."] == ["Panevėžio sen.: Paežerio I k., (Medeinos, Miglės, Kedrų g. )"]
    # Šeškai: one house of Panevėžio aplinkl. has days of its own, one more choice.
    whole, streets = mixed_waste(data, place(data, "Šeškai"))
    assert whole.startswith("Paįstrio sen.: Šeškų k.")
    assert sorted(streets["Panevėžio aplinkl."]) == ["Panevėžio aplinkl. 201, Šeškų k.", whole]
    # "Velžio seniūnija: Kirkūnų k., ...".
    assert mixed_waste(data, place(data, "Kirkūnai"))[0].startswith("Panevėžio sen.: Piniavos k.")
    unknown = sorted(w.split(": ", 2)[-1] for w in warnings if w.startswith("not a settlement"))
    assert unknown == ["Ramygalos m.: Maironio g."]


# --- the published file ------------------------------------------------------------------


def test_one_file_for_the_four_municipalities(parts, tmp_path):
    built = [
        (pratc.BY_ID[key].provider, {**data, "warnings": len(warnings)})
        for key, (_, data, warnings) in parts.items()
    ]
    dataset = merge_parts(built, pratc.PAGE_URL)
    assert [p["id"] for p in dataset["providers"]] == [
        "pasvalys",
        "rokiskis",
        "birzai",
        "panevezio-r",
    ]
    assert {p["name"] for p in dataset["providers"]} == {pratc.COMPANY}
    (tmp_path / "panevezio-ratc").mkdir()
    (tmp_path / "panevezio-ratc" / "schedule.json").write_text(
        json.dumps(dataset), encoding="utf-8"
    )
    assert status.main(["--site", str(tmp_path)]) == 0
    text = (tmp_path / "metrics.txt").read_text(encoding="utf-8")
    # A source each, counting the settlements with a schedule.
    assert 'siuksliaveze_data_places{source="pasvalys"} 267' in text
    assert 'siuksliaveze_data_places{source="panevezio-r"} 453' in text
    assert 'siuksliaveze_data_areas{source="birzai",kind="food"} 3' in text
    # 2026-12-31: the last mixed waste pickup of Biržų r.
    last = 'siuksliaveze_data_last_date_timestamp_seconds{source="birzai",kind="household"}'
    assert f"{last} 1798675200" in text


class _Today(date):
    @classmethod
    def today(cls):
        return TODAY


def test_a_municipality_whose_places_stop_matching_keeps_yesterdays_part(
    parts, monkeypatch, tmp_path
):
    """Panevėžio r. matching too few settlements keeps its part of the published file; the
    other three are built (main, from the saved page and files and the snapshots)."""
    yesterday = "2026-11-20T04:30:00+00:00"
    _, data, _ = parts["panevezio-r"]
    published = merge_parts(
        [(pratc.PANEVEZIO_R.provider, {**data, "generatedAt": yesterday, "warnings": 0})]
    )
    monkeypatch.setattr(pratc.http, "get", serve)
    monkeypatch.setattr(pratc, "fetch_page", lambda: PAGE)
    monkeypatch.setattr(pratc, "date", _Today)
    monkeypatch.setattr(pratc.build, "load_published", lambda url: lambda: published)
    strict = dataclasses.replace(pratc.PANEVEZIO_R, min_places=10_000)
    monkeypatch.setattr(pratc, "MUNICIPALITIES", (*pratc.MUNICIPALITIES[:3], strict))
    assert pratc.main(["--out", str(tmp_path)]) == 0
    dataset = json.loads((tmp_path / "schedule.json").read_text(encoding="utf-8"))
    built = {p["id"]: p["generatedAt"] for p in dataset["providers"]}
    assert built["panevezio-r"] == yesterday
    assert all(built[key] > yesterday for key in ("pasvalys", "rokiskis", "birzai"))
    ours = [a for a in dataset["areas"] if a["provider"] == "panevezio-r"]
    assert len(ours) == len(data["areas"])
    addresses = json.loads((tmp_path / "addresses.json").read_text(encoding="utf-8"))
    assert len(addresses["points"]) > 70_000
    # --strict: the build fails instead.
    assert pratc.main(["--strict", "--out", str(tmp_path / "strict")]) == 1


def test_a_route_to_transcribe_again_keeps_yesterdays_mixed_waste(
    parts, monkeypatch, tmp_path, capsys
):
    """Panevėžio r.'s document with a route the transcription doesn't have: its mixed waste
    rows are yesterday's, its packaging and glass today's, with a warning on the run."""
    yesterday = "2026-11-20T04:30:00+00:00"
    _, data, _ = parts["panevezio-r"]
    old = [dict(a, dates=a["dates"][:1]) if a["kind"] == "household" else a for a in data["areas"]]
    published = merge_parts(
        [(pratc.PANEVEZIO_R.provider, {**data, "areas": old, "generatedAt": yesterday})]
    )
    transcription = pratc_word.load_transcription()
    transcription["routes"] = transcription["routes"][1:]  # not route 3
    monkeypatch.setattr(pratc_word, "load_transcription", lambda: transcription)
    monkeypatch.setattr(pratc.http, "get", serve)
    monkeypatch.setattr(pratc, "fetch_page", lambda: PAGE)
    monkeypatch.setattr(pratc, "date", _Today)
    monkeypatch.setattr(pratc.build, "load_published", lambda url: lambda: published)
    monkeypatch.setattr(pratc, "MUNICIPALITIES", (pratc.PANEVEZIO_R,))
    assert pratc.main(["--out", str(tmp_path)]) == 0
    dataset = json.loads((tmp_path / "schedule.json").read_text(encoding="utf-8"))
    assert dataset["providers"][0]["generatedAt"] > yesterday
    rows = {a["id"]: a for a in dataset["areas"]}
    assert all(rows[a["id"]]["dates"] == a["dates"] for a in old)  # yesterday's household rows
    # Read as the document's rows: route 1's "... ir kitų Karsakiškio seniūnijos gyvenviečių".
    karsakiskio = [loc for loc in dataset["locations"] if loc["district"] == "Karsakiškio"]
    assert karsakiskio and all("household" in loc["schedule"] for loc in karsakiskio)
    assert {a["kind"] for a in dataset["areas"]} == {"household", "packaging", "glass", "food"}
    out = capsys.readouterr().out
    assert "::warning::Panevėžio r.: Mišrių komunalinių grafikas1.doc: can't be read" in out
    assert "re-transcribe it" in out
    # --strict (the live-build check): the build fails.
    assert pratc.main(["--strict", "--out", str(tmp_path / "strict")]) == 1


def test_the_food_waste_of_2027_continues_that_of_2026(monkeypatch):
    monkeypatch.setattr(pratc.http, "get", serve)
    page = with_item("Biržų r. atliekų", FOOD_ITEM)
    files, warnings = pratc.download(pratc.BIRZAI, TODAY, 31, page=lambda: page)
    food = [(f, content) for f, content in files if f.kind == "food"]
    assert [FILES[f.file_name] for f, _ in food] == ["birzu-r-maistas.xlsx", FOOD_2027]
    assert not any("food" in w for w in warnings)
    old, new = (pratc.parse_file(f, content, pratc.BIRZAI) for f, content in food)
    # The rows of shared containers, one with a day typed wrong ("7;14;2128"), aren't read.
    assert len(new.areas) == 3
    assert all(len(a.dates) == 21 and {d.year for d in a.dates} == {2027} for a in new.areas)
    assert date(2027, 1, 12) in new.areas[2].dates and date(2027, 12, 28) in new.areas[2].dates
    parts = list(zip([f for f, _ in food], [copy.deepcopy(old), copy.deepcopy(new)], strict=True))
    assert pratc.combine(parts, registry(pratc.BIRZAI), TODAY, pratc.BIRZAI) == []
    assert [max(a.dates).year for a in parts[0][1].areas] == [2027] * 3
    # In January last year's file isn't read any more.
    files, warnings = pratc.download(pratc.BIRZAI, date(2027, 1, 1), 31, page=lambda: page)
    assert [FILES[f.file_name] for f, _ in files if f.kind == "food"] == [FOOD_2027]
    assert not any("food" in w for w in warnings)


def test_a_gardens_street_is_the_one_of_that_name_before_one_it_may_be_a_typo_of():
    """Rokiškio r.: Meldučiai has Kurkliečių g., Kurklaičiai II Kurklaičių g."""
    index = Index(registry(pratc.ROKISKIS))
    places = pratc.Places(index, pratc.ROKISKIS.provider, defaultdict(dict))
    assert places.garden("Sodų", "Kurkliečių g.").startswith("Meldučių k. (Kurkliečių g.)")


def food_of_panevezio_r(name):
    source = SourceFile("food", "https://www.pratc.lt/uploads/x.xlsx", name)
    return source, pratc.parse_file(source, fixture(f"pratc/{name}"), pratc.PANEVEZIO_R)


def test_panevezio_r_food_waste():
    _, parsed = food_of_panevezio_r("panevezio-r-maistas-2027.xlsx")
    # The containers of the houses; the row of shared ones, in Velžys and Liūdynė too, isn't read.
    [area] = parsed.areas
    assert (area.kind, area.name) == ("food", "Dembava, Pažagieniai")
    assert len(parsed.warnings) == 1 and "shared containers; not read" in parsed.warnings[0]
    # Every other Wednesday from April to October. The column of April is titled "Balanadis".
    assert len(area.dates) == 20 and {d.weekday() for d in area.dates} == {2}
    assert min(area.dates) == date(2027, 1, 6) and max(area.dates) == date(2027, 12, 8)
    assert {d for d in area.dates if d.month == 4} == {date(2027, 4, 14), date(2027, 4, 28)}


def test_panevezio_r_food_waste_of_2027_continues_that_of_2026():
    files = [food_of_panevezio_r(f"panevezio-r-maistas{year}.xlsx") for year in ("", "-2027")]
    bare = dataclasses.replace(pratc.PANEVEZIO_R, min_areas={})
    assert pratc.combine(files, registry(pratc.PANEVEZIO_R), date(2026, 12, 20), bare) == []
    [area] = files[0][1].areas
    assert min(area.dates).year == 2026 and max(area.dates) == date(2027, 12, 8)
    # Without the file of 2027, its food waste is reported in January.
    files = [food_of_panevezio_r("panevezio-r-maistas.xlsx")]
    assert pratc.combine(files, registry(pratc.PANEVEZIO_R), date(2027, 1, 1), bare) == [
        "Panevėžio r.: no food schedule for 2027 on the page"
    ]


def test_a_name_of_two_elderships_is_the_settlement_by_the_lists_others():
    places = pratc.DocumentRoutes(
        Index(registry(pratc.PANEVEZIO_R)), pratc.PANEVEZIO_R.provider, defaultdict(dict)
    )

    def read(text):
        found, _ = places.clauses(Area("food", text))
        return sorted({(s.name, s.district) for s, _ in found}), places.unknown

    # 5 km from Pažagieniai (Panevėžio sen.), or 31 km.
    dembava, pazagieniai = ("Dembava", "Velžio"), ("Pažagieniai", "Panevėžio")
    assert read("Dembava, Pažagieniai") == ([dembava, pazagieniai], [])
    unclear = ["Panevėžio r.: Dembava (in Krekenavos sen., Velžio sen.)"]
    # Nothing to tell by, and a list whose other place is about as far from both.
    assert read("Dembava") == ([], unclear)
    assert read("Dembava, Naujamiestis") == ([("Naujamiestis", "Naujamiesčio")], unclear)
    # What the list says comes first: an eldership, or one most of its other places are in.
    assert read("Dembavos k. Krekenavos sen., Pažagienių k.")[0] == [
        ("Dembava", "Krekenavos"),
        pazagieniai,
    ]


def test_which_settlement_of_a_name_the_distance_gives(monkeypatch):
    """Dembava of Velžio or Krekenavos sen., on a map of the test's own (a degree of latitude is
    111 km): the lists' other places are of a third eldership."""
    places = pratc.DocumentRoutes(
        Index(registry(pratc.PANEVEZIO_R)), pratc.PANEVEZIO_R.provider, defaultdict(dict)
    )
    settlements = {(s.name, s.district): s for s in places.index.registry.settlements}
    velzio, krekenavos = settlements["Dembava", "Velžio"], settlements["Dembava", "Krekenavos"]
    others = ("Pažagieniai", "Lepšiai", "Stetiškiai")
    codes = {name: settlements[name, "Panevėžio"].code for name in others}

    def dembava(text, map, **named):
        centres = {velzio.code: map.get("V"), krekenavos.code: map.get("K")}
        centres |= {codes[name]: map.get(name) for name in others}
        centres |= {settlements[k].code: v for k, v in map.items() if isinstance(k, tuple)}
        known = {code: (lat, 24.0) for code, lat in centres.items() if lat is not None}
        monkeypatch.setattr(pratc, "_centres", lambda _: known)
        found, _ = places.clauses(Area("food", text))
        return {s.district for s, _ in found if s.name == "Dembava"}

    two = "Dembava, Pažagieniai"
    # Much nearer: 4 times, neither 3.5 nor less.
    assert dembava(two, {"Pažagieniai": 55.0, "V": 55.01, "K": 55.045}) == {"Velžio"}
    assert dembava(two, {"Pažagieniai": 55.0, "V": 55.045, "K": 55.01}) == {"Krekenavos"}
    assert dembava(two, {"Pažagieniai": 55.0, "V": 55.01, "K": 55.035}) == set()
    # To the nearest of the list's places, whichever is listed first; one without addresses
    # says nothing, and neither does a Dembava without.
    three = "Dembava, Pažagieniai, Lepšiai"
    far = {"Pažagieniai": 55.0, "Lepšiai": 56.0, "V": 55.01, "K": 55.4}
    assert dembava(three, far) == {"Velžio"}
    assert dembava(three, {**far, "Lepšiai": None}) == {"Velžio"}
    assert dembava(two, {"Pažagieniai": 55.0, "V": 55.01}) == set()
    assert dembava(two, {"V": 55.01, "K": 55.4}) == set()
    # Not what the row before named.
    assert dembava("Dembava", far) == set()
    # An eldership most of the list's other places are in comes first.
    with_glitenai = {**far, ("Glitėnai", "Krekenavos"): 57.0}
    assert dembava("Dembava, Pažagieniai, Glitėnai", with_glitenai) == {"Krekenavos"}


def test_the_nearest_of_several_settlements_of_a_name(monkeypatch):
    places = pratc.Places(
        Index(registry(pratc.PANEVEZIO_R)), pratc.PANEVEZIO_R.provider, defaultdict(dict)
    )
    some = [s for s in places.index.registry.settlements if s.name == "Dembava"][0]

    def nearest(*namesakes):
        """`namesakes`: (eldership, latitude) of each; the list's other place is at 55."""
        known = {0: (55.0, 24.0)} | {i: (lat, 24.0) for i, (_, lat) in enumerate(namesakes, 1)}
        monkeypatch.setattr(pratc, "_centres", lambda _: known)
        places.sure = [dataclasses.replace(some, code=0)]
        return places.nearest(
            [dataclasses.replace(some, code=i, district=d) for i, (d, _) in enumerate(namesakes, 1)]
        )

    # Of three, the next nearest counts; of two in one eldership, the nearer.
    assert nearest(("A", 55.3), ("B", 55.01), ("C", 55.1)) == "B"
    assert nearest(("A", 55.3), ("B", 55.01), ("C", 55.02)) is None
    assert nearest(("A", 55.01), ("A", 55.3), ("B", 55.1)) == "A"


def test_a_months_title_that_isnt_read():
    names = "Sausis Vasaris Kovas Balandis Gegužė Birželis Liepa Rugpjūtis Rugsėjis Spalis"
    names = [*names.split(), "Lapkritis", "Gruodis"]
    days = ["6", "3", "3", "14;28", "12", "9", "7", "4", "1", "13", "10", "8"]

    def parsed(titles, days=days):
        rows = [["Grafikas 2027 m."], ["Grafikas", "Maršrutas", *titles], ["I", "Dembava", *days]]
        return tratc.parse_sheet(rows, "food", "MA", "x.xlsx").areas[0].dates

    def named(**titles):
        return [titles.get(name, name) for name in names]

    assert len(parsed(names)) == 13
    assert parsed(named(Balandis="Balanadis", Gruodis="Gruodsi")) == parsed(names)
    assert parsed(named(Gruodis="Grudois")) == parsed(names)
    assert parsed(named(Gegužė="Geguze", Birželis="Birzelis")) == parsed(names)
    # Any other title, or none: the dates below it would be lost.
    unread = "unexpected month columns|beside the months"
    for month in ("Balandis", "Sausis", "Gruodis"):
        for title in ("Blnds", "", "Kovas"):
            with pytest.raises(ValueError, match=unread):
                parsed(named(**{month: title}))
    # So in a part of a year.
    assert len(parsed(names[:7], days[:7])) == 8
    for titles in (["Susis", *names[1:7]], [*names[:6], "Leipa"], [*names[:2], "Kvs", *names[3:7]]):
        with pytest.raises(ValueError, match=unread):
            parsed(titles, days[:7])
    # A month that is over, in a hidden column (Plungės r., March 2026), is no such title.
    assert len(parsed(["", *names[1:]], ["", *days[1:]])) == 12
    assert len(parsed(names[:11], days[:11])) == 12
    # Nor is a column of notes, between the months or after them.
    with_notes = [*names[:3], "Pastabos", *names[3:]]
    assert parsed(with_notes, [*days[:3], "be 5 d.", *days[3:]]) == parsed(names)
    assert parsed([*names, "Pastabos"], [*days, "be 5 d."]) == parsed(names)


def test_a_table_of_rules_with_a_misspelt_month():
    """parse_rules (Pasvalio r.'s packaging and glass) reads its titles the same way."""
    names = ["Sausis", "Vasaris", "Kovas", "Balanadis", "Gegužė", "Birželis", "Liepa", "Rugpjūtis"]
    names += ["Rugsėjis", "Spalis", "Lapkritis", "Gruodis"]
    header = ["Nr.", "Maršrutas (vietovė)", *names]
    texts = [["GRAFIKAS 2026 M.", *[""] * 13], header]
    rule = ["5", "Degenių k.", "Pirmą mėnesio ketvirtadienį", *[""] * 11]
    days = ["", "", "1", "5", "5", "2", "7", "4", "2", "6", "3", "1", "5", "3"]
    rows = [*texts, rule, days]
    parsed = pratc.parse_rules(rows, rows, 1, "glass", "x", "x.xlsx", "rokiskis")
    assert date(2026, 4, 2) in parsed.areas[0].dates and len(parsed.areas[0].dates) == 12
