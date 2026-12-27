"""Tests for the Kubernetes deployment: the chart gate and the actions' real run blocks."""

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import chart_gate

ACTIONS = ROOT / ".github/actions"
IMAGE = "pipeline.invalid/image:" + "a" * 40 + "-12-1"
PINNED = "docker.io/library/redis@sha256:" + "0" * 64


def run_block(action, step):
    steps = yaml.safe_load((ACTIONS / action / "action.yml").read_text(encoding="utf-8"))["runs"]["steps"]
    return next(item["run"] for item in steps if item.get("name") == step)


def pod(*images, key="containers"):
    return {"kind": "Pod", "spec": {"containers": [{"name": "app", "image": IMAGE}], key: [{"image": image} for image in images]}}


class ActionTestCase(unittest.TestCase):
    """Runs a real run block with bash in a temporary workspace."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.temp = Path(directory.name)
        self.work = self.temp / "work"
        self.work.mkdir()
        self.bash = shutil.which("bash")
        self.assertIsNotNone(self.bash, "bash is required to test the actions")

    def write(self, name, text=""):
        path = self.work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        return path

    def bash_run(self, script, **env):
        done = subprocess.run(
            [self.bash, "-c", script], cwd=self.work, env={**os.environ, **env}, capture_output=True, text=True, check=False
        )
        return done.returncode, done.stdout + done.stderr


class ValidateDeployTypeTests(ActionTestCase):
    SCRIPT = run_block("validate-deploy-type", "Validate deployment type inputs")

    def setUp(self):
        super().setUp()
        self.write("chart/Chart.yaml")
        self.write("chart/values/staging.yaml")
        subprocess.run(["git", "init", "-q"], cwd=self.work, check=True, capture_output=True)
        subprocess.run(["git", "add", "chart"], cwd=self.work, check=True, capture_output=True)
        self.write("untracked/Chart.yaml")

    def validate(self, **overrides):
        values = {
            "DEPLOY_TYPE": "helm",
            "DEPLOY_SCRIPT": "",
            "DEPLOY_ENVIRONMENT": "staging",
            "ARTIFACT_PATH": "dist",
            "IMAGE_CONTEXT": ".",
            "IMAGE_FROM_ARTIFACT": "true",
            "HELM_CHART": "chart",
            "HELM_RELEASE": "web",
            "HELM_NAMESPACE": "web-ns",
            "PRIVATE": "true",
            **overrides,
        }
        return self.bash_run(self.SCRIPT, **values)

    def assertPasses(self, **overrides):
        code, log = self.validate(**overrides)
        self.assertEqual(code, 0, log)

    def assertFails(self, fragment, **overrides):
        code, log = self.validate(**overrides)
        self.assertNotEqual(code, 0, log)
        self.assertIn(fragment, log)

    def test_valid_helm_and_script(self):
        self.assertPasses()
        self.assertPasses(DEPLOY_ENVIRONMENT="")
        self.assertPasses(DEPLOY_TYPE="script", DEPLOY_SCRIPT="deploy.sh", PRIVATE="false", IMAGE_FROM_ARTIFACT="false", HELM_CHART="")

    def test_other_types_fail(self):
        for value in ("", "Helm", "HELM", "x"):
            with self.subTest(value):
                self.assertFails("script or helm", DEPLOY_TYPE=value)

    def test_helm_needs_a_private_repository(self):
        for value in ("false", ""):
            with self.subTest(value):
                self.assertFails("private repository", PRIVATE=value)

    def test_missing_or_invalid_inputs_fail(self):
        cases = [
            ("true or false", {"IMAGE_FROM_ARTIFACT": "yes"}),
            ("requires image-context", {"IMAGE_CONTEXT": ""}),
            ("requires image-context", {"ARTIFACT_PATH": ""}),
            ("requires image-context", {"DEPLOY_TYPE": "script", "IMAGE_CONTEXT": ""}),
            ("empty deploy-script", {"DEPLOY_SCRIPT": "deploy.sh"}),
            ("empty deploy-script", {"IMAGE_FROM_ARTIFACT": "false"}),
            ("helm-release", {"HELM_RELEASE": ""}),
            ("helm-release", {"HELM_RELEASE": "Web"}),
            ("helm-release", {"HELM_RELEASE": "-web"}),
            ("helm-release", {"HELM_RELEASE": "a" * 54}),
            ("helm-namespace", {"HELM_NAMESPACE": ""}),
            ("helm-namespace", {"HELM_NAMESPACE": "a" * 64}),
            ("relative path", {"HELM_CHART": ""}),
            ("relative path", {"HELM_CHART": "/chart"}),
            ("relative path", {"HELM_CHART": "chart/../chart"}),
            ("tracked regular Chart.yaml", {"HELM_CHART": "untracked"}),
            ("values/production.yaml", {"DEPLOY_ENVIRONMENT": "production"}),
            ("only letters", {"DEPLOY_ENVIRONMENT": "a/b"}),
        ]
        for fragment, overrides in cases:
            with self.subTest(**overrides):
                self.assertFails(fragment, **overrides)


class ChartGateTests(ActionTestCase):
    def setUp(self):
        super().setUp()
        self.write("chart/Chart.yaml", "name: web\n")

    def gate(self, *documents, text=None):
        manifests = self.write("manifests.yaml", yaml.safe_dump_all(documents) if text is None else text)
        done = subprocess.run(
            [sys.executable, str(ROOT / "scripts/chart_gate.py"), str(self.work / "chart"), str(manifests), "--image", IMAGE],
            capture_output=True,
            text=True,
            check=False,
        )
        return done.returncode, done.stdout + done.stderr

    def assertRejects(self, *documents, fragment="::error::", text=None):
        code, log = self.gate(*documents, text=text)
        self.assertEqual(code, 1, log)
        self.assertIn(fragment, log)

    def test_built_and_digest_pinned_images_pass(self):
        volume = {"spec": {"volumes": [{"image": {"reference": PINNED}}]}}
        code, log = self.gate(pod(PINNED, key="initContainers"), pod(IMAGE), volume, None, {"spec": {"initContainers": None}})
        self.assertEqual(code, 0, log)

    def test_containers_are_required(self):
        self.assertRejects({"kind": "ConfigMap"}, fragment="no container uses the built image")
        self.assertRejects(text="", fragment="no container uses the built image")
        for value in ([], None, "x", {}):
            with self.subTest(value=value):
                self.assertRejects(pod(), {"spec": {"containers": value}}, fragment="containers is not")

    def test_tag_only_images_fail_wherever_they_are(self):
        tagged = "redis:7"
        cases = {
            "containers": pod(tagged),
            "initContainers": pod(tagged, key="initContainers"),
            "ephemeralContainers": pod(tagged, key="ephemeralContainers"),
            "CronJob": {"kind": "CronJob", "spec": {"jobTemplate": {"spec": {"template": pod(tagged)}}}},
            "List": {"kind": "List", "items": [pod(tagged)]},
            "image volume": {"spec": {"volumes": [{"image": {"reference": tagged}}]}},
        }
        for name, document in cases.items():
            with self.subTest(name):
                self.assertRejects(pod(), document, fragment="not pinned by digest")

    def test_missing_or_non_string_images_fail(self):
        for item in ({"name": "x"}, {"image": 7}, {"image": None}, "redis"):
            with self.subTest(item=item):
                self.assertRejects(pod(), {"spec": {"containers": [item]}}, fragment="no image string")
        self.assertRejects(pod(), {"image": ["a"]}, fragment="not a string")

    def test_pull_policy_always_fails_for_the_built_image(self):
        self.assertRejects({"spec": {"containers": [{"image": IMAGE, "imagePullPolicy": "Always"}]}}, fragment="imagePullPolicy")

    def test_bad_manifests_fail(self):
        self.assertRejects(text="a: [", fragment="not valid YAML")
        self.assertRejects(text="- a\n", fragment="not a mapping")
        self.assertRejects(text="text\n", fragment="not a mapping")

    def test_yaml_that_helm_could_read_differently_fails(self):
        head = "spec:\n  containers:\n  - "
        cases = {
            "duplicate image": f"{head}image: nginx:latest\n    image: {IMAGE}\n",
            "duplicate containers": f"{head}image: nginx:latest\n  containers:\n  - image: {IMAGE}\n",
            "merged image": f"{head}image: {IMAGE}\n    <<: {{image: nginx:latest}}\n",
            "merged pull policy": f"{head}image: {IMAGE}\n    imagePullPolicy: Never\n    <<: {{imagePullPolicy: Always}}\n",
            "binary key": f"{head}image: {IMAGE}\n    !!binary aW1hZ2U=: nginx:latest\n",
            # These tags would hide a mapping from the walk.
            "set": f"{head}image: {IMAGE}\nx: !!set {{image: nginx:latest}}\n",
            "pairs": f"{head}image: {IMAGE}\nx: !!pairs [{{image: nginx:latest}}]\n",
            "omap": f"{head}image: {IMAGE}\nx: !!omap [{{image: nginx:latest}}]\n",
            "mapping as a string": f"{head}image: {IMAGE}\nx: !!str {{=: a, image: nginx:latest}}\n",
        }
        for name, text in cases.items():
            with self.subTest(name):
                self.assertRejects(text=text, fragment="not valid YAML")

    def test_anchors_and_aliases_without_a_merge_key_pass(self):
        code, log = self.gate(text=f"spec:\n  containers:\n  - &app\n    image: &image {IMAGE}\n  - *app\n  - image: *image\n")
        self.assertEqual(code, 0, log)

    def test_output_never_holds_manifest_content(self):
        code, log = self.gate(text="password: s3cret\n  bad: [")
        self.assertEqual(code, 1, log)
        self.assertNotIn("s3cret", log)

    def test_packaged_charts_and_forbidden_words_fail(self):
        self.write("chart/charts/sub.tgz")
        self.assertRejects(pod(), fragment="packaged chart")
        (self.work / "chart/charts/sub.tgz").unlink()
        for word in ("lookup", "Capabilities", "IsInstall", "IsUpgrade", "Revision"):
            with self.subTest(word):
                template = self.write("chart/templates/a.yaml", f"x: {{{{ .Release.{word} }}}}\n")
                self.assertRejects(pod(), fragment=f"uses the word {word}")
                template.unlink()

    def test_symlinks_fail(self):
        # Faked, because Windows may not allow creating a symlink.
        with mock.patch.object(Path, "is_symlink", autospec=True, side_effect=lambda path: path.name == "Chart.yaml"):
            errors = chart_gate.check_chart(self.work / "chart")
        self.assertEqual(errors, ["chart file is a symlink: 'Chart.yaml'"])


class HelmReleaseTests(ActionTestCase):
    SCRIPT = run_block("helm-release", "Render or deploy chart")

    def release(self, mode="deploy", load_status=0, **overrides):
        runner = self.temp / "runner"
        log = self.temp / "calls"
        log.write_text("", encoding="utf-8")
        (runner / "helm").mkdir(parents=True, exist_ok=True)
        stub = runner / "helm/helm"
        stub.write_text('#!/usr/bin/env bash\nprintf \'helm %s\\n\' "$*" >> "$CALLS"\n', encoding="utf-8", newline="\n")
        stub.chmod(0o755)
        functions = (
            f'minikube() {{ printf \'minikube %s\\n\' "$*" >> "$CALLS"; return {load_status}; }}\n'
            'python() { printf \'python %s\\n\' "$*" >> "$CALLS"; }\n'
        )
        env = {
            "RUNNER_TEMP": runner.as_posix(),
            "GITHUB_ACTION_PATH": (ACTIONS / "helm-release").as_posix(),
            "CALLS": log.as_posix(),
            "MODE": mode,
            "CHART": "chart",
            "IMAGE": IMAGE,
            "RELEASE": "web",
            "NAMESPACE": "web-ns",
            "ENVIRONMENT": "staging",
            **overrides,
        }
        code, output = self.bash_run(functions + self.SCRIPT, **env)
        return code, output, log.read_text(encoding="utf-8").splitlines()

    def test_both_modes_pass_the_same_arguments(self):
        shared = (
            "web chart --namespace web-ns --values chart/values/staging.yaml "
            "--set-string image.repository=pipeline.invalid/image --set-string image.tag=" + "a" * 40 + "-12-1"
        )
        code, log, calls = self.release("render")
        self.assertEqual(code, 0, log)
        self.assertEqual(calls[0], f"helm template {shared} --include-crds")
        self.assertIn("chart_gate.py", calls[1])
        self.assertTrue(calls[1].endswith(f"--image {IMAGE}"))
        code, log, calls = self.release("deploy")
        self.assertEqual(code, 0, log)
        self.assertTrue(calls[0].startswith("minikube --profile minikube image load "))
        self.assertEqual(
            calls[1],
            f"helm upgrade --install {shared} --kube-context minikube --reset-values --rollback-on-failure --wait --timeout 5m",
        )

    def test_a_failed_image_load_never_calls_helm(self):
        code, log, calls = self.release(load_status=1)
        self.assertNotEqual(code, 0, log)
        self.assertEqual(len(calls), 1, calls)

    def test_invalid_values_fail_before_any_command(self):
        cases = [
            {"mode": "upgrade"},
            {"IMAGE": "redis:7"},
            {"IMAGE": IMAGE + ",a=b"},
            {"RELEASE": "-x"},
            {"NAMESPACE": "a b"},
            {"ENVIRONMENT": ""},
            {"ENVIRONMENT": "a/b"},
        ]
        for overrides in cases:
            with self.subTest(**overrides):
                code, log, calls = self.release(**overrides)
                self.assertNotEqual(code, 0, log)
                self.assertIn("::error::", log)
                self.assertEqual(calls, [])


class VerifyPackageTests(ActionTestCase):
    CHECK = run_block("verify-package", "Validate target directory")
    UNPACK = run_block("verify-package", "Verify and unpack build package")

    def unpack(self, digest=None):
        download = self.work / "download/helm-chart"
        download.mkdir(parents=True, exist_ok=True)
        self.write("source/a.txt", "a")
        package = shutil.make_archive(str(download / "package"), "gztar", self.work / "source")
        actual = hashlib.sha256(Path(package).read_bytes()).hexdigest()
        # A relative RUNNER_TEMP: tar reads a drive letter as a remote host.
        return self.bash_run(self.UNPACK, RUNNER_TEMP=".", DIRECTORY="helm-chart", EXPECTED_SHA256=digest or actual)

    def test_unpacks_a_matching_package(self):
        code, log = self.unpack()
        self.assertEqual(code, 0, log)
        self.assertTrue((self.work / "helm-chart/a.txt").is_file())

    def test_wrong_digest_fails(self):
        code, log = self.unpack("0" * 64)
        self.assertNotEqual(code, 0, log)
        self.assertFalse((self.work / "helm-chart").exists())

    def test_existing_target_directory_fails(self):
        (self.work / "helm-chart").mkdir()
        code, log = self.unpack()
        self.assertNotEqual(code, 0, log)

    def test_directory_name_is_validated(self):
        for name, ok in (("artifact", True), ("helm-image", True), ("", False), ("../x", False), ("A", False), ("-x", False)):
            with self.subTest(name):
                code, log = self.bash_run(self.CHECK, DIRECTORY=name)
                self.assertEqual(code == 0, ok, log)


class BuildPackagePathTests(ActionTestCase):
    SCRIPT = run_block("build-scan-image", "Build image")

    def build(self, package_path):
        return self.bash_run(
            "docker() { :; }\n" + self.SCRIPT,
            RUNNER_TEMP=".",
            GITHUB_REPOSITORY="o/r",
            GITHUB_SHA="a" * 40,
            CONTEXT="context",
            LOCAL_TAG=IMAGE,
            PACKAGE_PATH=package_path,
        )

    def setUp(self):
        super().setUp()
        self.write("context/Dockerfile")
        self.write("unpacked/app.js")

    def test_package_is_copied_into_the_context(self):
        code, log = self.build("unpacked")
        self.assertEqual(code, 0, log)
        self.assertTrue((self.work / "context/package/app.js").is_file())

    def test_existing_package_path_fails(self):
        self.write("context/package/own.js")
        code, log = self.build("unpacked")
        self.assertNotEqual(code, 0, log)
        self.assertIn("already exists", log)

    def test_empty_package_path_copies_nothing(self):
        code, log = self.build("")
        self.assertEqual(code, 0, log)
        self.assertFalse((self.work / "context/package").exists())


if __name__ == "__main__":
    unittest.main()
