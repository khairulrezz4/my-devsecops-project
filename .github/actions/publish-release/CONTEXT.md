# publish-release

Zips the verified package and publishes it as a GitHub release for the current tag.

- **Used by:** `reusable-release.yml`
- **Needs:** `validate-release` and `verify-package` to run first, and a token with `contents: write`
- **Produces:** a release with the zip file and its `.sha256` file
- **Fails when:** the tag does not exist or already has a release
