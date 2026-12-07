# validate-release

Stops a release that does not come from a pushed tag or has invalid inputs.

- **Used by:** `reusable-release.yml`
- **Needs:** nothing; it runs before the package is downloaded
- **Fails when:** the event is not a tag push, `asset-name` is not a plain `.zip` name, or `artifact-sha256` is not a SHA-256
