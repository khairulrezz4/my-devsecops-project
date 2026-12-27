# verify-package

Downloads the build package and proves it is the one the build job created, before it is deployed or released.

- **Used by:** `reusable-cd.yml`, `reusable-cd-kubernetes.yml`, `reusable-image-build.yml`, `reusable-release.yml`
- **Needs:** the package and SHA-256 from `package-artifact`
- **Produces:** the unpacked files in `$RUNNER_TEMP/<directory>` (default `artifact`)
- **Fails when:** `directory` is invalid or already exists, the package is missing, or its SHA-256 does not match
