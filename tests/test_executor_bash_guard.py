"""Tests for scripts/executor_bash_guard.py, the pipeline-executor command guard."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import executor_bash_guard as guard

SCRIPT = ROOT / "scripts" / "executor_bash_guard.py"


class ReasonTests(unittest.TestCase):
    def test_contract_commands_pass(self):
        for command in (
            "python -m unittest discover -s tests -v",
            "python -m pip install --require-hashes -r tests/requirements.txt",
            "git status --short",
            "git diff",
            "date -u -d '+8 hours' '+%d-%m-%Y %H:%M MYT'",
            "C:/Python313/python.exe -m unittest",
        ):
            with self.subTest(command=command):
                self.assertIsNone(guard.reason(command))

    def test_other_commands_are_blocked(self):
        for command in (
            "git commit -m x",
            "git push",
            "gh pr create",
            "rm -rf x",
            "python -m unittest && git push",
            "git status; rm x",
            "git status x#; rm x",
            "git status x#&& git push",
            "git diff | tee x",
            "git diff > x",
            "git diff --output=x",
            "date $(rm x)",
            "date `rm x`",
            "FOO=1 python x.py",
            "",
            "python 'unclosed",
        ):
            with self.subTest(command=command):
                self.assertIsNotNone(guard.reason(command))


class MainTests(unittest.TestCase):
    def run_hook(self, stdin):
        return subprocess.run([sys.executable, "-I", str(SCRIPT)], input=stdin, capture_output=True, text=True)

    def test_exit_codes(self):
        allowed = self.run_hook(json.dumps({"tool_input": {"command": "git status"}}))
        self.assertEqual(0, allowed.returncode)
        blocked = self.run_hook(json.dumps({"tool_input": {"command": "git push"}}))
        self.assertEqual(2, blocked.returncode)
        self.assertIn("only git status and git diff", blocked.stderr)

    def test_bad_input_fails_closed(self):
        for stdin in ("not json", "{}", json.dumps({"tool_input": {"command": 1}})):
            with self.subTest(stdin=stdin):
                self.assertEqual(2, self.run_hook(stdin).returncode)


if __name__ == "__main__":
    unittest.main()
