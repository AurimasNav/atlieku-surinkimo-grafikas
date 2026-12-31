"""Elektrėnų sav.: the pages of UAB „Elektrėnų komunalinis ūkis“ (eku.lt), found from its list of
the years' pages, their tables of three layouts, the village whose packaging is collected a day
earlier, the pages that show their schedule in a frame (2027), the towns' individual houses,
next year's pages, and the folder."""

import json
import re
from datetime import date

import pytest
from test_parsers import FIXTURES, fixture

from schedule_pipeline import build, elektrenai, regions, snapshot, status
from schedule_pipeline.build import build_dataset
from schedule_pipeline.registry import Registry

TODAY = date(2026, 11, 22)
REGISTRY = "elektrenai/registry-elektrenu-sav-2026-11-22.json"
# The pages, by the number their URLs end with, and their copies in fixtures/elektrenai.
COPIES = {
    "569": "grafikai.html",
    "651": "2025.html",
    "629": "2025-rusiuoju.html",
    "627": "2025-buitiniu.html",
    "628": "2025-antriniu.html",
    "652": "2026.html",
    "654": "2026-rusiuoju.html",
    "656": "2026-buitiniu.html",
    "653": "2026-antriniu.html",
}
HOUSEHOLD = "Buitinių atliekų išvežimo grafikas"
PACKAGING = "Antrinių (rūšiuojamų) atliekų išvežimo grafikas"


def serve(url, timeout=0):
    """The saved pages, as elektrenai.http.get."""
    return fixture(f"elektrenai/{COPIES[url.rsplit('/', 1)[-1]]}")


def page(kind, year=2026):
    title, copy = (HOUSEHOLD, "buitiniu") if kind == "household" else (PACKAGING, "antriniu")
    source = elektrenai.SchedulePage(
        kind, f"https://www.eku.lt/{copy}", copy, year=year, title=title
    )
    return source, fixture(f"elektrenai/{year}-{copy}.html")


def parsed(kind, year=2026):
    return elektrenai.parse_file(*page(kind, year))


def build_part(today=TODAY):
    files, warnings = elektrenai.download(today, 400, serve)
    registry = Registry.load(FIXTURES / REGISTRY)
    data, more = build_dataset(files, registry, today, 400, elektrenai.SOURCE)
    return files, data, warnings + more


@pytest.fixture(scope="module")
def built():
    """The part as the daily job builds it from the pages, with every date of the year kept."""
    return build_part()


def place(data, name, kind=None, district=None):
    return next(
        loc
        for loc in data["locations"]
        if loc["name"] == name
        and kind in (None, loc["type"])
        and district in (None, loc["district"])
    )


def rows(data, name, waste="household", kind=None, district=None, street=None):
    """A place's rows of a kind (of a street of it, or of its other streets)."""
    location = place(data, name, kind, district)
    schedule = location["schedule"][waste]
    if street:
        key = next(k for k, label in location["streets"] if label == street)
        ids = schedule["streets"][key]
    else:
        ids = [schedule["area"]] if "area" in schedule else schedule["candidates"]
    by_id = {a["id"]: a for a in data["areas"]}
    return [by_id[i] for i in ids]


# --- the pages ---------------------------------------------------------------


def test_finds_the_years_pages_and_their_schedules():
    files, warnings = elektrenai.download(TODAY, 31, serve)
    assert [(f.kind, f.year, f.file_name) for f, _ in files] == [
        ("household", 2026, f"2026 m. {HOUSEHOLD}"),
        ("packaging", 2026, f"2026 m. {PACKAGING}"),
    ]
    assert [f.url for f, _ in files] == [
        "https://www.eku.lt/2026-m./rusiuoju-buitines-atliekas/buitiniu-atlieku-isvezimo-grafikas/656",
        "https://www.eku.lt/2026-m./rusiuoju-buitines-atliekas/antriniu-rusiuojamu-atlieku-isvezimo-grafikas/653",
    ]
    # The households that don't sort and bulky waste aren't read, without a warning.
    assert warnings == []


def test_this_years_page_and_later_ones_else_the_newest():
    years = [(2025, "a"), (2026, "b")]
    assert elektrenai.select_years(years, TODAY) == ([(2026, "b")], [])
    assert elektrenai.select_years(years, date(2025, 12, 1)) == ([(2025, "a"), (2026, "b")], [])
    # In January, before next year's page: this year's, whose routes keep their last dates.
    assert elektrenai.select_years(years, date(2027, 1, 5)) == ([(2026, "b")], ["no page of 2027"])
    with pytest.raises(build.ValidationError, match="two pages of one year"):
        elektrenai.select_years([*years, (2026, "c")], TODAY)


def test_a_later_years_page_without_its_schedules_yet_is_left_out():
    def get(url):
        if url.endswith("/569"):
            # The list of years with a page of 2027.
            html = fixture("elektrenai/grafikai.html")
            start = html.index(b'<ul class="menu-list">', html.index(b'"childlist_cont"'))
            link = b'<li><a href="/x/2027-m./700"><span class="text">2027 m.</span></a></li>'
            return html[: start + 22] + link + html[start + 22 :]
        if url.endswith("/700"):
            # The 2026 page, without its pages yet.
            html = fixture("elektrenai/2026.html").replace(b"2026 m.", b"2027 m.")
            start = html.index(b'<ul class="menu-list">', html.index(b'"childlist_cont"'))
            end = html.index(b"</ul>", start)
            return html[: start + 22] + html[end:]
        return serve(url)

    files, warnings = elektrenai.download(TODAY, 31, get)
    assert [f.year for f, _ in files] == [2026, 2026]
    assert warnings == [EMPTY_2027]
    # So is this year's: last year's is read.
    files, warnings = elektrenai.download(date(2027, 1, 5), 31, get)
    assert [f.year for f, _ in files] == [2026, 2026]
    assert warnings == [EMPTY_2027]


# The list of years and the page of 2027 as eku.lt had them on 18 December 2026: 2027 listed
# bulky waste alone ("Didelių gabaritų atliekų surinkimo grafikai", not read).
DECEMBER_2026 = {"569": "grafikai-2026-12-18.html", "671": "2027.html"}
EMPTY_2027 = (
    "2027 m.: its page lists no schedules of the households that sort their waste yet; the page "
    "of 2027 isn't read yet"
)


def serve_december(url, timeout=0):
    number = url.rsplit("/", 1)[-1]
    return fixture(f"elektrenai/{DECEMBER_2026[number]}") if number in DECEMBER_2026 else serve(url)


def test_next_years_page_with_bulky_waste_alone():
    files, warnings = elektrenai.download(date(2026, 12, 18), 31, serve_december)
    assert [(f.year, f.kind) for f, _ in files] == [(2026, "household"), (2026, "packaging")]
    assert warnings == [EMPTY_2027]


def test_last_years_schedules_are_kept_while_this_years_page_has_none():
    registry = Registry.load(FIXTURES / REGISTRY)

    def built_on(day):
        files, warnings = elektrenai.download(day, 31, serve_december)
        assert [(f.year, f.kind) for f, _ in files] == [(2026, "household"), (2026, "packaging")]
        data, more = build_dataset(files, registry, day, 31, elektrenai.SOURCE)
        last = {a["id"]: a["dates"][-1] for a in data["areas"]}
        return data["locations"], last, warnings + more

    december = built_on(date(2026, 12, 31))
    assert EMPTY_2027 in december[2]
    # Every place keeps its routes with their last dates, though all are older than the 31
    # days of dates the build keeps, and there is no new warning.
    assert built_on(date(2027, 3, 1)) == december


def with_2027(page_2027, sorting=None):
    """The pages of 18 December 2026 with another page of 2027 (and a page of the households
    that sort of 2027, at /680)."""

    def get(url, timeout=0):
        if url.endswith("/671"):
            return page_2027
        if url.endswith("/680") and sorting is not None:
            return sorting
        return serve_december(url)

    return get


def said(html, text):
    """A page with `text` in its content, before its list of pages."""
    at = b'<div class="childlist_cont">'
    assert html.count(at) == 1
    return html.replace(at, text.encode() + at)


