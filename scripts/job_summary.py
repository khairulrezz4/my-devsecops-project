"""List the result of every other job of the current workflow run attempt.

Usage: python scripts/job_summary.py

Reads GITHUB_REPOSITORY, GITHUB_RUN_ID, GITHUB_RUN_ATTEMPT, GITHUB_SERVER_URL,
GITHUB_STEP_SUMMARY, GATE_OUTCOME (the outcome of the gate's decision step) and
GATE_NAME (the name of the gate job, which must be listed exactly once and is
left out of the list). Needs the GitHub CLI and a token in GH_TOKEN with
actions: read.

The list is information only. The headline reads passed only when GATE_OUTCOME
is success; the job results never change it. If the list cannot be built, or
does not hold exactly one job with the gate's name, the script prints a
warning, writes the same sentence to the step summary when it can, and exits 0,
so the decision of the gate stands. An invalid environment value stops the
script with an error. The summary is appended to, as HTML tables with every
name escaped. Each log line starts with a fixed icon and word, never with a job
name. A job is still running only when its status is not completed; a completed
job without a conclusion is shown as unknown.
"""

from __future__ import annotations

import html
import json
import os
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Mapping
from datetime import datetime
from typing import Any, NamedTuple

REPOSITORY = re.compile(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+")
NUMBER = re.compile(r"[1-9][0-9]{0,17}")
SERVER_URL = re.compile(r"https://[A-Za-z0-9.-]+(:[0-9]{1,5})?")
OUTCOMES = {"success", "failure", "cancelled", "skipped"}
STAMP = "%Y-%m-%dT%H:%M:%SZ"
TIMEOUT_SECONDS = 60
PASSED, FAILED, SKIPPED, RUNNING, WARNING = "✅", "❌", "⏭️", "⏳", "⚠️"
# conclusion -> (icon, log word, label)
KNOWN = {
    "success": (PASSED, "SUCCEEDED", "succeeded"),
    "failure": (FAILED, "FAILED", "failed"),
    "skipped": (SKIPPED, "SKIPPED", "skipped"),
    "cancelled": (FAILED, "CANCELLED", "cancelled"),
    "timed_out": (FAILED, "TIMED_OUT", "timed out"),
    "running": (RUNNING, "RUNNING", "still running"),
}
NOT_REQUIRED = "A job that the gate does not require did not succeed."


class Unavailable(Exception):
    """The job list cannot be built; the reason is a fixed sentence without secrets."""


class Config(NamedTuple):
    """The validated environment."""

    repository: str
    run_id: str
    attempt: str
    server_url: str
    summary_path: str
    outcome: str
    gate_name: str


class Job(NamedTuple):
    """One listed job, ready to print."""

    conclusion: str
    icon: str
    word: str
    label: str
    name: str
    step: str
    duration: str
    url: str


def clean(text: str) -> str:
    """Replace every non-printable character, including line breaks, with a space."""
    return "".join(char if char.isprintable() else " " for char in text)


def log_text(text: str) -> str:
    """Return text for a log line, with the runner's ##[ command prefix broken up."""
    return clean(text).replace("##[", "# #[")


def cell(text: str) -> str:
    """Return text escaped for an HTML table cell."""
    return html.escape(clean(text))


def read_config(env: Mapping[str, str]) -> Config:
    """Return the validated environment, or stop naming the invalid variable."""
    config = Config(
        env.get("GITHUB_REPOSITORY", ""),
        env.get("GITHUB_RUN_ID", ""),
        env.get("GITHUB_RUN_ATTEMPT", ""),
        env.get("GITHUB_SERVER_URL", ""),
        env.get("GITHUB_STEP_SUMMARY", ""),
        env.get("GATE_OUTCOME", ""),
        env.get("GATE_NAME", ""),
    )
    checks = {
        "GITHUB_REPOSITORY": REPOSITORY.fullmatch(config.repository),
        "GITHUB_RUN_ID": NUMBER.fullmatch(config.run_id),
        "GITHUB_RUN_ATTEMPT": NUMBER.fullmatch(config.attempt),
        "GITHUB_SERVER_URL": SERVER_URL.fullmatch(config.server_url),
        "GATE_OUTCOME": config.outcome in OUTCOMES,
        "GATE_NAME": config.gate_name.strip() and clean(config.gate_name) == config.gate_name,
    }
    for name, valid in checks.items():
        if not valid:
            raise SystemExit(f"::error::{name} is missing or invalid")
    return config


def fetch_pages(config: Config) -> Any:
    """Return the slurped pages of the attempt's jobs, or raise Unavailable."""
    path = f"repos/{config.repository}/actions/runs/{config.run_id}/attempts/{config.attempt}/jobs"
    command = ["gh", "api", "--method", "GET", "--paginate", "--slurp", path, "-F", "per_page=100"]
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT_SECONDS, check=False
        )
    except FileNotFoundError as error:
        raise Unavailable("gh is not installed") from error
    except subprocess.TimeoutExpired as error:
        raise Unavailable(f"gh did not answer within {TIMEOUT_SECONDS} seconds") from error
    except OSError as error:
        raise Unavailable("gh cannot be run") from error
    if result.returncode != 0:
        raise Unavailable(f"gh failed with exit code {result.returncode}")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise Unavailable("gh returned invalid JSON") from error


