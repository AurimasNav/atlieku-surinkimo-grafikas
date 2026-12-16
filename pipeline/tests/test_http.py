import email.message
import email.utils
import errno
import io
import re
import socket
import ssl
import tokenize
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from http.client import IncompleteRead, RemoteDisconnected
from pathlib import Path

import pytest

from schedule_pipeline import http


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class Clock:
    """Seconds spent: each attempt that times out takes its timeout, each pause its length."""

    def __init__(self):
        self.now = 0.0
        self.waits: list[float] = []

    def sleep(self, seconds):
        self.waits.append(seconds)
        self.now += seconds


def fake_urlopen(outcomes, clock=None):
    """Returns a urlopen replacement that raises/returns the given outcomes in order."""
    calls = []

    def urlopen(request, timeout):
        calls.append(request.full_url)
        outcome = outcomes[len(calls) - 1]
        if isinstance(outcome, Exception):
            if clock and http.no_answer(outcome):
                clock.now += timeout
            raise outcome
        return FakeResponse(outcome)

    return urlopen, calls


def http_error(code, retry_after=None):
    headers = email.message.Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError("https://example.test", code, "error", headers, None)


def timed_out():
    return urllib.error.URLError(TimeoutError("timed out"))


def test_retries_server_errors_then_succeeds(monkeypatch):
    reset = urllib.error.URLError(ConnectionResetError(104, "Connection reset by peer"))
    urlopen, calls = fake_urlopen([http_error(500), reset, b"ok"])
    monkeypatch.setattr(http.urllib.request, "urlopen", urlopen)
    waits = []
    assert http.get("https://example.test", sleep=waits.append) == b"ok"
    assert len(calls) == 3
    assert waits == [5, 20]


@pytest.mark.parametrize(
    "error",
    [
        timed_out(),
        TimeoutError("timed out"),
        urllib.error.URLError(ConnectionRefusedError(111, "Connection refused")),
        urllib.error.URLError(socket.gaierror(-3, "Temporary failure in name resolution")),
        urllib.error.URLError(OSError(errno.ENETUNREACH, "Network is unreachable")),
        urllib.error.URLError(OSError(errno.EHOSTUNREACH, "No route to host")),
        urllib.error.URLError(ssl.SSLEOFError(8, "EOF occurred in violation of protocol")),
        RemoteDisconnected("Remote end closed connection without response"),
        IncompleteRead(b"half"),
        http_error(408),
        http_error(429),
        http_error(502),
        http_error(503),
        http_error(504),
        http_error(520),
    ],
    ids=repr,
)
def test_retries_what_may_pass(monkeypatch, error):
    urlopen, calls = fake_urlopen([error, b"ok"])
    monkeypatch.setattr(http.urllib.request, "urlopen", urlopen)
    waits = []
    assert http.get("https://example.test", sleep=waits.append) == b"ok"
    assert len(calls) == 2 and waits == [5]


@pytest.mark.parametrize(
    "error",
    [
        http_error(400),
        http_error(401),
        http_error(403),
        http_error(404),
        http_error(410),
        urllib.error.URLError("unknown url type: htp"),
        urllib.error.URLError(FileNotFoundError(2, "No such file or directory")),
        urllib.error.URLError(ssl.SSLCertVerificationError("certificate verify failed")),
    ],
    ids=repr,
)
def test_does_not_retry_what_wont_pass(monkeypatch, error):
    # A site that refuses the runners (403) falls back to its copy at once.
    urlopen, calls = fake_urlopen([error])
    monkeypatch.setattr(http.urllib.request, "urlopen", urlopen)
    waits = []
    with pytest.raises(type(error)):
        http.get("https://example.test", sleep=waits.append)
    assert len(calls) == 1 and waits == []


def test_gives_up_after_the_last_attempt(monkeypatch):
    urlopen, calls = fake_urlopen([http_error(503)] * http.ATTEMPTS + [b"ok"])
    monkeypatch.setattr(http.urllib.request, "urlopen", urlopen)
    with pytest.raises(urllib.error.HTTPError):
        http.get("https://example.test/a", sleep=lambda _: None)
    assert len(calls) == http.ATTEMPTS == 3
    # The host answered (with an error): its other files are still asked for.
    assert http.get("https://example.test/b", sleep=lambda _: None) == b"ok"


