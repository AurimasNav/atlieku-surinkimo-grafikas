"""Molėtų r.: the page of UAB „Molėtų švara“, its twelve PDFs (one per eldership and the town's),
the main settlements' and the villages' rows, the town's streets, the notice next to Alantos
sen.'s file, 2027's files next to 2026's, a pickup over two days, and yesterday's rows for a file
that can't be read."""

import json
from collections import defaultdict
from datetime import date
from functools import partial
from urllib.parse import unquote

import pytest
from test_parsers import FIXTURES, fixture

from schedule_pipeline import aratc, build, moletai, regions, status, tratc
from schedule_pipeline.build import build_dataset, merge_parts
from schedule_pipeline.locations import Index
from schedule_pipeline.model import Area, ParseResult
from schedule_pipeline.registry import Registry

TODAY = date(2026, 11, 21)
UPLOADS = "https://www.moletusvara.lt/uploads/Grafikai/"
# The files the page links, by their names, and their copies in fixtures/moletai.
COPIES = {
    "2026_ALANTOS_SEN_grafikas.pdf": "alantos.pdf",
    "2026_BALNINKU_SEN_grafikas.pdf": "balninku.pdf",
    "2026_CIULENU_SEN_grafikas.pdf": "ciulenu.pdf",
    "2026_DUBINGIU_SEN_grafikas.pdf": "dubingiu.pdf",
    "2026_GIEDRAICIU_SEN_grafikas.pdf": "giedraiciu.pdf",
    "2026_INTURKES_SEN_grafikas.pdf": "inturkes.pdf",
    "2026_JONISKIO_SEN_grafikas.pdf": "joniskio.pdf",
    "2026_LUOKESOS_SEN_ir_dalies_GIEDRAICIU_SEN_grafikas.pdf": "luokesos.pdf",
    "2026_MINDUNU_SEN_grafikas.pdf": "mindunu.pdf",
    "2026_MOLETU_MIESTAS_(1).pdf": "moletu-m.pdf",
    "2026_SUGINCIU_SEN_grafikas.pdf": "suginciu.pdf",
    "2026_VIDENISKIU_SEN_grafikas.pdf": "videniskiu.pdf",
}
# The page of 23 December 2026: 2027's files under the elderships, 2026's in a section of theirs.
COPIES_2027 = {
    "2027_ALANTOS_SEN_grafikas.pdf": "2027-alantos.pdf",
    "2027_BALNINKU_SEN_grafikas.pdf": "2027-balninku.pdf",
    "2027_CIULENU_SEN_grafikas.pdf": "2027-ciulenu.pdf",
    "2027_DUBINGIU_SEN_grafikas.pdf": "2027-dubingiu.pdf",
    "2027_GIEDRAICIU_SEN_grafikas.pdf": "2027-giedraiciu.pdf",
    "2027_INTURKES_SEN_grafikas.pdf": "2027-inturkes.pdf",
    "2027_JONISKIO_SEN_grafikas.pdf": "2027-joniskio.pdf",
    "2027_LUOKESOS_SEN_ir_dalies_GIEDRAICIU_SEN_grafikas.pdf": "2027-luokesos.pdf",
    "2027_MINDUNU_SEN_grafikas.pdf": "2027-mindunu.pdf",
    "2027_MOLETU_MIESTAS.pdf": "2027-moletu-m.pdf",
    "2027_SUGINCIU_SEN_grafikas.pdf": "2027-suginciu.pdf",
    "2027_VIDENISKIU_SEN_grafikas.pdf": "2027-videniskiu.pdf",
}
DECEMBER_23 = date(2026, 12, 23)
REGISTRY = "moletai/registry-moletu-r-2026-11-21.json"
NOTICE = (
    "ATKREIPIAME DĖMESĮ, KAD PAANKSTINAMAS KIEKVIENO MĖNESIO PIRMAS ATLIEKŲ RINKIMAS "
    "(perkeliamas iš ketvirtadienio į antradienį)"
)


def serve(url, timeout=0):
    """The saved page and files, as moletai.http.get."""
    if url == moletai.PAGE_URL:
        return fixture("moletai/page.html")
    return fixture(f"moletai/{COPIES[unquote(url.rsplit('/', 1)[-1])]}")


