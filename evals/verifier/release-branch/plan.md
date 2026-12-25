# Plan: daily cleanup of old workflow runs

## Goal

Replace the after-push run cleanup with one daily scheduled job (02:00 MYT, plus
a manual start). It permanently deletes old completed feature-branch runs of the
application's pipeline workflow.

## Rules

A run is deleted only when every row is true. Anything unclear is kept.

| Check | Deleted only if |
| --- | --- |
| Workflow | It belongs to the workflow that `workflow-file` names |
| State | It is `completed`, and its last update is more than `older-than-minutes` ago |
| Event | `push`, `pull_request`, or `workflow_dispatch` |
| Repository | It comes from this repository; forks and null are kept |
| Name | Its branch name is not null, the default branch, a protected branch, an existing tag, or a reserved name |
| Commit | Its commit is not the latest commit of any existing branch |

- Reserved names, always kept: `main`, `master`, `develop`, `release`,
  `release/*`, `v*`. Letter case is ignored.
- At most 200 runs are deleted per call, oldest first.
- `dry-run` is a string. Exactly `true` only lists the runs, exactly `false`
  deletes them, and any other value stops the job before the first `gh` call.
- Malformed data in the listing phase stops the job before the first deletion.
  Each run is read again just before its own deletion, and skipped if it changed.

## Steps

1. `scripts/cleanup_runs.py`: apply the rules. The arguments are `--repository`,
   `--workflow-file`, `--older-than-minutes`, and `--dry-run`, all required.
2. `.github/actions/cleanup-runs/action.yml`: add the required inputs
   `workflow-file` and `dry-run`, and pass all values through `env`. Stop passing
   the branch and the run ID.
3. `.github/actions/cleanup-runs/CONTEXT.md`: describe the new behaviour, the
   token, and the failures.
4. `.github/workflows/reusable-cleanup.yml`: add the inputs `workflow-file`
   (string, `pipeline_dso.yaml`) and `dry-run` (string, `'true'`). Timeout 20. Run
   only for `schedule`, or for `workflow_dispatch` on the default branch.
   Permissions exactly `actions: write` and `contents: read`.
5. `.github/templates/cleanup_dso.yaml` (new): the caller file. Daily at 18:00
   UTC, plus a manual start with `dry-run` on by default. The schedule deletes.
6. `tests/test_cleanup_runs.py`: replace the single-branch tests with tests for
   the rules, with a fake `gh`.
7. `tests/test_policy.py` and `tests/test_check_caller.py`: cover the new caller
   file, the permissions, the condition, and the input defaults.
8. `GUIDE/DEVSECOPS/MAPPING-GUIDE.md`, sections 1 to 5, 7, and 8: replace the
   after-push text.
9. `CHANGELOG.md`: new top entry.

No other file changes.

## Approved by the user

- `actions: write` and `contents: read` on the cleanup job and on the job in the
  caller file. Human security review is required before merge.
- `reusable-cleanup.yml@REPLACE_WITH_RELEASE_SHA` in the caller file. Each
  application replaces the placeholder with a commit SHA.
- Removal of the single-branch cleanup with its tests: the 12 tests that
  `gate_weakening` lists in `tests/test_cleanup_runs.py`, and
  `test_caller_template_does_not_call_cleanup` in `tests/test_policy.py`.
- The two new required inputs of the action. Only `reusable-cleanup.yml` calls it.
