"""Evidence that a provider hasn't posted its next period (not_posted.py): what a page has besides
the schedules that are read, which files are marked, and what of it is published."""

import json
from datetime import UTC, date, datetime, timedelta

import pytest
import test_elektrenai as eku
from test_parsers import fixture

from schedule_pipeline import build, ecoservice, elektrenai, http, not_posted, skuodas, status
from schedule_pipeline.model import Area, ParseResult, SourceFile

PAGE = "https://ecoservice.lt/trakugrafikai/"
MAIN = not_posted.Content("main")
FILE = (
    "https://ecoservice.lt/wp-content/uploads/2026/01/Traku-r.-atlieku-surinkimo-grafikas-2026.pdf"
)


def page(name):
    return fixture(f"ecoservice/page-{name}.html").decode("utf-8")


def swept(html, read=(FILE,), content=MAIN, latest=2026):
    return not_posted.sweep(html, PAGE, read, content, latest)


# --- what a page has -----------------------------------------------------------------


def test_a_page_with_nothing_but_what_is_read():
    files = ecoservice.find_files(page("trakai"), PAGE)
    assert swept(page("trakai"), [f.url for f in files]) == not_posted.Found()
    # Šalčininkų r.'s page has a picture next to its files. It may be anything: a warning, but
    # nothing of a later year.
    files = ecoservice.find_files(page("salcininkai"), PAGE)
    assert swept(page("salcininkai"), [f.url for f in files]) == not_posted.Found(
        ["on the page and not read: an image 'ecoservice' (educational.png)"]
    )


UPLOADS = "https://ecoservice.lt/wp-content/uploads"
BEFORE = "atliekų surinkimo grafikas"  # the last words of Trakų r.'s page


@pytest.mark.parametrize(
    ("added", "warning"),
    [
        # Files the module doesn't read: of another format, elsewhere, without a waste type.
        (
            f'<a href="{UPLOADS}/2026/12/Traku-2027.xlsx">Grafikas</a>',
            "a document 'Grafikas' (Traku-2027.xlsx); it names a later year",
        ),
        (
            '<a href="/failai/Traku-r.pdf">Atliekų surinkimas 2027 m.</a>',
            "a document 'Atliekų surinkimas 2027 m.' (Traku-r.pdf); it names a later year",
        ),
        (
            '<a href="grafikas-2027/">Peržiūrėti</a>',
            "a link 'Peržiūrėti' (grafikas-2027); it names a later year",
        ),
        # One link in two parts, and one year in two elements.
        (
            '<a href="/naujas/">Grafikas</a><a href="/naujas/">2027 m.</a>',
            "a link 'Grafikas 2027 m.' (naujas); it names a later year",
        ),
        ('<a href="/kitas/">20<b>27</b> m.</a>', "a link '2027 m.' (kitas); it names a later year"),
        (
            "<p>Sausis, 20<b>27</b> m.</p>",
            f"a text '{BEFORE} Sausis, 2027 m.'; it names a later year",
        ),
        # Links without an address of their own: what a page opens on the spot.
        (
            '<a data-toggle="collapse">2027 m.</a>',
            f"a text 'stiklo {BEFORE} 2027 m.'; it names a later year",
        ),
        (
            '<a href="#g27">2027 m.</a>',
            f"a text 'stiklo {BEFORE} 2027 m.'; it names a later year",
        ),
        (
            '<a href="javascript:void(0)">2027 m.</a>',
            f"a text 'stiklo {BEFORE} 2027 m.'; it names a later year",
        ),
        # Documents that a script opens, and pictures that one loads.
        (
            '<a data-href="/a/2027.pdf">Grafikas</a>',
            "a document '' (2027.pdf); it names a later year",
        ),
        ("<button onclick=\"window.open('/a/T.pdf')\">Grafikas</button>", "a document '' (T.pdf)"),
        ('<select><option value="/a/T.xlsx">Trakai</option></select>', "a document '' (T.xlsx)"),
        (
            '<img src="data:image/svg+xml;base64,AAAA" data-src="/a/T.jpg" alt="Grafikas">',
            "an image 'Grafikas' (T.jpg)",
        ),
        # A link that says nothing about schedules.
        (
            '<a href="https://drive.example.com/d/1AbC/view">Atsisiųsti</a>',
            "a link 'Atsisiųsti' (view)",
        ),
        ('<a href="/?wpdmdl=1234">Atsisiųsti</a>', "a link 'Atsisiųsti'"),
        ('<img src="skenuota-2027.jpg">', "an image '' (skenuota-2027.jpg); it names a later year"),
        (
            "<p>2027 metų grafikas bus paskelbtas sausį.</p>",
            "a text 'stiklo atliekų surinkimo grafikas 2027 metų grafikas bus paskelbtas"
            " sausį.'; it names a later year",
        ),
        (
            f'<a href="{FILE}">Grafikas 2027 m.</a>',
            "another text of a schedule that is read: 'Peržiūrėti grafiką Grafikas 2027 m.'"
            " (Traku-r.-atlieku-surinkimo-grafikas-2026.pdf); it names a later year",
        ),
        # Without a later year: new to status.py, which then publishes no evidence.
        ('<a href="/failai/naujas.docx">Naujas</a>', "a document 'Naujas' (naujas.docx)"),
        ('<iframe src="https://docs.example.com/d/1"></iframe>', "a frame '' (1)"),
        ('<a href="/kiti-grafikai/">Kiti</a>', "a link 'Kiti' (kiti-grafikai)"),
        ('<img data-src="/a/IMG_1.png" alt="lentelė">', "an image 'lentelė' (IMG_1.png)"),
    ],
)
def test_what_isnt_read_is_reported(added, warning):
    found = swept(page("trakai").replace("</main>", f"{added}</main>"))
    assert found.warnings == [f"on the page and not read: {warning}"]
    assert found.later is warning.endswith("a later year")