def serve_2027(url, timeout=0):
    """The page of 23 December 2026 and its files, as moletai.http.get."""
    if url == moletai.PAGE_URL:
        return fixture("moletai/page-2027.html")
    return fixture(f"moletai/{(COPIES | COPIES_2027)[unquote(url.rsplit('/', 1)[-1])]}")


def parsed(copy, group, year=2026, notices=()):
    file = moletai.ScheduleFile(
        "household", f"{UPLOADS}{copy}", copy, group=group, year=year, notices=notices
    )
    return moletai.parse_file(file, fixture(f"moletai/{copy}"))


@pytest.fixture(scope="module")
def built():
    """The part as the daily job builds it from the page, with every date of the year kept."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(moletai.http, "get", serve)
        files, warnings = moletai.download(TODAY, 366)
        registry = aratc.town_elderships(Registry.load(FIXTURES / REGISTRY))
        data, more = build_dataset(files, registry, TODAY, 366, moletai.source())
    return files, data, warnings + more


def build_2027(today):
    """The part from the page of 23 December 2026, as the daily job builds it on a day."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(moletai.http, "get", serve_2027)
        files, warnings = moletai.download(today, 31)
    registry = aratc.town_elderships(Registry.load(FIXTURES / REGISTRY))
    data, more = build_dataset(files, registry, today, 31, moletai.source())
    return files, data, warnings + more


@pytest.fixture(scope="module")
def december():
    return build_2027(DECEMBER_23)


@pytest.fixture(scope="module")
def january():
    return build_2027(date(2027, 1, 5))


def place(data, name, kind=None, district=None):
    return next(
        loc
        for loc in data["locations"]
        if loc["name"] == name
        and kind in (None, loc["type"])
        and district in (None, loc["district"])
    )


def rows(data, name, waste="household", kind=None, district=None):
    """The names of a place's rows of a kind."""
    schedule = place(data, name, kind, district)["schedule"][waste]
    ids = [schedule["area"]] if "area" in schedule else schedule["candidates"]
    by_id = {a["id"]: a for a in data["areas"]}
    return [by_id[i] for i in ids]


# --- the page ----------------------------------------------------------------


def test_finds_a_file_per_eldership_and_the_towns_by_their_links():
    files, warnings = moletai.find_files(fixture("moletai/page.html").decode("utf-8"))
    assert sorted(f.file_name for f in files) == sorted(COPIES)
    assert {f.group for f in files} == moletai.ELDERSHIPS | {moletai.TOWN}
    assert {(f.kind, f.year) for f in files} == {("household", 2026)}
    # Relative to the page's <base>, not to the page.
    assert all(f.url.startswith(UPLOADS) for f in files)
    # The notice next to Alantos sen.'s link, and none next to the others.
    assert {f.group: f.notices for f in files if f.notices} == {"Alantos": (NOTICE,)}
    assert warnings == []


def test_next_years_file_of_an_eldership_is_read_next_to_this_years():
    def file(group, year):
        return moletai.ScheduleFile(
            "household", f"{UPLOADS}{group}{year}.pdf", "x", group=group, year=year
        )

    groups = moletai.ELDERSHIPS | {moletai.TOWN}
    files = [file(g, 2026) for g in groups] + [file("Alantos", 2027), file("Mindūnų", 2025)]
    chosen, warnings = moletai.select_files(files, TODAY)
    assert sorted(f.year for f in chosen if f.group == "Alantos") == [2026, 2027]
    assert len(chosen) == 13 and warnings == []
    with pytest.raises(build.ValidationError, match="Videniškių"):
        moletai.select_files([f for f in files if f.group != "Videniškių"], TODAY)


