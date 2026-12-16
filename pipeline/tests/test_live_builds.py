"""The builds of the live check on pull requests (schedule_pipeline.live_builds): every provider,
once, as the daily job builds it."""

import dataclasses
import importlib
import json
import re
from pathlib import Path
from types import ModuleType

from schedule_pipeline import build as schedule_build
from schedule_pipeline import ecoservice, ekonovus, live_builds, status, svara
from schedule_pipeline.live_builds import BUILDS
from schedule_pipeline.model import Provider

PACKAGE = Path(live_builds.__file__).parent
ROOT = Path(__file__).resolve().parents[2]
DAILY = ROOT / ".github" / "workflows" / "schedule-data.yml"
LIVE = ROOT / ".github" / "workflows" / "schedule-data-live.yml"
EXPECTED = ROOT / "pipeline" / "expected-sources.json"
MONITORING = ROOT / "docs" / "monitoring.md"


def module_name(build):
    # The root build runs the package, whose __main__ is build.main.
    return "build" if build.module == "schedule_pipeline" else build.module.split(".")[-1]


def test_every_folder_and_job_name_is_built_once():
    for values in ([b.out for b in BUILDS], [b.name for b in BUILDS]):
        assert len(values) == len(set(values))


def test_every_provider_module_is_built():
    # The modules that write a provider's files to --out, except two tools: pratc_word
    # re-transcribes a Word document, site renders a page.
    modules = {
        path.stem
        for path in PACKAGE.glob("*.py")
        if 'add_argument("--out"' in path.read_text(encoding="utf-8")
    } - {"pratc_word", "site"}
    assert {module_name(b) for b in BUILDS} == modules


def test_every_ecoservice_region_is_built():
    regions = {b.args[b.args.index("--region") + 1] for b in BUILDS if "--region" in b.args}
    assert regions == set(ecoservice.REGIONS)


def test_the_daily_job_builds_the_same():
    # schedule-data.yml: the same modules, arguments and folders, without --strict (there, a
    # build that fails keeps the published data).
    daily = re.findall(
        r"uv run python -m (schedule_pipeline\S*) (.*?)--out \.\./site/([\w.-]+)$",
        DAILY.read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    live = [(b.module, [a for a in b.args if a != live_builds.STRICT], b.out) for b in BUILDS]
    assert sorted((m, a.split(), o) for m, a, o in daily) == sorted(live)


def daily_steps():
    """The steps of the daily job, each as its text from its `- name:` line on."""
    text = DAILY.read_text(encoding="utf-8")
    return re.split(r"\n(?=      - (?:name|id|uses|run):)", text)


def test_every_build_that_may_fail_keeps_yesterdays_folder():
    # A build that fails (continue-on-error) is followed by the step that puts the folder
    # published yesterday in its place and shows the build's error (schedule_pipeline.failure
    # --keep, test_failure.py): only a 404 (nothing was published) leaves the folder out; any
    # other error fails that step and the job, so the site keeps everything it has and a part
    # published yesterday never silently vanishes.
    steps = daily_steps()
    builds = [
        (re.search(r"id: (\w+)", s)[1], re.search(r"--out \.\./site/([\w.-]+)", s)[1])
        for s in steps
        if "continue-on-error: true" in s and "--out ../site/" in s
    ]
    assert len(builds) == len(BUILDS) - 1  # all but the root build, which keeps parts itself
    for step_id, folder in builds:
        (keep,) = [s for s in steps if f"if: steps.{step_id}.outcome == 'failure'" in s]
        assert f"          ERROR: ${{{{ steps.{step_id}.outputs.error }}}}\n" in keep
        assert re.search(
            r'run: uv run python -m schedule_pipeline\.failure --label "[^"$]+"'
            rf" --keep \.\./site/{re.escape(folder)}$",
            keep,
            re.MULTILINE,
        ), step_id
        assert "continue-on-error" not in keep


def test_a_failed_build_shows_its_error():
    # The root build, whose failure fails the daily job, and each build of the live check: the
    # step after it puts the build's error (its output `error`) in the annotation.
    steps = daily_steps()
    (root,) = [s for s in steps if "python -m schedule_pipeline --out" in s]
    assert "        id: vilnius\n" in root
    (shown,) = [s for s in steps if "steps.vilnius.outcome == 'failure'" in s]
    assert "if: failure() && steps.vilnius.outcome == 'failure'\n" in shown
    assert "ERROR: ${{ steps.vilnius.outputs.error }}\n" in shown
    assert 'python -m schedule_pipeline.failure --label "Vilniaus r."\n' in shown
    live = LIVE.read_text(encoding="utf-8")
    build_step = live[live.index("      - name: ${{ matrix.title }}\n") :]
    assert build_step.split("\n")[1] == "        id: build"
    shown = build_step[build_step.index("      - name: Show why the build failed\n") :]
    assert "if: failure() && steps.build.outcome == 'failure'\n" in shown
    assert "ERROR: ${{ steps.build.outputs.error }}\n" in shown
    assert 'run: uv run python -m schedule_pipeline.failure --label "$NAME"\n' in shown


def test_prints_the_matrix_on_one_line(capsys):
    assert live_builds.main(["--matrix"]) == 0
    out = capsys.readouterr().out
    assert out.count("\n") == 1 and out.isascii()
    jobs = json.loads(out)["include"]
    assert len(jobs) == len(BUILDS)
    assert len({job["artifact"] for job in jobs}) == len(BUILDS)
    assert jobs[0] == {
        "name": "Vilniaus r.",
        "title": "Build schedule.json from the live websites",
        "module": "schedule_pipeline",
        "args": "--strict",
        "out": "schedule.json",
        "artifact": "live-root",
    }
    assert {
        "name": "Šilutės r.",
        "title": "Build the Šilutės r. schedule from the PDF on silute.lt (or its copy)",
        "module": "schedule_pipeline.ecoservice",
        "args": "--region silutes-r --strict",
        "out": "silutes-r",
        "artifact": "live-silutes-r",
    } in jobs


def module_sources(build):
    """The sources a build's module defines: its providers' ids (status.py names a source by its
    provider), Kauno švara's municipalities and Ekonovus' part of Kauno r., each Ecoservice
    folder's municipalities."""
    module = importlib.import_module(build.module)
    if build.module == "schedule_pipeline":
        return {source.provider.id for source in schedule_build.SOURCES}
    if module is svara:
        return {municipality.id for municipality in svara.MUNICIPALITIES} | {ekonovus.SOURCE}
    if module is ecoservice:
        region = ecoservice.REGIONS[build.args[build.args.index("--region") + 1]]
        return {municipality.provider.id for municipality in region.municipalities}
    found: set[str] = set()
    seen: set[int] = set()

    def walk(value, depth=0):
        if id(value) in seen or depth > 4:
            return
        seen.add(id(value))
        if isinstance(value, Provider):
            found.add(value.id)
        elif isinstance(value, (list, tuple, set, frozenset)):
            for item in value:
                walk(item, depth + 1)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item, depth + 1)
        elif dataclasses.is_dataclass(value) and not isinstance(value, type):
            for f in dataclasses.fields(value):
                walk(getattr(value, f.name), depth + 1)

    for name, value in vars(module).items():
        if not name.startswith("_") and not isinstance(value, ModuleType):
            walk(value)
    return found


