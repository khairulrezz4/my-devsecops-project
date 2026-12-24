"""List added or removed lines that weaken a gate, in the working tree's changes against HEAD.

Usage: run `python -I gate_weakening.py` from the target repository. Untracked files count as
added. Prints `path:line: rule: text` per finding. Exit 0: none. Exit 1: findings. Exit 2: git failed.
The plan decides whether a finding is approved; raised thresholds and new secrets need a human read.

`gate_weakening.py hook` is a PreToolUse hook for Edit, Write and MultiEdit: when the lines a tool
call adds match a rule, it asks the user to approve the call instead of letting it run.
"""

import json
import logging
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

ADDED_RULES: dict[str, re.Pattern[str]] = {
    "continue-on-error": re.compile(r"continue-on-error:\s*true"),
    "or-true": re.compile(r"\|\|\s*(true|:)(\s|;|\)|$)"),
    "set-plus-e": re.compile(r"\bset\s+\+\w*e"),
    "nosec-noqa": re.compile(r"#\s*(nosec|noqa)\b", re.IGNORECASE),
    "lint-disable": re.compile(r"\b(yamllint|eslint|shellcheck|pylint|ruff)\b[\s:-]*disable", re.IGNORECASE),
    "no-verify": re.compile(r"--no-verify\b"),
    "unpinned-uses": re.compile(r"\buses:\s*['\"]?[^\s'\"@./][^\s'\"@]*@(?![0-9a-f]{40}\b)"),
    "write-permission": re.compile(r"^\s*[\w-]+:\s*write\b|\bwrite-all\b"),
    "skipped-test": re.compile(r"unittest\.skip|pytest\.mark\.skip|\.skipTest\(|\bxit\(|\.skip\("),
}
REMOVED_RULES: dict[str, re.Pattern[str]] = {
    "deleted-test": re.compile(r"^\s*(async\s+)?def\s+test_|^\s*class\s+Test"),
}
HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
MAX_TEXT = 120
PROSE = {".md", ".txt", ".rst"}

log = logging.getLogger(__name__)


def match(rules: dict[str, re.Pattern[str]], path: str, number: int, text: str) -> list[str]:
    """Return one finding per rule that matches the line; prose files never match."""
    if Path(path).suffix.lower() in PROSE:
        return []
    return [f"{path}:{number}: {name}: {text.strip()[:MAX_TEXT]}" for name, rule in rules.items() if rule.search(text)]


def scan_diff(diff: str) -> list[str]:
    """Scan a `git diff -U0` text: added lines against ADDED_RULES, removed lines against REMOVED_RULES."""
    findings: list[str] = []
    path, old_path, old, new = "", "", 0, 0
    for line in diff.splitlines():
        if line.startswith("--- "):
            old_path = line[4:].removeprefix("a/")
        elif line.startswith("+++ "):
            path = old_path if line[4:] == "/dev/null" else line[4:].removeprefix("b/")
        elif hunk := HUNK.match(line):
            old, new = int(hunk.group(1)), int(hunk.group(2))
        elif line.startswith("+"):
            findings += match(ADDED_RULES, path, new, line[1:])
            new += 1
        elif line.startswith("-"):
            findings += match(REMOVED_RULES, path, old, line[1:])
            old += 1
    return findings


def scan_file(path: str, text: str) -> list[str]:
    """Scan every line of an untracked file as added."""
    return [f for number, line in enumerate(text.splitlines(), 1) for f in match(ADDED_RULES, path, number, line)]


def git(*args: str) -> str:
    """Run git with fixed arguments and return its stdout."""
    executable = shutil.which("git")
    if executable is None:
        raise FileNotFoundError("git not found on PATH")
    return subprocess.run([executable, *args], capture_output=True, text=True, encoding="utf-8", check=True).stdout


def added_lines(old: str, new: str) -> list[str]:
    """Return the lines of new that old does not already hold, counting repeats."""
    kept = Counter(old.splitlines())
    added = []
    for line in new.splitlines():
        if kept[line]:
            kept[line] -= 1
        else:
            added.append(line)
    return added


def hook_findings(event: dict) -> list[str]:
    """Return findings for the lines one Edit, Write or MultiEdit call adds."""
    tool_input = event["tool_input"]
    path = tool_input["file_path"]
    if Path(path).suffix.lower() in PROSE:
        return []  # Skip reading the old file; match() would drop every line anyway.
    if event["tool_name"] == "Write":
        target = Path(path)
        old = target.read_text(encoding="utf-8", errors="replace") if target.is_file() else ""
        pairs = [(old, tool_input["content"])]
    else:
        pairs = [(e["old_string"], e["new_string"]) for e in tool_input.get("edits", [tool_input])]
    return [f for old, new in pairs for line in added_lines(old, new) for f in match(ADDED_RULES, path, 0, line)]


def hook() -> int:
    """PreToolUse entry: ask for approval on findings or unreadable input, stay silent otherwise."""
    try:
        findings = hook_findings(json.load(sys.stdin))
    except (json.JSONDecodeError, KeyError, TypeError, AttributeError, OSError) as error:
        findings = [f"unreadable hook input: {type(error).__name__}"]
    if findings:
        reason = "This edit may weaken a gate. Approve only if the plan allows it:\n" + "\n".join(findings)
        decision = {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": reason}
        sys.stdout.write(json.dumps({"hookSpecificOutput": decision}))
    return 0


def main() -> int:
    """Scan tracked changes and untracked files in the current repository."""
    logging.basicConfig(stream=sys.stdout, format="%(message)s", level=logging.INFO)
    try:
        findings = scan_diff(git("diff", "-U0", "--no-color", "--no-ext-diff", "HEAD", "--"))
        for name in filter(None, git("ls-files", "--others", "--exclude-standard", "-z").split("\0")):
            try:
                findings += scan_file(name, Path(name).read_text(encoding="utf-8"))
            except UnicodeDecodeError:
                continue  # Binary file: nothing to match.
    except (OSError, subprocess.CalledProcessError) as error:
        log.error("blocked: git failed: %s", getattr(error, "stderr", "") or error)
        return 2
    for finding in findings:
        log.info(finding)
    log.info("%d finding(s)", len(findings))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(hook() if sys.argv[1:] == ["hook"] else main())
