"""PreToolUse hook for pipeline-executor: allow only the Bash commands its contract names.

Reads the hook JSON on stdin. Exit 0 allows the command. Exit 2 blocks it and tells the agent why on stderr.
Allowed: python, python3, date, git status, git diff. No chaining, pipes, redirects or substitution.
"""

import json
import shlex
import sys
from pathlib import PurePosixPath

ALLOWED = {"python", "python3", "date"}
ALLOWED_GIT = {"status", "diff"}
OPERATORS = set("();<>|&")


def reason(command: str) -> str | None:
    """Return why the command is blocked, or None when it is allowed."""
    if "`" in command or "$(" in command or "\n" in command:
        return "command substitution and multi-line commands are not allowed"
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        lexer.commenters = ""  # Bash keeps a mid-word '#'; shlex would hide the rest of the line.
        tokens = list(lexer)
    except ValueError as error:
        return f"cannot parse the command: {error}"
    if not tokens:
        return "empty command"
    if any(set(token) <= OPERATORS for token in tokens):
        return "chained, piped or redirected commands are not allowed"
    name = PurePosixPath(tokens[0].replace("\\", "/")).name.removesuffix(".exe")
    if name == "git":
        if len(tokens) > 1 and tokens[1] in ALLOWED_GIT and not any(t.startswith("--output") for t in tokens):
            return None
        return "only git status and git diff are allowed"
    if name in ALLOWED:
        return None
    return f"{name} is not allowed; allowed: python, date, git status, git diff"


def main() -> int:
    """Block the command unless the hook JSON names an allowed one; fail closed on bad input."""
    try:
        command = json.load(sys.stdin)["tool_input"]["command"]
        why = reason(command) if isinstance(command, str) else "command is not a string"
    except (json.JSONDecodeError, KeyError, TypeError) as error:
        why = f"unreadable hook input: {type(error).__name__}"
    if why is None:
        return 0
    sys.stderr.write(f"blocked by the pipeline-executor contract: {why}\n")
    return 2


if __name__ == "__main__":
    sys.exit(main())
