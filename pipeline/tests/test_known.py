"""Dropping acknowledged warnings no build gives any more (schedule_pipeline.known)."""

import json
import re
import urllib.error
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from schedule_pipeline import known, status

ROOT = Path(__file__).resolve().parents[2]
DAILY = ROOT / ".github" / "workflows" / "schedule-data.yml"

YEAR_JOIN = (
    "glass: the # row 'Ąžuolų k. - Beržų g.' isn't in the # file; its dates are left out until #"
)
RAW_YEAR_JOIN = (
    "glass: the 2026 row 'Ąžuolų k. - Beržų g.' isn't in the 2027 file; its dates are left out"
    " until 2027"
)
PLACE = "not a settlement or a street: glass: Kretingos r.: SB „Pavyzdys“"


def day(n: int, hour: int = 5) -> str:
    """A run's time: day `n` after 1 Dec 2026."""
    return (datetime(2026, 12, 1, hour, tzinfo=UTC) + timedelta(days=n)).isoformat()


def run(before, known_entries, built, texts, checked):
    """One daily run: `built` = {source: generatedAt} as status.read gives it."""
    published = {
        "checkedAt": checked,
        "sources": {source: {"generatedAt": when} for source, when in built.items()},
    }
    return known.track(before, known_entries, published, texts)


def test_records_since_when_an_entry_isnt_given():
    entries = {"klaipedos": {YEAR_JOIN, PLACE}}
    first = run(
        None, entries, {"klaipedos": day(1)}, {"klaipedos": [RAW_YEAR_JOIN, PLACE]}, day(1, 6)
    )
    assert first["checkedAt"] == day(1, 6)
    assert first["sources"]["klaipedos"] == {
        "builtAt": day(1),
        "missing": {PLACE: None, YEAR_JOIN: None},
    }
    # Not given from day 2: missing since that build, however many builds follow.
    record = first
    for n in (2, 3, 4):
        record = run(record, entries, {"klaipedos": day(n)}, {"klaipedos": [PLACE]}, day(n, 6))
    assert record["sources"]["klaipedos"] == {
        "builtAt": day(4),
        "missing": {PLACE: None, YEAR_JOIN: day(2)},
    }
    # Given again: no longer missing.
    record = run(record, entries, {"klaipedos": day(5)}, {"klaipedos": [RAW_YEAR_JOIN]}, day(5, 6))
    assert record["sources"]["klaipedos"]["missing"] == {PLACE: day(5), YEAR_JOIN: None}


def test_an_entry_not_recorded_yet_is_missing_from_now():
    # Just acknowledged, or no record: missing from this run if the build doesn't give it.
    record = run(None, {"kretinga": {PLACE}}, {"kretinga": day(3)}, {"kretinga": []}, day(3, 6))
    assert record["sources"]["kretinga"]["missing"] == {PLACE: day(3, 6)}
    later = run(record, {"kretinga": {PLACE}}, {"kretinga": day(4)}, {"kretinga": []}, day(4, 6))
    assert later["sources"]["kretinga"]["missing"] == {PLACE: day(3, 6)}


def test_a_kept_part_is_no_build():
    # The build failed and an earlier part was kept: its warnings and generatedAt are day 1's.
    entries = {"siauliai": {YEAR_JOIN, PLACE}}
    record = run(None, entries, {"siauliai": day(1)}, {"siauliai": [YEAR_JOIN]}, day(1, 6))
    for n in range(2, 41):
        record = run(record, entries, {"siauliai": day(1)}, {"siauliai": [YEAR_JOIN]}, day(n, 6))
    assert record["sources"]["siauliai"] == {
        "builtAt": day(1),
        "missing": {PLACE: day(1, 6), YEAR_JOIN: None},
    }
    kept, dropped = known.prune({"siauliai": [PLACE, YEAR_JOIN]}, record, ["siauliai"])
    assert dropped == {} and kept == {"siauliai": [PLACE, YEAR_JOIN]}
    # It builds again on day 41 without the note: missing from that build, not from day 1.
    record = run(record, entries, {"siauliai": day(41)}, {"siauliai": []}, day(41, 6))
    assert record["sources"]["siauliai"]["missing"] == {PLACE: day(1, 6), YEAR_JOIN: day(41)}
    kept, dropped = known.prune({"siauliai": [PLACE, YEAR_JOIN]}, record, ["siauliai"])
    # PLACE wasn't given by the builds of day 1 and day 41, 40 days apart; the note was given
    # until the failure.
    assert dropped == {"siauliai": [PLACE]} and kept == {"siauliai": [YEAR_JOIN]}