def linking(html, number, text):
    """A page whose list of pages links one more, first."""
    start = html.index(b'<ul class="menu-list">', html.index(b'"childlist_cont"')) + 22
    link = f'<li><a href="/x/2027-m./{number}"><span class="text">{text}</span></a></li>'
    return html[:start] + link.encode() + html[start:]


# A section of a schedule, as the schedule pages have them.
SECTION = (
    '<div class="topic-title-wrapper"><div class="topic-title"><h4 class="text">Gilučių k.</h4>'
    '</div><div class="topic-description"><table><tr><td>2027 m.</td><td>Dienos</td></tr>'
    "<tr><td>Sausis</td><td>05</td></tr></table></div></div>"
)
UNTITLED = (
    '<div class="topic-title-wrapper"><div class="topic-title"><h4 class="text"></h4></div>'
    '<div class="topic-description"><p>Sausio 5 d.</p></div></div>'
)
# A schedule as a picture, a file or a frame: what eku.lt's other pages publish so (a PDF
# linked by its icon alone, as its heating schedules are).
UPLOADS = "/data/public/uploads/2026/12"
MEDIA = {
    f'<p><img src="{UPLOADS}/grafikas-2027.png" alt=""></p>': f"<img {UPLOADS}/grafikas-2027.png>",
    f'<p><a href="{UPLOADS}/grafikas-2027.pdf"><img src="/images/pdf.png"></a></p>': (
        f"<a {UPLOADS}/grafikas-2027.pdf>"
    ),
    '<iframe src="https://docs.google.com/x/preview"></iframe>': (
        "<iframe https://docs.google.com/x/preview>"
    ),
    f'<embed src="{UPLOADS}/grafikas-2027.pdf" type="application/pdf">': (
        f"<embed {UPLOADS}/grafikas-2027.pdf>"
    ),
    f'<object data="{UPLOADS}/grafikas-2027.pdf"></object>': (
        f"<object {UPLOADS}/grafikas-2027.pdf>"
    ),
}


def own(title, what):
    page = f"2027 m.: content of its own on the page '{title}'"
    return f"{page}: {what!r}; the page of 2027 isn't read yet"


def test_what_comes_on_the_empty_page_isnt_hidden_by_its_known_warning():
    """The warning about the empty page of 2027, acknowledged in known-warnings.json, holds only
    while the page lists nothing we read: whatever else it gets is read, or warned about in
    other words (new: ScheduleDataNewWarnings), or fails the build from 1 January."""
    known = {EMPTY_2027}
    page_2027 = fixture("elektrenai/2027.html")

    def warnings_of(get):
        files, warnings = elektrenai.download(date(2026, 12, 18), 31, get)
        assert [f.year for f, _ in files] == [2026, 2026]
        return warnings

    def new(get):
        found = warnings_of(get)
        assert status.new_warnings(found, known) == [w for w in found if w != EMPTY_2027]
        return found

    # The households that don't sort: not read, the known warning stays.
    not_read = linking(page_2027, 681, "Nerūšiuoju buitinių atliekų")
    assert warnings_of(with_2027(not_read)) == [EMPTY_2027]
    # A notice on the page itself.
    notice = said(page_2027, "<p>Grafikai bus paskelbti vėliau.</p>")
    assert new(with_2027(notice)) == [own("2027 m.", "Grafikai bus paskelbti vėliau.")]
    with pytest.raises(elektrenai.NotListed, match="content of its own on the page '2027 m.'"):
        elektrenai.download(date(2027, 1, 5), 31, with_2027(notice))
    # A schedule on the page itself, not under the households that sort; a section without a
    # title.
    assert new(with_2027(said(page_2027, SECTION))) == [own("2027 m.", "Gilučių k.")]
    assert new(with_2027(said(page_2027, UNTITLED))) == [
        own("2027 m.", "a section without a title")
    ]
    # A picture, a file or a frame on the page itself.
    for html, what in MEDIA.items():
        assert new(with_2027(said(page_2027, html))) == [own("2027 m.", what)]
    # A schedule linked by the page itself: a page of no kind we read, besides.
    linked = linking(page_2027, 682, "Buitinių atliekų išvežimo grafikas")
    no_kind = f"2027 m.: a page of no kind we read: '{HOUSEHOLD}'"
    assert new(with_2027(linked)) == [no_kind, EMPTY_2027]
    # Two pages of the households that sort, and another link.
    sorting_listed = linking(page_2027, 680, "Rūšiuoju buitinės atliekas")
    twice = linking(linking(sorting_listed, 684, "Rūšiuoju buitinės atliekas"), 682, HOUSEHOLD)
    assert new(with_2027(twice)) == [
        no_kind,
        "2027 m.: 2 pages of the households that sort their waste; the page of 2027 isn't read yet",
    ]
    # The page of the households that sort with no schedules linked yet: nothing to read yet,
    # the known warning; with one of the two, or another link, or content of its own: new.
    sorting = fixture("elektrenai/2026-rusiuoju.html").replace(b"2026 m.", b"2027 m.")
    start = sorting.index(b'<ul class="menu-list">', sorting.index(b'"childlist_cont"')) + 22
    empty = sorting[:start] + sorting[sorting.index(b"</ul>", start) :]
    assert warnings_of(with_2027(sorting_listed, empty)) == [EMPTY_2027]
    one = sorting[: sorting.index(b"<li", start)] + sorting[sorting.index(b"</li>", start) + 5 :]
    assert new(with_2027(sorting_listed, one)) == [
        "2027 m.: schedules of ['packaging'], expected mixed waste and packaging; the page of "
        "2027 isn't read yet"
    ]
    assert new(with_2027(sorting_listed, linking(one, 683, "Grafikas 2027")))[0] == (
        "2027 m.: a page of no kind we read: 'Grafikas 2027'"
    )
    assert new(with_2027(linking(sorting_listed, 682, HOUSEHOLD), empty)) == [no_kind, EMPTY_2027]
    assert new(with_2027(sorting_listed, linking(empty, 683, "Grafikas 2027"))) == [
        "2027 m.: a page of no kind we read: 'Grafikas 2027'",
        EMPTY_2027,
    ]
    title = "Rūšiuoju buitinės atliekas"
    noted = said(sorting, "<p>Grafikai galioja nuo sausio 1 d.</p>")
    assert new(with_2027(sorting_listed, noted)) == [own(title, "Grafikai galioja nuo sausio 1 d.")]
    picture, what = next(iter(MEDIA.items()))
    assert new(with_2027(sorting_listed, said(empty, picture))) == [own(title, what)]


def test_this_years_page_is_read_as_soon_as_it_lists_its_schedules():
    """In January, with last year's page still in the list."""

    def as_2027(copy):
        return fixture(f"elektrenai/{copy}").replace(b"2026 m.", b"2027 m.")

    listed = linking(fixture("elektrenai/2027.html"), 680, "Rūšiuoju buitinės atliekas")
    get = with_2027(listed, as_2027("2026-rusiuoju.html"))
    files, warnings = elektrenai.download(date(2027, 1, 20), 31, get)
    assert [f.year for f, _ in files] == [2027, 2027]
    assert warnings == []


def test_this_years_page_with_something_we_cant_read_fails():
    """Only an empty page waits: anything on it may be this year's schedule."""
    january = date(2027, 1, 5)
    page_2027 = fixture("elektrenai/2027.html")
    for html in ["<p>Grafikas keisis.</p>", SECTION, *MEDIA]:
        with pytest.raises(elektrenai.NotListed, match="content of its own"):
            elektrenai.download(january, 31, with_2027(said(page_2027, html)))
    # One schedule of the two.
    listed = linking(page_2027, 680, "Rūšiuoju buitinės atliekas")
    sorting = fixture("elektrenai/2026-rusiuoju.html").replace(b"2026 m.", b"2027 m.")
    start = sorting.index(b'<ul class="menu-list">', sorting.index(b'"childlist_cont"')) + 22
    empty = sorting[:start] + sorting[sorting.index(b"</ul>", start) :]
    # None of them yet: last year's.
    files, warnings = elektrenai.download(january, 31, with_2027(listed, empty))
    assert [f.year for f, _ in files] == [2026, 2026]
    assert warnings == [EMPTY_2027]
    one = linking(empty, 681, PACKAGING)
    with pytest.raises(elektrenai.NotListed, match="schedules of \\['packaging'\\]"):
        elektrenai.download(january, 31, with_2027(listed, one))
    # A link of no kind we read is reported next to last year's schedules.
    odd = linking(page_2027, 682, "Grafikas 2027")
    files, warnings = elektrenai.download(january, 31, with_2027(odd))
    assert [f.year for f, _ in files] == [2026, 2026]
    assert warnings == ["2027 m.: a page of no kind we read: 'Grafikas 2027'", EMPTY_2027]


