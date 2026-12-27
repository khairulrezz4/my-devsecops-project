# validate-deploy-type

Checks `deploy-type` and, for `helm`, that the deployment can work at all, before anything is built. It does not deploy.

- **Used by:** `DEVSECOPS_WORKFLOW_MAIN.yml`
- **Runs when:** always
- **Needs:** a checkout
- **Produces:** nothing
- **Fails when:** only one or two of `helm-chart-repository`, `helm-chart-ref`, and `helm-values` are set, `image-from-artifact` lacks `image-context` or `artifact-path`, or `deploy-type` is not `script` or `helm`. With `helm`: the repository is not private, `deploy-script` is set, `image-from-artifact` is not `true`, or a release, namespace, or chart input is invalid. For a chart in the application, also when `Chart.yaml` or `values/<environment>.yaml` is not a tracked regular file. For a shared chart, also when `helm-values` is not a tracked regular file or `.shared-chart` exists. It does not check that the shared repository or commit exists.
