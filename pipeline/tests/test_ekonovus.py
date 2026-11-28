"""UAB „Ekonovus“' schedules (schedule_pipeline.ekonovus): its Power BI report's query API."""

import copy
import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from schedule_pipeline import ekonovus
from schedule_pipeline.ekonovus import Answer, Container, ValidationError

FIXTURES = Path(__file__).parent / "fixtures" / "ekonovus"
TODAY = date(2026, 11, 28)


@pytest.fixture
def answer():
    # The answers for five towns of Kauno r. on 2026-11-28, 20 rows a page (ekonovus.WINDOW is
    # 30,000): three pages of containers, one of dates.
    return Answer.load(FIXTURES / "answer-2026-11-28.json")


@pytest.fixture
def relaxed(monkeypatch):
    """Five towns are enough data."""
    monkeypatch.setattr(ekonovus, "MIN_CONTAINERS", {"packaging": 0, "glass": 0})
    monkeypatch.setattr(ekonovus, "MIN_ADDRESSES", 1)


def ms(day: str) -> int:
    return int(datetime.fromisoformat(day).replace(tzinfo=UTC).timestamp() * 1000)


def page(rows, restart=None):
    """A query's answer with these rows, each written out in full but for its nulls."""
    items = []
    for n, row in enumerate(rows):
        item = {"C": [v for v in row if v is not None]}
        nulls = sum(1 << i for i, v in enumerate(row) if v is None)
        if nulls:
            item["Ø"] = nulls
        if n == 0:
            item["S"] = [{"N": f"G{i}", "T": 1} for i in range(len(row))]
        items.append(item)
    data = {"N": "DS0", "PH": [{"DM0": items}], "IC": restart is None}
    if restart:
        data["RT"] = restart
    return {"results": [{"result": {"data": {"dsr": {"Version": 2, "DS": [data]}}}}]}


def container_row(town, house, inventory, schedule, next_run="2026-12-16"):
    name = "Kauno raj. AŽ ind - B03 Rokai"
    rule = "kas 21 dieną" if "Pakuotė" in inventory else "kas 84 dienas"
    return [
        "Kauno r. sav.",
        "Kauno apskr.",
        "Rokų sen.",
        town,
        "Ąžuolų g.",
        house,
        inventory,
        schedule,
        name if schedule else None,
        rule if schedule else None,
        ms(next_run) if schedule else None,
    ]


def made_answer(objects, dates):
    model = ekonovus.Model("key", 1, "db", "report", "2026-11-28T03:02:45+00:00")
    return Answer(model, [page(objects)], [page(dates)])


def test_the_key_is_read_from_the_page():
    url, key = ekonovus.embed((FIXTURES / "page.html").read_text(encoding="utf-8"))
    assert url.startswith("https://app.powerbi.com/view?r=")
    assert "&" not in url
    assert key == Answer.load(FIXTURES / "answer-2026-11-28.json").model.key


def test_a_page_without_the_report_fails():
    with pytest.raises(ValidationError, match="no Power BI report"):
        ekonovus.embed("<html><body>Grafikai</body></html>")
    with pytest.raises(ValidationError, match="has no key"):
        ekonovus.embed('<iframe src="https://app.powerbi.com/view?r=bm90IGpzb24"></iframe>')


def test_rows_repeat_null_and_listed_values():
    data = {
        "PH": [
            {
                "DM0": [
                    {
                        "S": [{"N": "G0", "T": 1, "DN": "D0"}, {"N": "G1", "T": 1}, {"N": "G2"}],
                        "C": [0, "Liepų g.", 3],
                    },
                    # G0 repeated, G1 null.
                    {"C": [4], "R": 1, "Ø": 2},
                    # A value of the list's column given as itself.
                    {"C": ["Kauno r.", "Sodų g.", 5]},
                ]
            }
        ],
        "ValueDicts": {"D0": ["Kauno r. sav."]},
    }
    answer = {"results": [{"result": {"data": {"dsr": {"DS": [data]}}}}]}
    assert ekonovus.rows([answer]) == [
        ["Kauno r. sav.", "Liepų g.", 3],
        ["Kauno r. sav.", None, 4],
        ["Kauno r.", "Sodų g.", 5],
    ]


