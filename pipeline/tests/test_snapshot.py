import json
import re
from datetime import date
from pathlib import Path

import pytest

from schedule_pipeline import build, snapshot
from schedule_pipeline.registry import Registry

PAGE = "https://www.example.lt/atlieku-grafikai"
FILES = [("https://www.example.lt/uploads/a.pdf", b"a"), ("https://www.example.lt/f/b.pdf", b"b")]


def test_snapshots_load():
    registry, taken = snapshot.load_registry()
    points, taken_points = snapshot.load_points()
    assert len(registry.settlements) > 1000
    assert len(points) > 50_000
    assert taken == taken_points
    durpiu = [p for p in points if p.settlement == 10937 and p.street == 1559497]
    assert durpiu and 54.7 < durpiu[0].lat < 54.9


def test_the_build_reads_the_snapshot():
    today = date.today().isoformat()
    data, note = build.from_snapshot("Address Register", lambda: ("snapshot", today))
    assert data == "snapshot"
    assert note == f"Address Register: the snapshot from {today} (0 days old)"


def test_old_snapshot_asks_for_refresh(monkeypatch):
    class Later(date):
        @classmethod
        def today(cls):
            return date(2026, 10, 22)

    monkeypatch.setattr(build, "date", Later)
    _, note = build.from_snapshot("Address points", lambda: ([], "2026-10-13"))
    assert "(9 days old)" in note and "refresh" not in note
    # From 10 days, the day ScheduleDataRegisterOld fires (the start of takenAt's day + 10 days).
    _, note = build.from_snapshot("Address points", lambda: ([], "2026-10-12"))
    assert "(10 days old)" in note and note.endswith(
        "refresh it by hand: cd pipeline && uv run python -m schedule_pipeline.snapshot --register"
    )


def test_no_build_asks_the_live_register():
    # The register's sites refuse GitHub's runners: the builds read the snapshots only, and
    # only the snapshot refresh (`--register`, run from Lithuania) downloads the register.
    # Every test also runs with the live calls failing the test (conftest.py).
    calls = re.compile(
        r"\b(?:address_register|address_points|registry|addresses)\.(?:fetch|fetch_all|_download|_get_all)\b"
    )
    source = Path(snapshot.__file__).parent
    asking = sorted(
        path.name
        for path in source.glob("*.py")
        if path.name != "snapshot.py" and calls.search(path.read_text(encoding="utf-8"))
    )
    assert asking == []


def test_the_oldest_register_snapshot_is_published(tmp_path):
    for name, taken in (
        ("registry-a.json", "2026-12-09"),
        ("address-points-a.json", "2026-12-09"),
        ("registry-b.json", "2026-12-01"),
        ("address-points-b.json", "2026-12-09"),
        ("food-zarasu-r-2026-01-01.json", "2026-01-01"),  # not a register snapshot
    ):
        (tmp_path / name).write_text(json.dumps({"takenAt": taken}), encoding="utf-8")
    assert snapshot.register_taken_at(tmp_path) == "2026-12-01"
    # As _write saves them (takenAt read from the start of the file).
    snapshot._write(tmp_path / "registry-c.json", {"takenAt": "2026-11-30", "settlements": []})
    assert snapshot.register_taken_at(tmp_path) == "2026-11-30"
    assert snapshot.register_taken_at(tmp_path / "none") is None
    # The committed snapshots.
    taken = snapshot.register_taken_at()
    assert taken and date.fromisoformat(taken) <= date.today()


