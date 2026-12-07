"""Tests for the job list of the gate. The GitHub CLI is replaced by a fake; nothing reaches GitHub."""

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

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "job_summary.py"
sys.path.insert(0, str(SCRIPT.parent))

import job_summary

REPO = "owner/app"
GATE = "Pipeline Gate"
PASSED, FAILED, SKIPPED, RUNNING = "✅", "❌", "⏭️", "⏳"
FIXED_STARTS = (PASSED, FAILED, SKIPPED, RUNNING, "⚠️", "::warning::Job list unavailable: ")


def job(job_id, name, conclusion="success", status="completed", steps=None, start="2026-01-01T10:00:00Z", end="2026-01-01T10:01:12Z"):
    if conclusion == "skipped":
        end = start
    return {
        "id": job_id, "name": name, "status": status, "conclusion": conclusion,
        "started_at": start, "completed_at": end if status == "completed" else None, "steps": steps or [],
    }


def step(name, conclusion="success"):
    return {"name": name, "status": "completed", "conclusion": conclusion}


def pages(*chunks, total=None):
    count = sum(len(chunk) for chunk in chunks) if total is None else total
    return [{"total_count": count, "jobs": list(chunk)} for chunk in chunks]


class FakeGh:
    """Stands in for subprocess.run: records the call and answers with the given pages or failure."""

    def __init__(self, body=None, returncode=0, raises=None, raw=None):
        self.body, self.returncode, self.raises, self.raw = body, returncode, raises, raw
        self.calls = []

    def __call__(self, command, **kwargs):
        self.calls.append((command, kwargs))
        if self.raises:
            raise self.raises
        text = self.raw if self.raw is not None else json.dumps(self.body)
        return subprocess.CompletedProcess(command, self.returncode, text, "secret-looking stderr")


def execute(test, fake, outcome="success", attempt="1", **overrides):
    """Run main with a temporary summary file; return the exit code, stdout, and the summary text."""
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "summary.md")
        env = {
            "GITHUB_REPOSITORY": REPO, "GITHUB_RUN_ID": "4242", "GITHUB_RUN_ATTEMPT": attempt,
            "GITHUB_SERVER_URL": "https://github.com", "GITHUB_STEP_SUMMARY": path,
            "GATE_OUTCOME": outcome, "GATE_NAME": GATE,
        }
        env.update(overrides)
        out = io.StringIO()
        with mock.patch("job_summary.subprocess.run", fake), contextlib.redirect_stdout(out):
            code = job_summary.main(env)
        text = Path(env["GITHUB_STEP_SUMMARY"]).read_text(encoding="utf-8") if os.path.isfile(env["GITHUB_STEP_SUMMARY"]) else ""
    test.assertTrue(all(line.startswith(FIXED_STARTS) for line in out.getvalue().splitlines()), out.getvalue())
    return code, out.getvalue(), text


def listed(*jobs, **options):
    return FakeGh(pages(list(jobs) + [job(9, GATE, status="in_progress", conclusion=None)]), **options)


