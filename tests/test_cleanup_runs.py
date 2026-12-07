"""Tests for the run cleanup script. The GitHub CLI is replaced by a fake; nothing reaches GitHub."""

import contextlib
import io
import json
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import cleanup_runs

REPO = "owner/app"
BRANCH = "feat/x"
NOW = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
CURRENT = cleanup_runs.Current(run_id=100, workflow_id=7, run_number=10, head_sha="sha-current")
MAX_AGE = timedelta(minutes=30)
ARGS = ["--repository", REPO, "--run-id", "100", "--branch", BRANCH, "--older-than-minutes", "30"]


def ago(minutes=0, seconds=0):
    return (NOW - timedelta(minutes=minutes, seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(run_id, number=5, sha="sha-old", updated=None, **fields):
    item = {
        "id": run_id,
        "run_number": number,
        "head_sha": sha,
        "head_branch": BRANCH,
        "head_repository": {"full_name": REPO},
        "workflow_id": 7,
        "status": "completed",
        "created_at": ago(minutes=600),
        "updated_at": updated or ago(minutes=60),
    }
    item.update(fields)
    return item


def choose(*runs):
    return cleanup_runs.select(list(runs), CURRENT, BRANCH, REPO, NOW, MAX_AGE)


class FakeGh:
    """Stands in for subprocess.run: answers the three gh calls the script makes and records them."""

    def __init__(self, runs, pages=1, fail=None, current=None, delete_output=""):
        self.runs = runs
        self.pages = pages
        self.fail = fail
        self.current = current or {"workflow_id": 7, "run_number": 10, "head_sha": "sha-current"}
        self.delete_output = delete_output
        self.calls = []

    def __call__(self, command, **kwargs):
        assert command[0] == "gh" and kwargs.get("shell") is None, command
        self.calls.append(command)
        if self.fail in ("list", "delete") and self.fail == self.kind(command):
            return subprocess.CompletedProcess(command, 1, "", "boom")
        kind = self.kind(command)
        if kind == "current":
            return subprocess.CompletedProcess(command, 0, json.dumps(self.current), "")
        if kind == "list":
            size = max(1, -(-len(self.runs) // self.pages))
            pages = [{"workflow_runs": self.runs[i : i + size]} for i in range(0, len(self.runs), size)]
            return subprocess.CompletedProcess(command, 0, json.dumps(pages or [{"workflow_runs": []}]), "")
        if kind == "delete":
            return subprocess.CompletedProcess(command, 0, self.delete_output, "")
        raise AssertionError(f"unexpected gh call: {command}")

    @staticmethod
    def kind(command):
        if "DELETE" in command:
            return "delete"
        return "list" if "--paginate" in command else "current"

    def deleted(self):
        return [int(c[-1].rsplit("/", 1)[1]) for c in self.calls if "DELETE" in c]


def execute(fake, args=None):
    with mock.patch("cleanup_runs.subprocess.run", fake), contextlib.redirect_stdout(io.StringIO()):
        return cleanup_runs.main(args or ARGS, now=NOW)


class AgeTests(unittest.TestCase):
    def test_boundaries(self):
        self.assertEqual(choose(run(1, updated=ago(minutes=29, seconds=59))), [])
        self.assertEqual(choose(run(1, updated=ago(minutes=30))), [])
        self.assertEqual(choose(run(1, updated=ago(minutes=30, seconds=1))), [1])

    def test_future_time_is_kept(self):
        self.assertEqual(choose(run(1, updated=ago(minutes=-5))), [])

    def test_age_uses_updated_at_not_creation(self):
        self.assertEqual(choose(run(1, created_at=ago(minutes=9999), updated_at=ago(minutes=1))), [])

    def test_bad_timestamps_stop_before_any_delete(self):
        bad = ("2026-01-01T11:00:00", "2026-01-01 11:00:00Z", "not a date", "", None, 5, "2026-13-45T11:00:00Z", "2026-1-1T1:0:0Z")
        for value in bad:
            with self.subTest(value=value):
                fake = FakeGh([run(1), run(2, updated_at=value)])
                with self.assertRaises(SystemExit) as caught:
                    execute(fake)
                self.assertTrue(str(caught.exception).startswith("::error::run 2 "))
                self.assertEqual(fake.deleted(), [])

    def test_missing_timestamp_stops(self):
        broken = run(2)
        del broken["updated_at"]
        fake = FakeGh([run(1), broken])
        with self.assertRaises(SystemExit):
            execute(fake)
        self.assertEqual(fake.deleted(), [])


class CommitTests(unittest.TestCase):
    def test_current_commit_is_kept_for_any_event(self):
        self.assertEqual(choose(run(1, sha="sha-current"), run(2, sha="sha-current", event="pull_request")), [])

    def test_rerun_of_old_run_keeps_newer_commits(self):
        current = cleanup_runs.Current(run_id=100, workflow_id=7, run_number=3, head_sha="sha-a")
        runs = [
            run(1, number=2, sha="sha-a"),
            run(2, number=4, sha="sha-b"),
            run(3, number=1, sha="sha-b"),
            run(4, number=1, sha="sha-c"),
        ]
        self.assertEqual(cleanup_runs.select(runs, current, BRANCH, REPO, NOW, MAX_AGE), [4])

    def test_older_commits_are_deleted(self):
        self.assertEqual(choose(run(1, sha="sha-1"), run(2, number=11, sha="sha-new")), [1])


class ScopeTests(unittest.TestCase):
    def test_current_run_is_kept(self):
        self.assertEqual(choose(run(100, sha="sha-x")), [])

    def test_other_scopes_are_kept(self):
        for name, item in {
            "branch": run(1, head_branch="other"),
            "workflow": run(1, workflow_id=8),
            "fork": run(1, head_repository={"full_name": "someone/app"}),
            "null repository": run(1, head_repository=None),
            "no repository": run(1, head_repository={}),
            "queued": run(1, status="queued"),
            "in progress": run(1, status="in_progress"),
        }.items():
            with self.subTest(name):
                self.assertEqual(choose(item), [])

    def test_oldest_first_from_unsorted_input(self):
        self.assertEqual(choose(run(1, updated=ago(minutes=40)), run(2, updated=ago(minutes=90)), run(3, updated=ago(minutes=50))), [2, 3, 1])

    def test_limit_is_fifty_oldest(self):
        runs = [run(i, sha=f"sha-{i}", updated=ago(minutes=100 + i)) for i in range(1, 61)]
        chosen = choose(*runs)
        self.assertEqual(len(chosen), 50)
        self.assertEqual(chosen[0], 60)
        self.assertEqual(chosen[-1], 11)

    def test_malformed_runs_stop(self):
        for item in ("text", run(1, id=True), run(1, run_number="5"), run(1, head_sha=None)):
            with self.subTest(item=item):
                with self.assertRaises(SystemExit):
                    choose(item)


class InputTests(unittest.TestCase):
    def test_bad_minutes_fail_without_calling_gh(self):
        for value in ("0", "-1", "1.5", "abc", "", "43201", " 5", "٣"):
            with self.subTest(value=value):
                fake = FakeGh([])
                with self.assertRaises(SystemExit) as caught:
                    execute(fake, ARGS[:-1] + [value])
                self.assertEqual(caught.exception.code, str(caught.exception))
                self.assertEqual(fake.calls, [])

    def test_limits_pass(self):
        for value in ("1", "43200"):
            with self.subTest(value=value):
                self.assertEqual(execute(FakeGh([]), ARGS[:-1] + [value]), 0)

    def test_bad_repository_or_run_id_fail(self):
        for index, value in ((1, "owner"), (1, "a/b/c"), (3, "1;2"), (3, ""), (5, "")):
            with self.subTest(value=value):
                args = list(ARGS)
                args[index] = value
                fake = FakeGh([])
                with self.assertRaises(SystemExit):
                    execute(fake, args)
                self.assertEqual(fake.calls, [])


class MainTests(unittest.TestCase):
    def test_deletes_old_runs_with_exact_commands(self):
        fake = FakeGh([run(1, sha="sha-1", updated=ago(minutes=90)), run(2, sha="sha-2", updated=ago(minutes=10))])
        self.assertEqual(execute(fake), 0)
        self.assertEqual(fake.deleted(), [1])
        self.assertEqual(fake.calls[0], ["gh", "api", "--method", "GET", f"repos/{REPO}/actions/runs/100"])
        self.assertEqual(
            fake.calls[1],
            [
                "gh", "api", "--method", "GET", "--paginate", "--slurp", f"repos/{REPO}/actions/workflows/7/runs",
                "-f", f"branch={BRANCH}", "-f", "status=completed", "-F", "per_page=100",
            ],
        )
        self.assertEqual(fake.calls[2], ["gh", "api", "--method", "DELETE", f"repos/{REPO}/actions/runs/1"])

    def test_several_pages(self):
        runs = [run(i, sha=f"sha-{i}", updated=ago(minutes=60 + i)) for i in range(1, 8)]
        fake = FakeGh(runs, pages=3)
        self.assertEqual(execute(fake), 0)
        self.assertEqual(sorted(fake.deleted()), list(range(1, 8)))

    def test_nothing_qualifies_means_no_delete_call(self):
        fake = FakeGh([run(1, updated=ago(minutes=5)), run(2, sha="sha-current")])
        self.assertEqual(execute(fake), 0)
        self.assertEqual(fake.deleted(), [])

    def test_gh_errors_exit_1(self):
        for stage in ("list", "delete"):
            with self.subTest(stage):
                fake = FakeGh([run(1)], fail=stage)
                with self.assertRaises(SystemExit) as caught:
                    execute(fake)
                self.assertEqual(caught.exception.code, str(caught.exception))
                self.assertIn("boom", str(caught.exception))

    def test_unexpected_delete_response_exits_1(self):
        with self.assertRaises(SystemExit):
            execute(FakeGh([run(1)], delete_output='{"message": "x"}'))

    def test_missing_gh_exits_1(self):
        with mock.patch("cleanup_runs.subprocess.run", side_effect=FileNotFoundError("gh")):
            with self.assertRaises(SystemExit):
                cleanup_runs.main(ARGS, now=NOW)

    def test_bad_current_run_exits_1(self):
        for current in ({"workflow_id": "7", "run_number": 10, "head_sha": "x"}, {"workflow_id": 7, "run_number": 10}):
            with self.subTest(current=current):
                with self.assertRaises(SystemExit):
                    execute(FakeGh([], current=current))

    def test_bad_list_shape_exits_1(self):
        fake = FakeGh([])
        original = fake.__call__
        with mock.patch("cleanup_runs.subprocess.run") as patched:
            patched.side_effect = lambda command, **kw: (
                subprocess.CompletedProcess(command, 0, "{}", "") if "--paginate" in command else original(command, **kw)
            )
            with self.assertRaises(SystemExit):
                cleanup_runs.main(ARGS, now=NOW)


if __name__ == "__main__":
    unittest.main()
