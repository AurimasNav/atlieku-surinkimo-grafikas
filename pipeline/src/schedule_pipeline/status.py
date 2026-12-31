"""Publishes the state of the data for monitoring: status.json and metrics.txt.

When a source changes its format, the build of that source fails and the data published
yesterday stays online. Nothing breaks for users right away, so the signal to watch is the age
of the data: `generatedAt` stops moving. This step reads the files about to be published and
writes

    <site>/status.json     the same numbers as JSON
    <site>/metrics.txt     Prometheus text format, scraped straight from GitHub Pages
    <site>/warnings.html   every source's build warnings, those pipeline/known-warnings.json
                           doesn't list first (the page the new-warnings alert links)
    <site>/warnings.json   the same as JSON

Run after the builds: python -m schedule_pipeline.status --site ../site
After checking that the new warnings of a build are harmless (or to start a new source's list),
acknowledge them: python -m schedule_pipeline.status --site ../site --write-known
The live check of a pull request also compares the sources the builds published with
pipeline/expected-sources.json, and fails if they differ (the daily job doesn't: it publishes
what it has, and the alert names what is missing):
python -m schedule_pipeline.status --site ../site --check-expected
See docs/monitoring.md for the scrape job and alert rules.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import not_posted, snapshot
from .build import LAST_DATES_KEPT
from .live_builds import BUILDS
from .model import interval_days

FIRST = "nemencine"  # the source of schedule.json rows without a `provider`
# The warnings someone has checked, per source, as normalise() writes them.
KNOWN = Path(__file__).resolve().parents[2] / "known-warnings.json"
REPO_URL = "https://github.com/AurimasNav/atlieku-surinkimo-grafikas/blob/main"
KNOWN_URL = f"{REPO_URL}/pipeline/known-warnings.json"
DOCS_URL = f"{REPO_URL}/docs/monitoring.md#build-warnings"
# The sources the site should have, sorted: a PR that adds a provider adds its source here, and
# one that removes a provider removes it (CONTRIBUTING.md). metrics.txt publishes the list, so
# the alert can tell a source that went missing from one removed on purpose.
EXPECTED = Path(__file__).resolve().parents[2] / "expected-sources.json"


def _timestamp(iso: str) -> int:
    return int(datetime.fromisoformat(iso).timestamp())


def last_dates(areas: list[dict]) -> dict[str, str]:
    """The last pickup date per waste type: the schedules run out when the publisher doesn't
    post the next period."""
    return {
        kind: max(dates)
        for kind in sorted({a["kind"] for a in areas})
        if (dates := [d for a in areas if a["kind"] == kind for d in a.get("dates", [])])
    }


def next_due(areas: list[dict]) -> dict[str, str]:
    """When the first pickup the published schedules don't have is due, per waste type: what
    the reminders stop before, if the publisher doesn't post the next period.

    A schedule's next pickup is its last date plus the days between its last pickups (its
    `intervalDays`, from all the dates of its file: build.drop_old_dates; without it, from its
    published dates). The earliest of them counts. One that falls on or before the type's last
    date isn't in the data although the data goes that far: the estimate was short (a row
    collected on the first Tuesday of each month, 28 or 35 days apart; a quarterly row moved by
    a few weeks), so it counts as due the day after the type's last date. Only a schedule two
    intervals behind the type's last date has stopped and doesn't count: a route that ends in
    autumn, a row a newer file replaced, last year's routes next to next year's file. Schedules
    with one date and no interval don't count. A type with no schedule left to count gets its
    last date, so an alert on this is never earlier than one on the last date."""
    due: dict[str, str] = {}
    for kind, last in last_dates(areas).items():
        after_last = (date.fromisoformat(last) + timedelta(days=1)).isoformat()
        nexts = []
        for area in areas:
            if area["kind"] != kind or not area.get("dates"):
                continue
            dates = [date.fromisoformat(d) for d in area["dates"]]
            if not (days := area.get("intervalDays") or interval_days(dates)):
                continue
            expected = (max(dates) + timedelta(days=days)).isoformat()
            if expected > last:
                nexts.append(expected)
            elif (max(dates) + timedelta(days=2 * days)).isoformat() > last:
                nexts.append(after_last)
        due[kind] = min(nexts, default=last)
    return due


def collect(site: Path, known: dict[str, set[str]] | None = None) -> dict:
    """What each source published: when, how much, how many warnings, and how many of them
    `known` (default: pipeline/known-warnings.json) doesn't list."""
    status, texts = read(site)
    count_new(status, texts, load_known() if known is None else known)
    drop_unproven(status)
    return status