class ListTests(unittest.TestCase):
    def test_all_succeeded(self):
        fake = listed(job(1, "Script tests"), job(2, "Pipeline / Deployment Step", "skipped"))
        code, out, text = execute(self, fake)
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith(f"{PASSED} Pipeline Gate: passed. 1 succeeded, 1 skipped (attempt 1)\n"))
        self.assertIn(f"{PASSED} SUCCEEDED Script tests 1m 12s\n", out)
        self.assertIn(f"{SKIPPED} SKIPPED   Pipeline / Deployment Step\n", out)
        self.assertTrue(text.startswith(f"**{PASSED} Pipeline Gate: passed.** 1 succeeded, 1 skipped (attempt 1)\n"))
        self.assertNotIn("Failed step", text)
        self.assertNotIn(job_summary.NOT_REQUIRED, out + text)
        self.assertIn("<details><summary>Succeeded and skipped (2)</summary>", text)
        self.assertLess(text.index("Script tests"), text.index("Deployment Step"))

    def test_one_call_without_shell_for_the_attempt_and_the_gate_is_left_out(self):
        fake = listed(job(1, "Script tests"))
        execute(self, fake, attempt="3")
        (command, kwargs), = fake.calls
        self.assertEqual(command, [
            "gh", "api", "--method", "GET", "--paginate", "--slurp",
            f"repos/{REPO}/actions/runs/4242/attempts/3/jobs", "-F", "per_page=100",
        ])
        self.assertEqual((kwargs["timeout"], kwargs["encoding"], kwargs.get("shell")), (60, "utf-8", None))
        _, out, text = execute(self, listed(job(1, "Script tests")))
        self.assertNotIn(f"{GATE} ", out.split("\n", 1)[1])
        self.assertNotIn("job/9", text)
        self.assertIn('href="https://github.com/owner/app/actions/runs/4242/job/1"', text)

    def test_failed_job_is_outside_details_with_its_step(self):
        fake = listed(
            job(1, "Script tests"),
            job(2, "Pipeline / Dependency scan", "failure", steps=[step("Set up"), step("Scan dependencies", "failure"), step("Post", "skipped")], end="2026-01-01T10:01:12Z"),
            job(3, "Pipeline / Deployment Step", "skipped"),
        )
        code, out, text = execute(self, fake, outcome="failure")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith(f"{FAILED} Pipeline Gate: failed. 1 succeeded, 1 failed, 1 skipped (attempt 1)\n"))
        self.assertIn(f"{FAILED} FAILED    Pipeline / Dependency scan (step: Scan dependencies) 1m 12s\n", out)
        before, _, inside = text.partition("<details>")
        self.assertIn("Dependency scan", before)
        self.assertIn("Scan dependencies", before)
        self.assertNotIn("Dependency scan", inside)
        self.assertIn("Succeeded and skipped (2)", inside)

    def test_failed_job_without_a_failed_step_shows_a_dash(self):
        _, out, text = execute(self, listed(job(1, "Build", "failure")), outcome="failure")
        self.assertIn(f"{FAILED} FAILED    Build 1m 12s\n", out)
        self.assertIn("<td>-</td><td>1m 12s</td>", text)

    def test_every_other_result_is_shown_outside_details(self):
        fake = listed(
            job(1, "Cancelled one", "cancelled"), job(2, "Slow one", "timed_out"), job(3, "Odd one", "neutral"),
            job(4, "Running one", None, status="in_progress"), job(5, "Fine one"),
        )
        _, out, text = execute(self, fake, outcome="failure")
        before = text.partition("<details>")[0]
        for name in ("Cancelled one", "Slow one", "Odd one", "Running one"):
            self.assertIn(name, before)
        self.assertNotIn("Fine one", before)
        self.assertIn(f"{FAILED} CANCELLED Cancelled one 1m 12s\n", out)
        self.assertIn(f"{FAILED} TIMED_OUT Slow one 1m 12s\n", out)
        self.assertIn(f"{FAILED} UNKNOWN   Odd one [result: neutral] 1m 12s\n", out)
        self.assertIn(f"{RUNNING} RUNNING   Running one\n", out)
        self.assertIn("1 cancelled, 1 neutral, 1 still running, 1 timed out", out)

    def test_only_a_job_that_is_not_completed_is_still_running(self):
        for status in ("queued", "in_progress", "waiting"):
            with self.subTest(status):
                _, out, text = execute(self, listed(job(1, "Live", None, status)))
                self.assertIn(f"{RUNNING} RUNNING   Live\n", out)
                self.assertIn("1 still running", out)
        for conclusion in (None, ""):
            with self.subTest(repr(conclusion)):
                _, out, text = execute(self, listed(job(1, "Odd", conclusion)))
                self.assertIn(f"{FAILED} UNKNOWN   Odd [result: unknown] 1m 12s\n", out)
                self.assertNotIn("still running", out + text)
                self.assertIn("Odd", text.partition("<details>")[0])

    def test_a_second_job_with_the_gate_name_is_never_hidden(self):
        _, out, _ = execute(self, FakeGh(pages([job(9, GATE, None, "in_progress"), job(10, GATE, "failure")])))
        self.assertTrue(out.startswith("::warning::"))

    def test_outcome_decides_the_headline_not_the_jobs(self):
        _, out, _ = execute(self, listed(job(1, "Script tests")), outcome="failure")
        self.assertTrue(out.startswith(f"{FAILED} Pipeline Gate: failed."))
        for outcome in ("cancelled", "skipped"):
            _, out, _ = execute(self, listed(job(1, "Script tests")), outcome=outcome)
            self.assertTrue(out.startswith(f"{FAILED} Pipeline Gate: failed."))

    def test_gate_passes_while_the_changelog_job_failed_or_still_runs(self):
        failed = listed(job(1, "Script tests"), job(2, "Changelog updated", "failure", steps=[step("Check", "failure")]))
        _, out, text = execute(self, failed)
        self.assertTrue(out.startswith(f"{PASSED} Pipeline Gate: passed. 1 succeeded, 1 failed"))
        self.assertIn(f"⚠️ {job_summary.NOT_REQUIRED}\n", out)
        self.assertIn(job_summary.NOT_REQUIRED, text)
        running = listed(job(1, "Script tests"), job(2, "Changelog updated", None, status="in_progress"))
        _, out, text = execute(self, running)
        self.assertIn(f"{RUNNING} RUNNING   Changelog updated\n", out)
        self.assertNotIn(job_summary.NOT_REQUIRED, out + text)

    def test_two_pages_and_duplicates(self):
        body = pages([job(1, "A"), job(2, "B")], [job(2, "B"), job(3, "C", "failure"), job(9, GATE, None, "in_progress")], total=4)
        code, out, _ = execute(self, FakeGh(body), outcome="failure")
        self.assertEqual(code, 0)
        self.assertIn("2 succeeded, 1 failed", out)
        self.assertEqual(out.count(" B 1m 12s"), 1)
        self.assertNotIn("::warning::", out)

    def test_summary_is_appended_not_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "summary.md")
            Path(path).write_bytes(b"earlier\n")
            with mock.patch("job_summary.subprocess.run", listed(job(1, "A"))), contextlib.redirect_stdout(io.StringIO()):
                job_summary.main({
                    "GITHUB_REPOSITORY": REPO, "GITHUB_RUN_ID": "1", "GITHUB_RUN_ATTEMPT": "1",
                    "GITHUB_SERVER_URL": "https://github.com", "GITHUB_STEP_SUMMARY": path, "GATE_OUTCOME": "success", "GATE_NAME": GATE,
                })
            raw = Path(path).read_bytes()
        self.assertTrue(raw.startswith(b"earlier\n"))
        self.assertIn(PASSED.encode("utf-8"), raw)
        self.assertNotIn(b"\r", raw)

    def test_hostile_names_cannot_inject_html_or_log_commands(self):
        names = ["<script>alert(1)</script>", "a|b", "[x](y)", "`tick`", "line\n::error::boom", "##[error]bad", "%0A", "‮rtl\x1b[31m"]
        _, out, text = execute(self, listed(*[job(i, name, "failure", steps=[step(name, "failure")]) for i, name in enumerate(names, 1)]), outcome="failure")
        self.assertNotIn("<script>", text)
        self.assertIn("&lt;script&gt;", text)
        self.assertNotIn("\n::error::boom", out + text)
        self.assertNotIn("##[", out)
        self.assertNotIn("\x1b", out + text)
        self.assertEqual(text.count("<tr>"), len(names) + 1)
        self.assertNotIn("\n\n<tr>", text)
        self.assertIn("%0A", out)


