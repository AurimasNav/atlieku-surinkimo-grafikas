"""Zarasų r.: the municipality's page, the transcriptions of its mixed waste scans and the hashes
that guard them, the rules turned into dates, the packaging PDFs, next year's files, the places
and the folder."""

import hashlib
import json
import re
import zlib
from dataclasses import replace
from datetime import date, timedelta

import pytest
from test_parsers import FIXTURES, fixture

from schedule_pipeline import regions, status, svara, zarasai
from schedule_pipeline.build import ValidationError, build_dataset, merge_parts
from schedule_pipeline.registry import Registry

REGISTRY = Registry.load(FIXTURES / "zarasai" / "registry-zarasu-r-2026-11-22.json")
TODAY = date(2026, 11, 22)
UPLOADS = "https://www.zarasai.lt/data/public/uploads/"
SCAN_URL = f"{UPLOADS}2026/03/misriu.pdf"
PACKAGING_URL = (
    f"{UPLOADS}2025/12/pakuociu-ir-antriniu-zaliavu-isvezimo-is-ind.-valdu-grafikas_2026.pdf"
)
# The page of 4 December 2026 also links the 2027 files.
SCAN_2027_URL = f"{UPLOADS}2026/12/1.-misrios.pdf"
PACKAGING_2027_URL = f"{UPLOADS}2026/12/grafikaspakuotes_2027nr.2.pdf"
# The food waste scans, 2026's (the page of 22 November 2026 links it too) and 2027's.
FOOD_URL = f"{UPLOADS}2026/03/skmbt_c22426022714140.pdf"
FOOD_2027_URL = f"{UPLOADS}2026/12/2.-maisto.pdf"
# Where the page links them since December 2026, saved again (the transcriptions' `url`).
FOOD_NOW_URL = f"{UPLOADS}2026/12/skmbt_c22426022714140.pdf"
FOOD_2027_NOW_URL = f"{UPLOADS}2026/12/2.-maisto-2027.pdf"
# The scans aren't kept here: the tests read the committed transcriptions with the hashes of
# these bytes in place of the scans' (`scan`).
SCAN = b"%PDF-1.4 the scan"
SCAN_2027 = b"%PDF-1.4 the 2027 scan"
FOOD = b"%PDF-1.4 the food waste scan"
FOOD_2027 = b"%PDF-1.4 the 2027 food waste scan"


@pytest.fixture
def scan(tmp_path, monkeypatch):
    """The committed transcriptions, guarding SCAN (2026) and SCAN_2027, and the food waste
    ones, guarding FOOD and FOOD_2027 at the addresses the saved pages link."""
    folder = tmp_path / "rules"
    folder.mkdir()
    for prefix, year, content in (
        ("rules", 2026, SCAN),
        ("rules", 2027, SCAN_2027),
        ("food", 2026, FOOD),
        ("food", 2027, FOOD_2027),
    ):
        name = f"{prefix}-zarasu-r-{year}-01-01.json"
        data = json.loads((zarasai.RULES_DIR / name).read_text(encoding="utf-8"))
        data["sha256"] = hashlib.sha256(content).hexdigest()
        if prefix == "food":
            data["url"] = {2026: FOOD_URL, 2027: FOOD_2027_URL}[year]
        (folder / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(zarasai, "RULES_DIR", folder)
    return folder


@pytest.fixture(autouse=True)
def points(monkeypatch):
    """The register's address points of the streets the 2027 scan writes with their houses
    after a settlement in brackets (Vasaknų g., Vytauto Striogos g.), from the snapshot of 1
    December 2026, in place of the committed snapshot, which the weekly refresh changes."""
    path = FIXTURES / "zarasai" / "address-points-2026-12-01.json"
    monkeypatch.setattr(zarasai, "POINTS_FILE", path)
    return path


def serve(url, timeout=0):
    """The saved page of 22 November 2026, the packaging files, and SCAN, SCAN_2027, FOOD and
    FOOD_2027, as zarasai.http.get."""
    files = {
        zarasai.PAGE_URL: fixture("zarasai/page.html"),
        SCAN_URL: SCAN,
        PACKAGING_URL: fixture("zarasai/pakuotes-2026.pdf"),
        SCAN_2027_URL: SCAN_2027,
        PACKAGING_2027_URL: fixture("zarasai/pakuotes-2027.pdf"),
        FOOD_URL: FOOD,
        FOOD_2027_URL: FOOD_2027,
    }
    return files[url]


def serve_both(url, timeout=0):
    """As serve, with the page of 4 December 2026, which links 2026's files and 2027's."""
    return fixture("zarasai/page-2026-12-04.html") if url == zarasai.PAGE_URL else serve(url)


def page_files():
    return zarasai.find_files(fixture("zarasai/page.html").decode("utf-8"))


@pytest.fixture
def part(scan, monkeypatch):
    monkeypatch.setattr(zarasai.http, "get", serve)
    files, warnings = zarasai.download(TODAY, 31)
    data, more = build_dataset(files, REGISTRY, TODAY, 31, zarasai.SOURCE)
    return data, warnings + more


def place(data, name, district=None, kind_of_place=None):
    return next(
        loc
        for loc in data["locations"]
        if loc["name"] == name
        and district in (None, loc["district"])
        and kind_of_place in (None, loc["type"])
    )


def row(data, area_id):
    return next(a for a in data["areas"] if a["id"] == area_id)


def rows_of(data, name, kind="household", street=None, district=None, kind_of_place=None):
    """The rows of a place (or of one of its streets)."""
    location = place(data, name, district, kind_of_place)
    schedule = location["schedule"][kind]
    if street is None:
        ids = [schedule["area"]] if "area" in schedule else schedule["candidates"]
    else:
        key = next(k for k, label in location["streets"] if label == street)
        ids = schedule["streets"][key]
    return [row(data, i) for i in ids]


def starting(rows, *beginnings):
    """Whether the rows are those whose names start so, one each."""
    names = [r["name"] for r in rows]
    return len(names) == len(beginnings) and all(
        sum(n.startswith(b) for n in names) == 1 for b in beginnings
    )


def dates_of(data, name, kind="household", **where):
    """The dates of a place's only row."""
    (only,) = rows_of(data, name, kind, **where)
    return only["dates"]


def offered(data, name, street, kind="household", **where):
    """The rows the app offers at an address on `street` of a place (rowsFor in the app's
    lib/resolve.ts): the street's, else the place's."""
    location = place(data, name, **where)
    schedule = location["schedule"][kind]
    key = next((k for k, label in location.get("streets", []) if label == street), None)
    ids = schedule.get("streets", {}).get(key) or (
        [schedule["area"]] if "area" in schedule else schedule.get("candidates", [])
    )
    return [row(data, i) for i in ids]


# The beginnings of the rules' rows, as rows_of gives them.
MONDAY_TOWN = "Zarasų sen. Šaltupės g. nuo 66 nr. iki 70"
TUESDAY_TOWN = "Zarasų sen. Aušros skg. 1,3,5,7, Aušros g"
THURSDAY_TOWN_1 = "Zarasų sen. Jauneikių g., Petro Cvirkos g"
THURSDAY_TOWN_2 = "Zarasų sen. Palaukės g., Juozo Gruodžio g"
FRIDAY_TOWN = "Zarasų sen. Bajorų g., Smėlynės g., Aukšt"
FIRST_WEDNESDAY = "Dusetų sen. Dusetų vs., Padustėlio k. Vyt"
SECOND_WEDNESDAY = "Dusetų sen. Pakniškių k., Brogiškės k., P"
THIRD_WEDNESDAY = "Dusetų sen. Padustėlio k. Alyvų g., Beržų"
LAST_WEDNESDAY = "Dusetų sen. Užtiltės k. Vasaknų g. 12, 14"
DUSETOS = "Dusetų sen. Dusetų m."
# 2027's.
FIRST_WEDNESDAY_2027 = "Dusetų sen. Dusetų vs., Dusetų m. (Padus"
THIRD_WEDNESDAY_2027 = "Dusetų sen. Dusetų m. (Padustėlio k.) Al"
LAST_WEDNESDAY_2027 = "Dusetų sen. Dusetų m. (Užtiltės k.) Vasa"
DUSETOS_PARTS = (FIRST_WEDNESDAY_2027, THIRD_WEDNESDAY_2027, LAST_WEDNESDAY_2027)


# --- the page ----------------------------------------------------------------


def test_finds_the_files_by_the_rows_of_their_kinds():
    files = page_files()
    assert [(f.kind, f.url, f.since) for f in files] == [
        ("household", SCAN_URL, date(2026, 1, 1)),
        ("packaging", PACKAGING_URL, date(2026, 1, 1)),
        ("food", FOOD_URL, date(2026, 1, 1)),
    ]
    assert files[0].file_name == "misriu.pdf"


def test_rows_of_the_kinds_read_must_link_their_schedule():
    def page(cell):
        return f"<table><tr><td>Komunalinės atliekos</td><td>{cell}</td></tr></table>"

    with pytest.raises(ValueError, match="links no schedule"):
        zarasai.find_files(page("Žiūrėti savitarnoje"))
    with pytest.raises(ValueError, match="links 'Grafikas'"):
        zarasai.find_files(page('<a href="/data/public/uploads/2027/01/m.pdf">Grafikas</a>'))
    with pytest.raises(ValueError, match="links 'Nuo 2027-01-01'"):
        zarasai.find_files(page('<a href="/data/public/uploads/2027/01/m.docx">Nuo 2027-01-01</a>'))
    with pytest.raises(ValueError, match="links 'Nuo 2027 m.;'"):
        zarasai.find_files(page('<a href="/data/public/uploads/2027/01/m.pdf">Nuo 2027 m.;</a>'))
    with pytest.raises(ValueError, match="links 'Nuo 2027-01-01 iki 2027-06-30'"):
        link = '<a href="/data/public/uploads/2027/01/m.pdf">Nuo 2027-01-01 iki 2027-06-30</a>'
        zarasai.find_files(page(link))
    # Food waste's row too; the other rows (textiles, shared containers) aren't read.
    food = '<table><tr><td>Maisto atliekos</td><td><a href="x.pdf">Kada?</a></td></tr></table>'
    with pytest.raises(ValueError, match="the row 'Maisto atliekos' links 'Kada\\?'"):
        zarasai.find_files(food)
    textiles = '<table><tr><td>Tekstilė</td><td><a href="x.pdf">Kada?</a></td></tr></table>'
    assert zarasai.find_files(textiles) == []


@pytest.mark.parametrize("words", ["Nuo 2027-01-01;", " Nuo 2027-01-01 ", "(Nuo 2027-01-01),"])
def test_the_punctuation_around_a_links_day_is_left_out(words):
    """Two links in a cell are separated by ";" inside the first one's words."""
    cell = f'<a href="/data/public/uploads/2026/12/m.pdf">{words}</a>'
    page = f"<table><tr><td>Komunalinės atliekos</td><td>{cell}</td></tr></table>"
    (found,) = zarasai.find_files(page)
    assert (found.since, found.file_name) == (date(2027, 1, 1), "m.pdf")


def test_finds_the_files_of_both_years():
    """The page of 4 December 2026: each row links its 2026 file "Nuo 2026-01-01;" and its
    2027 one "Nuo 2027-01-01". The price cell's link (the fee's legal act) isn't read."""
    files = zarasai.find_files(fixture("zarasai/page-2026-12-04.html").decode("utf-8"))
    assert [(f.kind, f.url, f.since) for f in files] == [
        ("household", SCAN_URL, date(2026, 1, 1)),
        ("household", SCAN_2027_URL, date(2027, 1, 1)),
        ("packaging", PACKAGING_URL, date(2026, 1, 1)),
        ("packaging", PACKAGING_2027_URL, date(2027, 1, 1)),
        ("food", FOOD_URL, date(2026, 1, 1)),
        ("food", FOOD_2027_URL, date(2027, 1, 1)),
    ]


def windows(files):
    return [(f.file_name, f.until, f.start, f.end) for f in files]


def test_each_file_applies_until_the_next_of_its_kind():
    files = zarasai.find_files(fixture("zarasai/page-2026-12-04.html").decode("utf-8"))
    packaging_2026, packaging_2027 = PACKAGING_URL.rsplit("/")[-1], "grafikaspakuotes_2027nr.2.pdf"
    food_2026, food_2027 = "skmbt_c22426022714140.pdf", "2.-maisto.pdf"
    december = zarasai.select_files(files, date(2026, 12, 4), 31)
    assert windows(december) == [
        ("misriu.pdf", date(2026, 12, 31), date(2026, 11, 3), date(2026, 12, 31)),
        ("1.-misrios.pdf", None, date(2027, 1, 1), date(2028, 1, 8)),
        (packaging_2026, date(2026, 12, 31), None, None),
        (packaging_2027, None, None, None),
        (food_2026, date(2026, 12, 31), None, None),
        (food_2027, None, None, None),
    ]
    # Whether each period has started: a food waste scan in force must be read (parse_food).
    assert [f.started for f in december[2:]] == [True, False, True, False]
    # Read until its period ended more than keep_days ago.
    january = zarasai.select_files(files, date(2027, 1, 31), 31)
    assert windows(january)[0] == (
        "misriu.pdf",
        date(2026, 12, 31),
        date(2026, 12, 31),
        date(2026, 12, 31),
    )
    february = zarasai.select_files(files, date(2027, 2, 1), 31)
    assert [f.file_name for f in february] == ["1.-misrios.pdf", packaging_2027, food_2027]
    # A file linked after another of its kind and day replaces it (a correction).
    scan, scan_2027, packaging, _, food, _ = files
    corrected = replace(scan, url=f"{UPLOADS}2026/12/misriu-2.pdf", file_name="misriu-2.pdf")
    selected = zarasai.select_files([scan, corrected, packaging, food], date(2026, 12, 4), 31)
    assert [f.file_name for f in selected] == ["misriu-2.pdf", packaging.file_name, food.file_name]
    # ... which the build says (same_day: a warning of download()).
    assert zarasai.same_day([scan, corrected, packaging, scan_2027]) == [
        "misriu.pdf: not read, misriu-2.pdf applies from the same day (2026-01-01) and is "
        "linked after it"
    ]
    assert zarasai.same_day(files) == []
    # Food waste's scans the same way.
    fixed = replace(food, url=f"{UPLOADS}2026/12/maisto-2.pdf", file_name="maisto-2.pdf")
    selected = zarasai.select_files([scan, packaging, food, fixed], date(2026, 12, 4), 31)
    assert [f.file_name for f in selected] == ["misriu.pdf", packaging.file_name, "maisto-2.pdf"]
    # A file linked before a later one of its kind stays: the page's order doesn't matter.
    selected = zarasai.select_files([scan_2027, scan, packaging, food], date(2026, 12, 4), 31)
    assert [f.file_name for f in selected][:3] == [
        "misriu.pdf",
        "1.-misrios.pdf",
        packaging.file_name,
    ]


def test_the_rules_dates_run_from_a_month_ago_to_13_months_ahead():
    scan, packaging, food = zarasai.select_files(page_files(), TODAY, 31)
    assert (scan.start, scan.end, scan.until) == (date(2026, 10, 22), date(2027, 12, 27), None)
    assert packaging.kind == "packaging" and packaging.start is None and packaging.until is None
    assert food.kind == "food" and food.start is None and food.until is None
    # Not before the day the link names.
    scan, _, _ = zarasai.select_files(page_files(), date(2026, 1, 10), 31)
    assert scan.start == date(2026, 1, 1)


def test_a_page_without_the_scan_the_packaging_file_or_the_food_waste_scan_fails():
    scan, packaging, food = page_files()
    with pytest.raises(ValidationError, match="no mixed waste schedule on the page"):
        zarasai.select_files([packaging, food], TODAY, 31)
    with pytest.raises(ValidationError, match="no packaging schedule"):
        zarasai.select_files([scan, food], TODAY, 31)
    # Nor one whose only scan starts after the horizon of its rules' dates.
    later = replace(scan, since=TODAY + timedelta(days=zarasai.HORIZON_DAYS + 1))
    with pytest.raises(ValidationError, match="no mixed waste schedule on the page"):
        zarasai.select_files([later, packaging, food], TODAY, 31)
    # Without food waste's: the workflow keeps yesterday's folder, as for the others.
    with pytest.raises(ValidationError, match="no food waste schedule on the page"):
        zarasai.select_files([scan, packaging], TODAY, 31)


# --- the rules -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "weekday", "weeks"),
    [
        ("2-ą ir paskutinį mėnesio pirmadienį", 0, (2, -1)),
        ("1-ą mėnesio pirmadienį", 0, (1,)),
        ("1-ą ir 3-ą mėnesio antradienį", 1, (1, 3)),
        ("1-ą i 3-ą mėnesio ketvirtadienį", 3, (1, 3)),
        ("4-ą mėnesio trečiadienį", 2, (4,)),
        ("Paskutinį mėn. trečiadienį", 2, (-1,)),
        ("PIRMAS MĖN. PIRMADIENIS", 0, (1,)),
        ("TREČIAS MĖN. KETVIRTADIENIS", 3, (3,)),
    ],
)
def test_rules(text, weekday, weeks):
    assert zarasai.parse_rule(text) == zarasai.Rule(weekday, weeks)