def test_the_register_files_are_the_ones_the_refresh_writes(monkeypatch):
    # register_taken_at reads every file of REGISTER_FILES: one the refresh no longer writes
    # would hold the date back for good, and one it writes under another name would be missed.
    written = []
    monkeypatch.setattr(snapshot.address_register, "fetch", lambda *a: Registry([]))
    monkeypatch.setattr(snapshot.address_points, "fetch", lambda *a: [])
    monkeypatch.setattr(snapshot.address_points, "fetch_all", lambda *a: [])

    def save(
        registry,
        points,
        registry_file=snapshot.REGISTRY_FILE,
        addresses_file=snapshot.ADDRESSES_FILE,
    ):
        written.extend((registry_file, addresses_file))

    monkeypatch.setattr(snapshot, "save", save)
    snapshot.save_register()
    globbed = {p for pattern in snapshot.REGISTER_FILES for p in snapshot.DATA_DIR.glob(pattern)}
    assert len(written) == len(set(written)) and set(written) == globbed


def saved(folder):
    return {p.name: p.read_bytes() for p in folder.iterdir()}


def test_a_copy_whose_files_did_not_change_is_left_as_it_is(tmp_path):
    copy = tmp_path / "copy"
    assert snapshot.save_site_copy(copy, PAGE, b"<p>page</p>", FILES, date(2026, 11, 1))
    before = saved(copy)
    assert sorted(before) == ["a.pdf", "b.pdf", "copy.json", "page.html"]
    # New markup and the same files, in another order: nothing is written, not even takenAt,
    # so the daily refresh has nothing to commit.
    files = list(reversed(FILES))
    assert not snapshot.save_site_copy(copy, PAGE, b"<p>new</p>", files, date(2026, 11, 22))
    assert saved(copy) == before
    assert json.loads(before["copy.json"])["takenAt"] == "2026-11-01"


@pytest.mark.parametrize(
    ("page", "files"),
    [
        (PAGE, [FILES[0], ("https://www.example.lt/f/b.pdf", b"b, corrected")]),
        (PAGE, [*FILES, ("https://www.example.lt/f/c.pdf", b"c")]),
        (PAGE, FILES[:1]),
        ("https://www.example.lt/kitas-puslapis", FILES),
    ],
    ids=["a file changed", "a file added", "a file removed", "another page"],
)
def test_a_copy_whose_files_changed_is_replaced(tmp_path, page, files):
    copy = tmp_path / "copy"
    snapshot.save_site_copy(copy, PAGE, b"<p>page</p>", FILES, date(2026, 11, 1))
    assert snapshot.save_site_copy(copy, page, b"<p>new</p>", files, date(2026, 11, 22))
    names = [url.rsplit("/", 1)[1] for url, _ in files]
    index = {"takenAt": "2026-11-22", "page": page, "files": names}
    assert json.loads((copy / "copy.json").read_text(encoding="utf-8")) == index
    contents = {name: content for name, (_, content) in zip(names, files, strict=True)}
    assert saved(copy) == {
        **contents,
        "page.html": b"<p>new</p>",
        "copy.json": (copy / "copy.json").read_bytes(),
    }


def test_another_page_kept_as_a_file_is_compared_as_a_page(tmp_path):
    other = "https://www.example.lt/kitas-puslapis/2332"
    copy = tmp_path / "copy"
    files = [(other, b"<p>other page</p>"), *FILES]
    snapshot.save_site_copy(copy, PAGE, b"<p>page</p>", files, date(2026, 11, 1), [other])
    before = saved(copy)
    # Its new markup alone is no change...
    files = [(other, b"<p>other page, new markup</p>"), *FILES]
    assert not snapshot.save_site_copy(
        copy, PAGE, b"<p>page</p>", files, date(2026, 11, 2), [other]
    )
    assert saved(copy) == before
    # ...but it has to be there.
    (copy / "2332").unlink()
    assert snapshot.save_site_copy(copy, PAGE, b"<p>page</p>", files, date(2026, 11, 3), [other])
    assert (copy / "2332").read_bytes() == b"<p>other page, new markup</p>"


