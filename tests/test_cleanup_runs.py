"""Tests for the run cleanup script. The GitHub CLI is replaced by a fake; nothing reaches GitHub."""

import contextlib
import io
import json
import re
import subprocess
import sys
import unittest
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import cleanup_runs

REPO = "owner/app"
FILE = "pipeline_dso.yaml"
BRANCH = "feat/x"
NOW = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
MAX_AGE = timedelta(minutes=30)
ARGS = ["--repository", REPO, "--workflow-file", FILE, "--older-than-minutes", "30", "--dry-run", "false"]


def sha(number):
    return f"{number:040x}"


OLD, TIP, MAIN_TIP = sha(1), sha(2000), sha(3000)


def with_arg(flag, value):
    args = list(ARGS)
    args[args.index(flag) + 1] = value
    return args


def without_arg(flag):
    args = list(ARGS)
    index = args.index(flag)
    return args[:index] + args[index + 2 :]


def ago(minutes=0, seconds=0):
    return (NOW - timedelta(minutes=minutes, seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(run_id, branch=BRANCH, commit=OLD, updated=None, **fields):
    item = {
        "id": run_id,
        "head_sha": commit,
        "head_branch": branch,
        "head_repository": {"full_name": REPO},
        "workflow_id": 7,
        "status": "completed",
        "event": "push",
        "created_at": ago(minutes=600),
        "updated_at": updated or ago(minutes=60),
    }
    item.update(fields)
    return item


def branch(name, commit=TIP, protected=False):
    return {"name": name, "commit": {"sha": commit}, "protected": protected}


def choose(*runs, kept=("main", "prot", "tagged"), tips=(TIP, MAIN_TIP), all_branches=False):
    chosen = cleanup_runs.select(list(runs), 7, REPO, set(kept), set(tips), NOW, MAX_AGE, all_branches)
    return [candidate.run_id for candidate in chosen]


class FakeGh:
    """Stands in for subprocess.run: answers every gh call the script makes by endpoint and records them."""

    def __init__(
        self, runs, pages=1, fail=None, delete_output="", branches=None, branches2=None, tags=None, tags2=None,
        total_count=None, path=f".github/workflows/{FILE}", raw=None, fresh=None, single_protected=(), single_name=None,
        default_branch="main",
    ):
        self.runs = runs
        self.pages = pages
        self.fail = fail
        self.delete_output = delete_output
        self.branches = [branch("main", MAIN_TIP), branch(BRANCH)] if branches is None else branches
        self.branches2 = self.branches if branches2 is None else branches2
        self.tags = [] if tags is None else tags
        self.tags2 = self.tags if tags2 is None else tags2
        self.listed = {"branches": 0, "tags": 0}
        self.total_count = len(runs) if total_count is None else total_count
        self.path = path
        self.raw = raw or {}
        self.fresh = fresh or {}
        self.single_protected = set(single_protected)
        self.single_name = single_name
        self.default_branch = default_branch
        self.calls = []
        self.kinds = []

    def kind(self, command):
        path = next(part for part in command if part.startswith("repos/"))
        if "DELETE" in command:
            return "delete"
        if path == f"repos/{REPO}":
            return "repo"
        if path.endswith(f"/actions/workflows/{FILE}") or path.endswith("/actions/workflows/missing.yaml"):
            return "workflow"
        if path.endswith("/actions/workflows/7/runs"):
            return "runs"
        if path.endswith("/branches"):
            return "branches"
        if path.endswith("/tags"):
            return "tags"
        if "/branches/" in path:
            return "branch"
        if "/actions/runs/" in path:
            return "run"
        raise AssertionError(f"unexpected gh call: {command}")

    def __call__(self, command, **kwargs):
        assert command[0] == "gh" and kwargs.get("shell") is None, command
        self.calls.append(command)
        kind = self.kind(command)
        self.kinds.append(kind)
        if self.fail == kind:
            return subprocess.CompletedProcess(command, 1, "", "boom")
        if kind in self.raw:
            return subprocess.CompletedProcess(command, 0, self.raw[kind], "")
        path = next(part for part in command if part.startswith("repos/"))
        if kind == "repo":
            body = {"default_branch": self.default_branch}
        elif kind == "workflow":
            body = {"id": 7, "path": self.path}
        elif kind == "runs":
            size = max(1, -(-len(self.runs) // self.pages))
            chunks = [self.runs[i : i + size] for i in range(0, len(self.runs), size)] or [[]]
            body = [{"total_count": self.total_count, "workflow_runs": chunk} for chunk in chunks]
        elif kind in ("branches", "tags"):
            self.listed[kind] += 1
            first = self.listed[kind] == 1
            items = {"branches": (self.branches, self.branches2), "tags": (self.tags, self.tags2)}[kind][0 if first else 1]
            body = [[{"name": item} if isinstance(item, str) else item for item in items]]
        elif kind == "branch":
            name = urllib.parse.unquote(path.split("/branches/", 1)[1])
            listed = {item["name"]: item for item in self.branches2}
            body = dict(listed.get(name) or branch(name))
            body["protected"] = body["protected"] or name in self.single_protected
            body["name"] = self.single_name or name
        elif kind == "run":
            run_id = int(path.rsplit("/", 1)[1])
            body = {**next(item for item in self.runs if item["id"] == run_id), **self.fresh.get(run_id, {})}
        else:
            return subprocess.CompletedProcess(command, 0, self.delete_output, "")
        return subprocess.CompletedProcess(command, 0, json.dumps(body), "")

    def deleted(self):
        return [int(c[-1].rsplit("/", 1)[1]) for c in self.calls if "DELETE" in c]


def execute(fake, args=None):
    out = io.StringIO()
    with mock.patch("cleanup_runs.subprocess.run", fake), mock.patch("cleanup_runs.time.sleep") as sleep:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cleanup_runs.main(args or ARGS, now=NOW)
    fake.sleeps = sleep.call_count
    fake.output = out.getvalue()
    return code


def refuses(test, fake, args=None):
    """Assert the script stops with an error and sends no DELETE."""
    with test.assertRaises(SystemExit) as caught:
        execute(fake, args)
    test.assertEqual(fake.deleted(), [])
    return caught.exception


class AgeTests(unittest.TestCase):
    def test_boundaries(self):
        self.assertEqual(choose(run(1, updated=ago(minutes=29, seconds=59))), [])
        self.assertEqual(choose(run(1, updated=ago(minutes=30))), [])
        self.assertEqual(choose(run(1, updated=ago(minutes=30, seconds=1))), [1])

    def test_future_time_is_kept(self):
        self.assertEqual(choose(run(1, updated=ago(minutes=-5))), [])

    def test_age_uses_updated_at_not_creation(self):
        self.assertEqual(choose(run(1, created_at=ago(minutes=9999), updated_at=ago(minutes=1))), [])

    def test_bad_timestamps_stop_before_any_delete_even_on_a_kept_run(self):
        bad = ("2026-01-01T11:00:00", "2026-01-01 11:00:00Z", "not a date", "", None, 5, "2026-13-45T11:00:00Z", "2026-1-1T1:0:0Z")
        for value in bad:
            for name in (BRANCH, "main"):
                with self.subTest(value=value, branch=name):
                    error = refuses(self, FakeGh([run(1), run(2, branch=name, updated_at=value)]))
                    self.assertTrue(str(error).startswith("::error::run 2 "))

    def test_missing_timestamp_stops(self):
        broken = run(2)
        del broken["updated_at"]
        refuses(self, FakeGh([run(1), broken]))


class SelectionTests(unittest.TestCase):
    def test_old_commit_is_deleted_on_an_existing_branch_even_when_no_later_run_passed(self):
        fake = FakeGh([run(1, commit=OLD), run(2, commit=sha(2))])
        self.assertEqual(execute(fake), 0)
        self.assertEqual(sorted(fake.deleted()), [1, 2])

    def test_latest_commit_is_kept_for_push_and_pull_request_runs(self):
        self.assertEqual(choose(run(1, commit=TIP), run(2, commit=TIP, event="pull_request")), [])

    def test_another_branchs_latest_commit_is_kept_also_for_a_deleted_branch(self):
        self.assertEqual(choose(run(1, branch="gone", commit=MAIN_TIP), run(2, commit=MAIN_TIP)), [])

    def test_all_old_runs_of_a_deleted_branch_are_deleted(self):
        self.assertEqual(choose(run(1, branch="gone", commit=sha(5)), run(2, branch="gone", commit=sha(6))), [1, 2])

    def test_kept_names_and_scopes(self):
        for name, item in {
            "default branch": run(1, branch="main"),
            "protected branch": run(1, branch="prot"),
            "existing tag": run(1, branch="tagged"),
            "deleted branch named like a tag": run(1, branch="tagged", commit=sha(9)),
            "v1": run(1, branch="v1"),
            "vnext": run(1, branch="vnext"),
            "release/1": run(1, branch="release/1"),
            "release/": run(1, branch="release/"),
            "master": run(1, branch="master"),
            "develop": run(1, branch="develop"),
            "fork": run(1, head_repository={"full_name": "someone/app"}),
            "null repository": run(1, head_repository=None),
            "null branch": run(1, head_branch=None),
            "release event": run(1, event="release"),
            "merge_group event": run(1, event="merge_group"),
            "schedule event": run(1, event="schedule"),
            "queued": run(1, status="queued"),
            "in progress": run(1, status="in_progress"),
        }.items():
            with self.subTest(name):
                self.assertEqual(choose(item), [])

    def test_all_branches_deletes_old_runs_of_every_scope(self):
        for name, item in {
            "default branch": run(1, branch="main", commit=sha(11)),
            "protected branch": run(1, branch="prot", commit=sha(11)),
            "existing tag": run(1, branch="tagged", commit=sha(11)),
            "v1": run(1, branch="v1", commit=sha(11)),
            "release/1": run(1, branch="release/1", commit=sha(11)),
            "master": run(1, branch="master", commit=sha(11)),
            "develop": run(1, branch="develop", commit=sha(11)),
            "Main": run(1, branch="Main", commit=sha(11)),
            "fork": run(1, commit=sha(11), head_repository={"full_name": "someone/app"}),
            "null repository": run(1, commit=sha(11), head_repository=None),
            "null branch": run(1, commit=sha(11), head_branch=None),
            "release event": run(1, commit=sha(11), event="release"),
            "merge_group event": run(1, commit=sha(11), event="merge_group"),
            "schedule event": run(1, commit=sha(11), event="schedule"),
        }.items():
            with self.subTest(name):
                self.assertEqual(choose(item, all_branches=True), [1])

    def test_all_branches_still_keeps_tips_incomplete_and_young_runs(self):
        for name, item in {
            "tip": run(1, commit=TIP),
            "main tip": run(1, branch="main", commit=MAIN_TIP),
            "queued": run(1, status="queued"),
            "in progress": run(1, status="in_progress"),
            "exactly 30 minutes": run(1, updated=ago(minutes=30)),
        }.items():
            with self.subTest(name):
                self.assertEqual(choose(item, all_branches=True), [])

    def test_reserved_names_ignore_letter_case(self):
        for name in ("release", "Main", "V1", "Release/1", "DEVELOP"):
            with self.subTest(name):
                self.assertEqual(choose(run(1, branch=name)), [])

    def test_similar_names_are_not_reserved(self):
        for name in ("feature/v1", "mainline", "releases/1", "developer", "xmaster", "releases", "feature/main"):
            with self.subTest(name):
                self.assertEqual(choose(run(1, branch=name)), [1])

    def test_events_that_are_deleted(self):
        for event in ("push", "pull_request", "workflow_dispatch"):
            with self.subTest(event):
                self.assertEqual(choose(run(1, event=event)), [1])

    def test_oldest_first_from_unsorted_input(self):
        self.assertEqual(choose(run(1, updated=ago(minutes=40)), run(2, updated=ago(minutes=90)), run(3, updated=ago(minutes=50))), [2, 3, 1])

    def test_malformed_runs_stop(self):
        for name, item in {
            "wrong workflow": run(1, workflow_id=8),
            "status": run(1, status=None),
            "event": run(1, event=None),
            "short sha": run(1, commit="abc"),
            "upper sha": run(1, commit=OLD.upper().replace("0", "A")),
            "empty branch": run(1, head_branch=""),
            "number branch": run(1, head_branch=5),
            "repository text": run(1, head_repository="x"),
            "repository without name": run(1, head_repository={}),
        }.items():
            with self.subTest(name):
                with self.assertRaises(SystemExit):
                    choose(item)


class InputTests(unittest.TestCase):
    def test_bad_minutes_fail_without_calling_gh(self):
        for value in ("0", "-1", "1.5", "abc", "", "43201", " 5", "٣"):
            with self.subTest(value=value):
                fake = FakeGh([])
                with self.assertRaises(SystemExit) as caught:
                    execute(fake, with_arg("--older-than-minutes", value))
                self.assertEqual(caught.exception.code, str(caught.exception))
                self.assertEqual(fake.calls, [])

    def test_limits_pass(self):
        for value in ("1", "43200"):
            with self.subTest(value=value):
                self.assertEqual(execute(FakeGh([]), with_arg("--older-than-minutes", value)), 0)

    def test_bad_repository_fails_without_calling_gh(self):
        for value in ("owner", "a/b/c", "", "a b/c"):
            with self.subTest(value=value):
                fake = FakeGh([])
                with self.assertRaises(SystemExit):
                    execute(fake, with_arg("--repository", value))
                self.assertEqual(fake.calls, [])

    def test_bad_workflow_file_fails_without_calling_gh(self):
        for value in ("../x.yml", "a/b.yml", "x.txt", "123", "", ".hidden.yml", "x.yml ", "x.yaml\n"):
            with self.subTest(value=value):
                fake = FakeGh([])
                with self.assertRaises(SystemExit):
                    execute(fake, with_arg("--workflow-file", value))
                self.assertEqual(fake.calls, [])

    def test_bad_dry_run_fails_without_calling_gh(self):
        for value in ("", "False", "FALSE", "True", "no", "0", "null", "false ", " false", "yes"):
            with self.subTest(value=value):
                fake = FakeGh([run(1)])
                with self.assertRaises(SystemExit):
                    execute(fake, with_arg("--dry-run", value))
                self.assertEqual(fake.calls, [])

    def test_bad_all_branches_fails_without_calling_gh(self):
        for value in ("", "True", "TRUE", "yes", "1", "on", "true ", " false"):
            with self.subTest(value=value):
                fake = FakeGh([run(1)])
                with self.assertRaises(SystemExit):
                    execute(fake, ARGS + ["--all-branches", value])
                self.assertEqual(fake.calls, [])

    def test_missing_dry_run_fails_without_calling_gh(self):
        fake = FakeGh([run(1)])
        with self.assertRaises(SystemExit):
            execute(fake, without_arg("--dry-run"))
        self.assertEqual(fake.calls, [])


class MainTests(unittest.TestCase):
    def test_deletes_old_runs_with_exact_commands(self):
        fake = FakeGh([run(1, updated=ago(minutes=90)), run(2, commit=sha(2), updated=ago(minutes=10))])
        self.assertEqual(execute(fake), 0)
        self.assertEqual(fake.deleted(), [1])
        self.assertEqual(fake.calls[0], ["gh", "api", "--method", "GET", f"repos/{REPO}"])
        self.assertEqual(fake.calls[1], ["gh", "api", "--method", "GET", f"repos/{REPO}/actions/workflows/{FILE}"])
        self.assertEqual(
            fake.calls[2],
            ["gh", "api", "--method", "GET", "--paginate", "--slurp", f"repos/{REPO}/actions/workflows/7/runs", "-F", "per_page=100"],
        )
        self.assertEqual(fake.calls[-2], ["gh", "api", "--method", "GET", f"repos/{REPO}/actions/runs/1"])
        self.assertEqual(fake.calls[-1], ["gh", "api", "--method", "DELETE", f"repos/{REPO}/actions/runs/1"])
        self.assertEqual(fake.sleeps, 1)

    def test_several_pages_and_duplicates(self):
        runs = [run(i, commit=sha(i), updated=ago(minutes=60 + i)) for i in range(1, 8)]
        fake = FakeGh(runs + [runs[0]], pages=3, total_count=7)
        self.assertEqual(execute(fake), 0)
        self.assertEqual(sorted(fake.deleted()), list(range(1, 8)))

    def test_nothing_qualifies_means_no_delete_call(self):
        fake = FakeGh([run(1, updated=ago(minutes=5)), run(2, commit=TIP)])
        self.assertEqual(execute(fake), 0)
        self.assertEqual(fake.deleted(), [])

    def test_branch_name_is_url_encoded(self):
        name = "feat/a#b"
        fake = FakeGh([run(1, branch=name)], branches=[branch("main", MAIN_TIP), branch(name)])
        self.assertEqual(execute(fake), 0)
        self.assertIn(["gh", "api", "--method", "GET", f"repos/{REPO}/branches/feat%2Fa%23b"], fake.calls)

    def test_protection_seen_only_in_the_single_branch_response_keeps_the_runs(self):
        fake = FakeGh([run(1)], single_protected=[BRANCH])
        self.assertEqual(execute(fake), 0)
        self.assertEqual(fake.deleted(), [])

    def test_single_branch_response_with_another_name_stops(self):
        refuses(self, FakeGh([run(1)], single_name="other"))

    def test_second_pass_adds_branches_tags_and_latest_commits(self):
        later, newer = sha(4000), sha(5000)
        fake = FakeGh(
            [run(1, commit=TIP), run(2, commit=later), run(3, commit=sha(7)), run(4, branch="tagged", commit=sha(8)), run(5, branch="born", commit=newer)],
            branches=[branch("main", MAIN_TIP), branch(BRANCH, TIP)],
            branches2=[branch("main", MAIN_TIP), branch(BRANCH, later), branch("born", newer)],
            tags=[],
            tags2=["tagged"],
        )
        self.assertEqual(execute(fake), 0)
        self.assertEqual(fake.deleted(), [3])

    def test_lists_come_before_every_delete_and_runs_before_branches_and_tags(self):
        fake = FakeGh([run(1)])
        execute(fake)
        kinds = fake.kinds
        self.assertLess(kinds.index("runs"), kinds.index("branches"))
        self.assertLess(kinds.index("runs"), kinds.index("tags"))
        self.assertEqual(kinds.count("branches"), 2)
        self.assertEqual(kinds.count("tags"), 2)
        self.assertLess(max(i for i, k in enumerate(kinds) if k in ("repo", "workflow", "runs", "branches", "tags", "branch")), kinds.index("delete"))

    def test_an_error_at_any_listing_endpoint_sends_no_delete(self):
        for stage in ("repo", "workflow", "runs", "branches", "tags", "branch"):
            with self.subTest(stage):
                error = refuses(self, FakeGh([run(1)], fail=stage))
                self.assertEqual(error.code, str(error))
                self.assertIn("boom", str(error))

    def test_a_malformed_listing_sends_no_delete(self):
        bad_branch = {"name": "x", "commit": {"sha": TIP}, "protected": False}
        cases = {
            "runs page not an object": {"runs": "[[]]"},
            "runs empty": {"runs": "[]"},
            "runs not a list": {"runs": "{}"},
            "runs without list": {"runs": '[{"total_count": 1}]'},
            "runs without total": {"runs": '[{"workflow_runs": []}]'},
            "branches page not a list": {"branches": "[{}]"},
            "branches empty": {"branches": "[]"},
            "branch without commit": {"branches": json.dumps([[{"name": "main", "protected": False}]])},
            "branch with bad sha": {"branches": json.dumps([[{**bad_branch, "name": "main", "commit": {"sha": "abc"}}]])},
            "branch with text protection": {"branches": json.dumps([[{**bad_branch, "name": "main", "protected": "no"}]])},
            "branch without name": {"branches": json.dumps([[{"commit": {"sha": TIP}, "protected": False}]])},
            "tags page not a list": {"tags": "[{}]"},
            "tag without name": {"tags": json.dumps([[{"x": 1}]])},
            "tag with number name": {"tags": json.dumps([[{"name": 5}]])},
            "repository without default": {"repo": "{}"},
            "repository not an object": {"repo": "[]"},
            "workflow not an object": {"workflow": "[]"},
            "workflow id text": {"workflow": json.dumps({"id": "7", "path": f".github/workflows/{FILE}"})},
            "invalid json": {"runs": "not json"},
        }
        for name, raw in cases.items():
            with self.subTest(name):
                refuses(self, FakeGh([run(1)], raw=raw))

    def test_malformed_runs_send_no_delete(self):
        for name, item in {"text": "text", "id true": run(1, id=True), "wrong workflow": run(2, workflow_id=8), "bad sha": run(2, commit="x")}.items():
            with self.subTest(name):
                refuses(self, FakeGh([run(1), item]))

    def test_too_few_runs_for_total_count_sends_no_delete(self):
        error = refuses(self, FakeGh([run(1), run(2)], total_count=5))
        self.assertIn("incomplete", str(error))

    def test_empty_branch_list_or_missing_default_branch_sends_no_delete(self):
        refuses(self, FakeGh([run(1)], branches=[]))
        refuses(self, FakeGh([run(1)], branches=[branch(BRANCH)]))
        refuses(self, FakeGh([run(1)], default_branch="trunk"))

    def test_wrong_workflow_path_sends_no_delete(self):
        refuses(self, FakeGh([run(1)], path=".github/workflows/other.yaml"))

    def test_dry_run_lists_what_a_real_run_deletes_and_sends_no_delete(self):
        runs = [run(1, updated=ago(minutes=90)), run(2, commit=sha(2)), run(3, branch="gone", commit=sha(3), updated=ago(minutes=70)), run(4, commit=TIP)]
        live = FakeGh(runs)
        self.assertEqual(execute(live), 0)
        dry = FakeGh(runs)
        self.assertEqual(execute(dry, with_arg("--dry-run", "true")), 0)
        self.assertEqual(dry.deleted(), [])
        self.assertNotIn("run", dry.kinds)
        listed = [int(m) for m in re.findall(r"Would delete run (\d+) \(branch ", dry.output)]
        self.assertEqual(listed, live.deleted())
        self.assertEqual(sorted(listed), [1, 2, 3])
        self.assertIn("Would delete run 3 (branch 'gone', finished ", dry.output)
        self.assertEqual(dry.sleeps, 0)

    def test_all_branches_end_to_end(self):
        runs = [
            run(1, branch="main", commit=sha(11)),
            run(2, branch="prot", commit=sha(12)),
            run(3, branch="v1", commit=sha(13)),
            run(4, branch="develop", commit=sha(14)),
            run(5, commit=sha(15), head_branch=None),
            run(6, commit=sha(16), head_repository={"full_name": "someone/app"}),
            run(7, branch="main", commit=MAIN_TIP),
            run(8, commit=TIP),
            run(9, branch="main", commit=sha(19), status="queued"),
        ]

        def fake():
            return FakeGh(runs, branches=[branch("main", MAIN_TIP), branch("prot", sha(4000)), branch(BRANCH)], tags=["v1"], single_protected=["prot"])

        for name, args in {"omitted": ARGS, "false": ARGS + ["--all-branches", "false"]}.items():
            with self.subTest(name):
                off = fake()
                self.assertEqual(execute(off, args), 0)
                self.assertEqual(off.deleted(), [])
        on = fake()
        self.assertEqual(execute(on, ARGS + ["--all-branches", "true"]), 0)
        self.assertEqual(sorted(on.deleted()), [1, 2, 3, 4, 5, 6])
        dry = fake()
        self.assertEqual(execute(dry, with_arg("--dry-run", "true") + ["--all-branches", "true"]), 0)
        self.assertEqual(dry.deleted(), [])
        listed = [int(m) for m in re.findall(r"Would delete run (\d+) \(branch ", dry.output)]
        self.assertEqual(sorted(listed), sorted(on.deleted()))
        self.assertIn("(branch None, finished ", dry.output)

    def test_a_run_that_changed_before_deletion_is_skipped_and_the_next_is_deleted(self):
        for change in ({"updated_at": ago(minutes=1)}, {"status": "in_progress"}):
            with self.subTest(change):
                fake = FakeGh([run(1, updated=ago(minutes=90)), run(2, commit=sha(2), updated=ago(minutes=80))], fresh={1: change})
                self.assertEqual(execute(fake), 0)
                self.assertEqual(fake.deleted(), [2])
                self.assertIn("Skipped run 1: it changed", fake.output)

    def test_fresh_run_with_another_id_stops(self):
        refuses(self, FakeGh([run(1)], fresh={1: {"id": 99}}))

    def test_cap_is_the_200_oldest(self):
        runs = [run(i, commit=sha(i), updated=ago(minutes=100 + i)) for i in range(1, 251)]
        fake = FakeGh(runs)
        self.assertEqual(execute(fake), 0)
        self.assertEqual(fake.deleted(), list(range(250, 50, -1)))
        self.assertEqual(fake.sleeps, 200)

    def test_gh_delete_error_exits_1(self):
        with self.assertRaises(SystemExit) as caught:
            execute(FakeGh([run(1)], fail="delete"))
        self.assertEqual(caught.exception.code, str(caught.exception))
        self.assertIn("boom", str(caught.exception))

    def test_unexpected_delete_response_exits_1(self):
        with self.assertRaises(SystemExit):
            execute(FakeGh([run(1)], delete_output='{"message": "x"}'))

    def test_missing_gh_exits_1(self):
        with mock.patch("cleanup_runs.subprocess.run", side_effect=FileNotFoundError("gh")):
            with self.assertRaises(SystemExit):
                cleanup_runs.main(ARGS, now=NOW)


if __name__ == "__main__":
    unittest.main()