def test_a_host_that_doesnt_answer_isnt_asked_again(monkeypatch):
    # tratc.lt on 16 Dec 2026: every request timed out. The first request costs its attempts;
    # the later ones to the same host fail at once; another host is still asked.
    clock = Clock()
    urlopen, calls = fake_urlopen([timed_out()] * 3 + [b"other"], clock)
    monkeypatch.setattr(http.urllib.request, "urlopen", urlopen)
    for municipality in ("mazeikiai", "telsiai", "plunge", "rietavas"):
        with pytest.raises(urllib.error.URLError) as raised:
            http.get(f"https://www.tratc.lt/{municipality}", timeout=60, sleep=clock.sleep)
    assert len(calls) == 3
    assert str(raised.value) == (
        "<urlopen error www.tratc.lt couldn't be reached earlier in this run"
        " (URLError: <urlopen error timed out>); not asked again>"
    )
    # 3 attempts of 60 s and the pauses: 3.4 minutes, where 5 attempts per municipality took 22.
    assert clock.now == 3 * 60 + 5 + 20
    assert http.get("https://example.test", sleep=clock.sleep) == b"other"


@pytest.mark.parametrize(
    "error",
    [
        # Unwrapped: the server took the request, then stalled or dropped the answer.
        TimeoutError("timed out"),
        RemoteDisconnected("Remote end closed connection without response"),
        ConnectionResetError(104, "Connection reset by peer"),
        http_error(503),
    ],
    ids=repr,
)
def test_a_host_that_took_the_request_is_asked_for_its_other_files(monkeypatch, error):
    # One file that stalls three times keeps its rows of yesterday; the next is still read.
    urlopen, calls = fake_urlopen([error] * 3 + [b"next"])
    monkeypatch.setattr(http.urllib.request, "urlopen", urlopen)
    with pytest.raises(type(error)):
        http.get("https://example.test/stalls.pdf", sleep=lambda _: None)
    assert http.get("https://example.test/next.pdf", sleep=lambda _: None) == b"next"


def test_another_port_of_the_host_is_asked(monkeypatch):
    urlopen, calls = fake_urlopen([timed_out()] * 3 + [b"other port"])
    monkeypatch.setattr(http.urllib.request, "urlopen", urlopen)
    with pytest.raises(urllib.error.URLError):
        http.get("https://example.test/a", sleep=lambda _: None)
    assert http.get("https://example.test:8443/a", sleep=lambda _: None) == b"other port"


def test_a_body_cut_short_doesnt_stop_the_host(monkeypatch):
    urlopen, calls = fake_urlopen([IncompleteRead(b"")] * 3 + [b"ok"])
    monkeypatch.setattr(http.urllib.request, "urlopen", urlopen)
    with pytest.raises(IncompleteRead):
        http.get("https://example.test/a", sleep=lambda _: None)
    assert http.get("https://example.test/b", sleep=lambda _: None) == b"ok"


def test_waits_as_long_as_the_server_asks_up_to_a_minute(monkeypatch):
    urlopen, calls = fake_urlopen([http_error(429, "30"), http_error(503, "2"), b"ok"])
    monkeypatch.setattr(http.urllib.request, "urlopen", urlopen)
    waits = []
    assert http.get("https://example.test", sleep=waits.append) == b"ok"
    assert waits == [30, 20]  # the longer of the pause and Retry-After
    # Retry-After as a date.
    later = email.utils.format_datetime(datetime.now(UTC) + timedelta(seconds=45), usegmt=True)
    urlopen, calls = fake_urlopen([http_error(503, later), b"ok"])
    monkeypatch.setattr(http.urllib.request, "urlopen", urlopen)
    waits = []
    assert http.get("https://example.test", sleep=waits.append) == b"ok"
    assert 40 <= waits[0] <= 45
    # Longer than a minute: no retry.
    urlopen, calls = fake_urlopen([http_error(429, "120"), b"ok"])
    monkeypatch.setattr(http.urllib.request, "urlopen", urlopen)
    waits = []
    with pytest.raises(urllib.error.HTTPError):
        http.get("https://example.test", sleep=waits.append)
    assert len(calls) == 1 and waits == []
    assert http.retry_after(http_error(503, "soon")) is None
    assert http.retry_after(http_error(503)) is None
    assert http.retry_after(http_error(503, "\u00b2")) is None  # a digit, not an ASCII one
    assert http.retry_after(http_error(503, "-5")) is None
    # A date in the past: the usual pause. "-0000" (no zone given) is UTC.
    assert http.retry_after(http_error(503, "Wed, 16 Dec 2026 10:00:00 GMT")) == 0
    in_a_while = (datetime.now(UTC) + timedelta(seconds=50)).strftime("%a, %d %b %Y %H:%M:%S")
    assert 40 <= http.retry_after(http_error(503, f"{in_a_while} -0000")) <= 50