def read(site: Path) -> tuple[dict, dict[str, list[str] | None]]:
    """What each source published, and the texts of its warnings (None: published before the
    builds published them)."""
    sources: dict[str, dict] = {}
    texts: dict[str, list[str] | None] = {}
    # Vilniaus r., then Mažeikių r. (schedule_pipeline.tratc), Klaipėdos r.
    # (schedule_pipeline.gargzdu), Jurbarko r. (schedule_pipeline.taurage) and the five
    # municipalities of Šiaulių RATC (schedule_pipeline.sratc): the same format. Alytaus RATC's
    # six municipalities (schedule_pipeline.aratc) too, as one source, "alytus".
    # mazeikiu-r also has Telšių r., Plungės r. and Rietavo sav., a provider each; sratc has
    # Radviliškio r. next to the five ("radviliskis"); panevezio-ratc (schedule_pipeline.pratc)
    # a provider for each of its four municipalities; maatc the five municipalities of
    # Marijampolė county (schedule_pipeline.maatc), a provider each; silutes-r and ecoservice
    # (schedule_pipeline.ecoservice) Šilutės r., and Trakų r. and Šalčininkų r., a provider each;
    # kedainiu-r Kėdainių r. (schedule_pipeline.kedainiai), "kedainiai".
    # jurbarko-r also has Tauragės r., Šilalės r. and Pagėgių sav., a provider each.
    # raseiniu-r (schedule_pipeline.raseiniai) and jonavos-r (schedule_pipeline.jonava): a
    # provider each.
    # kretingos-r is Kretingos r. (schedule_pipeline.kretinga), "kretinga".
    # moletu-r is Molėtų r. (schedule_pipeline.moletai), "moletai".
    # skuodo-r is Skuodo r. (schedule_pipeline.skuodas), "skuodas".
    # ukmerges-r is Ukmergės r. (schedule_pipeline.ukmerge), "ukmerge".
    # anyksciu-r is Anykščių r. (schedule_pipeline.anyksciai), "anyksciai".
    # utenos-r is Utenos r. (schedule_pipeline.utena), "utena".
    # ignalinos-r is Ignalinos r. (schedule_pipeline.ignalina), "ignalina".
    # elektrenu-sav is Elektrėnų sav. (schedule_pipeline.elektrenai), "elektrenai".
    # sirvintu-r is Širvintų r. (schedule_pipeline.sirvintos), "sirvintos".
    # kupiskio-r is Kupiškio r. (schedule_pipeline.kupiskis), "kupiskis".
    # svencioniu-r is Švenčionių r. (schedule_pipeline.svencionys), "svencionys".
    # zarasu-r is Zarasų r. (schedule_pipeline.zarasai), "zarasai".
    # kaisiadoriu-r is Kaišiadorių r. (schedule_pipeline.kaisiadorys), "kaisiadorys": read from
    # Kauno švara's file with Kauno r. until its operator changed on 16 November 2026.
    # Every build's folder (live_builds.BUILDS), but Kauno švara's, which has a format of its own.
    for path in (
        site / build.folder / "schedule.json" if build.folder else site / build.out
        for build in BUILDS
        if build.module != "schedule_pipeline.svara"
    ):
        if not path.exists():
            continue
        # Mažeikių r., Klaipėdos r., Jurbarko r. and Šiaulių RATC list every settlement of their
        # municipalities: count those with a schedule, so the number moves when rows are lost.
        served_only = path.parent != site
        data = json.loads(path.read_text(encoding="utf-8"))
        # Vilniaus r.: one file, a part per company (build.merge_parts). Rows and places of the
        # first company, Nemenčinė, have no `provider` field, nor has data from before there
        # were several.
        providers = data.get("providers") or [
            {
                "id": FIRST,
                "generatedAt": data["generatedAt"],
                "warnings": data.get("warnings", 0),
                **({"warningTexts": data["warningTexts"]} if "warningTexts" in data else {}),
            }
        ]
        for provider in providers:
            mine = provider["id"]
            areas = [a for a in data["areas"] if a.get("provider", FIRST) == mine]
            places = [p for p in data.get("locations", []) if p.get("provider", FIRST) == mine]
            sources[mine] = {
                "generatedAt": provider["generatedAt"],
                "areas": dict(sorted(Counter(a["kind"] for a in areas).items())),
                "places": sum(1 for p in places if p.get("schedule") or not served_only),
                "warnings": provider.get("warnings", 0),
                # The last pickup date per waste type, and when the first pickup after the
                # published ones is due: the schedules run out when the publisher doesn't post
                # the next period.
                "lastDate": last_dates(areas),
                "nextDue": next_due(areas),
                # The waste types whose next period the source's page didn't have (not_posted.py).
                **({"notPosted": provider["notPosted"]} if provider.get("notPosted") else {}),
            }
            texts[mine] = provider.get("warningTexts")
    path = site / "kauno-r" / "schedule.json"
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        sources["kauno"] = {
            "generatedAt": data["generatedAt"],
            "areas": data["stats"]["areas"],
            "places": data["stats"]["addresses"],
            "warnings": data.get("warnings", 0),
        }
        texts["kauno"] = data.get("warningTexts")
        # Glass and packaging of the same addresses, UAB „Ekonovus“'s (schedule_pipeline.ekonovus):
        # read apart, a source of its own (its `monitoringSource`, "kauno-ekonovus"). `places` are
        # the addresses it gave a schedule.
        for provider in data.get("providers", []):
            if "monitoringSource" not in provider:
                continue
            areas = [a for a in data["areas"] if a.get("provider") == provider["id"]]
            sources[provider["monitoringSource"]] = {
                "generatedAt": provider["generatedAt"],
                "areas": dict(sorted(Counter(a["kind"] for a in areas).items())),
                "places": provider["stats"]["addresses"],
                "warnings": provider.get("warnings", 0),
                "lastDate": last_dates(areas),
                "nextDue": next_due(areas),
            }
            texts[provider["monitoringSource"]] = provider.get("warningTexts")
        # The other municipalities of Kauno švara's file, published with Kauno r.: built
        # together, counted apart (none since Kaišiadorių r. left it; a source a folder of its
        # own has published, as "kaisiadorys" now, is that folder's).
        for part in data.get("otherMunicipalities", []):
            if part["id"] in sources:
                continue
            sources[part["id"]] = {
                "generatedAt": data["generatedAt"],
                "areas": part["stats"]["areas"],
                "places": part["stats"]["addresses"],
                "warnings": part["warnings"],
            }
            texts[part["id"]] = part.get("warningTexts")
    status = {"checkedAt": datetime.now(UTC).isoformat(timespec="seconds"), "sources": sources}
    return status, texts