def test_last_years_own_warnings_and_a_later_year_in_the_list():
    """In January 2027, with an empty page of 2027 and one of 2028 already."""

    def get(url, timeout=0):
        if url.endswith("/569"):
            return linking(serve_december(url), 690, "2028 m.")
        if url.endswith("/690"):
            return fixture("elektrenai/2027.html").replace(b"2027 m.", b"2028 m.")
        if url.endswith("/652"):
            return linking(serve_december(url), 691, "Grafikas")
        return serve_december(url)

    files, warnings = elektrenai.download(date(2027, 1, 5), 31, get)
    assert [f.year for f, _ in files] == [2026, 2026]
    assert warnings == [
        EMPTY_2027,
        "2026 m.: a page of no kind we read: 'Grafikas'",
        EMPTY_2027.replace("2027", "2028"),
    ]


def test_content_of_its_own_on_the_list_of_years_is_reported():
    """A schedule posted there, next to an empty page of the year, would be missed."""
    start = fixture("elektrenai/grafikai-2026-12-18.html")
    for html, what in [
        ("<p>Grafikas keisis.</p>", "Grafikas keisis."),
        (SECTION, "Gilučių k."),
        *MEDIA.items(),
    ]:

        def get(url, timeout=0, text=html):
            return said(start, text) if url.endswith("/569") else serve_december(url)

        for today in (date(2026, 12, 18), date(2027, 1, 5)):
            files, warnings = elektrenai.download(today, 31, get)
            assert [f.year for f, _ in files] == [2026, 2026]
            own_there = f"Atliekų išvežimo grafikai: content of its own: {what!r}; not read"
            assert warnings == [own_there, EMPTY_2027]


def test_an_empty_page_of_this_year_without_an_earlier_one_fails():
    def get(url, timeout=0):
        html = serve_december(url)
        # The list without its page of 2026 (its link's text is no year).
        return html.replace(b">2026 m.<", b">Archyvas<") if url.endswith("/569") else html

    with pytest.raises(elektrenai.NothingYet):
        elektrenai.download(date(2027, 1, 5), 31, get)


def test_this_years_pages_with_content_of_their_own_fail():
    def changing(number, text):
        def get(url, timeout=0):
            return said(serve(url), text) if url.endswith(number) else serve(url)

        return get

    # The page of 2026 and its page of the households that sort.
    for number in ("/652", "/654"):
        for html, what in [
            ("<p>Grafikas keisis.</p>", "Grafikas keisis."),
            (SECTION, "Gilučių k."),
            *MEDIA.items(),
        ]:
            with pytest.raises(elektrenai.NotListed, match=re.escape(f": {what!r}")):
                elektrenai.download(TODAY, 31, changing(number, html))


def test_a_page_titled_otherwise_or_of_another_year_fails():
    source, content = page("household")
    with pytest.raises(ValueError, match="is titled 'Buitinių atliekų išvežimo grafikas'"):
        elektrenai.parse_file(
            elektrenai.SchedulePage("household", "u", "x", year=2026, title=PACKAGING), content
        )
    with pytest.raises(ValueError, match="isn't under the page of 2027"):
        elektrenai.parse_file(
            elektrenai.SchedulePage("household", "u", "x", year=2027, title=HOUSEHOLD), content
        )


# --- the tables ------------------------------------------------------------------


def test_the_mixed_waste_tables():
    areas = {a.name: a for a in parsed("household").areas}
    assert len(areas) == 13 and {a.kind for a in areas.values()} == {"household"}
    # "2026 m. | Dienos (over two columns)": twice a month.
    town = areas[
        "Elektrėnų individualių namų kvartalo, Abromiškių k. – Orio g., Perkūnkiemio g. "
        "Alinkos k., Sabališkių k., Šarkinės k."
    ]
    assert len(town.dates) == 24 and town.weekday == "Ketvirtadienis"
    assert sorted(town.dates)[:3] == [date(2026, 1, 8), date(2026, 1, 22), date(2026, 2, 5)]
    assert max(town.dates) == date(2026, 12, 17)
    # Once a month, on Tuesdays and Thursdays: no weekday.
    vievis = areas["Vievio miesto individualūs namai"]
    assert len(vievis.dates) == 12 and vievis.weekday is None
    assert {a.district for a in areas.values()} == {"Elektrėnų sav."}


def test_the_packaging_tables_of_months_and_of_dates():
    areas = {(a.kind, a.name): a for a in parsed("packaging").areas}
    # Nine routes of packaging and glass, and Dumblikas' packaging.
    kinds = sorted(kind for kind, _ in areas)
    assert kinds == ["glass"] * 9 + ["packaging"] * 10
    # "Mėnuo | Popierius-Plastikas | Stiklas" with "22 d." and "-".
    town = next(a for (k, n), a in areas.items() if k == "glass" and n.startswith("Elektrėnų"))
    assert sorted(town.dates) == [
        date(2026, 3, 17),
        date(2026, 6, 30),
        date(2026, 9, 24),
        date(2026, 12, 22),
    ]
    # "STIKLAS | PLASTIKAS IR POPIERIUS" with "2026-01-27".
    glass = areas[("glass", "Vievio miesto individualūs namai")]
    assert sorted(glass.dates) == [
        date(2026, 2, 4),
        date(2026, 5, 6),
        date(2026, 8, 5),
        date(2026, 11, 3),
    ]
    packaging = areas[("packaging", "Vievio miesto individualūs namai")]
    assert len(packaging.dates) == 12 and packaging.weekday == "Antradienis"


def test_the_village_whose_packaging_is_collected_a_day_earlier():
    areas = parsed("packaging").areas
    route = "Vievio seniūnijos Balceriškių, Baltamiškio, Burbiškių, {}Joteliūnų, Kazimieriškių"
    glass = next(a for a in areas if a.kind == "glass" and a.name.startswith(route.format("")[:40]))
    assert glass.name.startswith(route.format("Dumbliko, "))
    packaging = next(a for a in areas if a.name.startswith(route.format("")))
    dumblikas = next(a for a in areas if a.name == "Vievio seniūnijos Dumbliko kaimas")
    assert (dumblikas.kind, packaging.kind) == ("packaging", "packaging")
    assert min(packaging.dates) == date(2026, 1, 22) and min(dumblikas.dates) == date(2026, 1, 21)
    assert {d.toordinal() + 1 for d in dumblikas.dates} == {d.toordinal() for d in packaging.dates}
    assert dumblikas.weekday == "Trečiadienis"


def test_last_years_pages_read_too():
    # Other spellings and cells ("2 d."), the same layouts.
    assert len(parsed("household", 2025).areas) == 13
    assert len(parsed("packaging", 2025).areas) == 18


MONTHS = "Sausis Vasaris Kovas Balandis Gegužė Birželis Liepa Rugpjūtis Rugsėjis Spalis Lapkritis"


