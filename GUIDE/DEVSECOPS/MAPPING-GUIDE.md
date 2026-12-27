# DevSecOps reusable workflow mapping guide

This guide is the source of truth for how the reusable pipeline in this
repository is wired. If it disagrees with a workflow file, the workflow shows
the actual behavior: fix whichever is wrong in the same change.

## 1. File map

Each folder under `.github/actions/` also has a `CONTEXT.md` that says what the
action is for, which workflows use it, what it needs, and what it produces.

| File | Role | Called by |
| --- | --- | --- |
| `.github/boilerplate/node/` | Boilerplate for a Node.js application: caller workflow and both pipeline JSON files, copied into an application repository | Application events |
| `.github/boilerplate/python/` | Boilerplate for a Python application, same files | Application events |
| `.github/boilerplate/container/` | Boilerplate for an image-only application, same files | Application events |
| `.github/boilerplate/cleanup_dso.yaml` | Optional caller boilerplate for the daily run cleanup, copied into an application repository | Schedule, manual start |
| `.github/workflows/DEVSECOPS_WORKFLOW_MAIN.yml` | Orchestrator (`workflow_call`) | Caller boilerplate, `ci.yml` |
| `.github/workflows/reusable-ci.yml` | Build, test, package | Orchestrator job `ci` |
| `.github/workflows/reusable-security.yml` | Secret scan, CodeQL, dependency scan, severity gates | Orchestrator job `security` |
| `.github/workflows/reusable-cd.yml` | Verify package and deploy | Orchestrator job `cd` |
| `.github/workflows/reusable-image-build.yml` | Build and scan the image; for `helm`, check the chart and upload both | Orchestrator job `image` |
| `.github/workflows/reusable-cd-kubernetes.yml` | Verify the two packages and deploy the chart to minikube | Orchestrator job `cd-kubernetes` |
| `.github/workflows/reusable-container.yml` | Build, scan, and push a container image to GHCR | Application caller job, optional |
| `.github/workflows/reusable-release.yml` | Verify package and publish it as a GitHub release asset | Application caller job, optional |
| `.github/workflows/reusable-cleanup.yml` | Permanently delete old completed runs of feature branches, or of every branch, event, and source when `all-branches` is `true` | `cleanup_dso.yaml`, optional; `cleanup.yml` |
| `.github/workflows/cleanup.yml` | Daily cleanup of this repository's old `ci.yml` runs on every branch, including `main` | Schedule, manual start |
| `.github/workflows/ci.yml` | Self-test of this repository; job `gate` (`Pipeline Gate`) is the one check to require for merging; pull requests also need a `CHANGELOG.md` entry | Push, pull request, manual |
| `.github/actions/validate-pipeline/action.yml` | Composite: Configuration, YAML lint, JSON and pinned reference checks | Job `initialization` |
| `.github/actions/validate-pipeline/yamllint.yml` | Central yamllint rules | `validate-pipeline` |
| `.github/actions/validate-pipeline/requirements.txt` | Hash-pinned yamllint | `validate-pipeline` |
| `.github/actions/deploy-guard/action.yml` | Composite: Deployment input validation, environment choice from the mapping, and ref guard | Job `initialization` |
| `.github/actions/validate-deploy-type/action.yml` | Composite: `deploy-type`, repository visibility, and chart input validation | Job `initialization` |
| `.github/actions/helm-release/action.yml` | Composite: Render and check a chart, or deploy it to minikube | `reusable-image-build.yml`, `reusable-cd-kubernetes.yml` |
| `.github/actions/add-chart-values/action.yml` | Composite: Check the fetched shared chart and add the application's values file | `reusable-image-build.yml` |
| `.github/actions/validate-ci-inputs/action.yml` | Composite: CI input validation | Job `initialization`, `reusable-ci.yml` |
| `.github/actions/setup-runtime/action.yml` | Composite: Python or Node.js setup | Job `initialization`, `reusable-ci.yml`, `reusable-cleanup.yml`, `reusable-image-build.yml` |
| `.github/actions/package-artifact/action.yml` | Composite: Archive, SHA-256, upload | `reusable-ci.yml`, `reusable-image-build.yml` |
| `.github/actions/secret-scan/action.yml` | Composite: Gitleaks | Job `secrets` |
| `.github/actions/codeql-scan/action.yml` | Composite: CodeQL analysis and SARIF upload | Job `security` |
| `.github/actions/codeql-report/action.yml` | Composite: Report and CodeQL severity gate | Job `ghas-report` |
| `.github/actions/dependency-scan/action.yml` | Composite: Dependency review, OSV-Scanner, severity gate | Job `dependencies` |
| `.github/actions/validate-deploy-script/action.yml` | Composite: Deploy script validation | Job `initialization`, `reusable-cd.yml` |
| `.github/actions/verify-package/action.yml` | Composite: Download, SHA-256 check, unpack | `reusable-cd.yml`, `reusable-release.yml`, `reusable-image-build.yml`, `reusable-cd-kubernetes.yml` |
| `.github/actions/build-scan-image/action.yml` | Composite: Image build and Trivy gate | `reusable-container.yml`, `reusable-image-build.yml` |
| `.github/actions/push-image/action.yml` | Composite: GHCR push | `reusable-container.yml` |
| `.github/actions/validate-release/action.yml` | Composite: Tag, asset name and digest checks | `reusable-release.yml` |
| `.github/actions/publish-release/action.yml` | Composite: Zip and create the release | `reusable-release.yml` |
| `.github/actions/cleanup-runs/action.yml` | Composite: Run the cleanup script with the job token | `reusable-cleanup.yml` |
| `.github/actions/job-summary/action.yml` | Composite: List the result of every other job of the run, for the gate; information only | `ci.yml` job `gate` |
| `scripts/validate_pipeline_references.py` | JSON syntax and pinned `uses:` check | Job `initialization` |
| `scripts/validate_pipeline_config.py` | JSON schema check | Job `initialization` |
| `scripts/resolve_deploy_target.py` | Picks the environment for a git ref from `deployment-targets.json` | `deploy-guard`, when `deploy-from-mapping` is true |
| `scripts/codeql_report.py` | HTML and PDF report from SARIF | Job `ghas-report` |
| `scripts/codeql_gate.py` | Severity gate | Job `ghas-report` |
| `scripts/dependency_gate.py` | Dependency severity gate from OSV-Scanner JSON | Job `dependencies` |
| `scripts/cleanup_runs.py` | Selects and deletes old runs through `gh` | `cleanup-runs` |
| `scripts/job_summary.py` | Lists the jobs of the current run attempt through `gh`, as a summary table and log lines | `job-summary` |
| `scripts/check_caller.py` | Checks an application's calls to the central workflows at `main` or the pinned SHA | `tests/test_check_caller.py` |
| `scripts/check_docs.py` | Changelog and guide file map check | `tests/test_check_docs.py` |
| `scripts/chart_gate.py` | Gate: every image in a rendered chart is the built one or pinned by digest | `helm-release`, mode `render` |
| `scripts/show_callers.py` | Lists the direct and transitive callers of a workflow or composite action in this repository | By hand |
| `scripts/gate_weakening.py` | Lists added lines that weaken a gate in the working tree's changes against HEAD; `hook` mode asks before an Edit or Write that adds one | `pipeline-verifier` check 8, from the canonical cache |
| `scripts/executor_bash_guard.py` | PreToolUse hook that allows only `python`, `date`, `git status`, and `git diff`, unchained | `pipeline-executor` Bash hook, from the canonical cache |
| `scripts/eval_verifier.py` | Scores one `pipeline-verifier` file on old changes with a known answer; starts live agents, so CI never runs it | By hand; see `evals/README.md` |
| `.github/pipeline/build-list.json` | Build intent (schema-checked only) | Job `initialization` |
| `.github/pipeline/deployment-targets.json` | Environment by git ref; read when `deploy-from-mapping` is true, schema-checked always | Job `initialization` |
| `tests/test_scripts.py` | Tests for the gates and reference check | `ci.yml` job `scripts` |
| `tests/fixtures/osv-results.json` | Synthetic OSV-Scanner results for the dependency gate tests | `tests/test_scripts.py` |
| `tests/test_check_docs.py` | Tests for the document check, including this repository's documents | `ci.yml` job `scripts` |
| `tests/test_show_callers.py` | Tests for the caller list | `ci.yml` job `scripts` |
| `tests/test_check_caller.py` | Tests for the caller check | `ci.yml` job `scripts` |
| `tests/test_boilerplate.py` | Tests that the boilerplate stacks pass the caller check and do not drift or weaken | `ci.yml` job `scripts` |
| `tests/test_deploy_guard.py` | Tests for the mapping resolver and the deploy guard's real shell steps | `ci.yml` job `scripts` |
| `tests/test_cleanup_runs.py` | Tests for the run cleanup script, with `gh` replaced by a fake | `ci.yml` job `scripts` |
| `tests/test_kubernetes_deploy.py` | Tests for the chart gate and the real shell steps of the Kubernetes deployment, with `helm`, `minikube`, and `docker` replaced by fakes | `ci.yml` job `scripts` |
| `tests/test_job_summary.py` | Tests for the job list of the gate, with `gh` replaced by a fake | `ci.yml` job `scripts` |
| `tests/test_policy.py` | Workflow, boilerplate, script, and guide rules formerly kept as agent prose | `ci.yml` job `scripts` |
| `tests/test_gate_weakening.py` | Tests for the gate-weakening scanner and its hook | `ci.yml` job `scripts` |
| `tests/test_executor_bash_guard.py` | Tests for the executor command guard | `ci.yml` job `scripts` |
| `tests/test_eval_verifier.py` | Tests for the verifier score, with the agent replaced by a fake | `ci.yml` job `scripts` |
| `evals/` | Rules, cases, and results of the verifier score | `scripts/eval_verifier.py` |
| `tests/requirements.txt` | Hash-pinned PyYAML for the policy tests | `ci.yml` job `scripts` |
| `POC/python/` | Sample application used by the self-test; its `Dockerfile` only tests the image job | `ci.yml` job `pipeline` |
| `.github/dependabot.yml` | Weekly action updates, 7-day cooldown, CodeQL actions grouped in one pull request | Dependabot |