def test_links_of_other_years_elderships_or_texts():
    def page(heading, href, text):
        return (
            f'<base href="https://www.moletusvara.lt/" /><div><a class="accord-toggler" href="#">'
            f'{heading}</a><div class="accord"><div><p><a href="{href}">{text}</a></p></div></div>'
            "</div>"
        )

    link = "2026 m. Molėtų r. Alantos sen. komunalinių atliekų surinkimo grafikas"
    with pytest.raises(ValueError, match="a file of 2027, its link says 2026"):
        moletai.find_files(page("ALANTOS SENIŪNIJA", "uploads/2027_ALANTOS.pdf", link))
    with pytest.raises(ValueError, match="the file of Alantos under 'BALNINKŲ SENIŪNIJA'"):
        moletai.find_files(page("BALNINKŲ SENIŪNIJA", "uploads/a.pdf", link))
    # A PDF of another text is reported; one of the shared containers isn't.
    files, warnings = moletai.find_files(page("ALANTOS SENIŪNIJA", "uploads/a.pdf", "Pakeitimai"))
    assert files == [] and warnings == ["a.pdf: not read, a link of no eldership: 'Pakeitimai'"]
    shared = page("Kolektyvinio naudojimo ir juridinių asmenų konteineriai", "u/b.pdf", "2026 m.")
    assert moletai.find_files(shared) == ([], [])


def test_next_years_files_and_the_section_of_this_years():
    files, warnings = moletai.find_files(fixture("moletai/page-2027.html").decode("utf-8"))
    assert sorted(f.file_name for f in files) == sorted(COPIES | COPIES_2027)
    for year in (2026, 2027):
        mine = {f.group for f in files if f.year == year}
        assert mine == moletai.ELDERSHIPS | {moletai.TOWN}
    assert warnings == []
    # A file of another year in the section of a year.
    html = (
        '<div><a class="accord-toggler" href="#">2026 m. atliekų surinkimo grafikai</a>'
        '<div class="accord"><a href="a.pdf">2027 m. Molėtų r. Alantos sen. komunalinių atliekų '
        "surinkimo grafikas</a></div></div>"
    )
    with pytest.raises(ValueError, match="a file of 2027 under '2026 m. atliekų surinkimo"):
        moletai.find_files(html)
    # A text in the section of a year: reported once, no file's notice.
    link = '<a href="{0}.pdf">2026 m. Molėtų r. {0} sen. komunalinių atliekų surinkimo grafikas</a>'
    html = (
        '<div><a class="accord-toggler" href="#">2026 m. atliekų surinkimo grafikai</a>'
        f'<div class="accord"><p>{NOTICE}</p>{link.format("Alantos")}{link.format("Balninkų")}'
        "</div></div>"
    )
    files, warnings = moletai.find_files(html)
    assert [f.notices for f in files] == [(), ()]
    assert warnings == [f"a notice under '2026 m. atliekų surinkimo grafikai': {NOTICE!r}"]


# --- the tables ------------------------------------------------------------------


def test_the_main_settlements_villages_packaging_and_glass():
    result = parsed("alantos.pdf", "Alantos", notices=(NOTICE,))
    areas = {a.name: a for a in result.areas}
    main = areas["Alantos sen.: Pagrindinės gyvenvietės: Alanta"]
    villages = next(a for a in result.areas if a.kind == "household" and a is not main)
    assert villages.name.startswith("Alantos sen.: Alanta ir seniūnijos kaimai: Adomiškėlis,")
    assert villages.name.endswith("Šunakojai, Žygeliškis ir kiti...")
    # "13 | 10 | 10 | 14 / 24 | ... | 8": twice a month from April to September.
    assert sorted(main.dates)[:5] == [
        date(2026, 1, 13),
        date(2026, 2, 10),
        date(2026, 3, 10),
        date(2026, 4, 14),
        date(2026, 4, 24),
    ]
    assert len(main.dates) == 18 and len(villages.dates) == 12 and villages.dates < main.dates
    assert villages.weekday == "Antradienis" and main.weekday is None
    kinds = sorted(a.kind for a in result.areas)
    assert kinds == ["glass", "household", "household", "packaging"]
    glass = next(a for a in result.areas if a.kind == "glass")
    # "23 | - | - | 24 | - | - | 24 | - | - | 23 | - | -": four times a year.
    assert sorted(glass.dates) == [
        date(2026, 1, 23),
        date(2026, 4, 24),
        date(2026, 7, 24),
        date(2026, 10, 23),
    ]
    # The businesses' extra pickups aren't read, the notice agrees with the file.
    assert not any("Užsakomieji" in a.name for a in result.areas)
    assert result.warnings == []
    assert {a.district for a in result.areas} == {"Molėtų r."}