def test_strict_tables():
    def dates(*rows, kinds=("household",), year=2026):
        cells = [[elektrenai._Cell([text]) for text in row] for row in rows]
        return elektrenai._table(cells, year, kinds, "x")

    # The first Tuesday of each month of 2026.
    tuesdays = ["06", "03", "03", "07", "05", "02", "07", "04", "01", "06", "03", "01"]
    months = [*MONTHS.split(), "Gruodis"]
    good = [("2026 m.", "Dienos"), *zip(months, tuesdays, strict=True)]
    # "Dienos" over two columns: twice a month, two weeks apart.
    double = [[elektrenai._Cell(["2026 m."]), elektrenai._Cell(["Dienos"], colspan=2)]]
    double += [
        [elektrenai._Cell([m]), elektrenai._Cell([d]), elektrenai._Cell([str(int(d) + 14)])]
        for m, d in good[1:]
    ]
    assert len(elektrenai._table(double, 2026, ("household",), "x")["household"]) == 24
    assert len(dates(*good)["household"]) == 12
    # "2026" without "m." (the page of households that don't sort has it).
    assert len(dates(("2026", "Dienos"), *good[1:])["household"]) == 12
    with pytest.raises(ValueError, match="a table of 2025 on the page of 2026"):
        dates(("2025 m.", "Dienos"), *good[1:])
    with pytest.raises(ValueError, match=r"months \[2, 1"):
        dates(good[0], good[2], good[1], *good[3:])
    with pytest.raises(ValueError, match="not days: '5 ir 19'"):
        dates(*good[:5], ("Gegužė", "5 ir 19"), *good[6:])
    with pytest.raises(ValueError, match="day 30 of 2026-02"):
        dates(good[0], good[1], ("Vasaris", "30"), *good[3:])
    with pytest.raises(ValueError, match="a column of 'Maistas'"):
        dates(("Mėnuo", "Popierius", "Maistas"), ("Sausis", "6", "8"), kinds=("packaging", "glass"))
    with pytest.raises(ValueError, match="expected"):
        dates(("Mėnuo", "Popierius"), *good[1:], kinds=("packaging", "glass"))
    with pytest.raises(ValueError, match="2025-02-04 on the page of 2026"):
        dates(("STIKLAS", "PLASTIKAS"), ("2025-02-04", ""), kinds=("glass", "packaging"))
    with pytest.raises(ValueError, match="not a date: '4 vasario'"):
        dates(("STIKLAS", "PLASTIKAS"), ("4 vasario", ""), kinds=("glass", "packaging"))
    with pytest.raises(ValueError, match="no glass dates"):
        dates(("STIKLAS", "PLASTIKAS"), ("", "2026-02-04"), kinds=("glass", "packaging"))
    # 2026's Tuesdays are Saturdays and Sundays in 2024.
    with pytest.raises(ValueError, match="weekends"):
        dates(("Mėnuo", "Dienos"), *good[1:], year=2024)


def test_notes_and_text_outside_the_tables():
    source, content = page("packaging")
    html = content.decode("utf-8")
    note = "<p>Rūšiuojamų atliekų išvežimas nemokamas.</p>"
    assert note in html
    moved = html.replace(note, "<p>Gruodžio 22 d. išvežimas perkeliamas.</p>", 1)
    with pytest.raises(ValueError, match="a note next to the table: 'Gruodžio 22 d."):
        elektrenai.parse_file(source, moved.encode())
    source, content = page("household")
    html = content.decode("utf-8")
    loose = html.replace('<div class="topicslist">', "<p>Grafikas gali keistis.</p><div>", 1)
    with pytest.raises(ValueError, match="text outside the schedules: 'Grafikas gali keistis.'"):
        elektrenai.parse_file(source, loose.encode())


# --- the framed pages ----------------------------------------------------------

# The pages of 2027 as eku.lt had them on 31 December 2026: the schedules are pages in a frame.
PAGES_2027 = {
    "569": "grafikai-2026-12-18.html",
    "671": "2027-su-grafikais.html",
    "676": "2027-rusiuoju.html",
    "677": "2027-buitiniu.html",
    "679": "2027-antriniu.html",
    "2027_rusiuojantiems.html": "2027-buitiniu-frame.html",
    "kitos.html": "2027-antriniu-frame.html",
}
FRAMES = "https://www.eku.lt/data/public/uploads/2026/12"


def serve_2027(url, timeout=0):
    name = url.rsplit("/", 1)[-1]
    return fixture(f"elektrenai/{PAGES_2027[name]}") if name in PAGES_2027 else serve(url)


def changing(number, old, new):
    """The pages of 2027, one of them changed."""

    def get(url, timeout=0):
        html = serve_2027(url)
        if url.endswith(f"/{number}"):
            assert old.encode() in html
            html = html.replace(old.encode(), new.encode(), 1)
        return html

    return get


def framed(kind, change=None, old="", new=""):
    """A framed page of 2027 read, after `change` of its rows and `old` written as `new`."""
    title, copy = (HOUSEHOLD, "buitiniu") if kind == "household" else (PACKAGING, "antriniu")
    html = fixture(f"elektrenai/2027-{copy}-frame.html").decode()
    if change:
        start = html.index("const DATA=") + len("const DATA=")
        found, end = json.JSONDecoder().raw_decode(html, start)
        change(found)
        html = html[:start] + json.dumps(found, ensure_ascii=False) + html[end:]
    assert old in html
    source = elektrenai.SchedulePage(
        kind, "https://www.eku.lt/677", copy, year=2027, title=title, frame=f"{FRAMES}/x.html"
    )
    return elektrenai.parse_file(source, html.replace(old, new, 1).encode())


def build_2027(today, get=serve_2027):
    files, warnings = elektrenai.download(today, 31, get)
    registry = Registry.load(FIXTURES / REGISTRY)
    data, more = build_dataset(files, registry, today, 31, elektrenai.SOURCE)
    return data, warnings + more


def test_finds_the_framed_pages():
    files, warnings = elektrenai.download(date(2027, 1, 1), 31, serve_2027)
    assert [(f.kind, f.year, f.url.rsplit("/", 1)[-1], f.frame) for f, _ in files] == [
        ("household", 2027, "677", f"{FRAMES}/2027_rusiuojantiems.html"),
        ("packaging", 2027, "679", f"{FRAMES}/kitos.html"),
    ]
    assert warnings == []
    # Next to 2026's, whose pages have their tables.
    files, warnings = elektrenai.download(date(2026, 12, 31), 31, serve_2027)
    assert [(f.year, bool(f.frame)) for f, _ in files] == [
        (2026, False),
        (2026, False),
        (2027, True),
        (2027, True),
    ]
    assert warnings == []


def test_the_routes_of_the_framed_pages():
    """The places with the same days are a route: 13 of mixed waste and 9 of packaging and
    glass, as the tables of 2026 have."""
    household = framed("household")
    areas = {a.name: a for a in household.areas}
    assert len(areas) == 13 and household.warnings == []
    town = areas[
        "Abromiškių k. (Orio g. ir Perkūnkiemio g.), Alinkos k., Elektrėnų m. (individualių namų "
        "kvartalas), Sabališkių k., Šarkinės k."
    ]
    # "07, 21": twice a month.
    assert len(town.dates) == 24 and town.weekday == "Ketvirtadienis"
    assert sorted(town.dates)[:3] == [date(2027, 1, 7), date(2027, 1, 21), date(2027, 2, 4)]
    assert max(town.dates) == date(2027, 12, 16)
    # The villages of an eldership that their rows name, and its town.
    assert [name[:40] for name in areas if name.startswith("Viev")] == [
        "Vievio seniūnijos Alesninkų k., Ausieniš",
        "Vievio seniūnijos Balceriškių k., Baltam",
        "Vievis, individualūs namai",
    ]
    packaging = framed("packaging")
    kinds = sorted(a.kind for a in packaging.areas)
    assert kinds == ["glass"] * 9 + ["packaging"] * 9 and packaging.warnings == []
    vievis = {a.kind: a for a in packaging.areas if a.name == "Vievis (individualūs namai)"}
    assert sorted(vievis["glass"].dates) == [
        date(2027, 2, 3),
        date(2027, 5, 5),
        date(2027, 8, 4),
        date(2027, 11, 3),
    ]
    assert len(vievis["packaging"].dates) == 12
    assert min(vievis["packaging"].dates) == date(2027, 1, 26)