def test_texts_that_never_count():
    # A site copy used is never new and never listed; data published before the texts were
    # has no texts; a source the run didn't publish has no time.
    copy = "https://www.zarasai.lt/x: unavailable; used the copy"
    entries = {"zarasai": {copy}, "kauno": {PLACE}, "elektrenai": {PLACE}}
    texts = {
        "zarasai": [
            "https://www.zarasai.lt/x: unavailable (HTTP Error 403: Forbidden); used the copy"
            " from 2026-12-01 (15 days old)"
        ],
        "kauno": None,
    }
    record = run(None, entries, {"zarasai": day(5), "kauno": day(5)}, texts, day(5, 6))
    assert record["sources"]["zarasai"] == {"builtAt": day(5), "missing": {copy: day(5, 6)}}
    assert record["sources"]["kauno"] == {"builtAt": None, "missing": {PLACE: day(5, 6)}}
    assert record["sources"]["elektrenai"] == {"builtAt": None, "missing": {PLACE: day(5, 6)}}


def test_a_source_missing_from_the_site_keeps_its_last_build():
    # Its build failed with nothing to keep: the record keeps what it knew.
    entries = {"skuodas": {PLACE}}
    first = run(None, entries, {"skuodas": day(1)}, {"skuodas": [PLACE]}, day(1, 6))
    second = run(first, entries, {}, {}, day(2, 6))
    assert second["sources"]["skuodas"] == {"builtAt": day(1), "missing": {PLACE: None}}


def test_entries_and_sources_no_longer_listed_leave_the_record():
    first = run(None, {"a": {PLACE, YEAR_JOIN}, "b": {PLACE}}, {"a": day(1)}, {"a": []}, day(1))
    second = run(first, {"a": {PLACE}}, {"a": day(2)}, {"a": []}, day(2))
    assert second["sources"] == {"a": {"builtAt": day(2), "missing": {PLACE: day(1)}}}


def record_of(sources, checked=None):
    return {"checkedAt": checked or day(60), "days": 30, "sources": sources}


def test_drops_what_the_source_has_missed_for_30_days():
    entries = {"klaipedos": [PLACE, YEAR_JOIN, "a third"]}
    missing = {PLACE: None, YEAR_JOIN: day(31), "a third": day(32)}
    record = record_of({"klaipedos": {"builtAt": day(61), "missing": missing}})
    kept, dropped = known.prune(entries, record, ["klaipedos"])
    assert dropped == {"klaipedos": [YEAR_JOIN]}  # 30 days exactly
    assert kept == {"klaipedos": [PLACE, "a third"]}  # 29 days: stays


def test_the_year_join_notes_go_by_february():
    # The notes about next year's routes are given until 31 December, then no more: by the first
    # prune in February they are gone; a warning given every day stays.
    entries = {"klaipedos": {YEAR_JOIN, PLACE}}
    record = None
    for n in range(20, 31 + 31 + 1):  # 21 Dec 2026 to 1 Feb 2027
        given = [PLACE, YEAR_JOIN] if n <= 30 else [PLACE]
        record = run(record, entries, {"klaipedos": day(n)}, {"klaipedos": given}, day(n, 6))
    kept, dropped = known.prune({"klaipedos": sorted(entries["klaipedos"])}, record, ["klaipedos"])
    assert dropped == {"klaipedos": [YEAR_JOIN]}
    assert kept == {"klaipedos": [PLACE]}


