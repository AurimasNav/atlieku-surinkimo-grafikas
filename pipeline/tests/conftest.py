"""Shared test setup."""

import pytest

from schedule_pipeline import addresses, http, registry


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