## 2. Architecture and call chain

### Pipeline flow

```mermaid
flowchart TD
    subgraph HOSTED["GitHub-hosted runner"]
        initialization["1. initialization<br/>check inputs"]
        ci["2. ci<br/>build and test"]
        security["2. security<br/>scan code"]
        image["3. image<br/>build and scan"]
        cd["4. cd<br/>run deploy script"]
    end
    subgraph VM["Your VM"]
        cd-kubernetes["4. cd-kubernetes<br/>deploy to minikube"]
    end
    initialization --> ci
    initialization --> security
    ci --> image
    image --> cd
    security --> cd
    image --> cd-kubernetes
    security --> cd-kubernetes
```

| Job | File | Runner | Needs |
| --- | --- | --- | --- |
| `initialization` | `DEVSECOPS_WORKFLOW_MAIN.yml` | `ubuntu-latest` | None |
| `ci` | `reusable-ci.yml` | `ubuntu-latest` | `initialization` |
| `security` | `reusable-security.yml` | `ubuntu-latest` | `initialization` |
| `image` | `reusable-image-build.yml` | `ubuntu-latest` | `initialization`, `ci` |
| `cd` | `reusable-cd.yml` | `ubuntu-latest` | `initialization`, `ci`, `security`, `image` |
| `cd-kubernetes` | `reusable-cd-kubernetes.yml` | `self-hosted`, `minikube` | `initialization`, `ci`, `security`, `image` |

Arrows show the order. The table lists every `needs:`. Only one of `cd` and
`cd-kubernetes` runs in a run that deploys.

### Controls and gaps

| Stage | Job | Controls | Gaps (not implemented or manual) |
| --- | --- | --- | --- |
| Commit or pull request | | Branch ruleset (repository setting) | Planning and threat modelling |
| Initialization | `initialization` | Inputs, deploy script, configuration, YAML lint, JSON, pinned references | Caller check runs manually (`scripts/check_caller.py`) |
| Build and test | `ci` | Build, test, package SHA-256 | |
| Security scan | `secrets`, `security`, `ghas-report`, `dependencies` | Gitleaks, CodeQL, dependency review, OSV-Scanner, severity gates | SBOM, provenance |
| Image build | `image` | Docker build and Trivy gate when `image-context` is set; chart image check for `helm` | Image is not pushed to a registry; SBOM, provenance |
| Deploy | `cd` or `cd-kubernetes` | Opt-in, ref guard or mapping, never on pull requests or schedules, environment rules, SHA-256 check; `helm` rolls back a release that does not become ready | Monitoring; rollback for `script` |

### Deploy decision

Triggers are those in the caller boilerplate: push, pull request, manual dispatch,
and a weekly schedule. `main` is the only long-lived branch. Pull requests
target it, and every branch push runs the checks.

```mermaid
flowchart TD
    EV["Event"] --> OK{"Checks pass?"}
    OK -->|no| FIX["Fix the cause"]
    OK -->|yes| PR{"Pull request<br/>or schedule?"}
    PR -->|yes| DONE["Checks complete"]
    PR -->|no| EN{"deploy-enabled?"}
    EN -->|no| DONE
    EN -->|yes| MODE{"deploy-from-mapping?"}
    MODE -->|no| LIST{"Ref in<br/>deploy-branches?"}
    MODE -->|yes| MAP{"Ref matches one<br/>mapped target?"}
    LIST -->|no| DONE
    LIST -->|yes| ENV{"Environment<br/>rules allow?"}
    MAP -->|no| DONE
    MAP -->|yes| TAG{"Branch, or tag commit<br/>on default branch?"}
    TAG -->|no| STOP["Run fails"]
    TAG -->|yes| ENV
    ENV -->|no| BLOCK["Blocked"]
    ENV -->|yes| TYPE{"deploy-type?"}
    TYPE -->|script| DEPLOY["cd: run deploy-script"]
    TYPE -->|helm| KUBE["cd-kubernetes: deploy the chart"]
```

With `deploy-enabled: true` and `deploy-from-mapping: false` (the default), only a
push or manual dispatch on a ref listed in `deploy-branches` (default
`refs/heads/main`) reaches `cd`, and only after `ci`, `security`, and `image`
succeed. Other refs skip `cd` with a notice; they do not fail the run.
`deploy-type: helm` follows the same decision and reaches `cd-kubernetes`
instead of `cd`, on a private repository only.

With `deploy-from-mapping: true`, `.github/pipeline/deployment-targets.json`
picks the environment from the ref and is the only ref filter. The default file
maps branch `main` to `staging` and tags `v*` to `production`. A ref that
matches no target skips `cd` with a notice. An ambiguous or malformed mapping
fails the run, on pull requests too. A mapped tag whose commit is not on the
default branch fails the run.

