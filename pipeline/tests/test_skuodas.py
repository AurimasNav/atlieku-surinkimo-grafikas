"""Skuodo r.: the municipality's page, its three spreadsheets (a legacy .xls of mixed waste, .xlsx
of packaging and of glass), their routes and places."""

import io
import json
from dataclasses import replace
from datetime import date

import openpyxl
import pytest
from test_parsers import FIXTURES, fixture

from schedule_pipeline import build, regions, skuodas, status
from schedule_pipeline.build import build_dataset
from schedule_pipeline.model import Area, ParseResult
from schedule_pipeline.registry import Registry

TODAY = date(2026, 11, 21)
UPLOADS = "https://skuodas.lt/wp-content/uploads/"
# The files the page links, by their names, and their copies in fixtures/skuodas.
COPIES = {
    "cia-1.xls": "misrios-2026.xls",
    "cia.xlsx": "pakuotes-2026.xlsx",
    "cia-2.xlsx": "stiklo-2026.xlsx",
}
KINDS = {"cia-1.xls": "household", "cia.xlsx": "packaging", "cia-2.xlsx": "glass"}
REGISTRY = "skuodas/registry-skuodo-r-2026-11-21.json"


# The page about waste, before 2027's schedules were on it.
LIST = f'<p><a href="{skuodas.PAGE_URL}">Skuodo rajono atliekų grafikas 2026 m.</a></p>'.encode()
# That page on 31 December 2026 with the files it links, 2027's.
COPIES_2027 = {
    "2027-m.-misriu-atlieku-grafikas.xls": "misrios-2027.xls",
    "2027-m.-pakuociu-atlieku-be-stiklo-surinkimo-grafikas.xlsx": "pakuotes-2027.xlsx",
    "2027-m.-pakuociu-atlieku-tik-stiklo-surinkimo-grafikas.xlsx": "stiklo-2027.xlsx",
}


def serve(url, timeout=0):
    """The saved pages and files, as skuodas.http.get."""
    if url == skuodas.PAGE_URL:
        return fixture("skuodas/page.html")
    if url == skuodas.LIST_URL:
        return LIST
    return fixture(f"skuodas/{(COPIES | COPIES_2027)[url.removeprefix(UPLOADS)]}")


def serve_2027(url, timeout=0):
    return fixture("skuodas/atliekos-2027.html") if url == skuodas.LIST_URL else serve(url)


def registry():
    return Registry.load(FIXTURES / REGISTRY)


def source(name, year=2026):
    return skuodas.ScheduleFile(KINDS[name], f"{UPLOADS}{name}", name, year=year)


def parsed(name, content=None, year=2026):
    content = content or fixture(f"skuodas/{COPIES[name]}")
    return skuodas.parse_file(source(name, year), content)


def area(areas, prefix):
    return next(a for a in areas if a.name.startswith(prefix))


def edited(copy, **cells):
    """A copy of an .xlsx fixture with some cells changed."""
    book = openpyxl.load_workbook(io.BytesIO(fixture(f"skuodas/{copy}")))
    for cell, value in cells.items():
        book.active[cell] = value
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


