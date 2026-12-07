# dependency-scan

Checks the application's dependencies for known vulnerabilities.

- **Used by:** `reusable-security.yml`
- **Needs:** a checkout, Docker and Python, and `security-events: write` to upload results
- **On pull requests:** dependency review blocks newly added vulnerable dependencies; OSV-Scanner only reports
- **On other events:** OSV-Scanner blocks, and its results go to code scanning
- **Fails when:** a scanner fails, or a blocking finding is at or above `dependency-severity-threshold`. No manifest or lockfile gives a notice, not a failure.