class UnavailableTests(unittest.TestCase):
    def assert_unavailable(self, fake, reason, **overrides):
        code, out, text = execute(self, fake, **overrides)
        self.assertEqual(code, 0)
        self.assertEqual(out, f"::warning::Job list unavailable: {reason}\n")
        return text

    def test_each_cause_warns_and_exits_zero_and_writes_the_sentence(self):
        causes = {
            "gh is not installed": FakeGh(raises=FileNotFoundError("gh")),
            "gh cannot be run": FakeGh(raises=PermissionError("gh")),
            "gh did not answer within 60 seconds": FakeGh(raises=subprocess.TimeoutExpired("gh", 60)),
            "gh failed with exit code 1": FakeGh(returncode=1),
            "gh returned invalid JSON": FakeGh(raw="{not json"),
            "the job list has an unexpected shape": FakeGh({"jobs": []}),
            "the job list is incomplete: 1 of 2": FakeGh(pages([job(1, "A")], total=2)),
        }
        for reason, fake in causes.items():
            with self.subTest(reason):
                text = self.assert_unavailable(fake, reason, outcome="failure")
                self.assertEqual(text, f"⚠️ Job list unavailable: {reason}.\n")

    def test_the_gate_must_be_listed_exactly_once(self):
        bodies = {
            2: pages([job(1, "A"), job(9, GATE, None, "in_progress"), job(10, GATE, "failure")]),
            0: pages([job(1, "A")]),
        }
        for found, body in bodies.items():
            with self.subTest(found):
                self.assert_unavailable(FakeGh(body), f"the job list must hold exactly one job with the gate's name, found {found}")
        self.assert_unavailable(FakeGh(pages([], total=0)), "the job list must hold exactly one job with the gate's name, found 0")

    def test_only_the_gate_listed_is_valid(self):
        code, out, text = execute(self, FakeGh(pages([job(9, GATE, None, "in_progress")])))
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith(f"{PASSED} Pipeline Gate: passed. no other jobs (attempt 1)\n"))
        self.assertNotIn("unavailable", out + text)

    def test_malformed_jobs_are_unavailable(self):
        bad = [
            [{"total_count": 1, "jobs": ["x"]}],
            [{"total_count": 1, "jobs": [{"id": True, "name": "A"}]}],
            [{"total_count": "1", "jobs": []}],
            [{"total_count": 2, "jobs": [{"id": 1, "name": 5, "status": "completed", "conclusion": "success"}, job(9, GATE)]}],
            [],
        ]
        for body in bad:
            with self.subTest(body):
                code, out, _ = execute(self, FakeGh(body))
                self.assertEqual(code, 0)
                self.assertTrue(out.startswith("::warning::Job list unavailable: "))

    def test_summary_that_cannot_be_written_warns_and_exits_zero(self):
        with tempfile.TemporaryDirectory() as folder:
            for path in (folder, ""):
                with self.subTest(path):
                    fake = listed(job(1, "A"))
                    out = io.StringIO()
                    with mock.patch("job_summary.subprocess.run", fake), contextlib.redirect_stdout(out):
                        code = job_summary.main({
                            "GITHUB_REPOSITORY": REPO, "GITHUB_RUN_ID": "1", "GITHUB_RUN_ATTEMPT": "1",
                            "GITHUB_SERVER_URL": "https://github.com", "GITHUB_STEP_SUMMARY": path, "GATE_OUTCOME": "failure", "GATE_NAME": GATE,
                        })
                    self.assertEqual(code, 0)
                    self.assertTrue(out.getvalue().endswith("::warning::Job list unavailable: the step summary file cannot be written\n"))

    def test_warning_does_not_repeat_the_token_or_stderr(self):
        _, out, _ = execute(self, FakeGh(returncode=1))
        self.assertNotIn("secret-looking", out)