def test_the_places_of_the_framed_pages():
    data, warnings = build_2027(date(2027, 1, 1))
    # Elektrėnai's houses, but Marių g. ("Marių g. (Elektrėnų m.)").
    (row,) = rows(data, "Elektrėnai")
    assert row["dates"][0] == "2027-01-07"
    (row,) = rows(data, "Elektrėnai", street="Marių g.")
    assert row["dates"][0] == "2027-01-12" and row["name"].startswith("Baubonių k., Belezų k.,")
    (row,) = rows(data, "Elektrėnai", "packaging", street="Marių g.")
    assert row["dates"][0] == "2027-01-04"
    # "Vievis, individualūs namai", "Vievis (individualūs namai)": the town.
    for waste, first in (("household", "01-05"), ("packaging", "01-26"), ("glass", "02-03")):
        (row,) = rows(data, "Vievis", waste)
        assert row["dates"][0] == f"2027-{first}"
    # "Abromiškių k. (Orio g. ir Perkūnkiemio g.)", and the rest of the village.
    for street in ("Orio g.", "Perkūnkiemio g."):
        (row,) = rows(data, "Abromiškės", street=street)
        assert row["dates"][:2] == ["2027-01-07", "2027-01-21"]
    (row,) = rows(data, "Abromiškės")
    assert row["dates"][:2] == ["2027-01-07", "2027-02-04"]
    # "Naujalaukio k.", "Naujalaukio k. I": two villages.
    for name in ("Naujalaukis", "Naujalaukis I"):
        (row,) = rows(data, name, "packaging")
        assert row["dates"][0] == "2027-01-14"
    # 2026 listed these on two routes, 2027 on one.
    (row,) = rows(data, "Skynimai")
    assert row["dates"][0] == "2027-01-12"
    # Dumblikas has a row of its own: no day earlier.
    (row,) = rows(data, "Dumblikas", "packaging")
    assert row["dates"][0] == "2027-01-21"
    # What the register doesn't have, as in 2026: the same warnings, but the row's own name.
    assert sorted(warnings) == sorted(
        ["not linked to any settlement: household: sodų „Klevas“"]
        + [
            f"not a settlement or a street: {kind}: Elektrėnų sav.: {name}"
            for kind in ("household", "packaging", "glass")
            for name in (
                "Paalkių k.",
                "Senųjų Abromiškių k.",
                "Senųjų Sabališkių k.",
                'SB "Klevas"',
            )
        ]
    )


def test_the_eldership_a_row_names():
    """The register has a Būda in Vievio sen. and one in Kietaviškių sen."""

    def one_more(found):
        row = next(r for r in found if r["name"] == "Dumbliko k.")
        assert row["kind"] == "Mišrios buitinės atliekos (Vievio seniūnija)"
        found.append(row | {"name": "Būdos k."})

    parsed_rows = framed("household", one_more)
    source = elektrenai.SchedulePage("household", "u", "x", year=2027)
    registry = Registry.load(FIXTURES / REGISTRY)
    data, _ = build_dataset(
        [(source, b""), (page("packaging")[0], b"")],
        registry,
        date(2027, 1, 1),
        400,
        elektrenai.replace(
            elektrenai.SOURCE,
            parse=lambda s, _: parsed_rows if s.kind == "household" else parsed("packaging"),
            combine=None,
        ),
    )
    (row,) = rows(data, "Būda", district="Vievio")
    assert "Būdos k." in row["name"]
    assert "household" not in place(data, "Būda", district="Kietaviškių").get("schedule", {})


def test_the_framed_pages_continue_this_years_routes():
    """On 31 December: the routes with the same places have the pickups of both years."""
    data, warnings = build_2027(date(2026, 12, 31))
    (row,) = rows(data, "Gilučiai")
    assert row["dates"][:2] == ["2026-12-01", "2027-01-05"] and len(row["dates"]) == 13
    (row,) = rows(data, "Vievis", "packaging")
    assert row["dates"][:2] == ["2026-12-22", "2027-01-26"]
    # Elektrėnai's packaging route of 2027 has no Sabališkės: its dates come on 1 January.
    (row,) = rows(data, "Elektrėnai", "packaging")
    assert row["dates"] == ["2026-12-15"]
    assert [w[:75] for w in warnings if "packaging: the 2027 route" in w][0] == (
        "packaging: the 2027 route 'Abromiškių k., Aleksandriškių k., Aliniškių k., "[:75]
    )


def test_only_a_frame_of_the_site_alone_on_its_page_is_read():
    january = date(2027, 1, 5)
    src = 'src="/data/public/uploads/2026/12/kitos.html"'
    for other in (
        "https://example.lt/data/public/uploads/2026/12/kitos.html",
        "//example.lt/kitos.html",
        "http://www.eku.lt/data/public/uploads/2026/12/kitos.html",
    ):
        with pytest.raises(ValueError, match="a frame of another site: "):
            elektrenai.download(january, 31, changing("679", src, f'src="{other}"'))
    # A notice, a second frame, a picture or a section next to it.
    at = '<div class="plain_content formatted_text">'
    for more in (
        "<p>Sausio 4 d. nevežama.</p>",
        '<iframe src="/x.html"></iframe>',
        '<img src="/x.png">',
        SECTION,
    ):
        with pytest.raises(ValueError, match="a frame and other content"):
            elektrenai.download(january, 31, changing("679", at, at + more))
    # The page of another kind or year, as for the tables.
    with pytest.raises(ValueError, match="is titled"):
        elektrenai.download(
            january, 31, changing("679", '"main_title"> Antrinių', '"main_title"> Kitų')
        )
    with pytest.raises(ValueError, match="isn't under the page of 2027"):
        elektrenai.download(
            january,
            31,
            lambda url: (
                serve_2027(url).replace(b">2027 m.</a>", b">2026 m.</a>")
                if url.endswith("/677")
                else serve_2027(url)
            ),
        )


def test_the_day_a_page_was_published_is_no_content():
    day = '<div class="content_date">2026-12-29</div>'
    assert elektrenai._Page.read(serve_2027("/677")).loose == []
    get = changing("677", day, '<div class="content_date">Nuo 2027-02-01</div>')
    with pytest.raises(ValueError, match="other content: .*'Nuo 2027-02-01'"):
        elektrenai.download(date(2027, 1, 5), 31, get)
    # Nor on the pages above, where content of their own leaves the year out.
    at = '<div class="childlist_cont">'
    files, warnings = elektrenai.download(
        date(2026, 12, 31), 31, changing("671", at, "Grafikai" + day + at)
    )
    assert [f.year for f, _ in files] == [2026, 2026]
    assert warnings == [own("2027 m.", "Grafikai")]
    files, _ = elektrenai.download(date(2026, 12, 31), 31, changing("671", at, day + at))
    assert [f.year for f, _ in files] == [2026, 2026, 2027, 2027]


def test_a_framed_page_of_another_schedule_fails():
    heading = "<h1>2027 m. mišrių komunalinių atliekų surinkimo grafikai rūšiuojantiems"
    for other in (
        heading.replace("2027", "2026"),
        # The page of the households that don't sort has the days of both.
        heading.replace("rūšiuojantiems", "atliekų nerūšiuojantiems"),
        heading.replace("mišrių komunalinių", "rūšiuojamų"),
    ):
        with pytest.raises(ValueError, match="a framed page of "):
            framed("household", None, heading, other)
    with pytest.raises(ValueError, match="a framed page of "):
        framed("packaging", None, "<h1>2027 m. rūšiuojamų", "<h1>2027 m. maisto")


