"""Check an application repository's calls to the central DevSecOps workflows.

Usage: python scripts/check_caller.py <application-repository>

Run from the central repository root. Called workflows are read from git
history at the pinned SHA, which must be fetched locally. For @main, the script
fetches the current main from GitHub, which needs network access.
"""

from __future__ import annotations

import json
import subprocess
import sys
from functools import cache
from pathlib import Path

import yaml

from validate_pipeline_config import BUILD_LIST, DEPLOYMENT_TARGETS, load
from validate_pipeline_references import CENTRAL_REPOSITORY, SHA_PATTERN, check_target, is_central_main, uses_references

BOILERPLATE = Path(".github/boilerplate")
LEVELS = {"read": 1, "write": 2}
MANUAL_SETTINGS = """Settings this check cannot see; make them in GitHub:
- A branch ruleset requiring pull requests on protected branches.
- A protected environment with reviewers before deploy-enabled: true. With
  deploy-from-mapping: true, protect each environment in
  deployment-targets.json, and add a tag ruleset for v* tags.
- A code security license for CodeQL on a private repository."""


def normalize(path: str) -> str:
    """Return a repository-relative path without ./ or a trailing slash."""
    return str(path).strip().removeprefix("./").rstrip("/")


@cache
def central_main(central: Path) -> str | None:
    """Fetch main of the central repository and return its commit, or None on failure."""
    git = ["git", "-C", str(central)]
    url = f"https://github.com/{CENTRAL_REPOSITORY}.git"
    fetch = subprocess.run([*git, "fetch", "--quiet", "--no-tags", url, "refs/heads/main"], check=False)
    if fetch.returncode != 0:
        return None
    head = subprocess.run([*git, "rev-parse", "FETCH_HEAD"], capture_output=True, text=True, check=False)
    return head.stdout.strip() if head.returncode == 0 else None


def show(central: Path, commit: str, path: str) -> dict | None:
    """Return the YAML document at commit:path in the central repository, or None."""
    result = subprocess.run(
        ["git", "-C", str(central), "show", f"{commit}:{path}"],
        capture_output=True,
        text=True,
        check=False,
    )
    return yaml.safe_load(result.stdout) if result.returncode == 0 else None


def required_permissions(called: dict) -> dict[str, str]:
    """Return the strongest permission each job of a called workflow requests."""
    needed: dict[str, str] = {}
    for job in called.get("jobs", {}).values():
        for scope, level in (job.get("permissions") or {}).items():
            if LEVELS.get(level, 0) > LEVELS.get(needed.get(scope, ""), 0):
                needed[scope] = level
    return needed


def check_call(name: str, job: dict, central: Path) -> list[str]:
    """Return problems with one job that calls a central workflow."""
    target = job["uses"]
    path_part, _, commit = target.partition("@")
    workflow = path_part.removeprefix(f"{CENTRAL_REPOSITORY}/")
    if is_central_main(target):
        commit = central_main(central)
        if commit is None:
            return [f"job {name}: could not fetch main of {CENTRAL_REPOSITORY}; {workflow} was not checked"]
    elif not SHA_PATTERN.fullmatch(commit):
        return [f"job {name}: pin {workflow} to a full commit SHA, not '{commit}'"]
    called = show(central, commit, workflow)
    if called is None:
        return [f"job {name}: {workflow} not found at {commit}; fetch the central repository or fix the SHA"]
    errors: list[str] = []
    declared = called[True]["workflow_call"]
    inputs = declared.get("inputs") or {}
    passed = job.get("with") or {}
    errors += [f"job {name}: input '{key}' is not declared by {workflow} at {commit[:12]}" for key in passed if key not in inputs]
    errors += [
        f"job {name}: required input '{key}' is missing"
        for key, spec in inputs.items()
        if spec.get("required") and key not in passed
    ]
    secrets = job.get("secrets") or {}
    if secrets == "inherit":
        errors.append(f"job {name}: pass secrets explicitly, not 'inherit'")
    elif isinstance(secrets, dict):
        allowed = declared.get("secrets") or {}
        errors += [f"job {name}: secret '{key}' is not declared by {workflow}" for key in secrets if key not in allowed]
    granted = job.get("permissions") or {}
    needed = required_permissions(called)
    if granted != needed:
        errors.append(f"job {name}: permissions must be exactly {json.dumps(needed, sort_keys=True)}, found {json.dumps(granted, sort_keys=True)}")
    shared = [bool(passed.get(key)) for key in ("helm-chart-repository", "helm-chart-ref", "helm-values")]
    if any(shared) and not all(shared):
        errors.append(f"job {name}: helm-chart-repository, helm-chart-ref, and helm-values must be set together")
    helm = passed.get("deploy-type") == "helm"
    if helm:
        if passed.get("deploy-script"):
            errors.append(f"job {name}: deploy-type helm needs an empty deploy-script")
        required = ("helm-chart", "helm-release", "helm-namespace", "artifact-path", "image-context")
        errors += [f"job {name}: deploy-type helm needs {key}" for key in required if not passed.get(key)]
        if passed.get("image-from-artifact") is not True:
            errors.append(f"job {name}: deploy-type helm needs image-from-artifact: true")
    if passed.get("deploy-enabled") is True and passed.get("deploy-from-mapping") is True:
        if passed.get("deploy-environment") or not (helm or passed.get("deploy-script")):
            needs = "" if helm else "deploy-script and "
            errors.append(f"job {name}: deploy-from-mapping needs {needs}an empty deploy-environment")
    elif passed.get("deploy-enabled") is True and not (passed.get("deploy-environment") and (helm or passed.get("deploy-script"))):
        needs = "" if helm else " and deploy-script"
        errors.append(f"job {name}: deploy-enabled needs deploy-environment{needs}")
    return errors


