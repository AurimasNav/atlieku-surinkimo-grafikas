"""Kaišiadorių r.: the schedules of SĮ „Kaišiadorių paslaugos“, the JSON its page's plugin asks
for, and the places."""

import json
from datetime import date, timedelta

import pytest
from test_parsers import FIXTURES, fixture

from schedule_pipeline import build, kaisiadorys, regions, status
from schedule_pipeline.build import build_dataset
from schedule_pipeline.registry import Registry

TODAY = date(2026, 11, 27)
PAGE = fixture("kaisiadorys/page.html")
DATA = fixture("kaisiadorys/data-2026.json")
PDF = fixture("kaisiadorys/MVZ-2026-m.-2027-m.-grafikas-2.pdf")
REGISTRY = "kaisiadorys/registry-kaisiadoriu-r-2026-11-21.json"
AJAX = "https://www.kaisiadoriupaslaugos.lt/wp-admin/admin-ajax.php"
FOOD_URL = "https://www.kaisiadoriupaslaugos.lt/wp-content/uploads/2026/11/MVZ-2026-m.-2027-m.-grafikas-2.pdf"


def empty(year):
    """The site's answer for a year without schedules (2027 on 27 November 2026)."""
    data = {"year": year, "wasteTypes": [], "locations": [], "schedules": []}
    return json.dumps({"success": True, "data": data}).encode()


def get(url):
    assert url in (kaisiadorys.PAGE_URL, FOOD_URL)
    return PAGE if url == kaisiadorys.PAGE_URL else PDF


def post(url, form):
    assert url == AJAX
    assert (form["action"], form["nonce"]) == ("tobalt_waste_get_data", "a83410b836")
    return DATA if form["year"] == "2026" else empty(int(form["year"]))


@pytest.fixture(scope="module")
def built():
    waits = []
    files, warnings = kaisiadorys.download(TODAY, 31, get, post, waits.append)
    registry = Registry.load(FIXTURES / REGISTRY)
    data, more = build_dataset(files, registry, TODAY, 31, kaisiadorys.SOURCE)
    return files, waits, data, warnings + more


class _Today(date):
    """date.today() of the folder tests: the fixtures' day, not the calendar's."""

    @classmethod
    def today(cls):
        return TODAY


def place(data, name, kind=None, district=None):
    return next(
        loc
        for loc in data["locations"]
        if loc["name"] == name
        and kind in (None, loc["type"])
        and district in (None, loc["district"])
    )


def rows(data, location, waste="household"):
    schedule = location["schedule"][waste]
    ids = [schedule["area"]] if "area" in schedule else schedule["candidates"]
    return rows_of(data, ids)


def rows_of(data, ids):
    by_id = {a["id"]: a for a in data["areas"]}
    return [by_id[i]["name"] for i in ids]


# --- the site ----------------------------------------------------------------------


def test_the_pages_settings():
    tag = kaisiadorys.read_tag(PAGE.decode("utf-8"))
    assert (tag.ajax_url, tag.nonce) == (AJAX, "a83410b836")
    with pytest.raises(ValueError, match="no tobaltWaste settings"):
        kaisiadorys.read_tag("<html></html>")


def test_this_year_and_the_next_are_read(built):
    files, waits, _, _ = built
    # 2027 has no schedules yet: left out. A file per kind of each year, then the food waste PDF;
    # one request every 10 seconds (robots.txt).
    assert [(f.year, f.kind, f.first) for f, _ in files[:-1]] == [
        (2026, "household", True),
        (2026, "packaging", False),
        (2026, "glass", False),
        (2026, "green", False),
    ]
    food, content = files[-1]
    assert isinstance(food, kaisiadorys.FoodFile) and content == PDF
    assert (food.kind, food.url, food.file_name, food.error) == (
        "food",
        FOOD_URL,
        "MVZ-2026-m.-2027-m.-grafikas-2.pdf",
        None,
    )
    assert waits == [10, 10, 10]
    assert kaisiadorys.years(TODAY, 31) == [2026, 2027]
    # In January, last year too, while its dates are kept.
    assert kaisiadorys.years(date(2027, 1, 20), 31) == [2026, 2027, 2028]
    with pytest.raises(build.ValidationError, match="no schedules for 2026, 2027"):
        kaisiadorys.download(TODAY, 31, get, lambda url, form: empty(int(form["year"])), print)


def test_answers_that_are_not_the_years_data_fail():
    year = kaisiadorys.Year(2026, kaisiadorys.PAGE_URL)
    with pytest.raises(ValueError, match="not a successful answer"):
        kaisiadorys.parse_file(year, b'{"success": false, "data": "Invalid nonce"}')
    # WordPress's answer to a nonce it refuses, or an action it doesn't know.
    for answer in (b"-1", b"0"):
        with pytest.raises(ValueError, match="not a successful answer"):
            kaisiadorys.parse_file(year, answer)
    with pytest.raises(ValueError, match="the answer is of 2027"):
        kaisiadorys.parse_file(year, empty(2027))


def parse_year(content, year=2026):
    """Every kind's file of the year, as download lists them."""
    data = json.loads(content)["data"]
    kinds = kaisiadorys._kinds(data)
    return [
        kaisiadorys.parse_file(kaisiadorys.Year(year, kaisiadorys.PAGE_URL, kind, i == 0), content)
        for i, kind in enumerate(kinds)
    ]


def test_the_rows():
    results = parse_year(DATA)
    kinds = {}
    for result in results:
        for area in result.areas:
            kinds[area.kind] = kinds.get(area.kind, 0) + 1
    # 392 locations with a schedule, 5 of them cemeteries and the shared containers.
    assert kinds == {"household": 387, "packaging": 385, "glass": 385, "green": 195}
    # Each file has only its kind's rows; the year's warnings come with its first file.
    assert all(len({a.kind for a in r.areas}) == 1 for r in results)
    assert [r.warnings for r in results[1:]] == [[], [], []]
    result = results[0]
    assert result.warnings == [
        f"not a row of homes; left out: {name}"
        for name in (
            "Nemaitonių kapinės (Nemaitonių sen.)",
            "Palomenės kapinės (Palomenės sen.)",
            "Paparčių kapinės (Paparčių sen.)",
            "Pusiau požeminiai mišrių atliekų konteineriai",
            "Žaslių kapinės (Žaslių sen.)",
        )
    ]
    navasodai = [a for r in results for a in r.areas if a.name == "Navasodų k."]
    assert {a.kind for a in navasodai} == {"household", "packaging", "glass", "green"}
    household = next(a for a in navasodai if a.kind == "household")
    assert household.district == "Kaišiadorių apylinkės"
    assert household.provider == "kaisiadorys"
    assert max(household.dates) == date(2026, 12, 24)
    # A waste type of another name is left out, with a warning.
    data = json.loads(DATA)
    data["data"]["wasteTypes"].append({"id": 9, "name": "Didžiosios atliekos"})
    data["data"]["schedules"]["1125"]["9"] = {"12": [1]}
    result = kaisiadorys.parse_file(
        kaisiadorys.Year(2026, kaisiadorys.PAGE_URL), json.dumps(data).encode()
    )
    assert result.warnings[0] == "waste type „Didžiosios atliekos“ isn't read"


def test_next_years_cemeteries_arent_new_warnings():
    """Next year's answer gets its cemeteries one by one: each is known from this year's, and
    only one no answer had is new."""
    (this_year, *_) = parse_year(DATA)
    known = {status.normalise(w) for w in this_year.warnings}
    answer = json.loads(DATA_2027)
    (next_year,) = parse_year(json.dumps(answer).encode(), 2027)
    cemeteries = [w for w in next_year.warnings if "kapinės" in w]
    assert len(cemeteries) == 2 and status.new_warnings(cemeteries, known) == []
    location = next(loc for loc in answer["data"]["locations"] if "Paparčių kapinės" in loc["name"])
    location["name"] = "Žiežmarių kapinės"
    answer["data"]["schedules"][str(location["id"])] = {"4": {"1": [27]}}
    (next_year,) = parse_year(json.dumps(answer).encode(), 2027)
    assert status.new_warnings([w for w in next_year.warnings if "kapinės" in w], known) == [
        "not a row of homes; left out: Žiežmarių kapinės (Paparčių sen.)"
    ]


