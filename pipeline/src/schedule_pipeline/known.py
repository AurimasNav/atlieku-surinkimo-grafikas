"""Acknowledged warnings that no build gives any more, dropped from pipeline/known-warnings.json.

pipeline/known-warnings.json lists the build warnings someone has checked; a warning it doesn't
list fires ScheduleDataNewWarnings (status.py). Its years and dates are written as `#`, so an
entry acknowledged one December for a note about next year's routes ("the 2026 row … isn't in the
2027 file") would also match the same note a year later and hide it. Entries are added by
`status --write-known` from a PR's site, which replaces only the lists of that site's sources, so
they pile up (1234 entries on 17 Dec 2026, 637 of them such notes). So an entry that its source's
builds haven't given for DAYS (30) days is dropped, automatically, and nothing is ever added:

1. The daily job (`--track`, after the status step) records, per source, the `generatedAt` of
   its latest build (`builtAt`) and, per entry, since when its builds don't give it (`missing`,
   null while they do): known-warnings-seen.json in the site, carried forward from the published
   one (Pages keeps no history, and run artifacts last a day). `missing` is the `generatedAt` of
   the first build that didn't give it. A part kept from an earlier build republishes that
   build's warnings and time, so it is no build: a source whose build fails changes nothing until
   it builds again (ScheduleDataStale is the alert for that). An entry the record doesn't have
   yet (just acknowledged) is missing from that run on if the build doesn't give it.
2. Monthly, the `known-warnings` CronJob in k8s-at-home (gitops/siuksliaveze-snapshot, next to the
   jobs that refresh pipeline/data) runs `--prune`: it reads the published record and drops the
   entries missing for DAYS days by their source's latest build (`builtAt - missing`), then opens
   and merges the PR as it does for pipeline/data. A source no build publishes any more (not in
   pipeline/expected-sources.json) counts the calendar from its last build, and its list goes
   with its last entry.

If the published record can't be read or carried forward, every entry starts again from that
run, with an annotation: that only delays the drops.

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


def _later(a: str | None, b: str | None) -> bool:
    """Whether `a` is a later time than `b` (None: no time)."""
    return a is not None and (b is None or _time(a) > _time(b))


def track(
    before: dict | None,
    known: dict[str, set[str]],
    published: dict,
    texts: dict[str, list[str] | None],
) -> dict:
    """The record after today's run: for each source of `known`, the `generatedAt` of its latest
    build (`builtAt`) and, for each of its entries, since when its builds don't give it
    (`missing`; None while they do). `before` is the record published last time (None: there is
    none); `published` and `texts` are what status.read found in today's site."""
    now = published["checkedAt"]
    earlier = (before or {}).get("sources", {})
    sources: dict[str, dict] = {}
    for source, entries in sorted(known.items()):
        old = earlier.get(source, {})
        old_missing = old.get("missing", {})
        built = None
        given: set[str] = set()
        # Data published without its texts (before the builds published them) tells nothing.
        if texts.get(source) is not None:
            built = published["sources"].get(source, {}).get("generatedAt")
            given = {
                status.normalise(text)
                for text in texts[source] or []
                if not status.used_the_copy(text)
            }
        # A part kept from an earlier build has that build's generatedAt: no new build.
        new_build = _later(built, old.get("builtAt"))
        missing: dict[str, str | None] = {}
        for entry in sorted(entries):
            if entry in given:
                missing[entry] = None
            elif entry not in old_missing:
                missing[entry] = now  # not recorded yet: from this run
            elif old_missing[entry] is None and new_build:
                missing[entry] = built
            else:
                missing[entry] = old_missing[entry]
        sources[source] = {
            "builtAt": built if new_build else old.get("builtAt"),
            "missing": missing,
        }
    return {"checkedAt": now, "days": DAYS, "sources": sources}


def prune(
    known: dict[str, list[str]], record: dict, expected: list[str], days: int = DAYS
) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """`known` without the entries their source's latest build has missed for `days` days (for a
    source not in `expected`: `days` days of the calendar since it last built them); (kept,
    dropped). Only drops: every kept entry is one of `known`, in its order. Entries and sources
    the record doesn't have stay."""
    limit = timedelta(days=days)
    kept: dict[str, list[str]] = {}
    dropped: dict[str, list[str]] = {}
    for source, entries in known.items():
        tracked = record.get("sources", {}).get(source) or {}
        built = tracked.get("builtAt")
        missing = tracked.get("missing", {})
        removed = source not in expected
        until = record.get("checkedAt") if removed else built
        kept_here, gone = [], []
        for entry in entries:
            key = status.normalise(entry)
            since = missing.get(key)
            if removed and key in missing and since is None:
                since = built  # given by its last build
            old = until is not None and since is not None and _time(until) - _time(since) >= limit
            (gone if old else kept_here).append(entry)
        if gone:
            dropped[source] = gone
        if kept_here or not removed or source not in dropped:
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
        published, texts = status.read(args.site)
        known = status.load_known(args.known)
        try:
            before = load(args.seen)
            if before is None:
                raise FileNotFoundError(f"{args.seen} isn't published")
            record = track(before, known, published, texts)
        except Exception as error:
            # It only delays drops: every entry the builds don't give is missing from now.
            failure.annotate(
                f"{FILE} couldn't be carried forward ({failure.text(error)}): starting anew"
            )
            record = track(None, known, published, texts)
        (args.site / FILE).write_text(
            json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
        missing = sum(
            1
            for data in record["sources"].values()
            for since in data["missing"].values()
            if since is not None
        )
        print(f"{args.site / FILE}: {missing} entries their sources' builds don't give")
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
