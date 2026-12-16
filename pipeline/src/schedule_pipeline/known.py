"""Acknowledged warnings that no build gives any more, dropped from pipeline/known-warnings.json.

pipeline/known-warnings.json lists the build warnings someone has checked; a warning it doesn't
list fires ScheduleDataNewWarnings (status.py). Its years and dates are written as `#`, so an
entry acknowledged one December for a note about next year's routes ("the 2026 row … isn't in the
2027 file") would also match the same note a year later and hide it. Entries are added by
`status --write-known` from a PR's site, which replaces only the lists of that site's sources, so
they pile up (1234 entries on 16 Dec 2026, 637 of them such notes). So an entry that no build of
its source has given for DAYS (30) days is dropped, automatically, and nothing is ever added:

1. The daily job (`--track`, after the status step) records when each entry was last given:
   known-warnings-seen.json in the site, carried forward from the published one (Pages keeps no
   history, and run artifacts last a day). An entry is seen when its source's build gives it, at
   that build's `generatedAt`; a part kept from an earlier build republishes that build's
   warnings and time, so it sees nothing new. An entry the record doesn't have yet (just
   acknowledged, or the record couldn't be read) is counted from now.
2. Monthly, the `known-warnings` CronJob in k8s-at-home (gitops/siuksliaveze-snapshot, next to the
   jobs that refresh pipeline/data) runs `--prune`: it reads the published record, drops the
   entries their source hasn't given in DAYS days of its builds, and opens and merges the PR as
   it does for pipeline/data.

The days are counted on the source's own builds (its latest `generatedAt`), not the calendar: a
source whose build fails keeps yesterday's data and all its entries until it builds again
(ScheduleDataStale is the alert for that). A source no build publishes any more (not in
pipeline/expected-sources.json) has its entries dropped DAYS days after it last gave them, and
its list goes with the last one.

    python -m schedule_pipeline.known --track --site ../site
    python -m schedule_pipeline.known --prune
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import failure, http, status
from .build import PUBLISHED_URL

DAYS = 30
FILE = "known-warnings-seen.json"
SEEN_URL = f"{PUBLISHED_URL}/{FILE}"
# A record older than this means the daily job stopped publishing it: --prune fails rather than
# work from it.
STALE = timedelta(days=3)


def _time(iso: str) -> datetime:
    return datetime.fromisoformat(iso)


def _latest(*values: str | None) -> str | None:
    found = [v for v in values if v]
    return max(found, key=_time) if found else None


def track(
    before: dict | None,
    known: dict[str, set[str]],
    published: dict,
    texts: dict[str, list[str] | None],
) -> dict:
    """The record after today's run: for each source of `known`, the latest `generatedAt` of its
    builds (`builtAt`) and, for each of its entries, when a build last gave it (`seen`). `before`
    is the record published last time (None: there is none); `published` and `texts` are what
    status.read found in today's site."""
    now = published["checkedAt"]
    earlier = (before or {}).get("sources", {})
    sources: dict[str, dict] = {}
    for source, entries in sorted(known.items()):
        old = earlier.get(source, {})
        built = None
        given = set()
        # Data published without its texts (before the builds published them) tells nothing.
        if texts.get(source) is not None:
            built = published["sources"].get(source, {}).get("generatedAt")
            given = {
                status.normalise(text)
                for text in texts[source] or []
                if not status.used_the_copy(text)
            }
        seen = {}
        for entry in sorted(entries):
            last = old.get("seen", {}).get(entry)
            if entry in given:
                last = _latest(last, built)
            seen[entry] = last or now
        sources[source] = {"builtAt": _latest(old.get("builtAt"), built), "seen": seen}
    return {"checkedAt": now, "days": DAYS, "sources": sources}


def prune(
    known: dict[str, list[str]], record: dict, expected: list[str], days: int = DAYS
) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """`known` without the entries whose source has built for `days` days since one last gave
    them (for a source not in `expected`, `days` days of the calendar); (kept, dropped). Only
    drops: every kept entry is one of `known`, in its order. Entries and sources the record
    doesn't have stay."""
    limit = timedelta(days=days)
    kept: dict[str, list[str]] = {}
    dropped: dict[str, list[str]] = {}
    for source, entries in known.items():
        tracked = record.get("sources", {}).get(source) or {}
        until = tracked.get("builtAt") if source in expected else record.get("checkedAt")
        seen = tracked.get("seen", {})
        kept_here, gone = [], []
        for entry in entries:
            last = seen.get(status.normalise(entry))
            old = until is not None and last is not None and _time(until) - _time(last) >= limit
            (gone if old else kept_here).append(entry)
        if gone:
            dropped[source] = gone
        if kept_here or source in expected or source not in dropped:
            kept[source] = kept_here
    if not all(set(kept[s]) <= set(known[s]) for s in kept) or not set(kept) <= set(known):
        raise AssertionError("prune may only drop entries")
    return kept, dropped


def load(where: str) -> dict | None:
    """A record: a URL (None if it isn't published: HTTP 404) or a file (None if it doesn't
    exist)."""
    if "://" not in where:
        path = Path(where)
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    try:
        return json.loads(http.get(where, timeout=30))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument(
        "--track", action="store_true", help=f"write <site>/{FILE} (the daily job, after status)"
    )
    action.add_argument(
        "--prune",
        action="store_true",
        help=f"drop the entries of --known their source hasn't given in {DAYS} days",
    )
    parser.add_argument("--site", type=Path, help="the site about to be published (--track)")
    parser.add_argument("--seen", default=SEEN_URL, help=f"the published {FILE} (URL or file)")
    parser.add_argument("--known", type=Path, default=status.KNOWN)
    parser.add_argument("--expected", type=Path, default=status.EXPECTED)
    args = parser.parse_args(argv)
    if args.track:
        if args.site is None:
            parser.error("--track needs --site")
        try:
            before = load(args.seen)
        except Exception as error:
            # It only delays drops: the entries are counted from now.
            failure.annotate(f"{FILE} couldn't be read ({failure.text(error)}): starting anew")
            before = None
        published, texts = status.read(args.site)
        record = track(before, status.load_known(args.known), published, texts)
        (args.site / FILE).write_text(
            json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
        unseen = sum(
            1
            for data in record["sources"].values()
            for when in data["seen"].values()
            if data["builtAt"] and _time(when) < _time(data["builtAt"])
        )
        print(f"{args.site / FILE}: {unseen} entries their source's last build didn't give")
        return 0
    record = load(args.seen)
    if record is None:
        print(f"{args.seen}: not published; nothing dropped", file=sys.stderr)
        return 1
    age = datetime.now(UTC) - _time(record["checkedAt"])
    if age > STALE:
        print(
            f"{args.seen} is from {record['checkedAt']}: the daily job hasn't recorded since;"
            " nothing dropped",
            file=sys.stderr,
        )
        return 1
    known = json.loads(args.known.read_text(encoding="utf-8"))
    kept, dropped = prune(known, record, status.load_expected(args.expected))
    for source, entries in sorted(dropped.items()):
        print(f"{source}: {len(entries)} dropped")
        for entry in entries:
            print(f"  - {entry}")
    if dropped:
        status.write_known(args.known, dict(sorted(kept.items())))
    total = sum(map(len, dropped.values()))
    print(f"{args.known}: {total} entries dropped (record of {record['checkedAt']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