# --- days that don't exist -----------------------------------------------------------

# The 2027 answer of 18 December 2026: packaging only, 241 rows of homes with 12 days each (and
# 2 cemeteries); Vladipolio k. (Kruonio sen., id 1141) has day 119 in January.
DATA_2027 = fixture("kaisiadorys/data-2027.json")
VLADIPOLIS = "1141"
TYPO = "Vladipolio k. (Kruonio sen.): packaging: day 119 of January 2027 doesn't exist; left out"


def packaging_2027(change=None):
    """The rows of the 2027 answer, `change`d first (its data, in place)."""
    data = json.loads(DATA_2027)
    if change:
        change(data["data"])
    content = json.dumps(data).encode()
    return kaisiadorys.parse_file(
        kaisiadorys.Year(2027, kaisiadorys.PAGE_URL, "packaging"), content
    )


def impossible(result):
    return [w for w in result.warnings if "doesn't exist" in w]


def test_a_day_that_doesnt_exist_is_left_out_with_a_warning():
    """Never guessed (119 isn't 19): the date is left out, the row's other dates and every
    other row are read."""
    result = packaging_2027()
    assert result.warnings == [
        TYPO,
        "not a row of homes; left out: Nemaitonių kapinės (Nemaitonių sen.)",
        "not a row of homes; left out: Palomenės kapinės (Palomenės sen.)",
    ]
    assert len(result.areas) == 241
    (vladipolis,) = [a for a in result.areas if a.name == "Vladipolio k."]
    assert sorted(vladipolis.dates) == [
        date(2027, month, day)
        for month, day in [
            (2, 16),
            (3, 16),
            (4, 20),
            (5, 18),
            (6, 15),
            (7, 20),
            (8, 17),
            (9, 21),
            (10, 19),
            (11, 16),
            (12, 21),
        ]
    ]
    assert (vladipolis.kind, vladipolis.district) == ("packaging", "Kruonio")
    assert all(len(a.dates) == 12 for a in result.areas if a is not vladipolis)
    assert sum(len(a.dates) for a in result.areas) == 2891


def test_days_that_arent_whole_numbers_of_a_month_are_left_out():
    """30 February, a month that isn't one, a fraction, true or text: left out with a warning
    each, as given. A whole number written as text or with .0 is that day, as before."""
    data = json.loads(DATA)
    navasodai = data["data"]["schedules"]["1125"]["1"]
    navasodai["1"] = [8.0, "22"]
    navasodai["2"] = [5, 30]
    navasodai["3"] = [5.5, True, "19a", None, [19]]
    navasodai["13"] = [1]
    result = kaisiadorys.parse_file(
        kaisiadorys.Year(2026, kaisiadorys.PAGE_URL), json.dumps(data).encode()
    )
    where = "Navasodų k. (Kaišiadorių apylinkės sen.): household"
    assert impossible(result) == [
        f"{where}: day 30 of February 2026 doesn't exist; left out",
        f"{where}: day 5.5 of March 2026 doesn't exist; left out",
        f"{where}: day true of March 2026 doesn't exist; left out",
        f'{where}: day "19a" of March 2026 doesn\'t exist; left out',
        f"{where}: day null of March 2026 doesn't exist; left out",
        f"{where}: day [19] of March 2026 doesn't exist; left out",
        f'{where}: day 1 of month "13" of 2026 doesn\'t exist; left out',
    ]
    (household,) = [a for a in result.areas if a.name == "Navasodų k."]
    assert sorted(d for d in household.dates if d.month < 4) == [
        date(2026, 1, 8),
        date(2026, 1, 22),
        date(2026, 2, 5),
    ]
    assert len(household.dates) == 23


def test_days_that_dont_exist_and_arent_typos_fail():
    """Up to 1 in 100 of a kind's days of the year are typos (28 of the 2,892): one more is
    another format, and the build fails, as does a row none of whose days exist."""

    def typos(count):
        def change(data):
            names = {str(loc["id"]): loc["name"] for loc in data["locations"]}
            homes = [s for s in data["schedules"] if "kapin" not in names[s]]
            for location in [s for s in homes if s != VLADIPOLIS][:count]:
                data["schedules"][location]["4"]["1"] = [32]

        return change

    result = packaging_2027(typos(27))
    assert len(impossible(result)) == 28 and TYPO in result.warnings
    assert len(result.areas) == 241
    with pytest.raises(ValueError, match=r"packaging: 29 of 2892 days don't exist \(more than 1"):
        packaging_2027(typos(28))

    # Months counted from 0: every January and every 31st of a 30-day month don't exist.
    def from_0(data):
        for by in data["schedules"].values():
            by["4"] = {str(int(m) - 1): days for m, days in by["4"].items()}

    with pytest.raises(ValueError, match="days don't exist"):
        packaging_2027(from_0)

    # A row none of whose days exist: leaving it out would take its place's packaging away.
    def a_whole_row(data):
        data["schedules"]["1143"]["4"] = {month: [32] for month in data["schedules"]["1143"]["4"]}

    with pytest.raises(ValueError, match=r"Adomėlių k\. .*: packaging: none of the days of 2027"):
        packaging_2027(a_whole_row)

    # However few the days (next year's first rows), one is a typo: read, with its warning.
    def five_rows(data):
        keep = [VLADIPOLIS, "1143", "1463", "1145", "1147"]
        data["schedules"] = {s: data["schedules"][s] for s in keep}

    result = packaging_2027(five_rows)
    assert (impossible(result), len(result.areas)) == ([TYPO], 5)

    # The share is of the file's own kind: 13 of the 2026 answer's 1,262 glass days fail, though
    # the year has some 15,000 days of every kind.
    data = json.loads(DATA)["data"]
    names = {str(loc["id"]): loc["name"] for loc in data["locations"]}
    rows = [
        by["3"]
        for location, by in data["schedules"].items()
        if len(by.get("3", {})) > 1 and not kaisiadorys._NOT_HOMES.search(names[location])
    ]
    for months in rows[:13]:
        months[next(iter(months))] = [32]
    glass = kaisiadorys.Year(2026, kaisiadorys.PAGE_URL, "glass", first=False)
    with pytest.raises(ValueError, match=r"glass: 13 of 1262 days don't exist"):
        kaisiadorys.parse_file(glass, json.dumps({"success": True, "data": data}).encode())

    # A month's days that aren't a list: another format ("119" isn't the days 1, 1 and 9).
    def text(data):
        data["schedules"][VLADIPOLIS]["4"]["1"] = "119"

    with pytest.raises(
        ValueError, match=r'Vladipolio k\. .*: the days of 2027-1 aren\'t a list: "119"'
    ):
        packaging_2027(text)


def test_a_day_that_doesnt_exist_doesnt_stop_the_build():
    """The whole build of 27 November with the 2027 answer: Vladipolio k.'s packaging has this
    year's dates and next year's but January's, with the warning; the next is in February."""

    def answers(url, form):
        return {"2026": DATA, "2027": DATA_2027}.get(form["year"]) or empty(int(form["year"]))

    registry = Registry.load(FIXTURES / REGISTRY)
    for today in (TODAY, date(2027, 1, 5)):
        # In January with 2027's mixed waste PDFs on the page (december).
        site = get if today == TODAY else december
        files, _ = kaisiadorys.download(today, 31, site, answers, lambda seconds: None)
        data, warnings = build_dataset(files, registry, today, 31, kaisiadorys.SOURCE)
        assert warnings.count(TYPO) == 1
        by_id = {a["id"]: a for a in data["areas"]}
        vladipolis = place(data, "Vladipolis")
        dates = by_id[vladipolis["schedule"]["packaging"]["area"]]["dates"]
        assert [d for d in dates if d >= "2027"][:2] == ["2027-02-16", "2027-03-16"]


# --- the food waste PDF ------------------------------------------------------------

