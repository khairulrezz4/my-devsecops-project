# codeql-scan

Scans the application's source code for security problems with CodeQL. It only scans; `codeql-report` applies the gate.

- **Used by:** `reusable-security.yml`
- **Needs:** a checkout and a token with `security-events: write`
- **Produces:** code scanning results and artifact `codeql-sarif`
- **Fails when:** CodeQL cannot analyze the code or no results are written