def test_what_is_no_schedule_isnt_reported():
    html = page("trakai")
    for added in (
        '<a href="mailto:info@ecoservice.lt">info@ecoservice.lt</a>',
        '<a href="tel:+37060000000">Skambinkite</a>',
        '<a href="#virsus">Į viršų</a>',
        '<img src="data:image/svg+xml;base64,2027">',
        "<script>var expires = '2027-12-31';</script><style>.y2027 {}</style>",
        # Years before the next one, and other numbers.
        "<p>Nuo 2019 m. 2026 m. Tel. 120270 kodas 20271</p>",
        # The same file under another form of its address.
        f'<a href="{FILE.replace("https://", "http://www.")}#page=2">Grafikas</a>',
    ):
        assert swept(html.replace("</main>", f"{added}</main>")) == not_posted.Found(), added
    # Menus, footers and cookie notices aren't the page's own content.
    around = '<a href="/grafikas-2027.pdf">2027 m. grafikas</a>'
    assert swept(html.replace("</body>", f"<footer>{around}</footer></body>")) == not_posted.Found()
    # Next year's schedule is read: its year is no later one.
    read = html.replace("</main>", f'<a href="{UPLOADS}/Traku-2027.pdf">2027 m.</a></main>')
    assert swept(read, [FILE, f"{UPLOADS}/Traku-2027.pdf"], latest=2027) == not_posted.Found()


def test_a_stray_end_tag_in_a_table_ends_nothing_around_it():
    html = """<div class="entry-content"><table><tr><td>Sausis</div></td></tr></table>
    <a href="/nauji.pdf">Grafikas</a></div><a href="/kitas.pdf">Kitas</a>"""
    found = swept(html, content=not_posted.Content("div", "entry-content"))
    assert found.warnings == ["on the page and not read: a document 'Grafikas' (nauji.pdf)"]


def test_a_page_without_its_content_shows_nothing():
    found = swept("<html><body><p>Svetainė tvarkoma</p></body></html>")
    assert found.later
    assert found.warnings == [f"{PAGE}: no <main> on the page: what else it has isn't known"]


