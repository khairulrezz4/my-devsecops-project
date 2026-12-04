import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import codeql_gate
from validate_pipeline_references import USES_PATTERN, check_target


def sarif(severity=None, level=None, suppressed=False, extension=False):
    rule = {"id": "r1", "properties": {}}
    if severity:
        rule["properties"]["security-severity"] = severity
    if level:
        rule["defaultConfiguration"] = {"level": level}
    result = {"ruleId": "r1"}
    if suppressed:
        result["suppressions"] = [{"kind": "inSource"}]
    tool = {"driver": {"name": "CodeQL", "rules": [] if extension else [rule]}}
    if extension:
        tool["extensions"] = [{"rules": [rule]}]
    return {"runs": [{"tool": tool, "results": [result]}]}


class GateTests(unittest.TestCase):
    def run_gate(self, document):
        with tempfile.TemporaryDirectory() as directory:
            if document is not None:
                Path(directory, "a.sarif").write_text(json.dumps(document), encoding="utf-8")
            return codeql_gate.main([directory])

    def test_high_severity_fails(self):
        self.assertEqual(self.run_gate(sarif(severity="8.1")), 1)

    def test_rule_from_extension_fails(self):
        self.assertEqual(self.run_gate(sarif(severity="9.8", extension=True)), 1)

    def test_default_error_level_fails(self):
        self.assertEqual(self.run_gate(sarif(level="error")), 1)

    def test_low_severity_passes(self):
        self.assertEqual(self.run_gate(sarif(severity="3.0", level="error")), 0)

    def test_suppressed_passes(self):
        self.assertEqual(self.run_gate(sarif(severity="9.0", suppressed=True)), 0)

    def test_missing_sarif_fails_closed(self):
        self.assertEqual(self.run_gate(None), 1)


class ReferenceTests(unittest.TestCase):
    def test_all_uses_forms_match(self):
        for line in ("  uses: a/b@v4", "  - uses: a/b@v4", '  - uses: "a/b@v4"'):
            self.assertEqual(USES_PATTERN.match(line).group(1), "a/b@v4")

    def test_floating_reference_rejected(self):
        self.assertIsNotNone(check_target("a/b@v4"))
        self.assertIsNotNone(check_target("docker://alpine:3"))

    def test_pinned_reference_accepted(self):
        self.assertIsNone(check_target("a/b@" + "a" * 40))
        self.assertIsNone(check_target("docker://alpine@sha256:" + "b" * 64))


if __name__ == "__main__":
    unittest.main()