def test_a_source_no_build_publishes_goes_by_the_calendar():
    # Removed from expected-sources.json: no build will come, so the calendar counts from its
    # last build, for the entries it gave then too.
    tracked = {"builtAt": day(1), "missing": {PLACE: None}}
    kept, dropped = known.prune({"old": [PLACE]}, record_of({"old": tracked}, day(30)), ["new"])
    assert kept == {"old": [PLACE]} and dropped == {}
    kept, dropped = known.prune({"old": [PLACE]}, record_of({"old": tracked}, day(31)), ["new"])
    assert kept == {} and dropped == {"old": [PLACE]}
    # An expected source whose entries all go keeps its (empty) list.
    tracked = {"builtAt": day(40), "missing": {PLACE: day(1)}}
    kept, dropped = known.prune({"new": [PLACE]}, record_of({"new": tracked}), ["new"])
    assert kept == {"new": []} and dropped == {"new": [PLACE]}


def test_what_the_record_doesnt_have_stays():
    entries = {"a": [PLACE, YEAR_JOIN], "b": [PLACE]}
    record = record_of({"a": {"builtAt": day(60), "missing": {PLACE: day(1)}}})
    kept, dropped = known.prune(entries, record, ["a", "b"])
    assert kept == {"a": [YEAR_JOIN], "b": [PLACE]} and dropped == {"a": [PLACE]}
    # A source that never built yet (no builtAt) keeps everything, removed or not.
    record = record_of({"a": {"builtAt": None, "missing": {PLACE: day(1), YEAR_JOIN: None}}})
    assert known.prune(entries, record, ["a", "b"]) == (entries, {})
    assert known.prune({"a": [YEAR_JOIN]}, record, ["b"]) == ({"a": [YEAR_JOIN]}, {})


def test_an_entry_written_in_an_older_form_is_matched_normalised():
    assert status.normalise(RAW_YEAR_JOIN) == YEAR_JOIN
    record = record_of({"a": {"builtAt": day(60), "missing": {YEAR_JOIN: day(1)}}})
    expected = ({"a": []}, {"a": [RAW_YEAR_JOIN]})
    assert known.prune({"a": [RAW_YEAR_JOIN]}, record, ["a"]) == expected


def site_with(tmp_path, generated, texts):
    site = tmp_path / "site"
    site.mkdir(exist_ok=True)
    providers = [
        {"id": "nemencine", "generatedAt": generated, "warnings": len(texts), "warningTexts": texts}
    ]
    (site / "schedule.json").write_text(
        json.dumps(
            {"generatedAt": generated, "providers": providers, "areas": [], "locations": []}
        ),
        encoding="utf-8",
    )
    return site


def test_track_and_prune_from_the_command_line(tmp_path, capsys):
    known_file = tmp_path / "known-warnings.json"
    known_file.write_text(json.dumps({"nemencine": [PLACE, YEAR_JOIN]}), encoding="utf-8")
    expected = tmp_path / "expected.json"
    expected.write_text(json.dumps(["nemencine"]), encoding="utf-8")
    now = datetime.now(UTC)
    old = (now - timedelta(days=40)).isoformat(timespec="seconds")
    # Yesterday's record: the note missing for 40 days.
    seen = tmp_path / "published.json"
    tracked = {"builtAt": old, "missing": {PLACE: None, YEAR_JOIN: old}}
    seen.write_text(json.dumps(record_of({"nemencine": tracked}, old)), encoding="utf-8")
    site = site_with(tmp_path, now.isoformat(timespec="seconds"), [PLACE])
    args = ["--known", str(known_file), "--expected", str(expected), "--seen", str(seen)]
    assert known.main(["--track", "--site", str(site), *args]) == 0
    record = json.loads((site / known.FILE).read_text(encoding="utf-8"))
    assert record["sources"]["nemencine"] == {
        "builtAt": now.isoformat(timespec="seconds"),
        "missing": {PLACE: None, YEAR_JOIN: old},
    }
    out = capsys.readouterr().out
    assert "1 entries their sources' builds don't give" in out and "::warning::" not in out
    # The monthly prune, from that record.
    args[-1] = str(site / known.FILE)
    assert known.main(["--prune", *args]) == 0
    assert json.loads(known_file.read_text(encoding="utf-8")) == {"nemencine": [PLACE]}
    out = capsys.readouterr().out
    assert f"nemencine: 1 dropped\n  - {YEAR_JOIN}\n" in out and "1 entries dropped" in out
    # Nothing more to drop: the file stays as it is.
    before = known_file.read_bytes()
    assert known.main(["--prune", *args]) == 0
    assert known_file.read_bytes() == before


