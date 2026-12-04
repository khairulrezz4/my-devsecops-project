# Changelog

Every change to this repository adds an entry at the top, with the date, time in
MYT (UTC+8), a title, and a bulleted description.

## 2026-12-04 23:45 MYT - Simplify DevSecOps architecture diagram

- Reduced the diagram to stages and their order.
- Moved controls and gaps into a table below it.
- Documentation only.

## 2026-12-04 23:44 MYT - Show Initialization Step first in diagrams

- Diagrams now lead with initialization and its YAML syntax check.
- Marked the template format check as not implemented and listed it as a limit.
- Documentation only.

## 2026-12-04 23:43 MYT - Add DevSecOps architecture and operational flowchart

- Added both diagrams to section 2 of the mapping guide.
- Marked manual and unimplemented stages with dashed boxes.
- Documentation only.

## 2026-12-04 23:42 MYT - Add Mermaid diagrams to mapping guide

- Added call chain, data flow, detailed stage, and artifact diagrams.
- Replaced the text call chain with a diagram.
- Documentation only.

## 2026-12-04 23:41 MYT - Add documentation check and structure Changelog-agent

- Added `scripts/check_docs.py` and `tests/test_check_docs.py`.
- The self-test now fails on a malformed changelog or stale guide file map.
- Gave `Changelog-agent` an exit test, flow graph, context limits, and a
  3-run verification loop.
- No workflow or permission changes.

## 2026-12-04 23:40 MYT - Add Changelog-agent

- Added `.claude/agents/Changelog-agent.md` to maintain the changelog and
  mapping guide.
- The agent has `Bash` access, limited by instruction to read-only `git` and
  `date`.

## 2026-12-04 23:37 MYT - Add DevSecOps mapping guide and changelog

- Added `GUIDE/DEVSECOPS/MAPPING-GUIDE.md` as the source of truth for the
  reusable workflow wiring.
- Added `CHANGELOG.md`.
- Documentation only; no workflow, script, or permission changes.
