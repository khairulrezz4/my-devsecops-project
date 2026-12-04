"""Fail when CodeQL SARIF output holds findings at or above a severity."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from codeql_report import load_results


def blocking(results: list[dict], threshold: float) -> list[dict]:
    """Return unsuppressed findings that must block the pipeline."""
    return [
        item
        for item in results
        if not item["suppressed"]
        and (
            item["severity"] >= threshold
            if item["severity"] is not None
            else item["level"] == "error"
        )
    ]


def main(argv: list[str] | None = None) -> int:
    """Return 0 when the gate passes and 1 when it fails."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sarif_directory", type=Path)
    parser.add_argument("--threshold", type=float, default=7.0)
    args = parser.parse_args(argv)
    if not 0.0 <= args.threshold <= 10.0:
        parser.error("--threshold must be between 0 and 10")
    if not any(args.sarif_directory.rglob("*.sarif")):
        print("::error::No SARIF files found; the gate cannot be evaluated.")
        return 1
    found = blocking(load_results(args.sarif_directory), args.threshold)
    for item in found:
        print(f"{item['rule']!r} severity={item['severity']} at {item['location']!r}")
    if found:
        print(f"::error::{len(found)} blocking CodeQL finding(s).")
        return 1
    print("CodeQL severity gate passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
