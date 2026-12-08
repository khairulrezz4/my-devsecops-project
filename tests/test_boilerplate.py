"""Boilerplate: each stack passes the caller check, and none can drift or weaken unnoticed."""

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_caller
from validate_pipeline_config import BUILD_LIST, DEPLOYMENT_TARGETS

BOILERPLATE = ROOT / ".github/boilerplate"
PIPELINE = Path(".github/workflows/pipeline_dso.yaml")
COMMON = {
    "dependency-severity-threshold": "high",
    "deploy-enabled": False,
    "deploy-environment": "",
    "deploy-script": "",
    "deploy-branches": "refs/heads/main",
}
INPUTS = {
    "node": {
        "runtime": "node",
        "runtime-version": "22",
        "install-command": "npm ci",
        "build-command": "npm run build",
        "test-command": "npm test",
        "artifact-path": "dist",
        "artifact-name": "web-dist",
        "codeql-languages": "javascript-typescript",
    },
    "python": {
        "runtime": "python",
        "runtime-version": "3.12",
        "install-command": "python -m pip install --require-hashes -r requirements.txt",
        "build-command": "python -m build --no-isolation",
        "test-command": "python -m unittest discover",
        "artifact-path": "dist",
        "artifact-name": "dist",
        "codeql-languages": "python",
    },
    "container": {
        "runtime": "none",
        "skip-build": True,
        "skip-tests": True,
        "codeql-languages": "none",
        "image-context": ".",
    },
}
ARTIFACTS = {
    "node": [{"name": "web-dist", "path": "dist"}],
    "python": [{"name": "dist", "path": "dist"}],
    "container": [],
}


def text(stack):
    return (BOILERPLATE / stack / PIPELINE).read_text(encoding="utf-8")


def jobs(stack):
    return yaml.safe_load(text(stack))["jobs"]


def shared(stack):
    """Return the part that must be the same everywhere: warnings, triggers, permissions, and the central call."""
    return text(stack).partition("\n#\n")[2].partition("    with:\n")[0]


class BoilerplateTests(unittest.TestCase):
    def test_only_the_expected_files_exist(self):
        found = {path.relative_to(BOILERPLATE).as_posix() for path in BOILERPLATE.rglob("*") if path.is_file()}
        expected = {(Path(name) / path).as_posix() for name in INPUTS for path in (PIPELINE, BUILD_LIST, DEPLOYMENT_TARGETS)}
        self.assertEqual(found, expected | {"cleanup_dso.yaml"})

    def test_every_stack_passes_the_caller_check(self):
        # Read the working tree, so boilerplate is checked against the workflows of the same change, without network.
        def working_tree(central, commit, path):
            return yaml.safe_load((central / path).read_text(encoding="utf-8"))

        for name in INPUTS:
            with (
                self.subTest(name),
                mock.patch.object(check_caller, "central_main", return_value="main"),
                mock.patch.object(check_caller, "show", side_effect=working_tree),
            ):
                self.assertEqual(check_caller.check_app(BOILERPLATE / name, ROOT), [])

    def test_inputs_are_exact(self):
        for name, inputs in INPUTS.items():
            with self.subTest(name):
                job = jobs(name)["devsecops"]
                self.assertEqual(job["with"], {**inputs, **COMMON})
                self.assertEqual(set(job), {"name", "permissions", "uses", "with"})
                self.assertEqual(set(jobs(name)), {"devsecops"})
                # PyYAML reads the `on` key as True.
                self.assertEqual(set(yaml.safe_load(text(name))), {True, "name", "permissions", "concurrency", "jobs"})

    def test_stacks_differ_only_in_header_and_inputs(self):
        self.assertIn("DEVSECOPS_WORKFLOW_MAIN.yml@main", shared("node"))
        for name in INPUTS:
            with self.subTest(name):
                self.assertEqual(shared(name), shared("node"))

    def test_pipeline_json_is_exact(self):
        targets = json.loads((ROOT / DEPLOYMENT_TARGETS).read_text(encoding="utf-8"))
        for name, artifacts in ARTIFACTS.items():
            with self.subTest(name):
                build = json.loads((BOILERPLATE / name / BUILD_LIST).read_text(encoding="utf-8"))
                self.assertEqual(build, {"version": 1, "buildCommand": "", "testCommand": "", "artifacts": artifacts})
                self.assertEqual(json.loads((BOILERPLATE / name / DEPLOYMENT_TARGETS).read_text(encoding="utf-8")), targets)


if __name__ == "__main__":
    unittest.main()
