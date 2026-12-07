# validate-ci-inputs

Catches missing build and test settings early, before any other work starts.

- **Used by:** `DEVSECOPS_WORKFLOW_MAIN.yml`, `reusable-ci.yml`
- **Needs:** nothing; it runs before the checkout
- **Fails when:** `runtime` is not supported, its version is missing, or a build or test command is empty without `skip-build` or `skip-tests`
