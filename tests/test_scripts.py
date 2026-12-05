import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import codeql_gate
import dependency_gate
from validate_pipeline_references import USES_PATTERN, check_local, check_target

OSV_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "osv-results.json"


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


def osv(group):
    return {
        "results": [
            {
                "packages": [
                    {
                        "package": {"name": "p", "version": "1", "ecosystem": "PyPI"},
                        "vulnerabilities": [{"id": "V1"}],
                        "groups": [group],
                    }
                ]
            }
        ]
    }


class DependencyGateTests(unittest.TestCase):
    def run_gate(self, document, *args):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "results.json")
            if document is not None:
                path.write_text(json.dumps(document), encoding="utf-8")
            return dependency_gate.main([str(path), *args])

    def test_fixture_fails_at_high(self):
        self.assertEqual(dependency_gate.main([str(OSV_FIXTURE), "--threshold", "high"]), 1)

    def test_fixture_blocks_high_and_label_only(self):
        document = json.loads(OSV_FIXTURE.read_text(encoding="utf-8"))
        found = dependency_gate.blocking(dependency_gate.findings(document), 7.0)
        self.assertEqual(sorted(i["ids"][0] for i in found), ["TEST-HIGH-1", "TEST-LABEL-1"])

    def test_fixture_report_only_passes(self):
        self.assertEqual(dependency_gate.main([str(OSV_FIXTURE), "--report-only"]), 0)

    def test_below_threshold_passes(self):
        self.assertEqual(self.run_gate(osv({"ids": ["V1"], "max_severity": "6.9"})), 0)

    def test_threshold_boundary_fails(self):
        self.assertEqual(self.run_gate(osv({"ids": ["V1"], "max_severity": "7.0"})), 1)

    def test_moderate_threshold_fails_on_moderate(self):
        group = {"ids": ["V1"], "max_severity": "5.4"}
        self.assertEqual(self.run_gate(osv(group), "--threshold", "moderate"), 1)

    def test_unknown_severity_fails_closed(self):
        self.assertEqual(self.run_gate(osv({"ids": ["V1"], "max_severity": ""})), 1)

    def test_no_findings_passes(self):
        self.assertEqual(self.run_gate({"results": []}), 0)

    def test_missing_results_fails_closed(self):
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

    def test_existing_local_reference_accepted(self):
        self.assertIsNone(check_local("./scripts"))
        self.assertIsNone(check_local("$/scripts"))

    def test_local_reference_with_ref_rejected(self):
        self.assertIsNotNone(check_local("./scripts@main"))
        self.assertIsNotNone(check_local("$/scripts@v1"))

    def test_missing_local_reference_rejected(self):
        self.assertIsNotNone(check_local("./no/such/action"))
        self.assertIsNotNone(check_local("$/no/such/action"))


if __name__ == "__main__":
    unittest.main()
