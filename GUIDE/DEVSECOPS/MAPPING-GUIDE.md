# DevSecOps reusable workflow mapping guide

This guide is the source of truth for how the reusable pipeline in this
repository is wired. If it disagrees with a workflow file, the workflow shows
the actual behavior: fix whichever is wrong in the same change.

## 1. File map

| File | Role | Called by |
| --- | --- | --- |
| `.github/templates/pipeline_dso.yaml` | Caller template, copied into an application repository | Application events |
| `.github/workflows/DEVSECOPS_WORKFLOW_MAIN.yml` | Orchestrator (`workflow_call`) | Caller template, `ci.yml` |
| `.github/workflows/reusable-ci.yml` | Build, test, package | Orchestrator job `ci` |
| `.github/workflows/reusable-security.yml` | Secret scan, CodeQL, dependency scan, severity gates | Orchestrator job `security` |
| `.github/workflows/reusable-cd.yml` | Verify package and deploy | Orchestrator job `cd` |
| `.github/workflows/ci.yml` | Self-test of this repository | Push, pull request, manual |
| `scripts/validate_pipeline_references.py` | JSON syntax and pinned `uses:` check | Job `initialization` |
| `scripts/validate_pipeline_config.py` | JSON schema check | Job `initialization` |
| `scripts/codeql_report.py` | HTML and PDF report from SARIF | Job `ghas-report` |
| `scripts/codeql_gate.py` | Severity gate | Job `ghas-report` |
| `scripts/dependency_gate.py` | Dependency severity gate from OSV-Scanner JSON | Job `dependencies` |
| `scripts/check_docs.py` | Changelog and guide file map check | `tests/test_check_docs.py`, Changelog-agent |
| `.github/pipeline/build-list.json` | Build intent (schema-checked only) | Job `initialization` |
| `.github/pipeline/deployment-targets.json` | Environment intent (schema-checked only) | Job `initialization` |
| `tests/test_scripts.py` | Tests for the gates and reference check | `ci.yml` job `scripts` |
| `tests/fixtures/osv-results.json` | Synthetic OSV-Scanner results for the dependency gate tests | `tests/test_scripts.py` |
| `tests/test_check_docs.py` | Tests for the document check, including this repository's documents | `ci.yml` job `scripts` |
| `POC/python/` | Sample application used by the self-test | `ci.yml` job `pipeline` |
| `.github/dependabot.yml` | Weekly action updates, 7-day cooldown | Dependabot |

## 2. Architecture and call chain

### DevSecOps architecture

```mermaid
flowchart LR
    CODE["Commit or<br/>pull request"] --> INIT["1. Initialization"]
    INIT --> CI["2a. Build and test"]
    INIT --> SEC["2b. Security scan"]
    CI --> CD["3. Deploy"]
    SEC --> CD
```

| Stage | Job | Controls | Gaps (not implemented or manual) |
| --- | --- | --- | --- |
| Commit or pull request | | Branch ruleset (repository setting) | Planning and threat modelling |
| Initialization | `initialization` | YAML syntax, JSON, pinned references, configuration | Template format check |
| Build and test | `ci` | Build, test, package SHA-256 | |
| Security scan | `security`, `ghas-report`, `dependencies` | Gitleaks, CodeQL, dependency review, OSV-Scanner, severity gates | SBOM, provenance |
| Deploy | `cd` | Opt-in, branch guard, never on pull requests or schedules, environment rules, SHA-256 check | Monitoring, rollback |

### Operational flowchart

Triggers are those in the caller template.