@pytest.mark.parametrize(
    "text",
    [
        "kiekvieno mėnesio pirmą dieną",
        "kas antrą pirmadienį",
        "6-ą mėnesio pirmadienį",
        "1-ą ir 1-ą mėnesio pirmadienį",
        "PIRMAS MĖN. PIRMADIENĮ",
        "pirmą mėnesio pirmadienį",
    ],
)
def test_rules_in_other_words(text):
    assert zarasai.parse_rule(text) is None


def test_the_nth_and_the_last_weekday_of_the_month():
    rule = zarasai.parse_rule("2-ą ir paskutinį mėnesio pirmadienį")
    assert sorted(rule.dates(date(2026, 11, 1), date(2027, 1, 31))) == [
        date(2026, 11, 9),
        date(2026, 11, 30),
        date(2026, 12, 14),
        date(2026, 12, 28),
        date(2027, 1, 11),
        date(2027, 1, 25),
    ]
    # December 2026 has five Wednesdays: the 4th is the 23rd, the last the 30th.
    december = (date(2026, 12, 1), date(2026, 12, 31))
    assert zarasai.parse_rule("4-ą mėnesio trečiadienį").dates(*december) == {date(2026, 12, 23)}
    assert zarasai.parse_rule("Paskutinį mėn. trečiadienį").dates(*december) == {date(2026, 12, 30)}
    # svara.Rule's nth -1, the engine underneath.
    assert svara.Rule(0, weekdays=(2,), nth=-1).allows(date(2026, 12, 30))
    assert not svara.Rule(0, weekdays=(2,), nth=-1).allows(date(2026, 12, 23))


def committed(year):
    return zarasai.load_rules(zarasai.RULES_DIR / f"rules-zarasu-r-{year}-01-01.json")


def test_the_transcription():
    rules = committed(2026)
    assert rules.url == SCAN_URL
    assert len(rules.rules) == 26
    first = rules.rules[0]
    assert first.text == "2-ą ir paskutinį mėnesio pirmadienį"
    assert first.rule == zarasai.Rule(0, (2, -1))
    assert first.name == (
        "Zarasų sen. Šaltupės g. nuo 66 nr. iki 70 nr., Magutiškių vs., Statybininkų g., "
        "Valstiečių g., Igno Pašilio g., Kauno g. nuo 44 nr. iki 90 nr."
    )
    # A rule of three elderships' places.
    assert any(
        r.name.startswith("Salako sen. Murliškių k.") and " Dusetų sen. Pažemio k." in r.name
        for r in rules.rules
    )


def test_the_2027_transcription():
    """The scan approved on 25 November 2026: the same 26 paragraphs; some routes gained or lost
    places, and Dusetos' streets that were Padustėlis' and Užtiltė's are written "Dusetų m.
    (Padustėlio k.) ..."."""
    rules = committed(2027)
    assert rules.url == SCAN_2027_URL
    assert [r.text for r in rules.rules] == [
        r.text.replace(" i ", " ir ") for r in committed(2026).rules
    ]
    first_wednesday = rules.rules[4]
    assert first_wednesday.name.startswith(
        "Dusetų sen. Dusetų vs., Dusetų m. (Padustėlio k.) Vytauto Striogos g. 1, 2, 3"
    )
    assert rules.rules[25].name.startswith(
        "Imbrado sen. Kiviškių k., Raginės k., Grybinės k., Bikūnų k., Salaviškio vs."
    )
    # Both are found by their scans' hashes, the file's and its images'.
    assert set(zarasai.transcriptions()) == {
        committed(2026).sha256,
        committed(2026).images_sha256,
        rules.sha256,
        rules.images_sha256,
    }


def test_two_transcriptions_of_one_scan_fail(tmp_path):
    for name in ("rules-zarasu-r-2026-01-01.json", "rules-zarasu-r-2026-01-01-again.json"):
        (tmp_path / name).write_bytes(
            (zarasai.RULES_DIR / "rules-zarasu-r-2026-01-01.json").read_bytes()
        )
    with pytest.raises(ValueError, match="a second transcription of"):
        zarasai.transcriptions(sorted(tmp_path.iterdir()))
    # The same scan saved again: another file, the same images.
    again = tmp_path / "rules-zarasu-r-2026-01-01-again.json"
    data = json.loads(again.read_text(encoding="utf-8"))
    data["sha256"] = hashlib.sha256(b"saved again").hexdigest()
    again.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="a second transcription of"):
        zarasai.transcriptions(sorted(tmp_path.iterdir()))


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.pop("imagesSha256"),
        lambda d: d.update(imagesSha256=d["imagesSha256"].upper()),
        lambda d: d.update(imagesSha256=d["imagesSha256"][:16]),
        # The file's hash written twice.
        lambda d: d.update(imagesSha256=d["sha256"]),
        lambda d: d.pop("sha256"),
    ],
)
def test_a_transcription_without_both_hashes_of_its_scan_fails(tmp_path, change):
    for prefix, load in (("rules", zarasai.load_rules), ("food", zarasai.load_food)):
        name = f"{prefix}-zarasu-r-2026-01-01.json"
        data = json.loads((zarasai.RULES_DIR / name).read_text(encoding="utf-8"))
        change(data)
        path = tmp_path / name
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        with pytest.raises(ValueError, match="imagesSha256"):
            load(path)


