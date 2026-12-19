import json
from datetime import date
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest

from schedule_pipeline import build, status
from schedule_pipeline.model import Area, Provider, interval_days


def test_metrics_for_both_sources(tmp_path):
    (tmp_path / "kauno-r").mkdir()
    (tmp_path / "schedule.json").write_text(
        json.dumps(
            {
                "generatedAt": "2026-11-16T04:20:00+00:00",
                "warnings": 3,
                "areas": [{"kind": "household"}, {"kind": "household"}, {"kind": "glass"}],
                "locations": [{}, {}],
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "kauno-r" / "schedule.json").write_text(
        json.dumps(
            {
                "generatedAt": "2026-11-15T04:20:00+00:00",
                "warnings": 1,
                "stats": {"addresses": 39290, "areas": {"food": 13, "household": 43}},
            }
        ),
        encoding="utf-8",
    )
    assert status.main(["--site", str(tmp_path)]) == 0

    text = (tmp_path / "metrics.txt").read_text(encoding="utf-8")
    assert 'siuksliaveze_data_generated_timestamp_seconds{source="nemencine"} 1794802800' in text
    assert 'siuksliaveze_data_generated_timestamp_seconds{source="kauno"} 1794716400' in text
    assert 'siuksliaveze_data_areas{source="nemencine",kind="household"} 2' in text
    assert 'siuksliaveze_data_places{source="kauno"} 39290' in text
    assert 'siuksliaveze_data_warnings{source="nemencine"} 3' in text
    assert "# TYPE siuksliaveze_data_warnings gauge" in text
    published = json.loads((tmp_path / "status.json").read_text(encoding="utf-8"))
    assert published["sources"]["kauno"]["areas"] == {"food": 13, "household": 43}


def test_metrics_have_the_register_snapshot_date(tmp_path, monkeypatch):
    # The oldest committed register snapshot, which the builds read (ScheduleDataRegisterOld).
    (tmp_path / "schedule.json").write_text(
        json.dumps({"generatedAt": "2026-12-16T04:20:00+00:00", "areas": [], "locations": []}),
        encoding="utf-8",
    )
    monkeypatch.setattr(status.snapshot, "register_taken_at", lambda: "2026-12-01")
    assert status.main(["--site", str(tmp_path)]) == 0
    text = (tmp_path / "metrics.txt").read_text(encoding="utf-8")
    assert "\nsiuksliaveze_register_snapshot_timestamp_seconds 1796083200\n" in text
    published = json.loads((tmp_path / "status.json").read_text(encoding="utf-8"))
    assert published["registerTakenAt"] == "2026-12-01"
    # Without a date (no snapshot), no sample.
    assert "\nsiuksliaveze_register_snapshot_timestamp_seconds " not in status.metrics(
        {"checkedAt": "2026-12-16T05:00:00+00:00", "sources": {}}
    )


def test_kaisiadorys_is_a_source_of_its_own(tmp_path):
    # Published in kauno-r/ with Kauno r. (schedule_pipeline.svara), counted apart.
    (tmp_path / "kauno-r").mkdir()
    (tmp_path / "kauno-r" / "schedule.json").write_text(
        json.dumps(
            {
                "generatedAt": "2026-11-21T04:20:00+00:00",
                "warnings": 3,
                "stats": {"addresses": 39200, "areas": {"food": 13, "household": 43}},
                "otherMunicipalities": [
                    {
                        "id": "kaisiadorys",
                        "name": "Kaišiadorių r.",
                        "stats": {"addresses": 7726, "areas": {"household": 36}},
                        "warnings": 0,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    sources = status.collect(tmp_path)["sources"]
    assert sources["kauno"]["places"] == 39200
    assert sources["kaisiadorys"] == {
        "generatedAt": "2026-11-21T04:20:00+00:00",
        "areas": {"household": 36},
        "places": 7726,
        "warnings": 0,
        "newWarnings": 0,
    }


def test_ekonovus_is_a_source_of_its_own(tmp_path):
    # Glass and packaging at Kauno r.'s addresses (schedule_pipeline.svara with
    # schedule_pipeline.ekonovus), in kauno-r/ with Kauno švara's: counted apart, by its
    # `providers` entry. Kauno švara's numbers stay its own.
    (tmp_path / "kauno-r").mkdir()
    ekonovus = {"provider": "ekonovus"}
    (tmp_path / "kauno-r" / "schedule.json").write_text(
        json.dumps(
            {
                "generatedAt": "2026-11-28T04:20:00+00:00",
                "warnings": 3,
                "stats": {"addresses": 39206, "areas": {"food": 13, "packaging": 6}},
                "providers": [
                    {"id": "kauno-svara", "name": "UAB „Kauno švara“"},
                    {
                        "id": "ekonovus",
                        "monitoringSource": "kauno-ekonovus",
                        "generatedAt": "2026-11-27T04:25:00+00:00",
                        "stats": {"addresses": 36926},
                        "warnings": 1,
                        "warningTexts": ["459 containers of other waste left out"],
                    },
                ],
                "areas": [
                    {"id": "kp-1", "kind": "packaging", "dates": ["2027-05-20"]},
                    {"id": "ep-1", "kind": "packaging", "dates": ["2027-05-26"], **ekonovus},
                    {
                        "id": "eg-2",
                        "kind": "glass",
                        "dates": ["2027-01-27", "2027-04-21"],
                        **ekonovus,
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    known = {"kauno-ekonovus": {"# containers of other waste left out"}}
    published = status.collect(tmp_path, known)
    assert published["sources"]["kauno"]["areas"] == {"food": 13, "packaging": 6}
    assert published["sources"]["kauno"]["places"] == 39206
    assert published["sources"]["kauno-ekonovus"] == {
        "generatedAt": "2026-11-27T04:25:00+00:00",
        "areas": {"glass": 1, "packaging": 1},
        "places": 36926,
        "warnings": 1,
        "lastDate": {"glass": "2027-04-21", "packaging": "2027-05-26"},
        "nextDue": {"glass": "2027-07-14", "packaging": "2027-05-26"},
        "newWarnings": 0,
    }
    text = status.metrics(published)
    assert 'siuksliaveze_data_places{source="kauno-ekonovus"} 36926' in text
    assert 'siuksliaveze_data_areas{source="kauno-ekonovus",kind="glass"} 1' in text


def test_kaisiadorys_comes_from_its_own_folder(tmp_path):
    # Since its operator changed (November 2026) Kaišiadorių r. has a folder of its own
    # (schedule_pipeline.kaisiadorys), the same source id: an old kauno-r part of it doesn't count.
    test_kaisiadorys_is_a_source_of_its_own(tmp_path)
    mine = {"provider": "kaisiadorys"}
    (tmp_path / "kaisiadoriu-r").mkdir()
    (tmp_path / "kaisiadoriu-r" / "schedule.json").write_text(
        json.dumps(
            {
                "generatedAt": "2026-11-27T04:20:00+00:00",
                "providers": [
                    {
                        "id": "kaisiadorys",
                        "generatedAt": "2026-11-27T04:20:00+00:00",
                        "warnings": 1,
                        "warningTexts": ["not linked to any settlement: household: Kapinės"],
                    }
                ],
                "areas": [
                    {"id": "a", "kind": "household", "dates": ["2026-12-29"], **mine},
                    {"id": "b", "kind": "glass", "dates": ["2026-12-17"], **mine},
                ],
                "locations": [{"id": "g1", "schedule": {"household": {"area": "a"}}, **mine}],
            }
        ),
        encoding="utf-8",
    )
    sources = status.collect(tmp_path)["sources"]
    assert sources["kauno"]["places"] == 39200
    assert sources["kaisiadorys"] == {
        "generatedAt": "2026-11-27T04:20:00+00:00",
        "areas": {"glass": 1, "household": 1},
        "places": 1,
        "warnings": 1,
        "lastDate": {"glass": "2026-12-17", "household": "2026-12-29"},
        "nextDue": {"glass": "2026-12-17", "household": "2026-12-29"},
        "newWarnings": 1,
    }


def _area(kind, dates, interval=None, **extra):
    interval = {"intervalDays": interval} if interval else {}
    return {"kind": kind, "dates": dates, **interval, **extra}


def test_next_due_is_the_earliest_schedules_last_date_plus_its_interval():
    # Molėtų r. in December 2026: mixed waste every five weeks, the last pickups on 1-14
    # December, January's not published. The reminders stop before the first expected pickup,
    # 1 December + 35 days, not before the last date in the data.
    areas = [
        _area("household", ["2026-12-14"], 35),
        _area("household", ["2026-12-01"], 35),
        _area("household", ["2026-11-03", "2026-12-08"], 35),
        _area("glass", ["2026-10-23"], 91),
    ]
    assert status.next_due(areas) == {"glass": "2027-01-22", "household": "2027-01-05"}
    assert status.last_dates(areas) == {"glass": "2026-10-23", "household": "2026-12-14"}


def test_a_schedule_two_intervals_behind_the_last_date_has_stopped():
    # A route that ends in autumn, or a row a newer file replaced: two of its pickups would be
    # in the data if it still ran. It doesn't make the type look as if it ran out.
    areas = [
        _area("household", ["2026-12-31"], 14),
        _area("household", ["2026-11-19"], 14),  # 3 and 17 December aren't there
        _area("household", [], 14),  # no dates: nothing to count from
    ]
    assert status.next_due(areas) == {"household": "2027-01-14"}
    # Last year's routes next to next year's file that couldn't be continued (tratc.combine):
    # next year's dates count, not the January pickups the old routes would have had.
    areas.append(_area("household", ["2027-12-30"], 14))
    assert status.next_due(areas) == {"household": "2028-01-13"}


def test_a_schedule_whose_estimate_falls_in_the_data_is_due_after_it():
    # Elektrėnų sav. packaging on the first Tuesday of each month (28 or 35 days apart): 1
    # December + 28 days is 29 December, the type's last date, but its next pickup is on 5
    # January. It counts as due the day after the type's last date, not as stopped.
    areas = [
        _area("packaging", ["2026-11-03", "2026-12-01"], 28),
        _area("packaging", ["2026-12-29"], 14),
    ]
    assert status.next_due(areas) == {"packaging": "2026-12-30"}


def test_without_an_interval_a_schedule_counts_its_published_dates_or_nothing():
    # Data built before the builds published intervalDays, or a schedule with one date in its
    # file: the published dates give the interval (the shorter of the last two), and a
    # schedule with one date and no interval doesn't count.
    areas = [
        _area("packaging", ["2026-11-10", "2026-12-01", "2026-12-22", "2027-01-11"]),
        _area("packaging", ["2027-01-20"]),
    ]
    assert status.next_due(areas) == {"packaging": "2027-01-31"}
    # No schedule left to count: the last date, so the alert is never later than before.
    assert status.next_due([_area("glass", ["2026-12-22"]), _area("glass", ["2026-12-15"])]) == {
        "glass": "2026-12-22"
    }


def test_interval_days_is_the_shorter_of_the_last_two():
    assert interval_days([date(2026, 12, 1)]) is None
    assert interval_days([date(2026, 12, 1), date(2026, 12, 1)]) is None
    assert interval_days([date(2026, 12, 1), date(2026, 12, 29)]) == 28
    # Molėtų r.'s main settlements: twice a month from April to September, monthly since. The
    # September interval (18 days) is older than the last two.
    dubingiai = [date(2026, 9, 1), date(2026, 9, 18), date(2026, 10, 6)]
    assert interval_days([*dubingiai, date(2026, 11, 3), date(2026, 12, 1)]) == 28
    # Weekly in summer, every two weeks since.
    weekly = [date(2026, 9, d) for d in (2, 9, 16, 23, 30)]
    assert interval_days([*weekly, date(2026, 10, 14), date(2026, 10, 28)]) == 14
    # A pickup moved a day for a holiday, later or earlier: the shorter interval counts.
    assert interval_days([date(2026, 12, 3), date(2026, 12, 18), date(2026, 12, 31)]) == 13
    assert interval_days([date(2026, 12, 3), date(2026, 12, 16), date(2026, 12, 31)]) == 13


def test_drop_old_dates_keeps_the_interval_of_all_dates():
    dates = {date(2026, 9, 18), date(2026, 12, 18)}
    row = Area(kind="glass", name="Route 1", dates=dates, provider="moletai")
    [kept] = build.drop_old_dates([row], date(2026, 11, 19), {row.id})
    assert kept.dates == {date(2026, 12, 18)}
    assert kept.to_json()["intervalDays"] == 91
    # A row kept from the published data (build.published_rows) has its dates cut already: it
    # keeps the interval it was published with, unless its dates give a shorter one.
    published = {
        "schemaVersion": 1,
        "providers": [{"id": "moletai", "generatedAt": "2026-12-19T04:20:00+00:00"}],
        "areas": [kept.to_json()],
    }
    provider = Provider("moletai", "UAB „Molėtų švara“", "", frozenset())
    [again] = build.published_rows(published, provider, lambda r: True)
    assert again.interval_days == 91
    [again] = build.drop_old_dates([again], date(2026, 11, 20), {again.id})
    assert again.interval_days == 91
    again.dates |= {date(2026, 12, 4)}
    assert build.drop_old_dates([again], date(2026, 11, 20))[0].interval_days == 14
    # A row kept for its note after all its dates are dropped publishes no interval.
    note = Area(kind="glass", name="Route 2", note="once a quarter", dates=dates)
    [note] = build.drop_old_dates([note], date(2027, 1, 1))
    assert note.dates == set()
    assert "intervalDays" not in note.to_json()


def test_merge_areas_keeps_the_shorter_interval():
    def row(day, interval=None):
        return Area(kind="household", name="Route 1", dates={day}, interval_days=interval)

    [merged] = build.merge_areas([row(date(2026, 12, 3), 28), row(date(2026, 12, 17), 14)])
    assert merged.interval_days == 14
    [merged] = build.merge_areas([row(date(2026, 12, 17)), row(date(2026, 12, 3), 28)])
    assert merged.interval_days == 28


def test_metrics_have_the_next_due_date(tmp_path):
    (tmp_path / "moletu-r").mkdir()
    mine = {"provider": "moletai"}
    (tmp_path / "moletu-r" / "schedule.json").write_text(
        json.dumps(
            {
                "generatedAt": "2026-12-08T18:20:00+00:00",
                "providers": [{"id": "moletai", "generatedAt": "2026-12-08T18:20:00+00:00"}],
                "areas": [
                    _area("household", ["2026-12-14"], 35, id="a", **mine),
                    _area("household", ["2026-12-01"], 35, id="b", **mine),
                ],
                "locations": [],
            }
        ),
        encoding="utf-8",
    )
    text = status.metrics(status.collect(tmp_path))
    last = 'siuksliaveze_data_last_date_timestamp_seconds{source="moletai",kind="household"} '
    due = 'siuksliaveze_data_next_due_timestamp_seconds{source="moletai",kind="household"} '
    assert f"{last}1797206400" in text  # 2026-12-14
    assert f"{due}1799107200" in text  # 2027-01-05
    assert "# TYPE siuksliaveze_data_next_due_timestamp_seconds gauge" in text


def test_no_data_is_an_error(tmp_path):
    assert status.main(["--site", str(tmp_path)]) == 1


# --- new warnings: those pipeline/known-warnings.json doesn't list ----------------------


def test_normalise_leaves_out_what_changes_from_run_to_run():
    name = "2026 m- birželis-gruodis mėn  Buitinių atliekų surinkimo grafikasP.xlsx"
    rule = "kept as text, no exact dates: 'kas antras mėnesio trečiadienis'"
    assert status.normalise(f"{name} row 715: {rule}") == f"<file> row #: {rule}"
    # A site copy: its date and age, and whatever the site answered.
    copy = "https://www.zarasai.lt/x/269: unavailable ({}); used the copy from {} ({})"
    expected = "https://www.zarasai.lt/x/#: unavailable; used the copy"
    for error, taken, age in (
        ("HTTP Error 403: Forbidden", "2026-11-22", "0 days old"),
        ("<urlopen error timed out>", "2026-10-01", "52 days old"),
        ("HTTP Error 503: Service Unavailable (retry)", "2026-11-21", "1 day old"),
    ):
        assert status.normalise(copy.format(error, taken, age)) == expected
    # Words stay as they are: a new place name is a new warning.
    assert status.normalise("not linked to any settlement: household: Stražininkai") == (
        "not linked to any settlement: household: Stražininkai"
    )


@pytest.mark.parametrize(
    "text",
    [
        'not linked to any settlement: household: SB "Girios -7"',
        "not a settlement or a street: household: Kelmės miestas 3: S. Nėries g.",
        "not a settlement or a street: household: Naujasodžių k.: Linų g. 2",
        "not a settlement or a street: glass: Šeduvos miesto sen.: Sausio 13-osios g.",
        "not a settlement of the eldership: household: Bogušiai (Marijampolio sen.)",
        # A month in a place's name stays too.
        "not a settlement or a street: household: Zarasų sen.: Liepkalnio k.",
    ],
)
def test_normalise_keeps_a_places_numbers(text):
    # A place's numbers are part of its name, and these warnings have no row numbers.
    assert status.normalise(text) == text


def test_another_place_or_route_with_other_numbers_is_new():
    known = {
        status.normalise(t)
        for t in (
            'not linked to any settlement: household: SB "Girios -7"',
            "not a settlement or a street: household: Naujasodžių k.: Linų g. 2",
            "not a settlement or a street: household: Kelmės miestas 1: P. Cvirkos g.",
            "Mišrių komunalinių grafikas1.doc route 3*: 2026-12-03 isn't a day of the rule"
            " 'ketvirtadieniai'",
        )
    }
    assert status.new_warnings(
        [
            'not linked to any settlement: household: SB "Girios -8"',
            "not a settlement or a street: household: Naujasodžių k.: Linų g. 14",
            "not a settlement or a street: household: Kelmės miestas 3: P. Cvirkos g.",
            # Another route is other places.
            "Mišrių komunalinių grafikas1.doc route 13*: 2026-12-03 isn't a day of the rule"
            " 'ketvirtadieniai'",
            # The same route on another date: known.
            "Mišrių komunalinių grafikas1.doc route 3*: 2027-01-07 isn't a day of the rule"
            " 'ketvirtadieniai'",
        ],
        known,
    ) == [
        'not linked to any settlement: household: SB "Girios -8"',
        "not a settlement or a street: household: Naujasodžių k.: Linų g. 14",
        "not a settlement or a street: household: Kelmės miestas 3: P. Cvirkos g.",
        "Mišrių komunalinių grafikas1.doc route 13*: 2026-12-03 isn't a day of the rule"
        " 'ketvirtadieniai'",
    ]


def test_next_half_years_file_keeps_its_warnings_known():
    # Nemenčinė posts a file per half year; its name has the months. The rules kept as text
    # stay the same warnings whichever half year the file is of.
    rule = ": kept as text, no exact dates: 'kas antras mėnesio trečiadienis'"
    known = {
        status.normalise(
            f"2026 m- birželis-gruodis mėn  Buitinių atliekų surinkimo grafikasP.xlsx row 715{rule}"
        )
    }
    for name in (
        "2027 m- sausis-birželis mėn  Buitinių atliekų surinkimo grafikasP.xlsx",
        "2027 m- sausio–birželio mėn  Buitinių atliekų surinkimo grafikasP.xlsx",
        "2027 m- liepa-gruodis mėn  Buitinių atliekų surinkimo grafikasP.xlsx",
        # Whatever the next file is called: a note about what a file says.
        "2027 m- sausis-birželis mėn  Konteinerių grafikas.xlsx",
    ):
        assert status.new_warnings([f"{name} row 20{rule}"], known) == [], name
    # Another rule is new.
    other = ": kept as text, no exact dates: 'kas antras mėnesio penktadienis'"
    assert status.new_warnings(
        [f"2027 m- sausis-birželis mėn  Buitinių atliekų surinkimo grafikasP.xlsx row 20{other}"],
        known,
    ) == [f"2027 m- sausis-birželis mėn  Buitinių atliekų surinkimo grafikasP.xlsx row 20{other}"]
    # The months of a rule, after the file name, stay: another month is another rule.
    assert status.normalise("G.xlsx row 4: kept as text, no exact dates: 'liepos mėn. 1 d.'") == (
        "<file> row #: kept as text, no exact dates: 'liepos mėn. # d.'"
    )
    # A warning about the file itself keeps its name, the months of its period as #.
    name = "Buitinių atliekų surinkimo grafikasP.xlsx"
    assert status.normalise(f"2026 m- birželis-gruodis mėn  {name}: no year; not read") == (
        f"# m- # mėn  {name}: no year; not read"
    )


# --- the file name of a warning about what a file says ------------------------------------

# known-warnings.json entries as an older normalise() wrote them (file names kept).
OLD_PLUNGE = [
    "#-MKA-Plunge-exel.xlsx [MKA] row #: shared containers; not read",
    "#-Pakuociu-stiklo-Plunge-exel.xlsx [Plungė #] row #: shared containers; not read",
    "Kopija-Plunge-#-grafikas-#-#.xlsx [Plungė #] row #: shared containers; not read",
    "MKA-atlieku-surinkimo-grafikas-Plunges-raj.sav_.-#-#-#-men.xlsx [MKA] row #: shared"
    " containers; not read",
    "not a settlement or a street: food: Jucio skg",
]
OLD_MAZEIKIAI = (
    "Mazeikiai_pakuociu-grafikas-_#.xlsx [Mažeikiai #]: the rules for shared containers have no"
    " dates; not read"
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # A sheet, a row, a page, a route of the file.
        (
            "2027-pakuotes-stiklas-grafikas-MAZEIKAI.xlsx [Mažeikiai 2027]: the rules for shared"
            " containers have no dates; not read",
            "<file> [Mažeikiai #]: the rules for shared containers have no dates; not read",
        ),
        (
            "2027-MKA-Plunge-exel.xlsx [MKA] row 33: shared containers; not read",
            "<file> [MKA] row #: shared containers; not read",
        ),
        (
            "Traku-r.-atlieku-surinkimo-grafikas-2026.pdf page 3: household of 'Trakų m.' on"
            " 2026-12-05, not on its weekday (Trečiadienis)",
            "<file> page #: household of 'Trakų m.' on #-#-#, not on its weekday (Trečiadienis)",
        ),
        (
            "Mišrių komunalinių grafikas1.doc route 3*: 2026-12-03 isn't a day of the rule"
            " 'ketvirtadieniai'",
            "<file> route 3*: #-#-# isn't a day of the rule 'ketvirtadieniai'",
        ),
        # A file exported from another: both names.
        (
            "Grafikas mišrių 2026 (10-12).xlsx - 2026 (10-12).pdf page 4 row 7: 'Akmeniškės' is"
            " listed twice; the dates of both are kept",
            "<file> page # row #: 'Akmeniškės' is listed twice; the dates of both are kept",
        ),
        # The file itself: its name stays.
        (
            "2028-komunaliniu-atlieku-grafikas.xlsx: a spreadsheet of no kind we know; not read",
            "#-komunaliniu-atlieku-grafikas.xlsx: a spreadsheet of no kind we know; not read",
        ),
        (
            "misriu-2026.xlsx: not read, misriu-2026-1.xlsx is a newer household schedule for 2026",
            "misriu-#.xlsx: not read, misriu-#-#.xlsx is a newer household schedule for #",
        ),
        (
            "Alytaus r 2026-2027 PA STKL.pdf: not read, Alytaus r 2026-2028 PA STKL"
            " individualūs.pdf replaces it after 2026-11-30",
            "Alytaus r #-# PA STKL.pdf: not read, Alytaus r #-# PA STKL individualūs.pdf replaces"
            " it after #-#-#",
        ),
        # A page or row in a file's name or in the text, not right after the name: not a place
        # in the file.
        (
            "grafikas row 2026.xlsx: no year in the file name; not read",
            "grafikas row #.xlsx: no year in the file name; not read",
        ),
    ],
)
def test_a_warning_about_what_a_file_says_leaves_out_its_name(text, expected):
    assert status.normalise(text) == expected
    # Normalised again, the same: an entry of pipeline/known-warnings.json stays what it is.
    assert status.normalise(expected) == expected


def test_entries_of_an_older_normalise_still_match(tmp_path):
    # pipeline/known-warnings.json as it was before file names were left out: still known, and
    # --write-known rewrites it, the entries that are now one note once.
    path = tmp_path / "known-warnings.json"
    path.write_text(
        json.dumps({"mazeikiai": [OLD_MAZEIKIAI], "plunge": OLD_PLUNGE}), encoding="utf-8"
    )
    known = status.load_known(path)
    assert known["plunge"] == {
        "<file> [MKA] row #: shared containers; not read",
        "<file> [Plungė #] row #: shared containers; not read",
        "not a settlement or a street: food: Jucio skg",
    }
    # The next year's file of another name: known, in the comparison too.
    note = (
        "2027-pakuotes-stiklas-grafikas-MAZEIKAI.xlsx [Mažeikiai 2027]: the rules for shared"
        " containers have no dates; not read"
    )
    assert status.new_warnings([note], known["mazeikiai"]) == []
    assert status.new_warnings([note], {OLD_MAZEIKIAI}) == []
    site = site_with(tmp_path / "site", [part("mazeikiai", [note])])
    assert status.main(["--site", str(site), "--known", str(path), "--write-known"]) == 0
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "mazeikiai": [
            "<file> [Mažeikiai #]: the rules for shared containers have no dates; not read"
        ],
        # Not on the site: kept, as this code normalises it.
        "plunge": sorted(known["plunge"]),
    }


def test_what_must_stay_new_or_known():
    known = {
        status.normalise(t)
        for t in (
            "2026-misriu.xlsx [2026] row 12: no dates for 'Viekšniai'",
            "Kopija-Plunge-2026-grafikas-003-3.xlsx [Plungė 2026] row 33: shared containers;"
            " not read",
            "Mišrių komunalinių grafikas1.doc route 3*: 2026-12-03 isn't a day of the rule"
            " 'ketvirtadieniai'",
            "2027-a.xlsx: a spreadsheet of no kind we know; not read",
            "grafikas.xlsx: no year in the file name; not read",
            "a-2026.xlsx: not read, b-2026.xlsx is a newer food schedule for 2026",
            'not linked to any settlement: household: SB "Girios -7"',
            "not a settlement or a street: household: Kelmės miestas 2: S. Nėries g.",
        )
    }
    # Known: a moved row; the next period's file, renamed; the months of a period in its name.
    for text in (
        "2026-misriu.xlsx [2026] row 14: no dates for 'Viekšniai'",
        "2027-MKA-grafikas.xlsx [2027] row 12: no dates for 'Viekšniai'",
        "2027-Pakuociu-stiklo-Plunge-exel.xlsx [Plungė 2027] row 35: shared containers; not read",
        "2027 m- sausis-birželis mėn  Mišrių.doc route 3*: 2027-01-07 isn't a day of the rule"
        " 'ketvirtadieniai'",
    ):
        assert status.new_warnings([text], known) == [], text
    # New: another route, another sheet, another route number, a new spreadsheet, another file
    # with no year or replaced, another place (its numbers are part of its name).
    for text in (
        "2026-misriu.xlsx [2026] row 12: no dates for 'Seda'",
        "Kopija-Plunge-2026-grafikas-003-3.xlsx [MKA] row 33: shared containers; not read",
        "Mišrių komunalinių grafikas1.doc route 13*: 2026-12-03 isn't a day of the rule"
        " 'ketvirtadieniai'",
        "2027-b.xlsx: a spreadsheet of no kind we know; not read",
        "kitas grafikas.xlsx: no year in the file name; not read",
        "c-2026.xlsx: not read, b-2026.xlsx is a newer food schedule for 2026",
        'not linked to any settlement: household: SB "Girios -8"',
        "not a settlement or a street: household: Kelmės miestas 3: S. Nėries g.",
    ):
        assert status.new_warnings([text], known) == [text], text


COPY = "https://www.zarasai.lt/x/: unavailable (HTTP Error 403: Forbidden); used the copy from {}"


def test_a_site_copy_used_is_never_new():
    # Six sites refuse GitHub's runners on some days and answer on others: reading their copy
    # needs nobody to act, so it is never new, listed or not.
    copy = COPY.format("2026-11-02 (23 days old)")
    assert status.used_the_copy(copy)
    assert not status.used_the_copy("not linked to any settlement: household: Kopija")
    assert status.new_warnings([copy, "row 3: kept as text"], set()) == ["row 3: kept as text"]


def test_write_known_never_lists_a_site_copy_used(tmp_path):
    # Acknowledged on a day the site answered, or on a day it didn't: the same file, so the next
    # refusal isn't new either way.
    known = tmp_path / "known-warnings.json"
    known.write_text(json.dumps({"zarasai": ["old"]}), encoding="utf-8")
    for texts in (
        ["row 3: kept as text"],
        [COPY.format("2026-11-02 (0 days old)"), "row 4: kept as text"],
    ):
        site = site_with(tmp_path / "site", [part("zarasai", texts)])
        assert status.main(["--site", str(site), "--known", str(known), "--write-known"]) == 0
        assert json.loads(known.read_text(encoding="utf-8")) == {"zarasai": ["row #: kept as text"]}
    site_with(site, [part("zarasai", [COPY.format("2026-11-03 (1 day old)")])])
    assert status.main(["--site", str(site), "--known", str(known)]) == 0
    report = json.loads((site / "warnings.json").read_text(encoding="utf-8"))
    assert report["sources"]["zarasai"]["new"] == []
    assert report["sources"]["zarasai"]["known"] == [COPY.format("2026-11-03 (1 day old)")]


def test_split_new_leaves_out_what_is_already_live():
    # The live check of a PR: a new warning the published data has as new too is already live
    # (the alert fires anyway); only the others are the PR's.
    report = {
        "sources": {
            "nemezio": {"new": ["f.xlsx row 12: kept as text", "not linked: Naujas"]},
            "sakiai": {"new": ["row 3: other"]},
            "trakai": {"new": []},
        }
    }
    published = {
        "sources": {
            # Row numbers moved since the daily run: still the same warning.
            "nemezio": {"new": ["f.xlsx row 9: kept as text"], "known": []},
            # The PR's warning is known on the site: not live.
            "sakiai": {"new": [], "known": ["row 3: other"]},
        }
    }
    mine, already = status.split_new(report, published)
    assert mine == {"nemezio": ["not linked: Naujas"], "sakiai": ["row 3: other"]}
    assert already == {"nemezio": ["f.xlsx row 12: kept as text"]}
    # Before the daily job published warnings.json: all of them are the PR's.
    mine, already = status.split_new(report, None)
    assert mine == {
        "nemezio": ["f.xlsx row 12: kept as text", "not linked: Naujas"],
        "sakiai": ["row 3: other"],
    }
    assert already == {}


def site_with(site, providers):
    """A site with schedule.json of these providers' parts (as build.merge_parts writes it)."""
    site.mkdir(exist_ok=True)
    data = {
        "generatedAt": "2026-11-22T04:20:00+00:00",
        "areas": [{"kind": "household", "provider": p["id"]} for p in providers],
        "locations": [],
        "providers": providers,
    }
    (site / "schedule.json").write_text(json.dumps(data), encoding="utf-8")
    return site


def part(source, texts, **more):
    entry = {"id": source, "generatedAt": "2026-11-22T04:20:00+00:00"}
    if texts is None:
        return {**entry, "warnings": more.pop("warnings", 0), **more}
    return {**entry, "warnings": len(texts), "warningTexts": texts, **more}


def test_new_warnings_are_those_the_baseline_doesnt_list(tmp_path):
    site = site_with(
        tmp_path,
        [
            # Row numbers moved, the place is known: nothing new.
            part("nemezio", ["f.xlsx row 12: kept as text", "not linked to any settlement: A"]),
            # A new place, twice (two kinds), and a known one.
            part(
                "sakiai",
                [
                    "not linked to any settlement: household: Naujas",
                    "not linked to any settlement: glass: Naujas",
                    "not linked to any settlement: household: Senas",
                ],
            ),
            # Published before the builds published the texts: 6 warnings, none known to be new.
            part("kalvarija", None, warnings=6),
            # A source the baseline doesn't have yet: all of its warnings are new.
            part("trakai", ["page 2: packaging of 'X' on 2026-11-17, not on its weekday"]),
        ],
    )
    known = {
        "nemezio": {"f.xlsx row #: kept as text", "not linked to any settlement: A"},
        "sakiai": {"not linked to any settlement: household: Senas"},
        "kalvarija": set(),
    }
    sources = status.collect(site, known)["sources"]
    assert {s: (d["warnings"], d["newWarnings"]) for s, d in sources.items()} == {
        "nemezio": (2, 0),
        "sakiai": (3, 2),
        "kalvarija": (6, 0),
        "trakai": (1, 1),
    }
    text = status.metrics(status.collect(site, known))
    assert "# TYPE siuksliaveze_data_new_warnings gauge" in text
    assert 'siuksliaveze_data_new_warnings{source="sakiai"} 2' in text
    assert 'siuksliaveze_data_new_warnings{source="kalvarija"} 0' in text
    # The old count stays what it was.
    assert 'siuksliaveze_data_warnings{source="kalvarija"} 6' in text


def test_kauno_svara_and_its_other_municipalities_have_texts(tmp_path):
    (tmp_path / "kauno-r").mkdir()
    (tmp_path / "kauno-r" / "schedule.json").write_text(
        json.dumps(
            {
                "generatedAt": "2026-11-21T04:20:00+00:00",
                "warnings": 2,
                "warningTexts": ["3 rows skipped: waste type „X“", "12 rows skipped: no date"],
                "stats": {"addresses": 39200, "areas": {"household": 43}},
                "otherMunicipalities": [
                    {
                        "id": "kaisiadorys",
                        "stats": {"addresses": 7726, "areas": {"household": 36}},
                        "warnings": 1,
                        "warningTexts": ["1 rows skipped: waste type „Y“"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    known = {"kauno": {"# rows skipped: waste type „X“", "# rows skipped: no date"}}
    sources = status.collect(tmp_path, known)["sources"]
    assert sources["kauno"]["newWarnings"] == 0
    assert sources["kaisiadorys"]["newWarnings"] == 1


def test_write_known_acknowledges_the_sites_warnings(tmp_path):
    site = site_with(
        tmp_path / "site",
        [
            part("nemezio", ["b row 3", "a: Žąsinas", "b row 4"]),
            part("kalvarija", None, warnings=6),
        ],
    )
    known = tmp_path / "known-warnings.json"
    known.write_text(
        json.dumps({"nemezio": ["gone"], "kalvarija": ["kept"], "zarasai": ["not built"]}),
        encoding="utf-8",
    )
    assert status.main(["--site", str(site), "--known", str(known), "--write-known"]) == 0
    # Sorted, each once, UTF-8 as it is, one entry a line, a newline at the end. A warning the
    # source no longer gives is dropped; sources without texts on this site keep theirs.
    assert known.read_bytes().decode("utf-8") == (
        "{\n"
        '  "kalvarija": [\n    "kept"\n  ],\n'
        '  "nemezio": [\n    "a: Žąsinas",\n    "b row #"\n  ],\n'
        '  "zarasai": [\n    "not built"\n  ]\n'
        "}\n"
    )
    published = json.loads((site / "status.json").read_text(encoding="utf-8"))
    assert published["sources"]["nemezio"]["newWarnings"] == 0
    # Then a new one appears.
    site_with(site, [part("nemezio", ["b row 9", "a: Žąsinas", "a: Naujas"])])
    assert status.main(["--site", str(site), "--known", str(known)]) == 0
    assert 'siuksliaveze_data_new_warnings{source="nemezio"} 1' in (site / "metrics.txt").read_text(
        encoding="utf-8"
    )
    report = json.loads((site / "warnings.json").read_text(encoding="utf-8"))
    assert report["sources"]["nemezio"]["new"] == ["a: Naujas"]
    assert report["sources"]["nemezio"]["known"] == ["b row 9", "a: Žąsinas"]


def test_without_a_baseline_every_warning_is_new(tmp_path, capsys):
    site = site_with(tmp_path / "site", [part("nemezio", ["a", "b"])])
    missing = tmp_path / "none.json"
    assert status.main(["--site", str(site), "--known", str(missing)]) == 0
    assert "every warning counts as new" in capsys.readouterr().err
    assert (
        status.collect(site, status.load_known(missing))["sources"]["nemezio"]["newWarnings"] == 2
    )
    # --write-known creates it.
    assert status.main(["--site", str(site), "--known", str(missing), "--write-known"]) == 0
    assert json.loads(missing.read_text(encoding="utf-8")) == {"nemezio": ["a", "b"]}


def test_the_committed_baseline_is_sorted_and_normalised():
    if not status.KNOWN.exists():
        pytest.skip("no pipeline/known-warnings.json yet")
    text = status.KNOWN.read_text(encoding="utf-8")
    known = json.loads(text)
    assert list(known) == sorted(known)
    for source, texts in known.items():
        assert texts == sorted(set(texts)), source
        assert all(status.normalise(t) == t for t in texts), source
        # Never new, so never listed (status.known_from).
        assert not any(status.used_the_copy(t) for t in texts), source
    # As --write-known writes it, so acknowledging changes only the lines that changed.
    assert text == json.dumps(known, ensure_ascii=False, indent=2) + "\n"


def test_the_warnings_page(tmp_path):
    site = site_with(
        tmp_path,
        [
            part("nemezio", ['not linked: <script>alert(1)</script> & "Ąžuolas"']),
            part("sakiai", ["row 1: known"]),
            part("kalvarija", None, warnings=6),
        ],
    )
    known = tmp_path / "known.json"
    known.write_text(json.dumps({"sakiai": ["row #: known"]}), encoding="utf-8")
    assert status.main(["--site", str(site), "--known", str(known)]) == 0
    page = (site / "warnings.html").read_text(encoding="utf-8")
    # A section a source, as the alert links them (warnings.html#<source>).
    for source in ("nemezio", "sakiai", "kalvarija"):
        assert f'<section id="{source}">' in page
    # Escaped, so a source's text can't add markup; no scripts at all.
    assert "&lt;script&gt;alert(1)&lt;/script&gt; &amp; &quot;Ąžuolas&quot;" in page
    assert "<script" not in page
    # New ones first, marked; the source with new ones heads the list.
    nemezio = page[page.index('<section id="nemezio">') :]
    nemezio = nemezio[: nemezio.index("</section>")]
    assert 'class="new">New: not in pipeline/known-warnings.json' in nemezio
    assert page.index('<section id="nemezio">') < page.index('<section id="kalvarija">')
    sakiai = page[page.index('<section id="sakiai">') :]
    assert "<h3>Known</h3>" in sakiai[: sakiai.index("</section>")]
    assert "Published before the builds published their warnings" in page
    assert '<strong class="new">1 new</strong>' in page
    # Windows without an IANA time zone database uses the documented UTC fallback.
    try:
        ZoneInfo("Europe/Vilnius")
    except ZoneInfoNotFoundError:
        assert "2026-11-22 04:20 UTC" in page
    else:
        assert "2026-11-22 06:20 (Vilnius)" in page


# --- the builds publish the texts next to the count ---------------------------------------


PROVIDER = Provider("sakiai", "UAB „X“", "https://example.lt/", frozenset())


def a_part(**more):
    return {
        "schemaVersion": 1,
        "generatedAt": "2026-11-22T04:20:00+00:00",
        "files": [],
        "coverage": {},
        "matching": {},
        "areas": [
            {"id": "h-1", "kind": "household", "name": "X", "dates": [], "provider": "sakiai"}
        ],
        "locations": [],
        **more,
    }


def test_build_parts_publishes_the_warnings_of_each_part(monkeypatch):
    def download(today, keep_days):
        return [], [
            "https://example.lt/: unavailable (x); used the copy from 2026-11-22 (0 days old)"
        ]

    monkeypatch.setattr(build, "build_dataset", lambda *args: (a_part(), ["row 3: kept as text"]))
    source = build.Source(PROVIDER, download, None, {})
    (result,) = build.build_parts((source,), None, date(2026, 11, 22), 31, None)
    texts = [
        "https://example.lt/: unavailable (x); used the copy from 2026-11-22 (0 days old)",
        "row 3: kept as text",
    ]
    assert result.part["warnings"] == 2 and result.part["warningTexts"] == texts
    merged = build.merge_parts([(PROVIDER, result.part)])
    assert merged["providers"][0]["warnings"] == 2
    assert merged["providers"][0]["warningTexts"] == texts
    # Kept as it was when the part's build fails the next day (published_part).
    kept = build.published_part(merged, PROVIDER)
    assert kept["warnings"] == 2 and kept["warningTexts"] == texts
    assert build.merge_parts([(PROVIDER, kept)])["providers"] == merged["providers"]


def test_a_part_published_before_the_texts_keeps_its_count_only():
    old = build.merge_parts([(PROVIDER, a_part(warnings=6))])
    assert "warningTexts" not in old["providers"][0]
    kept = build.published_part(old, PROVIDER)
    assert kept["warnings"] == 6 and "warningTexts" not in kept


# --- the sources the site should have (pipeline/expected-sources.json) ------------------


def expected_file(tmp_path, sources):
    path = tmp_path / "expected-sources.json"
    path.write_text(json.dumps(sources), encoding="utf-8")
    return path


def test_metrics_start_with_the_expected_sources(tmp_path):
    site = site_with(tmp_path / "site", [part("nemezio", []), part("sakiai", [])])
    expected = expected_file(tmp_path, ["kauno", "nemezio", "sakiai"])
    assert status.main(["--site", str(site), "--expected", str(expected)]) == 0
    lines = (site / "metrics.txt").read_text(encoding="utf-8").splitlines()
    # The first family, so a file cut short loses it last: one series a listed source, built
    # or not, each 1.
    assert lines[:5] == [
        "# HELP siuksliaveze_data_expected 1 for every source the site should have"
        " (pipeline/expected-sources.json). A source with this but without"
        " siuksliaveze_data_generated_timestamp_seconds is missing.",
        "# TYPE siuksliaveze_data_expected gauge",
        'siuksliaveze_data_expected{source="kauno"} 1',
        'siuksliaveze_data_expected{source="nemezio"} 1',
        'siuksliaveze_data_expected{source="sakiai"} 1',
    ]
    assert lines[5].startswith("# HELP siuksliaveze_data_generated_timestamp_seconds ")
    assert sum(line.startswith("siuksliaveze_data_expected") for line in lines) == 3
    published = json.loads((site / "status.json").read_text(encoding="utf-8"))
    assert published["expected"] == ["kauno", "nemezio", "sakiai"]
    assert published["notBuilt"] == ["kauno"]
    assert published["notListed"] == []
    assert sorted(published["sources"]) == ["nemezio", "sakiai"]


def test_without_a_list_no_source_is_expected(tmp_path, capsys):
    # The daily job still publishes; the alert falls back to the sources it saw lately.
    site = site_with(tmp_path / "site", [part("nemezio", [])])
    missing = tmp_path / "none.json"
    assert status.main(["--site", str(site), "--expected", str(missing)]) == 0
    assert "no expected sources published" in capsys.readouterr().err
    text = (site / "metrics.txt").read_text(encoding="utf-8")
    assert "siuksliaveze_data_expected{" not in text
    assert json.loads((site / "status.json").read_text(encoding="utf-8"))["notListed"] == [
        "nemezio"
    ]


def test_the_committed_list_is_sorted():
    text = status.EXPECTED.read_text(encoding="utf-8")
    expected = json.loads(text)
    assert expected == sorted(set(expected)) and all(isinstance(s, str) for s in expected)
    assert text == json.dumps(expected, indent=2) + "\n"


def check(site, expected, monkeypatch, tmp_path):
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    code = status.main(["--site", str(site), "--expected", str(expected), "--check-expected"])
    return code, summary.read_text(encoding="utf-8")


def test_check_expected_passes_when_the_built_sources_are_the_list(tmp_path, monkeypatch, capsys):
    site = site_with(tmp_path / "site", [part("nemencine", []), part("nemezio", [])])
    expected = expected_file(tmp_path, ["nemencine", "nemezio"])
    code, summary = check(site, expected, monkeypatch, tmp_path)
    assert code == 0
    assert "::error" not in capsys.readouterr().out
    assert "2 listed, 2 built: 0 differences" in summary
    # It only compares: the status step writes the files.
    assert not (site / "metrics.txt").exists() and not (site / "status.json").exists()


def test_check_expected_fails_on_a_built_source_not_listed(tmp_path, monkeypatch, capsys):
    # A new provider whose PR didn't add it to the list.
    site = site_with(tmp_path / "site", [part("nemencine", []), part("nemezio", [])])
    expected = expected_file(tmp_path, ["nemencine"])
    code, summary = check(site, expected, monkeypatch, tmp_path)
    assert code == 1
    out = capsys.readouterr().out
    assert (
        "::error title=Not in pipeline/expected-sources.json (nemezio)::nemezio is built but not"
        " listed. Add it to pipeline/expected-sources.json in this PR: the published list is what"
        " the source-missing alert watches."
    ) in out
    assert "1 differences" in summary


def test_check_expected_fails_on_a_listed_source_not_built(tmp_path, monkeypatch, capsys):
    # Vilniaus r.'s build passed (schedule.json is there) without nemezio's part, and a source no
    # build has: a provider removed without removing it from the list.
    site = site_with(tmp_path / "site", [part("nemencine", [])])
    expected = expected_file(tmp_path, ["nemencine", "nemezio", "vilnius"])
    code, summary = check(site, expected, monkeypatch, tmp_path)
    assert code == 1
    out = capsys.readouterr().out
    assert (
        "::error title=Not built (nemezio)::nemezio is in pipeline/expected-sources.json, but live"
        " (Vilniaus r.) didn't publish it. Fix its build or, if the provider is removed on"
        " purpose, remove it from the list in the PR that removes the provider."
    ) in out
    assert (
        "::error title=Not built (vilnius)::vilnius is in pipeline/expected-sources.json, but no"
        " build in live_builds.py publishes it. Remove it from the list in the PR that removes"
        " the provider."
    ) in out
    assert "2 differences" in summary


def test_check_expected_leaves_a_failed_build_to_its_own_job(tmp_path, monkeypatch, capsys):
    # live (Kauno r.) failed, so its folder isn't in the site: that job fails the check already,
    # and the list is right. A notice, not a second error.
    site = site_with(tmp_path / "site", [part("nemencine", [])])
    expected = expected_file(tmp_path, ["kauno", "nemencine"])
    code, summary = check(site, expected, monkeypatch, tmp_path)
    assert code == 0
    out = capsys.readouterr().out
    assert "::error" not in out
    assert (
        "::notice title=Not built (kauno)::kauno is listed, but its build, live (Kauno r.),"
        " failed: that job fails this check on its own."
    ) in out
    assert "0 differences, 1 listed sources whose build failed" in summary