```mermaid
flowchart TD
    DEV["Developer commits on a branch"] --> EV{"Event"}
    EV -->|"push to any branch"| INIT
    EV -->|"pull request to main,<br/>develop, release/**"| INIT
    EV -->|"manual dispatch"| INIT
    EV -->|"weekly schedule"| INIT

    subgraph INIT["1. Initialization Step (always first)"]
        Y{"YAML syntax valid?"}
        T{"Follows the DevSecOps<br/>pipeline template?<br/>(not implemented)"}:::manual
        C{"JSON, pinned references,<br/>configuration valid?"}
        Y -->|yes| T
        T -.->|yes| C
    end

    Y -->|no| FIX
    T -.->|no| FIX
    C -->|no| FIX
    C -->|yes| RUN["2. ci and security in parallel"]
    RUN --> OK{"ci, security,<br/>severity gate pass?"}
    OK -->|no| FIX["Fix the cause<br/>do not weaken the gate"]
    FIX --> DEV
    OK -->|yes| PR{"Pull request event?"}
    PR -->|yes| REVIEW["Review and merge<br/>(repository ruleset)"]:::manual
    REVIEW -->|"merge creates a push"| EV
    PR -->|no| EN{"deploy-enabled?"}
    EN -->|no| DONE["Checks complete"]
    EN -->|yes| BR{"Not a schedule and ref<br/>in deploy-branches?"}
    BR -->|no| DONE
    BR -->|yes| ENV{"Environment rules allow?"}
    ENV -->|no| BLOCK["Deployment blocked"]
    ENV -->|yes| DEPLOY["Verify package and deploy"]
    DEPLOY --> HEALTH{"Release healthy?<br/>(manual check)"}:::manual
    HEALTH -->|yes| WATCH["Operate and monitor"]:::manual
    HEALTH -->|no| ROLL["Roll back with the provider"]:::manual
    ROLL --> DEV
    WATCH -.->|"feedback"| DEV

    classDef manual stroke-dasharray: 5 5
```

With `deploy-enabled: true`, only a push or manual dispatch on a ref listed in
`deploy-branches` (default `refs/heads/main`) reaches `cd`. Other refs skip
`cd` with a notice; they do not fail the run. The environment's allowed
branches and reviewers are a second layer.

### Call chain

```mermaid
flowchart TD
    subgraph APP["Application repository"]
        CALLER["pipeline_dso.yaml<br/>job: devsecops"]
    end
    subgraph SELF["This repository self-test"]
        SELFTEST["ci.yml<br/>job: pipeline"]
        UNIT["ci.yml<br/>job: scripts"]
    end
    CALLER -->|"uses @40-character SHA"| MAIN["DEVSECOPS_WORKFLOW_MAIN.yml"]
    SELFTEST -->|"uses ./ path"| MAIN
    MAIN --> INIT["job: initialization"]
    INIT -->|needs| CI["job: ci"]
    INIT -->|needs| SEC["job: security"]
    CI -->|needs| CD["job: cd"]
    SEC -->|needs| CD
    INIT -->|"needs: deploy-allowed"| CD
    CI -.->|calls| RCI["reusable-ci.yml<br/>job: ci"]
    SEC -.->|calls| RSEC["reusable-security.yml<br/>job: security"]
    RSEC -->|needs| GHAS["job: ghas-report"]
    SEC -.->|calls| RDEP["reusable-security.yml<br/>job: dependencies"]
    RDEP -.->|runs| DGATE["dependency_gate.py"]
    CD -.->|calls| RCD["reusable-cd.yml<br/>job: deploy"]
    INIT -.->|runs| VAL["validate_pipeline_references.py<br/>validate_pipeline_config.py"]
    GHAS -.->|runs| GATE["codeql_report.py<br/>codeql_gate.py"]
    UNIT -.->|runs| TESTS["tests/"]
```

`ci` and `security` run in parallel. The orchestrator calls the other reusable
workflows by `./` path, so they come from the same commit as the orchestrator.
Scripts are checked out from `job.workflow_repository` at `job.workflow_sha`,
so they match that commit too. Application repositories do not copy scripts.

## 3. Input mapping

All inputs are declared on the orchestrator and passed through unchanged.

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
| `deploy-enabled` | boolean | no | `false` | Orchestrator |
| `deploy-environment` | string | for deployment | `''` | CD |
| `deploy-script` | string | for deployment | `''` | CD |
| `deploy-branches` | string | no | `refs/heads/main` | Initialization: comma-separated exact refs, no globs |

