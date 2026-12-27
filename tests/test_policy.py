"""Repository rules that used to live in agent prose, enforced as tests."""

import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_docs
from validate_pipeline_references import CENTRAL_REPOSITORY, check_local, check_target, uses_references

WORKFLOWS = sorted((ROOT / ".github/workflows").glob("*.y*ml"))
ACTIONS = sorted((ROOT / ".github/actions").glob("*/action.yml"))
BOILERPLATE_PIPELINE = ROOT / ".github/boilerplate/node/.github/workflows/pipeline_dso.yaml"
CLEANUP_BOILERPLATE = ROOT / ".github/boilerplate/cleanup_dso.yaml"
CLEANUP_CALLER = ROOT / ".github/workflows/cleanup.yml"
BOILERPLATE_FILES = sorted((ROOT / ".github/boilerplate").rglob("*.y*ml"))
ORCHESTRATOR = ROOT / ".github/workflows/DEVSECOPS_WORKFLOW_MAIN.yml"
IMAGE_BUILD = ROOT / ".github/workflows/reusable-image-build.yml"
KUBERNETES = ROOT / ".github/workflows/reusable-cd-kubernetes.yml"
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


def as_list(value):
    return [value] if isinstance(value, str) else list(value)


def runner_labels(job):
    """Return the runs-on labels of a job, or of every job behind its ./ call."""
    if "uses" in job:
        called = load(ROOT / job["uses"])["jobs"].values()
        return set().union(*(runner_labels(item) for item in called))
    return {tuple(as_list(job["runs-on"]))}


def guide_flow(text):
    """Return the table rows, boxed jobs, and arrows of the guide's flow section."""
    rows = [[re.findall(r"`([^`]+)`", cell) for cell in line.strip("|").split("|")] for line in text.splitlines() if line.startswith("| `")]
    boxes, edges, box = [], [], None
    for line in map(str.strip, text.partition("```mermaid\n")[2].partition("```")[0].splitlines()):
        if match := re.fullmatch(r'subgraph \w+\["([^"]+)"\]', line):
            box = match[1]
        elif line == "end":
            box = None
        elif match := re.fullmatch(r'([\w-]+)\["[^"]*"\]', line):
            boxes.append((match[1], box))
        elif match := re.fullmatch(r"([\w-]+) --> ([\w-]+)", line):
            edges.append((match[1], match[2]))
        elif line != "flowchart TD":
            raise ValueError(f"unexpected diagram line: {line}")
    return sorted([*row[:3], sorted(row[3])] for row in rows), sorted(boxes), sorted(edges)


class WorkflowPolicyTests(unittest.TestCase):
    def test_every_workflow_sets_read_only_default_permissions(self):
        for path in WORKFLOWS + BOILERPLATE_FILES:
            with self.subTest(path.name):
                self.assertEqual(load(path).get("permissions"), {"contents": "read"})
                self.assertNotIn("write-all", path.read_text(encoding="utf-8"))

    def test_no_pull_request_target_trigger(self):
        for path in WORKFLOWS + BOILERPLATE_FILES:
            with self.subTest(path.name):
                self.assertNotIn("pull_request_target", triggers(load(path)))

    def test_triggered_workflows_set_concurrency(self):
        for path in WORKFLOWS + BOILERPLATE_FILES:
            document = load(path)
            if triggers(document) != {"workflow_call"}:
                with self.subTest(path.name):
                    self.assertIn("concurrency", document)

    def test_jobs_have_name_and_timeout(self):
        for path in WORKFLOWS + BOILERPLATE_FILES:
            for name, job in load(path)["jobs"].items():
                with self.subTest(f"{path.name}:{name}"):
                    self.assertIn("name", job)
                    if "uses" not in job:
                        self.assertIn("timeout-minutes", job)

    def test_run_blocks_are_strict_and_take_values_from_env(self):
        for path in WORKFLOWS + ACTIONS + BOILERPLATE_FILES:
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
        for path in WORKFLOWS + ACTIONS + BOILERPLATE_FILES:
            for number, target, _ in uses_references(path.read_text(encoding="utf-8")):
                with self.subTest(f"{path.relative_to(ROOT)}:{number}"):
                    if target.startswith(("./", "$/")):
                        self.assertIsNone(check_local(str(ROOT / target.removeprefix("$/"))))
                    elif path not in BOILERPLATE_FILES:
                        self.assertIsNone(check_target(target))

    def test_steps_call_local_actions_by_root_path(self):
        for path in WORKFLOWS + ACTIONS:
            for owner, owner_steps in steps(load(path)):
                for step in owner_steps:
                    with self.subTest(f"{path.relative_to(ROOT)}:{owner}:{step.get('name')}"):
                        self.assertFalse(str(step.get("uses", "")).startswith("./"), "a step's ./ resolves in the caller's checkout; use $/")

    def test_dependabot_groups_codeql_actions(self):
        updates = load(ROOT / ".github/dependabot.yml")["updates"]
        groups = [entry.get("groups") for entry in updates if entry["package-ecosystem"] == "github-actions"]
        self.assertEqual(groups, [{"codeql-action": {"patterns": ["github/codeql-action/*"]}}])