def edited(tmp_path, change):
    data = json.loads(
        (zarasai.RULES_DIR / "rules-zarasu-r-2026-01-01.json").read_text(encoding="utf-8")
    )
    change(data["rules"][0])
    path = tmp_path / "rules.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("change", "error"),
    [
        (lambda r: r.update(weeks=[2]), "not pirmadienis of weeks"),
        (lambda r: r.update(weekday="antradienis"), "not antradienis"),
        (lambda r: r.update(rule="kas antrą pirmadienį"), "not pirmadienis"),
        (lambda r: r["places"][0].update(eldership="Antazavės"), "a section of"),
        (lambda r: r["places"].append(r["places"][0]), "Zarasų sen. twice"),
        (lambda r: r["places"][0]["places"].append("Prie ežero"), "places of no known kind"),
        (lambda r: r["places"][0]["places"].append("Kauno g. prie turgaus"), "no known kind"),
        (lambda r: r["places"][0]["places"].append("Salos k., Gėlių k."), "read as two places"),
        (lambda r: r.update(note="?"), "keys"),
        # A settlement in brackets is followed by its street.
        (lambda r: r["places"][0]["places"].append("Dusetų m. (Padustėlio k.)"), "no known kind"),
        (lambda r: r["places"][0]["places"].append("Dusetų m. (Padustėlio k.) 5"), "no known kind"),
    ],
)
def test_a_transcription_of_other_words_or_places_fails(tmp_path, change, error):
    with pytest.raises(ValueError, match=error):
        zarasai.load_rules(edited(tmp_path, change))


@pytest.mark.parametrize(
    ("place", "found"),
    [
        ("Magutiškių vs.", [("place", "Magutiškių vs.", False, False)]),
        ("Veselavos k", [("place", "Veselavos k.", False, False)]),
        ("Apkartų I k.", [("place", "Apkartų I k.", False, False)]),
        ("Likančių k. 1, 2", [("place", "Likančių k.", False, False)]),
        (
            "Padustėlio k. Vytauto Striogos g. 1, 2, 3, 4, 5, 7, 9, 11 ir 15 nr.",
            [
                ("place", "Padustėlio k.", False, False),
                ("street", "Vytauto Striogos g.", True, True),
            ],
        ),
        (
            "Kartašovkos vs. Suvieko k.",
            [("place", "Kartašovkos vs.", False, False), ("place", "Suvieko k.", False, False)],
        ),
        (
            "Kiviškių k. Suvieko kel. 21, 22",
            [("place", "Kiviškių k.", False, False), ("street", "Suvieko kel.", True, True)],
        ),
        ("Šaltupės g. nuo 66 nr. iki 70 nr.", [("street", "Šaltupės g.", True, False)]),
        (
            "Vytauto Striogos g. 6, 8, 10, 12 nr. ir nuo 17 nr. iki 47 nr.",
            [("street", "Vytauto Striogos g.", True, False)],
        ),
        (
            "Vilniaus g. nuo Salos g. iki Vytauto g. sankryžos",
            [("street", "Vilniaus g.", True, False)],
        ),
        (
            "Kauno g. išskyrus nurodytus ketvirtadienį ir pirmadienį",
            [("street", "Kauno g.", False, False)],
        ),
        ("Dariaus ir Girėno g.", [("street", "Dariaus ir Girėno g.", False, False)]),
        # 2027: a settlement with another in brackets, and a full stop after the houses.
        (
            "Dusetų m. (Padustėlio k.) Vytauto Striogos g. 1, 2, 3, 4, 5, 7, 9, 11 ir 15 nr.",
            [
                ("place", "Dusetų m.", False, False),
                ("part", "Padustėlio k.", False, False),
                ("street", "Vytauto Striogos g.", True, True),
            ],
        ),
        (
            "Dusetų m. (Padustėlio k.) Alyvų g.",
            [
                ("place", "Dusetų m.", False, False),
                ("part", "Padustėlio k.", False, False),
                ("street", "Alyvų g.", False, True),
            ],
        ),
        ("Grybinės k. 15,16.", [("place", "Grybinės k.", False, False)]),
    ],
)
def test_the_places_of_a_rule(place, found):
    assert [tuple(t)[:4] for t in zarasai.tokens(place)] == found


@pytest.mark.parametrize(
    ("place", "listed"),
    [
        ("Padustėlio k. Vytauto Striogos g. 1, 2, 3 ir 15 nr.", "1, 2, 3 ir 15 nr."),
        ("Šaltupės g. nuo 66 nr. iki 70 nr.", "nuo 66 nr. iki 70 nr."),
        ("Dusetų m. (Užtiltės k.) Vasaknų g. 12, 14, 24, 26, 30", "12, 14, 24, 26, 30"),
        # A part named in words, the street but some houses, the whole street: no numbers.
        ("Vilniaus g. nuo Salos g. iki Vytauto g. sankryžos", ""),
        ("Kauno g. išskyrus nurodytus ketvirtadienį ir pirmadienį", ""),
        ("Dusetų m. (Padustėlio k.) Alyvų g.", ""),
    ],
)
def test_the_houses_a_street_is_written_with(place, listed):
    assert zarasai.tokens(place)[-1].listed == listed


# --- the hash ------------------------------------------------------------------


def test_the_rules_while_the_scan_is_the_one_transcribed(scan):
    file = zarasai.ScheduleFile(
        "household", SCAN_URL, "misriu.pdf", start=date(2026, 10, 22), end=date(2027, 12, 27)
    )
    result = zarasai.parse_file(file, SCAN)
    assert len(result.areas) == 26 and result.warnings == []
    assert {a.kind for a in result.areas} == {"household"}
    for area in result.areas:
        assert date(2026, 10, 22) <= min(area.dates) and max(area.dates) <= date(2027, 12, 27)
        assert {d.weekday() for d in area.dates} == {zarasai.WEEKDAY_NAMES.index(area.weekday)}
    # The scan at another address, with the same bytes: read, with a warning.
    moved = replace(file, url=f"{UPLOADS}2027/01/misriu.pdf")
    assert zarasai.parse_file(moved, SCAN).warnings == [
        f"misriu.pdf: the scan transcribed from {SCAN_URL}, now here"
    ]


def test_a_changed_scan_fails_with_its_new_hash(scan):
    file = zarasai.ScheduleFile(
        "household",
        SCAN_URL,
        "misriu.pdf",
        since=date(2026, 1, 1),
        start=date(2026, 10, 22),
        end=date(2027, 12, 27),
    )
    other = SCAN + b" corrected"
    digest = hashlib.sha256(other).hexdigest()
    message = (
        f"the published scan misriu.pdf changed or is new (hash {digest}); "
        "transcribe it in pipeline/data/rules-zarasu-r-2026-01-01.json"
    )
    with pytest.raises(ValidationError) as error:
        zarasai.parse_file(file, other)
    assert str(error.value) == message


def test_the_committed_transcriptions_have_the_hashes_of_the_published_scans():
    """The scan of 2 March 2026 (3 pages, 1,379,501 bytes), as the page linked it on 22
    November 2026, and the 2027 one of 2 December 2026 (3 pages, 1,429,615 bytes), linked on 4
    December 2026; and the hashes of their images (scan_images: three JPEGs of 1653 x 2338
    pixels each), worked out from those files."""
    assert committed(2026).sha256 == (
        "c62a6642851ca1074b7d0edefe30230b0677bfc5be98da71cb3ed916d1722575"
    )
    assert committed(2026).images_sha256 == (
        "48d31a0884eed980b9a539c3e09d46f7d30adc38bfbfa7e35f929608fc5ef6c7"
    )
    assert committed(2027).sha256 == (
        "4e03c668d4931694d646102c2d43c5a4b95ee49a472e1a14c15b33e8c8aaf4c3"
    )
    assert committed(2027).images_sha256 == (
        "f569b9ac2a99710b08e7afb06c3b867078606bd51e5e53d86fbab993205b3626"
    )


# --- the scan saved again ----------------------------------------------------------

# Stand-ins for the JPEGs of scanned pages: scan_images doesn't decode a JPEG, so any bytes do.
PAGE_1 = b"\xff\xd8\xff\xe0 page 1 " + bytes(range(256)) * 8 + b"\xff\xd9"
PAGE_2 = b"\xff\xd8\xff\xe0 page 2 " + bytes(range(255, -1, -1)) * 8 + b"\xff\xd9"
# A page of gray pixels, stored as it is or packed with Flate.
GRAY = bytes(range(64)) * 64


def pdf(
    pages, version="1.4", rotate=0, producer=None, flate=False, gray=(64, 64), over=b"", annots=b""
):
    """A PDF of `pages`, each a list of images drawn over the whole page: a JPEG's bytes
    (DCTDecode, 1653 x 2338 as the scans), or GRAY (`gray` pixels wide and high, packed with
    Flate if `flate`). The page turned by `rotate`, the PDF's `version` and a `producer` in its
    metadata, as a PDF saved again can differ; `over`, drawn on each page after its images
    (text in Helvetica /F1, lines, boxes), and `annots`, each page's annotations."""
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    def stream(head: bytes, data: bytes) -> bytes:
        return b"<< %s /Length %d >>\nstream\n%s\nendstream" % (head, len(data), data)

    add(b"<< /Type /Catalog /Pages 2 0 R >>")
    add(b"")  # the page tree, filled in below
    kids = []
    for images in pages:
        names, draws = [], []
        for number, image in enumerate(images):
            if image == GRAY:
                data = zlib.compress(image) if flate else image
                head = b"/Width %d /Height %d /ColorSpace /DeviceGray /BitsPerComponent 8" % gray
                head += b" /Filter /FlateDecode" if flate else b""
            else:
                data = image
                head = b"/Width 1653 /Height 2338 /ColorSpace /DeviceGray /BitsPerComponent 8"
                head += b" /Filter /DCTDecode"
            ref = add(stream(b"/Type /XObject /Subtype /Image " + head, data))
            names.append(b"/Im%d %d 0 R" % (number, ref))
            draws.append(b"q 595 0 0 841 0 0 cm /Im%d Do Q" % number)
        contents = add(stream(b"", b"\n".join([*draws, over])))
        font = b"/Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >>"
        page = b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 841] /Rotate %d" % rotate
        page += b" /Resources << /XObject << %s >> %s >> /Contents %d 0 R" % (
            b" ".join(names),
            font,
            contents,
        )
        page += b" /Annots [%s] >>" % annots if annots else b" >>"
        kids.append(add(page))
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
        b" ".join(b"%d 0 R" % k for k in kids),
        len(kids),
    )
    info = add(b"<< /Producer (%s) >>" % producer.encode()) if producer else None
    out = bytearray(b"%%PDF-%s\n" % version.encode())
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    trailer = b"/Size %d /Root 1 0 R" % (len(objects) + 1)
    if info:
        trailer += b" /Info %d 0 R" % info
    out += b"trailer\n<< %s >>\nstartxref\n%d\n%%%%EOF\n" % (trailer, xref)
    return bytes(out)


SCANNED = pdf([[PAGE_1], [PAGE_2]])
# The same scan saved again (as zarasai.lt did in December 2026): PDF 1.6, the pages turned,
# other metadata.
SAVED_AGAIN = pdf([[PAGE_1], [PAGE_2]], version="1.6", rotate=90, producer="another program")


def test_a_scan_saved_again_keeps_the_hash_of_its_images():
    assert SCANNED != SAVED_AGAIN
    assert zarasai.scan_images(SCANNED) == zarasai.scan_images(SAVED_AGAIN) is not None
    # Packed otherwise: the same pixels.
    assert zarasai.scan_images(pdf([[GRAY]])) == zarasai.scan_images(pdf([[GRAY]], flate=True))
    # The same bytes in another size: another picture.
    assert zarasai.scan_images(pdf([[GRAY]])) != zarasai.scan_images(pdf([[GRAY]], gray=(32, 128)))


