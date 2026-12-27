import shutil
import subprocess
import sys
import tempfile
import unittest
from itertools import combinations
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_caller

HEAD = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
BOILERPLATE_PIPELINE = (ROOT / ".github/boilerplate/node/.github/workflows/pipeline_dso.yaml").read_text(encoding="utf-8")
CALLER = BOILERPLATE_PIPELINE.replace("@main", f"@{HEAD}")
ORCHESTRATOR = yaml.safe_load((ROOT / ".github/workflows/DEVSECOPS_WORKFLOW_MAIN.yml").read_text(encoding="utf-8"))
CLEANUP_BOILERPLATE = (ROOT / ".github/boilerplate/cleanup_dso.yaml").read_text(encoding="utf-8")
CLEANUP = CLEANUP_BOILERPLATE.replace("@main", f"@{HEAD}")
BUILD = '{"version": 1, "artifacts": [{"name": "web-dist", "path": "dist"}]}'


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

    def test_filled_boilerplate_passes(self):
        build = '{"version": 1, "artifacts": [{"name": "web-dist", "path": "dist"}]}'
        self.assertEqual(self.check(extra={".github/pipeline/build-list.json": build}), [])

    def test_refs_other_than_main_or_a_full_sha_fail(self):
        for ref in ("REPLACE_WITH_RELEASE_SHA", "Main", "develop", "refs/heads/main", "main-x", "v1"):
            with self.subTest(ref), mock.patch.object(check_caller, "central_main", side_effect=AssertionError):
                self.assertFails(self.check(BOILERPLATE_PIPELINE.replace("@main", f"@{ref}")), "full commit SHA")

    def test_unknown_sha_fails(self):
        self.assertFails(self.check(BOILERPLATE_PIPELINE.replace("@main", "@" + "0" * 40)), "not found at")

    def test_boilerplate_at_main_passes_when_main_is_fetched(self):
        with mock.patch.object(check_caller, "central_main", return_value=HEAD):
            self.assertEqual(self.check(BOILERPLATE_PIPELINE, extra={".github/pipeline/build-list.json": BUILD}), [])

    def test_main_that_cannot_be_fetched_fails(self):
        with mock.patch.object(check_caller, "central_main", return_value=None):
            self.assertFails(self.check(BOILERPLATE_PIPELINE), "could not fetch main")

    def test_central_main_returns_none_when_the_fetch_fails(self):
        with mock.patch.object(check_caller.subprocess, "run", return_value=mock.Mock(returncode=128, stdout="")) as run:
            self.assertIsNone(check_caller.central_main.__wrapped__(ROOT))
        self.assertEqual(run.call_count, 1)

    def test_central_main_returns_the_fetched_commit(self):
        results = [mock.Mock(returncode=0), mock.Mock(returncode=0, stdout=f"{HEAD}\n")]
        with mock.patch.object(check_caller.subprocess, "run", side_effect=results) as run:
            self.assertEqual(check_caller.central_main.__wrapped__(ROOT), HEAD)
        self.assertEqual(
            run.call_args_list[0].args[0],
            ["git", "-C", str(ROOT), "fetch", "--quiet", "--no-tags", "https://github.com/khairulrezz4/my-devsecops-project.git", "refs/heads/main"],
        )

    def test_wrong_case_owner_at_main_fails(self):
        with mock.patch.object(check_caller, "central_main", side_effect=AssertionError):
            self.assertFails(self.check(BOILERPLATE_PIPELINE.replace("khairulrezz4/", "Khairulrezz4/")), "not pinned to a full 40-character SHA")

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

    def mapped(self, script="deploy.sh", environment="''"):
        caller = CALLER.replace("deploy-enabled: false", "deploy-enabled: true\n      deploy-from-mapping: true")
        return caller.replace("deploy-script: ''", f"deploy-script: '{script}'").replace("deploy-environment: ''", f"deploy-environment: {environment}")

    def check_mapped(self, caller, orchestrator=ORCHESTRATOR):
        with mock.patch.object(check_caller, "show", return_value=orchestrator):
            return self.check(caller, extra={".github/pipeline/build-list.json": BUILD})

    def test_deploy_from_mapping_passes_with_script_and_empty_environment(self):
        self.assertEqual(self.check_mapped(self.mapped()), [])

    def test_deploy_from_mapping_without_script_fails(self):
        self.assertFails(self.check_mapped(self.mapped(script="")), "deploy-from-mapping needs deploy-script and an empty deploy-environment")

    def test_deploy_from_mapping_with_environment_fails(self):
        self.assertFails(self.check_mapped(self.mapped(environment="staging")), "deploy-from-mapping needs deploy-script and an empty deploy-environment")

    def test_deploy_from_mapping_is_rejected_when_the_workflow_lacks_the_input(self):
        older = yaml.safe_load(yaml.safe_dump(ORCHESTRATOR))
        del older[True]["workflow_call"]["inputs"]["deploy-from-mapping"]
        self.assertFails(self.check_mapped(self.mapped(), older), "'deploy-from-mapping' is not declared")

    HELM = {"helm-chart": "chart", "helm-release": "web", "helm-namespace": "web", "image-from-artifact": "true"}

    def helm(self, mapping=False, omit=None, **overrides):
        caller = self.mapped(script="") if mapping else CALLER.replace("deploy-enabled: false", "deploy-enabled: true")
        if not mapping:
            caller = caller.replace("deploy-environment: ''", "deploy-environment: staging")
        values = {**self.HELM, "image-context": ".", **overrides}
        values.pop(omit, None)
        document = yaml.safe_load(caller)
        passed = document["jobs"]["devsecops"]["with"]
        passed.pop(omit, None)
        passed["deploy-type"] = "helm"
        passed.update({key: yaml.safe_load(value) for key, value in values.items()})
        document["on"] = document.pop(True)
        return yaml.safe_dump(document, sort_keys=False)

    def test_helm_caller_passes_in_list_and_mapping_mode(self):
        for mapping in (False, True):
            with self.subTest(mapping=mapping):
                self.assertEqual(self.check_mapped(self.helm(mapping)), [])

    def test_helm_caller_with_a_deploy_script_fails(self):
        self.assertFails(self.check_mapped(self.helm(**{"deploy-script": "deploy.sh"})), "needs an empty deploy-script")

    def test_helm_caller_without_a_required_input_fails(self):
        for key in ("helm-chart", "helm-release", "helm-namespace", "artifact-path", "image-context", "image-from-artifact"):
            with self.subTest(key):
                self.assertFails(self.check_mapped(self.helm(omit=key)), f"deploy-type helm needs {key}")
        self.assertFails(self.check_mapped(self.helm(**{"image-from-artifact": "false"})), "image-from-artifact: true")

    SHARED = {"helm-chart-repository": "owner/charts", "helm-chart-ref": "a" * 40, "helm-values": "deploy/values.yaml"}

    def test_shared_chart_inputs_must_be_set_together(self):
        self.assertEqual(self.check_mapped(self.helm(**self.SHARED)), [])
        for count in (1, 2):
            for keys in combinations(self.SHARED, count):
                for deploy_type in ("helm", "script"):
                    with self.subTest(keys=keys, deploy_type=deploy_type):
                        caller = self.helm(**{key: self.SHARED[key] for key in keys}, **{"deploy-type": deploy_type})
                        self.assertFails(self.check_mapped(caller), "must be set together")

    def test_shared_chart_caller_without_a_required_input_fails(self):
        for key in ("helm-chart", "helm-release", "helm-namespace", "artifact-path", "image-context"):
            with self.subTest(key):
                self.assertFails(self.check_mapped(self.helm(omit=key, **self.SHARED)), f"deploy-type helm needs {key}")

    def check_cleanup(self, cleanup=CLEANUP):
        # HEAD still holds the old cleanup inputs before this change is committed, so read the working tree.
        def working_tree(central, commit, path):
            return yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))

        with mock.patch.object(check_caller, "show", side_effect=working_tree):
            return self.check(extra={".github/workflows/cleanup_dso.yaml": cleanup, ".github/pipeline/build-list.json": BUILD})

    def test_filled_cleanup_boilerplate_passes(self):
        self.assertEqual(self.check_cleanup(), [])

    def test_cleanup_boilerplate_at_main_passes_when_main_is_fetched(self):
        with mock.patch.object(check_caller, "central_main", return_value=HEAD):
            self.assertEqual(self.check_cleanup(CLEANUP_BOILERPLATE), [])

    def test_cleanup_at_another_ref_fails(self):
        self.assertFails(self.check_cleanup(CLEANUP.replace(HEAD, "develop")), "full commit SHA")

    def test_cleanup_job_without_contents_read_fails(self):
        errors = self.check_cleanup(CLEANUP.replace("      contents: read\n", "", 1))
        self.assertFails(errors, "permissions must be exactly")

    def test_secrets_inherit_fails(self):
        caller = CALLER.replace("    with:\n      runtime: node", "    secrets: inherit\n    with:\n      runtime: node")
        self.assertFails(self.check(caller), "not 'inherit'")

    def test_unpinned_application_action_fails(self):
        extra = {".github/workflows/lint.yml": "on: push\npermissions:\n  contents: read\njobs:\n  l:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n"}
        self.assertFails(self.check(extra=extra), "lint.yml: line 8")

    def test_central_composite_action_at_main_fails(self):
        extra = {".github/workflows/lint.yml": "on: push\npermissions:\n  contents: read\njobs:\n  l:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: khairulrezz4/my-devsecops-project/.github/actions/secret-scan@main\n"}
        self.assertFails(self.check(extra=extra), "lint.yml: line 8")

    def lint(self, steps_or_jobs):
        return {".github/workflows/lint.yml": "on: push\npermissions:\n  contents: read\njobs:\n  l:\n    runs-on: ubuntu-latest\n" + steps_or_jobs}

    def test_inline_step_reference_fails(self):
        self.assertFails(self.check(extra=self.lint("    steps: [{uses: actions/checkout@main}]\n")), "lint.yml: line 7")

    def test_central_workflow_at_main_in_a_step_fails(self):
        extra = self.lint("    steps:\n      - uses: khairulrezz4/my-devsecops-project/.github/workflows/reusable-cleanup.yml@main\n")
        self.assertFails(self.check(extra=extra), "lint.yml: line 8")

    def test_duplicate_job_uses_are_all_checked(self):
        workflow = "khairulrezz4/my-devsecops-project/.github/workflows/reusable-cleanup.yml"
        extra = {".github/workflows/lint.yml": f"on: push\npermissions:\n  contents: read\njobs:\n  l:\n    uses: {workflow}@develop\n    uses: {workflow}@main\n"}
        with mock.patch.object(check_caller, "central_main", return_value=HEAD):
            self.assertFails(self.check(extra=extra), "lint.yml: line 6")

    def test_boilerplate_ref_with_a_comment_character_fails(self):
        with mock.patch.object(check_caller, "central_main", side_effect=AssertionError):
            self.assertFails(self.check(BOILERPLATE_PIPELINE.replace("@main", "@main#x")), "full commit SHA")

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