# --- which files are marked ------------------------------------------------------------


def serve_ecoservice(html, extra=b""):
    copies = {"Traku": "trakai-household.pdf"}

    def get(url, timeout=0):
        if url == ecoservice.TRAKAI_PAGE:
            return html.encode()
        return next(fixture(f"ecoservice/{c}") for name, c in copies.items() if name in url)

    return get


def test_trakai(monkeypatch):
    today = date(2026, 12, 31)
    monkeypatch.setattr(ecoservice.http, "get", serve_ecoservice(page("trakai")))
    files, warnings = ecoservice.download(ecoservice.TRAKAI, today, 31)
    assert [f.swept for f, _ in files] == [True] and warnings == []
    # A file of next year the module can't read: no evidence, and a warning.
    link = f'<a href="{UPLOADS}/2026/12/Traku-r.-2027.xlsx">Atliekų surinkimo grafikas</a></main>'
    html = page("trakai").replace("</main>", link)
    monkeypatch.setattr(ecoservice.http, "get", serve_ecoservice(html))
    files, warnings = ecoservice.download(ecoservice.TRAKAI, today, 31)
    assert [f.swept for f, _ in files] == [False]
    assert warnings == [
        "on the page and not read: a document 'Atliekų surinkimo grafikas' (Traku-r.-2027.xlsx);"
        " it names a later year"
    ]


# skuodas.lt's list of what is about waste (31 December 2026), shortened.
POST = "https://skuodas.lt/atlieku-tvarkymas-ir-surinkimo-grafikai-2025-m/"
LIST = f"""<html><body><nav><a href="/keliai/">Kelių eilė 2025–2027 metų</a></nav>
<main><article><div class="entry-content"><ul>
<li><a href="{POST}">Skuodo rajono mišrių komunalinių atliekų surinkimo grafikas 2026 m.</a></li>
<li><a href="{POST}">Skuodo rajono stiklo pakuočių atliekų surinkimo grafikas 2026 m.</a></li>
<li><a href="/didieji/">Didelių gabaritų atliekų surinkimas apvažiavimo būdu</a></li></ul>
<p>Skuodo rajono atliekų surinkimo grafikai ir tvarkymo 2021–2027 m. planas</p>
</div></article></main></body></html>"""
COPIES = {"cia-1.xls": "misrios-2026.xls", "cia.xlsx": "pakuotes-2026.xlsx"}


def serve_skuodas(listed=LIST, post=None):
    def get(url, timeout=0):
        if url == skuodas.PAGE_URL:
            return post or fixture("skuodas/page.html")
        if url == skuodas.LIST_URL:
            return listed.encode()
        name = url.rsplit("/", 1)[-1]
        return fixture(f"skuodas/{COPIES.get(name, 'stiklo-2026.xlsx')}")

    return get


