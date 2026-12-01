import copy
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

from pilot_accelerator import assess


ROOT = pathlib.Path(__file__).resolve().parents[1]


class PilotAssessmentTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "examples" / "pilot.json").read_text())

    def test_scoring_and_dashboards(self):
        report = assess(self.data)
        self.assertEqual(report["candidate_scores"][0]["score_out_of_5"], 4.5)
        self.assertEqual(report["candidate_scores"][1]["score_out_of_5"], 3.5)
        self.assertEqual(report["adoption_and_outcomes"]["adoption_rate"], 0.8)
        self.assertEqual(report["adoption_and_outcomes"]["success_rate"], 0.9)
        self.assertEqual(report["adoption_and_outcomes"]["hours_saved"], 20)
        self.assertAlmostEqual(report["adoption_and_outcomes"]["quality_change"], 0.1)
        self.assertEqual(report["cost_and_value"]["total_cost"], 60)
        self.assertEqual(report["cost_and_value"]["net_value"], 940)
        self.assertEqual(report["recommendation"]["decision"], "scale")
        self.assertIn("staged rollout", report["recommendation"]["next_steps"][0])
        self.assertEqual(report["assumptions"], self.data["assumptions"])

    def test_configurable_weights_and_risk_direction(self):
        self.data["assumptions"]["score_weights"] = {
            "value": 0, "feasibility": 0, "recurrence": 0, "risk": 1}
        scores = assess(self.data)["candidate_scores"]
        self.assertEqual([score["score_out_of_5"] for score in scores], [4, 3])
        self.data["assumptions"]["score_weights"]["risk"] = 1e308
        self.assertEqual(assess(self.data)["candidate_scores"][0]["score_out_of_5"], 4)

    def test_safety_and_usage_exceptions_stop(self):
        task = self.data["tasks"][0]
        task.update(risk=5, data_class="restricted", human_review=False)
        self.data["controls"].update(max_consumption_units=99, max_total_cost=59)
        report = assess(self.data)
        self.assertEqual(report["recommendation"]["decision"], "stop")
        self.assertEqual({item["code"] for item in report["exceptions"]}, {
            "task_risk_exceeded", "data_class_not_allowed", "human_review_required",
            "consumption_limit_exceeded", "cost_limit_exceeded"})
        self.assertEqual(report["exceptions"][0]["task"], task["name"])

    def test_unselected_task_does_not_trigger_controls(self):
        self.data["tasks"][1].update(risk=5, data_class="restricted", human_review=False)
        self.assertEqual(assess(self.data)["recommendation"]["decision"], "scale")

    def test_refine_for_missing_or_inadequate_evidence(self):
        self.data["metrics"].update(eligible_participants=0, active_participants=0,
                                    attempts=0, successful_attempts=0, baseline_hours=0,
                                    assisted_hours=0, consumption_units=0)
        report = assess(self.data)
        self.assertIsNone(report["adoption_and_outcomes"]["adoption_rate"])
        self.assertIsNone(report["adoption_and_outcomes"]["success_rate"])
        self.assertEqual(report["recommendation"]["decision"], "refine")
        self.assertIn("insufficient_attempts", report["recommendation"]["reasons"])

    def test_quality_value_and_selection_block_scale(self):
        self.data["tasks"][0]["selected"] = False
        self.data["metrics"].update(pilot_quality_rate=0.79, assisted_hours=40)
        reasons = assess(self.data)["recommendation"]["reasons"]
        self.assertIn("no_tasks_selected", reasons)
        self.assertIn("quality_below_target_or_baseline", reasons)
        self.assertIn("net_value_not_positive", reasons)

    def test_invalid_inputs_are_rejected(self):
        for change in (
            lambda data: data["metrics"].update(active_participants=11),
            lambda data: data["metrics"].update(successful_attempts=41),
            lambda data: data["metrics"].update(attempts=0),
            lambda data: data["metrics"].update(consumption_units=float("nan")),
            lambda data: data["tasks"][0].update(risk=True),
            lambda data: data["assumptions"].update(score_weights=dict.fromkeys(
                ("value", "feasibility", "recurrence", "risk"), 0)),
        ):
            data = copy.deepcopy(self.data)
            change(data)
            with self.subTest(data=data), self.assertRaises(ValueError):
                assess(data)

    def test_cli_success_and_error(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "pilot_accelerator.py"), str(ROOT / "examples" / "pilot.json")],
            capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout)["recommendation"]["decision"], "scale")
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "invalid.json"
            path.write_text("{}")
            result = subprocess.run([sys.executable, str(ROOT / "pilot_accelerator.py"), str(path)],
                                    capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("Invalid pilot input", result.stderr)
        self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