def test_a_column_alone_has_no_list_of_values():
    data = {
        "PH": [{"DM0": [{"S": [{"N": "G0", "T": 1}], "G0": "Akmenės r. sav."}, {"G0": "Kauno r."}]}]
    }
    answer = {"results": [{"result": {"data": {"dsr": {"DS": [data]}}}}]}
    assert ekonovus.rows([answer]) == [["Akmenės r. sav."], ["Kauno r."]]


def test_the_pages_are_read_without_their_restart_rows(answer):
    found = ekonovus.rows(answer.objects)
    assert len(answer.objects) == 3
    # The second and third pages start with the last row of the page before (RF).
    first = [
        item
        for item in answer.objects[1]["results"][0]["result"]["data"]["dsr"]["DS"][0]["PH"][0][
            "DM0"
        ]
    ][0]
    assert first["RF"] == 1
    assert len(found) == 47
    assert len({tuple(row) for row in found}) == 47
    assert found[-1] == [
        "Kauno r. sav.",
        "Kauno apskr.",
        "Užliedžių sen.",
        "Kudrėnų k.",
        "Upės g.",
        "24",
        "52-S-21669 (Stiklas)",
        6498,
        "Kauno raj. AŽ ind - A19 Užliedžiai 3/4",
        "kas 84 dienas",
        ms("2027-02-12"),
    ]


def test_the_containers_and_their_kinds(answer, relaxed):
    data = ekonovus.read(answer, TODAY)
    by_number = {c.number: data.kind(c) for c in data.containers}
    # The end of the inventory number: houses' and companies' containers.
    assert by_number["52-P-51856 (Pakuotė)"] == "packaging"
    assert by_number["52-S-21669 (Stiklas)"] == "glass"
    assert by_number["52-PJ-00282 (Pakuotė)"] == "packaging"
    # Shared containers: their schedule's name.
    assert by_number["52-SV-00401"] == "glass"
    assert by_number["52-PLV-00827"] == "packaging"
    assert by_number["52-PV-00958"] == "packaging"
    # Others are left out: a company's contract, a house's container without a kind at the end
    # of its number on another municipality's route (Prienų r.).
    assert "BETARIS KAUNAS AŽ" not in by_number
    assert "69-P-08447" not in by_number
    assert "69-S-07874" not in by_number
    assert data.counts() == {"glass": 13, "packaging": 21}
    assert len(data.addresses()) == 14
    assert data.warnings == [
        "13 containers of other waste left out: no packaging or glass in their inventory number,"
        " and no shared glass, plastic or paper schedule"
    ]


@pytest.mark.parametrize(
    ("inventory", "schedule", "kind"),
    [
        ("55-P-55469", "Kauno raj. AŽ ind - C10 Radikiai", "packaging"),
        ("52-S-1", "Kauno raj. AŽ IND - A19 Užliedžiai 3/4", "glass"),
        # Another municipality's houses' route.
        ("69-S-07874", "Prienų raj. AŽ IND. Stiklas- Išlaužo sen.", None),
        ("69-P-08447", "Prienų raj. AŽ IND.POP/PET- Išlaužo sen.", None),
        # Not a houses' route: a company's contract.
        ("52-P-22574", "AŽ", None),
        ("52-P-25518", "", None),
        # Not P or S: the number says no kind the app has.
        ("52-G-00001", "Kauno raj. AŽ ind - C10 Radikiai", None),
        ("52-PPP-00001", "Kauno raj. AŽ ind - C10 Radikiai", None),
        # The end of the number wins.
        ("52-P-1 (Stiklas)", "Kauno raj. AŽ ind - C10 Radikiai", "glass"),
    ],
)
def test_the_kind_at_the_start_of_the_number_only_on_kauno_r_houses_routes(
    inventory, schedule, kind
):
    assert ekonovus.kind_of(inventory, schedule) == kind


