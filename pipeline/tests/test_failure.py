"""Why a build failed, in the run's annotation and job summary (schedule_pipeline.failure)."""

import json
import urllib.error
from pathlib import Path

import pytest

from schedule_pipeline import build, failure, ignalina

SITE = "https://aurimasnav.github.io/atlieku-surinkimo-grafikas"


def outputs(path: Path) -> dict[str, str]:
    """$GITHUB_OUTPUT as the runner reads it: name=value lines."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    return dict(line.split("=", 1) for line in lines)


@pytest.fixture
def github(tmp_path, monkeypatch):
    """A step's $GITHUB_OUTPUT and $GITHUB_STEP_SUMMARY."""
    files = {"output": tmp_path / "output", "summary": tmp_path / "summary"}
    monkeypatch.setenv("GITHUB_OUTPUT", str(files["output"]))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(files["summary"]))
    monkeypatch.delenv("ERROR", raising=False)
    return files


def test_the_line_is_the_errors_last_line_on_one_line():
    assert failure.text(ValueError("row 12: unrecognised day list: 6.2")) == (
        "ValueError: row 12: unrecognised day list: 6.2"
    )
    assert failure.text(KeyError("household")) == "KeyError: 'household'"
    assert failure.text(AssertionError()) == "AssertionError"
    assert failure.text(ValueError("two\nlines\r\n  and  spaces")) == (
        "ValueError: two lines and spaces"
    )
    assert failure.text(ValueError("no Power BI report"), "Ekonovus") == (
        "Ekonovus: ValueError: no Power BI report"
    )
    long = failure.text(ValueError("x" * 2000))
    assert len(long) == failure.MAX_LENGTH and long.endswith("…")


def test_a_failed_build_reports_its_traceback_line_and_output(github, capsys):
    def parse():
        raise ValueError("a heading of no section: '2027 m. maisto atliekų surinkimo grafikas'")

    try:
        parse()
    except ValueError as error:
        assert failure.report(error) == 1
    line = "ValueError: a heading of no section: '2027 m. maisto atliekų surinkimo grafikas'"
    out, err = capsys.readouterr()
    # The traceback in a collapsed group, with the function that raised.
    group = out[out.index("::group::") : out.index("::endgroup::")]
    assert group.startswith(f"::group::Traceback: {line}\n")
    assert "Traceback (most recent call last)" in group and "in parse" in group
    assert f"Validation failed: {line}\n" in err
    assert outputs(github["output"]) == {"error": line}


def test_a_provider_text_in_the_traceback_cant_act_as_a_command(capsys):
    # Workflow commands are off between ::stop-commands::<token> and ::<token>::, inside the group.
    failure.traceback_group(ValueError("row 3:\n::warning::not ours"), "Traceback")
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "::group::Traceback" and lines[-1] == "::endgroup::"
    stop, resume = lines[1], lines[-2]
    token = stop.removeprefix("::stop-commands::")
    assert len(token) == 32 and resume == f"::{token}::"
    assert "::warning::not ours" in lines[2:-2]
    failure.traceback_group(ValueError("x"))
    assert capsys.readouterr().out.splitlines()[1] != stop  # a new token each time


def test_annotations_and_summaries_keep_the_whole_error(capsys):
    failure.annotate("The Telšių r. build failed; kept. ValueError: 100% of\nthe rows")
    assert capsys.readouterr().out == (
        "::warning::The Telšių r. build failed; kept. ValueError: 100%25 of%0Athe rows\n"
    )
    assert failure.markdown("URLError: <urlopen error timed out>") == (
        "URLError: &lt;urlopen error timed out&gt;"
    )


def test_a_part_that_fails_shows_its_traceback_and_error(capsys):
    # build_parts with yesterday's data: the part's traceback in a group, the summary readable.
    def download(today, keep_days):
        raise urllib.error.URLError(TimeoutError("timed out"))

    source = build.Source(build.nemezio.PROVIDER, download, build.nemezio.parse_file, {})
    (result,) = build.build_parts((source,), None, None, 31, lambda: {"providers": []})
    assert result.part is None and result.error == "URLError: <urlopen error timed out>"
    out = capsys.readouterr().out
    assert f"::group::Traceback: the {build.nemezio.PROVIDER.name} build\n::stop-commands::" in out
    summary = "\n".join(build._part_summary(result))
    assert "(left out):** URLError: &lt;urlopen error timed out&gt;" in summary


def test_an_error_the_build_doesnt_catch_is_reported_too(github, capsys):
    def main():
        return {}["household"]

    assert failure.run(main) == 1
    assert outputs(github["output"]) == {"error": "KeyError: 'household'"}
    assert "Validation failed: KeyError: 'household'" in capsys.readouterr().err
    assert failure.run(lambda: 0) == 0