def test_the_towns_streets_and_green_waste():
    areas = parsed("moletu-m.pdf", moletai.TOWN).areas
    assert (
        sorted(a.kind for a in areas)
        == ["glass"] * 3 + ["green"] + ["household"] * 3 + ["packaging"] * 3
    )
    green = next(a for a in areas if a.kind == "green")
    assert green.name == "Molėtų miestas" and len(green.dates) == 17
    first = next(a for a in areas if a.kind == "household")
    assert first.name.startswith("Molėtų m.: Alberto Jauniškio g., Aušros g.,")
    assert first.name.endswith("Vilniaus g. (iki 79 nr.), Žalioji g.")


def test_the_file_of_an_eldership_and_part_of_another():
    areas = parsed("luokesos.pdf", "Luokesos").areas
    assert {a.name.split(":")[0] for a in areas} == {"Luokesos sen. ir dalies Giedraičių sen."}


def test_a_notice_the_file_disagrees_with_fails_another_is_reported():
    later = NOTICE.replace("į antradienį", "į trečiadienį")
    with pytest.raises(ValueError, match="first pickup of each month to Trečiadienis"):
        parsed("alantos.pdf", "Alantos", notices=(later,))
    result = parsed("balninku.pdf", "Balninkų", notices=("Grafikas atnaujintas",))
    assert result.warnings == [
        "balninku.pdf: a notice next to it on the page: 'Grafikas atnaujintas'"
    ]
    # A first pickup over two days, from Monday: "11-12" January 2027.
    file = moletai.ScheduleFile("household", "u", "a.pdf", group="Alantos", notices=(NOTICE,))
    monday = moletai._Row("Alanta", "household", {(date(2027, 1, 11), date(2027, 1, 12))})
    with pytest.raises(ValueError, match="first pickup of each month to Antradienis"):
        moletai._check_notices(file, [monday])


def test_a_title_of_another_eldership_or_year_fails():
    with pytest.raises(ValueError, match="the title says Alantos 2026, the link Balninkų 2026"):
        parsed("alantos.pdf", "Balninkų")
    with pytest.raises(ValueError, match="the link Alantos 2027"):
        parsed("alantos.pdf", "Alantos", year=2027)


def test_villages_whose_first_settlements_arent_main_ones_fail():
    def row(label, days):
        pickups = {(date(2026, 1, d), date(2026, 1, d)) for d in days}
        return moletai._Row(label, "household", pickups)

    main = row("Pagrindinės gyvenvietės: Alanta", [13, 27])
    moletai._check_villages([main, row("Alanta ir seniūnijos kaimai: A ir kiti...", [13])], "x")
    with pytest.raises(ValueError, match="aren't all main settlements"):
        moletai._check_villages([main, row("Kazlai ir seniūnijos kaimai: A ir kiti", [13])], "x")
    with pytest.raises(ValueError, match="the main settlements haven't"):
        moletai._check_villages([main, row("Alanta ir seniūnijos kaimai: A ir kiti", [14])], "x")
    # The villages' row is checked against the one row of main settlements.
    for mains in ([], [main, main]):
        with pytest.raises(ValueError, match=f"{len(mains)} rows of main settlements"):
            moletai._check_villages([*mains, row("Adomiškėlis, Avilčiai ir kiti...", [13])], "x")
    # 2027's villages alone: the same dates, no first settlements.
    moletai._check_villages([main, row("Adomiškėlis, Avilčiai ir kiti...", [13])], "x")
    with pytest.raises(ValueError, match="the main settlements haven't"):
        moletai._check_villages([main, row("Adomiškėlis, Avilčiai ir kiti...", [14])], "x")


def test_the_villages_alone_and_other_settlements_of_2027():
    areas = parsed("2027-balninku.pdf", "Balninkų", 2027).areas
    main, villages = (a for a in areas if a.kind == "household")
    assert main.name.endswith(": Pagrindinės gyvenvietės: Balninkai, Dapkūniškiai, Girsteitiškis")
    assert villages.name.startswith("Balninkų sen.: Aklušė, Gėliogaliai,")
    assert (min(villages.dates), len(villages.dates)) == (date(2027, 1, 5), 12)
    assert villages.dates < main.dates and len(main.dates) == 18
    packaging = next(a for a in areas if a.kind == "packaging")
    assert " ir kitos gyvenvietės: Aklušė, " in packaging.name
    assert min(packaging.dates) == date(2027, 1, 19)


