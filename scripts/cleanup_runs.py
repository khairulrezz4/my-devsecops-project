"""Permanently delete old completed feature-branch runs of one workflow.

Usage: python scripts/cleanup_runs.py --repository OWNER/NAME
       --workflow-file FILE.yaml --older-than-minutes N --dry-run true|false
       [--all-branches true|false]

Needs the GitHub CLI and a token in GH_TOKEN with actions: write and
contents: read. A run is deleted only when it belongs to the workflow in
.github/workflows/FILE, is completed, was last updated more than N minutes
ago, has the event push, pull_request, or workflow_dispatch, comes from this
repository (forks and null are kept), has a branch name that is not null, the
default branch, a protected branch, an existing tag, or a reserved name (main,
master, develop, release, release/*, v*; letter case is ignored), and has a
commit that is not the latest commit of any existing branch. Anything unclear is
kept. Malformed data in the listing phase stops the job before the first
deletion. Each run is read again just before its own deletion; an error, a
malformed response, or a refused deletion there stops the job after earlier runs
may already be gone. At most 200 runs are deleted per call, oldest first.
--dry-run true only lists them; only the exact text false deletes. Deletion
removes the logs and artifacts of the run and cannot be undone.
--all-branches true deletes every old completed run of the workflow, whatever
its branch, event, or source repository, including the default branch,
protected branches, tags, reserved names, forks, and runs with no branch; only
runs at a branch's latest commit, runs that are not completed, and runs within
the age limit are kept. Only the exact text true turns it on; the default is
false.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Any, NamedTuple

REPOSITORY = re.compile(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+")
WORKFLOW_FILE = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*\.ya?ml")
SHA = re.compile(r"[0-9a-f]{40}")
STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
EVENTS = {"push", "pull_request", "workflow_dispatch"}
# Runs of deleted tags and deleted long-lived branches look like runs of deleted feature branches.
RESERVED = re.compile(r"v.*|release(/.*)?|main|master|develop", re.IGNORECASE)
MAX_MINUTES = 43200
MAX_DELETIONS = 200


class Candidate(NamedTuple):
    """A run to delete: when it finished, its ID, and its branch name."""

    finished: datetime
    run_id: int
    branch: str | None


class Branch(NamedTuple):
    """An existing branch: its name, latest commit, and protection flag."""

    name: str
    sha: str
    protected: bool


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


def list_pages(path: str) -> list[Any]:
    """Return every page of a paginated GET as a non-empty list, or stop with an error."""
    pages = gh_json(["api", "--method", "GET", "--paginate", "--slurp", path, "-F", "per_page=100"])
    if not isinstance(pages, list) or not pages:
        raise SystemExit(f"::error::the list {path} has an unexpected shape")
    return pages


def parse_branch(item: Any) -> Branch:
    """Return the branch described by a branch object, or stop when it is malformed."""
    commit = item.get("commit") if isinstance(item, dict) else None
    sha = commit.get("sha") if isinstance(commit, dict) else None
    name = item.get("name") if isinstance(item, dict) else None
    protected = item.get("protected") if isinstance(item, dict) else None
    if not isinstance(name, str) or not name or not isinstance(sha, str) or not SHA.fullmatch(sha) or not isinstance(protected, bool):
        raise SystemExit(f"::error::a branch has an unexpected shape: {item!r}")
    return Branch(name, sha, protected)


def list_refs(path: str) -> list[dict[str, Any]]:
    """Return the items of a branch or tag list read twice, so a deletion during paging cannot hide one."""
    items: list[dict[str, Any]] = []
    for _ in range(2):
        for page in list_pages(path):
            if not isinstance(page, list):
                raise SystemExit(f"::error::the list {path} has an unexpected page")
            for item in page:
                if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"]:
                    raise SystemExit(f"::error::the list {path} has a malformed item: {item!r}")
                items.append(item)
    return items


def list_runs(path: str) -> list[dict[str, Any]]:
    """Return every run of a workflow without duplicates, or stop when the list looks incomplete."""
    pages = list_pages(path)
    unique: dict[int, dict[str, Any]] = {}
    for page in pages:
        if not isinstance(page, dict) or not isinstance(page.get("workflow_runs"), list):
            raise SystemExit("::error::the run list has an unexpected shape")
        integer(page.get("total_count"), "total_count")
        for item in page["workflow_runs"]:
            if not isinstance(item, dict):
                raise SystemExit(f"::error::a listed run must be an object, found {item!r}")
            unique[integer(item.get("id"), "run id")] = item
    # shortcut: reads every run, one request per 100; use created windows if a workflow nears 40,000 runs
    if len(unique) < pages[0]["total_count"]:
        raise SystemExit(f"::error::the run list is incomplete: {len(unique)} of {pages[0]['total_count']}")
    return list(unique.values())


def select(
    runs: list[dict[str, Any]],
    workflow_id: int,
    repository: str,
    kept_names: set[str],
    tips: set[str],
    now: datetime,
    max_age: timedelta,
    all_branches: bool = False,
) -> list[Candidate]:
    """Return the runs to delete, oldest first, without a cap. Stops on any malformed run."""
    doomed: list[Candidate] = []
    for run in runs:
        head_repository = run.get("head_repository")
        branch = run.get("head_branch")
        if (
            run.get("workflow_id") != workflow_id
            or not isinstance(run.get("status"), str)
            or not isinstance(run.get("event"), str)
            or not isinstance(run.get("head_sha"), str)
            or not SHA.fullmatch(run["head_sha"])
            or not (branch is None or (isinstance(branch, str) and branch))
            or not (head_repository is None or (isinstance(head_repository, dict) and isinstance(head_repository.get("full_name"), str)))
        ):
            raise SystemExit(f"::error::run {run.get('id')!r} is malformed or belongs to another workflow")
        if run["status"] != "completed":
            continue
        finished = finished_at(run)
        in_scope = (
            run["event"] in EVENTS
            and head_repository is not None
            and head_repository["full_name"] == repository
            and branch is not None
            and branch not in kept_names
            and not RESERVED.fullmatch(branch)
        )
        if (all_branches or in_scope) and run["head_sha"] not in tips and now - finished > max_age:
            doomed.append(Candidate(finished, run["id"], branch))
    return sorted(doomed)


def parse_minutes(value: str) -> int:
    """Return value as minutes when it is 1 to 43200 in digits only, or stop with an error."""
    if not re.fullmatch(r"[0-9]{1,5}", value) or not 1 <= int(value) <= MAX_MINUTES:
        raise SystemExit(f"::error::older-than-minutes must be a whole number from 1 to {MAX_MINUTES}, found {value!r}")
    return int(value)


def main(argv: list[str], now: datetime | None = None) -> int:
    """Delete (or list) the selected runs and return the exit code."""
    parser = argparse.ArgumentParser(description="Delete old completed feature-branch runs of one workflow.")
    parser.add_argument("--repository", required=True)
    parser.add_argument("--workflow-file", required=True)
    parser.add_argument("--older-than-minutes", required=True)
    parser.add_argument("--dry-run", required=True, choices=("true", "false"))
    parser.add_argument("--all-branches", default="false", choices=("true", "false"))
    args = parser.parse_args(argv)
    if not REPOSITORY.fullmatch(args.repository) or not WORKFLOW_FILE.fullmatch(args.workflow_file):
        raise SystemExit("::error::invalid --repository or --workflow-file")
    max_age = timedelta(minutes=parse_minutes(args.older_than_minutes))
    now = now or datetime.now(timezone.utc)
    base = f"repos/{args.repository}"

    repository = gh_json(["api", "--method", "GET", base])
    default_branch = repository.get("default_branch") if isinstance(repository, dict) else None
    if not isinstance(default_branch, str) or not default_branch:
        raise SystemExit("::error::the repository has no default_branch")
    workflow = gh_json(["api", "--method", "GET", f"{base}/actions/workflows/{args.workflow_file}"])
    if not isinstance(workflow, dict) or workflow.get("path") != f".github/workflows/{args.workflow_file}":
        raise SystemExit("::error::the workflow has an unexpected shape or path")
    workflow_id = integer(workflow.get("id"), "workflow id")

    runs = list_runs(f"{base}/actions/workflows/{workflow_id}/runs")
    branches = [parse_branch(item) for item in list_refs(f"{base}/branches")]
    tags = list_refs(f"{base}/tags")
    if default_branch not in {branch.name for branch in branches}:
        raise SystemExit("::error::the branch list is empty or lacks the default branch")
    kept_names = {default_branch} | {b.name for b in branches if b.protected} | {tag["name"] for tag in tags}
    tips = {branch.sha for branch in branches}
    all_branches = args.all_branches == "true"
    candidates = select(runs, workflow_id, args.repository, kept_names, tips, now, max_age, all_branches)

    # The single-branch endpoint is the one that reports ruleset protection.
    for name in sorted({c.branch for c in candidates} & {branch.name for branch in branches}):
        found = parse_branch(gh_json(["api", "--method", "GET", f"{base}/branches/{urllib.parse.quote(name, safe='')}"]))
        if found.name != name:
            raise SystemExit(f"::error::branch {name!r} came back as {found.name!r}")
        tips.add(found.sha)
        if found.protected:
            kept_names.add(name)
    eligible = select(runs, workflow_id, args.repository, kept_names, tips, now, max_age, all_branches)

    chosen = eligible[:MAX_DELETIONS]
    done = 0
    for candidate in chosen:
        if args.dry_run == "true":
            print(f"Would delete run {candidate.run_id} (branch {candidate.branch!r}, finished {candidate.finished:%Y-%m-%dT%H:%M:%SZ})")
            done += 1
            continue
        fresh = gh_json(["api", "--method", "GET", f"{base}/actions/runs/{candidate.run_id}"])
        if not isinstance(fresh, dict) or fresh.get("id") != candidate.run_id:
            raise SystemExit(f"::error::run {candidate.run_id} came back with an unexpected shape")
        if fresh.get("status") != "completed" or finished_at(fresh) != candidate.finished:
            print(f"Skipped run {candidate.run_id}: it changed")
            continue
        output = gh(["api", "--method", "DELETE", f"{base}/actions/runs/{candidate.run_id}"])
        if output.strip():
            raise SystemExit(f"::error::unexpected response when deleting run {candidate.run_id}")
        print(f"Deleted run {candidate.run_id} (branch {candidate.branch!r})")
        done += 1
        time.sleep(1)
    verb = "Would delete" if args.dry_run == "true" else "Deleted"
    print(f"{verb} {done} run(s); {len(eligible)} eligible of {len(runs)} listed.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