@pytest.mark.parametrize(
    "other",
    [
        # A byte of an image changed, or another image.
        pdf([[PAGE_1], [PAGE_2.replace(b"page 2", b"page 3")]]),
        pdf([[PAGE_1], [GRAY]]),
        # A page left out, added, moved, or both images on one page.
        pdf([[PAGE_1]]),
        pdf([[PAGE_1], [PAGE_2], [PAGE_2]]),
        pdf([[PAGE_2], [PAGE_1]]),
        pdf([[PAGE_1, PAGE_2]]),
    ],
    ids=["byte", "image", "left out", "added", "moved", "one page"],
)
def test_a_scan_of_other_images_has_another_hash(other):
    assert zarasai.scan_images(other) != zarasai.scan_images(SCANNED)


@pytest.mark.parametrize(
    "content",
    [
        SCAN,
        b"not a PDF",
        pdf([]),
        # A page without an image: not a scan.
        pdf([[]]),
        pdf([[PAGE_1], []]),
        # An image that can't be read: other packing than it says.
        pdf([[GRAY]], flate=True).replace(b"/FlateDecode", b"/ASCII85Decode"),
    ],
    ids=["no PDF", "no PDF either", "no pages", "no image", "a page without", "unreadable"],
)
def test_no_hash_of_images_without_a_scan(content):
    assert zarasai.scan_images(content) is None


@pytest.mark.parametrize(
    "more",
    [
        # A corrected date typed over the scan, a white box over a cell, a line, a comment.
        {"over": b"BT /F1 12 Tf 100 100 Td (8 ir 19) Tj ET"},
        {"over": b"1 1 1 rg 100 100 60 20 re f"},
        {"over": b"0 0 0 RG 100 100 m 200 100 l S"},
        {"annots": b"<< /Type /Annot /Subtype /FreeText /Rect [100 100 200 120] /Contents (19) >>"},
    ],
    ids=["text", "box", "line", "comment"],
)
def test_a_scan_with_more_than_its_images_has_no_hash_of_images(more, scanned):
    """What was transcribed may then be more than the images: such a file is found by its own
    hash only, so the build asks for its transcription."""
    covered = pdf([[PAGE_1], [PAGE_2]], **more)
    assert zarasai.scan_images(covered) is None
    file = zarasai.ScheduleFile(
        "household", SCAN_URL, "misriu.pdf", start=date(2026, 10, 22), end=date(2027, 12, 27)
    )
    with pytest.raises(ValidationError, match=r"changed or is new \(hash [0-9a-f]{64}\);"):
        zarasai.parse_file(file, covered)


def guarding(folder, name, content, **changes):
    """The committed transcription `name` in `folder`, guarding the scan `content`."""
    data = json.loads((zarasai.snapshot.DATA_DIR / name).read_text(encoding="utf-8"))
    data.update(
        sha256=hashlib.sha256(content).hexdigest(),
        imagesSha256=zarasai.scan_images(content),
        **changes,
    )
    (folder / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


@pytest.fixture
def scanned(tmp_path, monkeypatch):
    """The committed transcriptions of 2026's scans, guarding SCANNED (the mixed waste scan,
    at SCAN_URL) and a food waste scan of one page (at FOOD_URL)."""
    folder = tmp_path / "scanned"
    folder.mkdir()
    guarding(folder, "rules-zarasu-r-2026-01-01.json", SCANNED, url=SCAN_URL)
    guarding(folder, "food-zarasu-r-2026-01-01.json", pdf([[PAGE_2]]), url=FOOD_URL)
    monkeypatch.setattr(zarasai, "RULES_DIR", folder)
    return folder


def test_a_scan_saved_again_is_read_by_its_transcription(scanned):
    file = zarasai.ScheduleFile(
        "household", SCAN_URL, "misriu.pdf", start=date(2026, 10, 22), end=date(2027, 12, 27)
    )
    result = zarasai.parse_file(file, SAVED_AGAIN)
    assert result.areas == zarasai.parse_file(file, SCANNED).areas
    assert len(result.areas) == 26 and result.warnings == []
    food = zarasai.parse_file(food_file(), pdf([[PAGE_2]], version="1.6", rotate=90))
    assert len(food.areas) == 4 and food.warnings == []


def test_a_scan_without_a_hash_of_images_is_found_by_its_own(tmp_path, monkeypatch):
    """A scan scan_images gives none for (here a date typed over it) is transcribed with
    "imagesSha256": null, and found by the file's hash alone."""
    typed = pdf([[PAGE_2]], over=b"BT /F1 12 Tf 100 100 Td (8 ir 19) Tj ET")
    folder = tmp_path / "typed"
    folder.mkdir()
    guarding(folder, "food-zarasu-r-2026-01-01.json", typed, url=FOOD_URL)
    monkeypatch.setattr(zarasai, "RULES_DIR", folder)
    food = zarasai.load_food(folder / "food-zarasu-r-2026-01-01.json")
    assert food.images_sha256 is None
    assert set(zarasai.food_transcriptions()) == {hashlib.sha256(typed).hexdigest()}
    assert len(zarasai.parse_file(food_file(), typed).areas) == 4
    # Saved again, it is another file: a new scan, named by its file's hash alone.
    again = pdf([[PAGE_2]], version="1.6", over=b"BT /F1 12 Tf 100 100 Td (8 ir 19) Tj ET")
    with pytest.raises(ValidationError, match=r"changed or is new \(hash [0-9a-f]{64}\);"):
        zarasai.parse_file(food_file(), again)


def test_a_scan_of_other_images_fails_with_both_its_hashes(scanned):
    file = zarasai.ScheduleFile(
        "household",
        SCAN_URL,
        "misriu.pdf",
        since=date(2026, 1, 1),
        start=date(2026, 10, 22),
        end=date(2027, 12, 27),
    )
    other = pdf([[PAGE_1], [PAGE_2.replace(b"page 2", b"page 3")]], version="1.6", rotate=90)
    hashes = f"hash {hashlib.sha256(other).hexdigest()}, images {zarasai.scan_images(other)}"
    with pytest.raises(ValidationError) as error:
        zarasai.parse_file(file, other)
    assert str(error.value) == (
        f"the published scan misriu.pdf changed or is new ({hashes}); "
        "transcribe it in pipeline/data/rules-zarasu-r-2026-01-01.json"
    )
    food = pdf([[PAGE_1]], version="1.6", rotate=90)
    with pytest.raises(ValidationError, match="the food waste scan changed or is new"):
        zarasai.parse_file(food_file(), food)
    # Next year's, in December: left out with the warning, as before.
    left_out = zarasai.parse_file(food_file(started=False), food)
    assert left_out.areas == [] and "transcribe it in" in left_out.warnings[0]


def test_each_scan_is_read_by_its_own_transcription(scan):
    file = zarasai.ScheduleFile(
        "household",
        SCAN_2027_URL,
        "1.-misrios.pdf",
        since=date(2027, 1, 1),
        start=date(2027, 1, 1),
        end=date(2027, 1, 31),
    )
    result = zarasai.parse_file(file, SCAN_2027)
    assert result.warnings == []
    names = [a.name for a in result.areas]
    assert any(n.startswith("Dusetų sen. Dusetų m. (Padustėlio k.) Alyvų g.") for n in names)
    assert all(date(2027, 1, 1) <= d <= date(2027, 1, 31) for a in result.areas for d in a.dates)
    # A window too short for some rules: only those with a date in it give a row.
    one_day = replace(file, start=date(2027, 1, 1), end=date(2027, 1, 1))
    fridays = zarasai.parse_file(one_day, SCAN_2027).areas
    assert {a.weekday for a in fridays} == {"Penktadienis"}
    assert len(fridays) == 3  # the 1st Friday of 2027 is 1 January


# --- food waste ------------------------------------------------------------------

ZARASAI_STREETS = (
    "Zarasų miestas: Aukštaičių g., Aušros g., Aušros skg., Bajorų g., Bažnyčios g., Birutės g., "
    "D. Bukonto g., K. Būgos g., Petro Cvirkos g., Dariaus ir Girėno g., K. Donelaičio g., "
    "K. Donelaičio skg., Griežto g., Juozo Gruodžio g., Jauneikių g., Kauno g., Kauno skg., "
    "Fausto Kiršos g., Malūno g., S. Nėries g., Pakalnės g., Palaukės g., Igno Pašilio g., "
    "E. Pliaterytės g., E. Pliaterytės skg., Pušyno g., Salos g., Savanorių g., Savanorių skg., "
    "Sėlių a., Sinagogos g., Smėlynės g., Statybininkų g., Šaltupės g., Šaltupės skg., "
    "Šiaulių g., P. Širvio g., Taikos g., Turmanto g., Turmanto skg., Valstiečių g., "
    "Vilniaus g., Vytauto g., Vytauto skg., Zarasų g., Žalioji g., Žemaitės g., Žemaitės skg."
)


def committed_food(year):
    return zarasai.load_food(zarasai.RULES_DIR / f"food-zarasu-r-{year}-01-01.json")


def test_the_food_waste_transcriptions():
    """The scan approved on 23 February 2026 and the one approved on 25 November 2026: one
    schedule each, 18 days a year, the same 48 streets of Zarasai; 2027's no longer names
    Užtiltės k."""
    food = committed_food(2026)
    assert (food.url, food.year, len(food.schedules)) == (FOOD_NOW_URL, 2026, 1)
    (schedule,) = food.schedules
    assert schedule.places == (ZARASAI_STREETS, "Dusetų m.", "Dusetų vs.", "Užtiltės k.")
    assert len(ZARASAI_STREETS.split(", ")) == 48
    days = sorted(schedule.dates)
    assert len(days) == 18
    assert days[:6] == [
        date(2026, 1, 12),
        date(2026, 2, 13),
        date(2026, 3, 16),
        date(2026, 4, 13),
        date(2026, 5, 8),
        date(2026, 5, 18),
    ]
    assert days[-3:] == [date(2026, 10, 30), date(2026, 11, 9), date(2026, 12, 11)]
    food_2027 = committed_food(2027)
    assert (food_2027.url, food_2027.year) == (FOOD_2027_NOW_URL, 2027)
    (schedule_2027,) = food_2027.schedules
    assert schedule_2027.places == (ZARASAI_STREETS, "Dusetų m.", "Dusetų vs.")
    days = sorted(schedule_2027.dates)
    assert len(days) == 18
    assert (days[0], days[4], days[5], days[-1]) == (
        date(2027, 1, 12),
        date(2027, 5, 7),
        date(2027, 5, 31),
        date(2027, 12, 10),
    )
    # The hashes of the scans the page linked (the 2026 one of 27 February 2026, 373,373 bytes;
    # 2027's of 2 December 2026, 384,048 bytes) and of their images (one JPEG of 1653 x 2338
    # pixels each), by which they are found: in December 2026 the page linked both saved again
    # (373,282 and 383,956 bytes, PDF 1.6, the page turned), with the same images.
    assert food.sha256 == "25e44b312547783315036b71e55ad206aa80833ea11c16a8400e9477d9943623"
    assert food.images_sha256 == (
        "f359c4dbafb2dc59e652ece7ff716beb062528cfb1fc3684b781c4bacd0b9348"
    )
    assert food_2027.sha256 == "06a114ae7673b411f8119d954d24783818909e232ea936261e91874d5f1e78b7"
    assert food_2027.images_sha256 == (
        "480cf9120a7e0d1a141bdedbf6ae063476bce03ae2b065fabfdbaaf5ef06e777"
    )
    assert set(zarasai.food_transcriptions()) == {
        food.sha256,
        food.images_sha256,
        food_2027.sha256,
        food_2027.images_sha256,
    }


def edited_food(tmp_path, change):
    data = json.loads(
        (zarasai.RULES_DIR / "food-zarasu-r-2026-01-01.json").read_text(encoding="utf-8")
    )
    change(data)
    path = tmp_path / "food.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def _first(change):
    return lambda data: change(data["schedules"][0])


@pytest.mark.parametrize(
    ("change", "error"),
    [
        (lambda d: d.update(title="MIŠRIŲ ATLIEKŲ GRAFIKAS 2026 M."), "not a food waste"),
        (lambda d: d.update(note="?"), "keys"),
        (lambda d: d.update(sha256="25e44b31"), "sha256"),
        (lambda d: d.update(schedules=[]), "not a food waste"),
        (_first(lambda s: s.update(schedule="2 grafikas")), "schedule 1"),
        (_first(lambda s: s.update(note="?")), "keys"),
        (_first(lambda s: s.update(kind="MIŠRIOS ATLIEKOS")), "not food waste"),
        (_first(lambda s: s["months"].reverse()), "months"),
        (_first(lambda s: s["days"].pop()), "months"),
        (_first(lambda s: s["days"].__setitem__(4, "8, 18")), "not days of 2026-05: '8, 18'"),
        (_first(lambda s: s["days"].__setitem__(4, "18 ir 8")), "not days of 2026-05"),
        (_first(lambda s: s["days"].__setitem__(3, "31")), "not days of 2026-04: '31'"),
        (_first(lambda s: s["days"].__setitem__(0, "0")), "not days of 2026-01"),
        (_first(lambda s: s["days"].__setitem__(0, "-")), "not days of 2026-01"),
        # A street with some of its houses, a place of no known form, a settlement twice.
        (_first(lambda s: s["addresses"].append("Zarasų miestas: Kauno g. 5")), "whole street"),
        (_first(lambda s: s["addresses"].append("Zarasų miestas: Prie ežero")), "whole street"),
        (_first(lambda s: s["addresses"].append("Dusetos")), "isn't a settlement"),
        (_first(lambda s: s["addresses"].append("Salako mstl")), "isn't a settlement"),
        (_first(lambda s: s["addresses"].append("Prie ežero.")), "isn't a settlement"),
        (_first(lambda s: s["addresses"].append("Dusetų m.")), "a place named twice"),
        (_first(lambda s: s["addresses"].append("Kraštų k.,  Dusetų vs.")), "one paragraph"),
        (_first(lambda s: s.update(addresses=[])), "no places"),
        (lambda d: d["schedules"].append(d["schedules"][0]), "keys"),
    ],
)
def test_a_food_transcription_of_other_words_fails(tmp_path, change, error):
    with pytest.raises(ValueError, match=error):
        zarasai.load_food(edited_food(tmp_path, change))


def test_two_transcriptions_of_one_food_scan_fail(tmp_path):
    for name in ("food-zarasu-r-2026-01-01.json", "food-zarasu-r-2026-01-01-again.json"):
        (tmp_path / name).write_bytes(
            (zarasai.RULES_DIR / "food-zarasu-r-2026-01-01.json").read_bytes()
        )
    with pytest.raises(ValueError, match="a second transcription of"):
        zarasai.food_transcriptions(sorted(tmp_path.iterdir()))
    # A second schedule: numbered in order, and none of its places another's.
    data = json.loads((tmp_path / "food-zarasu-r-2026-01-01.json").read_text(encoding="utf-8"))
    second = dict(data["schedules"][0], schedule="2 grafikas", addresses=["Kraštų k."])
    data["schedules"].append(second)
    path = tmp_path / "food-zarasu-r-2026-01-01.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert [s.places for s in zarasai.load_food(path).schedules][1] == ("Kraštų k.",)
    # A place in both schedules: which is its?
    data["schedules"][1]["addresses"] = ["Kraštų k., Dusetų vs."]
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="'2 grafikas': no places, or a place named twice"):
        zarasai.load_food(path)


