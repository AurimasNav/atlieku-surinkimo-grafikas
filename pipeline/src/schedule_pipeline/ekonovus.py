"""Kauno r. glass and packaging: the schedules of UAB „Ekonovus“.

In Kauno r. UAB „Kauno švara“ empties the mixed, food and green waste containers (svara.py) and
UAB „Ekonovus“ those of packaging and glass (rkpc.lt, "pakuočių atliekų tvarkymas"). Ekonovus
publishes its schedules only as a Power BI report on its page PAGE_URL: a "publish to web"
iframe, https://app.powerbi.com/view?r=<base64 JSON>, whose `k` is the report's key. The report
reads its data from Power BI's query API, which answers anyone with that key (the header
X-PowerBI-ResourceKey); this module asks it the same way:

    GET  <API>/public/reports/<key>/modelsAndExploration?preferReadOnlySession=true
         the model (id, dbName, LastRefreshTime) and the report (objectId)
    POST <API>/public/reports/querydata?synchronous=true
         a SemanticQueryDataShapeCommand: the distinct rows of the columns it selects

Two questions: the containers of Kauno r. (WasteObject, a container a row: District,
Subdistrict = the eldership, City, Street, House and `Inventorinis nr.`, "52-P-56717 (Pakuotė)",
with its schedule: Schedule's ScheduleId, Name "Kauno raj. AŽ ind - B03 Rokai", Description
"kas 21 dieną" and NextRun), then the dates of those schedules (ScheduleDates: two calendar
years, 2026 and 2027 in November 2026). In November 2026: 76,229 rows in three pages, 309
schedules with 8,471 dates, about 10 s. Ekonovus refreshes the model every night (LastRefreshTime,
published as `refreshedAt`). A report not refreshed for more than REFRESHED_DAYS is a warning:
the API still answers then, with schedules that may no longer be Ekonovus' (status.py has no
other way to tell).

The key is read from the page on every run rather than kept here: if Ekonovus publishes the
report again, it gets a new key, and the page has it. A page without the iframe fails the build
with a clear error, as does any answer that isn't the data asked for (the daily job then keeps
yesterday's glass and packaging, svara.py).

The answer of a query (DSR) is compressed:

    {"DS": [{"PH": [{"DM0": [
        {"S": [{"N": "G0", "T": 1, "DN": "D0"}, ...], "C": [0, 0, "Rokų sen.", ...], "Ø": 4},
        {"C": [1, "12", ...], "R": 7},
        ...]}],
      "ValueDicts": {"D0": ["Kauno r. sav.", ...], ...},
      "RT": [[...]]}]}

The first row (`S`) names the columns; a column with `DN` gives a position in that list of
values (or the value itself). `C` has the values of the columns the bits of `R` (the previous
row's) and `Ø` (null) don't mark. `RT` means there are more rows: asked again with those restart
tokens, the next page starts with the last row again, marked `RF`. A page has at most WINDOW rows.
The last page says the answer is complete (`IC`: true); one that doesn't fails the build rather
than publish part of the containers.

Kinds: a container's is the end of its inventory number, "(Pakuotė)" packaging and "(Stiklas)"
glass (the houses' containers, "Kauno raj. AŽ ind - …", and companies' packaging and glass,
"… AŽ juridiniai - …"), or, for the shared containers of apartment blocks ("52-SV-…", no kind
in the number), its schedule's name: "Kauno raj. AŽ bendri - stiklas I" glass, "… - plastikas
…" and "… - popierius …" packaging (the app's packaging is paper, plastic and metal). A house's
container on a Kauno r. houses' route ("Kauno raj. AŽ ind - …") whose number has no such end
has its kind at the start of the number: "55-P-55469" packaging (one in November 2026, the only
packaging container of its house). Not on other municipalities' routes: the two such containers
in November 2026, at a Kauno r. house on Prienų r.'s routes, would give a house that already
has glass and packaging on Kauno r.'s routes a second set of dates. Other containers are
companies' contracts of other waste (mixed waste routes "Kauno raj. BA - …", "AŽ", "PP",
"A1"…): left out, with a warning that counts them. In rows, November 2026: 74,404 houses', 903
shared and 463 companies' packaging and glass containers, 459 others (458 with the house's
container above).

Dates: the schedule's dates from ScheduleDates, not its interval from NextRun. They are what the
report shows, and they don't always keep the interval: in January 2026, when routes changed, 40
of the 309 schedules had a shorter gap.

    python -m schedule_pipeline.ekonovus --save answer.json

asks the API and keeps its answer, for a build from it (svara.py --ekonovus answer.json).
"""