# --- warnings someone has checked ------------------------------------------------


# A place the build couldn't link (build.build_dataset): "not linked to any settlement:
# household: SB "Girios -7"". Its numbers are part of the place's name ("Kelmės miestas 3",
# "Sausio 13-osios g.", a house), and it has no row or page number.
PLACE = re.compile(
    r"not (?:linked to any settlement|a settlement or a street|a settlement of the eldership): "
)
# A Lithuanian month, any case ("birželis", "birželio"), as a file's period names it.
MONTH = r"(?:saus|vasar|kov|baland|gegu[žz]|bir[žz]el|liep|rugpj|rugs[ėe]j|spal|lapkri|gruod)\w*"
# The months of a file's period in its name: a range ("birželis-gruodis mėn",
# "sausio–birželio"), a month before "mėn", or right after the year ("2026 m- spalio.pdf").
PERIOD = re.compile(
    rf"\b{MONTH}\s*[-–—]\s*{MONTH}|\b{MONTH}(?=\s+mėn)|(?<=\d m- ){MONTH}|(?<=\d m\. ){MONTH}",
    re.IGNORECASE,
)
# The name of the file a warning starts with ("2026 m- birželis-gruodis mėn  Buitinių atliekų
# surinkimo grafikasP.xlsx row 715: ..."): only there do months name a period. A rule's text
# after it ("liepos mėn. paskutinis penktadienis") keeps its months.
FILE_NAME = re.compile(r"^[^:]*?\.(?:xlsx?|pdf|docx?|csv)\b", re.IGNORECASE)
# After that name, a place inside the file: a warning about what the file says, not about the
# file. A sheet ("X.xlsx [Plungė 2027] row 33: ..."), a page, row or route ("X.pdf page 4: ...",
# "X.doc route 3*: ..."), after a second file name for a file exported from another ("Grafikas
# mišrių 2026 (10-12).xlsx - 2026 (10-12).pdf page 4 row 7: ..."). "#" for a number: the entries
# of pipeline/known-warnings.json are normalised already.
INSIDE = re.compile(
    r"(?:\s+-\s+[^:]*?\.(?:xlsx?|pdf|docx?|csv)\b)?\s+(?=\[|(?:page|row|route) [\d#])",
    re.IGNORECASE,
)
# What the name of such a file becomes.
A_FILE = "<file>"
# A site copy read instead of the site (snapshot.site_copy_note): the site refused the runner.
COPY = re.compile(r"unavailable \(.*\); used the copy from \S+ \(\d+ days? old\)")
USED_THE_COPY = ": unavailable; used the copy"


