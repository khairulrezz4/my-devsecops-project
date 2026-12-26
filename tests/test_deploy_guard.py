"""Tests for the deployment mapping resolver and the deploy-guard action's real run blocks."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import resolve_deploy_target

ACTION_DIR = ROOT / ".github/actions/deploy-guard"
STEPS = yaml.safe_load((ACTION_DIR / "action.yml").read_text(encoding="utf-8"))["runs"]["steps"]
VALIDATE, EVALUATE = STEPS[0]["run"], STEPS[1]["run"]
MAPPING = ROOT / ".github/pipeline/deployment-targets.json"
RESOLVER = ROOT / "scripts/resolve_deploy_target.py"
BLOCKED_EVENTS = ("pull_request", "pull_request_target", "schedule")


def repository_targets():
    return json.loads(MAPPING.read_text(encoding="utf-8"))["targets"]


def mapping(*targets):
    return json.dumps({"version": 1, "targets": list(targets)})


class ResolveTests(unittest.TestCase):
    def assertRejects(self, targets, ref="refs/heads/main", fragment=""):
        with self.assertRaises(SystemExit) as caught:
            resolve_deploy_target.resolve(targets, ref)
        message = str(caught.exception)
        self.assertTrue(message.startswith("::error::"), message)
        self.assertIn(fragment, message)

    def test_repository_mapping(self):
        targets = repository_targets()
        self.assertEqual(resolve_deploy_target.resolve(targets, "refs/heads/main"), "staging")
        self.assertEqual(resolve_deploy_target.resolve(targets, "refs/tags/v1.0.0"), "production")
        self.assertEqual(resolve_deploy_target.resolve(targets, "refs/heads/feature/x"), "")
        self.assertEqual(resolve_deploy_target.resolve(targets, "refs/heads/v1.0.0"), "")
        self.assertEqual(resolve_deploy_target.resolve(targets, "refs/tags/main"), "")

    def test_star_does_not_cross_a_slash(self):
        targets = [{"environment": "dev", "branchPatterns": ["release/*"]}]
        self.assertEqual(resolve_deploy_target.resolve(targets, "refs/heads/release/1.0"), "dev")
        self.assertEqual(resolve_deploy_target.resolve(targets, "refs/heads/release/1/2"), "")
        self.assertEqual(resolve_deploy_target.resolve(targets, "refs/heads/xrelease/1"), "")

    def test_tag_and_branch_with_the_same_name_stay_apart(self):
        targets = [
            {"environment": "by-branch", "branchPatterns": ["v1"]},
            {"environment": "by-tag", "tagPatterns": ["v1"]},
        ]
        self.assertEqual(resolve_deploy_target.resolve(targets, "refs/heads/v1"), "by-branch")
        self.assertEqual(resolve_deploy_target.resolve(targets, "refs/tags/v1"), "by-tag")

    def test_two_matching_targets_are_ambiguous_even_with_one_name(self):
        for second in ("other", "same"):
            with self.subTest(second):
                targets = [
                    {"environment": "same", "branchPatterns": ["main"]},
                    {"environment": second, "branchPatterns": ["m*"]},
                ]
                self.assertRejects(targets, fragment="more than one")

    def test_two_matching_patterns_in_one_target_count_once(self):
        targets = [{"environment": "prod", "tagPatterns": ["v*", "v1*"]}]
        self.assertEqual(resolve_deploy_target.resolve(targets, "refs/tags/v1.0"), "prod")

    def test_malformed_forms_fail(self):
        bad_targets = ["text", None, 7, ["x"]]
        bad_environments = [None, "", 7, "has space", "staging\n", "a" * 256, ["staging"]]
        for target in bad_targets:
            with self.subTest(target=target):
                self.assertRejects([target], fragment="must be an object")
        for environment in bad_environments:
            with self.subTest(environment=environment):
                self.assertRejects([{"environment": environment, "branchPatterns": ["main"]}], fragment="invalid environment")
        for key in ("branchPatterns", "tagPatterns"):
            for value in ("main", {"a": 1}, None, 5):
                with self.subTest(key=key, value=value):
                    self.assertRejects([{"environment": "e", key: value}], fragment="must be a list")
            for pattern in (5, None, "", "refs/heads/main", "**", "a**b", "a b", "a\n", "ma?n", ["main"]):
                with self.subTest(key=key, pattern=pattern):
                    self.assertRejects([{"environment": "e", key: [pattern]}], fragment="invalid")

    def test_config_values_are_printed_with_repr(self):
        self.assertRejects([{"environment": "bad env"}], fragment="'bad env'")
        self.assertRejects([{"environment": "e", "tagPatterns": ["a b"]}], fragment="'a b'")

    def test_every_target_is_validated_not_only_the_matching_one(self):
        targets = [{"environment": "ok", "branchPatterns": ["main"]}, {"environment": "bad env"}]
        self.assertRejects(targets, fragment="invalid environment")
        targets = [{"environment": "ok", "branchPatterns": ["main"]}, {"environment": "e", "branchPatterns": "x"}]
        self.assertRejects(targets, fragment="must be a list")

    def test_command_line(self):
        def run(*args):
            return subprocess.run([sys.executable, str(RESOLVER), *args], cwd=ROOT, capture_output=True, text=True, check=False)

        for ref, expected in (("refs/heads/main", "staging"), ("refs/tags/v1.0.0", "production"), ("refs/heads/feature/x", "")):
            with self.subTest(ref):
                result = run(ref)
                self.assertEqual((result.returncode, result.stdout), (0, expected))
        for args in ((), ("a", "b")):
            with self.subTest(args):
                result = run(*args)
                self.assertEqual(result.returncode, 2)
                self.assertIn("usage:", result.stderr)
                self.assertEqual(result.stdout, "")


class GuardTestCase(unittest.TestCase):
    """Runs the action's real run blocks, in order, with bash in a temporary workspace."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.temp = Path(directory.name)
        self.work = self.temp / "work"
        self.work.mkdir()
        self.bash = shutil.which("bash")
        self.assertIsNotNone(self.bash, "bash is required to test the deploy guard")

    def write_mapping(self, text=None):
        target = self.work / ".github/pipeline/deployment-targets.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(MAPPING.read_text(encoding="utf-8") if text is None else text, encoding="utf-8")

    def guard(self, **overrides):
        values = {
            "mapping": "true",
            "environment": "",
            "script": "deploy.sh",
            "type": "script",
            "artifact": "dist",
            "branches": "refs/heads/main",
            "event": "push",
            "ref": "refs/heads/main",
            "default_branch": "main",
            **overrides,
        }
        output, summary = self.temp / "output", self.temp / "summary"
        output.write_text("", encoding="utf-8")
        summary.write_text("", encoding="utf-8")
        env = {
            **os.environ,
            "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", ""),
            "GITHUB_ACTION_PATH": ACTION_DIR.as_posix(),
            "GITHUB_OUTPUT": output.as_posix(),
            "GITHUB_STEP_SUMMARY": summary.as_posix(),
            "DEPLOY_FROM_MAPPING": values["mapping"],
            "DEPLOY_ENVIRONMENT": values["environment"],
            "DEPLOY_SCRIPT": values["script"],
            "DEPLOY_TYPE": values["type"],
            "ARTIFACT_PATH": values["artifact"],
            "DEPLOY_BRANCHES": values["branches"],
            "DEFAULT_BRANCH": values["default_branch"],
            "EVENT_NAME": values["event"],
            "REF": values["ref"],
        }
        log = ""
        for script in (VALIDATE, EVALUATE):
            done = subprocess.run([self.bash, "-c", script], cwd=self.work, env=env, capture_output=True, text=True, check=False)
            log += done.stdout + done.stderr
            if done.returncode != 0:
                break
        pairs = (line.partition("=") for line in output.read_text(encoding="utf-8").splitlines())
        return done.returncode, log, {key: value for key, _, value in pairs}, summary.read_text(encoding="utf-8")

    def assertDeploys(self, result, environment):
        code, log, outputs, _ = result
        self.assertEqual(code, 0, log)
        self.assertEqual(outputs, {"allowed": "true", "environment": environment})

    def assertSkips(self, result, reason):
        code, log, outputs, summary = result
        self.assertEqual(code, 0, log)
        self.assertEqual(outputs, {"allowed": "false", "environment": ""})
        self.assertIn(reason, summary)

    def assertFails(self, result, fragment="::error::"):
        code, log, _, _ = result
        self.assertNotEqual(code, 0, log)
        self.assertIn(fragment, log)


