"""Repository rules that used to live in agent prose, enforced as tests."""

import ast
import re
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_docs
from validate_pipeline_references import USES_PATTERN, check_local, check_target

WORKFLOWS = sorted((ROOT / ".github/workflows").glob("*.yml"))
ACTIONS = sorted((ROOT / ".github/actions").glob("*/action.yml"))
TEMPLATE = ROOT / ".github/templates/pipeline_dso.yaml"
ORCHESTRATOR = ROOT / ".github/workflows/DEVSECOPS_WORKFLOW_MAIN.yml"
GUIDE = ROOT / check_docs.GUIDE
FORBIDDEN_SHELL = re.compile(r"\|\|\s*true\b|\beval\s|\|\s*(?:ba)?sh\b(?!a)")


def load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def triggers(document):
    on = document.get(True, document.get("on"))
    return set(on) if isinstance(on, dict) else {on} if isinstance(on, str) else set(on)


def steps(document):
    if "runs" in document:
        yield "action", document["runs"].get("steps", [])
    for name, job in document.get("jobs", {}).items():
        yield name, job.get("steps", [])


def section(heading):
    text = GUIDE.read_text(encoding="utf-8")
    return text.partition(heading)[2].partition("\n## ")[0].partition("\n### ")[0]


def guide_inputs(heading):
    rows = [[c.strip() for c in line.strip("|").split("|")] for line in section(heading).splitlines()]
    return {r[0].strip("`"): (r[1], r[3].strip("`'")) for r in rows if len(r) == 5 and r[0].startswith("`")}


def declared_inputs(path):
    inputs = load(path)[True]["workflow_call"].get("inputs", {})
    return {
        name: (spec["type"], "" if spec.get("default") in (None, "") else str(spec["default"]).lower())
        for name, spec in inputs.items()
    }


class WorkflowPolicyTests(unittest.TestCase):
    def test_every_workflow_sets_read_only_default_permissions(self):
        for path in WORKFLOWS + [TEMPLATE]:
            with self.subTest(path.name):
                self.assertEqual(load(path).get("permissions"), {"contents": "read"})
                self.assertNotIn("write-all", path.read_text(encoding="utf-8"))

    def test_no_pull_request_target_trigger(self):
        for path in WORKFLOWS + [TEMPLATE]:
            with self.subTest(path.name):
                self.assertNotIn("pull_request_target", triggers(load(path)))

    def test_triggered_workflows_set_concurrency(self):
        for path in WORKFLOWS + [TEMPLATE]:
            document = load(path)
            if triggers(document) != {"workflow_call"}:
                with self.subTest(path.name):
                    self.assertIn("concurrency", document)

    def test_jobs_have_name_and_timeout(self):
        for path in WORKFLOWS + [TEMPLATE]:
            for name, job in load(path)["jobs"].items():
                with self.subTest(f"{path.name}:{name}"):
                    self.assertIn("name", job)
                    if "uses" not in job:
                        self.assertIn("timeout-minutes", job)

    def test_run_blocks_are_strict_and_take_values_from_env(self):
        for path in WORKFLOWS + ACTIONS + [TEMPLATE]:
            for owner, owner_steps in steps(load(path)):
                for step in owner_steps:
                    script = step.get("run")
                    if not script:
                        continue
                    with self.subTest(f"{path.relative_to(ROOT)}:{owner}:{step.get('name')}"):
                        self.assertNotIn("${{", script, "pass values through env, not ${{ }} in run")
                        self.assertIsNone(FORBIDDEN_SHELL.search(script), "no || true, eval, or pipe to shell")
                        if "\n" in script.strip():
                            self.assertIn("set -euo pipefail", script)

    def test_remote_references_are_pinned(self):
        for path in WORKFLOWS + ACTIONS + [TEMPLATE]:
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                match = USES_PATTERN.match(line)
                if not match:
                    continue
                target = match.group(1)
                with self.subTest(f"{path.relative_to(ROOT)}:{number}"):
                    if target.startswith(("./", "$/")):
                        self.assertIsNone(check_local(str(ROOT / target.removeprefix("$/"))))
                    elif path != TEMPLATE:
                        self.assertIsNone(check_target(target))

    def test_steps_call_local_actions_by_root_path(self):
        for path in WORKFLOWS + ACTIONS:
            for owner, owner_steps in steps(load(path)):
                for step in owner_steps:
                    with self.subTest(f"{path.relative_to(ROOT)}:{owner}:{step.get('name')}"):
                        self.assertFalse(str(step.get("uses", "")).startswith("./"), "a step's ./ resolves in the caller's checkout; use $/")


