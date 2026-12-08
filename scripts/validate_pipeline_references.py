"""Validate GitHub Actions references and tracked JSON files.

Every uses key is read from parsed YAML and must be pinned to a full SHA or a
digest. The one exception is a job-level call of a reusable workflow of this
repository at exactly @main, in the first document of a file under
.github/workflows or .github/boilerplate (guide section 8).
Local actions that a checked file uses are checked too, wherever they are stored.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import yaml

SHA_PATTERN = re.compile(r"^[0-9a-f]{40}$")
DOCKER_DIGEST_PATTERN = re.compile(r"^docker://.+@sha256:[0-9a-f]{64}$")
CENTRAL_REPOSITORY = "khairulrezz4/my-devsecops-project"
# Accepted exception, guide section 8.
CENTRAL_MAIN_PATTERN = re.compile(re.escape(CENTRAL_REPOSITORY) + r"/\.github/workflows/[A-Za-z0-9_-]+\.yml@main")
WORKFLOW_SUFFIXES = (".yml", ".yaml")
ACTION_FILES = ("action.yml", "action.yaml")
CENTRAL_MAIN_DIRECTORIES = {(".github", "workflows"), (".github", "boilerplate")}


def tracked_files(pattern: str) -> list[Path]:
    # -z: otherwise git quotes unusual names, and a quoted path matches no file.
    result = subprocess.run(
        ["git", "ls-files", "-z", "--", pattern],
        check=True,
        capture_output=True,
    )
    # Only files deleted from the working tree and broken symlinks do not exist.
    return [path for name in os.fsdecode(result.stdout).split("\0") if name and (path := Path(name)).exists()]


def shown(path: Path) -> str:
    """Return the path for a message; escaped, so a file name cannot start a new log line."""
    return repr(path.as_posix())[1:-1]


def validate_json() -> None:
    failures: list[str] = []
    for path in tracked_files(".github/*.json"):
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            failures.append(f"{shown(path)}: invalid JSON ({error})")
    if failures:
        raise SystemExit("\n".join(failures))
    print("JSON validation passed.")


def verify_commit(repository: str, commit: str) -> None:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "pipeline-validator"}
    if token := os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"

    def get_object(object_type: str) -> dict:
        url = f"https://api.github.com/repos/{repository}/git/{object_type}/{commit}"
        request = Request(url, headers=headers)
        with urlopen(request, timeout=15) as response:
            if response.status != 200:
                raise SystemExit(f"{repository}@{commit}: GitHub returned HTTP {response.status}")
            return json.load(response)

    try:
        get_object("commits")
    except HTTPError as error:
        if error.code not in (404, 422):
            raise SystemExit(f"{repository}@{commit}: commit could not be verified ({error})") from error
        try:
            tag = get_object("tags")
        except (HTTPError, URLError, TimeoutError) as tag_error:
            raise SystemExit(f"{repository}@{commit}: commit or annotated tag could not be verified ({tag_error})") from tag_error
        if tag.get("object", {}).get("type") != "commit":
            raise SystemExit(f"{repository}@{commit}: reference does not resolve to a commit")
    except (URLError, TimeoutError) as error:
        raise SystemExit(f"{repository}@{commit}: commit could not be verified ({error})") from error


def check_target(target: str) -> str | None:
    """Return why a remote reference is not immutably pinned, or None."""
    if re.search(r"""[\s#"']""", target):
        return "reference contains whitespace, a quote, or #"
    if target.startswith("docker://"):
        return None if DOCKER_DIGEST_PATTERN.fullmatch(target) else "image is not pinned to a digest"
    repository_path, separator, commit = target.partition("@")
    if not separator:
        return "reference is missing a commit SHA"
    if len(repository_path.split("/")) < 2 or not SHA_PATTERN.fullmatch(commit):
        return "reference is not pinned to a full 40-character SHA"
    return None


def check_local(target: str) -> str | None:
    """Return why a ./ or $/ (same repository, running commit) reference is invalid, or None."""
    if "@" in target:
        return "local action/workflow must not include a ref"
    if not Path(target.removeprefix("$/")).exists():
        return "local action/workflow does not exist"
    return None


def local_action_files(target: str) -> list[Path]:
    """Return the metadata files of a local action; none for a workflow or a Dockerfile-only action."""
    # normpath gives each file one name, so it is checked once and by its real folder.
    folder = Path(os.path.normpath(target.removeprefix("$/")))
    return [path for name in ACTION_FILES if (path := folder / name).is_file()]


def is_central_main(target: str) -> bool:
    """Return whether target is a reusable workflow of the central repository at exactly @main."""
    return CENTRAL_MAIN_PATTERN.fullmatch(target) is not None


def uses_references(text: str) -> list[tuple[int, str, bool]]:
    """Return (line, value, is a job-level call) for every uses key, however it is written.

    Raises yaml.YAMLError when the text does not parse. A list value is returned as "".
    Only the first document can hold job-level calls; later documents are all non-job places.
    """
    found: set[tuple[int, str, bool]] = set()
    # An aliased node can be both a job and a step, so a visit is a node and its place.
    seen: set[tuple[yaml.Node, str]] = set()
    stack = [(node, "root" if index == 0 else "") for index, node in enumerate(yaml.compose_all(text, Loader=yaml.SafeLoader))]
    while stack:
        node, place = stack.pop()
        if (node, place) in seen:
            continue
        seen.add((node, place))
        if isinstance(node, yaml.SequenceNode):
            stack += [(item, "") for item in node.value]
        elif isinstance(node, yaml.MappingNode):
            for key, value in node.value:
                # A mapping is not a reference, for example a workflow input named uses.
                if key.value == "uses" and not isinstance(value, yaml.MappingNode):
                    target = value.value if isinstance(value, yaml.ScalarNode) else ""
                    found.add((key.start_mark.line + 1, target, place == "job"))
                if place == "root" and key.value == "jobs":
                    child = "jobs"
                else:
                    child = "job" if place == "jobs" else ""
                stack += [(key, ""), (value, child)]
    return sorted(found)


def validate_references() -> None:
    references: set[tuple[str, str]] = set()
    failures: list[str] = []
    workflow_files = [
        path
        for path in tracked_files("*")
        if path.suffix in WORKFLOW_SUFFIXES
        and (".github" in path.parts or "test" in path.parts)
    ]

    for path in workflow_files:
        text = path.read_text(encoding="utf-8")
        try:
            found = uses_references(text)
        except (yaml.YAMLError, RecursionError) as error:
            runnable = path.parts[0] == ".github" or path.name in ACTION_FILES
            if runnable or "uses:" in text:
                failures.append(f"{shown(path)}: invalid YAML ({' '.join(str(error).split())})")
            else:
                print(f"::notice::{shown(path)}: not valid YAML and has no uses:, skipped")
            continue
        for line_number, target, job_call in found:
            if target.startswith(("./", "$/")):
                if reason := check_local(target):
                    failures.append(f"{shown(path)}:{line_number}: {reason}: {target!r}")
                else:
                    # This loop also visits the files added here, so nested local actions are followed.
                    workflow_files += [file for file in local_action_files(target) if file not in workflow_files]
                continue
            if job_call and is_central_main(target) and path.parts[:2] in CENTRAL_MAIN_DIRECTORIES:
                continue
            if reason := check_target(target):
                failures.append(f"{shown(path)}:{line_number}: {reason}: {target!r}")
                continue
            if target.startswith("docker://"):
                continue
            repository_path, commit = target.split("@", 1)
            references.add(("/".join(repository_path.split("/")[:2]), commit))

    if failures:
        raise SystemExit("\n".join(failures))
    for repository, commit in sorted(references):
        verify_commit(repository, commit)
    print(f"Verified {len(references)} immutable action/workflow commit reference(s).")


def main() -> int:
    validate_json()
    validate_references()
    return 0


if __name__ == "__main__":
    sys.exit(main())
