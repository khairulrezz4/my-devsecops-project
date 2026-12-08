import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import codeql_gate
import dependency_gate
import validate_pipeline_references
from validate_pipeline_references import CENTRAL_REPOSITORY, check_local, check_target, uses_references

OSV_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "osv-results.json"


def sarif(severity=None, level=None, suppressed=False, extension=False):
    rule = {"id": "r1", "properties": {}}
    if severity:
        rule["properties"]["security-severity"] = severity
    if level:
        rule["defaultConfiguration"] = {"level": level}
    result = {"ruleId": "r1"}
    if suppressed:
        result["suppressions"] = [{"kind": "inSource"}]
    tool = {"driver": {"name": "CodeQL", "rules": [] if extension else [rule]}}
    if extension:
        tool["extensions"] = [{"rules": [rule]}]
    return {"runs": [{"tool": tool, "results": [result]}]}


class GateTests(unittest.TestCase):
    def run_gate(self, document):
        with tempfile.TemporaryDirectory() as directory:
            if document is not None:
                Path(directory, "a.sarif").write_text(json.dumps(document), encoding="utf-8")
            return codeql_gate.main([directory])

    def test_high_severity_fails(self):
        self.assertEqual(self.run_gate(sarif(severity="8.1")), 1)

    def test_rule_from_extension_fails(self):
        self.assertEqual(self.run_gate(sarif(severity="9.8", extension=True)), 1)

    def test_default_error_level_fails(self):
        self.assertEqual(self.run_gate(sarif(level="error")), 1)

    def test_low_severity_passes(self):
        self.assertEqual(self.run_gate(sarif(severity="3.0", level="error")), 0)

    def test_suppressed_passes(self):
        self.assertEqual(self.run_gate(sarif(severity="9.0", suppressed=True)), 0)

    def test_missing_sarif_fails_closed(self):
        self.assertEqual(self.run_gate(None), 1)


def osv(group):
    return {
        "results": [
            {
                "packages": [
                    {
                        "package": {"name": "p", "version": "1", "ecosystem": "PyPI"},
                        "vulnerabilities": [{"id": "V1"}],
                        "groups": [group],
                    }
                ]
            }
        ]
    }


class DependencyGateTests(unittest.TestCase):
    def run_gate(self, document, *args):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "results.json")
            if document is not None:
                path.write_text(json.dumps(document), encoding="utf-8")
            return dependency_gate.main([str(path), *args])

    def test_fixture_fails_at_high(self):
        self.assertEqual(dependency_gate.main([str(OSV_FIXTURE), "--threshold", "high"]), 1)

    def test_fixture_blocks_high_and_label_only(self):
        document = json.loads(OSV_FIXTURE.read_text(encoding="utf-8"))
        found = dependency_gate.blocking(dependency_gate.findings(document), 7.0)
        self.assertEqual(sorted(i["ids"][0] for i in found), ["TEST-HIGH-1", "TEST-LABEL-1"])

    def test_fixture_report_only_passes(self):
        self.assertEqual(dependency_gate.main([str(OSV_FIXTURE), "--report-only"]), 0)

    def test_below_threshold_passes(self):
        self.assertEqual(self.run_gate(osv({"ids": ["V1"], "max_severity": "6.9"})), 0)

    def test_threshold_boundary_fails(self):
        self.assertEqual(self.run_gate(osv({"ids": ["V1"], "max_severity": "7.0"})), 1)

    def test_moderate_threshold_fails_on_moderate(self):
        group = {"ids": ["V1"], "max_severity": "5.4"}
        self.assertEqual(self.run_gate(osv(group), "--threshold", "moderate"), 1)

    def test_unknown_severity_fails_closed(self):
        self.assertEqual(self.run_gate(osv({"ids": ["V1"], "max_severity": ""})), 1)

    def test_no_findings_passes(self):
        self.assertEqual(self.run_gate({"results": []}), 0)

    def test_missing_results_fails_closed(self):
        self.assertEqual(self.run_gate(None), 1)


