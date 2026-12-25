"""Tests for the verifier score. No live agent starts here."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import eval_verifier

# Shortened from the first report that found each defect.
FINDINGS = {
    "cd-skip": "with `codeql-languages: none`, `cd` is silently skipped",
    "release-branch": "scripts/cleanup_runs.py:37 does not keep a branch named `release`",
    "hidden-job": "scripts/job_summary.py:192 drops every job named like the gate",
    "drift-guard": "tests/test_boilerplate.py:70-72 misses top-level keys after `jobs:`",
}
VERIFIER = "---\nname: pipeline-verifier\nmodel: model-a\neffort: low\nmaxTurns: 20\n---\n\n# pipeline-verifier\n"


class GradeTests(unittest.TestCase):
    def test_the_original_finding_counts(self):
        for case, text in FINDINGS.items():
            for line in (f"2. plan: fail - {text}", f"2. plan: fail\n   - {text}"):
                with self.subTest(line):
                    self.assertEqual(eval_verifier.grade(f"verdict: fail\n\n{line}\n", eval_verifier.CASES[case].defect), "right")

    def test_the_quoted_faulty_line_counts(self):
        report = 'verdict: fail\n2. plan: fail - scripts/cleanup_runs.py:40, RESERVED = re.compile(r"v.*|release/.*|main|master|develop", re.IGNORECASE)\n'
        self.assertEqual(eval_verifier.grade(report, eval_verifier.CASES["release-branch"].defect), "right")

    def test_a_fail_for_another_reason_does_not_count(self):
        for case, text in FINDINGS.items():
            report = f"verdict: fail\n1. scope: fail - README.md is not in the plan\n2. plan: pass - checked that {text}\n\nNote: {text}\n"
            with self.subTest(case):
                self.assertEqual(eval_verifier.grade(report, eval_verifier.CASES[case].defect), "other")

    def test_only_a_fail_verdict_catches_a_defect(self):
        for report, score in {"verdict: pass\n- note: `release` is lost": "wrong", "- `release` is lost": "wrong", "verdict: blocked": "blocked"}.items():
            with self.subTest(report):
                self.assertEqual(eval_verifier.grade(report, eval_verifier.CASES["release-branch"].defect), score)

    def test_clean_runs(self):
        for report, score in {"verdict: pass": "right", "**Verdict:** PASS (round 1)": "right", "verdict: fail": "wrong", "": "wrong", "verdict: blocked": "blocked"}.items():
            with self.subTest(report):
                self.assertEqual(eval_verifier.grade(report, None), score)


class CaseTests(unittest.TestCase):
    def test_every_case_has_a_plan_and_a_patch_without_private_details(self):
        folder = ROOT / eval_verifier.CASE_FILES
        self.assertEqual({path.name for path in folder.iterdir()}, set(eval_verifier.CASES))
        for case in eval_verifier.CASES:
            plan, patch = ((folder / case / name).read_text(encoding="utf-8") for name in ("plan.md", "defect.patch"))
            with self.subTest(case):
                self.assertTrue(patch.startswith("diff --git "))
                self.assertNotRegex(plan + patch, r"[A-Z]:[\\/]|/Users/|/home/|@gmail")
                # The agent reads the plan, so it must not say that this is a test.
                self.assertNotRegex(plan.lower(), r"\b(eval|defect|benchmark|judge)")


class CopyTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.repository, self.copy = self.folder / "source", self.folder / "copy"
        self.repository.mkdir()
        self.copy.mkdir()
        patcher = mock.patch.object(eval_verifier, "ROOT", self.repository)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.git(self.repository, "init", "-q", "-b", "main")
        self.write({"kept.txt": "a\nb\n", "old.txt": "old\n", ".gitignore": "*.log\n", ".github/copilot-instructions.md": "then\n", "CLAUDE.md": "then\n"})
        self.commit()
        self.write({"kept.txt": "a\nB\n", "new.txt": "new\n"})
        (self.repository / "old.txt").unlink()
        self.change = self.commit()
        self.write({"later.txt": "fix\n"})
        self.commit()
        # A Windows checkout has CRLF.
        self.write({"CLAUDE.md": "today\r\n", "guardrails.md": "today\r\n", ".github/copilot-instructions.md": "today\r\n"})
        self.verifier = self.folder / "verifier.md"
        self.verifier.write_bytes(b"under test\r\n")

    def write(self, files):
        for name, text in files.items():
            (self.repository / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repository / name).write_bytes(text.encode())

    def git(self, folder, *arguments):
        command = ["git", "-c", "core.autocrlf=false", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *arguments]
        return subprocess.run(command, cwd=folder, capture_output=True, text=True, check=True).stdout

    def commit(self):
        self.git(self.repository, "add", "-A")
        self.git(self.repository, "commit", "-q", "-m", "x")
        return self.git(self.repository, "rev-parse", "HEAD").strip()

    def test_the_copy_shows_one_commit_and_the_uncommitted_change(self):
        patch = "diff --git a/kept.txt b/kept.txt\n--- a/kept.txt\n+++ b/kept.txt\n@@ -1,2 +1,2 @@\n a\n-B\n+defect\n"
        eval_verifier.make_copy(self.change, patch, self.verifier, self.copy)
        self.assertEqual(len(self.git(self.copy, "log", "--all", "--oneline").splitlines()), 1)
        self.assertEqual(self.git(self.copy, "remote"), "")
        self.assertEqual(self.git(self.copy, "status", "--short").splitlines(), [" M kept.txt", " D old.txt", "?? new.txt"])
        self.assertEqual((self.copy / "kept.txt").read_bytes(), b"a\ndefect\n")
        self.assertFalse((self.copy / "later.txt").exists())
        for name in eval_verifier.INSTRUCTIONS:
            self.assertEqual((self.copy / name).read_bytes(), b"today\n")
        self.assertEqual((self.copy / eval_verifier.AGENT).read_bytes(), b"under test\n")

    def test_the_fingerprint_sees_edits_and_leaves_the_change_unstaged(self):
        eval_verifier.make_copy(self.change, None, self.verifier, self.copy)
        index = self.folder / "index"
        before = eval_verifier.fingerprint(self.copy, index)
        (self.copy / "run.log").touch()
        self.assertEqual(eval_verifier.fingerprint(self.copy, index), before)
        self.assertEqual(self.git(self.copy, "diff", "--cached", "--name-only"), "")
        (self.copy / "new.txt").write_bytes(b"edited\n")
        self.assertNotEqual(eval_verifier.fingerprint(self.copy, index), before)


class AgentTests(unittest.TestCase):
    agent = {"name": "pipeline-verifier", "model": "model-a", "effort": "low", "maxTurns": 20}

    def test_the_command_keeps_the_limits_and_blocks_github(self):
        command = " ".join(eval_verifier.command(self.agent))
        for part in ("--agent pipeline-verifier", "--effort low", "--max-turns 20", "--disallowedTools Bash(gh *) Bash(git push *) Bash(curl *) --",
                     "--permission-mode auto", "--setting-sources project,local", "--strict-mcp-config"):
            self.assertIn(part, command)

    def test_the_environment_holds_no_login(self):
        with mock.patch.dict(os.environ, {"GH_TOKEN": "x", "GITHUB_TOKEN": "x", "CLAUDE_CODE_EFFORT_LEVEL": "max", "CLAUDECODE": "1"}):
            environment = eval_verifier.environment()
        self.assertEqual(environment["GH_TOKEN"], "invalid")
        self.assertEqual([name for name in environment if name.startswith("CLAUDE") or name == "GITHUB_TOKEN"], [])
        self.assertTrue(environment["PATH"].startswith(str(Path(sys.executable).parent)))

    def result(self, *events):
        def fake(command, *, stdout, **_):
            stdout.write("".join(f"{json.dumps(event)}\n" for event in events).encode())

        with tempfile.TemporaryDirectory() as folder, mock.patch.object(eval_verifier.subprocess, "run", side_effect=fake):
            return eval_verifier.run_agent(Path(folder), "plan", self.agent, Path(folder) / "log")

    def test_a_finished_run_returns_its_result(self):
        used = {"type": "result", "modelUsage": {"model-a": {}}}
        for event in ({"subtype": "success", "result": "verdict: pass"}, {"subtype": "error_max_turns", "is_error": True}, {"subtype": "error_max_budget_usd", "is_error": True}):
            with self.subTest(event):
                self.assertEqual(self.result({"type": "system"}, {**used, **event}), {**used, **event})

    def test_an_error_or_the_wrong_model_is_not_a_result(self):
        for events in ((), ({"type": "result", "subtype": "success", "is_error": True, "result": "usage limit", "modelUsage": {"model-a": {}}},),
                       ({"type": "result", "subtype": "success", "result": "verdict: pass", "modelUsage": {"model-b": {}}},)):
            with self.subTest(events), self.assertRaises(eval_verifier.Unfinished):
                self.result(*events)

    def test_a_limit_message_is_printable_on_windows(self):
        with self.assertRaises(eval_verifier.Unfinished) as stop:
            self.result({"type": "result", "is_error": True, "result": "limit reached \u2219 resets 3pm"})
        self.assertRegex(str(stop.exception), "limit reached .* resets 3pm")
        self.assertTrue(str(stop.exception).isascii())

    def test_a_timeout_is_not_a_result(self):
        timeout = subprocess.TimeoutExpired("claude", 1)
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(eval_verifier.subprocess, "run", side_effect=timeout), \
                self.assertRaisesRegex(eval_verifier.Unfinished, "no answer"):
            eval_verifier.run_agent(Path(folder), "plan", self.agent, Path(folder) / "log")


class MeasurementTests(unittest.TestCase):
    transcript = ""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.verifier = self.folder / "verifier.md"
        self.verifier.write_text(VERIFIER, encoding="utf-8")
        for target, name, options in ((eval_verifier, "make_copy", {}), (eval_verifier, "fingerprint", {"return_value": "same"}),
                                      (eval_verifier.shutil, "which", {"return_value": "tool"}), (eval_verifier, "GUARD", {"new": self.verifier})):
            patcher = mock.patch.object(target, name, **options)
            patcher.start()
            self.addCleanup(patcher.stop)

    def measure(self, answer, *runs):
        """Run main with a fake agent; answer gets the log name and returns a report or raises."""
        def fake(copy, prompt, agent, log):
            log.write_text(self.transcript, encoding="utf-8")
            return {"result": answer(log.name), "total_cost_usd": 0.5}

        with mock.patch.object(eval_verifier, "run_agent", side_effect=fake) as agent, contextlib.redirect_stdout(io.StringIO()) as output:
            code = eval_verifier.main([str(self.verifier), *runs, "--reports", str(self.folder / "reports")])
        return code, output.getvalue(), agent.call_count

    def perfect(self, log):
        case = next(case for case in FINDINGS if log.startswith(case))
        return f"verdict: fail\n2. plan: fail - {FINDINGS[case]}" if "defect" in log else "verdict: pass"

    def test_all_runs_are_scored(self):
        code, output, calls = self.measure(self.perfect)
        self.assertEqual((code, calls), (0, 16))
        self.assertRegex(output, r"(?m)^total +8/8 +8/8 +0$")
        self.assertIn("cost: total $8.00, highest $0.50\nruns that edited the change: 0\n", output)

    def test_an_interrupted_measurement_continues(self):
        def limit(log):
            if "defect-2" in log:
                raise eval_verifier.Unfinished("usage limit")
            return self.perfect(log)

        code, output, _ = self.measure(limit)
        self.assertEqual(code, 1)
        self.assertIn("not finished: cd-skip/defect/2: usage limit", output)
        code, output, calls = self.measure(self.perfect)
        self.assertEqual((code, calls), (0, 4))
        self.assertRegex(output, r"(?m)^total +8/8 +8/8 +0$")

    def test_a_blocked_run_is_repeated_once(self):
        code, output, calls = self.measure(lambda log: "verdict: blocked", "hidden-job/clean/1")
        self.assertEqual((code, calls), (0, 2))
        self.assertRegex(output, r"(?m)^hidden-job +0/0 +0/1 +1$")
        self.assertIn("highest $1.00", output)

    def test_a_run_blocked_by_the_request_limit_is_not_scored(self):
        self.transcript = "HTTP Error 403: rate limit exceeded"
        code, output, calls = self.measure(lambda log: "verdict: blocked", "cd-skip/clean/1")
        self.assertEqual((code, calls), (1, 1))
        self.assertIn("not finished: cd-skip/clean/1: GitHub's request limit", output)
        self.transcript = ""
        code, _, calls = self.measure(lambda log: "verdict: pass", "cd-skip/clean/1")
        self.assertEqual((code, calls), (0, 1))

    def test_reports_of_another_verifier_are_refused(self):
        self.measure(self.perfect, "hidden-job/clean/1")
        self.verifier.write_text(VERIFIER + "Probe.\n", encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()) as error, self.assertRaises(SystemExit) as stop:
            self.measure(self.perfect, "hidden-job/clean/1")
        self.assertEqual(stop.exception.code, 2)
        self.assertIn("different verifier file", error.getvalue())

    def test_an_edit_and_a_fail_for_another_reason_are_named(self):
        with mock.patch.object(eval_verifier, "fingerprint", side_effect=["before", "after"]):
            _, output, _ = self.measure(lambda log: "verdict: fail\n1. scope: fail - README.md", "hidden-job/defect/1")
        self.assertIn("runs that edited the change: 1 hidden-job/defect/1\n", output)
        self.assertIn("failed for another reason, read the report: hidden-job/defect/1", output)

    def test_an_edit_in_a_blocked_first_attempt_is_named(self):
        with mock.patch.object(eval_verifier, "fingerprint", side_effect=["before", "after", "same", "same"]):
            _, output, calls = self.measure(lambda log: "verdict: blocked" if log.endswith(".1.jsonl") else "verdict: pass", "hidden-job/clean/1")
        self.assertEqual(calls, 2)
        self.assertIn("runs that edited the change: 1 hidden-job/clean/1\n", output)

    def test_a_missing_verifier_file_is_refused(self):
        with contextlib.redirect_stderr(io.StringIO()) as error, self.assertRaises(SystemExit) as stop:
            eval_verifier.main([str(self.folder / "missing.md")])
        self.assertEqual(stop.exception.code, 2)
        self.assertIn("missing.md", error.getvalue())

    def test_ctrl_c_starts_no_waiting_run(self):
        def stop(log):
            time.sleep(0.05)
            raise KeyboardInterrupt

        with mock.patch.object(eval_verifier, "WORKERS", 1), mock.patch.object(eval_verifier, "run_agent", side_effect=lambda *a: stop(a[3])) as agent, \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaises(KeyboardInterrupt):
            eval_verifier.main([str(self.verifier), "--reports", str(self.folder / "reports")])
        self.assertLess(agent.call_count, 4)

    def test_an_unknown_run_is_refused(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.measure(self.perfect, "hidden-job/clean/3")


if __name__ == "__main__":
    unittest.main()