@pytest.fixture(scope="module")
def built():
    """The part as the daily job builds it from the page, with every date of the year kept."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(skuodas.http, "get", serve)
        files, warnings = skuodas.download(TODAY, 366)
        data, more = build_dataset(files, registry(), TODAY, 366, skuodas.SOURCE)
    return files, data, warnings + more


def place(data, name, kind=None):
    return next(
        loc for loc in data["locations"] if loc["name"] == name and kind in (None, loc["type"])
    )


def row(data, area_id):
    return next(a for a in data["areas"] if a["id"] == area_id)


# --- the page ----------------------------------------------------------------


def test_finds_the_files_by_the_texts_of_their_paragraphs():
    files, warnings = skuodas.find_files(fixture("skuodas/page.html").decode("utf-8"))
    # Each is linked by "čia": the paragraph says what it is.
    assert [(f.file_name, f.kind, f.year) for f in files] == [
        ("cia-1.xls", "household", 2026),
        ("cia.xlsx", "packaging", 2026),
        ("cia-2.xlsx", "glass", 2026),
    ]
    assert all(f.url.startswith(UPLOADS) for f in files) and warnings == []


def test_next_years_files_on_the_page_about_waste(monkeypatch):
    monkeypatch.setattr(skuodas.http, "get", serve_2027)
    files, warnings = skuodas.download(date(2026, 12, 31), 31)
    assert [(f.kind, f.year) for f, _ in files] == [
        (kind, year) for kind in skuodas.KINDS for year in (2026, 2027)
    ]
    assert warnings == []
    assert [f.file_name for f, _ in files if f.year == 2027] == list(COPIES_2027)

    # From 1 January nothing of the post is needed.
    def without_the_post(url, timeout=0):
        return refused(url) if url == skuodas.PAGE_URL else serve_2027(url)

    monkeypatch.setattr(skuodas.http, "get", without_the_post)
    files, warnings = skuodas.download(date(2027, 1, 1), 31)
    assert [f.file_name for f, _ in files] == list(COPIES_2027) and warnings == []


def page(*links):
    return "".join(f'<p><a href="/{name}">{text}</a></p>' for name, text in links).encode()


def test_the_post_is_read_while_it_can_have_a_file(monkeypatch, tmp_path):
    """The page about waste has 2027's files; the post, which comes and goes, those of 2026."""
    monkeypatch.setattr(skuodas.http, "get", serve_2027)
    assert skuodas.save_copy(tmp_path / "copy", date(2026, 12, 31))
    monkeypatch.setattr(skuodas, "COPY_DIR", tmp_path / "copy")
    asked = []

    def serve_post(answer):
        def get(url, timeout=0):
            asked.append(url)
            return answer(url) if url == skuodas.PAGE_URL else serve_2027(url)

        asked.clear()
        monkeypatch.setattr(skuodas.http, "get", get)

    serve_post(serve)
    skuodas.download(date(2027, 11, 30), 31)
    assert skuodas.PAGE_URL not in asked
    # Next year's may be in it again.
    skuodas.download(date(2027, 12, 1), 31)
    assert skuodas.PAGE_URL in asked
    # Deleted, or another page in its place: the files of the page about waste do.
    for answer in (refused, lambda url: NOT_THE_PAGE):
        serve_post(answer)
        for today in (date(2027, 12, 20), date(2028, 1, 5)):
            files, warnings = skuodas.download(today, 31)
            assert [f.file_name for f, _ in files] == list(COPIES_2027)
            # Nor a warning about the post: what the page in its place has says nothing.
            assert not any("copy" in w or skuodas.PAGE_URL in w for w in warnings)
        # On 31 December 2026 it has the files of the year: the site copy, not 2027's alone.
        files, warnings = skuodas.download(date(2026, 12, 31), 31)
        assert {f.year for f, _ in files} == {2026, 2027} and "used the copy" in warnings[0]


def test_the_copy_of_a_year_without_the_post(monkeypatch, tmp_path):
    def no_post(url, timeout=0):
        return refused(url) if url == skuodas.PAGE_URL else serve_2027(url)

    monkeypatch.setattr(skuodas.http, "get", no_post)
    copy = tmp_path / "copy"
    assert skuodas.save_copy(copy, date(2027, 1, 1))
    monkeypatch.setattr(skuodas, "COPY_DIR", copy)
    monkeypatch.setattr(skuodas.http, "get", refused)
    files, warnings = skuodas.download(date(2028, 1, 5), 31)
    assert [f.year for f, _ in files] == [2027] * 3 and "used the copy" in warnings[0]