In both modes, the environment's allowed branches and reviewers are a second
layer.

### Call chain

Outside the main flow:

| Caller | Calls or runs | When |
| --- | --- | --- |
| Application `pipeline_dso.yaml`, job `devsecops` | `DEVSECOPS_WORKFLOW_MAIN.yml` at `@main` or a 40-character SHA | Application events |
| `ci.yml`, job `pipeline` | `DEVSECOPS_WORKFLOW_MAIN.yml` by `./` path | Self-test of this repository |
| `ci.yml`, job `scripts` | `tests/` | Self-test of this repository |
| `ci.yml`, job `gate` | Needs jobs `pipeline` and `scripts` | Self-test of this repository |
| Application job that needs `devsecops` | `reusable-container.yml` | Optional |
| Application job that needs `devsecops` | `reusable-release.yml` | Optional |
| Application `cleanup_dso.yaml`, job `cleanup` | `reusable-cleanup.yml` | Daily or manual |
| `cleanup.yml`, job `cleanup` | `reusable-cleanup.yml` by `./` path | Daily or manual |

`image`, `cd`, and `cd-kubernetes` need
`initialization` directly. `cd` and `cd-kubernetes` use its `deploy-allowed`
output, and its `deploy-environment` output when the mapping picks the
environment. Section 1 lists which job runs each script.

`ci` and `security` run in parallel; `image` starts after `ci`, because it may
need the build package. The orchestrator calls the other
reusable workflows by `./` path, so they come from the same commit as the
orchestrator. Composite actions are called by `$/` path, which resolves to this repository at
the running commit, even from an application repository. Actions run scripts
from `scripts/` inside their own downloaded copy, outside the workspace, so
scripts match that commit too. Application repositories do not copy scripts.

Reusable workflows keep triggers, inputs, outputs, permissions, environments,
concurrency, checkout, and step order. Step logic lives in one folder per
composite action under `.github/actions/`.

`reusable-container.yml` and `reusable-release.yml` are called directly by
application caller jobs that need the `devsecops` job, so they run only after
every check passes. They sit outside the orchestrator so that only callers who
publish grant `packages: write` or `contents: write`. The orchestrator's `image`
job builds and scans an image but never pushes it.

`reusable-cleanup.yml` is called by its own workflows: the optional
`cleanup_dso.yaml` in an application, and `cleanup.yml` in this repository,
which cleans the runs of `ci.yml`. Both run on a daily schedule or a manual
start. They run separately from the pipeline, whether or not the pipeline
passed. Their `cleanup` job is the only job with `actions: write`, and the
pipeline caller boilerplate does not call it. `cleanup.yml` sets `all-branches` to `'true'`;
`cleanup_dso.yaml` does not.

## 3. Input mapping

All inputs are declared on the orchestrator and passed through unchanged. The one
exception is `deploy-environment`: when it is empty, `image`, `cd`, or
`cd-kubernetes` receives the environment chosen by the mapping. The orchestrator
also computes `package-chart` for `reusable-image-build.yml` from `deploy-type`
and `deploy-allowed`.

| Input | Type | Required | Default | Consumed by |
| --- | --- | --- | --- | --- |
| `runtime` | string | yes | | CI: `python`, `node`, or `none` |
| `runtime-version` | string | for `python` and `node` | `''` | CI |
| `working-directory` | string | no | `.` | CI: install, build, test only |
| `install-command` | string | no | `''` | CI |
| `build-command` | string | unless `skip-build` | `''` | CI |
| `skip-build` | boolean | no | `false` | CI; wins over `build-command` |
| `test-command` | string | unless `skip-tests` | `''` | CI |
| `skip-tests` | boolean | no | `false` | CI; wins over `test-command` |
| `artifact-path` | string | for deployment | `''` | CI; relative to repository root, **not** `working-directory` |
| `artifact-name` | string | no | `build-artifact` | CI, CD |
| `codeql-languages` | string | yes | | Security: comma-separated, or `none` |
| `codeql-build-mode` | string | no | `none` | Security: `none` or `autobuild` |
| `codeql-severity-threshold` | string | no | `'7.0'` | Security: 0 to 10 |
| `dependency-severity-threshold` | string | no | `high` | Security: `low`, `moderate`, `high`, or `critical` |
| `image-context` | string | no | `''` | Image: Docker build context with a tracked `Dockerfile`; empty builds no image |
| `image-severity-threshold` | string | no | `high` | Image: Trivy gate, `low`, `medium`, `high`, or `critical` |
| `image-ignore-unfixed` | boolean | no | `false` | Image: pass the gate when every finding has no released fix |
| `deploy-enabled` | boolean | no | `false` | Orchestrator |
| `deploy-from-mapping` | boolean | no | `false` | Initialization: choose the environment from `deployment-targets.json` by git ref; needs an empty `deploy-environment` |
| `deploy-environment` | string | for deployment unless `deploy-from-mapping` | `''` | CD; must be empty when `deploy-from-mapping` is true |
| `deploy-script` | string | for `script` deployment | `''` | CD; must be empty for `helm` |
| `deploy-type` | string | no | `script` | Orchestrator: `script` or `helm`; `helm` needs a private repository |
| `helm-chart` | string | for `helm` | `''` | Image and CD: chart directory, tracked in the application or inside `helm-chart-repository` |
| `helm-chart-repository` | string | no | `''` | Initialization and Image: public `<owner>/<name>` that holds the chart; set with the next two inputs |
| `helm-chart-ref` | string | with `helm-chart-repository` | `''` | Initialization and Image: 40-character lowercase commit SHA |
| `helm-values` | string | with `helm-chart-repository` | `''` | Initialization and Image: tracked values file in the application |
| `helm-release` | string | for `helm` | `''` | Image and CD: release name |
| `helm-namespace` | string | for `helm` | `''` | Image and CD: existing namespace |
| `image-from-artifact` | boolean | for `helm` | `false` | Image: copy the build package to `<image-context>/package` before the build; needs `image-context` and `artifact-path` |
| `deploy-branches` | string | no | `refs/heads/main` | Initialization: comma-separated exact refs, no globs; with `deploy-from-mapping` leave it empty or at the default, and it filters nothing |

| Secret | Required | Consumed by |
| --- | --- | --- |
| `gitleaks-license` | No; unused, kept for caller compatibility | None |

| Output | Produced by | Consumed by |
| --- | --- | --- |
| `artifact-sha256` | `reusable-ci.yml`, re-exported by the orchestrator | Job `image`, CD and release input `artifact-sha256` |
| `deploy-allowed` | Job `initialization` | Jobs `cd` and `cd-kubernetes` conditions; job `image` input `package-chart` |
| `deploy-environment` | Job `initialization`; set only when `deploy-from-mapping` is true and the ref may deploy | Jobs `image`, `cd`, `cd-kubernetes`, when the input `deploy-environment` is empty |
| `image` | `reusable-container.yml` | Caller; pushed reference with digest, empty when not pushed |
| `image`, `image-sha256`, `chart-sha256` | `reusable-image-build.yml`, called by orchestrator job `image` | Job `cd-kubernetes`; the two SHA-256 values are empty unless `helm` may deploy |

### reusable-container.yml inputs

