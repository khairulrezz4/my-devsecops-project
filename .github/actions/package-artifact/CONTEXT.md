# package-artifact

Packs the build output into one archive and records its SHA-256, so later jobs can prove they use the same package.

- **Used by:** `reusable-ci.yml`
- **Needs:** finished build output at `artifact-path`
- **Produces:** the uploaded package, kept for 7 days, and output `sha256`
- **Fails when:** the build output is missing or empty