def check_workflow(path: Path, central: Path) -> tuple[list[str], int, set[str]]:
    """Return problems in one application workflow, its central call count, and artifact paths."""
    text = path.read_text(encoding="utf-8")
    try:
        document = yaml.safe_load(text)
    except yaml.YAMLError as error:
        return [f"invalid YAML ({error})"], 0, set()
    if not isinstance(document, dict):
        return ["not a workflow"], 0, set()
    errors: list[str] = []
    on = document.get(True, document.get("on")) or {}
    if "pull_request_target" in on:
        errors.append("do not trigger on pull_request_target")
    if document.get("permissions") != {"contents": "read"}:
        errors.append("set workflow permissions to exactly {contents: read}")
    for number, target, job_call in uses_references(text):
        if target.startswith("./") or (job_call and is_central_main(target)):
            continue
        if reason := check_target(target):
            errors.append(f"line {number}: {reason}: {target!r}")
    calls = 0
    artifacts: set[str] = set()
    for name, job in (document.get("jobs") or {}).items():
        if isinstance(job, dict) and str(job.get("uses", "")).startswith(f"{CENTRAL_REPOSITORY}/"):
            calls += 1
            errors += check_call(name, job, central)
            if artifact := (job.get("with") or {}).get("artifact-path"):
                artifacts.add(normalize(artifact))
    return errors, calls, artifacts


def check_app(app: Path, central: Path = Path(".")) -> list[str]:
    """Return every onboarding problem for the application repository."""
    errors: list[str] = []
    calls = 0
    artifacts: set[str] = set()
    workflows = sorted((app / ".github/workflows").glob("*.y*ml"))
    for path in workflows:
        found, count, paths = check_workflow(path, central)
        calls += count
        artifacts |= paths
        errors += [f"{path.relative_to(app).as_posix()}: {message}" for message in found]
    if calls == 0:
        errors.append(f"no workflow calls {CENTRAL_REPOSITORY}; copy the .github folder of a stack in {BOILERPLATE.as_posix()}/")
    try:
        listed = {normalize(a.get("path", "")) for a in load(app / BUILD_LIST, "artifacts") if isinstance(a, dict)}
        errors += [f"{BUILD_LIST.as_posix()}: add an artifact with path '{a}' to match artifact-path" for a in sorted(artifacts - listed)]
        load(app / DEPLOYMENT_TARGETS, "targets")
    except SystemExit as error:
        errors.append(str(error))
    return errors


def main(argv: list[str]) -> int:
    """Print ::error:: lines and return 1 when the application is not onboarded correctly."""
    if len(argv) != 1:
        print("usage: python scripts/check_caller.py <application-repository>", file=sys.stderr)
        return 2
    errors = check_app(Path(argv[0]))
    for message in errors:
        print(f"::error::{message}")
    if errors:
        return 1
    print("Caller checks passed.")
    print(MANUAL_SETTINGS)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