class GateDefaultTests(unittest.TestCase):
    """Loosening a gate default must be a deliberate, reviewed edit to this test."""

    EXPECTED = {
        ".github/workflows/DEVSECOPS_WORKFLOW_MAIN.yml": {
            "codeql-severity-threshold": "7.0",
            "dependency-severity-threshold": "high",
        },
        ".github/workflows/reusable-security.yml": {
            "codeql-severity-threshold": "7.0",
            "dependency-severity-threshold": "high",
        },
        ".github/workflows/reusable-container.yml": {
            "severity-threshold": "high",
            "ignore-unfixed": False,
        },
    }

    def test_gate_defaults_are_unchanged(self):
        for relative, expected in self.EXPECTED.items():
            declared = load(ROOT / relative)[True]["workflow_call"]["inputs"]
            for name, default in expected.items():
                with self.subTest(f"{relative}:{name}"):
                    self.assertEqual(declared[name].get("default"), default)

    def test_yaml_lint_rules_are_unchanged(self):
        self.assertEqual(
            load(ROOT / ".github/actions/validate-pipeline/yamllint.yml"),
            {
                "extends": "default",
                "rules": {
                    "line-length": "disable",
                    "truthy": {"check-keys": False},
                    "comments": {"min-spaces-from-content": 1},
                },
            },
        )

    def test_codeql_gate_script_default_is_unchanged(self):
        source = (ROOT / "scripts/codeql_gate.py").read_text(encoding="utf-8")
        self.assertIn('parser.add_argument("--threshold", type=float, default=7.0)', source)


class TemplatePolicyTests(unittest.TestCase):
    def setUp(self):
        self.job = load(TEMPLATE)["jobs"]["devsecops"]
        self.inputs = load(ORCHESTRATOR)[True]["workflow_call"]["inputs"]

    def test_template_stays_a_safe_placeholder(self):
        self.assertTrue(self.job["uses"].endswith("@REPLACE_WITH_RELEASE_SHA"))
        self.assertIs(self.job["with"]["deploy-enabled"], False)
        self.assertNotIn("steps", self.job)

    def test_template_passes_only_declared_and_all_required_inputs(self):
        passed = set(self.job["with"])
        self.assertLessEqual(passed, set(self.inputs))
        self.assertLessEqual({n for n, s in self.inputs.items() if s.get("required")}, passed)

    def test_caller_permissions_match_self_test_and_guide(self):
        self_test = load(ROOT / ".github/workflows/ci.yml")["jobs"]["pipeline"]["permissions"]
        self.assertEqual(self.job["permissions"], self_test)
        row = next(line for line in section("## 4. Permissions").splitlines() if line.startswith("| Caller job"))
        columns = ["actions", "contents", "id-token", "pull-requests", "security-events"]
        cells = [cell.strip() for cell in row.strip("|").split("|")[1:]]
        self.assertEqual(dict(zip(columns, cells)), self.job["permissions"])

    def test_main_is_the_only_pull_request_branch_and_every_push_runs(self):
        for path in (TEMPLATE, ROOT / ".github/workflows/ci.yml"):
            with self.subTest(path.name):
                on = load(path)[True]
                self.assertEqual(on["pull_request"]["branches"], ["main"])
                self.assertEqual(on["push"]["branches"], ["**"])


class GuidePolicyTests(unittest.TestCase):
    def test_documents_pass_check_docs(self):
        self.assertEqual(check_docs.main(ROOT), 0)

    def test_guide_input_tables_match_workflows(self):
        for heading, workflow in (
            ("## 3. Input mapping", ORCHESTRATOR),
            ("### reusable-container.yml inputs", ROOT / ".github/workflows/reusable-container.yml"),
            ("### reusable-release.yml inputs", ROOT / ".github/workflows/reusable-release.yml"),
        ):
            with self.subTest(heading):
                self.assertEqual(guide_inputs(heading), declared_inputs(workflow))


class ScriptPolicyTests(unittest.TestCase):
    def test_scripts_avoid_shell_true_and_broad_except(self):
        for path in sorted((ROOT / "scripts").glob("*.py")) + sorted((ROOT / "POC").rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                with self.subTest(f"{path.name}:{getattr(node, 'lineno', 0)}"):
                    if isinstance(node, ast.keyword) and node.arg == "shell":
                        self.assertFalse(getattr(node.value, "value", True))
                    if isinstance(node, ast.ExceptHandler):
                        self.assertNotIn(ast.unparse(node.type) if node.type else "", ("", "Exception", "BaseException"))


if __name__ == "__main__":
    unittest.main()