FOOD_ROWS = [
    # name, eldership, weekday, the first date: then every 4 weeks.
    ("Kaišiadorių m.", "Kaišiadorių miesto", "Ketvirtadienis", "2026-12-17"),
    ("SB Girelė", "Kaišiadorių miesto", "Ketvirtadienis", "2026-12-17"),
    ("SB „Baltasis berželis“", "Kaišiadorių miesto", "Trečiadienis", "2026-12-16"),
    ("SB „Sodžius“", "Kaišiadorių miesto", "Trečiadienis", "2026-12-16"),
    ("Gudienos k.", "Kaišiadorių apylinkės", "Trečiadienis", "2026-12-16"),
    ("Pravieniškių k.", "Pravieniškių", "Penktadienis", "2026-12-18"),
    ("Rumšiškių mstl.", "Rumšiškių", "Pirmadienis", "2026-12-21"),
    ("Avilių k.", "Žiežmarių apylinkės", "Ketvirtadienis", "2026-12-24"),
    ("Stasiūnų k.", "Žiežmarių apylinkės", "Penktadienis", "2026-12-18"),
    ("Žiežmarių m.", "Žiežmarių", "Ketvirtadienis", "2026-12-24"),
]


def test_the_food_waste_pdf_is_found_by_its_links_text():
    # Not the shared containers' food waste schedule, nor their washing's.
    assert kaisiadorys.food_links(PAGE.decode("utf-8")) == [FOOD_URL]
    renamed = PAGE.decode("utf-8").replace("MVZ-2026-m.-2027-m.-grafikas-2.pdf", "MVZ-3.pdf")
    assert kaisiadorys.food_links(renamed) == [
        FOOD_URL.replace(FOOD_URL.split("/")[-1], "MVZ-3.pdf")
    ]
    assert kaisiadorys.food_links('<a href="/a.pdf">Maisto atliekų konteinerių plovimas</a>') == []


def test_the_food_waste_rows():
    result = kaisiadorys.parse_food(kaisiadorys.FoodFile(FOOD_URL), PDF)
    assert result.warnings == []
    rows = [(a.name, a.district, a.weekday, min(a.dates).isoformat()) for a in result.areas]
    assert rows == FOOD_ROWS
    assert {(a.kind, a.provider) for a in result.areas} == {("food", "kaisiadorys")}
    # December 2026, then the months under "2027 m.": January and February.
    for area in result.areas:
        first = min(area.dates)
        assert sorted(area.dates) == [first, first + timedelta(28), first + timedelta(56)]
        assert [(d.year, d.month) for d in sorted(area.dates)] == [(2026, 12), (2027, 1), (2027, 2)]


def test_annual_food_schedule_overlaps_the_winter_pdf():
    # The year comes from the title, even when the file is renamed.
    annual = kaisiadorys.parse_food(
        kaisiadorys.FoodFile("renamed.pdf"), fixture("kaisiadorys/MVZ-IV-2027-m.-grafikas.pdf")
    )
    assert annual.warnings == []
    assert [(a.name, a.district) for a in annual.areas] == [row[:2] for row in FOOD_ROWS]
    assert all(len(a.dates) == 20 and {d.year for d in a.dates} == {2027} for a in annual.areas)
    first = annual.areas[0]
    assert min(first.dates) == date(2027, 1, 14)
    assert max(first.dates) == date(2027, 12, 16)
    assert {d.day for d in first.dates if d.month == 7} == {1, 15, 29}

    winter = kaisiadorys.parse_food(kaisiadorys.FoodFile(FOOD_URL), PDF)
    merged = build.merge_areas(winter.areas + annual.areas)
    assert len(merged) == len(FOOD_ROWS)
    assert all(len(a.dates) == 21 and min(a.dates).year == 2026 for a in merged)


def test_annual_food_schedule_requires_an_unambiguous_year_and_all_months():
    title = "Maisto atliekų iš individualių konteinerių surinkimo grafikas"
    with pytest.raises(ValueError, match="no annual"):
        kaisiadorys._annual_months([], f"{title} 2026/2027 m.", "2027.pdf")
    with pytest.raises(ValueError, match="January through December"):
        kaisiadorys._annual_months(["", "", "Sausis", "Kovas"], f"{title} 2027 m.", "food.pdf")


def test_the_pdfs_elderships_and_places():
    assert [
        kaisiadorys.food_eldership(text)
        for text in (
            "Kaišiadorių m. sen.",
            "Kaišiadorių apyl.sen.",
            "Pravieniškių sen.",
            "Žiežmarių apyl. sen.",
            "Žiežmarių m. sen.",
            "Kruonio seniūnija",
        )
    ] == [
        "Kaišiadorių miesto",
        "Kaišiadorių apylinkės",
        "Pravieniškių",
        "Žiežmarių apylinkės",
        "Žiežmarių",
        "Kruonio",
    ]
    with pytest.raises(ValueError, match="an eldership the register doesn't have"):
        kaisiadorys.food_eldership("Kauno m. sen.")
    assert kaisiadorys.food_places("Kaišiadorių m., SB Girelė.") == ["Kaišiadorių m.", "SB Girelė"]
    assert kaisiadorys.food_places("Užtakų k. (Nedėjos g., Pievų g.).") == [
        "Užtakų k. (Nedėjos g., Pievų g.)"
    ]


def test_a_food_waste_pdf_that_isnt_one_fails():
    food = kaisiadorys.FoodFile(FOOD_URL)
    with pytest.raises(ValueError, match="not a PDF"):
        kaisiadorys.parse_food(food, b"<html>Not found</html>")
    # Another provider's PDF: no table of elderships and places.
    with pytest.raises(ValueError, match="no table of elderships and places"):
        kaisiadorys.parse_food(food, fixture("glass-2026-q4.pdf"))


# --- the places --------------------------------------------------------------------


def test_counts(built):
    _, _, data, warnings = built
    stats = data["matching"]
    assert stats["locations"] == 391
    assert (stats["household.single"], stats["household.ambiguous"]) == (275, 1)
    assert (stats["household.byStreet"], stats["household.none"]) == (1, 114)
    # 30 rows of the data, and the food waste rows of the 3 garden communities.
    assert stats["unmatchedRows"] == 33
    kinds = {}
    for area in data["areas"]:
        kinds[area["kind"]] = kinds.get(area["kind"], 0) + 1
    # Eight rows less of the data's kinds: "Kudirkos g." is V. Kudirkos g.'s, and seven villages
    # are written in two ways (none of the seven has green waste).
    assert kinds == {"household": 372, "packaging": 370, "glass": 370, "green": 187, "food": 10}
    assert data["coverage"]["household"] == {"from": "2026-10-27", "to": "2026-12-31"}
    assert data["coverage"]["green"] == {"from": "2026-12-16", "to": "2026-12-24"}
    unlinked = sorted({w.split(": ", 2)[2] for w in warnings if w.startswith("not linked")})
    assert unlinked == [
        "Benkūnų k.",
        "Dumsių k.",
        "Mičiūnų k.",
        "Paramotės Krušonys",
        "Prozariškių k.",
        'S/B „BALTASIS BERŽELIS"',
        'S/B „GIRELĖ"',
        'S/B „SODŽIUS"',
        "SB Girelė",
        "SB „Baltasis berželis“",
        "SB „Marios“",
        "SB „Sodžius“",
        "SB „Šilas“.",
    ]
    # Typos the spellings settle: Vladikiškių g. of Kaišiadorys has its own packaging rows.
    town = place(data, "Kaišiadorys", "m.")
    street = next(key for key, name in town["streets"] if name == "Vladikiškių g.")
    assert rows_of(data, town["schedule"]["packaging"]["streets"][street]) == ["Vladiškių g."]


