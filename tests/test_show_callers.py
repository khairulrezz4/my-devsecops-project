import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import show_callers

SHA = "a" * 40
CENTRAL = "khairulrezz4/my-devsecops-project"
X = ".github/actions/x/action.yml"
LEAF = "on: workflow_call\njobs: {}\n"
ACTION = "runs:\n  using: composite\n  steps: []\n"


def calls(reference: str) -> str:
    """Return a workflow with one job-level call."""
    return f"jobs:\n  j:\n    uses: {reference}\n"


def composite(reference: str) -> str:
    """Return a composite action with one step."""
    return f"runs:\n  using: composite\n  steps:\n    - uses: {reference}\n"


def run(files: dict[str, str], *argv: str) -> str:
    """Write files to a temporary repository, run the script there, and return its output."""
    with tempfile.TemporaryDirectory() as directory:
        for name, text in files.items():
            path = Path(directory, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        output = io.StringIO()
        with contextlib.chdir(directory), contextlib.redirect_stdout(output):
            show_callers.main(list(argv))
        return output.getvalue()


def sections(output: str) -> tuple[str, str]:
    """Split the output of a query into the direct and the transitive part."""
    direct, _, transitive = output.partition("Transitive callers")
    return direct, transitive


class ShowCallersTests(unittest.TestCase):
    def test_direct_and_transitive(self):
        files = {
            ".github/workflows/ci.yml": calls("./.github/workflows/main.yml").replace("  j:", "  p:"),
            ".github/workflows/main.yml": "jobs:\n  a:\n    runs-on: x\n    steps:\n      - uses: $/.github/actions/x\n",
            X: ACTION,
        }
        direct, transitive = sections(run(files, "x"))
        self.assertIn(".github/workflows/main.yml:5: job a uses $/.github/actions/x", direct)
        self.assertNotIn("ci.yml", direct)
        self.assertIn(".github/workflows/ci.yml:3: job p uses ./.github/workflows/main.yml", transitive)
        self.assertNotIn("main.yml:5", transitive)

    def test_central_references(self):
        main = f"{CENTRAL}/.github/workflows/main.yml"
        files = {
            ".github/workflows/main.yml": LEAF,
            ".github/boilerplate/node/ci.yml": calls(f"{main}@main"),
            ".github/workflows/pinned.yml": calls(f"{main}@{SHA}"),
            ".github/workflows/external.yml": calls(f"actions/checkout@{SHA}"),
        }
        output = run(files, "main")
        self.assertIn(f".github/boilerplate/node/ci.yml:3: job j uses {main}@main", output)
        self.assertIn(f".github/workflows/pinned.yml:3: job j uses {main}@{SHA}", output)
        self.assertNotIn("checkout", run(files))

    def test_central_prefix_ignores_case(self):
        reference = f"{CENTRAL.upper()}/.github/workflows/main.yml@main"
        files = {".github/workflows/main.yml": LEAF, ".github/workflows/w.yml": calls(reference)}
        self.assertIn(f".github/workflows/w.yml:3: job j uses {reference}", run(files, "main"))

    def test_docker_reference_is_not_an_edge(self):
        output = run({".github/workflows/w.yml": calls("docker://alpine:3")})
        self.assertNotIn("docker", output)

    def test_action_outside_github_is_followed(self):
        files = {
            ".github/workflows/w.yml": "jobs:\n  a:\n    steps:\n      - uses: ./tools/a\n",
            "tools/a/action.yml": composite("./tools/b"),
            "tools/b/action.yml": ACTION,
        }
        direct, transitive = sections(run(files, "tools/b"))
        self.assertIn("tools/a/action.yml:4: uses ./tools/b", direct)
        self.assertIn(".github/workflows/w.yml:4: job a uses ./tools/a", transitive)

    def test_workflow_named_like_an_action_file(self):
        for name in ("action.yml", "action.yaml"):
            path = f".github/workflows/{name}"
            files = {
                ".github/workflows/w.yml": calls(f"./{path}"),
                path: calls("./.github/workflows/leaf.yml"),
                ".github/workflows/leaf.yml": LEAF,
            }
            with self.subTest(name=name):
                for query in (path, name):
                    self.assertIn(".github/workflows/w.yml:3: job j", run(files, query))
                _, transitive = sections(run(files, "leaf"))
                self.assertIn(".github/workflows/w.yml:3: job j", transitive)

    def test_lint_config_is_not_a_target(self):
        files = {X: ACTION, ".github/actions/x/yamllint.yml": "extends: default\n"}
        for name in ("yamllint.yml", ".github/actions/x/yamllint.yml"):
            with self.subTest(name=name), self.assertRaises(SystemExit) as raised:
                run(files, name)
            self.assertIn("no workflow or action named", raised.exception.code)

    def test_needs(self):
        workflow = (
            "jobs:\n"
            "  a:\n    uses: ./.github/workflows/leaf.yml\n"
            "  b:\n    needs: a\n"
            "  c:\n    needs: [b]\n"
            "  d:\n    runs-on: x\n"
        )
        output = run({".github/workflows/w.yml": workflow, ".github/workflows/leaf.yml": LEAF}, "leaf")
        self.assertIn("job a uses ./.github/workflows/leaf.yml; jobs that need it: b, c\n", output)

    def test_cycle(self):
        files = {
            ".github/workflows/a.yml": calls("./.github/workflows/b.yml"),
            ".github/workflows/b.yml": calls("./.github/workflows/a.yml"),
        }
        output = run(files, "a.yml")
        self.assertEqual(output.count(".github/workflows/a.yml:3:"), 1)
        self.assertEqual(output.count(".github/workflows/b.yml:3:"), 1)

    def test_nested_actions(self):
        files = {X: ACTION, ".github/actions/y/action.yml": composite("$/.github/actions/x")}
        direct, _ = sections(run(files, "x"))
        self.assertIn(".github/actions/y/action.yml:4: uses $/.github/actions/x\n", direct)

    def test_name_forms(self):
        files = {X: ACTION, ".github/workflows/w.yml": "jobs:\n  a:\n    steps:\n      - uses: ./.github/actions/x\n"}
        expected = run(files, "x")
        for name in (
            ".github/actions/x",
            "./.github/actions/x/",
            "$/.github/actions/x",
            ".github/actions/x/action.yml",
            ".github\\actions\\x",
        ):
            with self.subTest(name=name):
                self.assertEqual(run(files, name), expected)
        self.assertEqual(run(files, "w"), run(files, "w.yml"))

    def test_errors(self):
        files = {
            X: ACTION,
            ".github/dependabot.yml": "version: 2\n",
            ".github/workflows/same.yml": LEAF,
            ".github/boilerplate/node/same.yml": LEAF,
        }
        for name in ("nope", "scripts/x.py", "dependabot.yml", "same.yml"):
            with self.subTest(name=name), self.assertRaises(SystemExit) as raised:
                run(files, name)
            self.assertTrue(raised.exception.code)
        self.assertIn(".github/workflows/same.yml", raised.exception.code)
        self.assertIn(".github/boilerplate/node/same.yml", raised.exception.code)
        with self.assertRaises(SystemExit) as raised:
            run({"README.md": ""}, "x")
        self.assertTrue(raised.exception.code)
        with self.assertRaises(SystemExit) as raised:
            run({X: ACTION, ".github/workflows/bad.yml": "jobs: [\n"}, "x")
        self.assertIn(".github/workflows/bad.yml", raised.exception.code)

    def test_no_caller(self):
        output = run({X: ACTION}, "x")
        self.assertIn("No caller in this repository.", output)
        self.assertIn(show_callers.LIMITS, output)

    def test_deleted_action_lists_callers(self):
        files = {".github/workflows/w.yml": "jobs:\n  a:\n    steps:\n      - uses: ./.github/actions/gone\n"}
        self.assertIn(".github/workflows/w.yml:4: job a", run(files, "gone"))

    def test_all_edges(self):
        files = {".github/workflows/w.yml": calls("./.github/workflows/leaf.yml"), ".github/workflows/leaf.yml": LEAF}
        output = run(files)
        self.assertIn(".github/workflows/w.yml:3: job j uses ./.github/workflows/leaf.yml", output)
        self.assertIn("Without a caller:\n.github/workflows/w.yml\n", output)
        self.assertIn(show_callers.LIMITS, output)

    def test_real_repository(self):
        output = io.StringIO()
        with contextlib.chdir(ROOT), contextlib.redirect_stdout(output):
            show_callers.main(["DEVSECOPS_WORKFLOW_MAIN"])
        self.assertIn(".github/workflows/ci.yml:", output.getvalue())
        self.assertIn(".github/boilerplate/node/", output.getvalue())


if __name__ == "__main__":
    unittest.main()