def food_file(**changes):
    file = zarasai.ScheduleFile("food", FOOD_URL, "skmbt_c22426022714140.pdf")
    return replace(file, **{"since": date(2026, 1, 1), **changes})


def test_food_waste_rows_while_the_scan_is_the_one_transcribed(scan):
    result = zarasai.parse_file(food_file(), FOOD)
    assert result.warnings == []
    assert [(a.kind, a.name) for a in result.areas] == [
        ("food", ZARASAI_STREETS),
        ("food", "Dusetų m."),
        ("food", "Dusetų vs."),
        ("food", "Užtiltės k."),
    ]
    assert all(len(a.dates) == 18 and a.provider == "zarasai" for a in result.areas)
    # On several weekdays: no weekday of its own.
    assert {a.weekday for a in result.areas} == {None}
    # Until the day before the next scan applies.
    half = zarasai.parse_file(food_file(until=date(2026, 6, 30)), FOOD)
    assert {max(a.dates) for a in half.areas} == {date(2026, 6, 30)}
    # From the day the link names (a correction linked from 10 May): not 8 May's.
    may = zarasai.parse_file(food_file(since=date(2026, 5, 10)), FOOD)
    assert {min(a.dates) for a in may.areas} == {date(2026, 5, 18)}
    # One date left: its weekday (11 December 2026, a Friday).
    december = zarasai.parse_file(food_file(since=date(2026, 12, 1)), FOOD)
    assert {(len(a.dates), a.weekday) for a in december.areas} == {(1, "Penktadienis")}
    # None left: no rows rather than rows without dates.
    assert zarasai.parse_file(food_file(since=date(2026, 12, 12)), FOOD).areas == []
    # The scan at another address, with the same bytes: read, with a warning.
    moved = zarasai.parse_file(food_file(url=f"{UPLOADS}2027/01/m.pdf"), FOOD)
    assert len(moved.areas) == 4
    assert moved.warnings == [
        f"skmbt_c22426022714140.pdf: the scan transcribed from {FOOD_URL}, now here"
    ]


def test_a_changed_food_scan_in_force_fails_the_build(scan):
    """As the mixed waste scan's: the workflow keeps yesterday's folder (its food waste dates)
    rather than publish the place without them until the scan is transcribed."""
    other = FOOD + b" corrected"
    digest = hashlib.sha256(other).hexdigest()
    problem = (
        f"skmbt_c22426022714140.pdf: the food waste scan changed or is new (hash {digest}); "
        "transcribe it in pipeline/data/food-zarasu-r-2026-01-01.json"
    )
    with pytest.raises(ValidationError, match=re.escape(problem)):
        zarasai.parse_file(food_file(), other)
    # A transcription of another year than the link says: the same.
    with pytest.raises(ValidationError, match="a food waste schedule of 2026, its link says 2027"):
        zarasai.parse_file(food_file(since=date(2027, 1, 1)), FOOD)


def test_a_changed_food_scan_of_next_year_leaves_its_food_waste_out_with_a_warning(scan):
    """Next year's scan, posted in December: this year's rows and the other kinds are built,
    and the warning is new to monitoring (ScheduleDataNewWarnings) until it is transcribed;
    from 1 January it fails the build (above)."""
    other = FOOD + b" corrected"
    digest = hashlib.sha256(other).hexdigest()
    result = zarasai.parse_file(food_file(started=False), other)
    assert result.areas == []
    assert result.warnings == [
        f"skmbt_c22426022714140.pdf: the food waste scan changed or is new (hash {digest}); "
        "transcribe it in pipeline/data/food-zarasu-r-2026-01-01.json; its food waste is left out"
    ]
    again = zarasai.parse_file(food_file(started=False), FOOD + b" again").warnings[0]
    assert status.normalise(result.warnings[0]) != status.normalise(again)
    wrong = zarasai.parse_file(food_file(since=date(2027, 1, 1), started=False), FOOD)
    assert wrong.areas == []
    assert wrong.warnings == [
        "skmbt_c22426022714140.pdf: a food waste schedule of 2026, its link says 2027-01-01; "
        "its food waste is left out"
    ]


def test_a_page_without_food_waste_fails(scan, monkeypatch):
    def without_food(url, timeout=0):
        page = serve(url)
        if url == zarasai.PAGE_URL:
            return page.replace(b"Maisto atliekos", b"Kitos atliekos")
        return page

    monkeypatch.setattr(zarasai.http, "get", without_food)
    with pytest.raises(ValidationError, match="no food waste schedule on the page"):
        zarasai.download(TODAY, 31)


def test_a_changed_food_scan_in_force_stops_the_build(scan, monkeypatch):
    monkeypatch.setattr(
        zarasai.http, "get", lambda url, timeout=0: FOOD + b"!" if url == FOOD_URL else serve(url)
    )
    files, _ = zarasai.download(TODAY, 31)
    with pytest.raises(ValidationError, match="the food waste scan changed or is new"):
        build_dataset(files, REGISTRY, TODAY, 31, zarasai.SOURCE)


def test_a_changed_food_scan_of_next_year_keeps_this_years_food_waste(scan, monkeypatch):
    """As on 4 December 2026, with 2027's food waste scan replaced: 2026's rows (to 11
    December) and the other kinds are built, with the warning."""

    def changed(url, timeout=0):
        return FOOD_2027 + b"!" if url == FOOD_2027_URL else serve_both(url)

    monkeypatch.setattr(zarasai.http, "get", changed)
    day = date(2026, 12, 4)
    files, warnings = zarasai.download(day, 31)
    data, more = build_dataset(files, REGISTRY, day, 31, zarasai.SOURCE)
    assert {a["kind"] for a in data["areas"]} == {"household", "packaging", "glass", "food"}
    food = [a for a in data["areas"] if a["kind"] == "food"]
    assert len(food) == 4 and {a["dates"][-1] for a in food} == {"2026-12-11"}
    assert len([w for w in warnings + more if "2.-maisto.pdf: the food waste scan" in w]) == 1


# --- packaging -------------------------------------------------------------------


def packaging_file():
    return page_files()[1]


def test_packaging_and_glass():
    result = zarasai.parse_file(packaging_file(), fixture("zarasai/pakuotes-2026.pdf"))
    assert result.warnings == []
    packaging = [a for a in result.areas if a.kind == "packaging"]
    glass = [a for a in result.areas if a.kind == "glass"]
    assert len(packaging) == len(glass) == 6
    first = packaging[0]
    assert first.name.startswith("Zarasų miestas: Aukštaičių g., Bajorų g.")
    assert first.name.endswith("Kaimai: Dimitriškių k., Štadvilių k., Sniegiškių k., Gružtų k.")
    assert sorted(first.dates)[:3] == [date(2026, 1, 19), date(2026, 2, 20), date(2026, 3, 20)]
    assert len(first.dates) == 12
    # Glass four times a year ("-" the other months), on packaging days.
    assert sorted(glass[0].dates) == [
        date(2026, 3, 20),
        date(2026, 6, 19),
        date(2026, 9, 18),
        date(2026, 12, 18),
    ]
    assert all(g.dates <= p.dates for p, g in zip(packaging, glass, strict=True))
    assert packaging[5].name.startswith("Kaimai ir miesteliai: Julijanavos k.")
    assert max(packaging[5].dates) == date(2026, 12, 30)