@pytest.mark.parametrize(
    ("listed", "marked", "warnings"),
    [
        (LIST, True, []),
        # Next year's schedules in a post of their own.
        (
            LIST.replace("</ul>", '<li><a href="/nauji/">Grafikas 2027 m.</a></li></ul>'),
            False,
            [f"on {skuodas.LIST_URL} and not read: 'Grafikas 2027 m.' (nauji)"],
        ),
        # The same, its year next to the link, in the sentence around it, or not said at all.
        (
            LIST.replace("</ul>", '<li>2027 m. <a href="/nauji/">Išvežimo grafikas</a></li></ul>'),
            False,
            [
                f"on {skuodas.LIST_URL} and not read: 'Išvežimo grafikas' (nauji)",
                f"on {skuodas.LIST_URL} and not read: 'gabaritų atliekų surinkimas apvažiavimo"
                " būdu 2027 m. Išvežimo grafikas"
                " Skuodo rajono'",
            ],
        ),
        (
            LIST.replace("</ul>", '<li>Grafiką 2027 m. rasite <a href="/n/">čia</a></li></ul>'),
            False,
            [
                f"on {skuodas.LIST_URL} and not read: 'atliekų surinkimas apvažiavimo būdu"
                " Grafiką 2027 m."
                " rasite čia Skuodo rajono'"
            ],
        ),
        (
            LIST.replace("</ul>", '<li><a href="/nauji/">Surinkimas 2027 m.</a></li></ul>'),
            False,
            [f"on {skuodas.LIST_URL} and not read: 'Surinkimas 2027 m.' (nauji)"],
        ),
        # A warning nobody has checked, so status.py withholds the evidence.
        (
            LIST.replace("</ul>", '<li><a href="/nauji/">Surinkimo grafikai</a></li></ul>'),
            True,
            [f"on {skuodas.LIST_URL} and not read: 'Surinkimo grafikai' (nauji)"],
        ),
        # This year's in another post than the one that is read.
        (
            LIST.replace("</ul>", '<li><a href="/nauji/">Grafikas 2026 m.</a></li></ul>'),
            False,
            [f"on {skuodas.LIST_URL} and not read: 'Grafikas 2026 m.' (nauji)"],
        ),
    ],
    ids=[
        "nothing",
        "a new post",
        "next to it",
        "around it",
        "no grafikas",
        "no year",
        "another post",
    ],
)
def test_skuodas(monkeypatch, listed, marked, warnings):
    monkeypatch.setattr(skuodas.http, "get", serve_skuodas(listed))
    files, said = skuodas.download(date(2026, 12, 31), 31)
    assert [f.swept for f, _ in files] == [marked] * 3
    assert said == warnings


def next_years(post, *links):
    """The post with links of next year's schedules, first."""
    at = '<div class="entry-content">'
    assert post.count(at) == 1
    added = "".join(
        f'<p>2027 m. {what} atliekų surinkimo grafiką rasite <a href="{url}">čia</a></p>'
        for what, url in links
    )
    return post.replace(at, at + added)


def test_skuodas_reads_one_of_next_years_and_not_another(monkeypatch):
    """Its files come on different days. With packaging of 2027 read, 2027 is no later year."""
    post = fixture("skuodas/page.html").decode("utf-8")
    packaging = (
        "pakuočių (išskyrus stiklo)",
        "https://skuodas.lt/wp-content/uploads/cia.xlsx?2027",
    )
    mixed = ("mišrių komunalinių", "https://docs.example.com/spreadsheets/d/1AbC/edit")
    for links, marked in (((packaging,), True), ((packaging, mixed), False)):
        html = next_years(post, *links)
        monkeypatch.setattr(skuodas.http, "get", serve_skuodas(post=html.encode()))
        files, warnings = skuodas.download(date(2026, 12, 31), 31)
        assert {f.year for f, _ in files if f.kind == "packaging"} == {2026, 2027}
        found = [w for w in warnings if "not read" in w]
        assert found == ([] if marked else ["on the page and not read: a link 'čia' (edit)"])
        # In January the files of 2026 that are linked next to 2027's are still known ones.
        files, later = skuodas.download(date(2027, 1, 5), 31)
        assert [w for w in later if "not read" in w] == found


def test_skuodas_reports_a_pdf_in_the_post(monkeypatch):
    """The module reads the post's spreadsheets only."""
    post = fixture("skuodas/page.html").decode("utf-8")
    content = '<div class="entry-content">'
    assert post.count(content) == 1
    link = '<p><a href="/wp-content/uploads/2027.pdf">Mišrių 2027 m.</a></p>'
    post = post.replace(content, content + link)
    monkeypatch.setattr(skuodas.http, "get", serve_skuodas(post=post.encode()))
    files, warnings = skuodas.download(date(2026, 12, 31), 31)
    assert not any(f.swept for f, _ in files)
    assert warnings[0].startswith(
        "on the page and not read: a document 'Mišrių 2027 m.' (2027.pdf)"
    )


