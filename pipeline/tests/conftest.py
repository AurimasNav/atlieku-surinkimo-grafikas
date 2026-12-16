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
