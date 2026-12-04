import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_docs

NEW = "## 02-01-2026 10:00 MYT - New\n\n- a\n"
OLD = "## 01-01-2026 10:00 MYT - Old\n\n- b\n"


class ChangelogTests(unittest.TestCase):
    def test_valid_passes(self):
        self.assertEqual(check_docs.check_changelog(NEW + OLD), [])

    def test_bad_input_fails(self):
        for text in (
            "",
            OLD + NEW,
            "## 02-01-2026 - No time\n- a\n",
            "## 02-13-2026 10:00 MYT - Bad month\n- a\n",
            "## 2026-01-02 10:00 MYT - Old format\n- a\n",
            "## 02-01-2026 10:00 MYT - No bullets\n",
            NEW + "- x\n" * 5,
        ):
            with self.subTest(text=text):
                self.assertTrue(check_docs.check_changelog(text))


class GuideTests(unittest.TestCase):
    def check(self, rows):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "scripts").mkdir()
            (root / "scripts" / "a.py").touch()
            table = "".join(f"| `{row}` | x |\n" for row in rows)
            return check_docs.check_guide(f"## 1. File map\n\n{table}\n## 2. Next\n", root)

    def test_complete_map_passes(self):
        self.assertEqual(self.check(["scripts/a.py"]), [])

    def test_stale_map_fails(self):
        self.assertTrue(self.check([]))
        self.assertTrue(self.check(["scripts/a.py", "scripts/gone.py"]))

    def test_unmapped_action_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            action = root / ".github" / "actions" / "a"
            action.mkdir(parents=True)
            (action / "action.yml").touch()
            (root / "x").touch()
            guide = """## 1. File map

| `x` | x |
"""
            self.assertEqual(
                check_docs.check_guide(guide, root),
                ["guide file map does not list: .github/actions/a/action.yml"],
            )

    def test_unmapped_file_fails(self):
        self.assertTrue(self.check(["scripts"]))


class RepositoryTests(unittest.TestCase):
    def test_repository_documents_pass(self):
        self.assertEqual(check_docs.main(ROOT), 0)

    def test_missing_documents_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(check_docs.main(Path(directory)), 1)


if __name__ == "__main__":
    unittest.main()
