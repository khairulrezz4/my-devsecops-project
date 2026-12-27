# add-chart-values

Checks the shared chart that the job fetched to `.shared-chart`, and copies the application's values file into it. It does not fetch, render, or deploy.

- **Used by:** `reusable-image-build.yml`
- **Runs when:** `package-chart` is true and `helm-chart-repository` is set
- **Needs:** a checkout of the application, and the chart repository checked out to `.shared-chart`
- **Produces:** `values/<environment>.yaml` in the fetched chart. It deletes `.shared-chart/.git`.
- **Fails when:** an input is invalid, the values file is not a tracked regular file, `.shared-chart` is not at the given commit or holds a symbolic link, or the chart has no `Chart.yaml` or already has `values`. A failed check changes nothing.
