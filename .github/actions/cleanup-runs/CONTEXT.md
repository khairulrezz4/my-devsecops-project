# cleanup-runs

Permanently deletes old completed runs of one workflow on all feature branches, with their logs and artifacts. The rules are in `scripts/cleanup_runs.py`.

- **Used by:** `reusable-cleanup.yml`
- **Needs:** Python 3.12 and a token with `actions: write` and `contents: read`
- **Produces:** a log line for each deleted run, or for each run it would delete in a dry run
- **Fails when:** an input is invalid, a list is incomplete or malformed, or a `gh` call fails
- **Warning:** deletion cannot be undone
