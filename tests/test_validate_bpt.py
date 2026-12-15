"""File-validator regressions and optional comparison with the real PHP Validator."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from bpt import dumps
from validate_bpt import validate
from validator_cases import cases, normalize_python, ordered


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "validate_bpt.py"
FIXTURES = {case["name"]: case for case in cases()}


class FileValidatorTests(unittest.TestCase):
    def test_contract_fixtures(self):
        for name, case in FIXTURES.items():
            with self.subTest(case=name):
                self.assertEqual(normalize_python(validate(case["template"])), case["expected"])

    def run_bpt(self, name, *options):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.bpt"
            path.write_bytes(dumps(FIXTURES[name]["template"]))
            result = subprocess.run([sys.executable, str(SCRIPT), *options, str(path)],
                                    capture_output=True, text=True, encoding="utf-8", timeout=15)
        return result

    def test_malformed_state_file_reports_errors_instead_of_crashing(self):
        result = self.run_bpt("state_type_list", "--json")
        self.assertEqual(result.returncode, 1, result.stderr)
        findings = next(iter(json.loads(result.stdout).values()))
        self.assertEqual({item["code"] for item in findings}, {"BAD_INITIAL_STATE", "BAD_STATE_TARGET"})
        self.assertTrue(all(item["active"] for item in findings))
        self.assertNotIn("Traceback", result.stderr)

    def test_disabled_root_does_not_fail_cli(self):
        result = self.run_bpt("disabled_root_bad_types", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        findings = next(iter(json.loads(result.stdout).values()))
        self.assertEqual(len(findings), 2)
        self.assertTrue(all(item["level"] == "ERROR" and not item["active"] for item in findings))

    def test_declared_parameter_file_is_accepted(self):
        result = self.run_bpt("declared_parameter", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(next(iter(json.loads(result.stdout).values())), [])

    def test_mixed_activity_cli_still_fails_for_live_error(self):
        result = self.run_bpt("mixed_transition_activity", "--json")
        self.assertEqual(result.returncode, 1, result.stderr)
        findings = next(iter(json.loads(result.stdout).values()))
        self.assertEqual(sorted(item["active"] for item in findings), [False, True])

    @unittest.skipUnless(os.environ.get("BPAGENT_MODULE_VALIDATION_JSON"), "set PHP comparison result path to compare validators")
    def test_module_parity(self):
        report = json.loads(Path(os.environ["BPAGENT_MODULE_VALIDATION_JSON"]).read_text(encoding="utf-8-sig"))
        self.assertRegex(report["module_version"], r"^\d+\.\d+\.\d+$")
        self.assertEqual(set(report["results"]), set(FIXTURES))
        for name, case in FIXTURES.items():
            with self.subTest(case=name):
                expected = case["expected"]
                self.assertEqual(ordered(report["results"][name]), expected)
                self.assertEqual(normalize_python(validate(case["template"])), expected)


if __name__ == "__main__":
    unittest.main()
