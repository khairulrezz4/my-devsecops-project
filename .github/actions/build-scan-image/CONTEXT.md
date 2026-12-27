# build-scan-image

Builds a container image from the application's Dockerfile and scans it with Trivy before anything can push it.

- **Used by:** `DEVSECOPS_WORKFLOW_MAIN.yml`, `reusable-container.yml`
- **Needs:** a checkout with a tracked `Dockerfile` in `context`. With `package-path`, it copies that directory to `<context>/package` before the build, which must not exist.
- **Produces:** the local image and the Trivy results artifact
- **Fails when:** an input is invalid, the build or scan fails, or a vulnerability is at or above `severity-threshold`. With `ignore-unfixed: true`, it passes if no finding has a released fix.