from __future__ import annotations

import argparse
import base64
import binascii
import gzip
import json
import re
import time
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from . import http
from .model import clean_text

PAGE_URL = "https://www.ekonovus.lt/aptarnavimo-grafikai/"
PROVIDER = {"id": "ekonovus", "name": "UAB „Ekonovus“", "url": PAGE_URL}
# Its source in monitoring (status.py): Ekonovus' part of Kauno r. Ekonovus also serves other
# municipalities; one read later is a source of its own.
SOURCE = "kauno-ekonovus"
# The cluster of the report's tenant (West Europe); others answer 401 or 403. If this changes,
# the browser's requests of the embedded report show the new one.
API = "https://wabi-west-europe-d-primary-api.analysis.windows.net"
EMBED = re.compile(r"https://app\.powerbi\.com/view\?r=([A-Za-z0-9+/=_-]+)")
# WasteObject's District of Kauno r. A few rows have the county there and the municipality in
# Region.
DISTRICTS = ("Kauno r. sav.", "Kauno r.")
WINDOW = 30_000
# More pages than this means the paging went wrong (three in November 2026).
MAX_PAGES = 20
INVENTORY_KINDS = {"pakuotė": "packaging", "stiklas": "glass"}
# A house's container whose number has no kind at its end: the start of the number on a Kauno r.
# houses' route.
HOUSES_ROUTE = re.compile(r"^Kauno raj\.\s*AŽ\s*ind\b", re.IGNORECASE)
NUMBER_KINDS = {"P": "packaging", "S": "glass"}
NUMBER_KIND = re.compile(r"^\d+-([PS])-\d")
# Ekonovus refreshes the report every night; older than this, its schedules may be stale.
REFRESHED_DAYS = 3
SHARED = re.compile(r"\bAŽ bendri\s*-\s*(stiklas|plastikas|popierius)", re.IGNORECASE)
SHARED_KINDS = {"stiklas": "glass", "plastikas": "packaging", "popierius": "packaging"}
# Fewer than this means the report or the query changed (28 November 2026: 38,159 packaging
# and 37,570 glass containers at 37,164 addresses).
MIN_CONTAINERS = {"packaging": 25_000, "glass": 25_000}
MIN_ADDRESSES = 25_000

COLUMNS = (
    ("w", "District"),
    ("w", "Region"),
    ("w", "Subdistrict"),
    ("w", "City"),
    ("w", "Street"),
    ("w", "House"),
    ("w", "Inventorinis nr."),
    ("s", "ScheduleId"),
    ("s", "Name"),
    ("s", "Description"),
    ("s", "NextRun"),
)


class ValidationError(Exception):
    pass


@dataclass(frozen=True)
class Model:
    """What the query needs to name: the model and the report, and when the data was refreshed."""

    key: str
    id: int
    database: str
    report: str
    refreshed: str  # ISO, UTC
    # The report's address on the page (its iframe).
    url: str = ""

    def to_json(self) -> dict:
        return {
            "key": self.key,
            "id": self.id,
            "database": self.database,
            "report": self.report,
            "refreshed": self.refreshed,
            "url": self.url,
        }


@dataclass
class Answer:
    """The API's answers as they came: read() reads them; save() keeps them for a build from the
    same data."""

    model: Model
    objects: list[dict]  # the pages of the containers' query
    dates: list[dict]  # the pages of the dates' query

    def save(self, path: Path) -> None:
        data = {"model": self.model.to_json(), "objects": self.objects, "dates": self.dates}
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> Answer:
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(Model(**data["model"]), data["objects"], data["dates"])


@dataclass(frozen=True)
class Container:
    eldership: str
    town: str
    street: str
    house: str
    # The id of its schedule (Schedule.id).
    schedule: str
    # Its inventory number: a container may be listed at two addresses, or on two schedules.
    number: str