class MappingGuardTests(GuardTestCase):
    def setUp(self):
        super().setUp()
        self.write_mapping()

    def test_match(self):
        self.assertDeploys(self.guard(), "staging")
        self.assertDeploys(self.guard(event="workflow_dispatch"), "staging")

    def test_no_match_skips_with_a_notice(self):
        result = self.guard(ref="refs/heads/feature/x")
        self.assertSkips(result, "refs/heads/feature/x matches no deployment target")
        self.assertIn("::notice::", result[1])

    def test_ambiguous_mapping_fails(self):
        both = {"environment": "a", "branchPatterns": ["main"]}
        self.write_mapping(mapping(both, {**both, "environment": "b"}))
        self.assertFails(self.guard(), "more than one")

    def test_malformed_mapping_fails(self):
        self.write_mapping(mapping({"environment": "bad env", "branchPatterns": ["other"]}))
        self.assertFails(self.guard(ref="refs/heads/main"), "invalid environment")

    def test_missing_or_bad_json_fails(self):
        for text in ("{", '{"version": 2, "targets": []}', '{"version": 1}', "[]"):
            with self.subTest(text):
                self.write_mapping(text)
                self.assertFails(self.guard())
        (self.work / ".github/pipeline/deployment-targets.json").unlink()
        self.assertFails(self.guard())

    def test_blocked_events_never_deploy(self):
        for event in BLOCKED_EVENTS:
            with self.subTest(event):
                self.assertSkips(self.guard(event=event), f"event {event} never deploys")

    def test_blocked_events_still_fail_on_a_bad_mapping(self):
        self.write_mapping(mapping({"environment": "bad env"}))
        for event in BLOCKED_EVENTS:
            with self.subTest(event):
                self.assertFails(self.guard(event=event))

    def test_deploy_environment_must_be_empty(self):
        self.assertFails(self.guard(environment="staging"), "empty deploy-environment")

    def test_deploy_branches_may_only_be_empty_or_the_default(self):
        for branches in ("", "  ", "refs/heads/main", " refs/heads/main "):
            with self.subTest(branches):
                self.assertDeploys(self.guard(branches=branches), "staging")
        for branches in ("refs/heads/dev", "refs/heads/main,refs/heads/dev", "refs/tags/v1", "refs/heads/*"):
            with self.subTest(branches):
                self.assertFails(self.guard(branches=branches), "deploy-branches")

    def test_deploy_branches_filters_nothing(self):
        self.assertDeploys(self.guard(branches=""), "staging")

    def test_script_and_artifact_path_are_required(self):
        self.assertFails(self.guard(script=""), "deploy-script and artifact-path")
        self.assertFails(self.guard(artifact=""), "deploy-script and artifact-path")

    def test_other_mapping_values_fail(self):
        for value in ("", "True", "yes", "1"):
            with self.subTest(value):
                self.assertFails(self.guard(mapping=value), "true or false")