| Secret | Required | Consumed by |
| --- | --- | --- |
| `gitleaks-license` | Organization-owned repositories | Security |

| Output | Produced by | Consumed by |
| --- | --- | --- |
| `artifact-sha256` | `reusable-ci.yml` | CD input `artifact-sha256` |
| `deploy-allowed` | Job `initialization` | Job `cd` condition |

The orchestrator itself declares no outputs.

### Data flow

```mermaid
flowchart LR
    IN["Caller inputs"] --> MAIN["Orchestrator"]
    SECRET["Secret: gitleaks-license"] --> MAIN
    MAIN -->|"deploy-enabled, deploy-environment,<br/>deploy-script, deploy-branches,<br/>artifact-path"| INIT["initialization"]
    INIT -->|"output: deploy-allowed"| CD
    MAIN -->|"runtime*, working-directory,<br/>install, build, test, skip-*,<br/>artifact-path, artifact-name"| CI["reusable-ci.yml"]
    MAIN -->|"codeql-languages, codeql-build-mode,<br/>codeql-severity-threshold,<br/>dependency-severity-threshold,<br/>gitleaks-license"| SEC["reusable-security.yml"]
    MAIN -->|"artifact-name, deploy-script,<br/>deploy-environment"| CD["reusable-cd.yml"]
    CI -->|"output: artifact-sha256"| CD
```

## 4. Permissions

Workflow-level default is `contents: read` everywhere.

| Job | `actions` | `contents` | `id-token` | `pull-requests` | `security-events` |
| --- | --- | --- | --- | --- | --- |
| Caller job (must grant) | read | read | write | read | write |
| `initialization` | | read | | | |
| `ci` | | read | | | |
| `security` | read | read | | read | write |
| `ghas-report` | | read | | | |
| `dependencies` | read | read | | | write |
| `cd` / `deploy` | read | read | write | | |

The caller job must grant the full first row, even when deployment is disabled.

## 5. Stage behavior

### initialization

1. Checks out the application source, then the pipeline tooling, which is moved
   to `$RUNNER_TEMP/dso`.
2. If `deploy-enabled`, requires `deploy-environment`, `deploy-script`,
   `artifact-path`, and at least one `deploy-branches` entry in the form
   `refs/heads/<name>` or `refs/tags/<name>`.
3. If `deploy-enabled`, sets output `deploy-allowed` to `true` only when the
   event is not `pull_request`, `pull_request_target`, or `schedule` and
   `github.ref` exactly matches a `deploy-branches` entry. Otherwise it writes
   the reason to the job summary.
4. Parses every tracked `.yml` and `.yaml` under `.github/`.
5. Validates tracked JSON under `.github/`. Checks that `uses:` references in
   YAML under `.github/` or `test/` are pinned to a full SHA (images to a
   digest) and that remote commits exist.
6. Requires both files in `.github/pipeline/` with `version: 1`.

The application repository's own workflows are checked too. Any floating
reference fails the run. The `@REPLACE_WITH_RELEASE_SHA` placeholder is
accepted only inside a `templates/` directory.

### ci

1. Validates `runtime`, versions, and build and test settings.
2. Runs install, build, and test with `bash -euo pipefail -c`.
3. If `artifact-path` is set, creates `package.tar.gz`, records its SHA-256, and
   uploads it as `artifact-name` (7-day retention).

Command inputs are executed as shell code. Set them only to fixed values in the
caller. Never build them from event data such as titles or branch names.

### security and ghas-report

1. Gitleaks scans with full history checked out.
2. CodeQL analyzes and uploads artifact `codeql-sarif`.
3. `ghas-report` builds artifact `ghas-report`, then enforces the gate.

The gate fails on an unsuppressed finding with security severity at or above the
threshold, or with level `error` and no severity. It also fails when no SARIF
file exists. With `codeql-languages: none`, CodeQL and `ghas-report` are
skipped and Gitleaks still runs.

### dependencies

Runs in parallel with `security`, on every event.

