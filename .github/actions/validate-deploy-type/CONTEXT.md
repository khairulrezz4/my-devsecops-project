# validate-deploy-type

Checks `deploy-type` and, for `helm`, that the deployment can work at all, before anything is built. It does not deploy.

- **Used by:** `DEVSECOPS_WORKFLOW_MAIN.yml`
- **Runs when:** always
- **Needs:** a checkout
- **Produces:** nothing
- **Fails when:** `image-from-artifact` lacks `image-context` or `artifact-path`, or `deploy-type` is not `script` or `helm`. With `helm`: the repository is not private, `deploy-script` is set, `image-from-artifact` is not `true`, a release, namespace, or chart input is invalid, or `Chart.yaml` or `values/<environment>.yaml` is not a tracked regular file.