def test_villages_towns_and_typos(built):
    _, _, data, _ = built
    navasodai = place(data, "Navasodai")
    assert (navasodai["district"], navasodai["provider"]) == (
        "Kaišiadorių apylinkės",
        "kaisiadorys",
    )
    for kind in ("household", "packaging", "glass", "green"):
        assert rows(data, navasodai, kind) == ["Navasodų k."]
    assert rows(data, place(data, "Žiežmariai", "m.")) == ["Žiežmarių miestas"]
    assert rows(data, place(data, "Rumšiškės", "mstl.")) == ["Rumšiškių miestelis"]
    # Typos and the nominative: one village of the eldership that close. "Vaidžionys" and
    # "Vadžionių k." have the same dates: one row, with the register's name.
    assert rows(data, place(data, "Vaidžionys")) == ["Vaidžionys"]
    assert rows(data, place(data, "Anuprava"), "packaging") == ["Anupravos k"]
    assert rows(data, place(data, "Anglininkai")) == ["Anglininkų k."]
    # "Mankuviškių k.": both numbered villages; Mankuviškės I also has a row of its own.
    assert rows(data, place(data, "Mankuviškės II")) == ["Mankuviškių k."]
    assert sorted(rows(data, place(data, "Mankuviškės I"))) == [
        "Mankuviškių I k.",
        "Mankuviškių k.",
    ]
    # Užtakai: Nedėjos g. has a row of its own.
    uztakai = place(data, "Užtakai")["schedule"]["household"]
    assert len(uztakai["streets"]) == 1 and len(uztakai["candidates"]) == 2


def test_the_streets_of_kaisiadorys(built):
    _, _, data, _ = built
    town = place(data, "Kaišiadorys", "m.")
    assert town["district"] == "Kaišiadorių miesto"
    # Every street's mixed and green waste have the town's dates: no street to ask for.
    for kind in ("household", "green"):
        assert town["schedule"][kind] == {"area": town["schedule"][kind]["area"]}
        assert rows(data, town, kind) == ["Kaišiadorių miestas"]
    # Packaging: 19 streets have other dates; glass: 74 (V. Kudirkos g. has the town's).
    assert len(town["schedule"]["packaging"]["streets"]) == 19
    assert len(town["schedule"]["glass"]["streets"]) == 74
    names = dict(town["streets"])
    by_id = {a["id"]: a for a in data["areas"]}
    zvejy = next(k for k, v in names.items() if v == "Žvejų g.")
    assert [by_id[i]["name"] for i in town["schedule"]["packaging"]["streets"][zvejy]] == [
        "Žvejų g."
    ]


def test_a_street_written_without_its_initial_is_the_street(built):
    """The row "Kudirkos g." has the dates of one of the two "V. Kudirkos g." rows in every kind
    (glass: three of the other's six): one row with the dates of both, as streets listed twice
    under one name are, so the app doesn't ask which."""
    _, _, data, _ = built
    assert not [a for a in data["areas"] if a["name"] == "Kudirkos g."]
    town = place(data, "Kaišiadorys", "m.")
    street = next(key for key, name in town["streets"] if name == "V. Kudirkos g.")
    # Its glass is now the town's: no row of its own to tell apart.
    assert street not in town["schedule"]["glass"]["streets"]
    glass = next(a for a in data["areas"] if (a["kind"], a["name"]) == ("glass", "V. Kudirkos g."))
    assert glass["dates"] == ["2026-11-19", "2026-12-03"]
    # With dates of its own, it stays a row of its own: the app asks which.
    answer = json.loads(DATA)
    answer["data"]["schedules"]["1493"]["1"]["12"] = [10]
    registry = Registry.load(FIXTURES / REGISTRY)
    files = [
        (kaisiadorys.Year(2026, kaisiadorys.PAGE_URL, kind, kind == "household"), content)
        for kind in ("household", "packaging", "glass", "green")
        for content in [json.dumps(answer).encode()]
    ]
    data_, _ = build_dataset(files, registry, TODAY, 31, kaisiadorys.SOURCE)
    town = place(data_, "Kaišiadorys", "m.")
    assert sorted(rows_of(data_, town["schedule"]["household"]["streets"][street])) == [
        "Kudirkos g.",
        "V. Kudirkos g.",
    ]


# The locations of the data's two rows of a village of Kruonio and of one of Palomenės.
ANGLININKAI, ANGLINIKAI = "1145", "1439"
LOMENIU, LOMENIAI = "1184", "1419"


def built_with(change):
    """The data as on TODAY, its schedules `change`d first (in place)."""
    answer = json.loads(DATA)
    change(answer["data"]["schedules"])
    content = json.dumps(answer).encode()
    files = [
        (kaisiadorys.Year(2026, kaisiadorys.PAGE_URL, kind, kind == "household"), content)
        for kind in ("household", "packaging", "glass", "green")
    ]
    registry = Registry.load(FIXTURES / REGISTRY)
    return build_dataset(files, registry, TODAY, 31, kaisiadorys.SOURCE)


def test_a_village_written_in_two_ways_is_one_row(built):
    """Anglininkų k. has the days of one glass route, Anglinikų k. (a typo) those of it and of
    another, and both the same other days: one row with every day, and nothing to ask."""
    _, _, data, warnings = built
    schedules = json.loads(DATA)["data"]["schedules"]
    one, both = schedules[ANGLININKAI]["3"], schedules[ANGLINIKAI]["3"]
    assert one == {"4": [9], "7": [9], "10": [8]}
    assert both == {**one, "6": [4], "9": [3], "12": [3]}
    village = place(data, "Anglininkai")
    for kind in ("household", "packaging", "glass"):
        assert rows(data, village, kind) == ["Anglininkų k."]
    glass = next(a for a in data["areas"] if a["id"] == village["schedule"]["glass"]["area"])
    assert glass["dates"] == ["2026-12-03"]
    assert not [w for w in warnings if w.startswith("Anglininkai")]
    # A village named without its type takes the name with it.
    assert rows(data, place(data, "Lomeniai"), "glass") == ["Lomenių k."]


def test_a_village_whose_two_rows_differ_is_asked_about():
    """With a day of its own in each row, of any kind, they are two routes of the village: both
    stay, in every kind whose days differ."""

    def change(schedules):
        schedules[LOMENIU]["3"] = {"12": [10]}
        schedules[LOMENIAI]["3"] = {"12": [10, 17]}
        schedules[LOMENIU]["4"] = {"12": [2]}
        schedules[LOMENIAI]["4"] = {"12": [9]}

    data, warnings = built_with(change)
    village = place(data, "Lomeniai")
    for kind in ("packaging", "glass"):
        assert sorted(rows(data, village, kind)) == ["Lomeniai", "Lomenių k."]
        assert f"Lomeniai k. (Palomenės sen.) is named by 2 {kind} rows: Lomeniai; Lomenių k." in (
            warnings
        )
    # Their mixed waste has the same days: one of the rows, as ever.
    assert len(rows(data, village)) == 1


def test_a_row_of_more_or_less_than_the_village_stays_its_own():
    """A row of two numbered villages, or of a village without some of its streets, isn't another
    spelling of the village, even if its days are among the other row's."""
    (mankuviskes, first), (uztakai, but_a_street) = ("1169", "1269"), ("1005", "1560")

    def change(schedules):
        for more, less in ((mankuviskes, first), (uztakai, but_a_street)):
            schedules[more] = {"3": {"12": [10, 17]}}
            schedules[less] = {"3": {"12": [10]}}

    data, _ = built_with(change)
    assert rows(data, place(data, "Mankuviškės II"), "glass") == ["Mankuviškių k."]
    assert sorted(rows(data, place(data, "Mankuviškės I"), "glass")) == [
        "Mankuviškių I k.",
        "Mankuviškių k.",
    ]
    assert {a["name"] for a in data["areas"] if a["name"].startswith("Užtakų k.")} >= {
        "Užtakų k.",
        "Užtakų k. (išskyrus Nedėjos g.).",
    }


def test_a_place_named_by_two_rows_is_reported(built):
    _, _, _, warnings = built
    # Rows of other places too ("Mankuviškių k." is also Mankuviškės II) or of parts of a
    # village aren't two spellings of one.
    assert "Mankuviškės I k. (Kruonio sen.) is named by 2 glass rows: Mankuviškių I k.; " in (
        "\n".join(warnings)
    )
    assert "Užtakai k. (Rumšiškių sen.) is named by 2 glass rows: Užtakų k.; Užtakų k. (iš" in (
        "\n".join(warnings)
    )
    assert sum(1 for w in warnings if " is named by " in w) == 7


