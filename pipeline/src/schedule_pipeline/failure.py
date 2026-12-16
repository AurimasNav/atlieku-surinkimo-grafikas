"""Why a build failed, shown where it is read: in the annotation and the job summary of the run.

Every provider's build (python -m schedule_pipeline.<module>) reports a failure the same way
(`report`, or `run` around its main for an error the build doesn't catch itself):

- the traceback, in a collapsed group of the step's log;
- its last line (`ValueError: …`) on stderr, after "Validation failed:";
- in a workflow, the same line as the step's output `error`.

The step after a failed build runs this module, which puts that output (passed in the environment
variable ERROR) in the run's annotation and the job summary:

    python -m schedule_pipeline.failure --label "Kupiškio r." --keep ../site/kupiskio-r

In the daily job (schedule-data.yml), --keep downloads the folder published yesterday in place
of today's, as the build's own step used to: if there was none (HTTP 404), the folder is left
out; if it can't be downloaded, the command fails and the job with it, so the site keeps
everything it has. Without --keep (the live check, schedule-data-live.yml, and the daily job's
Vilniaus r. build, whose failure fails the job) it only reports. The error comes from the
environment variable ERROR (the build step's output), never from the command line, so a text in a
provider's file can't change the command.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import secrets
import shutil
import sys
import traceback
import urllib.error
from collections.abc import Callable
from functools import partial
from pathlib import Path

from . import http

# The longest error line passed on; a whole PDF's text in a message would bury the annotation.
MAX_LENGTH = 500
# Seconds a download of yesterday's folder may wait for an answer. Pages answers in under 6 s
# (the 27 files of kauno-r); a longer wait only brings the job's 45-minute limit nearer.
KEEP_TIMEOUT = 30
UNKNOWN = "no error line (the build stopped before it could report one): see the build step's log"


def text(error: BaseException, context: str = "") -> str:
    """The error's last line, as the runs show it: `ValueError: …`, on one line, after `context`
    (what failed, if the error doesn't say)."""
    message = " ".join(str(error).split())
    line = f"{type(error).__name__}: {message}" if message else type(error).__name__
    if context:
        line = f"{' '.join(context.split())}: {line}"
    return line if len(line) <= MAX_LENGTH else line[: MAX_LENGTH - 1] + "…"


def escape(value: str) -> str:
    """For a GitHub workflow command (::warning::...)."""
    return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def markdown(value: str) -> str:
    """For the job summary (Markdown): `<urlopen error timed out>` would be read as an HTML tag
    and left out."""
    return html.escape(value, quote=False)


def annotate(message: str, level: str = "warning") -> None:
    """An annotation on the workflow run (a message of several lines stays one annotation)."""
    print(f"::{level}::{escape(message)}", flush=True)


def traceback_group(error: BaseException, title: str = "Traceback") -> None:
    """The error's traceback in a collapsed group of the step's log. Workflow commands are off
    inside it, so a line of a provider's text in a message can't act as one."""
    token = secrets.token_hex(16)
    sys.stderr.flush()
    print(f"::group::{escape(title)}")
    print(f"::stop-commands::{token}")
    print("".join(traceback.format_exception(error)), end="")
    print(f"::{token}::")
    print("::endgroup::", flush=True)


def report(error: BaseException, context: str = "") -> int:
    """A build that failed: its traceback, its last line (`text`), and (in a workflow) the step's
    output `error` for the step after it. Returns 1, the build's exit code."""
    line = text(error, context)
    traceback_group(error, f"Traceback: {line}")
    print(f"Validation failed: {line}", file=sys.stderr, flush=True)
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a", encoding="utf-8") as file:
            file.write(f"error={line}\n")
    return 1


def run(main: Callable[[], int]) -> int:
    """A build's main, with an error it doesn't catch itself reported like the others."""
    try:
        return main()
    except Exception as error:
        return report(error)


class NotKept(Exception):
    """Yesterday's folder couldn't be downloaded."""


def keep(out: Path, base_url: str, get: Callable[[str], bytes] | None = None) -> dict | None:
    """Replaces `out` with the folder published at `base_url`: schedule.json and addresses.json,
    or for Kauno r.'s format (schedule.json lists `elderships`) an addresses/<id>.json each and
    points.json if it was published. Returns the published schedule.json, or None when there was
    none (schedule.json 404: the folder is left out). Raises NotKept if it can't be
    downloaded. `get`: http.get, which retries what may pass, with KEEP_TIMEOUT."""
    get = get or partial(http.get, timeout=KEEP_TIMEOUT)

    def download(name: str, optional: bool = False) -> bytes | None:
        try:
            data = get(f"{base_url}/{name}")
        except urllib.error.HTTPError as error:
            if optional and error.code == 404:
                return None
            raise NotKept(f"{name}: HTTP {error.code}") from error
        except Exception as error:  # timeouts, connection and DNS failures (after the retries)
            raise NotKept(f"{name}: {type(error).__name__}: {error}") from error
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).write_bytes(data)
        return data

    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    try:
        schedule = download("schedule.json", optional=True)
        if schedule is None:
            shutil.rmtree(out)
            return None
        dataset = json.loads(schedule)
        if not isinstance(dataset, dict):
            raise TypeError(f"a {type(dataset).__name__}, not an object")
        if "elderships" in dataset:
            for eldership in dataset["elderships"]:
                download(f"addresses/{eldership['id']}.json")
            # The app's GPS search: kept like the rest, so it can't drop off the site either.
            download("points.json", optional=True)
        else:
            download("addresses.json")
    except (ValueError, KeyError, TypeError) as error:  # not the JSON of a schedule
        raise NotKept(f"schedule.json: {type(error).__name__}: {error}") from error
    return dataset


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--label", required=True, help='the build, e.g. "Kupiškio r."')
    parser.add_argument(
        "--keep",
        type=Path,
        metavar="FOLDER",
        help="put the folder published yesterday here, e.g. ../site/kupiskio-r",
    )
    args = parser.parse_args(argv)
    error = " ".join(os.environ.get("ERROR", "").split()) or UNKNOWN
    level, code = "warning", 0
    if args.keep is None:
        level, state, message = "error", None, f"The {args.label} build failed. {error}"
    else:
        # A function-level import: build imports this module.
        from .build import PUBLISHED_URL

        try:
            published = keep(args.keep, f"{PUBLISHED_URL}/{args.keep.name}")
        except NotKept as problem:
            # Publishing now would take the folder off the site: fail, and the site keeps
            # everything it has.
            level, code = "error", 1
            state = "the published data couldn't be downloaded"
            message = f"The {args.label} build failed and {state} ({problem}). {error}"
        else:
            if published is None:
                state = "no published data to keep, so it is left out"
                message = f"The {args.label} build failed and there is {state}. {error}"
            else:
                day = str(published.get("generatedAt") or "")[:10]
                state = (
                    f"the data published on {day} is kept"
                    if day
                    else "yesterday's published data is kept"
                )
                message = f"The {args.label} build failed; {state}. {error}"
    annotate(message, level)
    lines = [f"### {args.label}", ""]
    shown = markdown(error)
    lines.append(
        f"**Today's build failed ({state}):** {shown}" if state else f"**Build failed:** {shown}"
    )
    summary = "\n".join(lines) + "\n\n"
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as file:
            file.write(summary)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