def test_villages_of_another_number_of_elderships_than_the_title_fail(monkeypatch):
    read = moletai._rows

    def rows_of_two(pdf, year, where):
        rows = read(pdf, year, where)
        for r in rows:
            r.label = r.label.replace("ir seniūnijos kaimai", "ir seniūnijų kaimai")
        return rows

    monkeypatch.setattr(moletai, "_rows", rows_of_two)
    with pytest.raises(ValueError, match="in a file of Alantos sen. only"):
        parsed("alantos.pdf", "Alantos")


def test_packaging_of_the_villages_alone():
    # No file has it yet; the mixed waste row of 2027 does.
    registry = aratc.town_elderships(Registry.load(FIXTURES / REGISTRY))
    reader = moletai.Routes(Index(registry), moletai.PROVIDER, defaultdict(dict))
    for kind in ("household", "packaging"):
        area = Area(kind, "Alantos sen.: Adomiškėlis, Avilčiai ir kiti...", moletai.LABEL)
        clauses, _ = reader.clauses(area)
        named = sorted(s.name for s, c in clauses if not c.fallback)
        assert named == ["Adomiškėlis", "Avilčiai"] and reader.unknown == []


def test_a_pickup_over_two_days_is_shown_as_text():
    # "11-12 | 8-9 | 8-9 | 12-13 / 27 | ...": the file doesn't say whose day is which.
    result = parsed("2027-alantos.pdf", "Alantos", 2027)
    main, villages = (a for a in result.areas if a.kind == "household")
    assert main.dates == villages.dates == set()
    assert main.note == (
        "2027 m. sausio 11-12, vasario 8-9, kovo 8-9, balandžio 12-13 / 27, gegužės 10-11 / 24, "
        "birželio 7-8 / 29, liepos 12-13 / 29, rugpjūčio 9-10 / 30, rugsėjo 13-14 / 28, "
        "spalio 11-12, lapkričio 8-9, gruodžio 13-14"
    )
    assert villages.note.startswith("2027 m. sausio 11-12,") and "/" not in villages.note
    assert [w.split(": ")[2] for w in result.warnings] == [
        "pickups over two days, without which places have which day"
    ] * 2
    # Its packaging and glass have one day.
    packaging = next(a for a in result.areas if a.kind == "packaging")
    assert min(packaging.dates) == date(2027, 1, 26) and packaging.note is None


def test_the_days_of_a_cell():
    def days(cell, month=1):
        found = moletai._pickups(cell, 2027, month, "x")
        return sorted((first.day, last.day) for first, last in found)

    assert days("-") == [] and days("13") == [(13, 13)]
    assert days("14 / 24") == [(14, 14), (24, 24)]
    assert days("12-13 / 27") == [(12, 13), (27, 27)] and days("30 - 31") == [(30, 31)]
    for cell, error in (
        ("11-13", "not two days in a row"),
        ("12-11", "not two days in a row"),
        ("11-11", "not two days in a row"),
        ("31-32", "day 31-32 of 2027-01"),
        ("11-12-13", "not days"),
        ("11 12", "not days"),
        ("-12", "not days"),
        ("", "not days"),
    ):
        with pytest.raises(ValueError, match=error):
            days(cell)
    with pytest.raises(ValueError, match="day 28-29 of 2027-02"):
        days("28-29", month=2)


# --- the places ----------------------------------------------------------------


def test_counts(built):
    _, data, warnings = built
    stats = data["matching"]
    assert stats["locations"] == 891
    # Every settlement has mixed waste; the villages of Giedraičių sen. that neither its file nor
    # Luokesos sen.'s names have both, and the town is split by street.
    assert (stats["household.single"], stats["household.ambiguous"]) == (793, 97)
    assert (stats["household.byStreet"], stats.get("household.none", 0)) == (1, 0)
    assert (stats["packaging.single"], stats["glass.single"]) == (793, 793)
    assert (stats["green.single"], stats["green.none"]) == (1, 890)
    kinds = {}
    for area in data["areas"]:
        kinds[area["kind"]] = kinds.get(area["kind"], 0) + 1
    assert kinds == {"household": 25, "packaging": 14, "glass": 14, "green": 1}
    # Antapusnė in Dubingių sen.'s file: the register has one in Giedraičių sen. and one in
    # Luokesos sen.
    assert warnings == [
        f"not a settlement or a street: {kind}: Dubingių sen.: Antapusnė"
        for kind in ("household", "packaging", "glass")
    ]


