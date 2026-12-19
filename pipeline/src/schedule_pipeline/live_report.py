"""Compare the selected live builds with the published data, even after a partial failure."""

from __future__ import annotations

import argparse
import html
import json
import os
import urllib.error
from pathlib import Path

from . import failure, http, regions, status
from .build import PUBLISHED_URL
from .live_builds import BUILDS


def summary(lines: list[str]) -> None:
    report = "\n".join(lines) + "\n\n"
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as file:
            file.write(report)
    else:
        print(report)


def compare_counts(current: dict, published: dict) -> int:
    """Vilnius: the same places and rows per company as in the two root schedule files."""

    def counts(sources: dict) -> dict[str, int]:
        result = {}
        for source in root.sources:
            if source in sources:
                data = sources[source]
                result[f"{source} places"] = data["places"]
                for kind, count in data["areas"].items():
                    result[f"{source} {kind} rows"] = count
        return result

    root = next(b for b in BUILDS if not b.folder)
    before, after = counts(published), counts(current)
    rows = [
        f"| {key} | {before.get(key, 0)} | {after.get(key, 0)} |"
        for key in sorted(before.keys() | after.keys())
    ]
    summary(["### Vilnius district", "", "| | Published | This PR |", "|---|---|---|", *rows])
    dropped = [key for key, n in before.items() if after.get(key, 0) < 0.9 * n]
    if dropped:
        failure.annotate(f"Much less data than published: {', '.join(dropped)}", "error")
        return 1
    return 0


def compare_warnings(report: dict, published: dict, warnings: dict | None) -> int:
    mine, already = status.split_new(report, warnings)
    rows, details = [], []
    for source, data in sorted(report["sources"].items()):
        before = published.get(source, {}).get("warnings", "-")
        new, live = mine.get(source, []), already.get(source, [])
        rows.append(f"| {source} | {before} | {data['warnings']} | {len(new)} | {len(live)} |")
        for what, texts in (("new", new), ("already live", live)):
            if texts:
                details.extend(
                    [
                        f"<details><summary>{source}: {len(texts)} {what}</summary>",
                        "",
                        *(f"- {html.escape(text)}" for text in texts),
                        "",
                        "</details>",
                        "",
                    ]
                )
    summary(
        [
            "### Warnings in the selected builds",
            "",
            "Only new warnings absent from the published list of new warnings fail this check.",
            "",
            "| Source | Published | This PR | New | Already live |",
            "|---|---|---|---|---|",
            *rows,
            "",
            *details,
        ]
    )
    if mine:
        failure.annotate(
            f"New warnings in {', '.join(sorted(mine))}. See the job summary. Fix the parser "
            "or review the schedule-data artifact before updating pipeline/known-warnings.json "
            "(docs/monitoring.md, Build warnings).",
            "error",
        )
        return 1
    return 0


def check(site: Path, matrix: dict, *, builds_passed: bool = True) -> int:
    selected = {entry["out"] for entry in matrix["include"]}
    skipped = {s for b in BUILDS if b.out not in selected for s in b.sources}
    expected = [s for s in status.load_expected() if s not in skipped]
    data, texts = status.read(site)
    if not data["sources"]:
        failure.annotate(
            "All builds passed but no schedule artifacts were found. Rerun all jobs."
            if builds_passed
            else "No selected build produced schedule data.",
            "error",
        )
        return 1

    status.compare_expected(data, expected)
    report = status.publish(site, data, texts, status.load_known())
    result = status.check_expected(data, site, builds_passed=builds_passed)
    # A missing folder normally has its own failed job. Also catch lost artifacts when
    # every job was green. Missing individual sources are checked by check_expected.
    if data["notBuilt"]:
        result = 1
    result |= regions.main(["--site", str(site)])

    published = json.loads(http.get(f"{PUBLISHED_URL}/status.json", timeout=30))["sources"]
    if (site / "schedule.json").is_file():
        result |= compare_counts(data["sources"], published)
    try:
        warnings = json.loads(http.get(f"{PUBLISHED_URL}/warnings.json", timeout=30))
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        warnings = None
    result |= compare_warnings(report, published, warnings)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, required=True)
    args = parser.parse_args()
    return check(
        args.site,
        json.loads(os.environ["MATRIX"]),
        builds_passed=os.environ["BUILD_RESULT"] == "success",
    )


if __name__ == "__main__":
    raise SystemExit(main())