def test_of_two_files_for_a_year_the_page_about_waste_has_the_one_to_read(monkeypatch):
    kinds = ("mišrių", "popieriaus", "stiklo")
    posted = page(*((f"{i}.xlsx", f"{kind} 2026 m.") for i, kind in enumerate(kinds)))
    posted += page(("5.xlsx", "Kitos atliekos 2026 m."))
    listed = page(("new.xlsx", "stiklo 2026 m."), (skuodas.PAGE_URL, "grafikas"))

    def get(url, timeout=0):
        pages = {skuodas.LIST_URL: listed, skuodas.PAGE_URL: posted}
        return pages.get(url, fixture("skuodas/stiklo-2026.xlsx"))

    files, warnings = skuodas._download(TODAY, get)
    assert [f.file_name for f, _ in files] == ["0.xlsx", "1.xlsx", "new.xlsx"]
    assert [w.split(":")[0].split(" ")[0] for w in warnings] == ["5.xlsx", "2.xlsx"]
    # A page about waste with spreadsheets of no kind we read is that page, not another one.
    listed = page(("6.xlsx", "Kitos atliekos 2026 m."))
    files, warnings = skuodas._download(TODAY, get)
    assert len(files) == 3 and any(w.startswith("6.xlsx") for w in warnings)


def test_the_schedules_of_2027():
    def rows(name, kind):
        file = skuodas.ScheduleFile(kind, f"{UPLOADS}{name}", name, year=2027)
        result = skuodas.parse_file(file, fixture(f"skuodas/{COPIES_2027[name]}"))
        assert result.warnings == []
        return result.areas

    mixed, packaging, glass = (
        rows(name, kind) for name, kind in zip(COPIES_2027, skuodas.KINDS, strict=True)
    )
    assert (len(mixed), len(packaging), len(glass)) == (12, 6, 7)
    assert sorted(area(mixed, "Aleksandrijos").dates)[:3] == [
        date(2027, 1, 13),
        date(2027, 1, 27),
        date(2027, 2, 10),
    ]
    assert min(area(mixed, "Skuodo miesto naujamiestis").dates) == date(2027, 1, 1)
    assert min(area(packaging, "Lenkimų").dates) == date(2027, 1, 3)
    assert sorted(area(glass, "Skuodo miesto sen.: Skuodo m. - Apuolės").dates) == [
        date(2027, 2, 16),
        date(2027, 5, 11),
        date(2027, 8, 3),
        date(2027, 10, 26),
    ]


def test_both_parts_of_the_town_continue(monkeypatch):
    monkeypatch.setattr(skuodas.http, "get", serve_2027)
    files, _ = skuodas.download(date(2026, 12, 31), 31)
    data, warnings = build_dataset(files, registry(), date(2026, 12, 31), 31, skuodas.SOURCE)
    # Both cover all of Skuodas: the text says which is which.
    by_name = {a["name"]: a["dates"] for a in data["areas"]}
    assert "2027-01-01" in by_name["Skuodo miesto naujamiestis"]
    assert "2027-01-04" in by_name["Skuodo miesto senamiestis"]
    assert "2027-01-01" not in by_name["Skuodo miesto senamiestis"]
    assert all(max(dates) > "2027-10" for dates in by_name.values()) and len(by_name) == 25
    assert not any("route" in w for w in warnings)


def test_packaging_but_glass_is_packaging():
    assert skuodas.file_kind("pakuočių (išskyrus stiklo) ir popieriaus atliekų") == "packaging"
    assert skuodas.file_kind("2027 m. pakuočių atliekų (be stiklo) grafikas") == "packaging"
    assert skuodas.file_kind("2027 m. pakuočių atliekų (tik stiklo) grafikas") == "glass"
    assert skuodas.file_kind("stiklo pakuočių atliekų surinkimo") == "glass"
    assert skuodas.file_kind("mišrių komunalinių atliekų surinkimo grafiką") == "household"
    assert skuodas.file_kind("Atliekų tvarkymo taisyklės") is None