1. Validates `dependency-severity-threshold`.
2. On `pull_request`, `dependency-review-action` fails on newly added
   dependencies with vulnerabilities at or above the threshold.
3. OSV-Scanner scans the whole checkout recursively. It runs from the image
   `ghcr.io/google/osv-scanner-action`, pinned by digest, with the source
   mounted read-only. Exit code 128 (no manifests or lockfiles) skips the
   remaining steps with a notice. Any other error fails the job.
4. Outside pull requests, the results are converted to SARIF and uploaded to
   code scanning with category `osv-scanner`.
5. `dependency_gate.py` fails on a vulnerability group at or above the
   threshold. It reads the group's CVSS score, then the advisory's severity
   label. A group with neither fails closed. On pull requests it reports only.

Suppress a finding only with an `osv-scanner.toml` entry that states a reason
and an expiry. Do not lower the threshold.

### cd

Runs only when `deploy-enabled` is true, `deploy-allowed` is `true`, `ci` and
`security` succeed, and the event is not `pull_request`,
`pull_request_target`, or `schedule`.

1. Binds to the GitHub environment. One deployment per environment at a time.
2. Requires `deploy-script` to be a tracked regular `.sh` file inside the
   repository.
3. Downloads the package, verifies its SHA-256, and unpacks it.
4. Runs the script with `ARTIFACT_PATH` set to the unpacked directory.

No secrets are passed to CD. The script should use OIDC for credentials.

### Detailed flow

Any failed step stops its job. `cd` starts only after `ci` and `security`
succeed.

```mermaid
flowchart TD
    EVENT["Workflow event"] --> I1

    subgraph INIT["initialization"]
        I1["Check out source and tooling"] --> I2{"deploy-enabled?"}
        I2 -->|yes| I3["Require environment, script,<br/>artifact-path, deploy-branches"]
        I3 --> IG["Set deploy-allowed from<br/>event and deploy-branches"]
        I2 -->|no| I4["Parse YAML under .github"]
        IG --> I4
        I4 -.-> IT["Check template format<br/>(not implemented)"]:::manual
        IT -.-> I5
        I4 --> I5["Validate JSON and pinned references"]
        I5 --> I6["Validate pipeline configuration"]
    end

    I6 --> C1
    I6 --> S1
    I6 --> P1

    subgraph CI["ci"]
        C1["Validate inputs"] --> C2["Check out, set up runtime"]
        C2 --> C3["Install, build, test"]
        C3 --> C4{"artifact-path set?"}
        C4 -->|yes| C5["Package, record SHA-256, upload"]
        C4 -->|no| C6["CI done"]
        C5 --> C6
    end

    subgraph SEC["security"]
        S1["Check out full history"] --> S2["Gitleaks"]
        S2 --> S3{"codeql-languages is none?"}
        S3 -->|no| S4["CodeQL init, optional autobuild, analyze"]
        S4 --> S5["Upload codeql-sarif"]
    end

    subgraph DEP["dependencies"]
        P1{"Pull request?"} -->|yes| P2["Dependency review"]
        P1 -->|no| P3
        P2 --> P3["OSV-Scanner"]
        P3 --> P4{"Manifests found?"}
        P4 -->|yes| P5["SARIF to code scanning<br/>(not on pull requests)"]
        P5 --> P6{"Dependency gate<br/>(report only on pull requests)"}
    end

    subgraph GHAS["ghas-report"]
        G1["Download codeql-sarif"] --> G2["Build and upload HTML and PDF report"]
        G2 --> G3{"Severity gate"}
    end

    S5 --> G1
    S3 -->|yes| J
    G3 -->|pass| J
    G3 -->|fail| STOP["Pipeline fails"]
    P4 -->|no| J
    P6 -->|pass| J
    P6 -->|fail| STOP
    C6 --> J{"ci and security succeeded,<br/>deploy-enabled, deploy-allowed,<br/>not a pull request or schedule?"}
    J -->|no| END["No deployment"]
    J -->|yes| D1

    subgraph CD["cd"]
        D1{"Environment protection rules"} -->|approved| D2["Check out, validate deploy-script"]
        D2 --> D3["Download package"]
        D3 --> D4{"SHA-256 matches?"}
        D4 -->|yes| D5["Unpack and run deploy-script"]
    end

    D1 -->|rejected| STOP
    D4 -->|no| STOP
    I4 -->|"invalid YAML"| STOP
    I5 -->|invalid| STOP
    I6 -->|invalid| STOP

    classDef manual stroke-dasharray: 5 5
```