def test_the_time_a_request_takes_is_bounded(monkeypatch):
    # Every attempt times out: three timeouts and the two pauses, once per host.
    clock = Clock()
    urlopen, calls = fake_urlopen([timed_out()] * 3, clock)
    monkeypatch.setattr(http.urllib.request, "urlopen", urlopen)
    with pytest.raises(urllib.error.URLError):
        http.get("https://example.test", timeout=120, sleep=clock.sleep)
    assert clock.now == 3 * 120 + 25
    # Server errors with the longest pauses a server may ask for.
    clock = Clock()
    urlopen, calls = fake_urlopen([http_error(503, "60")] * 3, clock)
    monkeypatch.setattr(http.urllib.request, "urlopen", urlopen)
    with pytest.raises(urllib.error.HTTPError):
        http.get("https://busy.test", sleep=clock.sleep)
    assert clock.waits == [60, 60]


def test_posts_and_cookie_openers_retry_alike(monkeypatch):
    urlopen, calls = fake_urlopen([http_error(502), b"posted"])
    monkeypatch.setattr(http.urllib.request, "urlopen", urlopen)
    assert http.post("https://example.test", {"a": "1"}, sleep=lambda _: None) == b"posted"
    assert len(calls) == 2

    class Opener:
        def __init__(self):
            self.open, self.calls = fake_urlopen([timed_out(), b"csv"])

    opener = Opener()
    request = urllib.request.Request("https://sharepoint.test/download")
    assert http.open_request(request, 300, lambda _: None, opener) == b"csv"
    assert len(opener.calls) == 2


def code(text: str) -> list[str]:
    """The names and operators of Python source, without its comments and strings (a docstring
    may quote `<urlopen error timed out>`)."""
    skip = {tokenize.COMMENT, tokenize.STRING, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT}
    skip |= {tokenize.DEDENT, tokenize.ENDMARKER}
    skip |= {
        getattr(tokenize, n) for n in ("FSTRING_MIDDLE", "TSTRING_MIDDLE") if hasattr(tokenize, n)
    }
    return [
        t.string for t in tokenize.generate_tokens(io.StringIO(text).readline) if t.type not in skip
    ]


def opened_url(tokens: list[str]) -> bool:
    """Whether the code calls an opener's .open(…): `opener.open(`, `self.opener.open(`, or
    `build_opener(…).open(`."""
    for i, token in enumerate(tokens[2:-1], 2):
        if token != "open" or tokens[i - 1] != "." or tokens[i + 1] != "(":
            continue
        if "opener" in tokens[i - 2].lower():
            return True
        if tokens[i - 2] == ")":  # the result of a call: whose?
            depth, k = 0, i - 2
            while k >= 0:
                depth += {")": 1, "(": -1}.get(tokens[k], 0)
                if depth == 0:
                    break
                k -= 1
            if k > 0 and tokens[k - 1] == "build_opener":
                return True
    return False


def test_every_request_goes_through_open_request():
    # No module opens a URL itself: each goes through http (get, post or open_request). The only
    # other open() is pdfplumber's, of bytes already downloaded.
    package = Path(http.__file__).parent
    for path in package.glob("*.py"):
        if path.name == "http.py":
            continue
        text = path.read_text(encoding="utf-8")
        tokens = code(text)
        assert not {"urlopen", "urlretrieve", "HTTPConnection", "HTTPSConnection"} & set(tokens), (
            path.name
        )
        # An opener's .open(…): an OpenerDirector, by name or straight from build_opener(…).
        # (A file's or a PDF's .open(…) is no request.)
        assert not opened_url(tokens), path.name
        assert not re.search(
            r"^\s*(import|from)\s+(requests|httpx|urllib3|aiohttp)\b", text, re.M
        ), path.name


def test_the_check_finds_a_request_but_not_a_quote():
    assert opened_url(code("opener.open(r)\n")) and opened_url(code("self.opener.open(r)\n"))
    assert opened_url(code("urllib.request.build_opener(h).open(r)\n"))
    assert not opened_url(code("path.open('rb')\npdfplumber.open(io.BytesIO(b))\n"))
    assert not opened_url(code("Path(x).open()\nself.open = []\n"))
    assert "urlopen" in code("with urllib.request.urlopen(url) as r:\n    pass\n")
    assert "urlopen" not in code('"""A `<urlopen error timed out>` line."""\n# urlopen\n')
    assert "urlopen" not in code('x = f"{error} <urlopen error>"\n')