| Input | Type | Required | Default | Notes |
| --- | --- | --- | --- | --- |
| `context` | string | yes | | Relative path; must hold a tracked `Dockerfile` |
| `image-name` | string | yes | | Pushed as `ghcr.io/<owner>/<repository>/<image-name>`, lowercased |
| `push` | boolean | no | `false` | Ignored on pull requests and schedules |
| `severity-threshold` | string | no | `high` | Trivy gate: `low`, `medium`, `high`, or `critical` |
| `ignore-unfixed` | boolean | no | `false` | Pass the gate when every finding has no released fix |

### reusable-release.yml inputs

| Input | Type | Required | Default | Notes |
| --- | --- | --- | --- | --- |
| `artifact-name` | string | no | `build-artifact` | Same value as the orchestrator call |
| `artifact-sha256` | string | yes | | Orchestrator output `artifact-sha256` |
| `asset-name` | string | yes | | Plain file name ending in `.zip` |

### reusable-cleanup.yml inputs

| Input | Type | Required | Default | Notes |
| --- | --- | --- | --- | --- |
| `older-than-minutes` | number | no | `30` | Delete runs that last finished more than this many minutes ago; a whole number from 1 to 43200 |
| `workflow-file` | string | no | `pipeline_dso.yaml` | File name, inside `.github/workflows`, of the workflow whose runs are cleaned |
| `dry-run` | string | no | `'true'` | Only the exact text `false` deletes; `true` lists the runs; any other text fails |
| `all-branches` | string | no | `'false'` | Only the exact text `true` deletes old completed runs of every branch, event, and source, except runs at a branch's latest commit; `false` keeps the feature-branch scope; any other text fails |

### reusable-image-build.yml inputs

| Input | Type | Required | Default | Notes |
| --- | --- | --- | --- | --- |
| `image-context` | string | no | `''` | Orchestrator input of the same name |
| `image-severity-threshold` | string | no | `high` | Orchestrator input of the same name |
| `image-ignore-unfixed` | boolean | no | `false` | Orchestrator input of the same name |
| `image-from-artifact` | boolean | no | `false` | Orchestrator input of the same name |
| `artifact-name` | string | no | `build-artifact` | Orchestrator input of the same name |
| `artifact-sha256` | string | no | `''` | Output of job `ci` |
| `package-chart` | boolean | no | `false` | Check the chart, then upload `helm-image` and `helm-chart`; the orchestrator sets it for `helm` when `deploy-allowed` is `true` |
| `helm-chart` | string | no | `''` | Needed with `package-chart` |
| `helm-chart-repository` | string | no | `''` | Orchestrator input of the same name |
| `helm-chart-ref` | string | no | `''` | Needed with `helm-chart-repository` |
| `helm-values` | string | no | `''` | Needed with `helm-chart-repository` |
| `helm-release` | string | no | `''` | Needed with `package-chart` |
| `helm-namespace` | string | no | `''` | Needed with `package-chart` |
| `deploy-environment` | string | no | `''` | Needed with `package-chart`; the input, or the mapped environment |

### reusable-cd-kubernetes.yml inputs

| Input | Type | Required | Default | Notes |
| --- | --- | --- | --- | --- |
| `image` | string | yes | | Output of job `image` |
| `image-sha256` | string | yes | | Output of job `image` |
| `chart-sha256` | string | yes | | Output of job `image` |
| `helm-release` | string | yes | | Orchestrator input of the same name |
| `helm-namespace` | string | yes | | Orchestrator input of the same name |
| `deploy-environment` | string | yes | | The input, or the mapped environment; an empty value skips the job |

## 4. Permissions

Workflow-level default is `contents: read` everywhere.

| Job | `actions` | `contents` | `id-token` | `pull-requests` | `security-events` |
| --- | --- | --- | --- | --- | --- |
| Caller job (must grant) | read | read | write | read | write |
| `initialization` | | read | | | |
| `ci` | | read | | | |
| `secrets` | | read | | | |
| `security` | read | read | | | write |
| `image` / `image` | | read | | | |
| `ghas-report` | | read | | | |
| `dependencies` | read | read | | | write |
| `cd` / `deploy` | read | read | write | | |
| `cd-kubernetes` / `deploy` | read | read | | | |

| Job | Permissions |
| --- | --- |
| `reusable-container.yml` caller job and `image` | `contents: read`, `packages: write` |
| `reusable-release.yml` caller job and `release` | `actions: read`, `contents: write` |
| `reusable-cleanup.yml` caller job and `cleanup` | `actions: write`, `contents: read`; the first lets the job delete runs, and also cancel and re-run them; the second lets it list branches and tags |
| `ci.yml` job `gate` | `actions: read`, so it can list the jobs of its own run; it also allows reading other runs, logs, and artifacts of this repository, and writes nothing |

The caller job must grant the full first row, even when deployment is disabled.
The `security` job does not request `pull-requests`; only the orchestrator call
grants it.

## 5. Stage behavior

### initialization

- **Runner:** GitHub-hosted
- **Needs:** None
- **Takes:** all validated inputs, source, pipeline files
- **Gives:** `deploy-allowed`, `deploy-environment`
- **What stops it:** an invalid input, file, mapping, or reference

Steps run in this order and the first failure stops the run.

1. Validates `runtime`, versions, and build and test settings.
2. Checks out the application source. With `deploy-from-mapping` on a tag, it
   fetches the full history, so the tag's commit can be checked against the
   default branch.
3. Sets up Python, which the deploy guard needs.
4. If `deploy-enabled` and `deploy-from-mapping` is false, requires
   `deploy-environment`, `deploy-script` (not for `helm`), `artifact-path`, and
   at least one `deploy-branches` entry in the form `refs/heads/<name>` or
   `refs/tags/<name>`.
5. If `deploy-enabled` and `deploy-from-mapping` is true, requires
   `deploy-script` (not for `helm`) and `artifact-path`, an empty
   `deploy-environment`, and `deploy-branches` that is empty or
   `refs/heads/main`.
6. If `deploy-enabled` and `deploy-from-mapping` is false, sets output
   `deploy-allowed` to `true` only when the event is not `pull_request`,
   `pull_request_target`, or `schedule` and `github.ref` exactly matches a
   `deploy-branches` entry. Otherwise it writes the reason to the job summary.
7. If `deploy-enabled` and `deploy-from-mapping` is true,
   `scripts/resolve_deploy_target.py` reads the mapping on every event, so a
   bad mapping fails on a pull request. It checks every target and fails when
   one is malformed or when two match the ref. `deploy-allowed` is `true` only
   for an event that can deploy and a ref that matches one target. Then
   `deploy-environment` holds that target's environment, and is empty
   otherwise. A mapped tag also needs its commit to be on `origin/<default
   branch>`; if not, or if that cannot be checked, the step fails.
8. On every run, `validate-deploy-type` requires `deploy-type` to be `script`
   or `helm`, and `image-from-artifact: true` to have `image-context` and
   `artifact-path`. For `helm` it also requires a private repository, an empty
   `deploy-script`, `image-from-artifact: true`, and valid release and namespace
   names. A chart in the application needs a tracked `Chart.yaml` and, when the
   environment is known, a tracked `values/<environment>.yaml`. For a shared
   chart it checks the form of `helm-chart-repository` and `helm-chart-ref`,
   requires `helm-values` to be a tracked regular file, and requires that
   `.shared-chart` does not exist. For every `deploy-type`, these three inputs
   must be set together.
9. If `deploy-enabled` and `deploy-type` is not `helm`, requires
   `deploy-script` to be a tracked `.sh` file.
10. Requires both files in `.github/pipeline/` with `version: 1`.
11. Lints every tracked `.yml` and `.yaml` under `.github/` with
    `yamllint --strict` and the central rules. Warnings fail, files need `---`,
    and inline `yamllint` directives are rejected.