def test_packaging_and_glass_of_2027():
    files = zarasai.find_files(fixture("zarasai/page-2026-12-04.html").decode("utf-8"))
    file = files[3]
    result = zarasai.parse_file(file, fixture("zarasai/pakuotes-2027.pdf"))
    assert result.warnings == []
    assert [a.kind for a in result.areas] == ["packaging", "glass"] * 6
    assert all(d.year == 2027 for a in result.areas for d in a.dates)
    assert sorted(result.areas[0].dates)[:2] == [date(2027, 1, 20), date(2027, 2, 19)]
    # Until the day before the next file of its kind starts: none after that.
    half = zarasai.parse_file(
        replace(file, until=date(2027, 6, 30)), fixture("zarasai/pakuotes-2027.pdf")
    )
    assert max(d for a in half.areas for d in a.dates) <= date(2027, 6, 30)
    assert len(half.areas[0].dates) == 6


def test_a_packaging_file_of_another_year_than_its_link_fails():
    file = replace(packaging_file(), since=date(2027, 1, 1))
    with pytest.raises(ValueError, match="a schedule of 2026, its link says from 2027-01-01"):
        zarasai.parse_file(file, fixture("zarasai/pakuotes-2026.pdf"))


def test_packaging_rows_out_of_order_fail():
    def rows(*cells):
        return [list(c) + [None] * (13 - len(c)) for c in cells]

    months = ["mėnuo", *"sausis vasaris kovas balandis gegužė birželis liepa".split()]
    months += "rugpjūtis rugsėjis spalis lapkritis gruodis".split()
    days = ["diena", *[str(n) for n in range(10, 22)]]
    blue = ["1 grafikas", "Mėlynas konteineris pakuočių (popieriaus, plastiko ir metalo) atliekoms"]
    green = ["Žalias konteineris stiklo atliekoms"]
    good = rows(blue, months, days, green, months, ["diena", *["-"] * 12], ["adresas", "Kaimai: x"])
    assert len(zarasai._schedules(good, 2026, "x.pdf")) == 1
    with pytest.raises(ValueError, match="expected kind"):
        zarasai._schedules(rows(blue, months, days, blue[1:], months, days), 2026, "x.pdf")
    with pytest.raises(ValueError, match="not a day of 2026-02"):
        zarasai._schedules(rows(blue, months, ["diena", "1", "30", *days[3:]]), 2026, "x.pdf")
    with pytest.raises(ValueError, match="not a day of 2026-01: '-'"):
        zarasai._schedules(rows(blue, months, ["diena", "-", *days[2:]]), 2026, "x.pdf")
    with pytest.raises(ValueError, match="the last without its addresses"):
        zarasai._schedules(good[:-1], 2026, "x.pdf")
    with pytest.raises(ValueError, match="'2 grafikas' after 0 schedules"):
        zarasai._schedules(rows(["2 grafikas", blue[1]]), 2026, "x.pdf")


# --- the places ------------------------------------------------------------------


def test_counts(part):
    data, _ = part
    stats = data["matching"]
    assert stats["locations"] == 762
    assert stats["household.single"] + stats["household.byStreet"] == 291
    assert stats["household.ambiguous"] == 6
    assert stats["packaging.single"] + stats["packaging.byStreet"] == 64
    assert {k: sum(a["kind"] == k for a in data["areas"]) for k in zarasai.PROVIDER.kinds} == {
        "household": 26,
        "packaging": 6,
        "glass": 6,
        "food": 4,
    }
    assert stats["food.single"] == 4 and "food.byStreet" not in stats


def test_food_waste_places(part):
    """The streets of Zarasai and the settlements the scan names; no other place (the page:
    the food waste fee is part of the charge in Zarasų m., Dusetų m. and Užtiltės k.)."""
    data, _ = part
    zarasai_town = rows_of(data, "Zarasai", "food")
    assert [r["name"] for r in zarasai_town] == [ZARASAI_STREETS]
    assert zarasai_town[0]["dates"] == ["2026-10-30", "2026-11-09", "2026-12-11"]
    # The scan names the town's streets of individual houses, one route: the whole town has it
    # (locations.resolve, simplify), as the app would offer it on any street (rowsFor).
    for street in ("Kauno g.", "Draugystės g."):
        assert offered(data, "Zarasai", street, "food") == zarasai_town
    for name, kind_of_place, row_name in (
        ("Dusetos", "m.", "Dusetų m."),
        ("Dusetos", "vs.", "Dusetų vs."),
        ("Užtiltė", "k.", "Užtiltės k."),
    ):
        rows = rows_of(data, name, "food", kind_of_place=kind_of_place)
        assert [(r["name"], r["dates"]) for r in rows] == [(row_name, zarasai_town[0]["dates"])]
    with_food = sorted(
        f"{loc['name']} {loc['type']}"
        for loc in data["locations"]
        if "food" in loc.get("schedule", {})
    )
    assert with_food == ["Dusetos m.", "Dusetos vs.", "Užtiltė k.", "Zarasai m."]


def test_acceptance_examples(part):
    data, _ = part
    # Salakas: the first Wednesday of the month ("PIRMAS MĖN. TREČIADIENIS").
    salakas = dates_of(data, "Salakas")
    assert (salakas[0], salakas[-1], len(salakas)) == ("2026-11-04", "2027-12-01", 14)
    # Dusetos: the first and third Wednesdays, the whole town.
    dusetos = dates_of(data, "Dusetos", kind_of_place="m.")
    assert dusetos[:4] == ["2026-11-04", "2026-11-18", "2026-12-02", "2026-12-16"]
    assert dusetos[-1] == "2027-12-15"
    assert starting(rows_of(data, "Dusetos", kind_of_place="m."), DUSETOS)
    # Its packaging and glass.
    glass = rows_of(data, "Dusetos", "glass", kind_of_place="m.")
    assert starting(glass, "Kaimai ir miesteliai: Rokėnų k., Dusetų m.")
    assert glass[0]["dates"] == ["2026-12-22"]


def test_the_streets_of_zarasai(part):
    data, _ = part
    assert starting(rows_of(data, "Zarasai", street="Statybininkų g."), MONDAY_TOWN)
    # Some houses of a street are that street: Aušros g. 7, 8, 10, ... on Tuesdays.
    assert starting(rows_of(data, "Zarasai", street="Aušros g."), TUESDAY_TOWN)
    # A street of several routes asks.
    kauno = rows_of(data, "Zarasai", street="Kauno g.")
    assert starting(kauno, MONDAY_TOWN, THURSDAY_TOWN_2, FRIDAY_TOWN)
    vilniaus = rows_of(data, "Zarasai", street="Vilniaus g.")
    assert starting(vilniaus, THURSDAY_TOWN_1, FRIDAY_TOWN)
    # "Žaliosios g." is Žalioji g.
    assert starting(rows_of(data, "Zarasai", street="Žalioji g."), THURSDAY_TOWN_2)
    # A street no route names is left to the app: not "no pickup".
    streets = place(data, "Zarasai")["schedule"]["household"]["streets"]
    labels = dict(place(data, "Zarasai")["streets"])
    unnamed = sorted(label for key, label in labels.items() if key not in streets)
    assert unnamed == [
        "Bijūnų g.",
        "Dariaus ir Girėno skg.",
        "Draugystės g.",
        "E. Pliaterytės skg.",
        "Gėlių g.",
        "Jauneikių skg.",
        "Kalno g.",
        "Naujakurių g.",
        "P. Širvio g.",
        "Rožių g.",
        "S. Nėries g.",
        "Salos g.",
        "Savanorių skg.",
        "Sėlių a.",
        "Vytauto skg.",
        "Šilo g.",
    ]
    assert all(streets.values())
    # Packaging names Zarasai's streets too.
    packaging = rows_of(data, "Zarasai", "packaging", street="S. Nėries g.")
    assert starting(packaging, "Zarasų miestas: Aukštaičių g., Bajorų g.")


def test_the_streets_of_villages(part):
    data, _ = part
    # "Užtiltės k. Vasaknų g. 12, 14, 24, 26, 30": one more choice for that street.
    assert starting(rows_of(data, "Užtiltė"), FIRST_WEDNESDAY)
    vasaknu = rows_of(data, "Užtiltė", street="Vasaknų g.")
    assert starting(vasaknu, FIRST_WEDNESDAY, LAST_WEDNESDAY)
    # "Padustėlio k. Alyvų g., Beržų g., ...": those streets, whatever the town has.
    assert starting(rows_of(data, "Padustėlis", street="Beržų g."), THIRD_WEDNESDAY)
    striogos = rows_of(data, "Padustėlis", street="Vytauto Striogos g.")
    assert starting(striogos, FIRST_WEDNESDAY, THIRD_WEDNESDAY)
    # A street after a comma, of the village before it: Pasartės g. 1, 3, 5 of Didžiadvaris.
    assert starting(rows_of(data, "Didžiadvaris"), FIRST_WEDNESDAY)
    pasartes = rows_of(data, "Didžiadvaris", street="Pasartės g.")
    assert starting(pasartes, FIRST_WEDNESDAY, SECOND_WEDNESDAY)
    # Or of the village after it: "Kloviškių k., Senųjų Baibių g., Baibių k.".
    assert starting(rows_of(data, "Baibiai"), "Salako sen. Murliškių k.")
    baibiu = rows_of(data, "Baibiai", street="Senųjų Baibių g.")
    assert starting(baibiu, "Turmanto sen. Ilgiškės k. 2,")
    # "Magutiškių vs., Statybininkų g.": the farmstead, and a street of the town.
    assert starting(rows_of(data, "Magutiškės"), MONDAY_TOWN)


def test_houses_of_a_village_without_streets_ask(part):
    data, _ = part
    # "Jakunčių k. 1, 2, 3, 4, 6, 7" and "Jakunčių k. 8, 9, 10": the register has no streets.
    jakunciai = rows_of(data, "Jakunčiai")
    assert starting(jakunciai, "Dusetų sen. Antalieptės mstl.", THIRD_WEDNESDAY)


def test_names_written_otherwise(part):
    data, _ = part
    turmantas = "Turmanto sen. Turmanto mstl., Kimbartiškių k."
    # Aliases: "Bartkiškių k." for Bartkiškė I, "Boleslavovos k." for Boleslovava.
    assert starting(rows_of(data, "Bartkiškė I"), turmantas)
    assert starting(rows_of(data, "Boleslovava"), "Imbrado sen. Zablatiškių k.")
    # "Galiniškių II k." under Turmanto sen.: Zarasų sen.'s, the only one of that name.
    assert starting(rows_of(data, "Galiniškės II"), turmantas)
    # "Antazavės mstl.": Antazavė is a village in the register.
    assert starting(rows_of(data, "Antazavė"), "Imbrado sen. Avilių mstl.")
    # "Avilių.mstl." in the packaging file.
    aviliai = rows_of(data, "Aviliai", "packaging", kind_of_place="mstl.")
    assert starting(aviliai, "Kaimai ir miesteliai: Julijanavos k.")


@pytest.mark.parametrize(
    ("places", "settlements"),
    [
        # A street neither settlement has is reported; the other streets stay.
        (
            "Dusetų m. (Padustėlio k.) Alyvų g., Nebūtų g., Kraštų k.",
            {"Dusetos": ["Alyvų"], "Kraštai": None},
        ),
        # Never the whole settlement in brackets, nor the whole one before it.
        ("Dusetų m. (Užtiltės k.) Nebūtų g. 12, 14, Kraštų k.", {"Kraštai": None}),
    ],
)
def test_a_settlement_in_brackets_is_only_its_streets(places, settlements):
    reader = zarasai.Routes(zarasai.Index(REGISTRY), zarasai.PROVIDER, {})
    area = zarasai.Area("household", f"Dusetų sen. {places}", zarasai.LABEL, dates=set())
    clauses, _ = reader.clauses(area)
    found = {}
    for settlement, clause in clauses:
        streets = sorted(
            name
            for code in clause.streets or []
            for name in [next(x.name for x in settlement.streets if f"s{x.code}" == code)]
        )
        found[settlement.name] = streets or None
    assert found == settlements
    assert any("Nebūtų g." in u for u in reader.unknown)


