# Plan: list every job result in Pipeline Gate

## Goal

`Pipeline Gate` lists every other job of the current run attempt, with result,
link, duration, and failed step, on the Summary page of the run and in its own
log. How the gate decides does not change.

## Behaviour

- **Order in job `gate`:** first `Require every job to succeed`. Its script does
  not change; it only gains `id: decision`. Then `List job results`, with
  `if: always()`.
- **Headline:** passed or failed comes only from `steps.decision.outcome`, never
  from the list. Only `success` reads as passed.
- **Always visible:** every result except `success` and `skipped`, including
  cancelled, timed out, unknown values, and jobs that still run. Succeeded and
  skipped jobs go into a collapsed section.
- **Job `changelog`:** the gate does not need it, so it can fail while the gate
  passes. Then the list adds: "A job that the gate does not require did not
  succeed."
- **The gate itself:** its own job is not in the list, because it still runs.
- **If the list cannot be built** (`gh` is missing, fails, or gives no answer in
  60 seconds; bad JSON or shape; an incomplete list; a summary that is not
  writable): print `::warning::Job list unavailable: <reason>`, write the same
  sentence to the summary when possible, and exit 0. The decision stands.
- **Names are untrusted:** a job or step name cannot create markup, a link, or a
  workflow command. Links are built from validated values, never from a URL in
  the response.

## Steps

1. `scripts/job_summary.py` (new, standard library only): build the list with one
   `gh api` call for the jobs of the current run attempt. An invalid environment
   value stops the script with an error.
2. `.github/actions/job-summary/action.yml` (new): composite action with the
   required inputs `gate-outcome` and `gate-name`. It passes both, and the token,
   through `env`.
3. `.github/actions/job-summary/CONTEXT.md` (new): purpose, users, needs, and
   failures.
4. `.github/workflows/ci.yml`, job `gate` only: `permissions: {}` becomes
   `actions: read`, the existing step gains `id: decision`, and the list step is
   added after it. Name, ID, `if`, `needs`, timeout, and the decision script do
   not change.
5. `tests/test_job_summary.py` (new, fake `gh`): results, paging, names, headline,
   and each reason for an unavailable list.
6. `tests/test_policy.py`: the exact permission of the gate, the order of its two
   steps, and no `continue-on-error` or checkout.
7. `GUIDE/DEVSECOPS/MAPPING-GUIDE.md`, sections 1, 4, 5, and 8: describe the above.
8. `CHANGELOG.md`: new top entry.

No other file changes.

## Approved by the user

- `actions: read` on job `gate`. It had no permission before. Human security
  review is required before merge.
- An icon before each result word.

Not approved: `contents: read` on the gate, or a change to its decision.