def test_strict_rows_of_a_framed_page():
    def setting(**values):
        return lambda found: found[0].update(values)

    good = [f"{d:02}" for d in (5, 2, 2, 6, 4, 1, 6, 3, 7, 5, 2, 7)]
    framed("household", setting(days=good))
    for days, error in (
        (good[:11], "not twelve months"),
        ("121212121212", "not twelve months"),
        ([5, *good[1:]], "not days: 5"),
        (["5 ir 19", *good[1:]], "not days: '5 ir 19'"),
        (["05, ", *good[1:]], "not days: '05, '"),
        ([good[0], "30", *good[2:]], "day 30 of 2027-02"),
        ([""] * 12, "no dates"),
        # The days of 2022: weekends in 2027.
        (["02", "06", "06", "03", "01", "05", "03", "07", "04", "02", "06", "04"], "weekends"),
    ):
        with pytest.raises(ValueError, match=error):
            framed("household", setting(days=days))
    with pytest.raises(ValueError, match="no dates"):
        framed("packaging", setting(glass=[""] * 12))
    # Fields it doesn't have, or has more, or has twice, or no text.
    for change in (
        setting(until="2027-06-30"),
        lambda found: found[0].pop("note"),
        lambda found: found.insert(0, ["Abromiškių k."]),
    ):
        with pytest.raises(ValueError, match="a row of other fields"):
            framed("household", change)
    with pytest.raises(ValueError, match="a field twice in one row"):
        framed("household", None, '"note": ""', '"note": "", "note": "Nevežama."')
    for change in (setting(name=" "), setting(note=None)):
        with pytest.raises(ValueError, match="a row without its texts"):
            framed("household", change)
    with pytest.raises(ValueError, match="no schedules"):
        framed("household", lambda found: found.clear())
    # One place twice: with the same days it is one, with others we can't tell.
    names = [a.name for a in framed("household", lambda found: found.append(found[0])).areas]
    assert names == [a.name for a in framed("household").areas]
    with pytest.raises(ValueError, match="'Abromiškių k.': twice, with other days"):
        framed("household", lambda found: found.append(found[0] | {"days": good}))
    # The days are of the months in their order; the rows are JSON, once.
    with pytest.raises(ValueError, match="months "):
        framed("household", None, '"Sausis", "Vasaris"', '"Vasaris", "Sausis"')
    with pytest.raises(ValueError, match="not JSON"):
        framed("household", None, 'DATA=[{"name"', "DATA=[{name")
    with pytest.raises(ValueError, match="2 values of DATA"):
        framed("household", None, "const DATA=", "let DATA=[];DATA=")
    with pytest.raises(ValueError, match="0 values of DATA"):
        framed("household", None, "const DATA=", "const ROWS=")
    # And end there: more rows can follow them in the script.
    for more in ('.concat([{"name": "Gilučių k."}])', "\n  .slice(5)", " || []"):
        with pytest.raises(ValueError, match="DATA goes on after its value"):
            framed("household", None, ", MONTHS=", f"{more}, MONTHS=")
    # A row of other waste isn't mixed waste.
    with pytest.raises(ValueError, match="not a schedule of mixed waste: 'Maisto atliekos'"):
        framed("household", setting(kind="Maisto atliekos"))


def test_texts_of_a_framed_page_we_dont_know_are_reported():
    """Its rows are read, and the warning is new (ScheduleDataNewWarnings): the text may move a
    pickup."""

    def reported(kind, *change):
        result = framed(kind, *change)
        assert len(result.areas) == len(framed(kind).areas)
        return result.warnings

    def setting(**values):
        def change(found):
            for row in found[:3]:
                row.update(values)

        return change

    notice = "Gruodžio 24 d. išvežimas perkeliamas į 23 d."
    assert reported("household", setting(note=notice)) == [
        f"buitiniu: a note we don't read: {notice!r}"
    ]
    # Next to one we know.
    known = "Rūšiuojamų atliekų išvežimas nemokamas."
    assert reported("packaging", setting(note=f"{known} {notice}")) == [
        f"antriniu: a note we don't read: {f'{known} {notice}'!r}"
    ]
    assert reported("household", setting(kind="Buitinių atliekų grafikas iki birželio")) == [
        "buitiniu: a schedule we don't know: 'Buitinių atliekų grafikas iki birželio'"
    ]
    text = "buitiniu: a text of the framed page we don't read: "
    for html, said_there in (
        (f"<p>{notice}</p>", notice),
        (f"<div><b>Dėmesio!</b> {notice}</div>", f"Dėmesio! {notice}"),
        ('<img src="/x.png" alt="">', "<img /x.png>"),
        ('<iframe src="/x.html"></iframe>', "<iframe /x.html>"),
    ):
        for at in ("</header>", '<section class="panel">', "<footer>", "<script>"):
            assert reported("household", None, at, html + at) == [text + repr(said_there)]
    # A label, a choice or a button of other words, one left open too.
    for old in ("Ieškoti gyvenvietės", "Pasirinkite gyvenvietę...</option>", "Spausdinti grafiką"):
        assert reported("household", None, old, notice) == [text + repr(notice)]


def test_a_script_we_dont_know_is_reported():
    """The script draws the page: it can change the rows, or say more than they do."""
    text = "buitiniu: a script of the framed page we don't know: "
    found = set()
    for old, new in (
        ("const search=", 'DATA[0].days[0]="08";const search='),
        ("const search=", 'DATA.push({name:"Gilučių k."});const search='),
        ("const search=", 'const DATA2=[{"name": "Gilučių k."}];const search='),
        ("</script>", "</script><script>DATA.pop()</script>"),
        ("'Kontaktai šiai gyvenvietei'", "'Gruodžio 24 d. išvežimas perkeliamas'"),
    ):
        result = framed("household", None, old, new)
        assert len(result.areas) == 13 and len(result.warnings) == 1
        assert result.warnings[0].startswith(text)
        found.add(status.normalise(result.warnings[0]))
    assert len(found) == 5  # each is a new warning, also after another one was acknowledged
    (warning,) = framed(
        "household", None, "</body>", '<script src="/x.js"></script></body>'
    ).warnings
    assert warning == "buitiniu: a text of the framed page we don't read: '<script /x.js>'"
    # Its line breaks are no change.
    assert framed("household", None, "\nfunction fill", "\r\n\nfunction fill").warnings == []


def test_the_copy_keeps_the_framed_pages(tmp_path, monkeypatch):
    today = date(2026, 12, 31)
    copy = tmp_path / "copy"
    monkeypatch.setattr(elektrenai.http, "get", serve_2027)
    assert elektrenai.save_copy(copy, today)
    index = json.loads((copy / "copy.json").read_text(encoding="utf-8"))
    household = "frame-data-public-uploads-2026-12-2027_rusiuojantiems.html"
    packaging = "frame-data-public-uploads-2026-12-kitos.html"
    assert index["files"][4:] == ["671", "676", "677", household, "679", packaging]
    # The build from the copy is the build from the pages.
    january = date(2027, 1, 1)
    data, warnings = build_2027(january)
    monkeypatch.setattr(elektrenai, "COPY_DIR", copy)
    not_the_page = {"569": NOT_THE_PAGE}
    monkeypatch.setattr(
        elektrenai.http,
        "get",
        lambda url, timeout=0: not_the_page.get(url.rsplit("/", 1)[-1]) or serve_2027(url),
    )
    copied, more = build_2027(january, None)
    assert "used the copy from 2026-12-31" in more[0]
    # But only the site's own pages show that 2028 isn't posted (not_posted.py).
    assert data.pop("notPosted") == ["glass", "household", "packaging"]
    assert "notPosted" not in copied
    assert (copied | {"generatedAt": ""}, more[1:]) == (data | {"generatedAt": ""}, warnings)
    # So it is where the site answers a framed page alone without it.
    not_the_page = {"kitos.html": NOT_THE_PAGE}
    _, warnings = elektrenai.download(today, 31)
    assert f"unavailable ({FRAMES}/kitos.html: not its page (it answered" in warnings[0]

    # The schedule pages' own markup is no change now; the framed pages' content is.
    def saved(get):
        monkeypatch.setattr(elektrenai.http, "get", get)
        return elektrenai.save_copy(copy, today)

    assert not saved(changing("677", "</body>", "<!-- menu --></body>"))
    assert saved(changing("kitos.html", '"21", "23"', '"20", "23"'))
    assert saved(serve_2027)
    # One the job can't read isn't saved.
    with pytest.raises(ValueError, match="day 32"):
        saved(changing("kitos.html", '"21", "23"', '"32", "23"'))
    assert b'"21", "23"' in (copy / packaging).read_bytes()


def test_framed_pages_of_one_name_have_files_of_their_own():
    names = {
        snapshot._copy_name(elektrenai._copied_as(url))
        for url in (
            f"{FRAMES}/kitos.html",
            f"{FRAMES.replace('2026', '2027')}/kitos.html",
            "https://www.eku.lt/page.html",
            "https://www.eku.lt/2027-m./x/679",
        )
    }
    assert names == {
        "frame-data-public-uploads-2026-12-kitos.html",
        "frame-data-public-uploads-2027-12-kitos.html",
        "frame-page.html",
        "679",
    }


