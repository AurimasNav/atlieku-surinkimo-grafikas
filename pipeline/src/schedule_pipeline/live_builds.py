"""The builds of the live check on pull requests, a job each (schedule-data-live.yml).

Pull requests build the affected data from today's files on the providers' sites,
the way the daily job does (.github/workflows/schedule-data-live.yml). The builds run in parallel,
a job per entry of BUILDS that uploads its folder of the site; then one job puts the folders
together, compares schedule.json with the published data and indexes the regions. A new provider
is an entry here, next to its steps in schedule-data.yml (tests/test_live_builds.py checks that
the two build the same).

    python -m schedule_pipeline.live_builds --matrix

prints the jobs as the matrix of the workflow, JSON on one line:

    {"include": [{"name": "Vilniaus r.", "title": "Build schedule.json from the live websites",
      "module": "schedule_pipeline", "args": "--strict", "out": "schedule.json",
      "artifact": "live-root"}, ...]}

- `name`: the job in the checks of a pull request, "live (Vilniaus r.)".
- `title`: its build step.
- `module`, `args`: the build, python -m <module> <args> --out <site>/<out>.
- `out`: the build's folder in the site; for the site root (Vilniaus r.) schedule.json, which
  the build writes addresses.json next to.
- `artifact`: the name of the folder uploaded for the last job.

Each build also names the sources (`source` in metrics.txt, schedule_pipeline.status) it
publishes. Together they are pipeline/expected-sources.json, the sources the site should have
(tests/test_live_builds.py checks both against the providers each module defines), and the
live check names a selected build when one of its sources is missing (live_report.py).
"""

from __future__ import annotations

import argparse
import ast
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

# --strict: a build that fails (or, as the comments say, a part of it) fails the check, instead
# of keeping its part of the published data as the daily job does.
STRICT = "--strict"


@dataclass(frozen=True)
class Build:
    name: str
    title: str
    module: str
    folder: str  # "" for the site root
    # The sources it publishes, as status.json and metrics.txt name them.
    sources: tuple[str, ...]
    args: tuple[str, ...] = ()
    transcriptions: tuple[str, ...] = ()

    @property
    def out(self) -> str:
        return self.folder or "schedule.json"

    def entry(self) -> dict[str, str]:
        return {
            "name": self.name,
            "title": self.title,
            "module": self.module,
            "args": " ".join(self.args),
            "out": self.out,
            "artifact": f"live-{self.folder or 'root'}",
        }