@pytest.mark.parametrize(
    ("places", "settlements"),
    [
        # Užtiltė has Vasaknų g. 10-30, Dusetos 2-8.
        ("Dusetų m. (Užtiltės k.) Vasaknų g. 12, 14, 24, 26, 30", {"Užtiltė": ["Vasaknų"]}),
        # Dusetos has Vytauto Striogos g. 1-45, Padustėlis 14, 16 and 47.
        (
            "Dusetų m. (Padustėlio k.) Vytauto Striogos g. 1, 2, 3, 4, 5, 7, 9, 11 ir 15 nr.",
            {"Dusetos": ["Vytauto Striogos"]},
        ),
        # A range is every number in it; letters are left out ("16A" ~ 16).
        (
            "Dusetų m. (Padustėlio k.) Vytauto Striogos g. nuo 46 nr. iki 48 nr.",
            {"Padustėlis": ["Vytauto Striogos"]},
        ),
        ("Dusetų m. (Padustėlio k.) Vytauto Striogos g. 16A", {"Padustėlis": ["Vytauto Striogos"]}),
        (
            "Dusetų m. (Padustėlio k.) Vytauto Striogos g. 6, 8 nr. ir nuo 17 nr. iki 47 nr.",
            {"Dusetos": ["Vytauto Striogos"], "Padustėlis": ["Vytauto Striogos"]},
        ),
        # The list of the pair's streets goes on.
        (
            "Dusetų m. (Užtiltės k.) Alyvų g., Vasaknų g. 2, 4, Kraštų k.",
            {"Dusetos": ["Alyvų", "Vasaknų"], "Kraštai": None},
        ),
        # Houses neither has, and a street without houses: both, as a choice.
        (
            "Dusetų m. (Užtiltės k.) Vasaknų g. 40, 42",
            {"Dusetos": ["Vasaknų"], "Užtiltė": ["Vasaknų"]},
        ),
        ("Dusetų m. (Užtiltės k.) Vasaknų g.", {"Dusetos": ["Vasaknų"], "Užtiltė": ["Vasaknų"]}),
    ],
)
def test_a_street_with_its_houses_goes_where_the_houses_are(places, settlements):
    """A street of a settlement in brackets and the one before it, written with some of its
    houses, goes to those of the two whose address points have one of the houses."""
    reader = zarasai.Routes(zarasai.Index(REGISTRY), zarasai.PROVIDER, {})
    area = zarasai.Area("household", f"Dusetų sen. {places}", zarasai.LABEL, dates=set())
    clauses, _ = reader.clauses(area)
    found: dict[str, list[str] | None] = {}
    for settlement, clause in clauses:
        names = {f"s{x.code}": x.name for x in settlement.streets}
        streets = [names[code] for code in clause.streets or []]
        if streets:
            found[settlement.name] = sorted((found.get(settlement.name) or []) + streets)
        else:
            found.setdefault(settlement.name, None)
    assert found == settlements
    assert reader.unknown == []


@pytest.mark.parametrize(
    ("text", "numbers"),
    [
        ("12, 14, 24, 26, 30", {12, 14, 24, 26, 30}),
        ("1, 2, 3 ir 15 nr.", {1, 2, 3, 15}),
        ("6, 8 nr. ir nuo 17 nr. iki 20 nr.", {6, 8, 17, 18, 19, 20}),
        ("nuo 66 nr. iki 70 nr.", {66, 67, 68, 69, 70}),
        ("15,16.", {15, 16}),
        ("10A, 7", {10, 7}),
    ],
)
def test_listed_numbers(text, numbers):
    assert zarasai.listed_numbers(text) == numbers


def test_house_numbers_without_letters_or_flats(tmp_path):
    path = tmp_path / "points.json"
    points = [[1, 2, "18A", 0, 0], [1, 2, "3-1", 0, 0], [1, 2, "5", 0, 0], [1, 0, "7", 0, 0]]
    path.write_text(json.dumps({"takenAt": "2026-12-01", "points": points}), encoding="utf-8")
    assert zarasai.house_numbers(path) == {(1, 2): frozenset({18, 3, 5})}


def test_a_packaging_village_of_a_name_several_elderships_have(part):
    """The packaging file names no elderships: its "Sniegiškių k.", with Dimitriškės, Štadviliai
    and Gružtai, is Zarasų sen.'s, not Dusetų sen.'s or Salako sen.'s."""
    data, _ = part
    town = "Zarasų miestas: Aukštaičių g., Bajorų g."
    assert starting(rows_of(data, "Sniegiškės", "packaging", district="Zarasų"), town)
    for other in ("Dusetų", "Salako"):
        assert "packaging" not in place(data, "Sniegiškės", other).get("schedule", {})


def test_warnings(part):
    _, warnings = part
    assert warnings == [
        "not a settlement or a street: household: Zarasų sen.: Sarokiškio k.",
        "not a settlement or a street: household: Padustėlio k.: Alyvų g.",
        "not a settlement or a street: household: Padustėlio k.: Pušų g.",
        "not a settlement or a street: household: Padustėlio k.: Šilo g.",
        "not a settlement or a street: household: Dusetų sen.: Piliakalnio k.",
        "not a settlement or a street: household: Zarasų sen.: Liepkalnio k.",
    ]


def test_mixed_waste_never_runs_out(part):
    data, _ = part
    coverage = data["coverage"]
    assert coverage["household"]["to"] == "2027-12-27"
    assert coverage["packaging"]["to"] == "2026-12-30"


# --- next year's files -----------------------------------------------------------------


def built(day, monkeypatch):
    """The part as on `day`, from the page of 4 December 2026 (2026's files and 2027's)."""
    monkeypatch.setattr(zarasai.http, "get", serve_both)
    files, warnings = zarasai.download(day, 31)
    data, more = build_dataset(files, REGISTRY, day, 31, zarasai.SOURCE)
    return files, data, warnings + more


def test_until_new_year_next_years_routes_continue_this_years(scan, monkeypatch):
    """In December, a 2027 route that covers the places of one 2026 route (or those and more)
    gives it its dates; the others wait for 2027, with a warning."""
    files, data, warnings = built(date(2026, 12, 4), monkeypatch)
    assert len(files) == 6
    # The same route both years: Dusetos, the first and third Wednesdays, into 2028.
    dusetos = dates_of(data, "Dusetos", kind_of_place="m.")
    assert (dusetos[0], dusetos[-1]) == ("2026-11-04", "2028-01-05")
    assert "2027-01-06" in dusetos
    # A route that gained a place (Salaviškis) goes on too, from its first 2027 pickup on 1
    # January (its reminder is due on 31 December); Salaviškis itself waits for 2027.
    bikunai = dates_of(data, "Bikūnai")
    assert {"2026-12-04", "2027-01-01", "2027-12-03"} <= set(bikunai)
    assert "household" not in place(data, "Salaviškis", "Imbrado").get("schedule", {})
    # The last Wednesday's: Užtiltė's Vasaknų g. both years ("Dusetų m. (Užtiltės k.) Vasaknų
    # g. 12, 14, ..." in 2027, the houses being Užtiltė's), so it goes on into 2027.
    vasaknos = dates_of(data, "Vasaknos")
    assert (vasaknos[0], vasaknos[-1]) == ("2026-11-25", "2027-12-29")
    # Packaging and glass: the same; the Rokėnai route gained Gipėnai and goes on too.
    rokenai = rows_of(data, "Rokėnai", "packaging")
    assert starting(rokenai, "Kaimai ir miesteliai: Rokėnų k., Dusetų m.")
    assert {"2026-12-22", "2027-01-21", "2027-12-22"} <= set(rokenai[0]["dates"])
    first = rows_of(data, "Zarasai", "packaging", street="S. Nėries g.")
    assert first[0]["dates"][-1] == "2027-12-20"
    combined = [w for w in warnings if "route" in w and w.startswith("household")]
    assert len([w for w in combined if "doesn't match one 2026 route" in w]) == 2
    assert len([w for w in combined if "has no dates for 2027" in w]) == 2
    assert not [w for w in warnings if "Bikūnų k." in w or "Rokėnų k." in w]
    # A route with some houses of a street goes on when 2027's lists the same houses: Imbrado
    # sen.'s, with "Kiviškių k. Suvieko kel. 21, 22" both years, gained Knipiškės.
    assert not [w for w in combined if "Zablatiškių k." in w]
    julijanava = dates_of(data, "Julijanava", district="Imbrado")
    assert {"2026-12-15", "2027-01-19", "2027-12-21"} <= set(julijanava)
    assert data["coverage"]["packaging"]["to"] == "2027-12-28"
    # Food waste: each place 2027's scan names again gets its 2027 dates now (Zarasai's streets,
    # Dusetų m., Dusetų vs.); Užtiltės k., which it no longer names, keeps 2026's.
    town = dates_of(data, "Zarasai", "food")
    assert (town[0], town[1], town[2], town[-1]) == (
        "2026-11-09",
        "2026-12-11",
        "2027-01-12",
        "2027-12-10",
    )
    assert len(town) == 20
    for name, kind_of_place in (("Dusetos", "m."), ("Dusetos", "vs.")):
        assert dates_of(data, name, "food", kind_of_place=kind_of_place) == town
    assert dates_of(data, "Užtiltė", "food") == ["2026-11-09", "2026-12-11"]
    assert [w for w in warnings if w.startswith("food")] == [
        "food: the 2026 route 'Užtiltės k.' has no dates for 2027"
    ]
    assert data["coverage"]["food"] == {"from": "2026-11-09", "to": "2027-12-10"}