def test_elektrenai():
    """eku.lt lists the years; a later year's page may have nothing for the app yet."""
    december = date(2026, 12, 31)

    def marked(get):
        files, _ = elektrenai.download(december, 31, get)
        assert {f.year for f, _ in files} == {2026}
        (swept,) = {f.swept for f, _ in files}
        return swept

    # No page of 2027; the one of 18 December 2026, with bulky waste alone.
    assert marked(eku.serve)
    assert marked(eku.serve_december)
    empty = fixture("elektrenai/2027.html")
    for page_2027 in (
        # The schedules of those that don't sort, a page of no kind we read, content of its own.
        eku.linking(empty, 690, "Nerūšiuoju"),
        eku.linking(empty, 690, "Atliekų grafikas"),
        eku.said(empty, eku.SECTION),
    ):
        assert not marked(eku.with_2027(page_2027))
    # Something about a later year on the list itself.
    years = fixture("elektrenai/grafikai.html")
    for listed in (
        eku.linking(years, 700, "2027 m. grafikai"),
        eku.said(years, "<p>2027 m. grafikai bus sausį.</p>"),
    ):
        assert not marked(lambda url, page=listed: page if url.endswith("/569") else eku.serve(url))
    # With 2027 read, it is 2028 that isn't posted.
    files, _ = elektrenai.download(december, 31, eku.serve_2027)
    assert {(f.year, f.swept) for f, _ in files} == {(2026, True), (2027, True)}


def test_a_site_copy_shows_nothing(monkeypatch, copy_day, tmp_path):
    def refused(url, timeout=0):
        raise OSError("HTTP Error 403: Forbidden")

    sites = ((skuodas, skuodas.download, serve_skuodas()),)
    sites += ((elektrenai, elektrenai.download, eku.serve_2027),)
    for module, download, serve in sites:
        monkeypatch.setattr(module.http, "get", refused)
        # On the day of the copy: refreshed in January, it has no files of last year any more.
        taken = copy_day(module.COPY_DIR)
        files, warnings = download(taken, 31)
        assert status.used_the_copy(warnings[0])
        assert files and not any(f.swept for f, _ in files)
        # Nor is it new, on such a day in January, that the copy has no schedule of the year.
        # From a copy of the saved pages: the committed one may have a page of next year that
        # can't be read yet, which fails from 1 January on purpose.
        copy = tmp_path / module.__name__
        monkeypatch.setattr(module.http, "get", serve)
        assert module.save_copy(copy, date(2026, 12, 31))
        monkeypatch.setattr(module.http, "get", refused)
        monkeypatch.setattr(module, "COPY_DIR", copy)
        files, january = download(date(2028, 1, 5), 31)
        assert files and status.used_the_copy(january[0])
        assert not any(map(not_posted.waiting, january))


# --- what is published -------------------------------------------------------------------


def test_a_kind_is_marked_if_all_its_files_are():
    def parsed(name, kinds, swept):
        file = SourceFile("household", f"https://example.com/{name}", name, swept=swept)
        rows = [Area(kind=kind, name=f"{name} {kind}", dates={date(2026, 12, 1)}) for kind in kinds]
        return file, ParseResult(rows)

    both = [
        parsed("a", ("household", "glass"), True),
        parsed("b", ("packaging", "glass"), False),
    ]
    assert not_posted.kinds(both) == ["household"]
    assert not_posted.kinds([parsed("a", ("household",), False)]) == []


def part(built, **more):
    area = Area(kind="household", name="a", dates={date(2026, 12, 30)}, provider="skuodas")
    return {
        "generatedAt": built.isoformat(timespec="seconds"),
        "coverage": {},
        "matching": {},
        "areas": [area.to_json()],
        "files": [],
        "locations": [],
        "warnings": len(more.get("warningTexts", [])),
        **more,
    }


