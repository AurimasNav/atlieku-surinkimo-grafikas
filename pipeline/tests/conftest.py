"""Shared test setup."""

import json
import os
from datetime import UTC, date, datetime, time

import pytest
import time_machine

from schedule_pipeline import addresses, http, registry, snapshot

# The day of the whole suite, for the tests and the code they run (date.today(), datetime.now()
# and time.time(), however a module imported them), so that a test's result depends on the commit
# and not on the day it runs. The daily job publishes nothing while a test fails: with the
# calendar's day, two tests over stored 2026 files would have stopped the data of every
# municipality on 1 January 2027. $TESTS_TODAY (YYYY-MM-DD) sets another day:
# schedule-data-ahead.yml runs the suite weekly with the clock 14 days ahead of the calendar.
TODAY = date.fromisoformat(os.environ.get("TESTS_TODAY") or "2026-12-23")


def _noon(day: date) -> datetime:
    # The same date in every time zone of Europe and America.
    return datetime.combine(day, time(12), UTC)


# Here and not in a fixture: test modules read the day when they are imported too. The clock runs
# on from noon, so time differences stay real.
time_machine.travel(_noon(TODAY)).start()


@pytest.fixture
def on_day(time_machine):
    """on_day(date(2026, 11, 21)) puts the rest of the test on that day: for a test that depends on
    the day, usually the one its stored files were saved."""
    return lambda day: time_machine.move_to(_noon(day))


@pytest.fixture
def copy_day():
    """copy_day(folder) is the day the site copy in the folder was taken. The copies in
    pipeline/data are refreshed when a site's files change, so a test of one takes its day from
    the copy: on a fixed day it would fail once the copy has only a later year's files."""

    def taken(folder):
        index = json.loads((folder / snapshot.SITE_COPY_INDEX).read_text(encoding="utf-8"))
        return date.fromisoformat(index["takenAt"])

    return taken


@pytest.fixture(autouse=True)
def no_live_register(monkeypatch):
    """The builds read the register's snapshots in pipeline/data and never its sites, which
    refuse GitHub's runners (build.from_snapshot): a test that reaches them fails."""

    def asked(*args, **kwargs):
        pytest.fail("asked the live Address Register; the builds read the snapshots")

    monkeypatch.setattr(registry, "fetch", asked)
    monkeypatch.setattr(registry, "_get_all", asked)
    monkeypatch.setattr(addresses, "fetch", asked)
    monkeypatch.setattr(addresses, "fetch_all", asked)
    monkeypatch.setattr(addresses, "_download", asked)


@pytest.fixture(autouse=True)
def _ask_every_host_again():
    # http remembers, for the rest of a run, hosts that couldn't be reached: not across tests.
    http.forget()
    yield
    http.forget()


@pytest.fixture(autouse=True)
def _no_step_files_of_the_runner(monkeypatch):
    """On GitHub's runners the pytest step has $GITHUB_STEP_SUMMARY and $GITHUB_OUTPUT, and the
    code under test appends to them when they are set: the tests would write their summaries and
    outputs into the job's, from every worker at once. A test that checks them sets its own."""
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
