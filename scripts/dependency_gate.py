"""Fail when OSV-Scanner JSON output holds vulnerabilities at or above a severity."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Lowest CVSS score of each GitHub severity label.
LEVELS = {"low": 0.1, "moderate": 4.0, "high": 7.0, "critical": 9.0}


def label_score(vulnerability: dict) -> float | None:
    """Return the lowest score of an advisory's severity label, if it has one."""
    label = str(vulnerability.get("database_specific", {}).get("severity", "")).lower()
    return LEVELS.get(label)


def group_score(group: dict, vulnerabilities: dict[str, dict]) -> float | None:
    """Return the group's CVSS score, else its highest advisory label, else None."""
    try:
        return float(group.get("max_severity") or "")
    except ValueError:
        pass
    labels = [
        score
        for vid in group.get("ids", [])
        if vid in vulnerabilities and (score := label_score(vulnerabilities[vid])) is not None
    ]
    return max(labels) if labels else None


def findings(document: dict) -> list[dict]:
    """Return one finding per vulnerability group and package."""
    found = []
    for result in document.get("results") or []:
        for entry in result.get("packages") or []:
            package = entry.get("package", {})
            name = f"{package.get('ecosystem')}/{package.get('name')}@{package.get('version')}"
            vulnerabilities = {v.get("id"): v for v in entry.get("vulnerabilities") or []}
            for group in entry.get("groups") or []:
                found.append(
                    {
                        "package": name,
                        "ids": group.get("ids", []),
                        "severity": group_score(group, vulnerabilities),
                    }
                )
    return found


def blocking(items: list[dict], threshold: float) -> list[dict]:
    """Return findings at or above the threshold; unknown severity blocks."""
    return [i for i in items if i["severity"] is None or i["severity"] >= threshold]


def main(argv: list[str] | None = None) -> int:
    """Return 0 when the gate passes or reports only, and 1 when it fails."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("--threshold", choices=sorted(LEVELS), default="high")
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args(argv)
    try:
        document = json.loads(args.results.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"::error::OSV-Scanner results cannot be read; the gate cannot be evaluated: {error}")
        return 1
    found = blocking(findings(document), LEVELS[args.threshold])
    for item in found:
        severity = "unknown" if item["severity"] is None else item["severity"]
        print(f"{item['package']} {','.join(item['ids'])} severity={severity}")
    if found and args.report_only:
        print(f"::warning::{len(found)} dependency vulnerability(ies) at or above {args.threshold} (report only).")
        return 0
    if found:
        print(f"::error::{len(found)} blocking dependency vulnerability(ies).")
        return 1
    print("Dependency severity gate passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