# --- the places ----------------------------------------------------------------


def test_counts(built):
    _, data, warnings = built
    stats = data["matching"]
    assert stats["locations"] == 246
    assert (stats["household.single"], stats["household.byStreet"]) == (164, 2)
    assert (stats["household.ambiguous"], stats["household.none"]) == (2, 78)
    assert (stats["packaging.single"], stats["packaging.byStreet"]) == (163, 1)
    assert (stats["glass.single"], stats["glass.byStreet"]) == (163, 1)
    kinds = {}
    for area in data["areas"]:
        kinds[area["kind"]] = kinds.get(area["kind"], 0) + 1
    assert kinds == {"household": 13, "packaging": 10, "glass": 9}
    assert sorted(warnings) == sorted(
        ['not linked to any settlement: household: Sodų "Klevas"']
        + [
            f"not a settlement or a street: {kind}: Elektrėnų sav.: {name}"
            for kind in ("household", "packaging", "glass")
            for name in (
                "Paalkių k.",
                "Senųjų Abromiškių k.",
                "Senųjų Sabališkių k.",
                'SB "Klevas"',
            )
        ]
    )


def test_a_village_and_its_dates(built):
    _, data, _ = built
    # Gilučiai, "Diekcioriškių k., Gabriliavos k., Gilučių k., ...": the first Tuesday of each
    # month.
    (row,) = rows(data, "Gilučiai")
    assert row["name"].startswith("Diekcioriškių k., Gabriliavos k., Gilučių k.,")
    assert (len(row["dates"]), row["dates"][0], row["dates"][-1]) == (
        12,
        "2026-01-06",
        "2026-12-01",
    )
    assert row["weekday"] == "Antradienis"
    (row,) = rows(data, "Gilučiai", "packaging")
    assert row["name"].startswith("Diekcioriškių k. Gabriliavos k. Gilučių k.")


def test_the_towns(built):
    _, data, _ = built
    # Elektrėnai: its individual houses' route, but Marių g., in the route of Belezai and others.
    (row,) = rows(data, "Elektrėnai")
    assert row["name"].startswith("Elektrėnų individualių namų kvartalo,")
    assert (len(row["dates"]), row["dates"][0], row["dates"][-1]) == (
        24,
        "2026-01-08",
        "2026-12-17",
    )
    (row,) = rows(data, "Elektrėnai", street="Marių g.")
    assert row["name"].startswith("Baubonių k., Belezų k.,")
    (row,) = rows(data, "Elektrėnai", "packaging", street="Marių g.")
    assert row["name"].startswith("Baubonių k. Belezų k.")
    (row,) = rows(data, "Elektrėnai", "glass")
    assert row["name"].startswith("Elektrėnų individualių namų kvartalo,")
    # No street gets "no pickup".
    streets = place(data, "Elektrėnai")["schedule"]["household"]["streets"]
    assert all(streets.values())
    # Vievis: its individual houses' routes, the whole town.
    for waste in ("household", "packaging", "glass"):
        (row,) = rows(data, "Vievis", waste)
        assert row["name"] == "Vievio miesto individualūs namai"
    # Semeliškės, the small town, and the village of its name.
    (town,) = rows(data, "Semeliškės", kind="mstl.")
    (village,) = rows(data, "Semeliškės", kind="k.")
    assert town is village and town["name"].startswith("Aleksandravos k., Budilių k.,")


def test_streets_of_a_village_and_villages_of_two_elderships(built):
    _, data, _ = built
    # Abromiškės: Orio g. and Perkūnkiemio g. in Elektrėnai's route, the rest in its own.
    (row,) = rows(data, "Abromiškės", street="Orio g.")
    assert row["name"].startswith("Elektrėnų individualių namų kvartalo,")
    (row,) = rows(data, "Abromiškės", street="Perkūnkiemio g.")
    assert row["name"].startswith("Elektrėnų individualių namų kvartalo,")
    (row,) = rows(data, "Abromiškės")
    assert row["name"].startswith("Abromiškių k., Geibonių k.,")
    # Packaging names all of Abromiškės in Elektrėnai's route.
    (row,) = rows(data, "Abromiškės", "packaging")
    assert row["name"].startswith("Elektrėnų individualių namų kvartalo,")
    # Navasiolkai of Semeliškių sen. and of Beižionių sen., each in its own ("(Semeliškių
    # sen.)", "(Beižonių sen.)", "(Smeliškių sen.)").
    (row,) = rows(data, "Navasiolkai", district="Semeliškių")
    assert row["name"].startswith("Aleksandravos k.,")
    (row,) = rows(data, "Navasiolkai", district="Beižionių")
    assert row["name"].startswith("Antakalnio VS.,")
    (row,) = rows(data, "Navasiolkai", "packaging", district="Beižionių")
    assert row["name"].startswith("Antakalnio VS.")
    # "Laičių k.": Laičiai of Semeliškių sen. and of Beižionių sen. (no addresses) both.
    for district in ("Semeliškių", "Beižionių"):
        (row,) = rows(data, "Laičiai", district=district)
        assert row["name"].startswith("Baubonių k.,")


def test_the_spellings(built):
    _, data, _ = built
    # "Pastrėvio Peliūnų k.": two villages.
    for name in ("Pastrėvys", "Peliūnai"):
        (row,) = rows(data, name, "packaging")
        assert row["name"].startswith("Baubonių k. Belezų k.")
    # "Srošiūnų k." (Strošiūnai), "Tvertinės k." (Tvertiniai), "Pievaičių VS.", "Sen.
    # Kietaviškių k.", "Klon. Mijaugonių k.".
    assert rows(data, "Strošiūnai")[0]["name"].startswith("Diekcioriškių k.")
    assert rows(data, "Tvertinės")[0]["name"].startswith("Aleksandravos k.")
    assert rows(data, "Pievaičiai")[0]["name"].startswith("Abromiškių k.")
    assert rows(data, "Senosios Kietaviškės")[0]["name"].startswith("Ašakienių k.")
    (row,) = rows(data, "Kloniniai Mijaugonys", "packaging")
    assert row["name"].startswith("Ašakienių k. Gilūšio k.")
    # Two lists of Vievio sen. name Skynimai and Streipūnai: the app asks.
    names = sorted(r["name"][:30] for r in rows(data, "Skynimai"))
    assert names == ["Vievio seniūnijos Baltamiškio,", "Vievio seniūnijos Ąžuolinės, A"]
    # Dumblikas: no mixed waste route names it; its packaging is a day earlier.
    assert "household" not in place(data, "Dumblikas")["schedule"]
    (row,) = rows(data, "Dumblikas", "packaging")
    assert row["name"] == "Vievio seniūnijos Dumbliko kaimas"
    (row,) = rows(data, "Dumblikas", "glass")
    assert "Dumbliko," in row["name"]


def test_next_years_pages_continue_this_years_routes():
    # As if it were November 2025, with the 2026 pages listed: the routes that cover the same
    # places continue.
    files, data, warnings = build_part(date(2025, 11, 22))
    assert [f.year for f, _ in files] == [2025, 2025, 2026, 2026]
    (row,) = rows(data, "Gilučiai")
    assert (row["dates"][0], row["dates"][-1], len(row["dates"])) == (
        "2025-01-07",
        "2026-12-01",
        24,
    )
    # Elektrėnai's route gained Orio g. and Perkūnkiemio g. of Abromiškės in 2026: it goes on
    # too, with the dates its places have from 1 January.
    (row,) = rows(data, "Elektrėnai")
    assert {"2025-12-18", "2026-01-08", "2026-12-17"} <= set(row["dates"])
    assert not [w for w in warnings if w.startswith("household: the 202") and "Elektrėn" in w]


# --- the folder ----------------------------------------------------------------