@pytest.mark.parametrize(
    ("published", "why"),
    [
        (None, "none.json isn't published"),
        ("<html>", "JSONDecodeError"),
        # A record of another shape (a later format, say) can't be carried forward.
        (json.dumps({"sources": {"nemencine": {"builtAt": 5, "missing": {}}}}), "TypeError"),
    ],
)
def test_track_starts_anew_with_an_annotation(tmp_path, capsys, published, why):
    known_file = tmp_path / "known-warnings.json"
    known_file.write_text(json.dumps({"nemencine": [PLACE]}), encoding="utf-8")
    site = site_with(tmp_path, day(1), [])
    seen = tmp_path / "none.json"
    if published is not None:
        seen.write_text(published, encoding="utf-8")
    args = ["--track", "--site", str(site), "--known", str(known_file), "--seen", str(seen)]
    assert known.main(args) == 0
    out = capsys.readouterr().out
    assert "::warning::known-warnings-seen.json couldn't be carried forward (" in out
    assert why in out and out.count("::warning::") == 1
    record = json.loads((site / known.FILE).read_text(encoding="utf-8"))
    assert record["sources"]["nemencine"]["missing"] == {PLACE: record["checkedAt"]}


def test_a_record_not_published_is_none(monkeypatch):
    def answer(code):
        def get(url, timeout):
            raise urllib.error.HTTPError(url, code, "", None, None)  # type: ignore[arg-type]

        return get

    monkeypatch.setattr(known.http, "get", answer(404))
    assert known.load(known.SEEN_URL) is None
    monkeypatch.setattr(known.http, "get", answer(503))
    with pytest.raises(urllib.error.HTTPError):
        known.load(known.SEEN_URL)


@pytest.mark.parametrize("age", [None, timedelta(days=4)])
def test_prune_drops_nothing_without_a_recent_record(tmp_path, age, capsys):
    known_file = tmp_path / "known-warnings.json"
    known_file.write_text(json.dumps({"nemencine": [PLACE]}), encoding="utf-8")
    before = known_file.read_bytes()
    seen = tmp_path / "seen.json"
    if age is not None:
        checked = (datetime.now(UTC) - age).isoformat(timespec="seconds")
        tracked = {"builtAt": checked, "missing": {PLACE: day(-90)}}
        seen.write_text(json.dumps(record_of({"nemencine": tracked}, checked)), encoding="utf-8")
    assert known.main(["--prune", "--known", str(known_file), "--seen", str(seen)]) == 1
    assert known_file.read_bytes() == before
    assert "nothing dropped" in capsys.readouterr().err


def test_the_daily_job_records_after_the_status_step():
    text = DAILY.read_text(encoding="utf-8")
    steps = re.split(r"\n(?=      - (?:name|id|uses|run):)", text)
    names = [
        re.match(r"      - name: (.*)", s)[1] if s.startswith("      - name:") else s for s in steps
    ]
    status_step = next(i for i, n in enumerate(names) if n == "Publish the state of the data")
    record_step = steps[status_step + 1]
    assert "run: uv run python -m schedule_pipeline.known --track --site ../site" in record_step
    # A failure there must not hold back the deploy: it only delays the drops.
    assert "continue-on-error: true\n" in record_step