def test_next_years_files_are_read_next_to_this_years():
    def file(kind, year, name="x.xlsx"):
        return skuodas.ScheduleFile(kind, f"{UPLOADS}{kind}{year}{name}", name, year=year)

    files = [file(k, 2026) for k in skuodas.KINDS] + [file("household", 2027), file("glass", 2025)]
    chosen, warnings = skuodas.select_files(files, TODAY)
    assert [(f.kind, f.year) for f in chosen] == [
        ("household", 2026),
        ("household", 2027),
        ("packaging", 2026),
        ("glass", 2026),
    ]
    assert warnings == []
    # Once 2026 is over, without newer files: the last ones, with a warning.
    chosen, warnings = skuodas.select_files(files[1:], date(2027, 1, 5))
    assert [(f.kind, f.year) for f in chosen] == [
        ("household", 2027),
        ("packaging", 2026),
        ("glass", 2026),
    ]
    assert warnings == [
        "no packaging schedule for 2027 on the page",
        "no glass schedule for 2027 on the page",
    ]
    # Two of one year: the one linked last.
    again = file("glass", 2026, "y.xlsx")
    chosen, warnings = skuodas.select_files([*files, again], TODAY)
    assert again in chosen and "x.xlsx: not read, y.xlsx is a newer glass schedule" in warnings[0]


def test_a_page_without_a_file_of_each_kind_fails():
    files, _ = skuodas.find_files(fixture("skuodas/page.html").decode("utf-8"))
    with pytest.raises(build.ValidationError, match="no glass schedule on the page"):
        skuodas.select_files([f for f in files if f.kind != "glass"], TODAY)


# A page with none of the links, served with HTTP 200 (as some of GitHub's runners get it).
NOT_THE_PAGE = b"<html><head><title>Just a moment...</title></head><body>...</body></html>"


def test_the_copy_when_the_site_answers_without_the_page(tmp_path, monkeypatch):
    monkeypatch.setattr(skuodas.http, "get", serve)
    copy = tmp_path / "copy"
    assert skuodas.save_copy(copy, TODAY)
    index = json.loads((copy / "copy.json").read_text(encoding="utf-8"))
    assert index["takenAt"] == "2026-11-21" and index["page"] == skuodas.LIST_URL
    post = "atlieku-tvarkymas-ir-surinkimo-grafikai-2025-m"
    assert index["files"] == [post, "cia-1.xls", "cia.xlsx", "cia-2.xlsx"]

    # The same files a day later: no change, the copy (takenAt included) stays.
    def reworded(url, timeout=0):
        return serve(url) + (b"<!-- -->" if url == skuodas.PAGE_URL else b"")

    monkeypatch.setattr(skuodas.http, "get", reworded)
    assert not skuodas.save_copy(copy, date(2026, 11, 22))

    def not_the_page(url, timeout=0):
        return NOT_THE_PAGE if url == skuodas.PAGE_URL else serve(url)

    monkeypatch.setattr(skuodas.http, "get", not_the_page)
    monkeypatch.setattr(skuodas, "COPY_DIR", copy)
    files, warnings = skuodas.download(TODAY, 31)
    assert [f.file_name for f, _ in files] == ["cia-1.xls", "cia.xlsx", "cia-2.xlsx"]
    assert warnings == [
        f"{skuodas.LIST_URL}: unavailable (no spreadsheet linked on the page (it answered 73 "
        "bytes titled 'Just a moment...')); used the copy from 2026-11-21 (0 days old)"
    ]

    # The same for the page about waste, which can have next year's.
    def not_the_list(url, timeout=0):
        return NOT_THE_PAGE if url == skuodas.LIST_URL else serve(url)

    monkeypatch.setattr(skuodas.http, "get", not_the_list)
    files, listed = skuodas.download(TODAY, 31)
    assert len(files) == 3 and "unavailable (no schedule linked on the page" in listed[0]
    # A copy read is never a new warning (status.new_warnings).
    assert status.new_warnings(warnings, set()) == []
    # A refused request reads the copy too; without a copy, the error.
    monkeypatch.setattr(skuodas.http, "get", refused)
    assert "HTTP Error 403" in skuodas.download(TODAY, 31)[1][0]
    monkeypatch.setattr(skuodas, "COPY_DIR", tmp_path / "none")
    with pytest.raises(OSError, match="no spreadsheet linked on the page"):
        monkeypatch.setattr(skuodas.http, "get", not_the_page)
        skuodas.download(TODAY, 31)
    # A page that links its files but not one of each kind is a changed page: no copy read.
    monkeypatch.setattr(skuodas, "COPY_DIR", copy)
    page = fixture("skuodas/page.html").replace(b"cia-2.xlsx", b"cia-2.pdf")

    def changed(url, timeout=0):
        return page if url == skuodas.PAGE_URL else serve(url)

    monkeypatch.setattr(skuodas.http, "get", changed)
    with pytest.raises(
        build.ValidationError, match="no glass schedule on the page \\(it answered [0-9,]+ bytes"
    ):
        skuodas.download(TODAY, 31)
    # Nor a page that links only spreadsheets of no kind we read.
    no_kind = b'<html><body><p><a href="/x.xlsx">Kitos atliekos 2026 m.</a></p></body></html>'
    monkeypatch.setattr(
        skuodas.http, "get", lambda url, timeout=0: LIST if url == skuodas.LIST_URL else no_kind
    )
    with pytest.raises(build.ValidationError, match="no mixed waste schedule on the page"):
        skuodas.download(TODAY, 31)
    # A spreadsheet answered with a page, after the page: the copy.

    def not_a_spreadsheet(url, timeout=0):
        return NOT_THE_PAGE if url.endswith("cia-2.xlsx") else serve(url)

    monkeypatch.setattr(skuodas.http, "get", not_a_spreadsheet)
    files, warnings = skuodas.download(TODAY, 31)
    assert len(files) == 3
    assert warnings[0].startswith(
        f"{skuodas.LIST_URL}: unavailable (cia-2.xlsx: no spreadsheet (it answered 73 bytes"
    )