12. Validates tracked JSON under `.github/`. Reads every `uses` key from the
    parsed YAML under `.github/` or `test/`, however it is written, and from the
    `action.yml` or `action.yaml` of every local action (`./` or `$/`) that a
    checked file uses, wherever it is stored, including nested ones, and checks
    that it is pinned to a full SHA (images to a digest), except the `@main`
    references below, and that remote commits exist. A file that does not parse
    fails if it is under the root `.github/`, is an `action.yml` or
    `action.yaml`, or contains `uses:`; any other is skipped with a notice.
    File names may hold any characters.

Mapping rules: a target has an `environment` (letters, digits, `.`, `_`, `/`,
`-`), `branchPatterns` for `refs/heads/`, and optional `tagPatterns` for
`refs/tags/`. A missing list is empty. A pattern uses the same characters plus
`*`, which matches any characters except `/`. It may not start with `refs/` or
hold `**`.

The application repository's own workflows are checked too. Any floating
reference fails the run, with one exception (section 8): a reusable workflow of
this repository (`.github/workflows/<name>.yml`) at exactly `@main`, called by a
job (`jobs.<id>.uses`) in the first YAML document of a file under
`.github/workflows/` or `.github/boilerplate/`, never by a step, from a later
document, or from another file. Composite actions, other repositories, and
other refs need a full SHA. This repository's own workflows may not use
`@main`; `tests/test_policy.py` checks this.

### ci

- **Runner:** GitHub-hosted
- **Needs:** `initialization`
- **Takes:** source, runtime, commands
- **Gives:** package, `artifact-sha256`
- **What stops it:** a failed install, build, test, or packaging

1. Validates `runtime`, versions, and build and test settings.
2. Runs install, build, and test with `bash -euo pipefail -c`.
3. If `artifact-path` is set, creates `package.tar.gz`, records its SHA-256, and
   uploads it as `artifact-name` (7-day retention).

Command inputs are executed as shell code. Set them only to fixed values in the
caller. Never build them from event data such as titles or branch names.

### security (all scans)

- **Runner:** GitHub-hosted
- **Needs:** `initialization`
- **Takes:** source, CodeQL inputs, thresholds
- **Gives:** `codeql-sarif`, `ghas-report`; `dependency-scan-results` on private repositories
- **What stops it:** a secret, a finding at the threshold, or a scanner error

### secrets

The Gitleaks CLI (version and SHA-256 pinned) scans the pull request range
`base.sha..head.sha`, or the full history on other events. It runs on every
event, whatever `codeql-languages` is.

### security and ghas-report

1. CodeQL analyzes and uploads artifact `codeql-sarif`.
2. `ghas-report` builds artifact `ghas-report`, then enforces the gate.

The gate fails on an unsuppressed finding with security severity at or above the
threshold, or with level `error` and no severity. It also fails when no SARIF
file exists. With `codeql-languages: none`, the job `security` passes with a
notice, `ghas-report` is skipped, and `secrets` still runs.

### dependencies

Runs in parallel with `secrets` and `security`, on every event.

1. Validates `dependency-severity-threshold`.
2. On `pull_request`, `dependency-review-action` fails on newly added
   dependencies with vulnerabilities at or above the threshold.
3. OSV-Scanner scans the whole checkout recursively. It runs from the image
   `ghcr.io/google/osv-scanner-action`, pinned by digest, with the source
   mounted read-only. Exit code 128 (no manifests or lockfiles) skips the
   remaining steps with a notice. Any other error fails the job.
4. Outside pull requests, the results are converted to SARIF and uploaded to
   code scanning with category `osv-scanner`. A private repository uploads
   `results.json` as artifact `dependency-scan-results` (1 day) instead.
5. `dependency_gate.py` fails on a vulnerability group at or above the
   threshold. It reads the group's CVSS score, then the advisory's severity
   label. A group with neither fails closed. On pull requests it reports only.

Suppress a finding only with an `osv-scanner.toml` entry that states a reason
and an expiry. Do not lower the threshold.

### image (orchestrator job)

- **Runner:** GitHub-hosted
- **Needs:** `initialization`, `ci`
- **Takes:** source, build package, chart, or a shared chart and a values file
- **Gives:** image name, two SHA-256 values, `image-scan-results`; for `helm`,
  `helm-image` and `helm-chart`
- **What stops it:** a failed build, scan, package check, or chart check

The job `image` calls `reusable-image-build.yml`, which holds the steps below.

The job `image` (`Image Build Step`) has no job-level `if`. It waits for `ci`
and is skipped only when `initialization` or `ci` did not succeed; `cd` and
`cd-kubernetes` need both and are then skipped too. It runs on pull requests
too and never pushes to a registry.

1. Without `image-context`, it passes and prints a notice that no image was
   built.
2. With `image-context`, it checks out the source. With
   `image-from-artifact: true`, it verifies and unpacks the build package and
   copies it to `<image-context>/package`, which must not exist.
3. It builds the image with the `build-scan-image` action, tagged
   `pipeline.invalid/image:<commit>-<run id>-<attempt>`. Trivy scans it for
   vulnerabilities at or above `image-severity-threshold`;
   `image-ignore-unfixed` works as in `reusable-container.yml`. The JSON results
   are uploaded as artifact `image-scan-results`.
4. With `deploy-type: helm` and `deploy-allowed` `true`, it prepares and checks
   the chart. For a shared chart, it first checks out `helm-chart-repository` at
   `helm-chart-ref` to `.shared-chart`, after the image build, so the chart
   cannot enter the image. `add-chart-values` then copies `helm-values` to
   `values/<environment>.yaml` in that copy. The job renders the chart
   and runs `scripts/chart_gate.py`: every image is the one just built or pinned
   with `@sha256:`. Then it uploads the scanned `image.tar` and the chart as
   `helm-image` and `helm-chart`. A failed scan or chart check stops the job
   before it uploads `helm-image` or `helm-chart`; `image-scan-results` is
   still uploaded.

Without `image-from-artifact`, the job uses only the checkout, so it sees no
build output. A Dockerfile that needs build output then must be multi-stage and
build it inside the image.

### cd

- **Runner:** GitHub-hosted
- **Needs:** `initialization`, `ci`, `security`, `image`
- **Takes:** package, SHA-256, `deploy-script`
- **Gives:** a deployment
- **What stops it:** its condition, environment rules, a wrong SHA-256, or a script error

Runs only when `deploy-enabled` is true, `deploy-type` is `script`,
`deploy-allowed` is `true`, the
environment name (the input `deploy-environment`, or the mapped one) is not
empty, `ci`, `security`, and `image` succeed, and the event is not
`pull_request`, `pull_request_target`, or `schedule`. The name check stops `cd`
from running without environment protection.

1. Binds to the GitHub environment. One deployment per environment at a time.
2. Requires `deploy-script` to be a tracked regular `.sh` file inside the
   repository.
3. `verify-package` downloads the package, verifies its SHA-256, and unpacks it.
4. Runs the script with `ARTIFACT_PATH` set to the unpacked directory and
   `DEPLOY_ENVIRONMENT` set to the environment name.

No secrets are passed to CD. The script should use OIDC for credentials.

Any failed step stops its job. Environment approval applies only if the
environment is configured to require it.

### cd-kubernetes

