"""Print the deployment environment that .github/pipeline/deployment-targets.json maps to a git ref.

Usage: python scripts/resolve_deploy_target.py <ref>

Prints the environment name, or nothing when no target matches. Fails on a
malformed or ambiguous mapping. Run from the application repository root.
"""

from __future__ import annotations

import re
import sys

from validate_pipeline_config import DEPLOYMENT_TARGETS, load

ENVIRONMENT = re.compile(r"[A-Za-z0-9._/-]{1,255}")
PATTERN = re.compile(r"(?!refs/)(?!.*\*\*)[A-Za-z0-9._/*-]+")
KINDS = (("branchPatterns", "refs/heads/"), ("tagPatterns", "refs/tags/"))


def matches(prefix: str, pattern: str, ref: str) -> bool:
    """Return True when ref equals prefix + pattern, where * matches anything except /."""
    expression = re.escape(prefix) + "[^/]*".join(map(re.escape, pattern.split("*")))
    return re.fullmatch(expression, ref) is not None


def resolve(targets: list, ref: str) -> str:
    """Validate every target, then return the one matching environment or an empty string."""
    found: list[str] = []
    for index, target in enumerate(targets):
        if not isinstance(target, dict):
            raise SystemExit(f"::error::deployment target {index} must be an object, found {target!r}")
        environment = target.get("environment")
        if not isinstance(environment, str) or not ENVIRONMENT.fullmatch(environment):
            raise SystemExit(f"::error::deployment target {index} has an invalid environment: {environment!r}")
        hit = False
        for key, prefix in KINDS:
            patterns = target.get(key, [])
            if not isinstance(patterns, list):
                raise SystemExit(f"::error::{key} of environment {environment!r} must be a list, found {patterns!r}")
            for pattern in patterns:
                if not isinstance(pattern, str) or not PATTERN.fullmatch(pattern):
                    raise SystemExit(f"::error::invalid {key} entry for environment {environment!r}: {pattern!r}")
                hit = hit or matches(prefix, pattern, ref)
        if hit:
            found.append(environment)
    if len(found) > 1:
        raise SystemExit(f"::error::ref {ref!r} matches more than one deployment target: {found!r}")
    return found[0] if found else ""


def main(argv: list[str]) -> int:
    """Print the environment for the single ref argument and return the exit code."""
    if len(argv) != 1:
        print("usage: python scripts/resolve_deploy_target.py <ref>", file=sys.stderr)
        return 2
    try:
        targets = load(DEPLOYMENT_TARGETS, "targets")
    except SystemExit as error:
        raise SystemExit(f"::error::{error}") from error
    sys.stdout.write(resolve(targets, argv[0]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