class TagGuardTests(GuardTestCase):
    def setUp(self):
        super().setUp()
        self.write_mapping()

    def git(self, *args):
        subprocess.run(
            ["git", "-c", "commit.gpgsign=false", "-c", "tag.gpgSign=false", *args],
            cwd=self.work,
            capture_output=True,
            text=True,
            check=True,
        )

    def commit(self, name):
        (self.work / name).write_text(name, encoding="utf-8")
        self.git("add", name)
        self.git("commit", "-q", "-m", name)

    def make_repo(self, remote_ref=True, off_default=False):
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.commit("one")
        if remote_ref:
            self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        if off_default:
            self.git("checkout", "-q", "-b", "feature")
            self.commit("two")

    def test_tag_on_the_default_branch_deploys(self):
        self.make_repo()
        self.git("tag", "v1.0.0")
        self.assertDeploys(self.guard(ref="refs/tags/v1.0.0"), "production")

    def test_annotated_tag_on_the_default_branch_deploys(self):
        self.make_repo()
        self.git("tag", "-a", "v1.0.0", "-m", "release")
        self.assertDeploys(self.guard(ref="refs/tags/v1.0.0"), "production")

    def test_tag_off_the_default_branch_fails(self):
        self.make_repo(off_default=True)
        self.git("tag", "v1.0.0")
        self.assertFails(self.guard(ref="refs/tags/v1.0.0"), "is not on origin/main")

    def test_missing_remote_ref_fails(self):
        self.make_repo(remote_ref=False)
        self.git("tag", "v1.0.0")
        self.assertFails(self.guard(ref="refs/tags/v1.0.0"), "is not on origin/main")

    def test_empty_default_branch_fails(self):
        self.make_repo()
        self.assertFails(self.guard(ref="refs/tags/v1.0.0", default_branch=""), "default branch is unknown")

    def test_tag_outside_a_git_repository_fails(self):
        self.assertFails(self.guard(ref="refs/tags/v1.0.0"), "is not on origin/main")

    def test_unmapped_tag_skips(self):
        self.make_repo(off_default=True)
        self.assertSkips(self.guard(ref="refs/tags/release-1"), "refs/tags/release-1 matches no deployment target")

    def test_tag_on_a_pull_request_never_deploys(self):
        self.make_repo(off_default=True)
        self.assertSkips(self.guard(event="pull_request", ref="refs/tags/v1.0.0"), "never deploys")


