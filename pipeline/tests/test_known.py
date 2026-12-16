"""Dropping acknowledged warnings no build gives any more (schedule_pipeline.known)."""

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from schedule_pipeline import known, status

ROOT = Path(__file__).resolve().parents[2]
DAILY = ROOT / ".github" / "workflows" / "schedule-data.yml"

YEAR_JOIN = (
    "glass: the # row 'Derceklių k. - Abrikosų g.' isn't in the # file; its dates are left out"
    " until #"
)
PLACE = "not a settlement or a street: glass: Kretingos r.: SB „Akmena“"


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


def test_records_when_each_entry_was_last_given():
    entries = {"klaipedos": {YEAR_JOIN, PLACE}}
    raw = (
        "glass: the 2026 row 'Derceklių k. - Abrikosų g.' isn't in the 2027 file; its dates are"
        " left out until 2027"
    )
    first = run(None, entries, {"klaipedos": day(1)}, {"klaipedos": [raw, PLACE]}, day(1, 6))
    assert first["checkedAt"] == day(1, 6)
    assert first["sources"]["klaipedos"] == {
        "builtAt": day(1),
        "seen": {PLACE: day(1), YEAR_JOIN: day(1)},
    }
    # Next day the note isn't given: it keeps the day it last was.
    second = run(first, entries, {"klaipedos": day(2)}, {"klaipedos": [PLACE]}, day(2, 6))
    assert second["sources"]["klaipedos"] == {
        "builtAt": day(2),
        "seen": {PLACE: day(2), YEAR_JOIN: day(1)},
    }


def test_an_entry_not_recorded_yet_counts_from_now():
    # Just acknowledged, or the published record couldn't be read: counted from this run.
    record = run(None, {"kretinga": {PLACE}}, {"kretinga": day(3)}, {"kretinga": []}, day(3, 6))
    assert record["sources"]["kretinga"]["seen"] == {PLACE: day(3, 6)}


def test_a_kept_part_sees_nothing_new():
    # The build failed and yesterday's part was kept: its warnings and generatedAt are those of
    # day 1, so neither the entries nor the source's builds move on.
    entries = {"siauliai": {YEAR_JOIN, PLACE}}
    first = run(None, entries, {"siauliai": day(1)}, {"siauliai": [YEAR_JOIN]}, day(1, 6))
    later = first
    for n in range(2, 40):
        later = run(later, entries, {"siauliai": day(1)}, {"siauliai": [YEAR_JOIN]}, day(n, 6))
    assert later["sources"]["siauliai"] == {
        "builtAt": day(1),
        "seen": {YEAR_JOIN: day(1), PLACE: day(1, 6)},
    }
    kept, dropped = known.prune({"siauliai": [PLACE, YEAR_JOIN]}, later, ["siauliai"])
    assert dropped == {} and kept == {"siauliai": [PLACE, YEAR_JOIN]}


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
    assert record["sources"]["zarasai"]["seen"] == {copy: day(5, 6)}
    assert record["sources"]["kauno"] == {"builtAt": None, "seen": {PLACE: day(5, 6)}}
    assert record["sources"]["elektrenai"] == {"builtAt": None, "seen": {PLACE: day(5, 6)}}


def test_a_source_missing_from_the_site_keeps_its_last_build():
    # Its build failed with nothing to keep: the record keeps what it knew.
    entries = {"skuodas": {PLACE}}
    first = run(None, entries, {"skuodas": day(1)}, {"skuodas": [PLACE]}, day(1, 6))
    second = run(first, entries, {}, {}, day(2, 6))
    assert second["sources"]["skuodas"] == {"builtAt": day(1), "seen": {PLACE: day(1)}}


def test_entries_and_sources_no_longer_listed_leave_the_record():
    first = run(None, {"a": {PLACE, YEAR_JOIN}, "b": {PLACE}}, {"a": day(1)}, {"a": []}, day(1))
    second = run(first, {"a": {PLACE}}, {"a": day(2)}, {"a": []}, day(2))
    assert second["sources"] == {"a": {"builtAt": day(2), "seen": {PLACE: day(1)}}}


def record_of(sources, checked=None):
    return {"checkedAt": checked or day(60), "days": 30, "sources": sources}


def test_drops_what_the_source_hasnt_given_in_30_days_of_its_builds():
    entries = {"klaipedos": [PLACE, YEAR_JOIN, "a third"]}
    record = record_of(
        {
            "klaipedos": {
                "builtAt": day(61),
                "seen": {PLACE: day(61), YEAR_JOIN: day(31), "a third": day(32)},
            }
        }
    )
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
    # Removed from expected-sources.json: no build will come, so its days are the calendar's.
    seen = {"builtAt": day(1), "seen": {PLACE: day(1)}}
    kept, dropped = known.prune({"old": [PLACE]}, record_of({"old": seen}, day(30)), ["new"])
    assert kept == {"old": [PLACE]} and dropped == {}
    kept, dropped = known.prune({"old": [PLACE]}, record_of({"old": seen}, day(31)), ["new"])
    assert kept == {} and dropped == {"old": [PLACE]}
    # An expected source whose entries all go keeps its (empty) list.
    kept, dropped = known.prune(
        {"new": [PLACE]}, record_of({"new": seen | {"builtAt": day(40)}}), ["new"]
    )
    assert kept == {"new": []} and dropped == {"new": [PLACE]}