def test_the_food_waste_places(built):
    _, _, data, warnings = built
    by_id = {a["id"]: a for a in data["areas"]}
    food = {}
    for loc in data["locations"]:
        if "food" in loc.get("schedule", {}):
            (row,) = rows(data, loc, "food")
            food[(loc["name"], loc["type"], loc["district"])] = row
    assert food == {
        ("Kaišiadorys", "m.", "Kaišiadorių miesto"): "Kaišiadorių m.",
        ("Gudiena", "k.", "Kaišiadorių apylinkės"): "Gudienos k.",
        ("Pravieniškės", "k.", "Pravieniškių"): "Pravieniškių k.",
        ("Rumšiškės", "mstl.", "Rumšiškių"): "Rumšiškių mstl.",
        ("Žiežmariai", "m.", "Žiežmarių"): "Žiežmarių m.",
        ("Aviliai", "k.", "Žiežmarių apylinkės"): "Avilių k.",
        ("Stasiūnai", "k.", "Žiežmarių apylinkės"): "Stasiūnų k.",
    }
    # The whole town: every street of Kaišiadorys.
    town = place(data, "Kaišiadorys", "m.")
    assert set(town["schedule"]["food"]) == {"area"}
    assert by_id[town["schedule"]["food"]["area"]]["dates"] == [
        "2026-12-17",
        "2027-01-14",
        "2027-02-11",
    ]
    # The garden communities aren't the register's, as the data's own rows of them.
    assert [w for w in warnings if "food" in w] == [
        "not linked to any settlement: food: SB Girelė",
        "not linked to any settlement: food: SB „Baltasis berželis“",
        "not linked to any settlement: food: SB „Sodžius“",
    ]
    # The bin is food and green waste's: green waste is still the data's (the same December day).
    assert rows(data, town, "green") == ["Kaišiadorių miestas"]
    assert by_id[town["schedule"]["green"]["area"]]["dates"] == ["2026-12-17"]
    assert data["coverage"]["food"] == {"from": "2026-12-16", "to": "2027-02-18"}


# --- the folder --------------------------------------------------------------------


def test_the_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(kaisiadorys.raseiniai, "date", _Today)
    monkeypatch.setattr(kaisiadorys, "_get", get)
    monkeypatch.setattr(kaisiadorys, "_post", post)
    monkeypatch.setattr(kaisiadorys, "_wait", lambda seconds: None)
    out = tmp_path / "kaisiadoriu-r"
    assert kaisiadorys.main(["--out", str(out)]) == 0
    data = json.loads((out / "schedule.json").read_text(encoding="utf-8"))
    (provider,) = data["providers"]
    assert {key: provider[key] for key in ("id", "name", "url")} == {
        "id": "kaisiadorys",
        "name": "SĮ „Kaišiadorių paslaugos“",
        "url": "https://www.kaisiadoriupaslaugos.lt/kaisiadoriu-atlieku-isvezimo-grafikai/",
    }
    assert regions.region(tmp_path, out) == {
        "path": "kaisiadoriu-r/",
        "kind": "settlements",
        "files": ["schedule.json", "addresses.json"],
        "providers": ["kaisiadorys"],
    }
    assert status.main(["--site", str(tmp_path)]) == 0
    text = (tmp_path / "metrics.txt").read_text(encoding="utf-8")
    assert 'siuksliaveze_data_places{source="kaisiadorys"}' in text
    assert 'siuksliaveze_data_areas{source="kaisiadorys",kind="food"} 10' in text


def test_the_folder_from_saved_files(tmp_path, monkeypatch):
    """--saved: the page, the years' answers and the PDF saved before, nothing asked of the site
    (a year without its answer has no schedules)."""

    def not_asked(*args):
        raise AssertionError("the site was asked")

    monkeypatch.setattr(kaisiadorys.raseiniai, "date", _Today)
    monkeypatch.setattr(kaisiadorys, "_get", not_asked)
    monkeypatch.setattr(kaisiadorys, "_post", not_asked)
    monkeypatch.setattr(kaisiadorys, "_wait", not_asked)
    saved = tmp_path / "saved"
    saved.mkdir()
    for name in ("page.html", "data-2026.json", "MVZ-2026-m.-2027-m.-grafikas-2.pdf"):
        (saved / name).write_bytes(fixture(f"kaisiadorys/{name}"))
    out = tmp_path / "kaisiadoriu-r"
    assert kaisiadorys.main(["--out", str(out), "--saved", str(saved), "--strict"]) == 0
    data = json.loads((out / "schedule.json").read_text(encoding="utf-8"))
    assert sum(1 for a in data["areas"] if a["kind"] == "food") == 10
    assert data["files"][-1]["name"] == "MVZ-2026-m.-2027-m.-grafikas-2.pdf"


# --- a food waste PDF that can't be read -------------------------------------------


def published_data(built, food=True):
    """Yesterday's schedule.json: the built data, with or without its food waste rows."""
    _, _, data, warnings = built
    part = {**data, "warnings": len(warnings)}
    if not food:
        part["areas"] = [a for a in data["areas"] if a["kind"] != "food"]
    return build.merge_parts([(kaisiadorys.PROVIDER, part)], kaisiadorys.PAGE_URL)


def build_with(page=PAGE, pdf=PDF, published=None):
    """The data built when the page and the PDF are these (None: the download fails)."""

    def site(url):
        if url == kaisiadorys.PAGE_URL:
            return page
        if pdf is None:
            raise OSError("HTTP Error 404: Not Found")
        return pdf

    registry = Registry.load(FIXTURES / REGISTRY)
    source = kaisiadorys.source(published, site, post, lambda seconds: None)
    files, warnings = source.download(TODAY, 31)
    data, more = build_dataset(files, registry, TODAY, 31, source)
    return data, warnings + more


@pytest.mark.parametrize(
    ("page", "pdf", "why"),
    [
        (
            PAGE.decode("utf-8").replace("iš individualių konteinerių", "").encode(),
            PDF,
            "maisto atliekų grafikas: can't be read (ValueError: the page links no food waste"
            " schedule)",
        ),
        (
            PAGE,
            None,
            "MVZ-2026-m.-2027-m.-grafikas-2.pdf: can't be read (ValueError: couldn't be downloaded"
            " (HTTP Error 404: Not Found))",
        ),
        (
            PAGE,
            b"<html>Not found</html>",
            "MVZ-2026-m.-2027-m.-grafikas-2.pdf: can't be read (ValueError:"
            " MVZ-2026-m.-2027-m.-grafikas-2.pdf: not a PDF",
        ),
        (
            PAGE,
            fixture("glass-2026-q4.pdf"),
            "MVZ-2026-m.-2027-m.-grafikas-2.pdf: can't be read (ValueError:"
            " MVZ-2026-m.-2027-m.-grafikas-2.pdf: no table of elderships and places)",
        ),
    ],
    ids=["no link", "download fails", "not a PDF", "no table"],
)
def test_a_food_waste_pdf_that_cant_be_read_keeps_yesterdays_food_rows(built, page, pdf, why):
    _, _, data, _ = built
    yesterday = published_data(built)
    data_, warnings = build_with(page, pdf, lambda: yesterday)
    # The rest is read as every day; the food waste rows are yesterday's, with a warning.
    assert data_["areas"] == data["areas"]
    assert data_["locations"] == data["locations"]
    (warning,) = [w for w in warnings if "can't be read" in w]
    assert warning.startswith(why)
    assert warning.endswith("; yesterday's 10 food rows are kept")
    # Without yesterday's food waste rows (the first day), the rest is still read.
    data_, warnings = build_with(page, pdf, lambda: published_data(built, food=False))
    assert [a for a in data_["areas"] if a["kind"] != "food"] == [
        a for a in data["areas"] if a["kind"] != "food"
    ]
    assert not any(a["kind"] == "food" for a in data_["areas"])
    assert any(w.startswith(why) and w.endswith("; no food rows to keep") for w in warnings)
    # --strict (the live check): the build fails.
    with pytest.raises((ValueError, OSError)):
        build_with(page, pdf, None)


