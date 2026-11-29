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
    data = json.loads(DATA)
    data["data"]["schedules"]["1125"]["1"]["2"] = [30]
    with pytest.raises(ValueError, match="Navasodų k.: day 30 of 2026-2"):
        kaisiadorys.parse_file(year, json.dumps(data).encode())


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
        "rows that aren't homes left out: Nemaitonių kapinės (Nemaitonių sen.); Palomenės "
        "kapinės (Palomenės sen.); Paparčių kapinės (Paparčių sen.); Pusiau požeminiai mišrių "
        "atliekų konteineriai; Žaslių kapinės (Žaslių sen.)"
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
    # One row less of each of the data's kinds: "Kudirkos g." is V. Kudirkos g.'s.
    assert kinds == {"household": 379, "packaging": 377, "glass": 377, "green": 187, "food": 10}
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
    # "Vadžionių k." have the same dates: one of them.
    assert rows(data, place(data, "Vaidžionys")) == ["Vadžionių k."]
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


def test_a_place_named_by_two_rows_is_reported(built):
    _, _, _, warnings = built
    assert (
        "Anglininkai k. (Kruonio sen.) is named by 2 glass rows: Anglinikų k.; Anglininkų k."
        in (warnings)
    )
    assert sum(1 for w in warnings if " is named by " in w) == 11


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
    def blocked(*args):
        raise OSError("HTTP Error 403: Forbidden")

    monkeypatch.setattr(kaisiadorys.raseiniai, "date", _Today)
    monkeypatch.setattr(kaisiadorys, "_get", get)
    monkeypatch.setattr(kaisiadorys, "_post", post)
    monkeypatch.setattr(kaisiadorys, "_wait", lambda seconds: None)
    monkeypatch.setattr(kaisiadorys.raseiniai.address_register, "fetch", blocked)
    monkeypatch.setattr(kaisiadorys.raseiniai.address_points, "fetch", blocked)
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

    def blocked(*args):
        raise OSError("HTTP Error 403: Forbidden")

    monkeypatch.setattr(kaisiadorys.raseiniai, "date", _Today)
    monkeypatch.setattr(kaisiadorys, "_get", not_asked)
    monkeypatch.setattr(kaisiadorys, "_post", not_asked)
    monkeypatch.setattr(kaisiadorys, "_wait", not_asked)
    monkeypatch.setattr(kaisiadorys.raseiniai.address_register, "fetch", blocked)
    monkeypatch.setattr(kaisiadorys.raseiniai.address_points, "fetch", blocked)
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