BUILDS: tuple[Build, ...] = (
    Build(
        name="Vilniaus r.",
        title="Build schedule.json from the live websites",
        module="schedule_pipeline",
        folder="",
        sources=("nemencine", "nemezio"),
        args=(STRICT,),  # a company whose build fails fails the check
    ),
    Build(
        name="Kauno r.",
        title=(
            "Build the Kauno r. schedule from Kauno švara's open-data file and Ekonovus' Power BI"
            " report"
        ),
        module="schedule_pipeline.svara",
        folder="kauno-r",
        # Kauno švara's addresses, and Ekonovus' glass and packaging at them.
        sources=("kauno", "kauno-ekonovus"),
        args=(STRICT,),  # Ekonovus' part failing fails the check
    ),
    Build(
        name="Mažeikių r., Telšių r., Plungės r., Rietavo sav.",
        title=(
            "Build the Mažeikių r., Telšių r., Plungės r. and Rietavo sav. schedules from the files"
            " on tratc.lt"
        ),
        module="schedule_pipeline.tratc",
        folder="mazeikiu-r",
        sources=("mazeikiai", "telsiai", "plunge", "rietavas"),
        args=(STRICT,),  # a municipality whose build fails fails the check
    ),
    Build(
        name="Klaipėdos r.",
        title="Build the Klaipėdos r. schedule from the spreadsheet on gargzdusvara.eu",
        module="schedule_pipeline.gargzdu",
        folder="klaipedos-r",
        sources=("klaipedos",),
    ),
    Build(
        name="Jurbarko r., Tauragės r., Šilalės r., Pagėgių sav.",
        title=(
            "Build the Jurbarko r., Tauragės r., Šilalės r. and Pagėgių sav. schedules from the"
            " PDFs on uabtratc.lt"
        ),
        module="schedule_pipeline.taurage",
        folder="jurbarko-r",
        sources=("jurbarkas", "taurage", "silale", "pagegiai"),
        args=(STRICT,),  # a municipality whose build fails fails the check
    ),
    Build(
        name="Šiaulių RATC",
        title="Build the Šiaulių RATC schedules (six municipalities) from the PDFs on sratc.lt",
        module="schedule_pipeline.sratc",
        folder="sratc",
        sources=("siauliai", "radviliskis"),
        args=(STRICT,),  # a part (the five, or Radviliškio r.) whose build fails fails the check
    ),
    Build(
        name="Alytaus RATC",
        title="Build the Alytaus RATC schedule from the PDFs on aratc.lt",
        module="schedule_pipeline.aratc",
        folder="alytaus-ratc",
        sources=("alytus",),
    ),
    Build(
        name="Pasvalio r., Rokiškio r., Biržų r., Panevėžio r.",
        title=(
            "Build the Pasvalio r., Rokiškio r., Biržų r. and Panevėžio r. schedules from the"
            " spreadsheets and the Word document on pratc.lt"
        ),
        module="schedule_pipeline.pratc",
        folder="panevezio-ratc",
        transcriptions=("schedule-panevezio-r-mixed.json",),
        sources=("pasvalys", "rokiskis", "birzai", "panevezio-r"),
        # A municipality whose build fails fails the check, and so does Panevėžio r.'s mixed
        # waste document if it can't be read (a route with notes that
        # pipeline/data/schedule-panevezio-r-mixed.json doesn't have: re-transcribe it).
        args=(STRICT,),
    ),
    Build(
        name="Marijampolės AATC",
        title=(
            "Build the Marijampolės AATC schedules (five municipalities) from the PDFs on maatc.lt"
        ),
        module="schedule_pipeline.maatc",
        folder="maatc",
        sources=("marijampole", "vilkaviskis", "kalvarija", "kazluruda", "sakiai"),
        args=(STRICT,),  # a municipality whose build fails fails the check
    ),
    Build(
        name="Raseinių r.",
        title="Build the Raseinių r. schedule from the PDFs on rkp.lt",
        module="schedule_pipeline.raseiniai",
        folder="raseiniu-r",
        sources=("raseiniai",),
        args=(STRICT,),  # a file that can't be read fails the check
    ),
    Build(
        name="Jonavos r.",
        title="Build the Jonavos r. schedule from the PDFs on jonavospaslaugos.lt",
        module="schedule_pipeline.jonava",
        folder="jonavos-r",
        sources=("jonava",),
        args=(STRICT,),  # a file that can't be read fails the check
    ),
    Build(
        name="Kretingos r.",
        title="Build the Kretingos r. schedule from the PDFs on kretkom.lt",
        module="schedule_pipeline.kretinga",
        folder="kretingos-r",
        sources=("kretinga",),
    ),
    # silute.lt refuses the runners: the copy in pipeline/data is read instead, with a warning.
    Build(
        name="Šilutės r.",
        title="Build the Šilutės r. schedule from the PDF on silute.lt (or its copy)",
        module="schedule_pipeline.ecoservice",
        folder="silutes-r",
        sources=("silute",),
        args=("--region", "silutes-r", STRICT),  # a build that fails fails the check
    ),
    Build(
        name="Trakų r., Šalčininkų r.",
        title="Build the Trakų r. and Šalčininkų r. schedules from the PDFs on ecoservice.lt",
        module="schedule_pipeline.ecoservice",
        folder="ecoservice",
        sources=("trakai", "salcininkai"),
        args=("--region", "ecoservice", STRICT),  # a municipality whose build fails fails it
    ),
    # kedainiai.lt refuses the runners: the copy in pipeline/data is read instead, with a warning.
    Build(
        name="Kėdainių r.",
        title=(
            "Build the Kėdainių r. schedule from the elderships' files on kedainiai.lt (or their"
            " copy)"
        ),
        module="schedule_pipeline.kedainiai",
        folder="kedainiu-r",
        sources=("kedainiai",),
        args=(STRICT,),  # a file that can't be read fails the check
    ),
    Build(
        name="Molėtų r.",
        title="Build the Molėtų r. schedule from the PDFs on moletusvara.lt",
        module="schedule_pipeline.moletai",
        folder="moletu-r",
        sources=("moletai",),
        args=(STRICT,),  # a file that can't be read fails the check
    ),
    Build(
        name="Skuodo r.",
        title="Build the Skuodo r. schedule from the spreadsheets on skuodas.lt",
        module="schedule_pipeline.skuodas",
        folder="skuodo-r",
        sources=("skuodas",),
    ),
    # ukmerge.lt refuses the runners: the copy in pipeline/data is read instead, with a warning.
    Build(
        name="Ukmergės r.",
        title="Build the Ukmergės r. schedule from the PDFs on ukmerge.lt (or their copy)",
        module="schedule_pipeline.ukmerge",
        folder="ukmerges-r",
        sources=("ukmerge",),
    ),
    Build(
        name="Anykščių r.",
        title="Build the Anykščių r. schedule from the PDFs on anykom.lt",
        module="schedule_pipeline.anyksciai",
        folder="anyksciu-r",
        sources=("anyksciai",),
        args=(STRICT,),  # a file that can't be read fails the check
    ),
    Build(
        name="Utenos r.",
        title="Build the Utenos r. schedule from the PDFs on utenoskom.lt",
        module="schedule_pipeline.utena",
        folder="utenos-r",
        sources=("utena",),
        args=(STRICT,),  # a file that can't be read fails the check
    ),
    Build(
        name="Ignalinos r.",
        title="Build the Ignalinos r. schedule from the PDFs on kompata.lt",
        module="schedule_pipeline.ignalina",
        folder="ignalinos-r",
        sources=("ignalina",),
    ),
    Build(
        name="Elektrėnų sav.",
        title="Build the Elektrėnų sav. schedule from the schedule pages on eku.lt",
        module="schedule_pipeline.elektrenai",
        folder="elektrenu-sav",
        sources=("elektrenai",),
    ),
    # sirvintos.lt refuses the runners: the copy in pipeline/data is read instead, with a warning.
    Build(
        name="Širvintų r.",
        title="Build the Širvintų r. schedule from the PDFs on sirvintos.lt (or their copy)",
        module="schedule_pipeline.sirvintos",
        folder="sirvintu-r",
        sources=("sirvintos",),
    ),
    Build(
        name="Kupiškio r.",
        title="Build the Kupiškio r. schedule from the page and PDFs on kupkom.lt",
        module="schedule_pipeline.kupiskis",
        folder="kupiskio-r",
        sources=("kupiskis",),
    ),
    # svencionys.lt refuses the runners: the copy in pipeline/data is read instead, with a
    # warning.
    Build(
        name="Švenčionių r.",
        title="Build the Švenčionių r. schedule from the PDFs on svencionys.lt (or their copy)",
        module="schedule_pipeline.svencionys",
        folder="svencioniu-r",
        sources=("svencionys",),
        args=(STRICT,),  # a file that can't be read fails the check
    ),
    # zarasai.lt refuses the runners: the copy in pipeline/data is read instead, with a warning.
    # Fails if the scan's hash isn't the transcription's.
    Build(
        name="Zarasų r.",
        title=(
            "Build the Zarasų r. schedule from zarasai.lt or its copy (mixed waste from the scan's"
            " transcription)"
        ),
        module="schedule_pipeline.zarasai",
        folder="zarasu-r",
        transcriptions=("rules-zarasu-r-*.json", "food-zarasu-r-*.json"),
        sources=("zarasai",),
    ),
    Build(
        name="Kaišiadorių r.",
        title="Build the Kaišiadorių r. schedule from kaisiadoriupaslaugos.lt",
        module="schedule_pipeline.kaisiadorys",
        folder="kaisiadoriu-r",
        sources=("kaisiadorys",),
        args=(STRICT,),  # a food waste PDF that can't be read fails the check
    ),
)