- **Runner:** Your VM
- **Needs:** `initialization`, `ci`, `security`, `image`
- **Takes:** `helm-chart`, `helm-image`, SHA-256 values
- **Gives:** a Helm release
- **What stops it:** either condition (the orchestrator's, or the second one in
  `reusable-cd-kubernetes.yml`: a non-empty `deploy-environment`, a private
  repository, and no `pull_request`, `pull_request_target`, or `schedule`
  event), environment rules, a wrong SHA-256, or a release not ready in 5
  minutes

The job `cd-kubernetes` calls `reusable-cd-kubernetes.yml`, which holds the
steps below.

Job `cd-kubernetes` (`Kubernetes Deployment Step`) has the same `needs` and
condition as `cd`, except that `deploy-type` is `helm` and the repository is
private. It runs on a self-hosted runner with the labels `self-hosted` and
`minikube`, for at most 20 minutes, and does not check out the source.

1. Binds to the GitHub environment. One deployment per environment at a time.
2. `verify-package` downloads `helm-chart` and `helm-image`, verifies both
   SHA-256 values from job `image`, and unpacks them.
3. `helm-release` installs Helm (version and SHA-256 pinned), loads the image
   into the minikube profile `minikube`, and runs `helm upgrade --install` with
   `--kube-context minikube`, `--reset-values`, `--rollback-on-failure`,
   `--wait`, and a 5-minute timeout. It runs no script from the application.

### image (reusable-container.yml)

1. Requires `context` to hold a tracked regular `Dockerfile` and validates the
   other inputs.
2. Builds with the plain Docker CLI, labelled with the source repository and
   commit.
3. Trivy, pinned by digest, scans the saved image for vulnerabilities at or
   above `severity-threshold`. Findings or a scanner error fail the job. With
   `ignore-unfixed: true`, findings that have no released fix do not fail it;
   any finding with a fix still does. The JSON results, unfixed findings
   included, are uploaded as artifact `trivy-results`.
4. If `push` is true and the event is not a pull request or schedule, logs in
   with `GITHUB_TOKEN` and pushes tags `sha-<commit>` and the sanitized ref
   name, then logs out. Output `image` is the pushed digest reference.

### release (reusable-release.yml)

1. Fails unless the event is a tag push.
2. `verify-package` downloads, verifies, and unpacks the package; the job zips
   its contents.
3. Creates a release for the tag with generated notes and attaches the zip and
   its `.sha256` file. It fails if the release already exists.

### cleanup (reusable-cleanup.yml)

Anything unclear is kept. Malformed data in the listing phase stops the job
before the first deletion. Each run is read again just before its own deletion,
and an error, a malformed response, or a refused deletion there stops the job
after earlier runs may already be gone.

1. Who can start it: the job runs only for `schedule`, or for
   `workflow_dispatch` on the default branch. GitHub runs schedules only from
   the default branch's file. A push, pull request, or manual start on a
   feature branch is skipped. This prevents mistakes, not attacks: someone
   with write access can already push a separate workflow that asks for
   `actions: write`.
2. Dry run: the `dry-run` input is a string. Only the exact text `false`
   deletes. `true` only lists the runs, and any other text, such as `False`,
   `no`, or `0`, stops the job before any `gh` call. In `cleanup_dso.yaml` and `cleanup.yml` a
   schedule passes `false`, and a manual start passes its checkbox, which is
   on by default. A caller that does not pass `dry-run` only lists.
   The `all-branches` input is validated the same way: only the exact text `true`
   or `false` is accepted, and any other text stops the job before any `gh` call.
3. Reading order: the repository and the workflow named by `workflow-file`
   (its path must be `.github/workflows/<file>`), then the runs of that
   workflow, then the branch list twice and the tag list twice, then each
   branch that has a candidate run. Runs are read before branches, so a branch
   created after the run list cannot look deleted. Reading branches and tags
   twice finds one that was deleted while the list was being read.
4. A run is deleted only when every row is true:

   | Check | Deleted only if |
   | --- | --- |
   | Workflow | It belongs to the workflow named by `workflow-file` |
   | State | `status` is `completed` and `updated_at` is more than `older-than-minutes` ago; exactly that age is kept |
   | Event | Unless `all-branches` is `true`: `push`, `pull_request`, or `workflow_dispatch`; other events, such as `release` and `merge_group`, are kept |
   | Repository | Unless `all-branches` is `true`: `head_repository.full_name` is this repository; a fork or a null repository is kept |
   | Name | Unless `all-branches` is `true`: `head_branch` is not null, the default branch, a protected branch, an existing tag, or a reserved name |
   | Commit | `head_sha` is not the latest commit of any existing branch |

5. Reserved names are always kept, whatever the letter case: `main`, `master`,
   `develop`, `release`, `release/*`, and `v*`. They cover the runs of deleted
   tags and deleted long-lived branches, which look like runs of deleted
   feature branches. Protection is
   read from the branch list and again from the single-branch endpoint, which
   also reports ruleset protection.
6. The finish time is `updated_at` in UTC, because the run API has no
   completion time. A later update only makes a run look newer, so it is kept
   longer.
7. The job stops before the first deletion on any `gh` error in the listing
   phase, a wrong page shape, a malformed run, branch, or tag, a run of
   another workflow, fewer unique runs than the first page's `total_count`, an
   empty branch list, a branch list without the default branch, or a workflow
   with another path.
8. Just before each deletion the run is read again. It is skipped when it is
   no longer completed or its `updated_at` changed.
9. At most 200 runs are deleted per call, oldest first, one second apart. The
   rest waits for the next run. Any `gh` error fails the job; an error at a
   deletion leaves the runs deleted before it gone.

### gate (ci.yml)

The job `gate` (`Pipeline Gate`) always runs, with two steps in this order:

1. `Require every job to succeed` decides. It passes only when every job in
   `needs` succeeded.
2. `List job results` always runs, also after step 1 fails. It calls
   `job-summary`, which lists every other job of the run attempt with its
   result, link, duration, and failed step. Failed, cancelled, timed out,
   unknown, and still running jobs are always visible; succeeded and skipped
   jobs are in a collapsed section.

The headline passed or failed comes only from the outcome of step 1, never
from the list. If the list cannot be built (`gh` missing, an error, no answer
within 60 seconds, an unexpected or incomplete response, a list without exactly
one job named like the gate, or a summary file that cannot be written), the
step prints a warning and ends successfully, so the decision of step 1 stands. A bug in the script, wrong wiring, or an action that
cannot be loaded fails the job.

## 6. Artifacts

| Name | Produced by | Consumed by | Retention |
| --- | --- | --- | --- |
| `artifact-name` input | `ci` | `image` with `image-from-artifact`, `deploy` | 7 days |
| `helm-image` | `image` in `reusable-image-build.yml` | `cd-kubernetes` | 1 day |
| `helm-chart` | `image` in `reusable-image-build.yml` | `cd-kubernetes` | 1 day |
| `dependency-scan-results` | `dependencies`, private repositories only | People | 1 day |
| `codeql-sarif` | `security` | `ghas-report` | 1 day |
| `ghas-report` | `ghas-report` | People | 1 day |
| `trivy-results` | `image` in `reusable-container.yml` | People | 1 day |
| `image-scan-results` | `image` in `reusable-image-build.yml` | People | 1 day |

On a public repository any signed-in user can download artifacts.
`codeql-sarif`, `ghas-report`, `trivy-results`, and `image-scan-results` list
unfixed findings, so they are kept for 1 day only. This is an accepted risk;
the Security tab remains the restricted view.

## 7. Onboard an application