def test_from_new_year_the_2027_routes(scan, monkeypatch):
    files, data, warnings = built(date(2027, 1, 5), monkeypatch)
    # 2026's files are read until a month after they ended; their routes don't take part.
    assert len(files) == 6
    assert all(d >= "2027-01-01" for a in data["areas"] for d in a["dates"])
    # Dusetos' streets that were Padustėlis' ("Dusetų m. (Padustėlio k.) Alyvų g., ..."):
    # those streets; some houses of a street, one more choice next to the town's route.
    town = {"kind_of_place": "m."}
    assert starting(rows_of(data, "Dusetos", street="Alyvų g.", **town), THIRD_WEDNESDAY_2027)
    striogos = rows_of(data, "Dusetos", street="Vytauto Striogos g.", **town)
    assert DUSETOS in [r["name"] for r in striogos]
    assert starting([r for r in striogos if r["name"] != DUSETOS], *DUSETOS_PARTS[:2])
    # "Dusetų m. (Užtiltės k.) Vasaknų g. 12, 14, 24, 26, 30": the houses of Užtiltė's
    # Vasaknų g. (10-30); Dusetos' (2-8) keeps the town's route.
    assert starting(offered(data, "Dusetos", "Vasaknų g.", **town), DUSETOS)
    # The other streets of the town keep its route.
    schedule = place(data, "Dusetos", **town)["schedule"]["household"]
    assert row(data, schedule["area"])["name"] == DUSETOS
    assert sorted(
        dict(place(data, "Dusetos", **town)["streets"])[k] for k in schedule["streets"]
    ) == [
        "Alyvų g.",
        "Beržų g.",
        "Gasių g.",
        "Pušų g.",
        "Upės g.",
        "Vytauto Striogos g.",
        "Šilo g.",
    ]
    # And the villages keep those of their streets the register still has: Padustėlis' are
    # all in the third Wednesday's list, Vytauto Striogos g. (14, 16, 47) by "nuo 17 nr. iki
    # 47 nr."; the first Wednesday's houses (1, 2, ... 15) are all Dusetos'.
    for street in ("Pievų g.", "Vytauto Striogos g."):
        assert starting(offered(data, "Padustėlis", street), THIRD_WEDNESDAY_2027), street
    vasaknu = offered(data, "Užtiltė", "Vasaknų g.")
    assert starting(vasaknu, FIRST_WEDNESDAY_2027, LAST_WEDNESDAY_2027)
    # Places 2027 adds, and Gipėnai's packaging ("Rokėnų k.,Gipėnų k.").
    assert dates_of(data, "Kraštai", district="Dusetų")[0] == "2027-01-27"
    for name, eldership in (
        ("Knipiškės", "Imbrado"),
        ("Salaviškis", "Imbrado"),
        ("Zokoriai", "Salako"),
        ("Navikai", "Salako"),
        ("Gudėniškė", "Salako"),
        ("Mikalavas", "Turmanto"),
    ):
        assert "household" in place(data, name, eldership)["schedule"], name
    gipenai = rows_of(data, "Gipėnai", "packaging", district="Dusetų")
    assert starting(gipenai, "Kaimai ir miesteliai: Rokėnų k.,Gipėnų k.")
    assert gipenai[0]["dates"][0] == "2027-01-21"
    assert data["matching"]["household.single"] + data["matching"]["household.byStreet"] == 298
    # Food waste: 2027's places only.
    with_food = sorted(
        f"{loc['name']} {loc['type']}"
        for loc in data["locations"]
        if "food" in loc.get("schedule", {})
    )
    assert with_food == ["Dusetos m.", "Dusetos vs.", "Zarasai m."]
    assert dates_of(data, "Dusetos", "food", kind_of_place="m.")[0] == "2027-01-12"
    assert warnings == [
        "not a settlement or a street: household: Zarasų sen.: Sarokiškio k.",
        "not a settlement or a street: household: Dusetų sen.: Piliakalnio k.",
        "not a settlement or a street: household: Zarasų sen.: Liepkalnio k.",
    ]


def test_a_month_after_new_year_2026s_files_are_left_out(scan, monkeypatch):
    files, data, _ = built(date(2027, 2, 1), monkeypatch)
    assert [f.url for f, _ in files] == [SCAN_2027_URL, PACKAGING_2027_URL, FOOD_2027_URL]
    assert dates_of(data, "Kraštai", district="Dusetų")[0] == "2027-01-27"


def test_the_copy_of_the_page_of_both_years(scan, tmp_path, monkeypatch):
    monkeypatch.setattr(zarasai.http, "get", serve_both)
    copy = tmp_path / "copy"
    assert zarasai.save_copy(copy, date(2026, 12, 4))
    index = json.loads((copy / "copy.json").read_text(encoding="utf-8"))
    urls = (SCAN_URL, SCAN_2027_URL, PACKAGING_URL, PACKAGING_2027_URL, FOOD_URL, FOOD_2027_URL)
    assert index["files"] == [url.rsplit("/", 1)[1] for url in urls]
    # A month after new year, the copy keeps only 2027's.
    assert zarasai.save_copy(copy, date(2027, 2, 1))
    index = json.loads((copy / "copy.json").read_text(encoding="utf-8"))
    assert index["files"] == ["1.-misrios.pdf", "grafikaspakuotes_2027nr.2.pdf", "2.-maisto.pdf"]


# --- the published folder --------------------------------------------------------


def test_published_folder_and_its_metrics(part, tmp_path):
    data, warnings = part
    dataset = merge_parts(
        [(zarasai.PROVIDER, {**data, "warnings": len(warnings)})], zarasai.PAGE_URL
    )
    assert [p["id"] for p in dataset["providers"]] == ["zarasai"]
    assert all(a["provider"] == "zarasai" for a in dataset["areas"])
    folder = tmp_path / "zarasu-r"
    folder.mkdir()
    (folder / "schedule.json").write_text(json.dumps(dataset), encoding="utf-8")
    (folder / "addresses.json").write_text("{}", encoding="utf-8")
    assert status.main(["--site", str(tmp_path)]) == 0
    text = (tmp_path / "metrics.txt").read_text(encoding="utf-8")
    # 297 with mixed waste, and Kukuliškiai and Suvėnai with packaging only.
    assert 'siuksliaveze_data_places{source="zarasai"} 299' in text
    assert 'siuksliaveze_data_areas{source="zarasai",kind="household"} 26' in text
    assert 'siuksliaveze_data_warnings{source="zarasai"} 6' in text
    last = 'siuksliaveze_data_last_date_timestamp_seconds{source="zarasai",kind="household"} '
    assert f"{last}1829865600" in text  # 2027-12-27
    assert 'siuksliaveze_data_areas{source="zarasai",kind="food"} 4' in text
    last_food = 'siuksliaveze_data_last_date_timestamp_seconds{source="zarasai",kind="food"} '
    assert f"{last_food}1796947200" in text  # 2026-12-11, the page of 22 November
    assert regions.collect(tmp_path)["regions"] == [
        {
            "path": "zarasu-r/",
            "kind": "settlements",
            "files": ["schedule.json", "addresses.json"],
            "providers": ["zarasai"],
        }
    ]


def test_main_writes_the_folder(scan, tmp_path, monkeypatch, on_day):
    on_day(TODAY)
    monkeypatch.setattr(zarasai.http, "get", serve)
    assert zarasai.main(["--out", str(tmp_path)]) == 0
    data = json.loads((tmp_path / "schedule.json").read_text(encoding="utf-8"))
    assert [p["id"] for p in data["providers"]] == ["zarasai"]
    assert data["source"] == zarasai.PAGE_URL
    addresses = json.loads((tmp_path / "addresses.json").read_text(encoding="utf-8"))
    assert len(addresses["points"]) > zarasai.MUNICIPALITY.min_address_points


def test_a_changed_scan_writes_nothing(scan, tmp_path, monkeypatch, capsys):
    """The workflow then keeps yesterday's folder, so ScheduleDataStale fires."""

    def corrected(url, timeout=0):
        return SCAN + b" corrected" if url == SCAN_URL else serve(url)

    monkeypatch.setattr(zarasai.http, "get", corrected)
    assert zarasai.main(["--out", str(tmp_path)]) == 1
    assert not (tmp_path / "schedule.json").exists()
    assert (
        "transcribe it in pipeline/data/rules-zarasu-r-2026-01-01.json" in capsys.readouterr().err
    )


def test_pages_without_the_files_fail(tmp_path, monkeypatch):
    monkeypatch.setattr(zarasai.http, "get", lambda url, timeout=0: b"<html></html>")
    assert zarasai.main(["--out", str(tmp_path)]) == 1
    assert not (tmp_path / "schedule.json").exists()


def test_the_window_moves_with_the_day(scan, monkeypatch):
    monkeypatch.setattr(zarasai.http, "get", serve)
    later = TODAY + timedelta(days=60)
    files, _ = zarasai.download(later, 31)
    result = zarasai.parse_file(*files[0])
    assert max(d for a in result.areas for d in a.dates) <= later + timedelta(days=400)
    assert min(d for a in result.areas for d in a.dates) >= later - timedelta(days=31)


# --- the copy --------------------------------------------------------------------

# Made up here, so this file has none: a Google API key and a reCAPTCHA site key.
KEY = "AIza" + "x" * 35
RECAPTCHA = "6L" + "y" * 38


def refused(url, timeout=0):
    raise OSError("HTTP Error 403: Forbidden")


def test_the_copy_when_the_site_refuses_the_job(scan, tmp_path, monkeypatch):
    def with_a_key(url, timeout=0):
        page = serve(url)
        keys = f'<script src="x.js?key={KEY}&render={RECAPTCHA}"></script></head>'
        return page.replace(b"</head>", keys.encode())

    monkeypatch.setattr(zarasai.http, "get", with_a_key)
    copy = tmp_path / "copy"
    assert zarasai.save_copy(copy, TODAY)
    # The page, the scan, the packaging file and the food waste scan, and copy.json; the page's
    # keys left out.
    index = json.loads((copy / "copy.json").read_text(encoding="utf-8"))
    assert index["takenAt"] == "2026-11-22" and index["page"] == zarasai.PAGE_URL
    assert index["files"] == [
        "misriu.pdf",
        PACKAGING_URL.rsplit("/", 1)[1],
        FOOD_URL.rsplit("/", 1)[1],
    ]
    page = (copy / "page.html").read_bytes()
    assert KEY.encode() not in page and b"AIza_REDACTED" in page
    assert RECAPTCHA.encode() not in page and b"render=6L_REDACTED" in page
    # The same files again: no change, even with new markup.
    assert not zarasai.save_copy(copy, date(2026, 11, 23))

    monkeypatch.setattr(zarasai.http, "get", refused)
    monkeypatch.setattr(zarasai, "COPY_DIR", copy)
    files, warnings = zarasai.download(TODAY, 31)
    assert [f.file_name for f, _ in files] == index["files"]
    assert files[0][1] == SCAN
    assert warnings == [
        f"{zarasai.PAGE_URL}: unavailable (HTTP Error 403: Forbidden); used the copy from "
        "2026-11-22 (0 days old)"
    ]
    # The hash check reads the copy's scans.
    assert len(zarasai.parse_file(*files[0]).areas) == 26
    assert len(zarasai.parse_file(*files[2]).areas) == 4
    # Without a copy, the error.
    monkeypatch.setattr(zarasai, "COPY_DIR", tmp_path / "none")
    with pytest.raises(OSError, match="403"):
        zarasai.download(TODAY, 31)


def test_a_new_scan_in_the_copy_stops_the_build(scan, tmp_path, monkeypatch):
    """The daily refresh takes a new scan into the copy; the build that reads it fails."""
    monkeypatch.setattr(zarasai.http, "get", serve)
    copy = tmp_path / "copy"
    zarasai.save_copy(copy, TODAY)
    monkeypatch.setattr(
        zarasai.http, "get", lambda url, timeout=0: SCAN + b"!" if url == SCAN_URL else serve(url)
    )
    assert zarasai.save_copy(copy, date(2026, 11, 23))
    monkeypatch.setattr(zarasai.http, "get", refused)
    monkeypatch.setattr(zarasai, "COPY_DIR", copy)
    files, _ = zarasai.download(date(2026, 11, 23), 31)
    with pytest.raises(ValidationError, match="the published scan misriu.pdf changed or is new"):
        zarasai.parse_file(*files[0])


def test_the_committed_copy_can_be_read(monkeypatch, copy_day):
    """The copy in pipeline/data, as the daily job reads it on GitHub's runners. It is
    refreshed daily, so only that it is read: a new scan in it is the build's to report."""
    monkeypatch.setattr(zarasai.http, "get", refused)
    files, warnings = zarasai.download(copy_day(zarasai.COPY_DIR), 31)
    assert "used the copy from" in warnings[0]
    assert [f.kind for f, _ in files][0] == "household"
    assert {f.kind for f, _ in files} == {"household", "packaging", "food"}
    for file, content in files:
        if file.kind == "packaging":
            assert zarasai.parse_file(file, content).areas
    page = (zarasai.COPY_DIR / "page.html").read_bytes()
    assert not re.search(rb"AIza[0-9A-Za-z_-]{35}", page)