def test_next_years_first_kinds_leave_this_years_others_current():
    """In January the next year's answer may have only mixed waste: this year's packaging,
    glass and green rows stay the newest of their kind, so their places keep them."""
    data = json.loads(DATA)
    data["data"]["year"] = 2027
    data["data"]["schedules"] = {
        location: {t: months for t, months in by.items() if t == "1"}
        for location, by in data["data"]["schedules"].items()
    }
    mixed_only = json.dumps(data).encode()

    def answers(url, form):
        return {"2026": DATA, "2027": mixed_only}.get(form["year"]) or empty(int(form["year"]))

    registry = Registry.load(FIXTURES / REGISTRY)
    for today in (date(2027, 1, 1), date(2027, 1, 10)):
        files, _ = kaisiadorys.download(today, 31, get, answers, lambda seconds: None)
        assert [
            (f.year, f.kind) for f, _ in files if isinstance(f, kaisiadorys.Year) and f.year == 2027
        ] == [(2027, "household")]
        data_, _ = build_dataset(files, registry, today, 31, kaisiadorys.SOURCE)
        served = {}
        for loc in data_["locations"]:
            for kind in loc.get("schedule", {}):
                served[kind] = served.get(kind, 0) + 1
        assert served == {
            "household": 277,
            "packaging": 277,
            "glass": 277,
            "green": 99,
            "food": 7,
        }


# --- next year's mixed waste, as PDFs ------------------------------------------------

UPLOADS = "https://www.kaisiadoriupaslaugos.lt/wp-content/uploads/2026/12/"
TWO_WEEKS = "Misriu-komunaliniu-atlieku-grafikas-2027-kas-2-savaites.pdf"
FOUR_WEEKS = "Misriu-komunaliniu-atlieku-grafikas-2027-kas-4-savaites-1.pdf"
MIXED = {
    UPLOADS + name: (weeks, fixture(f"kaisiadorys/{name}"))
    for weeks, name in ((2, TWO_WEEKS), (4, FOUR_WEEKS))
}
# The page of 31 December 2026: the PDFs' links are next to those of the other schedules.
DECEMBER_PAGE = (
    PAGE
    + "".join(
        f'<li><a href="{url}">2027 m. Kaišiadorių rajono mišrių komunalinių atliekų grafikas kas'
        f" {weeks} savaites.</a></li>"
        for url, (weeks, _) in MIXED.items()
    ).encode()
)
LAST_DAY = date(2026, 12, 31)


def mixed_file(weeks, year=2027):
    return next(kaisiadorys.MixedFile(url, year, w) for url, (w, _) in MIXED.items() if w == weeks)


def december(url, page=DECEMBER_PAGE):
    if url == kaisiadorys.PAGE_URL:
        return page
    return MIXED[url][1] if url in MIXED else PDF


def december_post(url, form):
    """2027's answer has packaging and glass only."""
    answers = {"2026": DATA, "2027": DATA_2027}
    return answers.get(form["year"]) or empty(int(form["year"]))


def december_build(today=LAST_DAY, get=december, post=december_post, published=None):
    source = kaisiadorys.source(published, get, post, lambda seconds: None)
    files, warnings = source.download(today, 31)
    data, more = build_dataset(files, Registry.load(FIXTURES / REGISTRY), today, 31, source)
    return data, warnings + more


@pytest.fixture(scope="module")
def next_year():
    return december_build()


def days(data, location, waste="household"):
    schedule = location["schedule"][waste]
    ids = [schedule["area"]] if "area" in schedule else schedule["candidates"]
    return {d for a in data["areas"] if a["id"] in ids for d in a["dates"]}


def test_the_mixed_waste_pdfs_are_found_by_their_links_texts():
    html = DECEMBER_PAGE.decode("utf-8")
    assert kaisiadorys.mixed_links(html) == [
        (url, 2027, weeks) for url, (weeks, _) in MIXED.items()
    ]
    # Not those of other waste, nor the page's without a year.
    assert kaisiadorys.mixed_links(PAGE.decode("utf-8")) == []
    for text in (
        "2027 m. Kaišiadorių rajono stiklo atliekų grafikas kas 4 savaites.",
        "Kaišiadorių rajono mišrių komunalinių atliekų grafikas kas 2 savaites.",
    ):
        assert kaisiadorys.mixed_links(f'<a href="/a.pdf">{text}</a>') == []


def test_the_mixed_waste_rows():
    two, four = (
        kaisiadorys.parse_mixed(mixed_file(weeks), content) for weeks, content in MIXED.values()
    )
    assert (len(two.areas), len(four.areas)) == (146, 155)
    assert two.warnings == [
        "not a row of homes; left out: Pusiau požeminiai mišrių atliekų konteineriai"
    ]
    assert four.warnings == []
    first = two.areas[0]
    assert (first.name, first.district, first.weekday) == (
        "Bartaičių k.",
        "Kaišiadorių apylinkės",
        "Ketvirtadienis",
    )
    assert sorted(first.dates)[:3] == [date(2027, 1, 14), date(2027, 1, 28), date(2027, 2, 11)]
    # An eldership's name spans its rows; the last places of the table have theirs.
    assert (two.areas[-1].name, two.areas[-1].district) == ("Žalvarnių k.", "Žiežmarių apylinkės")
    # Every four weeks is every other of the two weeks' days.
    often = {(a.name, a.district): a.dates for a in two.areas}
    both = [a for a in four.areas if (a.name, a.district) in often]
    assert len(both) == 145 and all(a.dates < often[(a.name, a.district)] for a in both)


def test_a_pdf_that_isnt_the_links_mixed_waste_schedule_fails():
    content = MIXED[UPLOADS + TWO_WEEKS][1]
    for file, pdf, why in (
        (mixed_file(2, 2028), content, "no title of 2028's mixed waste every 2 weeks"),
        (mixed_file(4), content, "no title of 2027's mixed waste every 4 weeks"),
        (mixed_file(2), PDF, "no title of 2027's mixed waste"),
        (mixed_file(2), b"<html>Not found</html>", "not a PDF"),
    ):
        with pytest.raises(ValueError, match=why):
            kaisiadorys.parse_mixed(file, pdf)


HEAD = ["Seniūnija", "Gyvenvietė", "Savaitės diena", "Sausis", "Vasaris", "Kovas", "Balandis"]
HEAD += ["Gegužė", "Birželis", "Liepa", "Rugpjūtis", "Rugsėjis", "Spalis", "Lapkritis", "Gruodis"]


def mixed_table(monkeypatch, *changed, head=HEAD, rows=15):
    """What parse_mixed reads from a table of good rows and the changed ones."""
    good = ["Kruonio seniūnija", "Kazokų k.", "ketvirtadienis", "7; 21", "4; 18"] + [""] * 10
    title = "Mišrių komunalinių atliekų surinkimo grafikas 2027 m.\nAptarnavimas kas 2 savaites"
    table = [head, *([good] * rows), *([*row, *good[len(row) :]] for row in changed)]
    monkeypatch.setattr(kaisiadorys, "_pdf", lambda name, content: (table, title))
    return kaisiadorys.parse_mixed(mixed_file(2), b"")


def test_rows_that_cant_be_right_fail(monkeypatch):
    result = mixed_table(monkeypatch, HEAD, ["", "Kovaičių k."])
    # The header again and a merged eldership cell are as they should be.
    assert (result.areas[-1].name, result.areas[-1].district) == ("Kovaičių k.", "Kruonio")
    assert (len(result.areas), result.warnings) == (16, [])
    # A pickup moved off its day (a holiday) is a warning; a table of another year isn't read.
    moved = ["", "Kovaičių k.", "ketvirtadienis", "7; 22", "4; 18"]
    assert mixed_table(monkeypatch, moved).warnings == [
        f"{TWO_WEEKS}: Kovaičių k.: 2027-01-22 is a Penktadienis, not Ketvirtadienis"
    ]
    for row, why in (
        (["", "Kovaičių k.", "penktadienis"], "the dates aren't on Penktadienis"),
        (["", "Kovaičių k.", "ketvirtadienis", "7; 21", "4; 30"], "day 30 of 2027-2"),
        (["", "Kovaičių k.", "ketvirtadienis", "", ""], "no dates"),
        (["", "Kovaičių k.", "kas antrą"], "not a day of the week"),
        (["", "", "ketvirtadienis"], "without its eldership or places"),
    ):
        with pytest.raises(ValueError, match=why):
            mixed_table(monkeypatch, row)
    with pytest.raises(ValueError, match="only 14 rows"):
        mixed_table(monkeypatch, rows=14)
    with pytest.raises(ValueError, match="a row of 16 columns"):
        mixed_table(monkeypatch, ["", "Kovaičių k.", *[""] * 14])
    swapped = [*HEAD[:3], HEAD[4], HEAD[3], *HEAD[5:]]
    with pytest.raises(ValueError, match="January through December"):
        mixed_table(monkeypatch, head=swapped)
    with pytest.raises(ValueError, match="no table of elderships"):
        mixed_table(monkeypatch, head=["Seniūnija", "Gatvė", *HEAD[2:]])