def duration(item: dict[str, Any]) -> str:
    """Return the run time as 'Nm Ns', or '-' when a time is missing or invalid."""
    try:
        start = datetime.strptime(item["started_at"], STAMP)
        end = datetime.strptime(item["completed_at"], STAMP)
    except (KeyError, TypeError, ValueError):
        return "-"
    seconds = int((end - start).total_seconds())
    return f"{seconds // 60}m {seconds % 60}s" if seconds >= 0 else "-"


def failed_step(item: dict[str, Any]) -> str:
    """Return the name of the first step that did not succeed or skip, or '-'."""
    steps = item.get("steps")
    for step in steps if isinstance(steps, list) else []:
        if isinstance(step, dict) and step.get("conclusion") not in ("success", "skipped", None):
            name = step.get("name")
            return clean(name) if isinstance(name, str) and name.strip() else "-"
    return "-"


def parse_job(item: dict[str, Any], config: Config) -> Job:
    """Return the listed job for one API job, or raise Unavailable when it is malformed."""
    job_id, name = item["id"], item.get("name")
    status, conclusion = item.get("status"), item.get("conclusion")
    if not isinstance(name, str) or not isinstance(status, str) or not (conclusion is None or isinstance(conclusion, str)):
        raise Unavailable("a listed job has an unexpected shape")
    # Only a job that is not completed is still running; a completed job without a conclusion is unknown.
    result = "running" if status != "completed" else conclusion or "unknown"
    icon, word, label = KNOWN.get(result) or (FAILED, "UNKNOWN", clean(result).replace("_", " "))
    # Links are built from validated values, never from a URL in the response.
    url = f"{config.server_url}/{config.repository}/actions/runs/{config.run_id}/job/{job_id}"
    timed = result not in ("skipped", "running")
    return Job(result, icon, word, label, name, failed_step(item), duration(item) if timed else "-", url)


def list_jobs(pages: Any, config: Config) -> list[Job]:
    """Return every job except the gate, or raise Unavailable when the list looks incomplete."""
    if not isinstance(pages, list) or not pages:
        raise Unavailable("the job list has an unexpected shape")
    unique: dict[int, dict[str, Any]] = {}
    for page in pages:
        if not isinstance(page, dict) or not isinstance(page.get("jobs"), list) or not is_integer(page.get("total_count")):
            raise Unavailable("the job list has an unexpected shape")
        for item in page["jobs"]:
            if not isinstance(item, dict) or not is_integer(item.get("id")):
                raise Unavailable("the job list has an unexpected shape")
            unique[item["id"]] = item
    total = pages[0]["total_count"]
    if len(unique) < total:
        raise Unavailable(f"the job list is incomplete: {len(unique)} of {total}")
    gates = [item for item in unique.values() if item.get("name") == config.gate_name]
    if len(gates) != 1:
        raise Unavailable(f"the job list must hold exactly one job with the gate's name, found {len(gates)}")
    return [parse_job(item, config) for item in unique.values() if item is not gates[0]]


def is_integer(value: Any) -> bool:
    """Return True for an integer that is not a boolean."""
    return isinstance(value, int) and not isinstance(value, bool)