def test_a_copy_of_a_page_the_job_cant_read_isnt_saved(tmp_path, monkeypatch):
    monkeypatch.setattr(skuodas.http, "get", lambda url, timeout=0: NOT_THE_PAGE)
    with pytest.raises(OSError, match="no schedule linked on the page"):
        skuodas.save_copy(tmp_path / "copy", TODAY)
    assert not (tmp_path / "copy").exists()
    # Nor a file the job can't read.
    glass = edited("stiklo-2026.xlsx", A1="SKUODO RAJONO KITŲ ATLIEKŲ GRAFIKAS 2026 M.")

    def unreadable(url, timeout=0):
        return glass if url.endswith("cia-2.xlsx") else serve(url)

    monkeypatch.setattr(skuodas.http, "get", unreadable)
    with pytest.raises(ValueError):
        skuodas.save_copy(tmp_path / "copy", TODAY)
    assert not (tmp_path / "copy").exists()


def test_the_committed_copy_can_be_built(monkeypatch, copy_day):
    """The copy in pipeline/data, as the daily job reads it when the site answers without the
    page (it is refreshed, so only that it builds: build_dataset checks the counts)."""
    monkeypatch.setattr(skuodas.http, "get", lambda url, timeout=0: NOT_THE_PAGE)
    today = copy_day(skuodas.COPY_DIR)
    files, warnings = skuodas.download(today, 31)
    assert "used the copy from" in warnings[0]
    assert {f.kind for f, _ in files} == {"household", "packaging", "glass"}
    build_dataset(files, registry(), today, 31, skuodas.SOURCE)


def refused(url, timeout=0):
    raise OSError("HTTP Error 403: Forbidden")


# --- the tables ------------------------------------------------------------------


