# validate-pipeline

Checks the application's own pipeline files before the build starts.

- **Used by:** `DEVSECOPS_WORKFLOW_MAIN.yml`
- **Needs:** a checkout, Python 3.12 and network access
- **Checks:** the JSON files in `.github/pipeline/`, YAML style, JSON syntax, and that every action is pinned to a full commit SHA that exists
- **Fails when:** any check fails or a file turns off a lint rule inline
- **Other files here:** `yamllint.yml` holds the lint rules; `requirements.txt` pins yamllint
