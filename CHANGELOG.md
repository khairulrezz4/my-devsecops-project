# Changelog

Every change to this repository adds an entry at the top, with the date
(`DD-MM-YYYY`), 24-hour time in MYT (UTC+8), a title, and a bulleted
description.

## 27-12-2026 11:43 MYT - Deploy a Helm chart from a shared public repository

- Added the optional inputs `helm-chart-repository`, `helm-chart-ref`, and
  `helm-values`. Set all three, or none. Without them, nothing changes.
- The job `image` fetches the chart at the pinned commit after the image scan.
  The new action `add-chart-values` adds the application's values file.
- The job checks and uploads that same copy. The deployment job, permissions,
  secrets, and gates do not change.
- `scripts/check_caller.py` reports the three inputs when they are not set
  together.
- Human security review is required before merge or deployment.

## 27-12-2026 10:01 MYT - Move the image and Kubernetes jobs into reusable workflows

- Added `reusable-image-build.yml` and `reusable-cd-kubernetes.yml`. The jobs
  `image` and `cd-kubernetes` now call them. The behaviour does not change.
- Two check names changed: `Image Build Step / Build and scan image` and
  `Kubernetes Deployment Step / Kubernetes deployment`. A ruleset that requires
  an old name must be updated.
- The Kubernetes workflow has its own job condition for a direct caller: a
  non-empty environment, a private repository, and no pull request or schedule.
- The mapping guide has one flow diagram and table in section 2, a summary at
  the start of each main stage, and section 8 grouped by stage. A new test fails
  when the section 2 flow differs from the workflows.
- Human security review is required before merge or deployment.

## 27-12-2026 09:33 MYT - Give the pipeline executor a writing rule

- `pipeline-executor` now has a rule to write docs and `CHANGELOG.md` entries in
  short, active sentences, with one word for one meaning.
- No check enforces this rule. No permission, tool, or gate changed.
- Human security review is required before merge.

## 26-12-2026 21:25 MYT - Deploy a Helm chart to minikube

- Added `deploy-type: helm` and the job `cd-kubernetes`, with the actions
  `validate-deploy-type` and `helm-release` and the gate `scripts/chart_gate.py`.
  It works on private repositories only, on a self-hosted runner.
- Added `image-from-artifact`, which builds the image from the verified build
  package. `deploy-type: script` callers keep their results.
- The job `image` now waits for `ci`, so it starts later for every caller.
- A private repository stores OSV results as a 1-day artifact instead of
  uploading them to code scanning. The severity gate still blocks.

## 26-12-2026 20:54 MYT - Correct the callers of setup-runtime in the guide

- Added `reusable-cleanup.yml` to the "Called by" column of
  `.github/actions/setup-runtime/action.yml` in section 1 of the mapping guide.

## 26-12-2026 20:40 MYT - Add a script that lists the callers of a workflow or action

- Added `scripts/show_callers.py`. It lists the direct and transitive callers of
  a workflow or composite action, with file, line, job, and the jobs that need
  that job. It only reads files.
- It does not show application repositories that call this one, or
  `scripts/*.py` run by steps.
- No workflow runs the script; run it by hand. Its tests are in
  `tests/test_show_callers.py`.

## 26-12-2026 11:11 MYT - Record four attempts to improve the pipeline checks

- Added the scores of two verifier versions to `evals/README.md`: a probe step,
  and Haiku 5.5 at high effort. Both passed too few correct changes.
- Recorded two ideas that stopped after their first runs: a probe list for each
  change, and a check of the plan before the executor.
- No version won, so no agent, script, or workflow changed.
- Added two limits of the test cases to `evals/README.md`.

## 25-12-2026 13:11 MYT - Score the pipeline-verifier on old changes

- Added `scripts/eval_verifier.py`. It gives one verifier file four old changes
  with a known answer, and counts the defects that it catches and the correct
  changes that it passes.
- Added the cases, the fixed rules, and the result table in `evals/`.
- The script starts live agents and runs only by hand. CI runs only its tests,
  with a fake agent.
- First score, for `claude-opus-5-6` at low effort: 2 of 8 defects caught, and
  7 of 8 correct changes passed.

## 25-12-2026 12:34 MYT - Hide false error annotations from the script tests

- The CI test command now uses `-b`. This option hides the output of tests that
  pass.
