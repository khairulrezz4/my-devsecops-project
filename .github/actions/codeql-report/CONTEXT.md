# codeql-report

Turns the CodeQL results into an HTML and PDF report, then applies the severity gate.

- **Used by:** `reusable-security.yml`
- **Needs:** Python and the `codeql-sarif` artifact from `codeql-scan`
- **Produces:** artifact `ghas-report`, uploaded before the gate so that a failed run still has its report
- **Fails when:** results are missing, or a finding is at or above `codeql-severity-threshold`