def normalise(text: str) -> str:
    """A warning as pipeline/known-warnings.json lists it: without what changes from one run to
    the next while the warning stays the same. A site copy's date and age, and the error the site
    gave (the copy is read either way), are left out. Numbers, and the months of the period in
    the name of the file a warning starts with, become #: row, page and line numbers move when a
    row is added above, and dates, years and a file's months change with every period, so
    "2026 m- birželis-gruodis mėn ... row 715: kept as text ..." is known whatever its row, and
    so is next half year's file. Except for those that are part of a name: a place's (PLACE)
    keeps its numbers, and so does a route ("route 13" is other places than "route 3").

    A warning about what a file says (its name is followed by a sheet, page, row or route of it,
    INSIDE) has the name left out (A_FILE): the next period's file says the same whatever the
    publisher calls it ("2027-pakuotes-stiklas-grafikas-MAZEIKAI.xlsx [Mažeikiai 2027]: ..." is
    the same note as "Mazeikiai_pakuociu-grafikas-_2026.xlsx [Mažeikiai 2026]: ..."). A warning
    about the file itself (its name, then ": ": "no year in the file name; not read", "a
    spreadsheet of no kind we know; not read", "not read, Y is a newer ... schedule") keeps it,
    with its numbers and its period's months as #: a warning about a newly linked file itself is
    new, unless its name differs from a listed one only in those. Normalising a normalised
    warning gives it back as it is, so entries written by an older version of this still match
    (load_known)."""
    text = COPY.sub(USED_THE_COPY[2:], text)
    if PLACE.match(text):
        return text
    if name := FILE_NAME.match(text):
        rest = text[name.end() :]
        if inside := INSIDE.match(rest):
            text = f"{A_FILE} {rest[inside.end() :]}"
        else:
            text = PERIOD.sub("#", name[0]) + rest
    return re.sub(r"(\broute )?\d+", lambda m: m[0] if m[1] else "#", text)


def used_the_copy(text: str) -> bool:
    """Whether a warning only says that the build read a site's copy because the site refused
    GitHub's runner. Never new: some sites refuse it some days and answer others, and nobody
    has to act on that (a source whose build keeps failing is ScheduleDataStale's). So it isn't
    in pipeline/known-warnings.json either, whichever day it was written."""
    return normalise(text).endswith(USED_THE_COPY)


def routine(text: str) -> bool:
    """Whether nobody has to act on a warning, whichever day it comes: a site's copy used, or this
    year's last pickups kept because next year's file has replaced this year's (build.LastDates;
    no pickup is lost, and it ends with the year). Never new, and never listed as known."""
    return used_the_copy(text) or text.endswith(LAST_DATES_KEPT)