CENTRAL = f"{CENTRAL_REPOSITORY}/.github/workflows"
PREFIX = "x: {ref: &ref actions/checkout@main, base: &base {name: n}}\njobs:\n  j:\n    steps:\n"
FORMS = (
    "      - uses: actions/checkout@main\n",
    "      [{uses: actions/checkout@main}]\n",
    '      - "uses": actions/checkout@main\n',
    "      - 'uses': actions/checkout@main\n",
    '      - "us\\u0065s": actions/checkout@main\n',
    "      - uses : actions/checkout@main\n",
    "      - ? uses\n        : actions/checkout@main\n",
    "      - uses:\n          actions/checkout@main\n",
    "      - uses: >-\n          actions/checkout@main\n",
    "      - !!str uses: !!str actions/checkout@main\n",
    "      - uses: &a actions/checkout@main\n",
    "      - uses: *ref\n",
    "      - <<: *base\n        uses: actions/checkout@main\n",
    "      - <<: {uses: actions/checkout@main}\n",
    "      - ? {uses: actions/checkout@main}\n        : x\n",
)
BOMB = "a0: &a0 {uses: x/y@v1}\n" + "".join(f"a{n}: &a{n} [{', '.join([f'*a{n - 1}'] * 9)}]\n" for n in range(1, 41))


COMPOSITE = "runs:\n  using: composite\n  steps:\n    - uses: {}\n"


def caller(reference):
    return f"jobs:\n  j:\n    steps:\n      - uses: {reference}\n"