def test_every_build_names_the_sources_its_module_defines():
    for build in BUILDS:
        assert set(build.sources) == module_sources(build), build.name
        assert len(build.sources) == len(set(build.sources)), build.name


def test_the_expected_sources_are_those_the_builds_publish():
    # pipeline/expected-sources.json: a PR that adds or removes a provider changes both.
    built = [source for build in BUILDS for source in build.sources]
    assert len(built) == len(set(built))
    assert json.loads(EXPECTED.read_text(encoding="utf-8")) == sorted(built)


def test_the_monitoring_doc_lists_the_expected_sources():
    # The table of sources in docs/monitoring.md, one row a source.
    doc = MONITORING.read_text(encoding="utf-8")
    table = doc[doc.index("| `source` | Company | Published in |") :].split("\n\n")[0]
    rows = re.findall(r"^\| `([\w-]+)` \| ", table, flags=re.M)[1:]
    assert sorted(rows) == json.loads(EXPECTED.read_text(encoding="utf-8"))


def test_the_other_lists_of_sources_are_the_expected_sources():
    # The other copies of the ids, kept by hand: the generated and places rows of the metrics
    # table and the Grafana section of docs/monitoring.md, and the places HELP text of
    # metrics.txt (Kauno r.'s two count addresses, so they are named apart).
    expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
    doc = MONITORING.read_text(encoding="utf-8")
    for metric in ("siuksliaveze_data_generated_timestamp_seconds", "siuksliaveze_data_places"):
        row = next(line for line in doc.splitlines() if line.startswith(f"| `{metric}"))
        assert sorted(re.findall(r"`([\w-]+)`", row.split("|")[2])) == expected, metric
    grafana = doc[doc.index("## Grafana without Prometheus") :]
    assert sorted(re.findall(r"sources\.([\w-]+)\.generatedAt", grafana)) == expected
    text = status.metrics({"checkedAt": "2026-11-28T00:00:00+00:00", "sources": {}})
    line = next(x for x in text.splitlines() if x.startswith("# HELP siuksliaveze_data_places"))
    settlements, addresses = line.split("(", 1)[1].split(") or addresses (")
    named = re.findall(r"[a-z][\w-]*", f"{settlements} {addresses.split(')')[0]}")
    assert sorted(named) == expected
