import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import testing_accelerator as accelerator


ROOT = Path(__file__).resolve().parents[1]


class AcceleratorTests(unittest.TestCase):
    def setUp(self):
        self.requirements = [{
            "id": "R1", "description": "Returns the supplied value", "application": "echo",
            "examples": [{"id": "C1", "suite": "regression", "input": False, "expected": False}],
        }]
        self.config = {"applications": {"echo": [sys.executable, "-c",
                                                   "import sys; print(sys.stdin.read())"]}}

    def test_generation_preserves_traceability_and_reviewed_proposals(self):
        proposals = [{"id": "C2", "requirement_id": "R1", "suite": "functional",
                      "input": 1, "expected": 1}]
        pack = accelerator.make_cases(self.requirements, proposals)
        self.assertEqual([case["requirement_id"] for case in pack["cases"]], ["R1", "R1"])
        self.assertEqual([case["application"] for case in pack["cases"]], ["echo", "echo"])
        self.assertIn("human must review", accelerator.prompt_for(self.requirements))

    def test_rejects_duplicate_and_unknown_proposals(self):
        for proposal in [
            {"id": "C1", "requirement_id": "R1", "suite": "functional", "input": 1, "expected": 1},
            {"id": "C2", "requirement_id": "unknown", "suite": "functional", "input": 1, "expected": 1},
            {"id": "C2", "requirement_id": "R1", "suite": "functional", "input": 1},
        ]:
            with self.subTest(proposal=proposal), self.assertRaises(ValueError):
                accelerator.make_cases(self.requirements, [proposal])

    def test_reports_failure_and_uncovered_requirement(self):
        requirements = copy.deepcopy(self.requirements)
        requirements[0]["examples"][0]["expected"] = 0
        requirements.append({"id": "R2", "description": "Needs a case", "application": "echo"})
        report = accelerator.execute(accelerator.make_cases(requirements), self.config, ROOT)
        self.assertEqual(report["summary"]["failed"], 1)
        self.assertEqual(report["summary"]["requirements_with_cases"], 1)
        self.assertEqual(report["coverage"][1]["status"], "uncovered")
        self.assertTrue(report["results"][0]["remediation"])
        self.assertEqual(report["results"][0]["actual"], False)
        self.assertEqual(len(report["execution"]["case_pack_sha256"]), 64)

    def test_adapter_errors_and_timeout_are_reported(self):
        pack = accelerator.make_cases(self.requirements)
        for command in [
            [sys.executable, "-c", "print('not json')"],
            [sys.executable, "-c", "raise SystemExit(3)"],
            [sys.executable, "-c", "import time; time.sleep(2)"],
            ["missing-adapter-executable"],
        ]:
            with self.subTest(command=command):
                report = accelerator.execute(pack, {"applications": {"echo": command}}, ROOT, timeout=0.1)
                self.assertEqual(report["results"][0]["status"], "error")
                self.assertTrue(report["results"][0]["remediation"])
        report = accelerator.execute(pack, {"applications": {}}, ROOT)
        self.assertEqual(report["results"][0]["status"], "error")

    def test_rejects_tampered_pack_and_invalid_configuration(self):
        pack = accelerator.make_cases(self.requirements)
        pack["cases"][0]["application"] = "other"
        with self.assertRaises(ValueError):
            accelerator.execute(pack, self.config, ROOT)
        pack = accelerator.make_cases(self.requirements)
        for config, timeout in [({"applications": {"echo": "echo"}}, 1), (self.config, float("nan"))]:
            with self.subTest(config=config, timeout=timeout), self.assertRaises(ValueError):
                accelerator.execute(pack, config, ROOT, timeout=timeout)

    def test_cli_mixed_technology_and_regression_failure_exit(self):
        script = str(ROOT / "testing_accelerator.py")
        demo = ROOT / "demo"
        with tempfile.TemporaryDirectory() as temp:
            cases = Path(temp) / "cases.json"
            report_path = Path(temp) / "report.json"
            subprocess.run([sys.executable, script, "generate", str(demo / "requirements.json"),
                            "--proposals", str(demo / "reviewed-proposals.json"), "--output", str(cases)],
                           check=True)
            command = [sys.executable, script, "run", str(cases), "--config",
                       str(demo / "applications.json"), "--output", str(report_path), "--workers", "2"]
            subprocess.run(command, check=True, capture_output=True, text=True)
            report = accelerator.load_json(report_path)
            self.assertEqual(report["summary"]["passed"], 7)
            self.assertEqual({r["suite"] for r in report["results"]}, {"functional", "regression"})
            pack = accelerator.load_json(cases)
            pack["cases"][1]["expected"] = {"total": 999}
            accelerator.write_json(cases, pack)
            failed = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(failed.returncode, 1)
            report = accelerator.load_json(report_path)
            self.assertEqual(report["results"][1]["status"], "failed")
            self.assertEqual(report["results"][1]["requirement_id"], "REQ-TOTAL")


if __name__ == "__main__":
    unittest.main()
