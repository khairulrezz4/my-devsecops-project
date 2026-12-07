"""Permanently delete old completed runs of one branch of the running workflow.

Usage: python scripts/cleanup_runs.py --repository OWNER/NAME --run-id ID
       --branch NAME --older-than-minutes N

Needs the GitHub CLI and a token in GH_TOKEN with actions: write. A run is
deleted only when it is completed, belongs to the same workflow, branch, and
repository as the current run, is not the current run, does not hold a
protected commit, and was last updated more than N minutes ago. The protected
commits are the current commit and the commit of every completed run of the
same workflow, branch, and repository with a higher run number than the
current run. At most 50 runs are deleted per call, oldest first. Deletion
removes the logs and artifacts of the run and cannot be undone.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from typing import Any, NamedTuple

REPOSITORY = re.compile(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+")
DIGITS = re.compile(r"[0-9]{1,19}")
STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
MAX_MINUTES = 43200
MAX_DELETIONS = 50


class Current(NamedTuple):
    """The running workflow run: its ID, workflow, run number, and commit."""

    run_id: int
    workflow_id: int
    run_number: int
    head_sha: str


def gh(arguments: list[str]) -> str:
    """Run the GitHub CLI without a shell and return its output, or stop with an error."""
    try:
        result = subprocess.run(["gh", *arguments], capture_output=True, text=True, check=False)
    except OSError as error:
        raise SystemExit(f"::error::cannot run gh: {error}") from error
    if result.returncode != 0:
        raise SystemExit(f"::error::gh {arguments[0]} failed: {result.stderr.strip() or result.returncode}")
    return result.stdout


def gh_json(arguments: list[str]) -> Any:
    """Run the GitHub CLI and return its output parsed as JSON."""
    try:
        return json.loads(gh(arguments))
    except json.JSONDecodeError as error:
        raise SystemExit(f"::error::gh returned invalid JSON: {error}") from error


def integer(value: Any, what: str) -> int:
    """Return value when it is an integer (not a boolean), or stop naming what is wrong."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise SystemExit(f"::error::{what} must be an integer, found {value!r}")
    return value


def finished_at(run: dict[str, Any]) -> datetime:
    """Return the UTC time the run last finished: its updated_at, in the form YYYY-MM-DDTHH:MM:SSZ."""
    value = run.get("updated_at")
    if not isinstance(value, str) or not STAMP.fullmatch(value):
        raise SystemExit(f"::error::run {run.get('id')!r} has an invalid updated_at: {value!r}")
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError as error:
        raise SystemExit(f"::error::run {run.get('id')!r} has an invalid updated_at: {value!r}") from error


def select(
    runs: list[Any],
    current: Current,
    branch: str,
    repository: str,
    now: datetime,
    max_age: timedelta,
) -> list[int]:
    """Return the IDs to delete, oldest first, at most 50. Stops on any malformed run in scope."""
    scope: list[tuple[dict[str, Any], datetime, int, int]] = []
    for run in runs:
        if not isinstance(run, dict):
            raise SystemExit(f"::error::a listed run must be an object, found {run!r}")
        head_repository = run.get("head_repository")
        name = head_repository.get("full_name") if isinstance(head_repository, dict) else None
        if (
            run.get("status") != "completed"
            or run.get("workflow_id") != current.workflow_id
            or run.get("head_branch") != branch
            or name != repository
        ):
            continue
        if not isinstance(run.get("head_sha"), str):
            raise SystemExit(f"::error::run {run.get('id')!r} has no head_sha")
        scope.append(
            (run, finished_at(run), integer(run.get("id"), "run id"), integer(run.get("run_number"), "run_number"))
        )
    # A re-run of an old run makes an old commit current; keep what newer runs checked.
    protected = {current.head_sha} | {run["head_sha"] for run, _, _, number in scope if number > current.run_number}
    doomed = [
        (finished, run_id)
        for run, finished, run_id, _ in scope
        if run_id != current.run_id and run["head_sha"] not in protected and now - finished > max_age
    ]
    return [run_id for _, run_id in sorted(doomed)[:MAX_DELETIONS]]


def parse_minutes(value: str) -> int:
    """Return value as minutes when it is 1 to 43200 in digits only, or stop with an error."""
    if not re.fullmatch(r"[0-9]{1,5}", value) or not 1 <= int(value) <= MAX_MINUTES:
        raise SystemExit(f"::error::older-than-minutes must be a whole number from 1 to {MAX_MINUTES}, found {value!r}")
    return int(value)


def main(argv: list[str], now: datetime | None = None) -> int:
    """Delete the selected runs and return the exit code."""
    parser = argparse.ArgumentParser(description="Delete old completed runs of one branch.")
    parser.add_argument("--repository", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--older-than-minutes", required=True)
    args = parser.parse_args(argv)
    if not REPOSITORY.fullmatch(args.repository) or not DIGITS.fullmatch(args.run_id) or not args.branch:
        raise SystemExit("::error::invalid --repository, --run-id, or --branch")
    max_age = timedelta(minutes=parse_minutes(args.older_than_minutes))
    now = now or datetime.now(timezone.utc)

    run = gh_json(["api", "--method", "GET", f"repos/{args.repository}/actions/runs/{args.run_id}"])
    if not isinstance(run, dict) or not isinstance(run.get("head_sha"), str):
        raise SystemExit("::error::the current run has an unexpected shape")
    current = Current(
        int(args.run_id),
        integer(run.get("workflow_id"), "workflow_id"),
        integer(run.get("run_number"), "run_number"),
        run["head_sha"],
    )
    pages = gh_json(
        [
            "api", "--method", "GET", "--paginate", "--slurp",
            f"repos/{args.repository}/actions/workflows/{current.workflow_id}/runs",
            "-f", f"branch={args.branch}", "-f", "status=completed", "-F", "per_page=100",
        ]
    )
    if not isinstance(pages, list) or not all(isinstance(p, dict) and isinstance(p.get("workflow_runs"), list) for p in pages):
        raise SystemExit("::error::the run list has an unexpected shape")
    runs = [item for page in pages for item in page["workflow_runs"]]

    doomed = select(runs, current, args.branch, args.repository, now, max_age)
    for run_id in doomed:
        output = gh(["api", "--method", "DELETE", f"repos/{args.repository}/actions/runs/{run_id}"])
        if output.strip():
            raise SystemExit(f"::error::unexpected response when deleting run {run_id}")
        print(f"Deleted run {run_id}")
    print(f"Deleted {len(doomed)} run(s) of {len(runs)} listed.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