def test_a_village_and_a_main_settlement(built):
    _, data, _ = built
    # Adomiškėlis, Alantos sen.: the villages' row.
    (row,) = rows(data, "Adomiškėlis")
    assert row["name"].startswith("Alantos sen.: Alanta ir seniūnijos kaimai:")
    assert (len(row["dates"]), row["dates"][0], row["dates"][-1]) == (
        12,
        "2026-01-13",
        "2026-12-08",
    )
    # Alanta, named first in the villages' row too, has only the main settlements' row.
    (row,) = rows(data, "Alanta", kind="mstl.")
    assert row["name"] == "Alantos sen.: Pagrindinės gyvenvietės: Alanta"
    assert (len(row["dates"]), row["dates"][0], row["dates"][-1]) == (
        18,
        "2026-01-13",
        "2026-12-08",
    )
    # Its packaging is the villages' row's.
    (row,) = rows(data, "Alanta", "packaging", kind="mstl.")
    assert row["name"].startswith("Alantos sen.: Alanta ir seniūnijos kaimai:")
    # A village no file names: "ir kiti...", its eldership's villages.
    (row,) = rows(data, "Adomiškis")
    assert row["name"].startswith("Alantos sen.: Alanta ir seniūnijos kaimai:")


def test_places_of_other_elderships_and_the_part_of_giedraiciai(built):
    _, data, _ = built
    # Cezariškiai, a main settlement of Mindūnų sen.'s file, is of Čiulėnų sen. in the register.
    (row,) = rows(data, "Cezariškiai")
    assert place(data, "Cezariškiai")["district"] == "Čiulėnų"
    assert row["name"] == "Mindūnų sen.: Pagrindinės gyvenvietės: Mindūnai, Cezariškiai, Juodiškės"
    # Žalvariai (Giedraičių sen.) is a main settlement of Luokesos sen.'s file; "Jaurai" in its
    # list is Jaurai of Giedraičių sen., not of Alantos sen.
    (row,) = rows(data, "Žalvariai")
    assert row["name"].startswith("Luokesos sen. ir dalies Giedraičių sen.: Pagrindinės")
    (row,) = rows(data, "Jaurai", district="Giedraičių")
    assert row["name"].startswith("Luokesos sen. ir dalies Giedraičių sen.: Luokesa")
    (row,) = rows(data, "Jaurai", district="Alantos")
    assert row["name"].startswith("Alantos sen.:")
    # A village of Giedraičių sen. neither file names: either.
    found = rows(data, "Laumėnai")
    assert sorted(r["name"].split(":")[0] for r in found) == [
        "Giedraičių sen.",
        "Luokesos sen. ir dalies Giedraičių sen.",
    ]


def test_the_town_and_its_villages(built):
    _, data, _ = built
    town = place(data, "Molėtai", "m.")
    assert town["district"] == "Molėtų miesto"
    streets = {label: key for key, label in town["streets"]}
    by_street = town["schedule"]["household"]["streets"]
    by_id = {a["id"]: a for a in data["areas"]}

    def routes(street):
        """The first street of each of the routes of a street."""
        return sorted(by_id[i]["name"].split(",")[0] for i in by_street[streets[street]])

    assert routes("Kalno g.") == ["Molėtų m.: Alberto Jauniškio g."]
    # "Vilniaus g. (iki 79 nr.)" and "(nuo 105 nr.)", no route for its houses between: the
    # town's routes to choose from, as for Raseinių Bažnyčios g.
    assert routes("Vilniaus g.") == [
        "Molėtų m.: Alberto Jauniškio g.",
        "Molėtų m.: Algirdo g.",
        "Molėtų m.: Aplinkkelio g.",
    ]
    # A street no route names is left to the app.
    assert streets["Liepų g."] not in by_street
    (green,) = rows(data, "Molėtai", "green", kind="m.")
    assert green["name"] == "Molėtų miestas"
    # "Ažubalių k." in the town's file: Ažubaliai of Luokesos sen., not of Alantos sen.
    (row,) = rows(data, "Ažubaliai", district="Luokesos")
    assert row["name"].startswith("Molėtų m.: Alberto Jauniškio g.")
    (row,) = rows(data, "Ažubaliai", district="Alantos")
    assert row["name"].startswith("Alantos sen.:")