def test_mixed_waste_every_two_weeks_from_the_legacy_workbook():
    areas = parsed("cia-1.xls").areas
    # 10 routes and Skuodas's old and new town; not the shared containers.
    assert len(areas) == 12 and {a.kind for a in areas} == {"household"}
    assert not any("bendrojo naudojimo" in a.name for a in areas)
    kernai = area(areas, "Skuodo sen.: Mažieji Rūšupiai; Puodkaliai; Kernai")
    # "Pirmadienis, kas 14 d.": "5, 19", "2, 16", "2, 16, 30", ...; not the hidden columns of
    # 2025 dates next to the table.
    assert sorted(kernai.dates)[:3] == [date(2026, 1, 5), date(2026, 1, 19), date(2026, 2, 2)]
    assert len(kernai.dates) == 26 and max(kernai.dates) == date(2026, 12, 21)
    assert {d.year for a in areas for d in a.dates} == {2026}
    assert kernai.weekday == "Pirmadienis"
    # "Kevirtadienis, kas 14 d.", a typo.
    assert area(areas, "Šačių sen., Barstyčių sen.").weekday == "Ketvirtadienis"
    assert {a.district for a in areas} == {"Skuodo r."}
    assert {a.provider for a in areas} == {"skuodas"}


def test_the_town_every_week():
    areas = parsed("cia-1.xls").areas
    # "kiekvieną pirmadienį", "kiekvieną penktadienį": every one of the year.
    old = area(areas, "Skuodo miesto senamiestis")
    new = area(areas, "Skuodo miesto naujamiestis")
    assert (len(old.dates), min(old.dates), old.weekday) == (52, date(2026, 1, 5), "Pirmadienis")
    assert (len(new.dates), max(new.dates), new.weekday) == (52, date(2026, 12, 25), "Penktadienis")


def test_packaging_on_the_day_of_its_roman_numeral():
    areas = parsed("cia.xlsx").areas
    assert len(areas) == 6 and {a.kind for a in areas} == {"packaging"}
    town = area(areas, "Skuodo miesto sen.: Skuodo m.")
    # "II": Tuesdays; "2, 30" in June.
    assert town.weekday == "Antradienis" and len(town.dates) == 13
    assert {date(2026, 6, 2), date(2026, 6, 30)} <= town.dates
    # "VII": the file's dates are Sundays.
    assert area(areas, "Aleksandrijos sen.:").weekday == "Sekmadienis"


def test_glass_five_times_a_year():
    areas = parsed("cia-2.xlsx").areas
    assert len(areas) == 7 and {a.kind for a in areas} == {"glass"}
    assert {len(a.dates) for a in areas} == {5}
    town = area(areas, "Skuodo miesto sen.: Skuodo m. - Apuolės g.")
    assert sorted(town.dates) == [
        date(2026, 1, 7),
        date(2026, 3, 23),
        date(2026, 6, 9),
        date(2026, 9, 1),
        date(2026, 11, 24),
    ]


def test_a_title_of_another_year_or_waste_type_fails():
    with pytest.raises(ValueError, match="isn't of 2027"):
        parsed("cia.xlsx", year=2027)
    glass = skuodas.ScheduleFile("packaging", f"{UPLOADS}cia-2.xlsx", "cia-2.xlsx", year=2026)
    with pytest.raises(ValueError, match="isn't of packaging"):
        skuodas.parse_file(glass, fixture("skuodas/stiklo-2026.xlsx"))


def test_strict_cells():
    with pytest.raises(ValueError, match="month 2 of 2026 has no day 30"):
        parsed("cia.xlsx", edited("pakuotes-2026.xlsx", D7="10, 30"))
    with pytest.raises(ValueError, match=r"unrecognised days '13 d\.'"):
        parsed("cia.xlsx", edited("pakuotes-2026.xlsx", C7="13 d."))
    with pytest.raises(ValueError, match="a cell outside the table: 'x'"):
        parsed("cia.xlsx", edited("pakuotes-2026.xlsx", O7="x"))
    with pytest.raises(ValueError, match="not a day of the week: 'IX'"):
        parsed("cia.xlsx", edited("pakuotes-2026.xlsx", A7="IX"))
    with pytest.raises(ValueError, match=r"months \[1, 2, 4"):
        parsed("cia.xlsx", edited("pakuotes-2026.xlsx", E6="Balandis"))


