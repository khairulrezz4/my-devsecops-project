"""Validate the shared build and deployment JSON configuration files."""

from __future__ import annotations

import json
import sys
from pathlib import Path

BUILD_LIST = Path(".github/pipeline/build-list.json")
DEPLOYMENT_TARGETS = Path(".github/pipeline/deployment-targets.json")


def load(path: Path, key: str) -> list:
    """Return the list stored under key in a version 1 configuration file."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SystemExit(f"{path}: cannot be read ({error})") from error
    if (
        not isinstance(document, dict)
        or document.get("version") != 1
        or not isinstance(document.get(key), list)
    ):
        raise SystemExit(f"{path}: invalid schema")
    return document[key]


def main() -> None:
    """Validate both configuration files relative to the working directory."""
    load(BUILD_LIST, "artifacts")
    targets = load(DEPLOYMENT_TARGETS, "targets")
    if any(not isinstance(t, dict) or not t.get("environment") for t in targets):
        raise SystemExit("Every deployment target requires an environment")
    print("Pipeline configuration validation passed.")


if __name__ == "__main__":
    sys.exit(main())