1. Choose `node`, `python`, or `container`, and copy
   `.github/boilerplate/<stack>/.github` to the root of the application. If
   the application already has a `.github` folder, add the three files to it
   and do not overwrite others. Commit them with LF line endings.
2. Supply the files the stack needs, in the repository root:

   | Stack | The application must have |
   | --- | --- |
   | `node` | `package.json` with `build` and `test` scripts, `package-lock.json` (needed by `npm ci`), and a build that writes to `dist` |
   | `python` | `pyproject.toml`; `requirements.txt` with exact versions and hashes for every package, including `build`, the build backend (for example `setuptools`), and their dependencies; at least one `test*.py` that `unittest` finds from the root; no `build.py` in the root, because it would hide the `build` package |
   | `container` | A tracked `Dockerfile` that is not a symlink and builds everything it needs from the checkout. Pin base images to a digest, and add a `.dockerignore` that excludes `.git`. The pipeline does not check either |
3. Keep `@main` to get central changes on the next run, or replace `main` with
   a reviewed full commit SHA. Read the exception in section 8 first.
4. Set the inputs in section 3. To pick the environment from the git ref, set
   `deploy-from-mapping: true` and leave `deploy-environment` empty; edit
   `.github/pipeline/deployment-targets.json` first.
5. Pin every other action the application uses to a full SHA.
6. From this repository, run `python scripts/check_caller.py <app>` until it
   passes. On success it lists the GitHub settings in steps 7 and 8.
7. Add a branch ruleset that requires pull requests on protected branches.
8. Before enabling deployment, create the GitHub environment with required
   reviewers and allowed branches. A missing environment is created without
   protection. With the default mapping, protect `staging` for branch `main` and
   `production` for tags `v*`, each with reviewers. Add a tag ruleset for `v*`
   so that only trusted people can create or move these tags. Each environment
   has its own OIDC subject, so the cloud trust policy must allow each one
   separately.
9. Optional: to publish an image or a release, add a caller job that
   `needs: devsecops` and calls `reusable-container.yml` or
   `reusable-release.yml` at the same ref, with the permissions in section 4.
   For releases, add `tags` to the caller's `push` trigger and gate the job on
   `startsWith(github.ref, 'refs/tags/')`. A package pushed for the first time
   is private; make it public in the package settings if users pull it. The
   caller boilerplate already triggers on `v*` tags.
   To delete old runs of feature branches, copy
   `.github/boilerplate/cleanup_dso.yaml` to the application's
   `.github/workflows/`, keep `@main` or replace it with a reviewed full commit
   SHA, and set `workflow-file` to the pipeline's file name. Run
   `python scripts/check_caller.py <app>` until it passes, then merge. Before
   the first 02:00 MYT, start the workflow by hand with `dry-run` on and read
   the list. Read section 8 first: deletion is permanent.

To deploy a Helm chart to minikube (`deploy-type: helm`):

1. Keep the source and the `Dockerfile` in one private repository. Keep the
   chart there too, or use a chart from a public repository.
2. The chart holds `Chart.yaml`, takes the
   application image from `image.repository` and `image.tag`, and does not set
   `imagePullPolicy: Always` for it. Pin every other image with `@sha256:`.
   A chart in the application also holds `values/<environment>.yaml`. A shared
   chart must not have `values`, and its repository must not hold a symbolic
   link.
3. The `Dockerfile` copies from `package/`, not from the source tree.
4. Set `artifact-path`, `image-context`, `image-from-artifact: true`,
   `helm-chart`, `helm-release`, and `helm-namespace`; leave `deploy-script`
   empty. Create the namespace first. For a shared chart, also set these inputs:

   | Input | Example |
   | --- | --- |
   | `helm-chart-repository` | `khairulrezz4/my-helmchart-template` |
   | `helm-chart-ref` | `f8499de80f857db1d7d94cab90f8df2d2d15939d` |
   | `helm-chart` | `charts/app` |
   | `helm-values` | `deploy/values.yaml` |

   Review the chart at that commit before you set or change `helm-chart-ref`.
   Do not put secrets in the values file.
5. An environment name may not hold `/`.
6. Without a GitHub Code Security license, call the pipeline on pushes only
   (`dependency-review-action` fails on pull requests) and set
   `codeql-languages: none`.
7. Register the runner only on this repository, with the labels `self-hosted`
   and `minikube`. Read the limits in section 8 first.

Check names change when a caller moves to this version: `Security` is now
`Secret scan` and `CodeQL scan`, the image check is now
`Image Build Step / Build and scan image`, and the Kubernetes check is now
`Kubernetes Deployment Step / Kubernetes deployment`. Update the caller's
required checks in its branch ruleset, or merges wait for checks that no longer
exist.

## 8. Limits to know

### General

- `$/` action references need runner 2.336.0 or newer and are not available on
  GitHub Enterprise Server.
- `scripts/check_caller.py` runs only when someone runs it; the pipeline does
  not check its own caller.
- Direct pushes are blocked only by repository rulesets.
- `codeql-sarif`, `ghas-report`, and `image-scan-results` are fixed artifact
  names. Calling the orchestrator more than once in one run (matrix or
  monorepo) is expected to collide.
- The boilerplate is checked as files only. `ci.yml` does not run an
  application made from it, and `scripts/check_caller.py` does not check the
  files the application must supply.
- The `container` boilerplate runs no tests and no CodeQL. Secret, dependency,
  and image scans still run. Set `test-command` and `codeql-languages` when the
  repository holds source code.
- The `container` boilerplate cannot deploy as it is: deployment needs an
  `artifact-path`.

### Initialization

- The YAML check in the pipeline is `yamllint`: syntax and style, not workflow
  semantics. `tests/test_policy.py` checks this repository's workflows, not an
  application's.
- The reference check reads `.github/` and `test/` directories, and follows
  local actions from there. It does not read an action stored elsewhere that
  no checked file uses (for example one published for other repositories, or a
  vendored copy), an action in a submodule, or an action created or checked
  out during the run. It does not check the `image` of a Docker action or the
  `FROM` lines of a Dockerfile.
- `build-list.json` drives nothing. In `deployment-targets.json`, only
  `environment`, `branchPatterns`, and `tagPatterns` are used, and only when
  `deploy-from-mapping` is true. `deployCommand`, `requiresApproval`,
  `provider`, and `target` are neither executed nor enforced.

### Security

- CodeQL on a private repository needs a GitHub code security license.
- OSV-Scanner only reads manifests and lockfiles it recognizes. A repository
  without one gets no dependency scan, only a notice.
- On pull requests the OSV gate reports only, so a newly disclosed
  vulnerability in an unchanged dependency does not block unrelated work.
  The next push or weekly schedule enforces it.
- A vulnerability with no CVSS score and no severity label blocks the
  pipeline.
- `dependency-review-action` needs the dependency graph, which is on by default
  for public repositories.

### Image

- When `ci` fails, `image` is skipped, and a skipped required check counts as
  passed. A ruleset must require the build job too.
- The chart check rejects the words `lookup`, `Capabilities`, `IsInstall`,
  `IsUpgrade`, and `Revision` anywhere in a chart file, packaged charts
  (`.tgz`), and CRD schemas with a property named `containers` or `image`.
- The chart check also rejects rendered YAML with duplicate keys, `<<` merge
  keys, non-string keys, or `!!set`, `!!omap`, or `!!pairs` tags, and any
  `image` key that is not an image, such as ConfigMap data. The image of a
  chart test pod must be pinned too.
