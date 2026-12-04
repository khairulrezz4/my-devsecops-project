# my-devsecops-project

Security-focused DevSecOps starter project.

Reference guides are in `GUIDES/`:

- `GUIDES/PIPELINE_OVERVIEW.md` explains the complete pipeline flow and
  application setup.
- `GUIDES/DEVSECOPS_WORKFLOW_GUIDE.md` explains repository layout and rollout.
- `GUIDES/AGENT_GUIDE.md` defines safe workflow-editing expectations.
- `GUIDES/SECURITY_GATES_GUIDE.md` documents current and planned security gates.

## CI/CD workflows

`DEVSECOPS_WORKFLOW_MAIN.yml` orchestrates the reusable workflows:

- `reusable-ci.yml` sets up the runtime, builds, tests, and optionally
  packages and uploads an artifact.
- `reusable-security.yml` runs Gitleaks, CodeQL, and the CodeQL severity gate.
- `reusable-cd.yml` verifies the package SHA-256 and runs a tracked deploy
  script through a protected GitHub environment.
- `ci.yml` is this repository's self-test.
- `.github/templates/pipeline_dso.yaml` is the caller template.

## Using the template

1. Copy `.github/templates/pipeline_dso.yaml` to the application repository's
   `.github/workflows/` directory.
2. Copy both JSON files from `.github/pipeline/`.
3. Replace `REPLACE_WITH_RELEASE_SHA` with a reviewed release commit SHA.
4. Set `runtime`, `runtime-version`, the commands, and `codeql-languages`.
   Use `skip-build`, `skip-tests`, or `codeql-languages: none` to opt out.
5. Pin the application's own actions to full commit SHAs. The pipeline rejects
   floating references.
6. Add a branch ruleset requiring pull requests on protected branches. The
   pipeline does not block direct pushes.
7. For organization repositories, pass the `gitleaks-license` secret.

The caller job must grant `actions: read`, `contents: read`, `id-token: write`,
`pull-requests: read`, and `security-events: write`. CodeQL on a private
repository also needs a GitHub code security license.

The JSON files are schema-checked only. Nothing executes or enforces their
contents, including `requiresApproval`.

## Deployment

Create the GitHub environment with required reviewers and allowed branches
**before** setting `deploy-enabled: true`. GitHub creates a missing environment
without any protection.

`deploy-script` names a tracked `.sh` file. It receives `ARTIFACT_PATH` and
should obtain cloud credentials through OIDC. Deployment never runs for pull
requests.

Keep credentials out of the JSON files.

The Python pipeline POC is in `POC/python`. Its test caller is
`.github/workflows/ci.yml`; it builds `app.py`, runs the unit test, and
uploads `POC/python/dist` as the `python-poc` artifact. Deployment is disabled
for this POC.