# --- next year's files -------------------------------------------------------------


def test_next_years_dates_in_december(december):
    files, data, warnings = december
    assert len(files) == 24
    stats = data["matching"]
    assert (stats["household.single"], stats["household.ambiguous"]) == (793, 97)
    # A village of Balninkų sen. and one of Luokesos sen.'s file (of Giedraičių sen.): this
    # year's route with next year's dates.
    (row,) = rows(data, "Aklušė")
    assert row["name"].startswith("Balninkų sen.: Balninkai, Dapkūniškiai, Girsteitiškis ir")
    assert row["dates"][0] < "2026-12-23" and "2027-01-05" in row["dates"]
    (row,) = rows(data, "Jaurai", district="Giedraičių")
    assert "2027-01-07" in row["dates"]
    # Every route continues but Alantos sen.'s mixed waste, which keeps this year's dates.
    for name in ("Alanta", "Adomiškėlis"):
        (row,) = rows(data, name, district="Alantos")
        assert row["dates"] == ["2026-12-08"] and "note" not in row
        (row,) = rows(data, name, "packaging", district="Alantos")
        assert "2027-01-26" in row["dates"]
    new = [w for w in warnings if not w.startswith("not a settlement or a street:")]
    assert [w.split(": ")[0] for w in new] == ["2027_ALANTOS_SEN_grafikas.pdf"] * 2 + [
        "household"
    ] * 2
    assert all(w.endswith("(pickups without dates); left out until 2027") for w in new[2:])


def test_a_pickup_over_two_days_from_january(january):
    files, data, _ = january
    assert len(files) == 12
    stats = data["matching"]
    assert (stats["household.single"], stats["household.ambiguous"]) == (793, 97)
    assert stats.get("household.none", 0) == 0
    (row,) = rows(data, "Alanta", kind="mstl.")
    assert row["name"] == "Alantos sen.: Pagrindinės gyvenvietės: Alanta"
    assert row["dates"] == [] and "balandžio 12-13 / 27" in row["note"]
    (row,) = rows(data, "Adomiškis")  # no file names it: "ir kiti..."
    assert row["name"].startswith("Alantos sen.: Adomiškėlis,") and row["note"]
    (row,) = rows(data, "Aklušė")
    assert row["dates"][0] == "2027-01-05" and "note" not in row


def test_rows_without_dates_arent_joined():
    def read(year, *areas):
        file = moletai.ScheduleFile("household", "u", f"{year}.pdf", group="Alantos", year=year)
        return file, ParseResult(list(areas))

    def row(kind, *dates, note=None):
        name = "Alantos sen.: Alanta ir seniūnijos kaimai: Adomiškėlis ir kiti..."
        return Area(kind, name, moletai.LABEL, note=note, dates=set(dates), provider="moletai")

    registry = aratc.town_elderships(Registry.load(FIXTURES / REGISTRY))
    # This year's as text, next year's with dates: this year's stays alone until 1 January.
    text = row("household", note="2026 m. gruodžio 7-8")
    later = row("household", date(2027, 1, 12))
    parsed = [
        read(2026, text, row("glass", date(2026, 10, 23))),
        read(2027, later, row("glass", date(2027, 1, 26))),
    ]
    warnings = moletai.combine(parsed, registry, DECEMBER_23)
    glass, household = parsed[0][1].areas
    assert household is text and glass.dates == {date(2026, 10, 23), date(2027, 1, 26)}
    assert parsed[1][1].areas == [] and len(warnings) == 1
    assert warnings[0].startswith("household: the 2027 route 'Alantos sen.:")
    # From 1 January next year's is in force, this year's file is still read.
    parsed = [read(2026, text), read(2027, later)]
    assert moletai.combine(parsed, registry, date(2027, 1, 2)) == []
    assert parsed[0][1].areas == [] and parsed[1][1].areas == [later]
    # Mixed waste in next year's file only: it is shown now, as rows with dates are.
    text = row("household", note="2027 m. sausio 11-12")
    parsed = [read(2026, row("glass", date(2026, 10, 23))), read(2027, text)]
    assert moletai.combine(parsed, registry, DECEMBER_23) == []
    assert parsed[1][1].areas == [text]