def test_rows_of_the_county_with_the_municipality_as_their_region(answer, relaxed):
    data = ekonovus.read(answer, TODAY)
    assert Container("", "Ilgakiemis", "Raganių g.", "3", "ep-6391", "52-P-38631 (Pakuotė)") in (
        data.containers
    )


def test_the_dates_are_the_schedules_own(answer, relaxed):
    data = ekonovus.read(answer, TODAY)
    schedule = data.schedules["eg-6523"]
    assert (schedule.kind, schedule.rule, schedule.every) == ("glass", "kas 84 dienas", 84)
    assert [d.isoformat() for d in schedule.dates if d >= TODAY][:2] == ["2027-02-18", "2027-05-13"]
    area = schedule.to_json(date(2026, 10, 28), date(2027, 5, 27))
    assert area == {
        "id": "eg-6523",
        "kind": "glass",
        "rule": "kas 84 dienas",
        "every": 84,
        "dates": ["2026-11-26", "2027-02-18", "2027-05-13"],
        "provider": "ekonovus",
    }


def test_a_container_on_another_kinds_schedule_is_a_schedule_of_its_own(relaxed):
    objects = [
        container_row("Girininkų k.", "3", "52-S-1 (Stiklas)", 6518, "2027-01-27"),
        container_row("Girininkų k.", "5", "52-P-2 (Pakuotė)", 6518, "2027-01-27"),
    ]
    data = ekonovus.read(made_answer(objects, [[6518, ms("2027-01-27")]]), TODAY)
    assert sorted(data.schedules) == ["eg-6518", "ep-6518"]


def test_containers_without_a_schedule_or_an_upcoming_pickup_are_left_out(relaxed):
    objects = [
        container_row("Girininkų k.", "1", "52-P-1 (Pakuotė)", 6390),
        container_row("Girininkų k.", "2", "52-P-2 (Pakuotė)", None),
        container_row("Girininkų k.", "3", "52-S-3 (Stiklas)", 6518, "2027-01-27"),
        container_row("Girininkų k.", "4", "52-S-4 (Stiklas)", 7000, "2026-11-04"),
    ]
    dates = [[6390, ms("2026-12-16")], [6518, ms("2027-01-27")], [7000, ms("2026-11-04")]]
    data = ekonovus.read(made_answer(objects, dates), TODAY)
    assert sorted(c.house for c in data.containers) == ["1", "3"]
    assert data.warnings == [
        "1 containers without a schedule left out",
        "1 containers without an upcoming pickup left out",
    ]


def test_a_next_pickup_the_dates_dont_have_is_a_warning(relaxed):
    objects = [container_row("Girininkų k.", "1", "52-P-1 (Pakuotė)", 6390)]
    data = ekonovus.read(made_answer(objects, [[6390, ms("2026-12-23")]]), TODAY)
    assert data.warnings == ["1 schedules' next pickup isn't one of their dates"]
    # The dates are used.
    assert data.schedules["ep-6390"].dates == (date(2026, 12, 23),)


def test_a_report_not_refreshed_for_days_is_a_warning(relaxed):
    objects = [container_row("Girininkų k.", "1", "52-P-1 (Pakuotė)", 6390)]
    answer = made_answer(objects, [[6390, ms("2026-12-16")]])
    # Refreshed 2026-11-28: three days later it is still fresh.
    assert ekonovus.read(answer, date(2026, 12, 1)).warnings == []
    warning = (
        "the report's data was last refreshed on 2026-11-28, more than 3 days ago: Ekonovus'"
        " schedules may be out of date"
    )
    assert ekonovus.read(answer, date(2026, 12, 2)).warnings == [warning]
    # The same warning every day until Ekonovus refreshes it: one new warning that stays.
    assert ekonovus.read(answer, date(2026, 12, 9)).warnings == [warning]


