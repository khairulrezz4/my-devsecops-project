# validate-deploy-script

Makes sure the deployment script is a real file committed in the repository, before it can run.

- **Used by:** `DEVSECOPS_WORKFLOW_MAIN.yml`, `reusable-cd.yml`
- **Needs:** a checkout
- **Fails when:** the path is not a relative `.sh` path inside the repository, or the file is untracked or a symbolic link
- **Does not:** run the script or check what it does
