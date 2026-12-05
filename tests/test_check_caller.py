import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_caller

HEAD = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
TEMPLATE = (ROOT / ".github/templates/pipeline_dso.yaml").read_text(encoding="utf-8")
CALLER = TEMPLATE.replace("REPLACE_WITH_RELEASE_SHA", HEAD)


class CallerTests(unittest.TestCase):
    def check(self, caller=CALLER, pipeline=True, extra=None):
        with tempfile.TemporaryDirectory() as directory:
            app = Path(directory)
            (app / ".github/workflows").mkdir(parents=True)
            (app / ".github/workflows/pipeline_dso.yaml").write_text(caller, encoding="utf-8")
            if pipeline:
                shutil.copytree(ROOT / ".github/pipeline", app / ".github/pipeline")
            for name, text in (extra or {}).items():
                (app / name).parent.mkdir(parents=True, exist_ok=True)
                (app / name).write_text(text, encoding="utf-8")
            return check_caller.check_app(app, ROOT)

    def assertFails(self, errors, fragment):
        self.assertTrue(any(fragment in e for e in errors), errors)

    def test_filled_template_passes(self):
        build = '{"version": 1, "artifacts": [{"name": "web-dist", "path": "dist"}]}'
        self.assertEqual(self.check(extra={".github/pipeline/build-list.json": build}), [])

    def test_placeholder_sha_fails(self):
        self.assertFails(self.check(TEMPLATE), "full commit SHA")

    def test_unknown_sha_fails(self):
        self.assertFails(self.check(TEMPLATE.replace("REPLACE_WITH_RELEASE_SHA", "0" * 40)), "not found at")

    def test_undeclared_input_fails(self):
        self.assertFails(self.check(CALLER.replace("      deploy-enabled: false", "      deploy-enabled: false\n      bogus: x")), "'bogus' is not declared")

    def test_missing_required_input_fails(self):
        self.assertFails(self.check(CALLER.replace("      codeql-languages: javascript-typescript\n", "")), "required input 'codeql-languages'")

    def test_permission_drift_fails(self):
        self.assertFails(self.check(CALLER.replace("      pull-requests: read", "      pull-requests: write")), "permissions must be exactly")
        self.assertFails(self.check(CALLER.replace("      id-token: write\n", "")), "permissions must be exactly")

    def test_workflow_default_permissions_fail(self):
        self.assertFails(self.check(CALLER.replace("permissions:\n  contents: read\n", "permissions: write-all\n", 1)), "exactly {contents: read}")

    def test_deploy_without_environment_fails(self):
        self.assertFails(self.check(CALLER.replace("deploy-enabled: false", "deploy-enabled: true")), "deploy-enabled needs")

    def test_secrets_inherit_fails(self):
        caller = CALLER.replace("    with:\n      runtime: node", "    secrets: inherit\n    with:\n      runtime: node")
        self.assertFails(self.check(caller), "not 'inherit'")

    def test_unpinned_application_action_fails(self):
        extra = {".github/workflows/lint.yml": "on: push\npermissions:\n  contents: read\njobs:\n  l:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n"}
        self.assertFails(self.check(extra=extra), "lint.yml: line 8")

    def test_missing_pipeline_json_fails(self):
        self.assertFails(self.check(pipeline=False), "build-list.json")

    def test_build_list_must_match_artifact_path(self):
        caller = CALLER.replace("      artifact-path: dist", "      artifact-path: ./dist/")
        build = '{"version": 1, "artifacts": [{"name": "web-dist", "path": "dist"}]}'
        self.assertEqual(self.check(caller, extra={".github/pipeline/build-list.json": build}), [])
        self.assertFails(self.check(caller), "path 'dist' to match artifact-path")

    def test_no_central_call_fails(self):
        self.assertFails(self.check("on: push\npermissions:\n  contents: read\njobs: {}\n"), "no workflow calls")


if __name__ == "__main__":
    unittest.main()
