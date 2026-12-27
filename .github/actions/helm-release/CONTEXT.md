# helm-release

Renders and checks a chart before anything is uploaded (`render`), or loads the scanned image into minikube and deploys the chart (`deploy`). Both modes pass the same arguments to Helm.

- **Used by:** `reusable-cd-kubernetes.yml`, `reusable-image-build.yml`
- **Needs:** the chart directory and the image name. `render` needs Python 3.12. `deploy` needs minikube with the profile `minikube`, and `$RUNNER_TEMP/helm-image/image.tar`.
- **Produces:** `render`: nothing outside `$RUNNER_TEMP`. `deploy`: the Helm release.
- **Fails when:** an input is invalid; `render`: `scripts/chart_gate.py` rejects the chart or a manifest; `deploy`: the image load fails, or the release does not become ready in 5 minutes, and Helm then rolls it back.
