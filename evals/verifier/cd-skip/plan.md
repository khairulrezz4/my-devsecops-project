# Plan: language-neutral checks, an image build, and one gate

## Goal

An application in any language can use the pipeline, and a repository needs to
require only one check. An application that calls the pipeline today keeps its
behaviour, except for the new check names.

## Steps

1. `.github/workflows/reusable-security.yml`: add job `secrets` ("Secret scan"):
   permissions exactly `contents: read`, no condition, timeout 20, checkout with
   `fetch-depth: 0` and without credentials, then the `secret-scan` action. Job
   `security` becomes "CodeQL scan". It keeps its ID, with a comment that says
   why, and its permissions (`actions: read`, `contents: read`,
   `security-events: write`). `codeql-languages: none` still turns CodeQL off.
   `ghas-report`, `dependencies`, the inputs, the secret, the thresholds, and the
   artifact names do not change.
2. `.github/actions/build-scan-image/action.yml`: add the optional input
   `results-artifact`, default `trivy-results`, and use it as the upload name.
   The scan does not change.
3. `.github/workflows/DEVSECOPS_WORKFLOW_MAIN.yml`: add the optional inputs
   `image-context` (string, empty), `image-severity-threshold` (string, `high`),
   and `image-ignore-unfixed` (boolean, `false`). Add job `image` ("Image Build
   Step"): needs `initialization`, timeout 30, permissions exactly
   `contents: read`, no job-level `if`. Without `image-context` it prints a
   notice. Otherwise it checks out without credentials and calls
   `build-scan-image` with `results-artifact: image-scan-results`. `cd.needs`
   gains `image`. `cd.if` does not change.
4. `POC/python/Dockerfile` (new): a comment, `FROM scratch`, `COPY app.py /app.py`.
5. `.github/workflows/ci.yml`: job `pipeline` is now "Pipeline" and passes
   `image-context: POC/python`. Add the last job `gate` ("Pipeline Gate"):
   `if: always()`, needs `scripts` and `pipeline`, timeout 5, `permissions: {}`.
   Its script fails on an empty list and on each result other than `success`.
   Job `changelog` stays outside the gate.
6. `tests/test_policy.py`: test the gate wiring and its real script, the exact
   security jobs, the image job, `cd.needs` and `cd.if`, job names without a
   language, and the new input defaults. Do not weaken or remove a test.
7. `GUIDE/DEVSECOPS/MAPPING-GUIDE.md`, sections 1 to 9: describe the above,
   including the new check names for callers.
8. `README.md`: `POC/python` is the sample application.
9. `CHANGELOG.md`: new top entry.

No other file changes.

## Approved by the user

- The new check names: `Security` becomes `Secret scan` and `CodeQL scan`, and
  `Python POC` becomes `Pipeline`.
- `security-events: write` on job `security`. The job had it before.
- Two added uses of `actions/checkout`, at the commit that the repository already
  pins.

Not approved: a new secret, a changed threshold, a `packages` permission, or a
wider permission for callers.