def published(tmp_path, built, texts=(), kinds=("household",)):
    """The data, and the source's part of status.json, its new warnings and the evidence in
    metrics.txt as the daily job's command writes them."""
    data = build.merge_parts(
        [(skuodas.PROVIDER, part(built, warningTexts=list(texts), notPosted=list(kinds)))]
    )
    folder = tmp_path / "skuodo-r"
    folder.mkdir(exist_ok=True)
    (folder / "schedule.json").write_text(json.dumps(data), encoding="utf-8")
    known = tmp_path / "known.json"
    known.write_text(json.dumps({"skuodas": ["on the page and not read: an image '' (logo.png)"]}))
    assert status.main(["--site", str(tmp_path), "--known", str(known)]) == 0
    numbers = json.loads((tmp_path / "status.json").read_text(encoding="utf-8"))["sources"]
    assert status.collect(tmp_path, status.load_known(known))["sources"] == numbers
    report = json.loads((tmp_path / "warnings.json").read_text(encoding="utf-8"))["sources"]
    assert len(report["skuodas"]["new"]) == numbers["skuodas"]["newWarnings"]
    metrics = (tmp_path / "metrics.txt").read_text(encoding="utf-8").splitlines()
    evidence = [x for x in metrics if x.startswith("siuksliaveze_data_not_posted{")]
    return data, numbers["skuodas"], evidence


def test_the_evidence_is_this_runs(tmp_path):
    now = datetime.now(UTC)
    data, numbers, evidence = published(tmp_path, now)
    assert numbers["notPosted"] == ["household"]
    assert evidence == ['siuksliaveze_data_not_posted{source="skuodas",kind="household"} 1']
    # A part kept from an earlier build has the time of that build, as its folder published again.
    kept = build.published_part(data, skuodas.PROVIDER)
    assert kept["generatedAt"] == now.isoformat(timespec="seconds")
    _, numbers, evidence = published(tmp_path, now - timedelta(hours=3))
    assert "notPosted" not in numbers and evidence == []


def test_a_warning_nobody_has_checked_withholds_the_evidence(tmp_path):
    now = datetime.now(UTC)
    known = "on the page and not read: an image '' (logo.png)"
    _, numbers, evidence = published(tmp_path, now, [known])
    assert numbers["notPosted"] == ["household"] and len(evidence) == 1
    new = "on the page and not read: a document 'x' (x.pdf)"
    _, numbers, evidence = published(tmp_path, now, [known, new])
    assert numbers["newWarnings"] == 1
    assert "notPosted" not in numbers and evidence == []


@pytest.mark.parametrize("today", [date(2026, 12, 31), date(2027, 1, 1), date(2027, 1, 28)])
def test_the_evidence_lasts_into_the_year(tmp_path, monkeypatch, today):
    """From 1 January the builds warn that the year's schedule isn't on the page: that is what
    the evidence says, not a new warning that withholds it."""
    sites = {"skuodas.lt": serve_skuodas(), "ecoservice.lt": serve_ecoservice(page("trakai"))}
    monkeypatch.setattr(http, "get", lambda url, timeout=0: sites[url.split("/")[2]](url))
    now = datetime.now(UTC)
    for download, missing in (
        (skuodas.download, 3),
        (lambda *args: ecoservice.download(ecoservice.TRAKAI, *args), 1),
        # Elektrėnų sav.: next year's page lists bulky waste alone, or there is none.
        (lambda *args: elektrenai.download(*args, eku.serve_december), None),
        (lambda *args: elektrenai.download(*args, eku.serve), None),
    ):
        files, warnings = download(today, 31)
        assert all(f.swept for f, _ in files) and all(map(not_posted.waiting, warnings))
        if missing is not None:
            assert len(warnings) == (missing if today.year == 2027 else 0)
        _, numbers, evidence = published(tmp_path, now, warnings)
        assert numbers["newWarnings"] == 0 and len(evidence) == 1
        assert numbers["warnings"] == len(warnings)
        # A failed build that day publishes the part again: no evidence, and nothing new either.
        _, numbers, evidence = published(tmp_path, now - timedelta(hours=20), warnings)
        assert numbers["newWarnings"] == 0 and evidence == []
        # Without evidence they are new, as for any source.
        _, numbers, evidence = published(tmp_path, now, warnings, kinds=())
        assert numbers["newWarnings"] == len(warnings) and evidence == []