PACKAGE = Path(__file__).resolve().parent
ROOT = PACKAGE.parents[2]
KNOWN = "pipeline/known-warnings.json"
WORKFLOW = ".github/workflows/schedule-data-live.yml"


def imports(path: Path) -> set[str]:
    """Local imports, including lazy ones. The snapshot refresh CLI imports the providers
    to save their copies. Builds only read snapshots and never run that command."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    if path.stem == "snapshot":
        tree.body = [
            node
            for node in tree.body
            if not (isinstance(node, ast.FunctionDef) and node.name == "site_copies")
        ]
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if (node.level and not node.module) or node.module == "schedule_pipeline":
                names.update(alias.name for alias in node.names)
            elif node.level:
                names.add(node.module.split(".")[0])
            elif node.module and node.module.startswith("schedule_pipeline."):
                names.add(node.module.split(".")[1])
        elif isinstance(node, ast.Import):
            names.update(
                alias.name.split(".")[1]
                for alias in node.names
                if alias.name.startswith("schedule_pipeline.")
            )
    return names


def affected(paths: list[str], warnings: set[str]) -> tuple[Build, ...]:
    """Narrow only recognised changes. A shared input or an unknown path means all builds."""
    modules = {b.module.split(".")[-1] for b in BUILDS if "." in b.module}
    changed, selected = set(), set()
    if warnings - {source for b in BUILDS for source in b.sources}:
        return BUILDS
    for name in paths:
        path = PurePosixPath(name)
        if name == KNOWN or name.startswith("pipeline/tests/"):
            continue
        if (
            path.parent == PurePosixPath("pipeline/src/schedule_pipeline")
            and path.suffix == ".py"
            and path.stem in modules
            and (ROOT / name).is_file()
        ):
            changed.add(path.stem)
        elif name.startswith("pipeline/data/"):
            folders = {
                b.folder
                for b in BUILDS
                if (b.folder and name.startswith(f"pipeline/data/schedules-{b.folder}/"))
                or (
                    path.parent == PurePosixPath("pipeline/data")
                    and any(path.match(glob) for glob in b.transcriptions)
                )
            }
            if not folders:
                return BUILDS
            selected.update(folders)
        else:
            return BUILDS

    if changed:
        graph = {path.stem: imports(path) for path in PACKAGE.glob("*.py")}
        while more := {name for name, deps in graph.items() if changed & deps} - changed:
            changed.update(more)
        if "__init__" in changed:
            return BUILDS
    return tuple(
        b
        for b in BUILDS
        if b.folder in selected
        or warnings.intersection(b.sources)
        or b.module.split(".")[-1] in changed
        or (not b.folder and "__main__" in changed)
    )


def pull_request_builds() -> tuple[Build, ...]:
    """Diff the tested merge against the base, including both sides of renames."""

    def git(*args: str) -> bytes:
        return subprocess.check_output(["git", *args], cwd=ROOT)

    try:
        # A shallow checkout without the two parents cannot establish the PR's scope.
        git("rev-parse", "--verify", "HEAD^2")
        diff = git(
            "diff",
            "--no-renames",
            "--name-only",
            "-z",
            "HEAD^1",
            "HEAD",
            "--",
            "pipeline",
            WORKFLOW,
        )
        paths = diff.decode().split("\0")[:-1]
        warnings = set()
        if KNOWN in paths:
            before = json.loads(git("show", f"HEAD^1:{KNOWN}"))
            after = json.loads((ROOT / KNOWN).read_bytes())
            warnings = {s for s in before.keys() | after.keys() if before.get(s) != after.get(s)}
        return affected(paths, warnings)
    except (OSError, subprocess.CalledProcessError, ValueError, SyntaxError) as error:
        print(f"Cannot determine affected builds, running all: {error}", file=sys.stderr)
        return BUILDS


def matrix(builds: tuple[Build, ...] = BUILDS) -> dict:
    return {"include": [build.entry() for build in builds]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--matrix", action="store_true", required=True, help="print the matrix as JSON"
    )
    parser.add_argument("--pull-request", action="store_true", help="select from the PR merge diff")
    args = parser.parse_args(argv)
    builds = pull_request_builds() if args.pull_request else BUILDS
    print(f"Selected {len(builds)} of {len(BUILDS)} live builds", file=sys.stderr)
    print(json.dumps(matrix(builds)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
