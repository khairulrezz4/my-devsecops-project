# job-summary

Lists the result of every other job of the current run attempt, with link, duration, and failed step, in the step summary and the log. It is information only and never changes a decision. The rules are in `scripts/job_summary.py`.

- **Used by:** `ci.yml`
- **Needs:** Python 3, the GitHub CLI, and a token with `actions: read`
- **Produces:** a table in the step summary and one log line per job; a warning when the list cannot be built, with exit code 0
- **Fails when:** an input or an environment value is invalid, or the script has a bug
- **Warning:** a pull request runs this action from its own commit, with a read-only `actions` token
