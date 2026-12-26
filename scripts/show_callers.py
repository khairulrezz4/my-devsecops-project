"""List the direct and transitive callers of a workflow or composite action.

Usage, from the repository root:
    python scripts/show_callers.py [<name or path>]

Without a name, every edge is listed, then each file or action without a caller.
Do not run it with python -I: that hides the import of the sibling script.

Limits: application repositories that call this one, and scripts/*.py run by
steps, are not shown (see section 1 of the mapping guide). The script only reads.
"""

from __future__ import annotations

import argparse
import posixpath
import sys
from pathlib import Path, PurePosixPath
from typing import NamedTuple

import yaml

from validate_pipeline_references import ACTION_FILES, CENTRAL_REPOSITORY, local_action_files, uses_references

LIMITS = (
    "Not shown: application repositories that call this one, and scripts/*.py "
    "run by steps (see section 1 of the mapping guide)."
)


class Edge(NamedTuple):
    """One uses: reference to a workflow or action of this repository."""

    file: str
    line: int
    job: str  # "" in a composite action
    reference: str  # as written, with its ref
    caller: str  # graph name of file
    callee: str
    dependents: tuple[str, ...]


def local_name(reference: str) -> str | None:
    """Return the path in this repository that a reference names, or None if it is external."""
    if reference.startswith(("./", "$/")):
        return posixpath.normpath(reference[2:] or ".")
    prefix = f"{CENTRAL_REPOSITORY}/"
    if reference.lower().startswith(prefix.lower()):
        return posixpath.normpath(reference[len(prefix) :].partition("@")[0])
    return None


def job_starts(text: str) -> list[tuple[int, str]]:
    """Return (line, ID) of each job."""
    root = yaml.compose(text, Loader=yaml.SafeLoader)
    if isinstance(root, yaml.MappingNode):
        for key, value in root.value:
            if key.value == "jobs" and isinstance(value, yaml.MappingNode):
                # shortcut: an aliased step is shown in the job that defines it, resolve aliases if workflows start to use anchors
                return [(job.start_mark.line + 1, job.value) for job, _ in value.value]
    return []


def job_needs(text: str) -> dict[str, set[str]]:
    """Return the jobs that each job needs directly."""
    document = yaml.safe_load(text)
    jobs = document.get("jobs") if isinstance(document, dict) else None
    needs: dict[str, set[str]] = {}
    for job, body in (jobs.items() if isinstance(jobs, dict) else ()):
        value = body.get("needs") if isinstance(body, dict) else None
        needs[job] = {value} if isinstance(value, str) else set(value or ())
    return needs


def dependents(job: str, needs: dict[str, set[str]]) -> tuple[str, ...]:
    """Return the jobs that need job, directly or transitively."""
    found = {job}
    while added := {other for other, wanted in needs.items() if other not in found and wanted & found}:
        found |= added
    return tuple(sorted(found - {job}))


def is_action_file(path: str) -> bool:
    """Return whether a POSIX path is action metadata; in .github/workflows that name is a workflow."""
    return posixpath.basename(path) in ACTION_FILES and posixpath.dirname(path) != ".github/workflows"


def read_graph() -> tuple[set[str], list[Edge]]:
    """Return the names of all workflows and actions, and the references between them."""
    files = sorted(
        path
        for path in Path(".github").rglob("*.y*ml")
        if path.parts[1] == "boilerplate"
        or path.name in ACTION_FILES
        or (path.parts[1] == "workflows" and len(path.parts) == 3)
    )
    if not files:
        raise SystemExit("no workflows found; run from the repository root")
    nodes: set[str] = set()
    edges: set[Edge] = set()
    # This loop also visits the files added inside it, so local actions stored elsewhere are followed.
    for path in files:
        file = path.as_posix()
        caller = path.parent.as_posix() if is_action_file(file) else file
        nodes.add(caller)
        try:
            text = path.read_text(encoding="utf-8")
            references = uses_references(text)
            starts = job_starts(text)
            needs = job_needs(text)
        except (yaml.YAMLError, RecursionError) as error:
            raise SystemExit(f"{file}: invalid YAML ({' '.join(str(error).split())})") from error
        for line, reference, _ in references:
            callee = local_name(reference)
            if callee is None:
                continue
            job = next((name for start, name in reversed(starts) if start <= line), "")
            nodes.add(callee)
            edges.add(Edge(file, line, job, reference, caller, callee, dependents(job, needs)))
            files += [action for action in local_action_files(callee) if action not in files]
    return nodes, sorted(edges)


def resolve(name: str, nodes: set[str]) -> str:
    """Return the one node that a path or short name means."""
    wanted = posixpath.normpath(name.replace("\\", "/").removeprefix("$/"))
    # A bare file name has no folder to stand for; it stays a short name.
    if is_action_file(wanted) and posixpath.dirname(wanted):
        wanted = posixpath.dirname(wanted)
    if wanted in nodes:
        return wanted
    matches = sorted(node for node in nodes if wanted in (PurePosixPath(node).name, PurePosixPath(node).stem))
    if not matches:
        raise SystemExit(f"no workflow or action named {name!r}; scripts and external actions are not in the graph")
    if len(matches) > 1:
        raise SystemExit(f"{name!r} is ambiguous, use one of these paths:\n" + "\n".join(matches))
    return matches[0]


def callers(target: str, edges: list[Edge]) -> list[Edge]:
    """Return every edge that leads to target, nearest first."""
    queue = [target]
    found: list[Edge] = []
    # The queue grows while it is read; each node is in it once, so a call cycle ends.
    for node in queue:
        for edge in edges:
            if edge.callee == node:
                found.append(edge)
                if edge.caller not in queue:
                    queue.append(edge.caller)
    return found


def describe(edge: Edge) -> str:
    """Return the output line of an edge."""
    job = f"job {edge.job} " if edge.job else ""
    needed = f"; jobs that need it: {', '.join(edge.dependents)}" if edge.dependents else ""
    return f"{edge.file}:{edge.line}: {job}uses {edge.reference}{needed}"


def main(argv: list[str]) -> int:
    """Print the callers of the target, or the whole graph."""
    parser = argparse.ArgumentParser(description=f"List the callers of a workflow or composite action. {LIMITS}")
    parser.add_argument("target", nargs="?", help="path or short name; omit to list every reference")
    target = parser.parse_args(argv).target
    nodes, edges = read_graph()
    if target is None:
        print("\n".join(describe(edge) for edge in edges))
        print("Without a caller:")
        print("\n".join(sorted(nodes - {edge.callee for edge in edges})))
    else:
        node = resolve(target, nodes)
        found = callers(node, edges)
        print(f"Callers of {node}")
        if found:
            print("Direct callers:")
            print("\n".join(describe(edge) for edge in found if edge.callee == node))
            print("Transitive callers:")
            print("\n".join(describe(edge) for edge in found if edge.callee != node) or "None.")
        else:
            print("No caller in this repository.")
    print(LIMITS)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