def failing_page(url, timeout=0):
    return b"<html></html>"


def test_a_failing_provider_build_passes_its_error_on(github, monkeypatch, tmp_path, capsys):
    # Ignalinos r. with a page that links no files: the build fails, and its step's output is
    # the error the step after it shows.
    monkeypatch.setattr(ignalina.http, "get", failing_page)
    monkeypatch.setattr(build, "live_or_snapshot", lambda name, live, snap: (snap()[0], None))
    assert failure.run(lambda: ignalina.main(["--out", str(tmp_path / "out")])) == 1
    (error,) = outputs(github["output"]).values()
    assert error.startswith("ValidationError: ")
    assert f"Validation failed: {error}" in capsys.readouterr().err

    # Then a part the build reads raises an error it doesn't expect.
    def broken(*args, **kwargs):
        raise KeyError("rows")

    github["output"].unlink()
    monkeypatch.setattr(ignalina.raseiniai, "run", broken)
    assert failure.run(lambda: ignalina.main(["--out", str(tmp_path / "out")])) == 1
    assert outputs(github["output"]) == {"error": "KeyError: 'rows'"}


def test_every_provider_build_reports_an_error_it_doesnt_catch():
    # Each module's entry point goes through failure.run, the package's (Vilniaus r.) too.
    package = Path(failure.__file__).parent
    for path in package.glob("*.py"):
        source = path.read_text(encoding="utf-8")
        if 'add_argument("--out"' in source and path.stem not in {"pratc_word", "site"}:
            assert source.endswith(
                'if __name__ == "__main__":\n    raise SystemExit(failure.run(main))\n'
            ), path.name
            assert 'print(f"Validation failed' not in source, path.name
    assert "sys.exit(failure.run(main))" in (package / "__main__.py").read_text(encoding="utf-8")


class Site:
    """The published site: a path's answer, bytes or an HTTP status (or an exception)."""

    def __init__(self, folder: str, files: dict):
        self.base = f"{SITE}/{folder}"
        self.files = files
        self.asked: list[str] = []
        self.timeouts: set[float] = set()

    def get(self, url: str, timeout: float = 0) -> bytes:
        assert url.startswith(f"{self.base}/")
        name = url.removeprefix(f"{self.base}/")
        self.asked.append(name)
        self.timeouts.add(timeout)
        answer = self.files.get(name, 404)
        if isinstance(answer, int):
            raise urllib.error.HTTPError(url, answer, "status", None, None)
        if isinstance(answer, Exception):
            raise answer
        return answer


SCHEDULE = json.dumps({"generatedAt": "2026-12-15T06:12:00+00:00", "locations": []}).encode()
KAUNO = json.dumps(
    {"generatedAt": "2026-12-15T05:00:00+00:00", "elderships": [{"id": "a"}, {"id": "b"}]}
).encode()


def keep(monkeypatch, tmp_path, folder, files, error="ValueError: row 12: 6.2"):
    site = Site(folder, files)
    monkeypatch.setattr(failure.http, "get", site.get)
    if error is not None:
        monkeypatch.setenv("ERROR", error)
    out = tmp_path / "site" / folder
    out.mkdir(parents=True)
    (out / "half-written.json").write_text("{", encoding="utf-8")  # today's failed build
    code = failure.main(["--label", "Kupiškio r.", "--keep", str(out)])
    return code, out, site


def annotation(capsys) -> str:
    (line,) = [x for x in capsys.readouterr().out.splitlines() if x.startswith("::")]
    return line


def test_keeps_yesterdays_folder_with_the_error(github, monkeypatch, tmp_path, capsys):
    files = {"schedule.json": SCHEDULE, "addresses.json": b'{"points":[]}'}
    code, out, site = keep(monkeypatch, tmp_path, "kupiskio-r", files)
    assert code == 0
    # Pages answers in seconds: a slow answer doesn't wait the job's limit away.
    assert site.timeouts == {failure.KEEP_TIMEOUT} == {30}
    assert sorted(p.name for p in out.iterdir()) == ["addresses.json", "schedule.json"]
    assert (out / "schedule.json").read_bytes() == SCHEDULE
    assert annotation(capsys) == (
        "::warning::The Kupiškio r. build failed; the data published on 2026-12-15 is kept."
        " ValueError: row 12: 6.2"
    )
    assert github["summary"].read_text(encoding="utf-8") == (
        "### Kupiškio r.\n\n**Today's build failed (the data published on 2026-12-15 is kept):**"
        " ValueError: row 12: 6.2\n\n"
    )


