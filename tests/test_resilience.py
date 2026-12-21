import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import resilience


ROOT = Path(__file__).resolve().parents[1]


class ResilienceTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
        self.dataset = json.loads((ROOT / "dataset.json").read_text(encoding="utf-8"))
        resilience.validate(self.config, self.dataset)

    def test_scenarios_match_expected_and_each_other(self):
        results = resilience.evaluate(self.config, self.dataset, self.config["scenarios"])
        self.assertEqual(len(results), len(self.dataset) * 3)
        self.assertTrue(all(result["matches_expected"] and result["consistent"] for result in results))
        for scenario, model in (("normal", "model-original"), ("substitution", "model-replacement")):
            selected = [result for result in results if result["scenario"] == scenario]
            self.assertTrue(all(result["attempts"] == [
                {"alias": "primary" if scenario == "normal" else "replacement",
                 "model": model, "status": "selected"}
            ] for result in selected))

    def test_outage_selects_backup_and_records_attempts(self):
        outcome, attempts = resilience.route(
            self.config, "standard", ["model-original"], self.dataset[0]["input"]
        )
        self.assertEqual(outcome, self.dataset[0]["expected"])
        self.assertEqual(attempts, [
            {"alias": "primary", "model": "model-original", "status": "unavailable"},
            {"alias": "backup", "model": "model-backup", "status": "selected"},
        ])

    def test_exhausted_route_fails_evaluation(self):
        self.config["scenarios"]["down"] = {
            "policy": "standard", "unavailable": ["model-original", "model-backup"]
        }
        resilience.validate(self.config, self.dataset)
        result = resilience.evaluate(self.config, self.dataset[:1], ["down"])[0]
        self.assertIsNone(result["outcome"])
        self.assertFalse(result["matches_expected"])
        self.assertFalse(result["consistent"])
        self.assertEqual([attempt["status"] for attempt in result["attempts"]],
                         ["unavailable", "unavailable"])

    def test_wrong_outcome_and_cross_model_difference_fail(self):
        incorrect = {"category": "general", "action": "provide_information"}
        with patch("resilience.synthetic_model", side_effect=[self.dataset[0]["expected"], incorrect]):
            results = resilience.evaluate(self.config, self.dataset[:1], ["normal", "substitution"])
        self.assertTrue(results[0]["matches_expected"])
        self.assertFalse(results[1]["matches_expected"])
        self.assertFalse(results[1]["consistent"])

    def test_other_adapter_errors_are_not_silently_retried(self):
        with patch("resilience.synthetic_model", side_effect=RuntimeError("adapter error")) as adapter:
            with self.assertRaises(RuntimeError):
                resilience.route(self.config, "standard", [], "test")
        self.assertEqual(adapter.call_count, 1)

    def test_invalid_configuration_and_data_are_rejected(self):
        config = copy.deepcopy(self.config)
        config["aliases"]["backup"] = "missing"
        with self.assertRaises(ValueError):
            resilience.validate(config, self.dataset)
        config = copy.deepcopy(self.config)
        config["aliases"]["backup"] = "model-original"
        with self.assertRaises(ValueError):
            resilience.validate(config, self.dataset)
        with self.assertRaises(ValueError):
            resilience.validate(self.config, [])
        with self.assertRaises(ValueError):
            resilience.validate(self.config, [self.dataset[0], self.dataset[0]])

    def test_cli_json_lines_and_exit_codes(self):
        command = [sys.executable, "-B", str(ROOT / "resilience.py")]
        success = subprocess.run(command + ["--scenario", "outage-fallback"],
                                 capture_output=True, text=True, check=False)
        self.assertEqual(success.returncode, 0, success.stderr)
        lines = [json.loads(line) for line in success.stdout.splitlines()]
        self.assertEqual(lines[-1], {"summary": {"checks": len(self.dataset), "failures": 0}})
        self.assertEqual(lines[0]["attempts"][0]["status"], "unavailable")
        invalid = subprocess.run(command + ["--scenario", "missing"],
                                 capture_output=True, text=True, check=False)
        self.assertEqual(invalid.returncode, 2)
        self.assertIn("unknown scenario", invalid.stderr)
        self.config["scenarios"]["down"] = {
            "policy": "standard", "unavailable": ["model-original", "model-backup"]
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps(self.config), encoding="utf-8")
            failure = subprocess.run(command + ["--config", str(path), "--scenario", "down"],
                                     capture_output=True, text=True, check=False)
        self.assertEqual(failure.returncode, 1, failure.stderr)
        self.assertEqual(json.loads(failure.stdout.splitlines()[-1]),
                         {"summary": {"checks": len(self.dataset), "failures": len(self.dataset)}})


if __name__ == "__main__":
    unittest.main()