@dataclass(frozen=True)
class Schedule:
    """A schedule of one kind: containers of another kind on the same schedule (a few
    packaging containers on a glass route) are another."""

    id: str  # "ep-6390": the kind's first letter and Ekonovus' ScheduleId
    kind: str
    rule: str  # "kas 21 dieną"
    dates: tuple[date, ...]

    @property
    def every(self) -> int | None:
        match = re.match(r"kas (\d+) dien", self.rule)
        return int(match.group(1)) if match else None

    def to_json(self, start: date, end: date) -> dict:
        data: dict = {"id": self.id, "kind": self.kind, "rule": self.rule}
        if self.every:
            data["every"] = self.every
        data["dates"] = [d.isoformat() for d in self.dates if start <= d <= end]
        # Added with Ekonovus: no `provider` is Kauno švara's.
        data["provider"] = PROVIDER["id"]
        return data


@dataclass
class Data:
    model: Model
    containers: list[Container]
    schedules: dict[str, Schedule]
    warnings: list[str]

    def addresses(self) -> set[tuple[str, str, str, str]]:
        return {(c.eldership, c.town, c.street, c.house) for c in self.containers}

    def counts(self) -> dict[str, int]:
        """Containers (inventory numbers) per kind."""
        kinds = Counter(kind for _, kind in {(c.number, self.kind(c)) for c in self.containers})
        return dict(sorted(kinds.items()))

    def kind(self, container: Container) -> str:
        return self.schedules[container.schedule].kind


# --- the query API -----------------------------------------------------------------


def embed(page: str) -> tuple[str, str]:
    """The report's address and key, from the iframe of the page."""
    found = EMBED.search(page)
    if not found:
        raise ValidationError(f"no Power BI report on {PAGE_URL}: the page changed")
    value = found.group(1)
    try:
        key = json.loads(base64.b64decode(value + "=" * (-len(value) % 4)))["k"]
    except (binascii.Error, ValueError, KeyError, TypeError) as error:
        raise ValidationError(f"the report's address on {PAGE_URL} has no key: {error}") from None
    if not isinstance(key, str) or not key:
        raise ValidationError(f"the report's address on {PAGE_URL} has no key")
    return found.group(0), key


def _json(body: bytes) -> dict:
    # The API sends gzip whether asked or not.
    return json.loads(gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body)


def _get(url: str, key: str, sleep=time.sleep) -> dict:
    request = urllib.request.Request(
        url, headers={"User-Agent": http.USER_AGENT, "X-PowerBI-ResourceKey": key}
    )
    return _json(http.open_request(request, 120, sleep))


def _post(url: str, key: str, body: dict, sleep=time.sleep) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={
            "User-Agent": http.USER_AGENT,
            "X-PowerBI-ResourceKey": key,
            "Content-Type": "application/json;charset=UTF-8",
        },
    )
    return _json(http.open_request(request, 120, sleep))


def model(key: str, answer: dict, url: str = "") -> Model:
    """The model and report of modelsAndExploration's answer."""
    try:
        found = answer["models"][0]
        refreshed = datetime.fromisoformat(found["LastRefreshTime"]).replace(tzinfo=UTC)
        return Model(
            key=key,
            id=found["id"],
            database=found["dbName"],
            report=answer["exploration"]["report"]["objectId"],
            refreshed=refreshed.isoformat(timespec="seconds"),
            url=url,
        )
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise ValidationError(f"the report's model isn't what it was: {error!r}") from None


def _column(source: str, name: str) -> dict:
    return {"Column": {"Expression": {"SourceRef": {"Source": source}}, "Property": name}}


def _in(source: str, name: str, values: list) -> dict:
    def literal(value) -> str:
        return f"{value}L" if isinstance(value, int) else "'" + value.replace("'", "''") + "'"

    return {
        "In": {
            "Expressions": [_column(source, name)],
            "Values": [[{"Literal": {"Value": literal(v)}}] for v in values],
        }
    }


def objects_query() -> dict:
    """The containers of Kauno r. and their schedules."""
    where = {
        "Or": {
            "Left": _in("w", "District", [*DISTRICTS]),
            "Right": _in("w", "Region", [*DISTRICTS]),
        }
    }
    return {
        "Version": 2,
        "From": [
            {"Name": "w", "Entity": "WasteObject", "Type": 0},
            {"Name": "s", "Entity": "Schedule", "Type": 0},
        ],
        "Select": [{**_column(s, name), "Name": f"{s}.{name}"} for s, name in COLUMNS],
        "Where": [{"Condition": where}],
    }