def headline(jobs: list[Job], config: Config) -> tuple[str, str, str]:
    """Return the icon, the sentence, and the counts of the gate headline."""
    passed = config.outcome == "success"
    counts = Counter(job.label for job in jobs)
    order = ["succeeded", "failed", "skipped"]
    labels = order + sorted(set(counts) - set(order))
    text = ", ".join(f"{counts[label]} {label}" for label in labels if counts[label]) or "no other jobs"
    return PASSED if passed else FAILED, f"{clean(config.gate_name)}: {'passed' if passed else 'failed'}.", f"{text} (attempt {config.attempt})"


def groups(jobs: list[Job]) -> tuple[list[Job], list[Job]]:
    """Return the jobs that are always shown, then the succeeded jobs followed by the skipped jobs."""
    shown = [job for job in jobs if job.conclusion not in ("success", "skipped")]
    quiet = [job for job in jobs if job.conclusion == "success"] + [job for job in jobs if job.conclusion == "skipped"]
    return shown, quiet


def table(jobs: list[Job], with_step: bool) -> list[str]:
    """Return an HTML table without blank lines, so the page parses it as one block."""
    head = ["Result", "Job"] + (["Failed step"] if with_step else []) + ["Duration"]
    lines = ["<table>", "<thead><tr>" + "".join(f"<th>{title}</th>" for title in head) + "</tr></thead>", "<tbody>"]
    for job in jobs:
        cells = [f"{job.icon} {cell(job.label.capitalize())}", f'<a href="{html.escape(job.url)}">{cell(job.name)}</a>']
        cells += [cell(job.step)] if with_step else []
        cells.append(job.duration)
        lines.append("<tr>" + "".join(f"<td>{item}</td>" for item in cells) + "</tr>")
    return lines + ["</tbody>", "</table>"]


def render(jobs: list[Job], config: Config) -> tuple[str, str]:
    """Return the log text and the step summary text."""
    icon, sentence, counts = headline(jobs, config)
    shown, quiet = groups(jobs)
    extra = config.outcome == "success" and any(job.conclusion != "running" for job in shown)
    log = [f"{icon} {log_text(sentence)} {counts}"]
    summary = [f"**{icon} {html.escape(sentence)}** {counts}"]
    if extra:
        log.append(f"{WARNING} {NOT_REQUIRED}")
        summary.append(f"{WARNING} {NOT_REQUIRED}")
    if shown:
        summary += ["", *table(shown, True)]
    if quiet:
        summary += ["", f"<details><summary>Succeeded and skipped ({len(quiet)})</summary>", *table(quiet, False), "</details>"]
    for job in shown + quiet:
        line = f"{job.icon} {job.word:<9} {log_text(job.name)}"
        line += f" [result: {log_text(job.label)}]" if job.word == "UNKNOWN" else ""
        line += f" (step: {log_text(job.step)})" if job.step != "-" else ""
        log.append(line + (f" {job.duration}" if job.duration != "-" else ""))
    return "\n".join(log) + "\n", "\n".join(summary) + "\n"


def append_summary(path: str, text: str) -> None:
    """Append text to the step summary file as UTF-8 with LF line endings."""
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def unavailable(path: str, reason: str) -> int:
    """Print a warning, add the same sentence to the summary when possible, and return 0."""
    sentence = f"Job list unavailable: {reason}"
    print(f"::warning::{sentence.replace('%', '%25')}")
    if path and reason != "the step summary file cannot be written":
        try:
            append_summary(path, f"{WARNING} {sentence}.\n")
        except OSError:
            print("::warning::Job list unavailable: the step summary file cannot be written")
    return 0


def main(env: Mapping[str, str]) -> int:
    """Print and append the job list and return the exit code, 0 unless the environment is invalid."""
    config = read_config(env)
    try:
        log, summary = render(list_jobs(fetch_pages(config), config), config)
    except Unavailable as error:
        return unavailable(config.summary_path, str(error))
    print(log, end="")
    try:
        append_summary(config.summary_path, summary)
    except OSError:
        return unavailable(config.summary_path, "the step summary file cannot be written")
    return 0


if __name__ == "__main__":
    # The icons are not ASCII; a runner or terminal with another encoding must not fail on them.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main(os.environ))