def test_next_years_mixed_waste_is_read_before_the_data_has_it(next_year):
    data, warnings = next_year
    # This year's last pickup and next year's, in one row with the data's name.
    village = place(data, "Kazokai")
    assert rows(data, village) == ["Kazokų k."]
    assert {"2026-12-31", "2027-01-07", "2027-01-21", "2027-12-23"} <= days(data, village) | {
        "2026-12-31"
    }
    # The town is in the PDF of every four weeks only, and its streets are as the town.
    town = place(data, "Kaišiadorys", "m.")
    assert days(data, town) >= {"2027-01-28", "2027-02-25"} and "2027-01-14" not in days(data, town)
    ahead = [
        loc
        for loc in data["locations"]
        if "household" in loc.get("schedule", {}) and max(days(data, loc)) > "2027-12-01"
    ]
    assert len(ahead) == 269
    assert not [w for w in warnings if "other mixed waste days" in w]
    # Rows of the two years that write a place in two ways ("Rumšiškių miestelis" and "Rumšiškių
    # mstl.") are one, though neither has the other's days.
    town = place(data, "Rumšiškės")
    assert rows(data, town) == ["Rumšiškių mstl."]
    assert {d[:4] for d in days(data, town)} == {"2026", "2027"}


def test_a_place_named_with_its_eldership_has_its_days_at_once(next_year):
    """The PDFs name Žaslių sen.'s places as "Visos Žaslių seniūnijos gyvenamosios vietovės", the
    2026 data one by one: their rows, current until the year ends, get the eldership's days."""
    data, _ = next_year
    village = place(data, "Vaidžionys")
    assert rows(data, village) == ["Vaidžionys"]
    assert {"2027-01-12", "2027-01-26"} <= days(data, village)
    january, _ = december_build(date(2027, 1, 20))
    for loc in data["locations"]:
        if "household" not in loc.get("schedule", {}):
            continue
        later = place(january, loc["name"], loc["type"], loc["district"])
        assert {d for d in days(data, loc) if d >= "2027"} == {
            d for d in days(january, later) if d >= "2027"
        }, loc["name"]


def test_a_place_the_pdfs_leave_out_keeps_its_last_dates(next_year):
    data, warnings = next_year
    text = "no mixed waste days for 2027 yet; its last ones of 2026 are kept"
    left_out = [w for w in warnings if w.endswith(text)]
    # Pašuliai isn't one of them: the PDFs write it with another ending ("Pašulų k.").
    assert days(data, place(data, "Pašuliai")) >= {"2026-12-21", "2027-01-04"}
    assert len(left_out) == 48 and f"Uterna k. (Kaišiadorių apylinkės sen.): {text}" in left_out
    # In the summer too, when 2026 isn't the page's any more: its answer is still asked for.
    asked = []

    def ask(url, form):
        asked.append(form["year"])
        return december_post(url, form)

    summer, more = december_build(date(2027, 6, 15), post=ask)
    assert asked == ["2027", "2028", "2026"]
    assert max(days(summer, place(summer, "Uterna"))) == max(days(data, place(data, "Uterna")))
    assert [w for w in more if w.endswith(text)] == left_out


def test_the_data_with_mixed_waste_goes_with_the_pdfs():
    """Once the 2027 answer has mixed waste, 2026 isn't needed, and days it has otherwise than
    the PDF are a warning."""
    answer, other = json.loads(DATA_2027), json.loads(DATA)["data"]
    names = {loc["name"]: str(loc["id"]) for loc in answer["data"]["locations"]}
    apidemis, bartaiciai, vaidzionys = (
        names[name] for name in ("Apidemio k.", "Bartaičių k.", "Vaidžionys")
    )
    answer["data"]["wasteTypes"] = other["wasteTypes"]
    for location, january in ((apidemis, [5, 19]), (bartaiciai, [15, 29]), (vaidzionys, [6, 20])):
        answer["data"]["schedules"].setdefault(location, {})["1"] = {"1": january}

    def ask(url, form):
        return json.dumps(answer).encode() if form["year"] == "2027" else december_post(url, form)

    data, warnings = december_build(post=ask)
    assert {"2027-01-05", "2027-01-19"} <= days(data, place(data, "Apidemis"))
    assert not any(w.startswith("Apidemis k.") for w in warnings)
    assert (
        "Bartaičiai k. (Kaišiadorių apylinkės sen.): the 2027 data has other mixed waste days than"
        " the PDF; both are given"
    ) in warnings
    assert {"2027-01-14", "2027-01-15"} <= days(data, place(data, "Bartaičiai"))
    # A place with days of its own isn't given its eldership's.
    village = days(data, place(data, "Vaidžionys"))
    assert {"2027-01-06", "2027-01-20"} <= village and "2027-01-12" not in village


def test_a_mixed_waste_pdf_that_cant_be_read_keeps_yesterdays_rows(next_year):
    data, warnings = next_year
    part = {**data, "warnings": len(warnings)}
    yesterday = build.merge_parts([(kaisiadorys.PROVIDER, part)], kaisiadorys.PAGE_URL)

    def missing(url):
        if url in MIXED:
            raise OSError("HTTP Error 404: Not Found")
        return december(url)

    kept, more = december_build(get=missing, published=lambda: yesterday)
    for loc in data["locations"]:
        if "household" in loc.get("schedule", {}):
            same = place(kept, loc["name"], loc["type"], loc["district"])
            assert days(kept, same) == days(data, loc), loc["name"]
    unread = [w for w in more if "can't be read" in w]
    assert len(unread) == 2 and all("mixed waste rows are kept" in w for w in unread)
    # --strict (the live check): the build fails.
    with pytest.raises(OSError):
        december_build(get=missing)


def test_a_missing_link_of_a_mixed_waste_pdf_keeps_yesterdays_rows(next_year):
    """The two PDFs of a year come together, and this year's mixed waste is somewhere: a link
    that is gone or written otherwise is an error, not a year without it."""
    data, warnings = next_year
    part = {**data, "warnings": len(warnings)}
    yesterday = build.merge_parts([(kaisiadorys.PROVIDER, part)], kaisiadorys.PAGE_URL)
    count = sum(1 for a in data["areas"] if a["kind"] == "household")
    february = date(2027, 2, 20)
    renamed = DECEMBER_PAGE.decode("utf-8").replace("grafikas kas 2 savaites", "grafikas (2 sav.)")
    for page, missing in ((renamed, [2]), (PAGE.decode("utf-8"), [2, 4])):

        def get(url, page=page):
            return december(url, page.encode())

        kept, more = december_build(february, get, published=lambda: yesterday)
        assert [w for w in more if "can't be read" in w and "mixed waste schedule" in w] == [
            f"{kaisiadorys.MIXED_FILE}: can't be read (ValueError: the page links no mixed waste"
            f" schedule of 2027 every {weeks} weeks); yesterday's"
            f" {count} mixed waste rows are kept"
            for weeks in missing
        ]
        for name in ("Kazokai", "Vaidžionys", "Kaišiadorys"):
            ahead = {d for d in days(data, place(data, name)) if d >= "2027-02-20"}
            assert ahead and ahead <= days(kept, place(kept, name))
        # --strict (the live check): the build fails.
        with pytest.raises(ValueError, match="links no mixed waste schedule of 2027 every 2"):
            december_build(february, get)
    # Next year's come together too: one linked without the other.
    with pytest.raises(ValueError, match="links no mixed waste schedule of 2027 every 2"):
        december_build(TODAY, lambda url: december(url, renamed.encode()))
    # Next year's aren't expected before the first of them is linked.
    built_, _ = december_build(TODAY, lambda url: december(url, PAGE))
    assert max(days(built_, place(built_, "Kazokai"))) < "2027"


