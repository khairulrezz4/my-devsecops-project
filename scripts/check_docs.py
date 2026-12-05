"""Fail when CHANGELOG.md or the mapping guide breaks its required shape."""

from __future__ import annotations

import re
import sys
from datetime import datetime
from pathlib import Path

CHANGELOG = Path("CHANGELOG.md")
GUIDE = Path("GUIDE/DEVSECOPS/MAPPING-GUIDE.md")
HEADING = re.compile(r"^## (\d{2}-\d{2}-\d{4} \d{2}:\d{2}) MYT - \S.*$")
TABLE_PATH = re.compile(r"^\| `([^`]+)` \|")
MAPPED_PATTERNS = (".github/workflows/*", ".github/actions/*/*", "scripts/*")
MAPPED_SUFFIXES = {".yml", ".yaml", ".py"}


def check_changelog(text: str) -> list[str]:
    """Return format errors: headings, bullet counts, and newest-first order."""
    errors: list[str] = []
    entries: list[tuple[str, int]] = []
    for line in text.splitlines():
        if line.startswith("## "):
            entries.append((line, 0))
        elif line.startswith("- ") and entries:
            entries[-1] = (entries[-1][0], entries[-1][1] + 1)
    if not entries:
        return ["changelog has no entries"]
    previous: datetime | None = None
    for heading, bullets in entries:
        if not 1 <= bullets <= 5:
            errors.append(f"entry needs 1 to 5 bullets, found {bullets}: {heading}")
        match = HEADING.match(heading)
        try:
            stamp = datetime.strptime(match.group(1), "%d-%m-%Y %H:%M") if match else None
        except ValueError:
            stamp = None
        if stamp is None:
            errors.append(f"invalid heading, want '## DD-MM-YYYY HH:MM MYT - Title': {heading}")
            continue
        if previous and stamp > previous:
            errors.append(f"entry is not newest first: {heading}")
        previous = stamp
    return errors


def check_guide(text: str, root: Path) -> list[str]:
    """Return files missing from the guide's file map, or mapped but absent."""
    section = text.partition("## 1. File map")[2].partition("\n## ")[0]
    mapped = {m.group(1) for line in section.splitlines() if (m := TABLE_PATH.match(line))}
    if not mapped:
        return ["guide file map is missing or empty"]
    errors = [f"guide maps a missing path: {p}" for p in sorted(mapped) if not (root / p).exists()]
    for pattern in MAPPED_PATTERNS:
        for path in sorted(root.glob(pattern)):
            name = path.relative_to(root).as_posix()
            if path.suffix in MAPPED_SUFFIXES and name not in mapped:
                errors.append(f"guide file map does not list: {name}")
    return errors


def main(root: Path = Path(".")) -> int:
    """Return 0 when both documents pass and 1 otherwise."""
    try:
        errors = check_changelog((root / CHANGELOG).read_text(encoding="utf-8"))
        errors += check_guide((root / GUIDE).read_text(encoding="utf-8"), root)
    except OSError as error:
        errors = [f"document cannot be read: {error}"]
    for message in errors:
        print(f"::error::{message}")
    if errors:
        return 1
    print("Documentation checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
