# deploy-guard

Checks the deployment inputs and decides whether this event and git ref may deploy. It does not deploy.

- **Used by:** `DEVSECOPS_WORKFLOW_MAIN.yml`
- **Runs when:** `deploy-enabled` is true
- **Needs:** a checkout. With `deploy-from-mapping: true`, also Python, `.github/pipeline/deployment-targets.json`, and full history on a tag.
- **Produces:** `allowed`, and `environment` when the mapping chose one
- **Skips deployment when:** the event is a pull request or schedule, or the ref is not listed or mapped
- **Fails when:** inputs or the mapping are invalid, or a mapped tag is not on the default branch. Only `deploy-type: helm` may omit `deploy-script`.