- Before, tests that give the gates bad input on purpose showed as errors on a
  green run.
- The output of a failed test still shows, and the same tests run.

## 25-12-2026 12:00 MYT - Ignore the local .caveman.json file

- Git now ignores `.caveman.json`, a local tool settings file. The file stays
  on the computer and is not in the repository.

## 25-12-2026 11:56 MYT - Update the CodeQL actions to 4.39.7

- Updated `github/codeql-action/init`, `autobuild`, `analyze`, and
  `upload-sarif` from 4.39.5 to 4.39.7. All four pins use the commit SHA of
  the upstream `v4.39.7` tag.
- This is the first grouped CodeQL update from Dependabot. It replaces pull
  requests #34 to #37.

## 25-12-2026 11:44 MYT - Group the CodeQL action updates in one pull request

- Dependabot now updates all `github/codeql-action/*` actions in one pull
  request. Before, it opened one for each action, and CodeQL fails when its
  steps use different versions.
- The weekly schedule and the 7-day cooldown are unchanged. Security updates
  are not grouped.
- Added a test for the group, and updated the guide section 1.

## 24-12-2026 19:47 MYT - Upgrade the models of the pipeline agents

- `pipeline-planner` now runs on `claude-opus-5-6` instead of
  `claude-opus-5-5`. Its effort stays `medium`.
- `pipeline-executor` now runs on `claude-sonnet-5-6` instead of
  `claude-sonnet-5-5`. Its effort stays `medium`.
- `pipeline-verifier` now runs on `claude-opus-5-6` with effort `low`, instead
  of `claude-sonnet-5-5` with effort `high`.

## 24-12-2026 19:45 MYT - Write the pipeline agents in simpler English

- `pipeline-planner`, `pipeline-executor`, and `pipeline-verifier` now use
  short sentences in the style of ASD-STE100 Simplified Technical English. No
  existing rule was removed.
- Added rules from Andrej Karpathy's guidelines. The planner states its
  assumptions and plans the smallest change. The executor makes only the
  changes that the plan needs, and reports other problems without changing
  them.
- Check 1 of `pipeline-verifier` now also checks each changed line. The line
  must come from a plan step or a verifier finding, or remove code that the
  change made unused.
- Human security review is required before merge.

## 11-12-2026 01:18 MYT - Make the pipeline agents check more and trust less

- `pipeline-verifier` now runs on `claude-sonnet-5-5` instead of
  `claude-haiku-5-5`, because its checks for weakened gates and compatibility
  are judgment calls on the diff.
- Check 8 of `pipeline-verifier` runs `scripts/gate_weakening.py` from the
  canonical cache `~/.claude/cache/canonical/`, not from the working tree. A
  missing copy is `blocked`. A change to either guard script, its tests, or
  `.claude/` is `blocked` unless the plan names it. Both scripts and their
  tests are now in this repository.
- `pipeline-executor` runs `scripts/executor_bash_guard.py` from the same cache
  before each shell command. It is unchanged otherwise, and a missing copy
  blocks every command.
- All three agents read `guardrails.md` and
  `.github/copilot-instructions.md` first.
- For a bug fix, `pipeline-planner` now starts with a test that fails on the
  current code. For a refactor, it first pins the current behaviour with a
  test.

## 11-12-2026 00:55 MYT - Clean old self-test runs of every branch of this repository

- Added `.github/workflows/cleanup.yml`. Every day at 02:00 MYT it deletes
  old completed `ci.yml` runs of every branch, event, and source in this
  repository, including `main`, with their logs and artifacts. A manual start
  lists the runs and deletes nothing unless the dry-run box is cleared.
- Added the input `all-branches` to `reusable-cleanup.yml`, the `cleanup-runs`
  action, and `scripts/cleanup_runs.py`. It defaults to `'false'`, so the
  feature-branch scope of existing callers, including `cleanup_dso.yaml`, is
  unchanged. Only the exact text `true` widens it; other text fails.
- Still kept with `all-branches`: runs at a branch's latest commit, runs that
  are not completed, and runs that finished within the age limit (30 minutes).
- Added tests, and updated the guide sections 1, 2, 3, 5, and 8. Human
  security review is required before merge or deployment.

## 08-12-2026 22:50 MYT - Explain in the README how to use the pipeline