def test_the_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(elektrenai.http, "get", serve)
    out = tmp_path / "elektrenu-sav"
    assert elektrenai.main(["--out", str(out)]) == 0
    data = json.loads((out / "schedule.json").read_text(encoding="utf-8"))
    assert [p["id"] for p in data["providers"]] == ["elektrenai"]
    assert data["providers"][0]["url"] == elektrenai.START_URL
    assert regions.region(tmp_path, out) == {
        "path": "elektrenu-sav/",
        "kind": "settlements",
        "files": ["schedule.json", "addresses.json"],
        "providers": ["elektrenai"],
    }
    addresses = json.loads((out / "addresses.json").read_text(encoding="utf-8"))
    assert len(addresses["points"]) > elektrenai.MUNICIPALITY.min_address_points
    assert status.main(["--site", str(tmp_path)]) == 0
    text = (tmp_path / "metrics.txt").read_text(encoding="utf-8")
    assert 'siuksliaveze_data_places{source="elektrenai"} 169' in text


# A page with none of the site's, served with HTTP 200 (as some of GitHub's runners get it).
NOT_THE_PAGE = b"<html><head><title>Just a moment...</title></head><body>...</body></html>"


def test_the_copy_when_the_site_answers_without_its_page(tmp_path, monkeypatch):
    calls = []

    def new_token(url, timeout=0):
        # A new form token at each request, as eku.lt gives.
        calls.append(url)
        token = f'name="SITEXSRF141" value="token{len(calls)}"'.encode()
        return re.sub(rb'name="SITEXSRF141" value="[^"]*"', token, serve(url))

    monkeypatch.setattr(elektrenai.http, "get", new_token)
    copy = tmp_path / "copy"
    assert elektrenai.save_copy(copy, TODAY)
    index = json.loads((copy / "copy.json").read_text(encoding="utf-8"))
    assert index["takenAt"] == "2026-11-22" and index["page"] == elektrenai.START_URL
    # This year's page, its list, and its two schedule pages, by their URLs' numbers.
    assert index["files"] == ["652", "654", "656", "653"]
    assert b'name="SITEXSRF141" value=""' in (copy / "656").read_bytes()
    # New tokens the next day: no change, the copy (takenAt included) stays; a schedule page
    # whose content changed is a change.
    assert not elektrenai.save_copy(copy, date(2026, 11, 23))

    def new_dates(url, timeout=0):
        return new_token(url).replace(b"08", b"09") if url.endswith("/656") else new_token(url)

    monkeypatch.setattr(elektrenai.http, "get", new_dates)
    assert elektrenai.save_copy(copy, date(2026, 11, 23))
    monkeypatch.setattr(elektrenai.http, "get", new_token)
    assert elektrenai.save_copy(copy, TODAY)

    # New markup of the list or the year's pages alone is no change either.
    def new_markup(url, timeout=0):
        page = new_token(url)
        return (
            page.replace(b"</body>", b"<!-- 2026-11-23 --></body>")
            if url[-3:]
            in (
                "569",
                "652",
                "654",
            )
            else page
        )

    monkeypatch.setattr(elektrenai.http, "get", new_markup)
    assert new_markup(elektrenai.START_URL) != new_token(elektrenai.START_URL)
    assert not elektrenai.save_copy(copy, date(2026, 11, 23))
    # A schedule page the job can't read isn't saved: the refresh fails, the copy stays.
    before = {p.name: p.read_bytes() for p in copy.iterdir()}

    def unreadable(url, timeout=0):
        page = new_token(url)
        return page.replace(b"Sausis", b"Sausio") if url.endswith("/656") else page

    monkeypatch.setattr(elektrenai.http, "get", unreadable)
    with pytest.raises(ValueError):
        elektrenai.save_copy(copy, date(2026, 11, 23))
    assert {p.name: p.read_bytes() for p in copy.iterdir()} == before

    def not_the_page(url, timeout=0):
        return NOT_THE_PAGE if url == elektrenai.START_URL else serve(url)

    monkeypatch.setattr(elektrenai.http, "get", not_the_page)
    monkeypatch.setattr(elektrenai, "COPY_DIR", copy)
    files, warnings = elektrenai.download(TODAY, 31)
    assert [f.file_name for f, _ in files] == [
        f"2026 m. {HOUSEHOLD}",
        f"2026 m. {PACKAGING}",
    ]
    assert warnings[0] == (
        f"{elektrenai.START_URL}: unavailable (not its page (it answered 73 bytes titled 'Just a "
        "moment...')); used the copy from 2026-11-22 (0 days old)"
    )
    assert status.new_warnings(warnings[:1], set()) == []
    # Without a copy, the error; a list of pages without a year's is a changed page: no copy.
    monkeypatch.setattr(elektrenai, "COPY_DIR", tmp_path / "none")
    with pytest.raises(OSError, match="not its page"):
        elektrenai.download(TODAY, 31)
    monkeypatch.setattr(elektrenai, "COPY_DIR", copy)
    no_years = fixture("elektrenai/grafikai.html").replace(b">2026 m.<", b">Grafikai<")
    no_years = no_years.replace(b">2025 m.<", b">Archyvas<")

    def changed(url, timeout=0):
        return no_years if url == elektrenai.START_URL else serve(url)

    monkeypatch.setattr(elektrenai.http, "get", changed)
    with pytest.raises(build.ValidationError, match="no year's page \\(it answered [0-9,]+ bytes"):
        elektrenai.download(TODAY, 31)


def test_which_answers_read_the_copy(tmp_path, monkeypatch):
    """Any page answered with neither a title nor a list of pages reads the copy; a page with
    one of them is the site's own, read or failed on as it is."""
    copy = tmp_path / "copy"
    key = b"AIza" + b"Sy" + b"0123456789abcdefghijKLMNOPQRS_-xy"

    def with_key(url, timeout=0):
        page = serve(url)
        return page.replace(b"</body>", b"<script>k='" + key + b"'</script></body>")

    monkeypatch.setattr(elektrenai.http, "get", with_key)
    assert elektrenai.save_copy(copy, TODAY)
    # The schedule pages' Google keys are left out too.
    assert key not in (copy / "656").read_bytes()
    assert b"AIza_REDACTED" in (copy / "656").read_bytes()
    monkeypatch.setattr(elektrenai, "COPY_DIR", copy)

    def answering(changed_url, content):
        def get(url, timeout=0):
            return content if url.endswith(changed_url) else serve(url)

        return get

    # A schedule page answered with a bot check, after the list: the copy.
    monkeypatch.setattr(elektrenai.http, "get", answering("/656", NOT_THE_PAGE))
    files, warnings = elektrenai.download(TODAY, 31)
    assert len(files) == 2 and warnings[0].startswith(
        f"{elektrenai.START_URL}: unavailable (https://www.eku.lt/2026-m./rusiuoju-buitines-"
        "atliekas/buitiniu-atlieku-isvezimo-grafikas/656: not its page (it answered 73 bytes"
    )
    # The list with its title but without the list of pages: a changed page, no copy.
    start = fixture("elektrenai/grafikai.html")
    no_list = start.replace(b"childlist_cont", b"other_cont")
    monkeypatch.setattr(elektrenai.http, "get", answering("/569", no_list))
    with pytest.raises(build.ValidationError, match="no year's page"):
        elektrenai.download(TODAY, 31)
    # The list without its title: the site's own, read as it is.
    no_title = start.replace(b"main_title", b"other_title")
    monkeypatch.setattr(elektrenai.http, "get", answering("/569", no_title))
    files, warnings = elektrenai.download(TODAY, 31)
    assert len(files) == 2 and not any("used the copy" in w for w in warnings)


def test_the_committed_copy_can_be_built(monkeypatch, copy_day):
    """The copy in pipeline/data, as the daily job reads it when the site answers without its
    page (it is refreshed, so only that it builds: build_dataset checks the counts)."""
    monkeypatch.setattr(elektrenai.http, "get", lambda url, timeout=0: NOT_THE_PAGE)
    today = copy_day(elektrenai.COPY_DIR)
    files, warnings = elektrenai.download(today, 31)
    assert "used the copy from" in warnings[0]
    assert {f.kind for f, _ in files} == {"household", "packaging"}
    registry = Registry.load(FIXTURES / REGISTRY)
    build_dataset(files, registry, today, 31, elektrenai.SOURCE)