class ListGuardTests(GuardTestCase):
    """deploy-from-mapping false keeps the existing exact-ref behavior and needs no JSON."""

    def test_listed_ref_deploys_without_an_environment_output(self):
        for event in ("push", "workflow_dispatch"):
            with self.subTest(event):
                self.assertDeploys(self.guard(mapping="false", environment="staging", event=event), "")

    def test_listed_tag_deploys(self):
        self.assertDeploys(self.guard(mapping="false", environment="production", branches="refs/heads/main, refs/tags/v1", ref="refs/tags/v1"), "")

    def test_unlisted_ref_skips(self):
        self.assertSkips(self.guard(mapping="false", environment="staging", ref="refs/heads/feature/x"), "is not listed in deploy-branches")

    def test_blocked_events_never_deploy(self):
        for event in BLOCKED_EVENTS:
            with self.subTest(event):
                self.assertSkips(self.guard(mapping="false", environment="staging", event=event), f"event {event} never deploys")

    def test_glob_is_rejected(self):
        self.assertFails(self.guard(mapping="false", environment="staging", branches="refs/heads/*"), "exact refs")

    def test_empty_list_is_rejected(self):
        for branches in ("", " , "):
            with self.subTest(branches):
                self.assertFails(self.guard(mapping="false", environment="staging", branches=branches), "at least one deploy-branches entry")

    def test_empty_environment_is_rejected(self):
        self.assertFails(self.guard(mapping="false"), "requires deploy-environment")


class HelmGuardTests(GuardTestCase):
    """Only deploy-type helm may omit deploy-script."""

    def setUp(self):
        super().setUp()
        self.write_mapping()

    def helm(self, **overrides):
        return self.guard(**{"type": "helm", "script": "", **overrides})

    def test_helm_without_a_script_deploys_in_both_modes(self):
        self.assertDeploys(self.helm(), "staging")
        self.assertDeploys(self.helm(mapping="false", environment="staging"), "")

    def test_helm_without_artifact_path_fails(self):
        self.assertFails(self.helm(artifact=""), "artifact-path")
        self.assertFails(self.helm(mapping="false", environment="staging", artifact=""), "artifact-path")

    def test_other_types_without_a_script_fail(self):
        for deploy_type in ("", "Helm", "x"):
            with self.subTest(deploy_type):
                self.assertFails(self.guard(type=deploy_type, script=""), "deploy-script")
                self.assertFails(self.guard(type=deploy_type, script="", mapping="false", environment="staging"), "deploy-script")

    def test_blocked_events_never_deploy(self):
        for event in BLOCKED_EVENTS:
            with self.subTest(event):
                self.assertSkips(self.helm(event=event), f"event {event} never deploys")
                self.assertSkips(self.helm(event=event, mapping="false", environment="staging"), f"event {event} never deploys")


if __name__ == "__main__":
    unittest.main()
