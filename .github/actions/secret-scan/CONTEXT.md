# secret-scan

Looks for committed passwords, tokens and keys with Gitleaks. Found values are redacted in the log.

- **Used by:** `reusable-security.yml`
- **Needs:** a checkout with full history
- **Scans:** only the pull request's commits on a pull request, the full history otherwise
- **Fails when:** a secret is found, or the Gitleaks download does not match its pinned SHA-256
- **If it finds a secret:** revoke and rotate it; deleting it from the code is not enough