def dates_query(schedules: list[int]) -> dict:
    """The dates of these schedules."""
    return {
        "Version": 2,
        "From": [{"Name": "d", "Entity": "ScheduleDates", "Type": 0}],
        "Select": [{**_column("d", name), "Name": f"d.{name}"} for name in ("ScheduleId", "Date")],
        "Where": [{"Condition": _in("d", "ScheduleId", schedules)}],
    }


def _command(query: dict, restart: list | None) -> dict:
    window: dict = {"Count": WINDOW}
    if restart:
        window["RestartTokens"] = restart
    return {
        "SemanticQueryDataShapeCommand": {
            "Query": query,
            "Binding": {
                "Primary": {"Groupings": [{"Projections": list(range(len(query["Select"])))}]},
                "DataReduction": {"DataVolume": 3, "Primary": {"Window": window}},
                "Version": 1,
            },
            "ExecutionMetricsKind": 1,
        }
    }


def _dataset(page: dict) -> dict:
    """The data of an answer, or why there is none."""
    try:
        return page["results"][0]["result"]["data"]["dsr"]["DS"][0]
    except (KeyError, IndexError, TypeError):
        text = json.dumps(page, ensure_ascii=False)
        raise ValidationError(f"the API answered no data: {text[:300]}") from None


def query(model: Model, query: dict, post=_post) -> list[dict]:
    """Every page of a query's answer."""
    pages: list[dict] = []
    restart = None
    while True:
        body = {
            "version": "1.0.0",
            "queries": [
                {
                    "Query": {"Commands": [_command(query, restart)]},
                    "QueryId": "",
                    "ApplicationContext": {
                        "DatasetId": model.database,
                        "Sources": [{"ReportId": model.report}],
                    },
                }
            ],
            "cancelQueries": [],
            "modelId": model.id,
        }
        page = post(f"{API}/public/reports/querydata?synchronous=true", model.key, body)
        pages.append(page)
        data = _dataset(page)
        restart = data.get("RT")
        if not restart:
            if data.get("IC") is not True:
                raise ValidationError(
                    f"the API's answer isn't complete after {len(pages)} pages (no IC)"
                )
            return pages
        if len(pages) == MAX_PAGES:
            raise ValidationError(f"more than {MAX_PAGES} pages of {WINDOW} rows")


def rows(pages: list[dict]) -> list[list]:
    """The rows of the pages of one query (see the module's docstring)."""
    result: list[list] = []
    for page in pages:
        data = _dataset(page)
        values = data.get("ValueDicts", {})
        names: list[str] = []
        lists: list[str | None] = []
        previous: list = []
        for group in data["PH"]:
            for items in group.values():
                for item in items:
                    if "S" in item:
                        names = [column["N"] for column in item["S"]]
                        lists = [column.get("DN") for column in item["S"]]
                    given = item["C"] if "C" in item else [item[n] for n in names if n in item]
                    repeated, empty = item.get("R", 0), item.get("Ø", 0)
                    row, taken = [], iter(given)
                    for i, name in enumerate(lists):
                        if repeated >> i & 1:
                            row.append(previous[i])
                        elif empty >> i & 1:
                            row.append(None)
                        else:
                            value = next(taken)
                            row.append(
                                values[name][value] if name and isinstance(value, int) else value
                            )
                    previous = row
                    # The restart row: the last one of the page before.
                    if not item.get("RF"):
                        result.append(row)
    return result


def fetch(get=_get, post=_post, page: bytes | None = None) -> Answer:
    """Asks the API: the key from the page, then the model, the containers and their dates."""
    html = (page if page is not None else http.get(PAGE_URL)).decode("utf-8", errors="replace")
    url, key = embed(html)
    found = model(
        key,
        get(f"{API}/public/reports/{key}/modelsAndExploration?preferReadOnlySession=true", key),
        url,
    )
    objects = query(found, objects_query(), post)
    schedules = sorted({row[7] for row in rows(objects) if isinstance(row[7], int)})
    if not schedules:
        raise ValidationError("no schedules in the containers' answer")
    return Answer(found, objects, query(found, dates_query(schedules), post))


# --- the containers and their schedules --------------------------------------------


def _day(value) -> date:
    """A datetime of the answer: milliseconds since 1970, midnight UTC of the day."""
    return datetime.fromtimestamp(value / 1000, UTC).date()