- The README now says what each stage checks, which language stacks are
  supported, how to add the pipeline to an application from the boilerplate,
  and how to change the pipeline.
- It links to the mapping guide for details. No pipeline file changed.

## 08-12-2026 22:02 MYT - Add boilerplate for each language stack

- Added `.github/boilerplate/node`, `python`, and `container`. Each holds the
  caller workflow and both pipeline JSON files; copy its `.github` folder into
  an application. Deployment is off in all three, and `container` runs no tests
  or CodeQL until you turn them on.
- `.github/templates/` became `.github/boilerplate/`, and `pipeline_dso.yaml`
  moved into the `node` folder. Existing applications keep their own copy.
- The `@main` exception moved with the folder and is not wider. An application
  that keeps `@main` files in its own `.github/templates/` now fails the
  reference check.
- Added `tests/test_boilerplate.py`, extended the policy and reference tests to
  nested folders, and updated guide sections 1, 2, 5, 7, 8, and 9.
- No reusable workflow, gate, or permission changed. Human security review is
  required before merge or deployment.

## 08-12-2026 22:01 MYT - Set the effort level of the verifier agent

- `pipeline-verifier` now sets high effort; it set none before.
- Its model, tools, and instructions are unchanged. No pipeline file changed.

## 08-12-2026 21:55 MYT - Adjust the effort level of three agents

- `pipeline-executor` now runs at medium effort instead of high.
- `write-commit-agent` and `write-pr-agent` now set high effort; they set none
  before.
- Models, tools, and instructions are unchanged. No pipeline file changed.

## 08-12-2026 21:39 MYT - Close three gaps in the pinned-reference check

- Files with non-ASCII or other unusual names were skipped by the reference
  and JSON checks; they are now checked, and valid ones can pass yamllint.
- Local actions outside `.github/` and `test/` are now checked when a checked
  file uses them. Unused and vendored actions are not read.
- `validate_pipeline_config.py` now runs with `python -I`.
- An application can newly fail on its next run if such a file holds an
  unpinned or invalid reference; pin it to a full SHA.
- Updated tests and guide sections 5 and 8. No permission, secret, dependency,
  or `@main` rule changed. Human security review is required before merge or
  deployment.

## 08-12-2026 21:13 MYT - Call the central pipeline at @main

- `pipeline_dso.yaml` and `cleanup_dso.yaml` now call the central workflows at
  `@main`, so a change merged here applies to an application's next run;
  callers pinned to a SHA keep working.
- The reference check accepts only reusable workflows of this repository at
  exactly `@main`, called by a job in the first YAML document of a file under
  `.github/workflows/` or `.github/templates/`. Steps, composite actions, other
  repositories, and other refs still need a full SHA; this repository's own
  workflows may not use `@main`.
- Both reference checks now read `uses` from parsed YAML, not line by line.
  Unpinned references in inline, quoted, or multi-line form used to pass and
  now fail. `scripts/check_caller.py` also fetches `main` for `@main` callers
  and fails if it cannot.
- Recorded exception with owner, review date 07-03-2027, and risk, in section 8
  of the guide. For cleanup callers, a bad merge can change which runs the next
  scheduled run deletes, and deletion is permanent.
- Updated the tests and the guide; no permission or secret changed. Human
  security review is required before merge or deployment.

## 07-12-2026 20:49 MYT - List every job result in Pipeline Gate

- `Pipeline Gate` now lists every other job of the run attempt, with result,
  link, duration, and failed step, on the run's Summary page and in its log;
  failed and unfinished jobs are always visible, with an icon before each
  result. It is information only: the decision step is unchanged and still
  runs first.
- If the list cannot be built, the gate prints a warning and keeps its decision.
- Added the action `job-summary`, the script `scripts/job_summary.py`, and
  their tests; updated sections 1, 4, 5, and 8 of the guide.
- Job `gate` in `ci.yml` now has `actions: read` (it had no permissions), so it
  can read its own run's jobs; human security review is required before merge
  or deployment.

## 07-12-2026 20:28 MYT - Replace after-push run cleanup with a daily schedule

- Replaced the after-push cleanup of `reusable-cleanup.yml` with one daily job
  at 02:00 MYT, plus a manual start; the earlier 20:04 version was never
  merged.
