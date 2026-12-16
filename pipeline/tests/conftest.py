import pytest

from schedule_pipeline import http


@pytest.fixture(autouse=True)
def _ask_every_host_again():
    # http remembers, for the rest of a run, hosts that didn't answer: not across tests.
    http.forget()
    yield
    http.forget()