- The word filter catches mistakes, not a deliberate bypass, because the
  deployment renders the chart again. Images under other keys, such as
  `containerImage`, are not checked.
- SBOM and artifact provenance are not implemented, for packages or images.
- The self-test image has no packages, so it does not test a Trivy finding.

### Deployment

- `deploy-branches` matches exact refs only. Approvals for deployment come
  only from the GitHub environment settings.
- The mapping is read from the commit that is running, so whoever can change
  it on a branch can change it for that run. Environment rules and the tag
  ruleset are the real boundary. The check that a tag's commit is on the
  default branch catches mistakes, not attackers.
- A new tag on an old `main` commit deploys that old code.
- A tag run builds the package again, so `production` does not get the exact
  package that was tested in `staging`.
- `ci.yml` does not exercise deployment, and does not test the `helm` path.
- The weekly schedule in the caller boilerplate runs every check but never
  deploys.
- An approval that outlasts the 7-day retention leaves no package to deploy.

### Kubernetes deployment

- It is not verified that a `schedule` event carries `repository.private`.
  Without it, a scheduled `helm` run fails in `initialization`, and a private
  `script` caller still uploads OSV results to code scanning. Neither deploys.
- A `helm` deployment that waits longer than 1 day finds no artifact.
- Old images stay in minikube. A rollback needs them.
- A job killed during `helm upgrade` can leave the release pending.
- The runner's Linux user must own the minikube profile `minikube` and be in the
  `docker` group, which gives root-level power inside the VM. The runner must be
  version 2.336.0 or newer.
- Never attach the runner to a public repository, and remove it before the
  repository becomes public.
- A direct call to `reusable-cd-kubernetes.yml` skips the orchestrator's ref
  guard, scans, and chart check. Only its own conditions (a non-empty
  `deploy-environment`, a private repository, and no pull request or schedule),
  the SHA-256 checks, and the environment rules still apply.
- A shared chart must be in a public repository. A private one, a wrong name, or
  a missing commit fails in the job `image`, not in `initialization`.
- A shared chart uses one values file for every environment. The application's
  security scans do not read the shared chart; only the chart check does, and it
  checks images, not other settings.
- GitHub can serve a commit of a fork through the original repository's name.
  Take `helm-chart-ref` from the chart repository's own branch history.

### Container image publishing

- `trivy-results` is a fixed artifact name: one `reusable-container.yml` call
  per run.
- Image pushes reuse tags: the ref-name tag moves to the newest commit. Pull
  by `sha-<commit>` tag or digest for a fixed image.
- Nothing self-tests `reusable-container.yml` or `reusable-release.yml` in
  `ci.yml`.
- `reusable-container.yml` builds and scans again before it pushes, so the
  pushed image is not the one the orchestrator's `image` job built.

### Cleanup

- Run cleanup deletion is permanent. It removes the logs and artifacts of a
  run, including the scan reports of earlier commits. A failed scan's evidence
  can be gone the next day without a later passing run. Code scanning alerts
  are stored separately; the secret scan and Trivy output exist only in the
  runs.
- Do not use cleanup where an unprotected branch deploys.
- `actions: write` also allows cancelling and re-running runs. It exists only
  on the cleanup job and its caller jobs.
- Cleanup cannot tell the runs of a deleted tag that does not start with `v`
  from the runs of a deleted branch, so it deletes them. The caller boilerplate
  starts tag runs only for `v*`.
- A formerly protected branch that is deleted and is not a reserved name is
  treated as a deleted feature branch.
- Unless `all-branches` is `true`, a branch with a reserved name or the name of
  an existing tag is never cleaned, and fork runs are never cleaned.
- A branch created at, or moved back to, an old commit while the job runs can
  lose that commit's old runs. The push starts a new run.
- One call deletes at most 200 runs, and all calls in a repository share the
  `GITHUB_TOKEN` limit of about 1,000 requests per hour. A large backlog
  clears over several days.
- Runs of a renamed workflow file may belong to another workflow and stay.
- Schedules can start late, and GitHub disables them in a public repository
  with no activity for 60 days.
- One run that GitHub refuses to delete fails the job every day until someone
  handles it.
- `ci.yml` does not exercise `reusable-cleanup.yml`. `cleanup.yml` runs it
  with `all-branches` against this repository's `ci.yml` runs, only on its
  schedule or a manual start, so the Gitleaks or Trivy result of any run not at
  a branch's latest commit, including on `main` and from forks, can be gone the
  next day.
- With `all-branches`, old runs of the default branch, protected branches, tags,
  forks, and other events lose their logs and artifacts, including scan,
  deployment, and release evidence. Set it only where that history is not
  needed.

### Pipeline Gate

- The job list of `Pipeline Gate` is information only. `Changelog updated` is
  listed, but the gate does not require it, so its failure does not fail the
  gate. The list reads the API, which can show a finished job as still running
  for a few seconds.

### Exception: callers may use @main

| Field | Value |
| --- | --- |
| Owner | `khairulrezz4` |
| Review by | 07-03-2027 (DD-MM-YYYY): renew it, or return the boilerplate to a SHA |
| Scope | All reusable workflows of this repository, called by applications' jobs, in the first YAML document of files under `.github/workflows/` or `.github/boilerplate/`, at exactly `@main`. Not steps, composite actions, other repositories, or this repository's own workflows |
| Risk | A bad or malicious merge to `main` reaches every `@main` caller on its next run, with the permissions that caller job grants. For cleanup callers, a bad merge can change which runs the next scheduled run deletes, and deletion is permanent |
| Compensating control | Verified 08-12-2026: the ruleset for `main` requires a pull request and `Pipeline Gate`, with no bypass actors, but requires 0 approving reviews, so CI is the only enforced check. Callers can pin a SHA at any time |

Nothing enforces the review date. A cloud trust policy that checks the
OIDC claim `job_workflow_ref` sees `@refs/heads/main` for these callers.

## 9. Changing the pipeline

1. Reuse or extend a reusable workflow or composite action. Do not copy jobs or
   steps. Put new step logic in `.github/actions/<name>/action.yml` with a
   `CONTEXT.md` next to it, add it to section 1, and pass values as inputs, not
   as `${{ }}` inside `run`. Before you change an existing one, run
   `python scripts/show_callers.py <name>` to list its callers in this
   repository.
2. When adding an input, declare it in the reusable workflow **and** the
   orchestrator, pass it through, and update section 3.
3. When a job needs a new permission, grant it on the job, the orchestrator
   call, the caller boilerplate, and `ci.yml`. Update section 4.
4. Update this guide and `CHANGELOG.md` in the same change.
5. Run `python -m unittest discover -s tests -v`. `tests/test_policy.py`
   fails when sections 3 and 4 or the section 2 flow drift from the workflows,
   and on unpinned references, `${{ }}` in `run`, missing timeouts, broad
   permissions, or a loosened gate default. On
   pull requests, `ci.yml` also fails when `CHANGELOG.md` is unchanged.
6. Merge by pull request. `@main` callers get the change on their next run,
   with no step of their own. A new required input, a new permission, a renamed
   check, or a removed input or output breaks them at once: prefer an optional
   input with a default, and otherwise agree the change with each caller before
   the merge. To undo a bad merge, revert it on `main`. Then move SHA-pinned
   callers to the new reviewed SHA.

To add a stack, keep one orchestrator call and add the language to
`codeql-languages`. Add one `ci.yml` job that calls
`./.github/workflows/reusable-ci.yml` with its own `artifact-name`. The
`gate` job must need it; a test checks this.