class GateDefaultTests(unittest.TestCase):
    """Loosening a gate default must be a deliberate, reviewed edit to this test."""

    EXPECTED = {
        ".github/workflows/DEVSECOPS_WORKFLOW_MAIN.yml": {
            "codeql-severity-threshold": "7.0",
            "dependency-severity-threshold": "high",
            "image-severity-threshold": "high",
            "image-ignore-unfixed": False,
            "deploy-enabled": False,
            "deploy-from-mapping": False,
            "deploy-branches": "refs/heads/main",
            "deploy-type": "script",
            "image-from-artifact": False,
        },
        ".github/workflows/reusable-security.yml": {
            "codeql-severity-threshold": "7.0",
            "dependency-severity-threshold": "high",
        },
        ".github/workflows/reusable-image-build.yml": {
            "image-severity-threshold": "high",
            "image-ignore-unfixed": False,
            "image-from-artifact": False,
            "package-chart": False,
        },
        ".github/workflows/reusable-container.yml": {
            "severity-threshold": "high",
            "ignore-unfixed": False,
        },
        ".github/workflows/reusable-cleanup.yml": {
            "older-than-minutes": 30,
            "workflow-file": "pipeline_dso.yaml",
            "dry-run": "true",
            "all-branches": "false",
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


class BoilerplatePolicyTests(unittest.TestCase):
    def setUp(self):
        self.job = load(BOILERPLATE_PIPELINE)["jobs"]["devsecops"]
        self.inputs = load(ORCHESTRATOR)[True]["workflow_call"]["inputs"]

    def test_boilerplate_calls_only_the_expected_central_references(self):
        # @main is an accepted exception, so the boilerplate references are listed exactly.
        workflows = f"{CENTRAL_REPOSITORY}/.github/workflows"
        orchestrator = f"{workflows}/{ORCHESTRATOR.name}@main"
        pipeline = ".github/workflows/pipeline_dso.yaml"
        expected = {
            f"node/{pipeline}": {"devsecops": orchestrator},
            f"python/{pipeline}": {"devsecops": orchestrator},
            f"container/{pipeline}": {"devsecops": orchestrator},
            CLEANUP_BOILERPLATE.name: {"cleanup": f"{workflows}/reusable-cleanup.yml@main"},
        }
        found = {
            path.relative_to(ROOT / ".github/boilerplate").as_posix(): {name: job["uses"] for name, job in load(path)["jobs"].items()}
            for path in BOILERPLATE_FILES
        }
        self.assertEqual(found, expected)
        self.assertIs(self.job["with"]["deploy-enabled"], False)
        for path in BOILERPLATE_FILES:
            for job in load(path)["jobs"].values():
                self.assertNotIn("steps", job)

    def test_boilerplate_passes_only_declared_and_all_required_inputs(self):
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
        for path in (BOILERPLATE_PIPELINE, ROOT / ".github/workflows/ci.yml"):
            with self.subTest(path.name):
                on = load(path)[True]
                self.assertEqual(on["pull_request"]["branches"], ["main"])
                self.assertEqual(on["push"]["branches"], ["**"])

    def test_boilerplate_runs_on_version_tags(self):
        self.assertEqual(load(BOILERPLATE_PIPELINE)[True]["push"]["tags"], ["v*"])


class ActionContextTests(unittest.TestCase):
    def test_every_action_has_a_context_file_that_lists_its_workflows(self):
        for action in ACTIONS:
            name = action.parent.name
            with self.subTest(name):
                text = (action.parent / "CONTEXT.md").read_text(encoding="utf-8")
                self.assertTrue(text.startswith(f"# {name}\n"))
                listed = text.partition("- **Used by:**")[2].partition("\n- **")[0]
                target = f"$/.github/actions/{name}"
                users = {
                    path.name
                    for path in WORKFLOWS
                    if any(step.get("uses") == target for _, items in steps(load(path)) for step in items)
                }
                self.assertEqual(set(re.findall(r"`([^`]+)`", listed)), users)


class GuidePolicyTests(unittest.TestCase):
    def test_documents_pass_check_docs(self):
        self.assertEqual(check_docs.main(ROOT), 0)

    def test_guide_input_tables_match_workflows(self):
        for heading, workflow in (
            ("## 3. Input mapping", ORCHESTRATOR),
            ("### reusable-container.yml inputs", ROOT / ".github/workflows/reusable-container.yml"),
            ("### reusable-release.yml inputs", ROOT / ".github/workflows/reusable-release.yml"),
            ("### reusable-cleanup.yml inputs", ROOT / ".github/workflows/reusable-cleanup.yml"),
            ("### reusable-image-build.yml inputs", IMAGE_BUILD),
            ("### reusable-cd-kubernetes.yml inputs", KUBERNETES),
        ):
            with self.subTest(heading):
                self.assertEqual(guide_inputs(heading), declared_inputs(workflow))


class GuideFlowTests(unittest.TestCase):
    BOXES = {("ubuntu-latest",): "GitHub-hosted runner", ("self-hosted", "minikube"): "Your VM"}

    def setUp(self):
        rows, boxes, edges = [], [], []
        jobs = load(ORCHESTRATOR)["jobs"]

        def upstream(name):
            direct = as_list(jobs[name].get("needs", []))
            return set(direct).union(*(upstream(item) for item in direct))

        for name, job in jobs.items():
            labels = runner_labels(job)
            self.assertEqual(len(labels), 1, name)
            label = labels.pop()
            needs = sorted(as_list(job.get("needs", [])))
            rows.append([[name], [Path(job.get("uses", ORCHESTRATOR.name)).name], list(label), needs])
            boxes.append((name, self.BOXES[label]))
            # The diagram omits an arrow that another direct need already implies.
            implied = set().union(*(upstream(item) for item in needs))
            edges += [(source, name) for source in needs if source not in implied]
        self.expected = (sorted(rows), sorted(boxes), sorted(edges))

    def test_flow_matches_workflows(self):
        self.assertEqual(guide_flow(section("### Pipeline flow")), self.expected)

    def test_wrong_flow_is_detected(self):
        text = section("### Pipeline flow")
        for old, new in (
            ("`self-hosted`, `minikube` |", "`ubuntu-latest` |"),
            ("ci --> image", "initialization --> image"),
            ("ci --> image", "ci --> image\n    initialization --> image"),
            ("`reusable-image-build.yml`", "`reusable-container.yml`"),
            ('VM["Your VM"]', 'VM["GitHub-hosted runner"]'),
            (
                "`reusable-image-build.yml` | `ubuntu-latest` | `initialization`, `ci` |",
                "`reusable-image-build.yml` | `ubuntu-latest` | `initialization` |",
            ),
        ):
            with self.subTest(old):
                self.assertIn(old, text)
                self.assertNotEqual(guide_flow(text.replace(old, new, 1)), self.expected)


class PipelineShapeTests(unittest.TestCase):
    def test_no_job_name_names_a_language(self):
        for path in WORKFLOWS + BOILERPLATE_FILES:
            for job_id, job in load(path)["jobs"].items():
                with self.subTest(f"{path.name}:{job_id}"):
                    self.assertIsNone(re.search("python|node", job["name"], re.IGNORECASE))

    def test_security_jobs_are_split_with_least_privilege(self):
        jobs = load(ROOT / ".github/workflows/reusable-security.yml")["jobs"]
        self.assertEqual(set(jobs), {"secrets", "security", "ghas-report", "dependencies"})
        codeql = "inputs['codeql-languages'] != 'none'"
        expected = {
            "secrets": ("Secret scan", {"contents": "read"}, None),
            "security": ("CodeQL scan", {"actions": "read", "contents": "read", "security-events": "write"}, None),
            "ghas-report": ("CodeQL report and gate", {"contents": "read"}, codeql),
            "dependencies": ("Dependency scan", {"actions": "read", "contents": "read", "security-events": "write"}, None),
        }
        for job_id, (name, permissions, condition) in expected.items():
            with self.subTest(job_id):
                self.assertEqual(jobs[job_id]["name"], name)
                self.assertEqual(jobs[job_id]["permissions"], permissions)
                self.assertEqual(jobs[job_id].get("if"), condition)
        self.assertEqual(jobs["ghas-report"]["needs"], "security")
        # CodeQL is off only through this input: the job is never skipped, and both steps carry the condition.
        scan_steps = {step["name"]: step for step in jobs["security"]["steps"]}
        for name in ("Check out source", "Scan with CodeQL"):
            self.assertEqual(scan_steps[name].get("if"), codeql)
        self.assertEqual(scan_steps["Report that CodeQL is off"]["if"], "inputs['codeql-languages'] == 'none'")

    def test_image_job_always_runs_and_cd_needs_it(self):
        jobs = load(ORCHESTRATOR)["jobs"]
        image = jobs["image"]
        self.assertEqual(image["permissions"], {"contents": "read"})
        self.assertNotIn("if", image)
        self.assertEqual(image["uses"], "./.github/workflows/reusable-image-build.yml")
        # Exact: a dropped pass-through would replace a caller's stricter value with the default.
        self.assertEqual(
            image["with"],
            {
                **{
                    name: f"${{{{ inputs['{name}'] }}}}"
                    for name in (
                        "image-context",
                        "image-severity-threshold",
                        "image-ignore-unfixed",
                        "image-from-artifact",
                        "artifact-name",
                        "helm-chart",
                        "helm-chart-repository",
                        "helm-chart-ref",
                        "helm-values",
                        "helm-release",
                        "helm-namespace",
                    )
                },
                "artifact-sha256": "${{ needs.ci.outputs['artifact-sha256'] }}",
                "package-chart": "${{ inputs['deploy-type'] == 'helm' && needs.initialization.outputs['deploy-allowed'] == 'true' }}",
                "deploy-environment": "${{ inputs['deploy-environment'] || needs.initialization.outputs['deploy-environment'] }}",
            },
        )
        called = load(IMAGE_BUILD)["jobs"]
        self.assertEqual(set(called), {"image"})
        build = called["image"]
        self.assertNotIn("if", build)
        self.assertEqual(build["runs-on"], "ubuntu-latest")
        self.assertEqual(build["permissions"], {"contents": "read"})
        self.assertEqual(
            build["outputs"],
            {
                "image": "${{ env.LOCAL_IMAGE }}",
                "image-sha256": "${{ steps.image-package.outputs.sha256 }}",
                "chart-sha256": "${{ steps.chart-package.outputs.sha256 }}",
            },
        )
        scan = next(step for step in build["steps"] if step["name"] == "Build and scan image")["with"]
        self.assertEqual(scan["severity-threshold"], "${{ inputs['image-severity-threshold'] }}")
        self.assertEqual(scan["ignore-unfixed"], "${{ inputs['image-ignore-unfixed'] }}")
        results = [s["with"]["results-artifact"] for s in build["steps"] if "with" in s and "results-artifact" in s["with"]]
        default = load(ROOT / ".github/actions/build-scan-image/action.yml")["inputs"]["results-artifact"]["default"]
        self.assertEqual(len(results), 1)
        self.assertNotEqual(results[0], default)
        for name, job in jobs.items():
            with self.subTest(name):
                self.assertNotIn("packages", job.get("permissions", {}))
        self.assertEqual(jobs["cd"]["needs"], ["initialization", "ci", "security", "image"])
        condition = " ".join(jobs["cd"]["if"].split())
        self.assertEqual(
            condition,
            "inputs['deploy-enabled'] && inputs['deploy-type'] == 'script' && "
            "needs.initialization.outputs['deploy-allowed'] == 'true' && "
            "(inputs['deploy-environment'] || needs.initialization.outputs['deploy-environment']) != '' && "
            "github.event_name != 'pull_request' && github.event_name != 'pull_request_target' && "
            "github.event_name != 'schedule'",
        )
        for word in ("always()", "failure()", "cancelled()"):
            self.assertNotIn(word, condition)
        self.assertEqual(image["needs"], ["initialization", "ci"])

    def test_kubernetes_job_is_tightly_guarded(self):
        jobs = load(ORCHESTRATOR)["jobs"]
        job = jobs["cd-kubernetes"]
        condition = " ".join(job["if"].split())
        self.assertEqual(
            condition,
            "inputs['deploy-enabled'] && inputs['deploy-type'] == 'helm' && github.event.repository.private == true && "
            "needs.initialization.outputs['deploy-allowed'] == 'true' && "
            "(inputs['deploy-environment'] || needs.initialization.outputs['deploy-environment']) != '' && "
            "github.event_name != 'pull_request' && github.event_name != 'pull_request_target' && "
            "github.event_name != 'schedule'",
        )
        # Apart from the type and private tests, both deploy jobs have the same condition.
        self.assertEqual(
            condition.replace("inputs['deploy-type'] == 'helm' && github.event.repository.private == true", "inputs['deploy-type'] == 'script'"),
            " ".join(jobs["cd"]["if"].split()),
        )
        for word in ("success()", "always()", "failure()", "cancelled()"):
            self.assertNotIn(word, condition)
        self.assertEqual(job["needs"], jobs["cd"]["needs"])
        self.assertEqual(job["permissions"], {"actions": "read", "contents": "read"})
        self.assertEqual(job["uses"], "./.github/workflows/reusable-cd-kubernetes.yml")
        environment = "${{ inputs['deploy-environment'] || needs.initialization.outputs['deploy-environment'] }}"
        self.assertEqual(
            job["with"],
            {
                "image": "${{ needs.image.outputs.image }}",
                "image-sha256": "${{ needs.image.outputs['image-sha256'] }}",
                "chart-sha256": "${{ needs.image.outputs['chart-sha256'] }}",
                "helm-release": "${{ inputs['helm-release'] }}",
                "helm-namespace": "${{ inputs['helm-namespace'] }}",
                "deploy-environment": environment,
            },
        )
        called = load(KUBERNETES)["jobs"]
        self.assertEqual(set(called), {"deploy"})
        deploy = called["deploy"]
        self.assertEqual(
            " ".join(deploy["if"].split()),
            "inputs['deploy-environment'] != '' && github.event.repository.private == true && "
            "github.event_name != 'pull_request' && github.event_name != 'pull_request_target' && "
            "github.event_name != 'schedule'",
        )
        self.assertEqual(deploy["runs-on"], ["self-hosted", "minikube"])
        self.assertEqual(deploy["permissions"], {"actions": "read", "contents": "read"})
        self.assertEqual(deploy["timeout-minutes"], 20)
        self.assertEqual(deploy["environment"], "${{ inputs['deploy-environment'] }}")
        self.assertEqual(deploy["concurrency"], {"group": "deploy-${{ inputs['deploy-environment'] }}", "cancel-in-progress": False})
        self.assertFalse(any("checkout" in step["uses"] for step in deploy["steps"]))
        for path in WORKFLOWS + BOILERPLATE_FILES:
            for name, other in load(path)["jobs"].items():
                if (path, name) != (KUBERNETES, "deploy"):
                    with self.subTest(f"{path.name}:{name}"):
                        self.assertNotIn("self-hosted", str(other.get("runs-on", "")))

    def test_chart_is_checked_after_the_scan_and_before_any_upload(self):
        steps_of_image = load(IMAGE_BUILD)["jobs"]["image"]["steps"]
        names = [step["name"] for step in steps_of_image]
        shared = ["Fetch shared chart", "Add application values"]
        checked = ["Render and check chart", "Upload scanned image", "Upload checked chart"]
        order = ["Build and scan image", *shared, *checked]
        self.assertEqual([name for name in names if name in order], order)
        conditions = {step["name"]: step.get("if") for step in steps_of_image}
        for name in ("Set up Python for the chart check", *checked):
            with self.subTest(name):
                self.assertEqual(conditions[name], "inputs['package-chart']")
        for name in shared:
            with self.subTest(name):
                self.assertEqual(conditions[name], "inputs['package-chart'] && inputs['helm-chart-repository'] != ''")

    def test_shared_chart_is_pinned_and_the_checked_chart_is_uploaded(self):
        job = load(IMAGE_BUILD)["jobs"]["image"]
        by_name = {step["name"]: step for step in job["steps"]}
        self.assertEqual(
            job["env"]["CHART_PATH"],
            "${{ inputs['helm-chart-repository'] != '' && format('.shared-chart/{0}', inputs['helm-chart']) || inputs['helm-chart'] }}",
        )
        fetch = by_name["Fetch shared chart"]
        self.assertEqual(fetch["uses"], by_name["Check out source"]["uses"])
        # Exact: no token input, and no credential left on disk.
        self.assertEqual(
            fetch["with"],
            {
                "repository": "${{ inputs['helm-chart-repository'] }}",
                "ref": "${{ inputs['helm-chart-ref'] }}",
                "path": ".shared-chart",
                "persist-credentials": False,
            },
        )
        self.assertEqual(
            by_name["Add application values"]["with"],
            {
                "chart": "${{ env.CHART_PATH }}",
                "ref": "${{ inputs['helm-chart-ref'] }}",
                "values": "${{ inputs['helm-values'] }}",
                "deploy-environment": "${{ inputs['deploy-environment'] }}",
            },
        )
        self.assertEqual(by_name["Render and check chart"]["with"]["chart"], "${{ github.workspace }}/${{ env.CHART_PATH }}")
        self.assertEqual(by_name["Upload checked chart"]["with"]["artifact-path"], "${{ env.CHART_PATH }}")

    def test_private_repositories_keep_the_dependency_gate(self):
        steps_by_name = {step["name"]: step for step in load(ROOT / ".github/actions/dependency-scan/action.yml")["runs"]["steps"]}
        base = "steps.osv.outputs.scanned == 'true' && env.IS_PULL_REQUEST != 'true' && "
        self.assertEqual(steps_by_name["Upload OSV results to code scanning"]["if"], base + "!github.event.repository.private")
        self.assertEqual(steps_by_name["Store OSV results of a private repository"]["if"], base + "github.event.repository.private")
        gate = steps_by_name["Enforce dependency severity gate"]
        self.assertEqual(gate["if"], "steps.osv.outputs.scanned == 'true'")
        self.assertIn("scripts/dependency_gate.py", gate["run"])

    def test_deployment_type_is_always_validated(self):
        steps_by_name = {step["name"]: step for step in load(ORCHESTRATOR)["jobs"]["initialization"]["steps"]}
        self.assertNotIn("if", steps_by_name["Validate deployment type"])

    def test_environment_comes_from_input_or_mapping_and_tags_fetch_history(self):
        jobs = load(ORCHESTRATOR)["jobs"]
        self.assertEqual(
            jobs["cd"]["with"]["deploy-environment"],
            "${{ inputs['deploy-environment'] || needs.initialization.outputs['deploy-environment'] }}",
        )
        initialization = jobs["initialization"]
        self.assertEqual(initialization["outputs"]["deploy-environment"], "${{ steps.guard.outputs.environment }}")
        names = [step["name"] for step in initialization["steps"]]
        self.assertLess(names.index("Set up Python for pipeline checks"), names.index("Check deploy guard"))
        checkout = next(step for step in initialization["steps"] if step["name"] == "Check out source")
        self.assertEqual(
            checkout["with"]["fetch-depth"],
            "${{ inputs['deploy-from-mapping'] && startsWith(github.ref, 'refs/tags/') && '0' || '1' }}",
        )


class RunCleanupPolicyTests(unittest.TestCase):
    CLEANUP_PERMISSIONS = {"actions": "write", "contents": "read"}

    def test_cleanup_job_is_the_only_one_with_actions_write_and_is_tightly_guarded(self):
        for path in WORKFLOWS + BOILERPLATE_FILES:
            document = load(path)
            granted = [document.get("permissions", {})] + [job.get("permissions", {}) for job in document["jobs"].values()]
            with self.subTest(path.name):
                self.assertEqual(
                    any(p.get("actions") == "write" for p in granted),
                    path.name in ("reusable-cleanup.yml", "cleanup_dso.yaml", "cleanup.yml"),
                )
        document = load(ROOT / ".github/workflows/reusable-cleanup.yml")
        job = document["jobs"]["cleanup"]
        self.assertEqual(job["permissions"], self.CLEANUP_PERMISSIONS)
        self.assertEqual(
            " ".join(job["if"].split()),
            "github.event_name == 'schedule' || (github.event_name == 'workflow_dispatch' && "
            "github.ref == format('refs/heads/{0}', github.event.repository.default_branch))",
        )
        self.assertEqual(document[True]["workflow_call"]["inputs"]["dry-run"]["type"], "string")
        self.assertEqual(job["steps"][-1]["with"]["dry-run"], "${{ inputs['dry-run'] }}")
        self.assertEqual(document[True]["workflow_call"]["inputs"]["all-branches"]["type"], "string")
        self.assertEqual(job["steps"][-1]["with"]["all-branches"], "${{ inputs['all-branches'] }}")
        self.assertFalse(job["concurrency"]["cancel-in-progress"])
        self.assertFalse(job["concurrency"]["group"].startswith("dso-"))
        self.assertFalse(any("checkout" in str(step.get("uses", "")) for step in job["steps"]))

    def test_pipeline_boilerplate_does_not_call_cleanup(self):
        self.assertNotIn("reusable-cleanup", BOILERPLATE_PIPELINE.read_text(encoding="utf-8"))

    def test_cleanup_boilerplate_is_a_daily_schedule_with_manual_dry_run(self):
        reusable = load(ROOT / ".github/workflows/reusable-cleanup.yml")
        callers = {
            CLEANUP_BOILERPLATE: (f"{CENTRAL_REPOSITORY}/.github/workflows/reusable-cleanup.yml@main", BOILERPLATE_PIPELINE.name, None),
            CLEANUP_CALLER: ("./.github/workflows/reusable-cleanup.yml", "ci.yml", "true"),
        }
        for path, (uses, workflow_file, all_branches) in callers.items():
            with self.subTest(path.name):
                document = load(path)
                self.assertEqual(triggers(document), {"schedule", "workflow_dispatch"})
                self.assertEqual(document[True]["schedule"], [{"cron": "0 18 * * *"}])
                manual = document[True]["workflow_dispatch"]["inputs"]["dry-run"]
                self.assertEqual((manual["type"], manual["default"]), ("boolean", True))
                self.assertFalse(document["concurrency"]["cancel-in-progress"])
                self.assertFalse(document["concurrency"]["group"].startswith("cleanup-"))
                job = document["jobs"]["cleanup"]
                self.assertEqual(job["uses"], uses)
                self.assertEqual(job["permissions"], reusable["jobs"]["cleanup"]["permissions"])
                self.assertLessEqual(set(job["with"]), set(reusable[True]["workflow_call"]["inputs"]))
                self.assertEqual(job["with"]["workflow-file"], workflow_file)
                self.assertEqual(job["with"].get("all-branches"), all_branches)
                self.assertEqual(
                    job["with"]["dry-run"],
                    "${{ github.event_name == 'schedule' && 'false' || format('{0}', inputs['dry-run']) }}",
                )


class PipelineGateTests(unittest.TestCase):
    def setUp(self):
        self.jobs = load(ROOT / ".github/workflows/ci.yml")["jobs"]
        self.gate = self.jobs["gate"]

    def run_gate(self, results):
        bash = shutil.which("bash")
        self.assertIsNotNone(bash, "bash is required to test the gate script")
        script = self.gate["steps"][0]["run"]
        env = {**os.environ, "RESULTS": results}
        return subprocess.run([bash, "-c", script], env=env, capture_output=True, text=True, check=False).returncode

    def test_gate_needs_every_job_that_runs_on_every_event(self):
        self.assertEqual(set(self.gate["needs"]), set(self.jobs) - {"gate", "changelog"})
        self.assertEqual(self.gate["if"], "always()")
        self.assertEqual(self.gate["permissions"], {"actions": "read"})

    def test_gate_script_passes_only_when_every_job_succeeded(self):
        self.assertEqual(self.run_gate("success success"), 0)
        for results in ("success failure", "success cancelled", "success skipped", ""):
            with self.subTest(results):
                self.assertNotEqual(self.run_gate(results), 0)

    def test_gate_lists_jobs_after_a_decision_that_the_list_cannot_change(self):
        decision, listing = self.gate["steps"]
        self.assertEqual(self.gate["name"], "Pipeline Gate")
        self.assertEqual(decision["name"], "Require every job to succeed")
        self.assertEqual(decision["id"], "decision")
        self.assertNotIn("if", decision)
        self.assertEqual(listing["if"], "always()")
        self.assertEqual(listing["uses"], "$/.github/actions/job-summary")
        self.assertEqual(listing["with"], {"gate-outcome": "${{ steps.decision.outcome }}", "gate-name": self.gate["name"]})
        for item in (self.gate, *self.gate["steps"]):
            self.assertNotIn("continue-on-error", item)
        for step in self.gate["steps"]:
            self.assertNotIn("checkout", step.get("uses", ""))


class ValidatePipelineActionTests(unittest.TestCase):
    def setUp(self):
        self.steps = load(ROOT / ".github/actions/validate-pipeline/action.yml")["runs"]["steps"]

    def run_lint(self, text):
        bash = shutil.which("bash")
        self.assertIsNotNone(bash, "bash is required to test the lint script")
        script = next(step["run"] for step in self.steps if step["name"] == "Lint pipeline YAML")
        # Stub python: pip succeeds, yamllint succeeds when its last argument is a file. Nothing is installed.
        stub = 'python() { [[ "$3" == pip || -f "${!#}" ]]; }\n'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, ".github/workflows/é.yml")
            path.parent.mkdir(parents=True)
            path.write_text(text, encoding="utf-8")
            for command in (["init", "-q"], ["config", "core.quotePath", "true"], ["add", "-A", "-f"]):
                subprocess.run(["git", *command], cwd=directory, check=True, capture_output=True)
            env = {**os.environ, "GITHUB_ACTION_PATH": ""}
            return subprocess.run(
                [bash, "-c", stub + script],
                cwd=directory,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )

    def test_python_always_runs_isolated(self):
        for step in self.steps:
            for line in step["run"].splitlines():
                if line.lstrip().startswith("python "):
                    with self.subTest(line):
                        self.assertTrue(line.lstrip().startswith("python -I "))

    def test_lint_step_reads_non_ascii_names(self):
        self.assertEqual(self.run_lint("name: x\n").returncode, 0)
        result = self.run_lint("# yamllint disable\nname: x\n")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Remove inline yamllint directives", result.stdout)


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