- It deletes old completed `push`, `pull_request`, and `workflow_dispatch` runs
  of one workflow on all feature branches, at most 200 per call. It keeps the
  default, protected, tag, and reserved names (`main`, `master`, `develop`,
  `release`, `release/*`, `v*`; letter case is ignored), forks, and the latest
  commit of every branch.
- Added the caller template `.github/templates/cleanup_dso.yaml` and the inputs
  `workflow-file` and `dry-run`; a manual start only lists the runs unless the
  checkbox is turned off.
- The cleanup job and its caller job now need `actions: write` and
  `contents: read`; human security review is required before merge or
  deployment.
- Rewrote the cleanup tests, extended the policy and caller tests to cover the
  new template, and updated sections 1 to 5, 7, and 8 of the guide.

## 07-12-2026 20:17 MYT - Describe each composite action in a CONTEXT.md

- Added a short `CONTEXT.md` to every folder under `.github/actions/`: what the
  action is for, which workflows use it, what it needs, and what it produces.
- `tests/test_policy.py` fails when a `CONTEXT.md` is missing or its "Used by"
  list differs from the workflows.
- Documentation only. No workflow, action, or permission changed.

## 07-12-2026 20:04 MYT - Add opt-in cleanup of old workflow runs

- Added `reusable-cleanup.yml`, `cleanup-runs`, and `scripts/cleanup_runs.py`.
  After a successful pipeline, it deletes completed runs of the same branch
  that finished more than `older-than-minutes` ago (default 30). Deletion is
  permanent and removes logs and artifacts, including earlier scan reports.
- Cleanup is opt-in: the caller template does not call it. It skips tags,
  protected branches, the default branch, and branches that start with `v`.
  It keeps the current commit and the commits of completed newer runs of the
  same workflow, branch, and repository.
- `actions: write` is new, and only on the `cleanup` job. No secret, scan
  threshold, or other permission changed. Human security review is required.
- Added `tests/test_cleanup_runs.py`, a policy test, and guide sections 1 to 8.

## 07-12-2026 19:44 MYT - Choose the deployment environment from the git ref

- Added the opt-in input `deploy-from-mapping` (default `false`). When `true`,
  `deployment-targets.json` picks the environment by ref and replaces the
  `deploy-branches` filter: `main` to `staging`, `v*` tags to `production`. A
  tag whose commit is not on the default branch fails.
- Added `scripts/resolve_deploy_target.py`, the `deploy-environment`
  output of `initialization`, and `DEPLOY_ENVIRONMENT` in the deploy step.
  `cd` now also needs a non-empty environment name.
- The caller template triggers on `v*` tags. `check_caller.py` checks the
  mapping settings. Added `tests/test_deploy_guard.py`.
- Callers that leave `deploy-from-mapping` as `false` behave as before.
- No permission, secret, or scan threshold changed.

## 07-12-2026 19:28 MYT - Make check names language-neutral and add an image build and a gate

- Renamed checks: `Security` is now `Secret scan` and `CodeQL scan`, and the
  self-test job `Python POC` is now `Pipeline`. Callers must update required
  checks.
- Added optional inputs `image-context`, `image-severity-threshold`, and
  `image-ignore-unfixed`, and the job `Image Build Step`. It always runs and
  builds nothing without `image-context`.
- Added `Pipeline Gate` to `ci.yml`: the one check to require for merging.
- No threshold, secret, or caller permission changed.

## 07-12-2026 19:22 MYT - Make main the only long-lived branch

- The caller template and `ci.yml` run on pull requests to `main` only. Pull
  requests to `develop` or `release/**` no longer trigger a pull request run.
  Every branch push still runs the checks.
- `deployment-targets.json` keeps only the `production` target for `main`.
- `guardrails.md` R2 and R3 name only `main`. The pull request agent defaults
  to `main` as the base branch. The guide states the branch model.
- Added a policy test for the trigger branches.
- No permission, secret, or gate threshold changed.

## 07-12-2026 18:54 MYT - Add guardrails for Claude Code

- Added `guardrails.md`: rules for secrets, git and remote state, external
  content, and claims, each with an ID and the control that enforces it.
- It covers only what `.github/copilot-instructions.md` and the tests do not.
  Most rules are marked `prompt`, which means nothing checks them.
- `CLAUDE.md` imports it, so it loads in every Claude Code session.
- No tool, permission, secret, or gate changed.

## 07-12-2026 18:48 MYT - Add approval and compatibility checks to pipeline agents

