"""HTTP downloads: every network request of the pipeline goes through `open_request` (`get` and
`post` build the request), which retries what may pass and nothing else.

Retried, twice (5 s, then 20 s later): a timeout, a refused, reset or dropped connection (a TLS
handshake cut short too), a failed name lookup, a body cut short, and HTTP 408, 429 and 5xx. A
`Retry-After` of up to a minute is waited for instead of the shorter pause; a longer one ends the
retries at once. Any other HTTP error (403, 404, ...) fails at once: a site that refuses the
runners (403) falls back to its copy without waiting.

The time is bounded. A request whose attempts all time out takes three times its timeout plus
25 s of pauses (up to two minutes of pauses when a server asks for longer ones). A host that
couldn't be reached at all (no connection after the last attempt: the name lookup, the connection
or the TLS handshake failed) isn't asked again in the same run: its later requests fail at once,
so a provider whose site is down costs one request's attempts, not one per file or municipality
(on 16 Dec 2026 tratc.lt timing out cost the daily job 22.6 minutes: four municipalities, five
attempts of 60 s each). A host that connected but stalled or failed on one file is still asked for
the others.
"""

from __future__ import annotations

import email.utils
import errno
import http.client
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime

USER_AGENT = (
    "atlieku-surinkimo-grafikas/0.1 (+https://github.com/AurimasNav/atlieku-surinkimo-grafikas)"
)
# The pauses before the second and the third attempt.
WAITS = (5, 20)
ATTEMPTS = len(WAITS) + 1
# The longest Retry-After waited for.
MAX_RETRY_AFTER = 60
# HTTP statuses that may pass: a request timeout, a rate limit and server errors (5xx).
RETRY_STATUSES = frozenset({408, 429} | set(range(500, 600)))

# OS errors of a network or host that can't be reached (no answer, as a timeout).
_UNREACHABLE_ERRNOS = frozenset(
    {errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ENETDOWN, errno.EHOSTDOWN}
)
# Hosts (with their port) that couldn't be reached after the last attempt: host -> what happened.
_unreachable: dict[str, str] = {}


def get(url: str, timeout: float = 120, user_agent: str = USER_AGENT, sleep=time.sleep) -> bytes:
    """GET `url`, retrying what may pass (see above)."""
    request = urllib.request.Request(url, headers={"User-Agent": user_agent})
    return open_request(request, timeout, sleep)


def post(url: str, form: dict[str, str], timeout: float = 120, sleep=time.sleep) -> bytes:
    """POST `form` to `url` (application/x-www-form-urlencoded), retrying as get does."""
    request = urllib.request.Request(
        url, data=urllib.parse.urlencode(form).encode(), headers={"User-Agent": USER_AGENT}
    )
    return open_request(request, timeout, sleep)


def open_request(
    request: urllib.request.Request,
    timeout: float,
    sleep: Callable[[float], object] = time.sleep,
    opener: urllib.request.OpenerDirector | None = None,
) -> bytes:
    """Opens `request` (any method and headers; with `opener`, e.g. one that keeps cookies),
    retrying what may pass (see above)."""
    host = urllib.parse.urlsplit(request.full_url).netloc
    if host in _unreachable:
        raise urllib.error.URLError(
            f"{host} couldn't be reached earlier in this run ({_unreachable[host]});"
            " not asked again"
        )
    open_url = opener.open if opener else urllib.request.urlopen
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with open_url(request, timeout=timeout) as response:
                return response.read()
        except Exception as error:
            if not transient(error):
                raise
            if attempt == ATTEMPTS:
                if not_reached(error):
                    _unreachable[host] = f"{type(error).__name__}: {error}"
                raise
            wait = WAITS[attempt - 1]
            asked = retry_after(error)
            if asked is not None:
                if asked > MAX_RETRY_AFTER:
                    raise
                wait = max(wait, asked)
        sleep(wait)
    raise AssertionError("unreachable")


def _reason(error: BaseException) -> BaseException | None:
    """The error behind a URLError (urlopen wraps what the socket raised), or the error itself."""
    if isinstance(error, urllib.error.HTTPError):
        return error
    if isinstance(error, urllib.error.URLError):
        return error.reason if isinstance(error.reason, BaseException) else None
    return error


def no_answer(error: BaseException) -> bool:
    """No answer: a timeout, a refused, reset or closed connection (a TLS handshake cut short
    too), an unreachable network or host, or a failed name lookup."""
    reason = _reason(error)
    if isinstance(reason, OSError) and reason.errno in _UNREACHABLE_ERRNOS:
        return True
    return isinstance(reason, (TimeoutError, ConnectionError, socket.gaierror, ssl.SSLEOFError))


def not_reached(error: BaseException) -> bool:
    """No answer before the request was sent (the name lookup, the connection or the TLS
    handshake): urlopen wraps exactly those in a URLError, and they don't depend on the URL. A
    timeout or a dropped connection while waiting for the answer or reading it comes unwrapped,
    and may be one slow file's."""
    return type(error) is urllib.error.URLError and no_answer(error)


def transient(error: BaseException) -> bool:
    """A failure that may pass if asked again: no answer, a body cut short, or HTTP 408, 429 or
    5xx."""
    reason = _reason(error)
    if isinstance(reason, urllib.error.HTTPError):
        return reason.code in RETRY_STATUSES
    return no_answer(error) or isinstance(reason, http.client.IncompleteRead)


def retry_after(error: BaseException) -> float | None:
    """The seconds an HTTP error's Retry-After asks to wait (a number or a date), if any."""
    if not isinstance(error, urllib.error.HTTPError) or error.headers is None:
        return None
    value = (error.headers.get("Retry-After") or "").strip()
    if not value:
        return None
    if value.isascii() and value.isdigit():
        return float(value)
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:  # "-0000": UTC, as RFC 5322 reads it
        when = when.replace(tzinfo=UTC)
    return max(0.0, (when - datetime.now(UTC)).total_seconds())


def forget() -> None:
    """Asks every host again (tests)."""
    _unreachable.clear()