def kind_of(inventory: str, schedule: str) -> str | None:
    end = re.search(r"\((\w+)\)\s*$", inventory)
    if end and end.group(1).casefold() in INVENTORY_KINDS:
        return INVENTORY_KINDS[end.group(1).casefold()]
    shared = SHARED.search(schedule)
    if shared:
        return SHARED_KINDS[shared.group(1).casefold()]
    number = NUMBER_KIND.match(inventory)
    return NUMBER_KINDS[number.group(1)] if number and HOUSES_ROUTE.search(schedule) else None


def read(answer: Answer, today: date) -> Data:
    """The packaging and glass containers of Kauno r. with a pickup from `today` on, and their
    schedules. Raises ValidationError if there are too few."""
    days: dict[int, set[date]] = defaultdict(set)
    for schedule, day in rows(answer.dates):
        days[schedule].add(_day(day))

    left_out: Counter[str] = Counter()
    containers: set[Container] = set()
    schedules: dict[str, Schedule] = {}
    next_runs: dict[str, date | None] = {}
    for row in rows(answer.objects):
        district, region, eldership, town, street, house, inventory = row[:7]
        number, name, rule, next_run = row[7:]
        if district not in DISTRICTS and region not in DISTRICTS:
            continue
        kind = kind_of(clean_text(inventory), clean_text(name))
        if not kind:
            left_out["other"] += 1
            continue
        if not isinstance(number, int):
            left_out["no schedule"] += 1
            continue
        dates = tuple(sorted(days.get(number, ())))
        if not dates or dates[-1] < today:
            left_out["no pickup"] += 1
            continue
        schedule = Schedule(f"e{kind[0]}-{number}", kind, clean_text(rule), dates)
        schedules[schedule.id] = schedule
        next_runs[schedule.id] = _day(next_run) if isinstance(next_run, int) else None
        address = (clean_text(eldership), clean_text(town), clean_text(street), clean_text(house))
        containers.add(Container(*address, schedule.id, clean_text(inventory)))

    warnings = []
    refreshed = datetime.fromisoformat(answer.model.refreshed).date()
    if (today - refreshed).days > REFRESHED_DAYS:
        warnings.append(
            f"the report's data was last refreshed on {refreshed.isoformat()}, more than"
            f" {REFRESHED_DAYS} days ago: Ekonovus' schedules may be out of date"
        )
    if left_out["other"]:
        warnings.append(
            f"{left_out['other']} containers of other waste left out: no packaging or glass in"
            " their inventory number, and no shared glass, plastic or paper schedule"
        )
    if left_out["no schedule"]:
        warnings.append(f"{left_out['no schedule']} containers without a schedule left out")
    if left_out["no pickup"]:
        warnings.append(f"{left_out['no pickup']} containers without an upcoming pickup left out")
    # NextRun is Ekonovus' own next date: one the dates don't have means the two tables differ.
    differ = [s for s, day in next_runs.items() if day and day not in schedules[s].dates]
    if differ:
        warnings.append(f"{len(differ)} schedules' next pickup isn't one of their dates")

    data = Data(answer.model, sorted(containers, key=_order), schedules, warnings)
    counts = data.counts()
    problems = [
        f"only {counts.get(kind, 0)} {kind} containers (expected at least {minimum})"
        for kind, minimum in MIN_CONTAINERS.items()
        if counts.get(kind, 0) < minimum
    ]
    if len(data.addresses()) < MIN_ADDRESSES:
        problems.append(
            f"only {len(data.addresses())} addresses (expected at least {MIN_ADDRESSES})"
        )
    if problems:
        raise ValidationError("; ".join(problems))
    return data


def _order(container: Container) -> tuple:
    return (
        container.eldership,
        container.town,
        container.street,
        container.house,
        container.schedule,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--save", type=Path, required=True, help="where to keep the answer")
    args = parser.parse_args(argv)
    answer = fetch()
    answer.save(args.save)
    data = read(answer, date.today())
    print(
        f"{args.save}: {sum(data.counts().values())} containers ({data.counts()}) at"
        f" {len(data.addresses())} addresses, {len(data.schedules)} schedules; refreshed"
        f" {answer.model.refreshed}"
    )
    for warning in data.warnings:
        print(f"- warning: {warning}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