The diagram shows only the main failure paths. Environment approval applies only
if the environment is configured to require it.

## 6. Artifacts

| Name | Produced by | Consumed by | Retention |
| --- | --- | --- | --- |
| `artifact-name` input | `ci` | `deploy` | 7 days |
| `codeql-sarif` | `security` | `ghas-report` | 1 day |
| `ghas-report` | `ghas-report` | People | 1 day |

On a public repository any signed-in user can download artifacts. `codeql-sarif`
and `ghas-report` list unfixed findings, so they are kept for 1 day only. This
is an accepted risk; the Security tab remains the restricted view.

```mermaid
sequenceDiagram
    participant CI as ci
    participant SEC as security
    participant GHAS as ghas-report
    participant STORE as Artifact storage
    participant CD as deploy
    par
        CI->>STORE: Upload package (artifact-name)
        CI-->>CD: artifact-sha256 output
    and
        SEC->>STORE: Upload codeql-sarif
        STORE->>GHAS: Download codeql-sarif
        GHAS->>STORE: Upload ghas-report
    end
    STORE->>CD: Download package
    CD->>CD: Verify SHA-256
```

## 7. Onboard an application

1. Copy `.github/templates/pipeline_dso.yaml` to the application's
   `.github/workflows/`.
2. Copy both files from `.github/pipeline/`.
3. Replace `REPLACE_WITH_RELEASE_SHA` with a reviewed commit SHA.
4. Set the inputs in section 3.
5. Pin the application's own actions to full SHAs.
6. Add a branch ruleset that requires pull requests on protected branches.
7. Before enabling deployment, create the GitHub environment with required
   reviewers and allowed branches. A missing environment is created without
   protection.

## 8. Limits to know

- The YAML check is a syntax parse only, not a lint.
- Nothing checks that an application's pipeline follows
  `.github/templates/pipeline_dso.yaml`.
- The JSON files do not drive anything. `buildCommand`, `branchPatterns`,
  `deployCommand`, and `requiresApproval` are neither executed nor enforced.
- `deploy-branches` matches exact refs only. Approvals for deployment come
  only from the GitHub environment settings.
- The weekly schedule in the caller template runs every check but never
  deploys.
- Direct pushes are blocked only by repository rulesets.
- `codeql-sarif` and `ghas-report` are fixed artifact names. Calling the
  orchestrator more than once in one run (matrix or monorepo) is expected to
  collide.
- An approval that outlasts the 7-day retention leaves no package to deploy.
- CodeQL on a private repository needs a GitHub code security license.
- SBOM and artifact provenance are not implemented.
- OSV-Scanner only reads manifests and lockfiles it recognizes. A repository
  without one gets no dependency scan, only a notice.
- On pull requests the OSV gate reports only, so a newly disclosed
  vulnerability in an unchanged dependency does not block unrelated work.
  The next push or weekly schedule enforces it.
- A vulnerability with no CVSS score and no severity label blocks the
  pipeline.
- `dependency-review-action` needs the dependency graph, which is on by default
  for public repositories.

## 9. Changing the pipeline

1. Reuse or extend a reusable workflow. Do not copy jobs.
2. When adding an input, declare it in the reusable workflow **and** the
   orchestrator, pass it through, and update section 3.
3. When a job needs a new permission, grant it on the job, the orchestrator
   call, the caller template, and `ci.yml`. Update section 4.
4. Run `python -m unittest discover -s tests -v`.
5. Update this guide and `CHANGELOG.md` in the same change, then run
   `python scripts/check_docs.py`.
6. Merge by pull request, then move callers to the new reviewed SHA.