def load_known(path: Path = KNOWN) -> dict[str, set[str]]:
    """The warnings someone has checked, per source, normalised by this code: an entry written
    by an older normalise() matches as one written now does. No file: none."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        # Every warning is new then, and the alert says so; failing here would stop the deploy.
        print(f"{path} not found: every warning counts as new", file=sys.stderr)
        return {}
    return {source: {normalise(text) for text in texts} for source, texts in data.items()}


def new_warnings(
    texts: list[str] | None, known: set[str], numbers: dict | None = None
) -> list[str]:
    """The warnings of `texts` whose normalised text `known` doesn't list, in the build's order,
    but for the routine ones (routine). None (data published before the builds published
    their warnings) has none. `known` is normalised too, so an entry an older normalise() wrote
    still matches. That this year's schedule isn't on the page is nothing new if the build found
    that it isn't posted (`notPosted` of the source's `numbers`)."""
    listed = {normalise(text) for text in known}
    looked = bool(numbers and numbers.get("notPosted"))
    return [
        text
        for text in texts or []
        if not routine(text)
        and normalise(text) not in listed
        and not (looked and not_posted.waiting(text))
    ]


def count_new(status: dict, texts: dict[str, list[str] | None], known: dict[str, set[str]]) -> None:
    """Adds `newWarnings` to each source of `status`: how many of its warnings `known` doesn't
    list, counted like `warnings` (a line each), so never more than that."""
    for source, numbers in status["sources"].items():
        numbers["newWarnings"] = len(
            new_warnings(texts.get(source), known.get(source, set()), numbers)
        )


# How much older than this file a part of this run can be: the data job's limit is 45 minutes
# (ScheduleDataStale's rule has the same 2 hours).
THIS_RUN = timedelta(hours=2)


def drop_unproven(status: dict) -> None:
    """Leaves `notPosted` only where it is evidence of today: the source was built in this run (a
    failed build's folder is published again as it was, failure.py) and gave no warning nobody
    has checked. Such a warning may be about the next period's file."""
    now = datetime.fromisoformat(status["checkedAt"])
    for numbers in status["sources"].values():
        built = datetime.fromisoformat(numbers["generatedAt"])
        if numbers.get("newWarnings") or now - built > THIS_RUN:
            numbers.pop("notPosted", None)


# --- the sources the site should have ---------------------------------------------


def load_expected(path: Path = EXPECTED) -> list[str]:
    """The sources the site should have (pipeline/expected-sources.json). No file: none, so
    metrics.txt has no expected series and the alert falls back to the sources it saw lately."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        # Failing here would stop the deploy; the live check of the PR that removed it fails.
        print(f"{path} not found: no expected sources published", file=sys.stderr)
        return []


def compare_expected(status: dict, expected: list[str]) -> None:
    """Adds the list to `status` (`expected`), with the listed sources the site doesn't have
    (`notBuilt`) and the sources it has that aren't listed (`notListed`)."""
    built = set(status["sources"])
    status["expected"] = sorted(expected)
    status["notBuilt"] = sorted(set(expected) - built)
    status["notListed"] = sorted(built - set(expected))


def _escape(text: str) -> str:
    """For a GitHub workflow command (::error::...)."""
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def check_expected(status: dict, site: Path, *, builds_passed: bool = False) -> int:
    """The live check's comparison of the built sources with the list (`status` after
    compare_expected): GitHub annotations and a job summary, and 1 if they differ. A listed source
    whose build failed (its folder isn't in the site) is only a notice: that build's own job fails
    the check, and the list is right."""
    build_of = {source: build for build in BUILDS for source in build.sources}
    errors, notices = [], []
    for source in status["notListed"]:
        errors.append(
            (
                f"Not in pipeline/expected-sources.json ({source})",
                f"{source} is built but not listed. Add it to pipeline/expected-sources.json in"
                " this PR: the published list is what the source-missing alert watches.",
            )
        )
    for source in status["notBuilt"]:
        build = build_of.get(source)
        if build is None:
            text = (
                f"{source} is in pipeline/expected-sources.json, but no build in live_builds.py"
                " publishes it. Remove it from the list in the PR that removes the provider."
            )
        elif (site / build.out).exists():
            text = (
                f"{source} is in pipeline/expected-sources.json, but live ({build.name}) didn't"
                " publish it. Fix its build or, if the provider is removed on purpose, remove it"
                " from the list in the PR that removes the provider."
            )
        elif builds_passed:
            text = (
                f"All builds passed but the artifact for {build.name} is missing or expired."
                " Rerun all jobs to recreate the artifacts."
            )
        else:
            notices.append(
                (
                    f"Not built ({source})",
                    f"{source} is listed, but its build, live ({build.name}), failed: that job"
                    " fails this check on its own.",
                )
            )
            continue
        errors.append((f"Not built ({source})", text))
    for title, text in notices:
        print(f"::notice title={title}::{_escape(text)}")
    for title, text in errors:
        print(f"::error title={title}::{_escape(text)}")
    listed, built = len(status["expected"]), len(status["sources"])
    lines = [
        "### Sources compared with pipeline/expected-sources.json",
        "",
        f"{listed} listed, {built} built: {len(errors)} differences, {len(notices)} listed sources"
        " whose build failed.",
        "",
        *(f"- {title}: {text}" for title, text in errors + notices),
    ]
    report = "\n".join(lines) + "\n"
    print(report)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as file:
            file.write(report)
    return 1 if errors else 0


def known_from(
    texts: dict[str, list[str] | None], before: dict[str, set[str]]
) -> dict[str, list[str]]:
    """pipeline/known-warnings.json from the warnings of a site: each source's warnings,
    normalised, so one it no longer gives is dropped. A routine one isn't listed: it is
    never new (routine), so the file is the same whether or not a site answered that day. A
    source the site doesn't have (its build failed or wasn't run), or whose data has no texts,
    keeps what it had."""
    known = {source: sorted(found) for source, found in before.items()}
    for source, found in texts.items():
        if found is not None:
            known[source] = sorted({normalise(t) for t in found if not routine(t)})
    return dict(sorted(known.items()))


def write_known(path: Path, known: dict[str, list[str]]) -> None:
    path.write_text(
        json.dumps(known, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


def split_new(
    report: dict, published: dict | None
) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """The new warnings of a PR's build (`report`, its warnings.json), per source, in two: those
    the published data doesn't have as new (the PR's), and those it does (`published`, the
    published warnings.json: already live, the alert is firing, so not the PR's doing). Compared
    normalised, by this code. No published warnings.json (None): all are the PR's."""
    live = {
        source: {normalise(text) for text in data["new"]}
        for source, data in (published or {"sources": {}})["sources"].items()
    }
    mine: dict[str, list[str]] = {}
    already: dict[str, list[str]] = {}
    for source, data in report["sources"].items():
        for text in data["new"]:
            group = already if normalise(text) in live.get(source, set()) else mine
            group.setdefault(source, []).append(text)
    return mine, already


def warnings_report(
    status: dict, texts: dict[str, list[str] | None], known: dict[str, set[str]]
) -> dict:
    """warnings.json: each source's warnings as its build wrote them, those whose normalised text
    pipeline/known-warnings.json doesn't list (`new`) apart from those it does (`known`)."""
    sources = {}
    for source, numbers in status["sources"].items():
        found = texts.get(source)
        new = new_warnings(found, known.get(source, set()), numbers)
        sources[source] = {
            "generatedAt": numbers["generatedAt"],
            "warnings": numbers["warnings"],
            "newWarnings": len(new),
            # False: data published before the builds published their warnings.
            "texts": found is not None,
            "new": new,
            "known": [text for text in found or [] if text not in new],
        }
    return {"checkedAt": status["checkedAt"], "sources": sources}


def _vilnius(iso: str) -> str:
    moment = datetime.fromisoformat(iso)
    try:
        return moment.astimezone(ZoneInfo("Europe/Vilnius")).strftime("%Y-%m-%d %H:%M (Vilnius)")
    except ZoneInfoNotFoundError:  # no time zone data (Windows without tzdata)
        return moment.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")


def warnings_page(report: dict) -> str:
    """warnings.html: a table of the sources, then a section each (its id is the source, which
    the alert links), the new warnings first, then the known ones. No scripts."""
    e = html.escape
    sources = report["sources"]
    total = sum(data["newWarnings"] for data in sources.values())
    rows, sections = [], []
    # Sources with new warnings first, then by name.
    for source in sorted(sources, key=lambda s: (sources[s]["newWarnings"] == 0, s)):
        data = sources[source]
        new = data["newWarnings"]
        mark = ' class="new"' if new else ""
        rows.append(
            f'<tr{mark}><td><a href="#{e(source)}">{e(source)}</a></td>'
            f"<td>{data['warnings']}</td><td>{new}</td></tr>"
        )
        lines = [
            f'<section id="{e(source)}">',
            f"<h2>{e(source)}</h2>",
            f"<p><small>Built {e(_vilnius(data['generatedAt']))}: {data['warnings']} warnings,"
            f" {new} new.</small></p>",
        ]
        if not data["texts"]:
            lines.append(
                "<p>Published before the builds published their warnings: the job summary of"
                " its last run lists them.</p>"
            )
        if data["new"]:
            lines.append('<h3 class="new">New: not in pipeline/known-warnings.json</h3>')
            lines.append('<ul class="new">')
            lines += [f"<li>{e(text)}</li>" for text in data["new"]]
            lines.append("</ul>")
        if data["known"]:
            lines.append("<h3>Known</h3>")
            lines.append("<ul>")
            lines += [f"<li>{e(text)}</li>" for text in data["known"]]
            lines.append("</ul>")
        sections.append("\n".join([*lines, "</section>"]))
    rows_html, sections_html = "\n".join(rows), "\n".join(sections)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Šiukšliavežė: build warnings</title>
<style>
  body {{ margin: 0 auto; max-width: 960px; padding: 16px;
    font: 15px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }}
  td, th {{ padding: 2px 16px 2px 0; text-align: left; }}
  .new {{ color: #b3261e; }}
  ul.new {{ border-left: 4px solid #b3261e; }}
  li {{ overflow-wrap: anywhere; }}
  small {{ color: #5e6b63; }}
</style>
</head>
<body>
<h1>Build warnings</h1>
<p>What the last build of each source warned about. <strong class="new">{total} new</strong>:
warnings that <a href="{KNOWN_URL}">pipeline/known-warnings.json</a> doesn't list (numbers, the
months of a file's period, the name of a file a warning is about the content of, and a site
copy's date are left out when comparing; a site copy used because the site refused GitHub's
runner is never new). Fix the parser, or acknowledge them as
<a href="{DOCS_URL}">docs/monitoring.md</a> says.</p>
<p><small>Checked {e(_vilnius(report["checkedAt"]))}.</small></p>
<table>
<tr><th>Source</th><th>Warnings</th><th>New</th></tr>
{rows_html}
</table>
{sections_html}
</body>
</html>
"""


def metrics(status: dict) -> str:
    """Prometheus text exposition format."""
    series = {
        # First, so a file cut short loses the list last: with the list and without a source's
        # other series, the source is missing; without the list, the alert can't tell.
        "siuksliaveze_data_expected": (
            "1 for every source the site should have (pipeline/expected-sources.json). A source "
            "with this but without siuksliaveze_data_generated_timestamp_seconds is missing.",
            [({"source": s}, 1) for s in status.get("expected", [])],
        ),
        "siuksliaveze_data_generated_timestamp_seconds": (
            "When the published data of a source was built (Unix time).",
            [({"source": s}, _timestamp(d["generatedAt"])) for s, d in status["sources"].items()],
        ),
        "siuksliaveze_data_areas": (
            "Schedules (groups of addresses with the same pickup days) per waste type.",
            [
                ({"source": s, "kind": kind}, count)
                for s, d in status["sources"].items()
                for kind, count in d["areas"].items()
            ],
        ),
        "siuksliaveze_data_last_date_timestamp_seconds": (
            "The last pickup date the published schedules of a source have, per waste type.",
            [
                ({"source": s, "kind": kind}, _timestamp(f"{day}T00:00:00+00:00"))
                for s, d in status["sources"].items()
                for kind, day in d.get("lastDate", {}).items()
            ],
        ),
        "siuksliaveze_data_next_due_timestamp_seconds": (
            "When the first pickup after the published schedules of a source is due, per waste "
            "type: each schedule's last date plus the days between its last pickups, the "
            "earliest after the type's last date (that date if no schedule has an interval).",
            [
                ({"source": s, "kind": kind}, _timestamp(f"{day}T00:00:00+00:00"))
                for s, d in status["sources"].items()
                for kind, day in d.get("nextDue", {}).items()
            ],
        ),
        "siuksliaveze_data_not_posted": (
            "1 for a waste type whose next period the source hadn't posted when its data was "
            "built: this run read its page on the site, and nothing there may be a later period. "
            "Without this series nothing is known about it.",
            [
                ({"source": s, "kind": kind}, 1)
                for s, d in status["sources"].items()
                for kind in d.get("notPosted", [])
            ],
        ),
        "siuksliaveze_data_places": (
            "Settlements (nemencine, nemezio, mazeikiai, telsiai, plunge, rietavas, klaipedos, "
            "jurbarkas, taurage, silale, pagegiai, siauliai, radviliskis, alytus, pasvalys, "
            "rokiskis, birzai, panevezio-r, marijampole, vilkaviskis, kalvarija, kazluruda, "
            "sakiai, raseiniai, jonava, kretinga, silute, trakai, salcininkai, kedainiai, "
            "moletai, skuodas, ukmerge, anyksciai, utena, ignalina, elektrenai, sirvintos, "
            "kupiskis, svencionys, zarasai, kaisiadorys) or addresses (kauno, kauno-ekonovus) the"
            " data covers.",
            [({"source": s}, d["places"]) for s, d in status["sources"].items()],
        ),
        "siuksliaveze_data_warnings": (
            "Warnings of the last build, e.g. rows that couldn't be linked to a settlement.",
            [({"source": s}, d["warnings"]) for s, d in status["sources"].items()],
        ),
        "siuksliaveze_data_new_warnings": (
            "Warnings of the last build that pipeline/known-warnings.json doesn't list.",
            [({"source": s}, d["newWarnings"]) for s, d in status["sources"].items()],
        ),
        "siuksliaveze_status_checked_timestamp_seconds": (
            "When this file was written, by the daily job (Unix time).",
            [({}, _timestamp(status["checkedAt"]))],
        ),
        "siuksliaveze_register_snapshot_timestamp_seconds": (
            "When the oldest Address Register snapshot the builds read (pipeline/data) was taken "
            "(Unix time, the start of its day in UTC). A CronJob refreshes them weekly.",
            [({}, _timestamp(f"{taken}T00:00:00+00:00"))]
            if (taken := status.get("registerTakenAt"))
            else [],
        ),
    }
    lines = []
    for name, (help_text, samples) in series.items():
        lines += [f"# HELP {name} {help_text}", f"# TYPE {name} gauge"]
        for labels, value in samples:
            text = ",".join(f'{key}="{val}"' for key, val in labels.items())
            lines.append(f"{name}{{{text}}} {value}" if text else f"{name} {value}")
    return "\n".join(lines) + "\n"


def publish(
    site: Path, status: dict, texts: dict[str, list[str] | None], known: dict[str, set[str]]
) -> dict:
    """Write the status files and return the warning report for comparison on PRs."""
    count_new(status, texts, known)
    report = warnings_report(status, texts, known)
    drop_unproven(status)
    # The register's snapshots are the repository's, not the site's: the builds read them.
    status["registerTakenAt"] = snapshot.register_taken_at()
    (site / "status.json").write_text(
        json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (site / "metrics.txt").write_text(metrics(status), encoding="utf-8")
    (site / "warnings.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (site / "warnings.html").write_text(warnings_page(report), encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--site", type=Path, required=True, help="directory that is published")
    parser.add_argument(
        "--known",
        type=Path,
        default=KNOWN,
        help="the warnings someone has checked (default: pipeline/known-warnings.json)",
    )
    parser.add_argument(
        "--write-known",
        action="store_true",
        help="acknowledge the site's warnings: rewrite --known from them, then report",
    )
    parser.add_argument(
        "--expected",
        type=Path,
        default=EXPECTED,
        help="the sources the site should have (default: pipeline/expected-sources.json)",
    )
    parser.add_argument(
        "--check-expected",
        action="store_true",
        help="only compare the site's sources with --expected (the live check of a PR): writes"
        " nothing, fails if they differ",
    )
    args = parser.parse_args(argv)
    status, texts = read(args.site)
    if not status["sources"]:
        print("No data files found", file=sys.stderr)
        return 1
    compare_expected(status, load_expected(args.expected))
    if args.check_expected:
        return check_expected(status, args.site)
    known = load_known(args.known)
    if args.write_known:
        listed = known_from(texts, known)
        write_known(args.known, listed)
        kept = sorted(s for s in listed if texts.get(s) is None)
        print(
            f"{args.known}: {sum(map(len, listed.values()))} warnings of {len(listed)} sources"
            + (f" ({', '.join(kept)} kept as they were: no texts on this site)" if kept else "")
        )
        known = {source: set(found) for source, found in listed.items()}
    publish(args.site, status, texts, known)
    print(metrics(status))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
