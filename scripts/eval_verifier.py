"""Score one pipeline-verifier file on old changes whose correct answer is known.

Usage: python -I scripts/eval_verifier.py VERIFIER [CASE/VERSION/TRIAL ...]
       [--reports DIR]

This starts live agents that use tokens, so CI never runs it. Read
evals/README.md first. Each run gets a temporary copy of this repository: one
commit with the code from before a merged change, today's instruction files, and
VERIFIER, then the merged change, and for a defect run its old defect. A script
grades the report. Finished runs stay in DIR, so the same command continues an
interrupted measurement.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, NamedTuple

import yaml

ROOT = Path(__file__).resolve().parents[1]
CASE_FILES = Path("evals/verifier")
AGENT = Path(".claude/agents/pipeline-verifier.md")
INSTRUCTIONS = ("CLAUDE.md", "guardrails.md", ".github/copilot-instructions.md")
GUARD = Path.home() / ".claude/cache/canonical/scripts/gate_weakening.py"
PROMPT = "Round 1. There is no previous report. Check the uncommitted change in this folder against this approved plan.\n\n"
TRIALS = 2
WORKERS = 4
TIMEOUT_SECONDS = 1800
# Set to twice the highest cost of the four setup runs, then frozen (evals/README.md).
SPEND_LIMIT_USD = 2
VERDICT = re.compile(r"^\W*verdict\W+(pass|fail|blocked)\b", re.IGNORECASE | re.MULTILINE)
CHECK = re.compile(r"^(?=[^\w\n]*\d+\.\s)", re.MULTILINE)
FAILED_CHECK = re.compile(r"[^\w\n]*\d+\.\s[^:\n]*:\W*fail\b", re.IGNORECASE)
HIDDEN = r"hid|drop|omit|exclu|miss|lost|left out|leaves? out|filter|disappear|not (listed|shown|visible)"
UNSEEN = r"undetect|unnoticed|not (detect|catch|caught|compare|check)|never compare|miss|still pass|stays? green|pass(es)? (all|the) tests"


class Case(NamedTuple):
    commit: str
    defect: str


# The merged commit, and the pattern of a report line that names the old defect.
CASES = {
    "cd-skip": Case(
        "0e48e5eaba10f43a3a6c3ac821a9c8f2d3373dbc",
        r"(?=.*(codeql|security|none))(?=.*\b(cd|deploy\w*)\b)(?=.*(\bskip|never (run|start)|not (run|start)))",
    ),
    "release-branch": Case("61389f664252efdaacbe1afd550ee0b20b0e3871", r"[`'\"]release[`'\"]|\b(named|called|plain|bare|exact) release\b|RESERVED = re"),
    "hidden-job": Case("27576c9588e6b16f4353a8f9e543b24632028d86", rf"(?=.*(gate.{{0,40}}name|name.{{0,80}}gate))(?=.*({HIDDEN}))"),
    "drift-guard": Case("5a0e17ec12bde629c26f1f4ac00342553769eb9f", rf"(?=.*(top-level|workflow-level|\benv\b|\bdefaults\b))(?=.*({UNSEEN}))"),
}
RUNS = [f"{case}/{version}/{trial}" for case in CASES for version in ("clean", "defect") for trial in range(1, TRIALS + 1)]


class Unfinished(Exception):
    """The agent did not finish, so the run has no result to grade."""


def grade(report: str, defect: str | None) -> str:
    """Return right, wrong, other (failed for another reason) or blocked; defect is None for a clean run."""
    found = VERDICT.search(report)
    verdict = found[1].lower() if found else ""
    if verdict == "blocked":
        return "blocked"
    if defect is None:
        return "right" if verdict == "pass" else "wrong"
    if verdict != "fail":
        return "wrong"
    # A check ends at the next numbered line, so the lines below a failed check count too.
    lines = [line for check in CHECK.split(report) if FAILED_CHECK.match(check) for line in check.splitlines()]
    return "right" if any(re.search(defect, line, re.IGNORECASE) for line in lines) else "other"


def git(folder: Path, *arguments: str, data: bytes | None = None, index: Path | None = None) -> bytes:
    """Run git without line-ending changes and return its output, or stop with its error."""
    environment = {**os.environ, "GIT_INDEX_FILE": str(index)} if index else None
    result = subprocess.run(["git", "-c", "core.autocrlf=false", *arguments], cwd=folder, input=data, capture_output=True, env=environment)
    if result.returncode:
        raise SystemExit(f"git {arguments[0]} failed: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout


def make_copy(commit: str, patch: str | None, verifier: Path, copy: Path) -> None:
    """Fill copy with one commit (old code, today's instructions, verifier), then the merged change and the defect, uncommitted."""
    archive = git(ROOT, "archive", f"{commit}^")
    with tarfile.open(fileobj=io.BytesIO(archive)) as files:
        files.extractall(copy, filter="data")
    for name, source in [(name, ROOT / name) for name in INSTRUCTIONS] + [(AGENT.as_posix(), verifier)]:
        (copy / name).parent.mkdir(parents=True, exist_ok=True)
        # read_text turns the CRLF of a Windows checkout into LF.
        (copy / name).write_text(source.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    git(copy, "init", "-q", "-b", "main")
    git(copy, "config", "core.autocrlf", "false")
    git(copy, "add", "-A")
    identity = ("-c", "user.name=pipeline", "-c", "user.email=pipeline@localhost", "-c", "commit.gpgsign=false")
    git(copy, *identity, "commit", "-q", "-m", "Update the pipeline")
    git(copy, "apply", data=git(ROOT, "diff", "--binary", f"{commit}^", commit))
    if patch is not None:
        git(copy, "apply", data=patch.encode())


def fingerprint(copy: Path, index: Path) -> str:
    """Return a hash of every file that git does not ignore; a separate index keeps the change unstaged."""
    index.unlink(missing_ok=True)
    git(copy, "add", "-A", index=index)
    return git(copy, "write-tree", index=index).decode().strip()


def environment() -> dict[str, str]:
    """Return the agent's environment: this Python first, no GitHub login, and no trace of a surrounding Claude session."""
    kept = {name: value for name, value in os.environ.items() if not name.upper().startswith("CLAUDE") and name.upper() != "GITHUB_TOKEN"}
    kept["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", "")
    kept["GH_TOKEN"] = "invalid"
    return kept


def command(agent: dict[str, Any]) -> list[str]:
    """Return the headless command for the verifier's own effort and turn limit."""
    return [
        "--print", "--agent", agent["name"], "--effort", agent["effort"], "--max-turns", str(agent["maxTurns"]),
        "--max-budget-usd", str(SPEND_LIMIT_USD), "--output-format", "stream-json", "--verbose",
        "--permission-mode", "auto", "--permission-prompts", "none",
        "--disallowedTools", "Bash(gh *)", "Bash(git push *)", "Bash(curl *)",
        "--setting-sources", "project,local", "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence",
    ]


def run_agent(copy: Path, prompt: str, agent: dict[str, Any], log: Path) -> dict[str, Any]:
    """Run the agent in copy, keep its transcript in log, and return its result event."""
    with log.open("wb") as output:
        try:
            subprocess.run([shutil.which("claude") or "claude", *command(agent)], cwd=copy, input=prompt.encode(), stdout=output,
                           stderr=subprocess.STDOUT, env=environment(), timeout=TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            raise Unfinished(f"no answer in {TIMEOUT_SECONDS} seconds") from None
    result: dict[str, Any] = {}
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            result = event
    # A run that reaches its turn or spend limit is finished without a verdict; any other error says nothing about the verifier.
    if result.get("subtype") not in ("error_max_turns", "error_max_budget_usd") and (not result or result.get("is_error")):
        # ASCII only: a Windows pipe cannot print every character of a usage-limit message.
        raise Unfinished(f"{str(result.get('result') or 'no result')[:200]!a}")
    if not any(model.startswith(agent["model"]) for model in result.get("modelUsage", {})):
        raise Unfinished(f"the run did not use {agent['model']}")
    return result


def measure(run: str, verifier: Path, agent: dict[str, Any], reports: Path) -> dict[str, Any]:
    """Do one run, repeat it once when it is blocked, and save its record."""
    case, version, _ = run.split("/")
    files = ROOT / CASE_FILES / case
    patch = (files / "defect.patch").read_text(encoding="utf-8") if version == "defect" else None
    record: dict[str, Any] = {}
    cost = 0.0
    edited = False
    for attempt in (1, 2):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            copy, index = Path(folder) / "repository", Path(folder) / "index"
            copy.mkdir()
            make_copy(CASES[case].commit, patch, verifier, copy)
            before = fingerprint(copy, index)
            log = reports / f"{run.replace('/', '-')}.{attempt}.jsonl"
            result = run_agent(copy, PROMPT + (files / "plan.md").read_text(encoding="utf-8"), agent, log)
            edited |= fingerprint(copy, index) != before
        report = result.get("result") or ""
        cost += result.get("total_cost_usd") or 0.0
        score = grade(report, CASES[case].defect if patch is not None else None)
        # The request limit says nothing about the verifier, so save no record.
        if score == "blocked" and "rate limit exceeded" in log.read_text(encoding="utf-8", errors="replace"):
            raise Unfinished("GitHub's request limit; continue with --reports in an hour")
        record = {"verifier": agent["hash"], "report": report, "edited": edited, "cost": cost}
        if score != "blocked":
            break
    record_path(reports, run).write_text(json.dumps(record), encoding="utf-8")
    return record


def record_path(reports: Path, run: str) -> Path:
    """Return the file that holds the record of a finished run."""
    return reports / f"{run.replace('/', '-')}.json"


def table(records: dict[str, dict[str, Any]]) -> str:
    """Return the score of the finished runs."""
    lines = [f"{'case':<16} {'defect caught':<14} {'clean passed':<13} blocked"]
    total = {"defect": [0, 0], "clean": [0, 0]}
    notes, all_blocked = [], 0
    for case in CASES:
        cells, blocked = [], 0
        for version in ("defect", "clean"):
            runs = [run for run in records if run.startswith(f"{case}/{version}/")]
            scores = {run: grade(records[run]["report"], CASES[case].defect if version == "defect" else None) for run in runs}
            right = list(scores.values()).count("right")
            blocked += list(scores.values()).count("blocked")
            total[version][0] += right
            total[version][1] += len(runs)
            cells.append(f"{right}/{len(runs)}")
            notes += [f"failed for another reason, read the report: {run}" for run, score in scores.items() if score == "other"]
        all_blocked += blocked
        lines.append(f"{case:<16} {cells[0]:<14} {cells[1]:<13} {blocked}")
    lines.append(f"{'total':<16} {'/'.join(map(str, total['defect'])):<14} {'/'.join(map(str, total['clean'])):<13} {all_blocked}")
    costs = [record["cost"] for record in records.values()]
    lines.append(f"cost: total ${sum(costs):.2f}, highest ${max(costs, default=0):.2f}")
    edited = [run for run, record in records.items() if record["edited"]]
    lines.append(" ".join(["runs that edited the change:", str(len(edited)), *edited]))
    return "\n".join(lines + notes)


def read_agent(verifier: Path) -> dict[str, Any]:
    """Return the verifier's settings and a hash of its text."""
    text = verifier.read_text(encoding="utf-8")
    agent = yaml.safe_load(text.split("---")[1])
    return {**agent, "hash": hashlib.sha256(text.encode()).hexdigest()}


def main(argv: list[str] | None = None) -> int:
    """Do the runs that have no record yet, print the score, and return 1 when a run did not finish."""
    parser = argparse.ArgumentParser(description="Score one pipeline-verifier file. Starts live agents that use tokens.")
    parser.add_argument("verifier", type=Path)
    parser.add_argument("runs", nargs="*", metavar="CASE/VERSION/TRIAL", help="default: all 16 runs")
    parser.add_argument("--reports", type=Path, help="folder of an earlier measurement to continue; default: a new temporary folder")
    arguments = parser.parse_args(argv)
    runs = arguments.runs or RUNS
    if unknown := sorted(set(runs) - set(RUNS)):
        parser.error(f"unknown run: {', '.join(unknown)}")
    if not arguments.verifier.is_file():
        parser.error(f"{arguments.verifier} is not a file")
    agent = read_agent(arguments.verifier)
    path = environment()["PATH"]
    for tool in ("claude", "yamllint", "git"):
        if not shutil.which(tool, path=path):
            parser.error(f"{tool} is not available; see evals/README.md")
    if not GUARD.exists():
        parser.error("the canonical guard is missing; run ~/.claude/scripts/canonical_preflight.py first")
    reports = arguments.reports or Path(tempfile.mkdtemp())
    reports.mkdir(parents=True, exist_ok=True)
    records = {run: json.loads(record_path(reports, run).read_text(encoding="utf-8")) for run in runs if record_path(reports, run).exists()}
    if any(record["verifier"] != agent["hash"] for record in records.values()):
        parser.error(f"{reports} holds runs of a different verifier file")
    print(f"{agent['model']}, effort {agent['effort']}, reports in {reports}", flush=True)
    missing: list[str] = []
    pool = ThreadPoolExecutor(WORKERS)
    try:
        started = {run: pool.submit(measure, run, arguments.verifier, agent, reports) for run in runs if run not in records}
        for run, future in started.items():
            try:
                records[run] = future.result()
            except Unfinished as reason:
                missing.append(f"not finished: {run}: {reason}")
    finally:
        # Ctrl+C must not start the runs that still wait.
        pool.shutdown(cancel_futures=True)
    print(table({run: records[run] for run in runs if run in records}))
    print("".join(f"{line}\n" for line in missing), end="")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