def test_other_municipalities_are_left_out(relaxed):
    row = container_row("Girininkų k.", "1", "52-P-1 (Pakuotė)", 6390)
    other = ["Kauno apskr.", "Kėdainių r. sav.", *row[2:]]
    data = ekonovus.read(made_answer([row, other], [[6390, ms("2026-12-16")]]), TODAY)
    assert len(data.containers) == 1


def test_too_few_containers_fail(answer):
    with pytest.raises(ValidationError, match="only 21 packaging containers"):
        ekonovus.read(answer, TODAY)


def test_fetch_asks_for_every_page_then_the_dates(answer, tmp_path):
    asked = []
    model = {
        "models": [
            {
                "id": 1026609,
                "dbName": answer.model.database,
                "LastRefreshTime": "2026-11-28T03:02:45.367",
            }
        ],
        "exploration": {"report": {"objectId": answer.model.report}},
    }
    pages = iter([*answer.objects, *answer.dates])

    def get(url, key):
        asked.append(("get", url, key))
        return model

    def post(url, key, body):
        asked.append(("post", url, body))
        return next(pages)

    page = (FIXTURES / "page.html").read_bytes()
    fetched = ekonovus.fetch(get, post, page)
    key = answer.model.key
    assert fetched.model == answer.model
    assert asked[0] == (
        "get",
        f"{ekonovus.API}/public/reports/{key}/modelsAndExploration?preferReadOnlySession=true",
        key,
    )
    queries = [body["queries"][0]["Query"]["Commands"][0] for _, _, body in asked[1:]]
    windows = [q["SemanticQueryDataShapeCommand"]["Binding"]["DataReduction"] for q in queries]
    restarts = [w["Primary"]["Window"].get("RestartTokens") for w in windows]
    tokens = [p["results"][0]["result"]["data"]["dsr"]["DS"][0].get("RT") for p in answer.objects]
    # Three pages of containers, each asked with the restart tokens of the one before.
    assert restarts == [None, tokens[0], tokens[1], None]
    dates = queries[3]["SemanticQueryDataShapeCommand"]["Query"]
    values = dates["Where"][0]["Condition"]["In"]["Values"]
    assert values[0] == [{"Literal": {"Value": "1002L"}}]
    assert len(values) == 22
    assert fetched.objects == answer.objects and fetched.dates == answer.dates
    # Kept and read again: the same answer.
    fetched.save(tmp_path / "answer.json")
    assert Answer.load(tmp_path / "answer.json") == fetched


def test_an_answer_without_data_fails(answer):
    def post(url, key, body):
        return {"error": {"code": "QueryUserError"}}

    with pytest.raises(ValidationError, match="answered no data.*QueryUserError"):
        ekonovus.query(answer.model, ekonovus.objects_query(), post)


def test_an_answer_that_isnt_complete_fails(answer):
    last = copy.deepcopy(answer.objects[-1])
    data = last["results"][0]["result"]["data"]["dsr"]["DS"][0]
    assert data["IC"] is True and "RT" not in data
    data["IC"] = False

    with pytest.raises(ValidationError, match="isn't complete after 1 pages"):
        ekonovus.query(answer.model, ekonovus.objects_query(), lambda url, key, body: last)
    del data["IC"]
    with pytest.raises(ValidationError, match="isn't complete"):
        ekonovus.query(answer.model, ekonovus.objects_query(), lambda url, key, body: last)


def test_endless_pages_fail(answer, monkeypatch):
    monkeypatch.setattr(ekonovus, "MAX_PAGES", 2)
    endless = copy.deepcopy(answer.objects[0])

    with pytest.raises(ValidationError, match="more than 2 pages"):
        ekonovus.query(answer.model, ekonovus.objects_query(), lambda url, key, body: endless)


def test_the_query_selects_kauno_r(answer):
    query = json.dumps(ekonovus.objects_query(), ensure_ascii=False)
    assert "'Kauno r. sav.'" in query and "'Kauno r.'" in query
    assert '"Property": "Inventorinis nr."' in query