- `pipeline-executor` stops when its prompt lacks the plan or the user's
  approval, or when the working tree has unexpected changes before the first
  round.
- `pipeline-planner` lists its assumptions with `path:line` evidence, and
  states whether each changed input, output, or JSON field is backward
  compatible. A breaking change needs user approval.
- `pipeline-verifier` fails a breaking interface change the plan does not mark
  approved.
- No tool, permission, secret, or gate changed.

## 06-12-2026 20:44 MYT - Warn about deploy environments in the caller template

- `.github/templates/pipeline_dso.yaml` header now warns that the deploy
  GitHub environment must exist with required reviewers and allowed branches
  before `deploy-enabled: true`, because a missing one is created without
  protection.
- The header points to `python scripts/check_caller.py <app>`, run from this
  repository, as the onboarding check.
- Comments only. No input, trigger, permission, secret, or gate changed.

## 05-12-2026 22:17 MYT - Add planner, executor, and verifier pipeline agents

- Added `.claude/agents/pipeline-planner.md` (Opus 5.5, medium effort,
  read-only): plans a pipeline change and lists its security impact.
- Added `pipeline-executor` (Sonnet 5.5, high effort): applies an approved plan
  and runs the tests; it never commits, pushes, or widens access.
- Added `pipeline-verifier` (Haiku 5.5): checks scope, tests, docs, YAML lint,
  pins, and weakened gates; a check that cannot run is blocked.
- `CLAUDE.md` runs them as a loop: the user approves the plan, failures go
  back to the executor for at most 3 rounds, and `blocked`, `repeat`, or a
  third failure escalates to the user. No permission, secret, or gate changed.

## 05-12-2026 22:10 MYT - Document local checks that differ from CI

- `.github/copilot-instructions.md` adds the hash-pinned test install, notes
  that the tests do not lint YAML while CI runs `yamllint --strict`, and that
  `actionlint` rejects `$/`; the changelog time needs GNU `date`.
- `tests/test_policy.py` fails when a workflow or action step calls a local
  action by `./`, which resolves in the caller's checkout; steps use `$/`.
- Mapping guide section 8: the pipeline YAML check is `yamllint`, not a
  syntax parse.
- No permission, secret, or gate default changed.

## 05-12-2026 10:07 MYT - Fail fast on pipeline errors during initialization

- `initialization` now validates CI inputs and the deploy script before build,
  scans, or deployment start; the later checks remain.
- Replaced the Ruby YAML parse with hash-pinned `yamllint --strict`; inline
  directives are rejected. No permission or secret changed.
- Breaking: caller YAML under `.github/` must pass these rules, including `---`.
- The offline configuration check now runs before the networked reference check.
- Added `---` to every YAML file under `.github/`. `actionlint` is deferred: it
  rejects `$/` references.

## 05-12-2026 09:53 MYT - Add application caller check

- Added `scripts/check_caller.py <app>`: checks an application's calls to the
  central workflows at the pinned SHA (inputs, permissions, pins, secrets,
  pipeline JSON, `build-list.json` artifact) and lists manual GitHub settings.
- Mapping guide section 7 adds the check as an onboarding step.
- A blinded ablation found an onboarding agent added nothing over the check, so
  no agent was added. No permission, secret, or gate changed.

## 05-12-2026 09:38 MYT - Replace agent prose with policy tests

- Added `tests/test_policy.py`: permissions, triggers, timeouts, `run` blocks,
  pins, caller template, guide tables, and gate defaults now fail the tests.
- `ci.yml` installs hash-pinned PyYAML and, on pull requests, fails when
  `CHANGELOG.md` is unchanged. No permission or secret changed.
- Removed `GUIDES/`, `.github/guardrails.md`, `devsecops-workflow-engineer`,
  `Changelog-agent`, and their notice; the mapping guide and tests cover them.
- `.github/copilot-instructions.md` keeps only rules tests cannot check; a
  blinded ablation showed its security rules prevent gate weakening.

## 05-12-2026 09:04 MYT - Load DevSecOps agent context on demand

- `devsecops-workflow-engineer` is described for pipeline changes only.
- It reads mapping guide sections and `GUIDES/` files by task, not in full.
- Added caller template rules for `pipeline_dso.yaml`.
- Moved the MIT notice to `.claude/THIRD_PARTY_NOTICES.md`; permissions,
  approvals, and gate rules are unchanged.