def test_dates_off_the_day_of_the_week_of_their_row():
    # "III" for a route on Tuesdays: the wrong year, or the wrong day.
    with pytest.raises(ValueError, match="the dates aren't on Trečiadienis"):
        parsed("cia.xlsx", edited("pakuotes-2026.xlsx", A7="III"))
    # One date moved: a warning.
    result = parsed("cia.xlsx", edited("pakuotes-2026.xlsx", C7=14))
    assert result.warnings == ["cia.xlsx row 7: 2026-01-14 is a Trečiadienis, not Antradienis"]


def test_hidden_columns_and_empty_sheets_arent_read():
    book = openpyxl.load_workbook(io.BytesIO(fixture("skuodas/pakuotes-2026.xlsx")))
    book.active["P7"] = "2025-01-14"
    book.active.column_dimensions["P"].hidden = True
    book.create_sheet("Lapas2")
    out = io.BytesIO()
    book.save(out)
    assert len(parsed("cia.xlsx", out.getvalue()).areas) == 6


# --- the places ----------------------------------------------------------------


def test_counts(built):
    files, data, warnings = built
    assert len(files) == 3
    stats = data["matching"]
    assert stats["locations"] == 174
    # The town's two parts: the app asks which.
    assert (stats["household.single"], stats["household.ambiguous"]) == (149, 1)
    # Villages of Skuodo and Ylakių sen. the mixed waste file doesn't name.
    assert stats["household.none"] == 24
    assert (stats["packaging.single"], stats["packaging.none"]) == (167, 7)
    assert (stats["glass.single"], stats["glass.byStreet"], stats["glass.none"]) == (164, 1, 9)
    kinds = {}
    for a in data["areas"]:
        kinds[a["kind"]] = kinds.get(a["kind"], 0) + 1
    assert kinds == {"household": 12, "packaging": 6, "glass": 7}
    assert warnings == [
        "not a settlement or a street: packaging: Šačių sen.: (no places after it)",
        "not a settlement or a street: packaging: Šačių sen.: Giršinų k.",
    ]


def test_a_village(built):
    _, data, _ = built
    # Kernai, "Skuodo sen.: Mažieji Rūšupiai; Puodkaliai; Kernai; Šakaliai".
    dates = row(data, place(data, "Kernai")["schedule"]["household"]["area"])["dates"]
    assert (len(dates), dates[0], dates[-1]) == (26, "2026-01-05", "2026-12-21")
    # Typos and other endings: "Mildydžiai", "Viliotės Užpelkė", "Pakalniškės", "Ivoiškės k.".
    for name in ("Milvydžiai", "Viliotės Užpelkis", "Ivoniškė"):
        assert place(data, name)["schedule"]["packaging"]["area"], name
    assert "household" in place(data, "Viliotės Užpelkis")["schedule"]
    skuodo = [p for p in data["locations"] if p["name"] == "Pakalniškiai"]
    assert all("household" in p["schedule"] for p in skuodo)


def test_whole_elderships_and_the_villages_named_on_their_own(built):
    _, data, _ = built

    def mixed(name, kind=None):
        return row(data, place(data, name, kind)["schedule"]["household"]["area"])["name"]

    # "Lenkimų sen., Mosėdžio sen.: Plaušiniai; ...; Tauzai. Skuodo raj. sen.: Skuodo
    # priemiestis": all of Lenkimų sen., some villages of Mosėdžio sen. and Skuodo sen.
    route = "Lenkimų sen., Mosėdžio sen.: Plaušiniai"
    assert mixed("Lenkimai", "mstl.").startswith(route)
    assert mixed("Tauzai").startswith(route)
    assert mixed("Skuodo Priemiestis").startswith(route)
    # "Mosėdžio sen., Skuodo sen.: Būdvietė": the rest of Mosėdžio sen.
    assert mixed("Mosėdis").startswith("Mosėdžio sen., Skuodo sen.: Būdvietė")
    assert mixed("Būdvietė").startswith("Mosėdžio sen., Skuodo sen.: Būdvietė")
    assert mixed("Barstyčiai") == "Šačių sen., Barstyčių sen."
    # Villages no mixed waste route names have none: left to the app.
    assert "household" not in place(data, "Šekai").get("schedule", {})


