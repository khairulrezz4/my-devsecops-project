# setup-runtime

Installs the requested Python or Node.js version. With `runtime: none`, it does nothing.

- **Used by:** `DEVSECOPS_WORKFLOW_MAIN.yml`, `reusable-ci.yml`, `reusable-cleanup.yml`, `reusable-image-build.yml`
- **Needs:** inputs already checked; this action does not validate them
- **Fails when:** the requested version cannot be installed
- **To support another language:** add its setup step here and its name in `validate-ci-inputs`