class ReferenceTests(unittest.TestCase):
    def test_floating_reference_rejected(self):
        self.assertIsNotNone(check_target("a/b@v4"))
        self.assertIsNotNone(check_target("docker://alpine:3"))

    def test_pinned_reference_accepted(self):
        self.assertIsNone(check_target("a/b@" + "a" * 40))
        self.assertIsNone(check_target("docker://alpine@sha256:" + "b" * 64))

    def test_existing_local_reference_accepted(self):
        self.assertIsNone(check_local("./scripts"))
        self.assertIsNone(check_local("$/scripts"))

    def test_local_reference_with_ref_rejected(self):
        self.assertIsNotNone(check_local("./scripts@main"))
        self.assertIsNotNone(check_local("$/scripts@v1"))

    def test_missing_local_reference_rejected(self):
        self.assertIsNotNone(check_local("./no/such/action"))
        self.assertIsNotNone(check_local("$/no/such/action"))

    def validate(self, text, name=".github/workflows/caller.yaml"):
        with tempfile.TemporaryDirectory() as directory, contextlib.chdir(directory):
            path = Path(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            with (
                mock.patch.object(validate_pipeline_references, "tracked_files", return_value=[path]),
                mock.patch.object(validate_pipeline_references, "verify_commit") as verify,
                contextlib.redirect_stdout(io.StringIO()),
            ):
                validate_pipeline_references.validate_references()
            return verify

    def run_validator(self, target, folder="workflows"):
        return self.validate(f"jobs:\n  j:\n    uses: {target}\n", f".github/{folder}/caller.yaml")

    def assertRejected(self, text, name=".github/workflows/caller.yaml"):
        with self.assertRaises(SystemExit):
            self.validate(text, name)

    def test_every_written_form_of_uses_is_found_and_rejected(self):
        for form in FORMS:
            with self.subTest(form):
                text = PREFIX + form
                self.assertIn(("actions/checkout@main", False), [(t, j) for _, t, j in uses_references(text)])
                self.assertRejected(text)

    def test_central_main_is_rejected_below_job_level(self):
        central = f"{CENTRAL}/reusable-cleanup.yml@main"
        for name, text in {
            ".github/workflows/caller.yaml": f"jobs:\n  j:\n    steps:\n      - uses: {central}\n",
            ".github/actions/x/action.yml": f"runs:\n  using: composite\n  steps:\n    - uses: {central}\n",
            ".github/workflows/merge.yaml": f"jobs:\n  j:\n    <<: {{uses: {central}}}\n",
        }.items():
            with self.subTest(name):
                self.assertRejected(text, name)

    def test_one_mapping_used_as_a_job_and_a_step_is_reported_in_both_places(self):
        text = f"jobs:\n  j: &m {{uses: {CENTRAL}/reusable-cleanup.yml@main}}\n  k:\n    steps:\n      - *m\n"
        self.assertEqual({job for _, _, job in uses_references(text)}, {True, False})
        self.assertRejected(text)

    def test_malformed_references_are_rejected(self):
        sha = "a" * 40
        central = f"{CENTRAL}/reusable-cleanup.yml"
        for target in (
            f'{central}@main"',
            f"{central}@main#x",
            f'{central}@{sha}"',
            f"{central}@{sha}#x",
            f'"a/b#c@{sha}"',
            f'"a/b c@{sha}"',
        ):
            with self.subTest(target):
                self.assertRejected(f"jobs:\n  j:\n    uses: {target}\n")

    def test_duplicate_uses_keys_are_all_checked(self):
        good = f"{CENTRAL}/reusable-cleanup.yml@main"
        for first, last in (("x/y@v4", good), (good, "x/y@v4")):
            with self.subTest(first):
                self.assertRejected(f"jobs:\n  j:\n    uses: {first}\n    uses: {last}\n")

    def test_bad_references_in_odd_places_are_rejected(self):
        for text in (
            f"jobs:\n  j:\n    uses: {CENTRAL}/reusable-cleanup.yml@main\n---\njobs:\n  j:\n    steps:\n      - uses: a/b@v4\n",
            "jobs:\n  j:\n    steps:\n      - uses:\n",
            "jobs:\n  j:\n    steps:\n      - uses: [a/b@v4]\n",
        ):
            with self.subTest(text):
                self.assertRejected(text)

    def test_central_main_is_accepted_at_job_level_only(self):
        central = f"{CENTRAL}/reusable-cleanup.yml@main"
        for text in (
            f"jobs:\n  j:\n    uses: {central}\n",
            f'jobs:\n  j:\n    uses: "{central}"\n',
            f"jobs:\n  j:\n    uses: {central} # comment\n",
            f"jobs: {{j: {{uses: {central}}}}}\n",
        ):
            with self.subTest(text):
                self.validate(text).assert_not_called()

    def test_sha_references_in_flow_style_and_with_an_anchor_are_verified_once(self):
        sha = "a" * 40
        text = f"jobs:\n  j:\n    steps: [{{uses: a/b@{sha}}}]\n  k:\n    steps:\n      - uses: &a a/b@{sha}\n"
        self.validate(text).assert_called_once_with("a/b", sha)

    def test_input_named_uses_and_non_mapping_documents_are_accepted(self):
        for text in ("on:\n  workflow_call:\n    inputs:\n      uses:\n        type: string\n", "", "hello\n", "- a\n- b\n"):
            with self.subTest(text):
                self.validate(text).assert_not_called()

    def test_failure_names_the_line_of_the_step(self):
        with self.assertRaises(SystemExit) as raised:
            self.validate(PREFIX + FORMS[0])
        self.assertIn("caller.yaml:5:", str(raised.exception))

    def test_aliases_are_not_expanded(self):
        self.assertEqual(uses_references("a: &a\n  b: *a\n  uses: x/y@v1\n"), [(3, "x/y@v1", False)])
        self.assertEqual(len(uses_references(BOMB)), 1)

    def test_central_main_is_rejected_outside_workflows_and_boilerplate(self):
        text = f"jobs:\n  j:\n    uses: {CENTRAL}/reusable-cleanup.yml@main\n"
        for name in ("test/w.yml", "test/a/action.yml", ".github/actions/x/action.yml", "app/.github/workflows/x.yml",
                     ".github/templates/x.yml", ".github/templates/x/.github/workflows/x.yml"):
            with self.subTest(name):
                self.assertRejected(text, name)

    def test_central_main_in_a_later_document_is_rejected_but_a_sha_passes(self):
        central = f"{CENTRAL}/reusable-cleanup.yml"
        self.assertRejected(f"a: 1\n---\njobs:\n  j:\n    uses: {central}@main\n")
        sha = "a" * 40
        self.validate(f"a: 1\n---\njobs:\n  j:\n    uses: {central}@{sha}\n").assert_called_once_with(CENTRAL_REPOSITORY, sha)

    def test_unparseable_text_fails_when_it_can_run_or_has_uses(self):
        broken = "{{ if }}\nkey: [\n"
        with self.assertRaises(yaml.YAMLError):
            uses_references(broken)
        self.assertRejected(broken, ".github/workflows/x.yml")
        self.assertRejected(broken, "test/a/action.yml")
        self.validate(broken, "test/chart/x.yaml").assert_not_called()
        self.assertRejected(broken + "uses: a/b@v4\n", "test/chart/x.yaml")

    def test_central_workflows_at_main_accepted_without_lookup(self):
        for name in ("DEVSECOPS_WORKFLOW_MAIN", "reusable-container", "reusable-release", "reusable-cleanup"):
            for folder in ("workflows", "boilerplate", "boilerplate/python/.github/workflows"):
                with self.subTest(f"{name}:{folder}"):
                    self.run_validator(f"{CENTRAL_REPOSITORY}/.github/workflows/{name}.yml@main", folder).assert_not_called()

    def test_central_workflow_at_full_sha_is_verified(self):
        verify = self.run_validator(f"{CENTRAL_REPOSITORY}/.github/workflows/DEVSECOPS_WORKFLOW_MAIN.yml@{'a' * 40}")
        verify.assert_called_once_with(CENTRAL_REPOSITORY, "a" * 40)

    def test_other_references_are_rejected_in_every_folder(self):
        workflows = f"{CENTRAL_REPOSITORY}/.github/workflows"
        for target in (
            f"Khairulrezz4/my-devsecops-project/.github/workflows/reusable-cleanup.yml@main",
            f"{CENTRAL_REPOSITORY}/.GitHub/workflows/reusable-cleanup.yml@main",
            f"{workflows}/reusable-cleanup.yml@Main",
            f"{CENTRAL_REPOSITORY}-x/.github/workflows/reusable-cleanup.yml@main",
            f"{workflows}/reusable-cleanup.yml@develop",
            f"{workflows}/reusable-cleanup.yml@refs/heads/main",
            f"{workflows}/reusable-cleanup.yml@main-x",
            f"{workflows}/reusable-cleanup.yml.bak@main",
            f"{workflows}/reusable-cleanup.yaml@main",
            f"{workflows}/../x.yml@main",
            f"{workflows}/sub/x.yml@main",
            f"{CENTRAL_REPOSITORY}/.github/actions/secret-scan@main",
            "actions/checkout@main",
            f"{workflows}/DEVSECOPS_WORKFLOW_MAIN.yml@REPLACE_WITH_RELEASE_SHA",
            f"{workflows}/reusable-cleanup.yml@REPLACE_WITH_RELEASE_SHA",
        ):
            for folder in ("workflows", "boilerplate", "boilerplate/python/.github/workflows"):
                with self.subTest(f"{target}:{folder}"), self.assertRaises(SystemExit):
                    self.run_validator(target, folder)

    def test_main_stays_rejected_by_the_check_for_this_repositorys_own_workflows(self):
        self.assertIsNotNone(check_target(f"{CENTRAL_REPOSITORY}/.github/workflows/DEVSECOPS_WORKFLOW_MAIN.yml@main"))

    def validate_repository(self, files, deleted=(), check=None):
        with tempfile.TemporaryDirectory() as directory, contextlib.chdir(directory):
            for name, text in files.items():
                path = Path(name)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
            for command in (["init", "-q"], ["config", "core.quotePath", "true"], ["add", "-A", "-f"]):
                subprocess.run(["git", *command], check=True, capture_output=True)
            for name in deleted:
                Path(name).unlink()
            with (
                mock.patch.object(validate_pipeline_references, "verify_commit") as verify,
                contextlib.redirect_stdout(io.StringIO()),
            ):
                (check or validate_pipeline_references.validate_references)()
            return verify

    def test_unusual_file_names_are_checked(self):
        files = {"test/é/action.yml": COMPOSITE.format("actions/checkout@v4")}
        if sys.platform == "linux":
            # Windows cannot create these names.
            files["test/a\n::warning::b/action.yml"] = files["test/é/action.yml"]
            files[f"test/{os.fsdecode(b'\xff')}/action.yml"] = files["test/é/action.yml"]
        with self.assertRaises(SystemExit) as raised:
            self.validate_repository(files)
        lines = str(raised.exception).splitlines()
        self.assertEqual(len(lines), len(files))
        self.assertFalse([line for line in lines if line.startswith("::")])

    def test_json_with_a_non_ascii_name_is_checked(self):
        with self.assertRaises(SystemExit):
            self.validate_repository({".github/é.json": "{"}, check=validate_pipeline_references.validate_json)

    def test_deleted_tracked_file_is_skipped(self):
        self.validate_repository({"test/x.yml": COMPOSITE.format("actions/checkout@v4")}, deleted=["test/x.yml"])

    def test_used_local_actions_are_checked_wherever_they_are(self):
        floating = COMPOSITE.format("actions/checkout@v4")
        pinned_user = COMPOSITE.format("./tools/b")
        for name, files in {
            "./": {"action.yml": floating, ".github/workflows/w.yml": caller("./")},
            "./tools/a": {"tools/a/action.yml": floating, ".github/workflows/w.yml": caller("./tools/a")},
            "$/tools/a": {"tools/a/action.yml": floating, ".github/workflows/w.yml": caller("$/tools/a")},
            "nested": {
                "tools/a/action.yml": pinned_user,
                "tools/b/action.yaml": floating,
                ".github/workflows/w.yml": caller("./tools/a"),
            },
            "not YAML": {"tools/a/action.yml": "{{ if }}\nkey: [\n", ".github/workflows/w.yml": caller("./tools/a")},
        }.items():
            with self.subTest(name), self.assertRaises(SystemExit):
                self.validate_repository(files)

    def test_sha_in_a_used_local_action_is_verified(self):
        sha = "a" * 40
        verify = self.validate_repository(
            {"tools/a/action.yml": COMPOSITE.format(f"a/b@{sha}"), ".github/workflows/w.yml": caller("./tools/a")}
        )
        verify.assert_called_once_with("a/b", sha)

    def test_unused_vendored_action_is_not_read(self):
        self.validate_repository(
            {"vendor/x/action.yml": COMPOSITE.format("actions/checkout@v4"), ".github/workflows/w.yml": "name: x\n"}
        ).assert_not_called()

    def test_local_action_cycle_ends(self):
        self.validate_repository(
            {
                "tools/a/action.yml": COMPOSITE.format("./tools/b"),
                "tools/b/action.yml": COMPOSITE.format("./tools/a"),
                ".github/workflows/w.yml": caller("./tools/a"),
            }
        ).assert_not_called()

    def test_central_main_is_rejected_in_a_used_local_action(self):
        central = f"{CENTRAL}/reusable-cleanup.yml@main"
        for name, action, reference in (
            ("step", COMPOSITE.format(central), "./tools/a"),
            ("job", f"jobs:\n  j:\n    uses: {central}\n", "./tools/a"),
            ("indirect", COMPOSITE.format(central), "./.github/workflows/../../tools/a"),
        ):
            with self.subTest(name), self.assertRaises(SystemExit):
                self.validate_repository({"tools/a/action.yml": action, ".github/workflows/w.yml": caller(reference)})


if __name__ == "__main__":
    unittest.main()
