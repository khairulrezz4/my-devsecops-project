# cleanup-runs

Permanently deletes old completed workflow runs of a feature branch, with their logs and artifacts. The rules are in `scripts/cleanup_runs.py`.

- **Used by:** `reusable-cleanup.yml`
- **Needs:** Python 3.12 and a token with `actions: write`
- **Produces:** a log line for each deleted run
- **Fails when:** `older-than-minutes` is invalid, run data is malformed, or a `gh` call fails
- **Warning:** deletion cannot be undone