class EnvironmentTests(unittest.TestCase):
    def test_invalid_values_stop_before_any_gh_call(self):
        bad = {
            "GITHUB_REPOSITORY": ["", "owner", "a/b/c", "owner/app;rm -rf"],
            "GITHUB_RUN_ID": ["", "0", "12x", "-1", "1 2"],
            "GITHUB_RUN_ATTEMPT": ["", "0", "1.5", "x"],
            "GITHUB_SERVER_URL": ["", "http://github.com", "https://evil.com/x", "https://a b"],
            "GATE_OUTCOME": ["", "passed", "Success"],
            "GATE_NAME": ["", "  ", "a\nb"],
        }
        for name, values in bad.items():
            for value in values:
                with self.subTest(name=name, value=value):
                    fake = listed(job(1, "A"))
                    with self.assertRaises(SystemExit):
                        execute(self, fake, **{name: value})
                    self.assertEqual(fake.calls, [])

    def test_missing_variable_stops(self):
        fake = FakeGh()
        with mock.patch("job_summary.subprocess.run", fake), self.assertRaises(SystemExit) as caught:
            job_summary.main({})
        self.assertTrue(str(caught.exception).startswith("::error::GITHUB_REPOSITORY"))
        self.assertEqual(fake.calls, [])


class EntryPointTests(unittest.TestCase):
    def test_icons_print_on_a_stdout_that_is_not_utf8(self):
        driver = (
            "import json, os, runpy, subprocess\n"
            "from unittest import mock\n"
            "body = json.loads(os.environ['FAKE_BODY'])\n"
            "done = lambda command, **kwargs: subprocess.CompletedProcess(command, 0, json.dumps(body), '')\n"
            "with mock.patch('subprocess.run', done):\n"
            f"    runpy.run_path({str(SCRIPT)!r}, run_name='__main__')\n"
        )
        with tempfile.TemporaryDirectory() as folder:
            summary = os.path.join(folder, "summary.md")
            env = {
                **os.environ, "PYTHONIOENCODING": "ascii", "FAKE_BODY": json.dumps(pages([job(1, "A"), job(9, GATE, None, "in_progress")])),
                "GITHUB_REPOSITORY": REPO, "GITHUB_RUN_ID": "1", "GITHUB_RUN_ATTEMPT": "1", "GITHUB_SERVER_URL": "https://github.com",
                "GITHUB_STEP_SUMMARY": summary, "GATE_OUTCOME": "success", "GATE_NAME": GATE,
            }
            result = subprocess.run([sys.executable, "-c", driver], env=env, capture_output=True, check=False)
            written = Path(summary).read_bytes()
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        self.assertIn(PASSED.encode("utf-8"), result.stdout)
        self.assertIn(PASSED.encode("utf-8"), written)


if __name__ == "__main__":
    unittest.main()