## 05-12-2026 09:00 MYT - Ignore local Claude Code settings

- Added `.claude/settings.local.json` to `.gitignore`; it holds per-machine
  plugin choices.

## 05-12-2026 09:00 MYT - Run documentation agents on Haiku

- Set `model: haiku` on `Changelog-agent`, `write-commit-agent`, and
  `write-pr-agent` to reduce token cost. Tools and rules are unchanged.

## 05-12-2026 08:56 MYT - Load repository rules in Claude Code

- Added `CLAUDE.md`, which imports `.github/copilot-instructions.md` and
  `.github/guardrails.md`; Copilot and Claude Code share one source.

## 05-12-2026 08:51 MYT - Add commit and pull request writer agents

- Added `write-commit-agent`: drafts a commit title and bullet-point body.
- Added `write-pr-agent`: drafts a pull request title, summary, and bullets.
- Titles start with `Update:`, `Feature:`, `Fix:`, or `Remove:`.
- Each has a harness contract, verify loop with exit test, context order, and
  example.
- Both are instructed to draft text only: no commit, push, or pull request.

## 05-12-2026 08:43 MYT - Add DevSecOps workflow agent

- Moved the DevSecOps Workflow Engineer agent from `.github/agents/` to
  `.claude/agents/`; it is now a Claude Code agent only.
- It reads the mapping guide, asks what the repository does not answer, and
  follows guide section 9.
- The agent must get approval before it widens permissions, adds secrets,
  weakens a gate, or changes deployment, and it never commits or pushes. These
  are instructions, not enforced controls.
- Adapted parts of the MIT-licensed `github/awesome-copilot` GitHub Actions
  Expert; the notice is in the agent file.

## 05-12-2026 08:30 MYT - Add opt-in ignore-unfixed to container scan

- `reusable-container.yml` takes a new boolean input `ignore-unfixed`
  (default `false`), passed to `build-scan-image`.
- When it is `true`, the Trivy gate passes only if every finding at or above
  `severity-threshold` has no released fix; any fixable finding still fails
  the job, and a warning is logged when unfixed findings are passed.
- Trivy still scans without `--ignore-unfixed`, so `trivy-results` keeps the
  unfixed findings for review.
- Mapping guide updated: container inputs and image stage behavior.

## 05-12-2026 07:53 MYT - Move step logic into composite actions

- Added 15 composite actions, one folder each under `.github/actions/`; the
  reusable workflows keep inputs, permissions, checkout and step order.
- Removed the second checkout of pipeline scripts; actions run `scripts/` from
  their own downloaded copy. CD and release share `verify-package`.
- Actions are called by `$/` path: runner 2.336.0 or newer is required, and
  GitHub Enterprise Server is not supported.
- `validate_pipeline_references.py` accepts valid `$/` references;
  `check_docs.py` requires every action in the guide file map; added tests.
- Dependabot now also scans `.github/actions/*`; mapping guide updated.

## 05-12-2026 07:37 MYT - Add container image and release workflows

- Added `reusable-container.yml`: builds a tracked `Dockerfile`, scans the
  image with Trivy 0.77.0 (pinned by digest) at a configurable severity
  threshold, uploads `trivy-results` (1-day retention), and pushes to GHCR with
  `GITHUB_TOKEN` only when `push` is true and the event is not a pull request
  or schedule.
- Added `reusable-release.yml`: on a tag push, verifies the CI package
  SHA-256, zips it, and creates a GitHub release with the zip and its
  `.sha256` file.
- Both are called by optional application caller jobs that need the
  `devsecops` job, so `packages: write` and `contents: write` stay off the
  orchestrator and off callers that do not publish.
- The orchestrator now re-exports `artifact-sha256` as an output.
- Mapping guide updated: file map, call chain, inputs, permissions, stage
  behavior, artifacts, onboarding, and limits.

## 05-12-2026 00:40 MYT - Use DD-MM-YYYY dates in changelog

- Changelog headings now use `DD-MM-YYYY HH:MM MYT` (24-hour); all existing
  entries converted.
- `scripts/check_docs.py` accepts only the new format; `YYYY-MM-DD` headings
  now fail the documentation check.
- Updated `tests/test_check_docs.py` and `Changelog-agent` to match.