def test_the_town(built):
    _, data, _ = built
    skuodas_ = place(data, "Skuodas", "m.")
    # Its old and new town, which the register doesn't have: the app asks.
    names = {row(data, r)["name"] for r in skuodas_["schedule"]["household"]["candidates"]}
    assert names == {"Skuodo miesto naujamiestis", "Skuodo miesto senamiestis"}
    assert "area" in skuodas_["schedule"]["packaging"]
    # Glass by street: 60 of its 85 streets, the others left to the app, never "no pickup".
    glass = skuodas_["schedule"]["glass"]["streets"]
    assert len(glass) == 60 and all(glass.values())
    labels = dict(skuodas_["streets"])
    by_label = {labels[key]: rows for key, rows in glass.items()}
    # "J. Sudimto g.", "D. Poškos g.": the register's Jono Sudimto g., Dionyzo Poškos g.
    assert "Jono Sudimto g." in by_label and "Dionyzo Poškos g." in by_label
    assert row(data, by_label["Vytauto g."][0])["dates"][0] == "2026-01-28"
    assert "Agrastų g." not in by_label


# --- next year -------------------------------------------------------------------


def test_next_years_file_continues_the_routes(monkeypatch):
    def result(year, *names):
        areas = [
            Area("glass", name, district="Skuodo r.", dates={date(year, 1, 7 + i)})
            for i, name in enumerate(names)
        ]
        return source("cia-2.xlsx", year), ParseResult(areas)

    this = result(2026, "Ylakių sen.: Augzelių k., Bučių k.", "Notėnų sen.: Baidotų k.")
    reworded = result(2027, "Ylakių sen.: Bučių k., Augzelių k.", "Notėnų sen.: Burvių k.")
    # Next year's file is checked when it's posted: two routes are too few.
    with pytest.raises(ValueError, match="only 2 glass routes in the 2027 file"):
        skuodas.combine([this, reworded], registry(), date(2026, 12, 20))
    monkeypatch.setattr(skuodas, "MUNICIPALITY", replace(skuodas.MUNICIPALITY, min_areas={}))
    warnings = skuodas.combine([this, reworded], registry(), date(2026, 12, 20))
    assert this[1].areas[0].dates == {date(2026, 1, 7), date(2027, 1, 7)}
    assert reworded[1].areas == []
    assert len(warnings) == 2 and "Notėnų sen.: Burvių k." in warnings[0]


# --- the folder ------------------------------------------------------------------


def test_the_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(skuodas.http, "get", serve)
    out = tmp_path / "skuodo-r"
    assert skuodas.main(["--out", str(out)]) == 0
    data = json.loads((out / "schedule.json").read_text(encoding="utf-8"))
    assert [p["id"] for p in data["providers"]] == ["skuodas"]
    assert data["providers"][0]["name"] == "Skuodo rajono savivaldybė"
    assert (out / "addresses.json").exists()
    assert regions.region(tmp_path, out) == {
        "path": "skuodo-r/",
        "kind": "settlements",
        "files": ["schedule.json", "addresses.json"],
        "providers": ["skuodas"],
    }
    assert status.main(["--site", str(tmp_path)]) == 0
    text = (tmp_path / "metrics.txt").read_text(encoding="utf-8")
    # Kaltys, Liaudiškiai, Remezai and Visgaudžiai (Ylakių sen.) are in none of the files.
    assert 'siuksliaveze_data_places{source="skuodas"} 170' in text
    assert 'siuksliaveze_data_areas{source="skuodas",kind="glass"} 7' in text