def test_the_first_mixed_waste_in_the_data_doesnt_drop_the_places_left_out(next_year):
    data, _ = next_year
    answer = json.loads(DATA_2027)
    answer["data"]["wasteTypes"] = json.loads(DATA)["data"]["wasteTypes"]
    bartaiciai = next(x for x in answer["data"]["locations"] if x["name"] == "Bartaičių k.")
    answer["data"]["schedules"][str(bartaiciai["id"])]["1"] = {"3": [11, 25]}

    def ask(url, form):
        return json.dumps(answer).encode() if form["year"] == "2027" else december_post(url, form)

    later, _ = december_build(date(2027, 2, 20), post=ask)

    def places(data):
        return {
            (x["name"], x["type"], x["district"])
            for x in data["locations"]
            if "household" in x.get("schedule", {})
        }

    assert places(later) == places(data) and len(places(data)) == 317


def test_a_numbered_village_named_without_its_number(next_year):
    """The PDFs' "Būtkiemio k." has the days that go on from those of the data's "Būtkiemio II
    k.", the only one of the two the data has."""
    data, warnings = next_year
    village = place(data, "Būtkiemis II")
    assert rows(data, village) == ["Būtkiemio II k."]
    assert {"2026-12-28", "2027-01-11", "2027-01-25"} <= days(data, village)
    assert not any(w.startswith("Būtkiemis II k.") for w in warnings)
    # Days that don't go on from its last ones aren't said to be its own.
    answer = json.loads(DATA)
    id_ = next(x["id"] for x in answer["data"]["locations"] if x["name"] == "Būtkiemio II k.")
    answer["data"]["schedules"][str(id_)]["1"] = {"11": [23], "12": [7, 21]}

    def ask(url, form):
        return json.dumps(answer).encode() if form["year"] == "2026" else december_post(url, form)

    data, warnings = december_build(post=ask)
    assert max(days(data, place(data, "Būtkiemis II"))) == "2026-12-21"
    assert any(w.startswith("Būtkiemis II k. (Kruonio sen.): no mixed") for w in warnings)


def test_a_year_in_pdfs_after_a_year_in_pdfs():
    """2028's PDFs leave out a place that 2027's have: it keeps 2027's last days."""

    def result(year, *places):
        areas = [
            kaisiadorys.Area(
                kind="household", name=name, district="Kruonio", dates={date(year, 12, 16)}
            )
            for name in places
        ]
        return kaisiadorys.MixedFile("a.pdf", year, 2), kaisiadorys.ParseResult(areas, [])

    parsed = [result(2027, "Kazokų k.", "Kovaičių k."), result(2028, "Kazokų k.")]
    assert kaisiadorys.keep_unlisted(parsed, Registry.load(FIXTURES / REGISTRY)) == [
        "Kovaičiai k. (Kruonio sen.): no mixed waste days for 2028 yet; its last ones of 2027 are"
        " kept"
    ]
    assert [(a.name, a.dates) for a in parsed[1][1].areas] == [
        ("Kazokų k.", {date(2028, 12, 16)}),
        ("Kovaičių k.", {date(2027, 12, 16)}),
    ]
    # So last year's PDFs are read while the page has them, those of the years before aren't.
    html = DECEMBER_PAGE.decode("utf-8")
    both = html + html[len(PAGE.decode("utf-8")) :].replace("2027", "2028")
    linked = kaisiadorys.mixed_links(both)
    for today, expected in ((date(2028, 1, 10), {2027, 2028}), (date(2029, 1, 10), {2028})):
        files = kaisiadorys._mixed(linked, today, True, lambda url: b"", lambda s: None, False)
        assert {file.year for file, _ in files} == expected


def test_locations_without_an_eldership():
    """Those the company added with 2027's mixed waste: the eldership is in the name, or is the
    only one with a place of that name."""
    days_ = {date(2027, 1, 11)}
    names = {
        "Kriaučiškių k. (Kruonio seniūnija)": ("Kriaučiškių k.", "Kruonio"),
        "Burbiškių k. (Žiežmarių apylinkės seniūnija)": ("Burbiškių k.", "Žiežmarių apylinkės"),
        "Kruonio mstl.": ("Kruonio mstl.", "Kruonio"),
        "Užtakų k. (išskyrus Nedėjos g.)": ("Užtakų k. (išskyrus Nedėjos g.)", "Rumšiškių"),
        # The town, not the village of Žiežmarių apylinkės.
        "Žiežmarių m.": ("Žiežmarių m.", "Žiežmarių"),
        # Close to one eldership's name only.
        "Pašulų k.": ("Pašulų k.", "Palomenės"),
        # Two elderships have a Kriaučiškės, none a garden community, and there is no such one.
        "Kriaučiškių k.": ("Kriaučiškių k.", None),
        "SB „Girelė“.": ("SB „Girelė“.", None),
        "Kriaučiškių k. (Kauno seniūnija)": ("Kriaučiškių k. (Kauno seniūnija)", None),
    }
    areas = [kaisiadorys.Area(kind="household", name=name, dates=set(days_)) for name in names]
    # A row that has its eldership keeps it.
    areas.append(kaisiadorys.Area(kind="household", name="Pavuolio k.", district="Kruonio"))
    parsed = [(kaisiadorys.Year(2027, "", "household"), kaisiadorys.ParseResult(areas, []))]
    kaisiadorys.give_eldership(parsed, Registry.load(FIXTURES / REGISTRY))
    assert [(a.name, a.district) for a in areas] == [*names.values(), ("Pavuolio k.", "Kruonio")]


def test_a_location_without_an_eldership_is_its_villages_row(next_year):
    """ "Kruonio mstl." of the 2027 data goes with the PDFs' row of that name."""
    answer = json.loads(DATA_2027)
    answer["data"]["wasteTypes"] = json.loads(DATA)["data"]["wasteTypes"]
    answer["data"]["locations"].append({"id": 9999, "name": "Kruonio mstl.", "seniunija_name": ""})
    answer["data"]["schedules"]["9999"] = {"1": {"1": [11]}}

    def ask(url, form):
        return json.dumps(answer).encode() if form["year"] == "2027" else december_post(url, form)

    data, warnings = december_build(post=ask)
    before, _ = next_year
    assert rows(data, place(data, "Kruonis")) == rows(before, place(before, "Kruonis"))
    assert days(data, place(data, "Kruonis")) == days(before, place(before, "Kruonis"))
    assert not any("Kruonio mstl." in w for w in warnings)


def test_an_eldership_row_of_the_data_isnt_compared_for_places_with_their_own():
    """2027's data names most villages of Kaišiadorių apylinkės and, for the others, the whole
    eldership with other days: only a village's own row can disagree with the PDFs."""

    def area(name, *january):
        return kaisiadorys.Area(
            kind="household",
            name=name,
            district="Kaišiadorių apylinkės",
            dates={date(2027, 1, day) for day in january},
        )

    pdf = [area("Bartaičių k.", 14, 28), area("Kurniškių k.", 12, 26)]
    data = [
        area("Bartaičių k.", 14),
        area("Kurniškių k.", 13),
        area("Visos Kaišiadorių apylinkės seniūnijos gyvenamosios vietovės", 7),
    ]
    parsed = [
        (kaisiadorys.Year(2027, "", "household"), kaisiadorys.ParseResult(data, [])),
        (kaisiadorys.MixedFile("a.pdf", 2027, 2), kaisiadorys.ParseResult(pdf, [])),
    ]
    assert kaisiadorys.keep_unlisted(parsed, Registry.load(FIXTURES / REGISTRY)) == [
        "Kurniškės k. (Kaišiadorių apylinkės sen.): the 2027 data has other mixed waste days than"
        " the PDF; both are given"
    ]