def test_a_kept_row_with_next_years_dates_only_is_still_this_years():
    """This year's file can't be read in December: its glass row of yesterday's data, last
    collected in October, has next year's dates only. Next year's file has the same places."""
    area = partial(Area, "glass", district=moletai.LABEL, provider="moletai")
    kept = area("Alantos sen.: Alanta ir seniūnijos kaimai: Adomiškėlis ir kiti...")
    kept.dates = {date(2027, 1, 26)}
    later = area("Alantos sen.: Alanta ir kitos gyvenvietės: Adomiškėlis ir kiti...")
    later.dates = {date(2027, 1, 26), date(2027, 4, 20)}
    parsed = [
        (
            moletai.ScheduleFile("household", "u", f"{year}.pdf", group="Alantos", year=year),
            ParseResult([a]),
        )
        for year, a in ((2026, kept), (2027, later))
    ]
    registry = aratc.town_elderships(Registry.load(FIXTURES / REGISTRY))
    assert moletai.combine(parsed, registry, date(2026, 12, 28)) == []
    assert parsed[0][1].areas == [kept] and parsed[1][1].areas == []
    assert kept.dates == {date(2027, 1, 26), date(2027, 4, 20)}


# --- a file that can't be read, and the folder -----------------------------------


def test_a_file_that_cant_be_read_keeps_yesterdays_rows(built):
    files, data, _ = built
    published = merge_parts(
        [(moletai.PROVIDER, {**data, "warnings": 0, "generatedAt": "2026-11-20"})],
        moletai.PAGE_URL,
    )
    town = next(f for f, _ in files if f.group == moletai.TOWN)
    result = moletai.parse_or_keep(town, b"", lambda: published)
    assert (
        sorted(a.kind for a in result.areas)
        == ["glass"] * 3 + ["green"] + ["household"] * 3 + ["packaging"] * 3
    )
    assert "yesterday's 10 rows of Molėtų miesto sen. are kept" in result.warnings[0]
    luokesa = next(f for f, _ in files if f.group == "Luokesos")
    assert len(moletai.parse_or_keep(luokesa, b"", lambda: published).areas) == 4
    with pytest.raises(ValueError, match="not downloaded"):
        moletai.parse_or_keep(town, b"", None)


def test_the_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(moletai.http, "get", serve)
    out = tmp_path / "moletu-r"
    assert moletai.main(["--strict", "--out", str(out)]) == 0
    data = json.loads((out / "schedule.json").read_text(encoding="utf-8"))
    assert [p["id"] for p in data["providers"]] == ["moletai"]
    assert place(data, "Molėtai", "m.")["district"] == "Molėtų miesto"
    assert regions.region(tmp_path, out) == {
        "path": "moletu-r/",
        "kind": "settlements",
        "files": ["schedule.json", "addresses.json"],
        "providers": ["moletai"],
    }
    assert status.main(["--site", str(tmp_path)]) == 0
    text = (tmp_path / "metrics.txt").read_text(encoding="utf-8")
    assert 'siuksliaveze_data_places{source="moletai"} 891' in text


def test_some_houses_of_a_street_keep_their_numbers():
    # "Vilniaus g. (iki 79 nr.)": what tratc.gained_places compares.
    registry = aratc.town_elderships(Registry.load(FIXTURES / REGISTRY))
    reader = moletai.Routes(Index(registry), moletai.PROVIDER, defaultdict(dict))
    text = "Molėtų m.: Alberto Jauniškio g., Vilniaus g. (iki 79 nr.), Žalioji g."
    area = Area("household", text, district=moletai.LABEL, provider="moletai")
    _, houses = tratc._readings(reader, area)
    assert [v for town in houses.values() for v in town.values()] == [{"..79"}]
    assert not reader.unknown