def test_the_pages_are_saved_without_google_api_keys(tmp_path):
    # Made up here, so this file has no key in it either.
    key = ("AIza" + "Sy" + "0123456789abcdefghijKLMNOPQRS_-xy").encode()
    assert snapshot.GOOGLE_API_KEY.fullmatch(key)
    other = "https://www.example.lt/kitas-puslapis/2332"
    pdf = b"%PDF " + key  # a schedule file is saved as it is
    files = [(other, b'<script>var key = "' + key + b'";</script>'), ("https://x.lt/a.pdf", pdf)]
    copy = tmp_path / "copy"
    page = b'<script>var lsvrGmapApiKey = " ' + key + b' ";</script><p>page</p>'
    assert snapshot.save_site_copy(copy, PAGE, page, files, date(2026, 11, 1), [other])
    assert (copy / "page.html").read_bytes() == (
        b'<script>var lsvrGmapApiKey = " AIza_REDACTED ";</script><p>page</p>'
    )
    assert (copy / "2332").read_bytes() == b'<script>var key = "AIza_REDACTED";</script>'
    assert (copy / "a.pdf").read_bytes() == pdf
    # The copy saved is the same copy the next day: no change to commit.
    assert not snapshot.save_site_copy(copy, PAGE, page, files, date(2026, 11, 2), [other])


def test_a_damaged_copy_is_replaced(tmp_path):
    copy = tmp_path / "copy"
    snapshot.save_site_copy(copy, PAGE, b"<p>page</p>", FILES, date(2026, 11, 1))
    (copy / "b.pdf").unlink()
    assert snapshot.save_site_copy(copy, PAGE, b"<p>page</p>", FILES, date(2026, 11, 22))
    assert (copy / "b.pdf").read_bytes() == b"b"
    (copy / "copy.json").write_text("{", encoding="utf-8")
    assert snapshot.save_site_copy(copy, PAGE, b"<p>page</p>", FILES, date(2026, 11, 23))


def test_the_options_choose_what_is_refreshed(monkeypatch):
    done = []
    monkeypatch.setattr(snapshot, "save_register", lambda: done.append("register"))
    monkeypatch.setattr(snapshot, "save_copies", lambda: done.append("copies") or 0)
    assert snapshot.main(["--register"]) == 0
    assert done == ["register"]
    assert snapshot.main(["--copies"]) == 0
    assert done == ["register", "copies"]
    assert snapshot.main([]) == 0
    assert done == ["register", "copies", "register", "copies"]


def test_a_copy_that_fails_doesnt_stop_the_others(monkeypatch, tmp_path, capsys):
    def refused(folder):
        raise OSError("HTTP Error 403: Forbidden")

    refreshed = []
    copies = [
        ("A r.", refused, tmp_path / "a"),
        ("B r.", lambda folder: refreshed.append(folder) or True, tmp_path / "b"),
        ("C r.", lambda folder: refreshed.append(folder) and False, tmp_path / "c"),
    ]
    monkeypatch.setattr(snapshot, "site_copies", lambda: copies)
    assert snapshot.main(["--copies"]) == 1
    assert refreshed == [tmp_path / "b", tmp_path / "c"]
    out, err = capsys.readouterr()
    assert "B r.: saved the page and its files" in out
    assert "C r.: no change to the files" in out
    assert "A r.: the copy in" in err and "HTTP Error 403" in err
    monkeypatch.setattr(snapshot, "site_copies", lambda: copies[1:])
    assert snapshot.main(["--copies"]) == 0


def test_every_site_copy_is_committed():
    """Each copy the refresh saves is in pipeline/data, where its module reads it."""
    copies = snapshot.site_copies()
    labels = ["Šilutės r.", "Kėdainių r.", "Ukmergės r.", "Širvintų r."]
    labels += ["Švenčionių r.", "Zarasų r.", "Skuodo r.", "Elektrėnų sav."]
    labels += ["Anykščių r.", "Ignalinos r."]
    assert [label for label, _, _ in copies] == labels
    for _, save, folder in copies:
        assert callable(save)
        assert json.loads((folder / snapshot.SITE_COPY_INDEX).read_text(encoding="utf-8"))["files"]