def test_keeps_kauno_r_with_an_address_file_per_eldership(github, monkeypatch, tmp_path, capsys):
    files = {
        "schedule.json": KAUNO,
        "addresses/a.json": b"{}",
        "addresses/b.json": b"{}",
        "points.json": b"[]",
    }
    code, out, site = keep(monkeypatch, tmp_path, "kauno-r", files)
    assert code == 0
    assert sorted(str(p.relative_to(out)) for p in out.rglob("*.json")) == [
        "addresses/a.json",
        "addresses/b.json",
        "points.json",
        "schedule.json",
    ]
    assert "addresses.json" not in site.asked
    # points.json not published (404): the folder is kept without it.
    del files["points.json"]
    code, out, _ = keep(monkeypatch, tmp_path / "again", "kauno-r", files)
    assert code == 0 and not (out / "points.json").exists()
    # An eldership's file missing, or points.json failing otherwise: not kept.
    for name, answer in (("addresses/b.json", 404), ("points.json", 503)):
        broken = {**files, name: answer}
        code, _, _ = keep(monkeypatch, tmp_path / name.replace("/", "-"), "kauno-r", broken)
        assert code == 1
    assert "(points.json: HTTP 503)" in capsys.readouterr().out


def test_nothing_published_leaves_the_folder_out(github, monkeypatch, tmp_path, capsys):
    code, out, site = keep(monkeypatch, tmp_path, "kupiskio-r", {})
    assert code == 0 and not out.exists()
    assert site.asked == ["schedule.json"]
    assert annotation(capsys) == (
        "::warning::The Kupiškio r. build failed and there is no published data to keep, so it"
        " is left out. ValueError: row 12: 6.2"
    )


@pytest.mark.parametrize(
    ("files", "why"),
    [
        ({"schedule.json": 500}, "schedule.json: HTTP 500"),
        ({"schedule.json": 403}, "schedule.json: HTTP 403"),
        (
            {"schedule.json": urllib.error.URLError("timed out")},
            "schedule.json: URLError: <urlopen error timed out>",
        ),
        ({"schedule.json": SCHEDULE}, "addresses.json: HTTP 404"),
        ({"schedule.json": SCHEDULE, "addresses.json": 502}, "addresses.json: HTTP 502"),
        ({"schedule.json": b"<html>", "addresses.json": b"{}"}, "schedule.json: JSONDecodeError"),
        ({"schedule.json": b"[]", "addresses.json": b"{}"}, "schedule.json: TypeError"),
    ],
)
def test_a_folder_that_cant_be_downloaded_fails_the_job(
    github, monkeypatch, tmp_path, capsys, files, why
):
    # Publishing without the folder would take it off the site: the step fails, and with it the
    # job, so the site keeps everything it has.
    code, _, _ = keep(monkeypatch, tmp_path, "kupiskio-r", files)
    assert code == 1
    line = annotation(capsys)
    assert line.startswith(
        "::error::The Kupiškio r. build failed and the published data couldn't be downloaded"
        f" ({why}"
    )
    assert line.endswith(". ValueError: row 12: 6.2")


def test_the_summary_shows_an_error_with_angle_brackets(github, monkeypatch, tmp_path, capsys):
    # Markdown would read `<urlopen error timed out>` as an HTML tag and leave it out.
    files = {"schedule.json": SCHEDULE, "addresses.json": b"{}"}
    keep(monkeypatch, tmp_path, "mazeikiu-r", files, error="URLError: <urlopen error timed out>")
    assert annotation(capsys).endswith("is kept. URLError: <urlopen error timed out>")
    assert (
        github["summary"]
        .read_text(encoding="utf-8")
        .endswith(":** URLError: &lt;urlopen error timed out&gt;\n\n")
    )


def test_without_an_error_line_it_says_where_to_look(github, monkeypatch, tmp_path, capsys):
    files = {"schedule.json": SCHEDULE, "addresses.json": b"{}"}
    code, _, _ = keep(monkeypatch, tmp_path, "kupiskio-r", files, error=None)
    assert code == 0
    assert annotation(capsys).endswith(f"is kept. {failure.UNKNOWN}")


def test_reports_only_without_keep(github, monkeypatch, capsys):
    # The live check, and the daily job's Vilniaus r. build: the error, nothing downloaded.
    monkeypatch.setattr(failure.http, "get", lambda *a, **k: pytest.fail("downloaded"))
    monkeypatch.setenv("ERROR", "ValueError: 100% of\nthe rows")
    assert failure.main(["--label", "Skuodo r."]) == 0
    assert (
        annotation(capsys) == "::error::The Skuodo r. build failed. ValueError: 100%25 of the rows"
    )
    assert github["summary"].read_text(encoding="utf-8") == (
        "### Skuodo r.\n\n**Build failed:** ValueError: 100% of the rows\n\n"
    )