## 05-12-2026 00:34 MYT - Run Gitleaks CLI instead of gitleaks-action

- `gitleaks-action` scans `<first PR commit>^..<last PR commit>`; this failed
  on PR #5 because its first commit was a root commit with no parent. The next
  `develop` to `main` pull request would fail the same way.
- `reusable-security.yml` now downloads the Gitleaks 8.24.3 CLI, verifies its
  pinned SHA-256, and scans `base.sha..head.sha` on pull requests and the full
  history on other events. Findings are redacted and fail the job.
- Dropped `pull-requests: read` from the `security` job and the gitleaks SARIF
  artifact; findings show redacted in the job log.
- Secret `gitleaks-license` is now unused; it stays declared so existing
  callers do not break. README and mapping guide updated.

## 05-12-2026 00:24 MYT - Simplify mapping guide diagrams

- Replaced the operational flowchart in `MAPPING-GUIDE.md` with a short deploy
  decision diagram; manual gaps stay in the stage table and section 8.
- Cut the call chain to caller, orchestrator, and jobs; script owners stay in
  the section 1 file map.
- Removed the data flow, detailed flow, and artifact sequence diagrams; the
  input, stage, and artifact sections already state the same facts.
- All remaining diagrams are vertical (`flowchart TD`).

## 05-12-2026 00:17 MYT - Add dependency scanning and gate

- Added job `dependencies` to `reusable-security.yml`: dependency review on
  pull requests, and OSV-Scanner (image pinned by digest) on every event.
- Added input `dependency-severity-threshold` (default `high`) to the security
  workflow and orchestrator; the caller template sets it.
- Added `scripts/dependency_gate.py`; unknown severity fails closed, pull
  requests report only. OSV SARIF goes to code scanning outside pull requests.
- Added gate tests with a synthetic fixture, `tests/fixtures/osv-results.json`.
- New job permissions: `actions: read`, `contents: read`,
  `security-events: write`, already granted by callers. Guide updated.

## 05-12-2026 00:07 MYT - Add deploy branch guard and weekly schedule

- Added orchestrator input `deploy-branches` (exact refs, default
  `refs/heads/main`); `initialization` outputs `deploy-allowed` and `cd`
  needs it, so other refs skip deployment with a notice.
- `cd` never runs on `schedule` events.
- Caller template runs weekly (`0 3 * * 1`) and passes `deploy-branches`.
- `codeql-sarif` and `ghas-report` artifacts keep 1 day, as they are public on
  public repositories.
- No permission changes. Mapping guide sections 2, 3, 5, 6, and 8 updated.

## 04-12-2026 23:45 MYT - Simplify DevSecOps architecture diagram

- Reduced the diagram to stages and their order.
- Moved controls and gaps into a table below it.
- Documentation only.

## 04-12-2026 23:44 MYT - Show Initialization Step first in diagrams

- Diagrams now lead with initialization and its YAML syntax check.
- Marked the template format check as not implemented and listed it as a limit.
- Documentation only.

## 04-12-2026 23:43 MYT - Add DevSecOps architecture and operational flowchart

- Added both diagrams to section 2 of the mapping guide.
- Marked manual and unimplemented stages with dashed boxes.
- Documentation only.

## 04-12-2026 23:42 MYT - Add Mermaid diagrams to mapping guide

- Added call chain, data flow, detailed stage, and artifact diagrams.
- Replaced the text call chain with a diagram.
- Documentation only.

## 04-12-2026 23:41 MYT - Add documentation check and structure Changelog-agent

- Added `scripts/check_docs.py` and `tests/test_check_docs.py`.
- The self-test now fails on a malformed changelog or stale guide file map.
- Gave `Changelog-agent` an exit test, flow graph, context limits, and a
  3-run verification loop.
- No workflow or permission changes.

## 04-12-2026 23:40 MYT - Add Changelog-agent

- Added `.claude/agents/Changelog-agent.md` to maintain the changelog and
  mapping guide.
- The agent has `Bash` access, limited by instruction to read-only `git` and
  `date`.

## 04-12-2026 23:37 MYT - Add DevSecOps mapping guide and changelog

- Added `GUIDE/DEVSECOPS/MAPPING-GUIDE.md` as the source of truth for the
  reusable workflow wiring.
- Added `CHANGELOG.md`.
- Documentation only; no workflow, script, or permission changes.