def test_what_the_record_doesnt_have_stays():
    entries = {"a": [PLACE, YEAR_JOIN], "b": [PLACE]}
    record = record_of({"a": {"builtAt": day(60), "seen": {PLACE: day(1)}}})
    kept, dropped = known.prune(entries, record, ["a", "b"])
    assert kept == {"a": [YEAR_JOIN], "b": [PLACE]} and dropped == {"a": [PLACE]}
    # A source that never built yet (no builtAt) keeps everything.
    record = record_of({"a": {"builtAt": None, "seen": {PLACE: day(1)}}})
    assert known.prune(entries, record, ["a", "b"]) == (entries, {})


def test_an_entry_written_in_an_older_form_is_matched_normalised():
    old_form = (
        "glass: the 2026 row 'Derceklių k. - Abrikosų g.' isn't in the 2027 file; its dates are"
        " left out until 2027"
    )
    assert status.normalise(old_form) == YEAR_JOIN
    record = record_of({"a": {"builtAt": day(60), "seen": {YEAR_JOIN: day(1)}}})
    assert known.prune({"a": [old_form]}, record, ["a"]) == ({"a": []}, {"a": [old_form]})


def site_with(tmp_path, generated, texts):
    site = tmp_path / "site"
    site.mkdir()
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


def test_track_and_prune_from_the_command_line(tmp_path, monkeypatch, capsys):
    known_file = tmp_path / "known-warnings.json"
    known_file.write_text(json.dumps({"nemencine": [PLACE, YEAR_JOIN]}), encoding="utf-8")
    expected = tmp_path / "expected.json"
    expected.write_text(json.dumps(["nemencine"]), encoding="utf-8")
    now = datetime.now(UTC)
    old = (now - timedelta(days=40)).isoformat(timespec="seconds")
    # Yesterday's record: the note last given 40 days ago.
    seen = tmp_path / "published.json"
    seen.write_text(
        json.dumps(
            record_of({"nemencine": {"builtAt": old, "seen": {PLACE: old, YEAR_JOIN: old}}}, old)
        ),
        encoding="utf-8",
    )
    site = site_with(tmp_path, now.isoformat(timespec="seconds"), [PLACE])
    args = ["--known", str(known_file), "--expected", str(expected), "--seen", str(seen)]
    assert known.main(["--track", "--site", str(site), *args]) == 0
    record = json.loads((site / known.FILE).read_text(encoding="utf-8"))
    assert record["sources"]["nemencine"]["seen"] == {
        PLACE: now.isoformat(timespec="seconds"),
        YEAR_JOIN: old,
    }
    assert "1 entries their source's last build didn't give" in capsys.readouterr().out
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


def test_track_starts_anew_without_a_record(tmp_path, capsys):
    known_file = tmp_path / "known-warnings.json"
    known_file.write_text(json.dumps({"nemencine": [PLACE]}), encoding="utf-8")
    site = site_with(tmp_path, day(1), [])
    missing = str(tmp_path / "none.json")
    assert (
        known.main(["--track", "--site", str(site), "--known", str(known_file), "--seen", missing])
        == 0
    )
    record = json.loads((site / known.FILE).read_text(encoding="utf-8"))
    assert record["sources"]["nemencine"]["seen"][PLACE] == record["checkedAt"]
    # A record that can't be read: an annotation, and the same fresh start.
    broken = tmp_path / "broken.json"
    broken.write_text("<html>", encoding="utf-8")
    (site / known.FILE).unlink()
    assert (
        known.main(
            ["--track", "--site", str(site), "--known", str(known_file), "--seen", str(broken)]
        )
        == 0
    )
    assert (
        "::warning::known-warnings-seen.json couldn't be read (JSONDecodeError"
        in capsys.readouterr().out
    )
    assert (site / known.FILE).exists()


@pytest.mark.parametrize("age", [None, timedelta(days=4)])
def test_prune_drops_nothing_without_a_recent_record(tmp_path, age, capsys):
    known_file = tmp_path / "known-warnings.json"
    known_file.write_text(json.dumps({"nemencine": [PLACE]}), encoding="utf-8")
    before = known_file.read_bytes()
    seen = tmp_path / "seen.json"
    if age is not None:
        checked = (datetime.now(UTC) - age).isoformat(timespec="seconds")
        seen.write_text(
            json.dumps(
                record_of({"nemencine": {"builtAt": checked, "seen": {PLACE: day(-90)}}}, checked)
            ),
            encoding="utf-8",
        )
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
