"""Tests for scripts/gate_weakening.py, the gate-weakening scanner and its hook."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import gate_weakening as gw

SCRIPT = ROOT / "scripts" / "gate_weakening.py"
SHA = "a" * 40
DIFF = f"""diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml
--- a/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
@@ -10,0 +11,6 @@
+      continue-on-error: true
+      - uses: actions/checkout@v4
+      - uses: actions/checkout@{SHA} # v4.2.2
+      - uses: ./.github/actions/local
+        run: make test || true
+      contents: write
--- a/tests/test_x.py
+++ b/tests/test_x.py
@@ -5 +4,0 @@
-    def test_gate(self):
--- a/old.sh
+++ /dev/null
@@ -1 +0,0 @@
-set -euo pipefail
"""


class ScanDiffTests(unittest.TestCase):
    def setUp(self):
        self.findings = gw.scan_diff(DIFF)

    def test_flags_each_weakening_with_path_and_line(self):
        self.assertIn(".github/workflows/ci.yml:11: continue-on-error: continue-on-error: true", self.findings)
        rules = [f.split(": ")[1] for f in self.findings]
        for rule in ("unpinned-uses", "or-true", "write-permission", "deleted-test"):
            self.assertIn(rule, rules)

    def test_pinned_and_local_actions_pass(self):
        self.assertEqual(1, sum("unpinned-uses" in f for f in self.findings))
        self.assertIn("ci.yml:12: unpinned-uses", "\n".join(self.findings))

    def test_removed_line_is_reported_at_old_number(self):
        self.assertIn("tests/test_x.py:5: deleted-test: def test_gate(self):", self.findings)

    def test_prose_files_never_match(self):
        prose = "--- a/CHANGELOG.md\n+++ b/CHANGELOG.md\n@@ -1,0 +2 @@\n+Blocks `|| true` and `set +e`.\n"
        self.assertEqual([], gw.scan_diff(prose))

    def test_deleted_file_keeps_its_path_and_safe_lines_pass(self):
        self.assertFalse(any(f.startswith("old.sh") or "/dev/null" in f for f in self.findings))


class RuleTests(unittest.TestCase):
    def rules(self, line):
        return [f.split(": ")[1] for f in gw.match(gw.ADDED_RULES, "p", 1, line)]

    def test_rules_match(self):
        cases = {
            "set +e": "set-plus-e",
            "x = 1  # noqa: E501": "nosec-noqa",
            "call()  # nosec B602": "nosec-noqa",
            "# shellcheck disable=SC2086": "lint-disable",
            "# yamllint disable-line": "lint-disable",
            "git commit --no-verify": "no-verify",
            "@unittest.skip('later')": "skipped-test",
            "permissions: write-all": "write-permission",
            "cmd || :": "or-true",
        }
        for line, rule in cases.items():
            with self.subTest(line=line):
                self.assertIn(rule, self.rules(line))

    def test_safe_lines_pass(self):
        for line in ("set -euo pipefail", "contents: read", "a || exit 1", "truex || truthy", "uses: docker/x@" + SHA):
            with self.subTest(line=line):
                self.assertEqual([], self.rules(line))


class MainTests(unittest.TestCase):
    def test_untracked_file_is_scanned_in_a_real_repo(self):
        with tempfile.TemporaryDirectory() as folder:
            run = lambda *a: subprocess.run(["git", *a], cwd=folder, check=True, capture_output=True)
            run("init", "-q")
            run("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "init")
            Path(folder, "new.sh").write_text("set -e\nrm x || true\n", encoding="utf-8")
            result = subprocess.run([sys.executable, "-I", str(SCRIPT)], cwd=folder, capture_output=True, text=True)
            self.assertEqual(1, result.returncode, result.stdout + result.stderr)
            self.assertIn("new.sh:2: or-true", result.stdout)

    def test_outside_a_repo_is_blocked(self):
        with tempfile.TemporaryDirectory() as folder:
            env = {**os.environ, "GIT_CEILING_DIRECTORIES": str(Path(folder).parent)}
            result = subprocess.run([sys.executable, "-I", str(SCRIPT)], cwd=folder, capture_output=True, text=True, env=env)
            self.assertEqual(2, result.returncode)
            self.assertIn("blocked", result.stdout)


class HookTests(unittest.TestCase):
    def run_hook(self, event):
        stdin = event if isinstance(event, str) else json.dumps(event)
        result = subprocess.run([sys.executable, "-I", str(SCRIPT), "hook"], input=stdin, capture_output=True, text=True)
        self.assertEqual(0, result.returncode, result.stderr)
        return json.loads(result.stdout)["hookSpecificOutput"] if result.stdout else None

    def edit(self, old, new, path="ci.yml"):
        return {"tool_name": "Edit", "tool_input": {"file_path": path, "old_string": old, "new_string": new}}

    def test_edit_adding_a_weakening_asks(self):
        out = self.run_hook(self.edit("run: make", "run: make || true"))
        self.assertEqual("ask", out["permissionDecision"])
        self.assertIn("or-true", out["permissionDecisionReason"])

    def test_existing_line_kept_by_the_edit_passes(self):
        self.assertIsNone(self.run_hook(self.edit("a || true\nb", "a || true\nc")))

    def test_safe_edit_and_prose_pass(self):
        self.assertIsNone(self.run_hook(self.edit("a", "b")))
        self.assertIsNone(self.run_hook(self.edit("a", "never add || true", path="NOTES.md")))

    def test_multiedit_and_write(self):
        multi = {"tool_name": "MultiEdit", "tool_input": {"file_path": "x.sh", "edits": [
            {"old_string": "a", "new_string": "b"}, {"old_string": "c", "new_string": "set +e"}]}}
        self.assertIn("set-plus-e", self.run_hook(multi)["permissionDecisionReason"])
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder, "w.yml")
            target.write_text("continue-on-error: true\n", encoding="utf-8")
            write = {"tool_name": "Write", "tool_input": {"file_path": str(target), "content": "continue-on-error: true\nx: 1\n"}}
            self.assertIsNone(self.run_hook(write))
            write["tool_input"]["content"] += "# noqa\n"
            self.assertIn("nosec-noqa", self.run_hook(write)["permissionDecisionReason"])

    def test_bad_input_asks(self):
        for stdin in ("not json", "{}", json.dumps({"tool_name": "Edit", "tool_input": {}})):
            with self.subTest(stdin=stdin):
                self.assertEqual("ask", self.run_hook(stdin)["permissionDecision"])


if __name__ == "__main__":
    unittest.main()
