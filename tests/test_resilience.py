import copy
import json
import pathlib
import unittest

from resilience.simulator import run


EXAMPLE = pathlib.Path(__file__).resolve().parents[1] / "resilience" / "example.json"


class ResilienceTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads(EXAMPLE.read_text(encoding="utf-8"))

    def test_fault_correlates_impact_detection_remediation_and_recovery(self):
        report = run(self.config)
        self.assertEqual(report["timeline"][2]["components"]["gateway"], "unavailable")
        self.assertEqual(report["timeline"][2]["service_health"], "unavailable")
        self.assertEqual(report["timeline"][2]["components"]["data"], "healthy")
        self.assertEqual(report["outcome"], {
            "impacted": True, "detection_tick": 3, "remediation_tick": 5,
            "recovery_tick": 5, "final_health": "healthy",
        })
        self.assertEqual(
            [e["event"] for e in report["events"]],
            ["experiment_started", "service_impacted", "impact_detected",
             "remediation_applied", "fault_cleared", "service_recovered"],
        )

    def test_load_and_natural_expiry_without_detection(self):
        self.config["scenario"].update(type="load", target="data", load=1.2,
                                       duration=2, detection_delay=3)
        report = run(self.config)
        self.assertEqual(report["timeline"][2]["service_health"], "degraded")
        self.assertEqual(report["outcome"]["recovery_tick"], 4)
        self.assertIsNone(report["outcome"]["detection_tick"])
        self.assertIsNone(report["outcome"]["remediation_tick"])
        self.assertIn({"tick": 4, "event": "fault_cleared", "cause": "duration_limit"},
                      report["events"])

    def test_load_below_capacity_causes_no_impact(self):
        self.config["scenario"].update(type="load", target="data", load=1.0)
        report = run(self.config)
        self.assertFalse(report["outcome"]["impacted"])
        self.assertIsNone(report["outcome"]["recovery_tick"])
        self.assertEqual(report["outcome"]["final_health"], "healthy")

    def test_zero_delay_remediation_recovers_same_tick(self):
        self.config["scenario"].update(detection_delay=0, remediation_delay=0)
        report = run(self.config)
        self.assertEqual(report["outcome"]["recovery_tick"], 2)
        self.assertEqual(report["events"][-1], {"tick": 2, "event": "service_recovered"})

    def test_safety_boundaries_and_invalid_graphs_are_rejected(self):
        variants = []
        config = copy.deepcopy(self.config)
        config["scenario"]["target"] = "portal"
        variants.append(config)
        config = copy.deepcopy(self.config)
        config["scenario"]["duration"] = 6
        variants.append(config)
        config = copy.deepcopy(self.config)
        config["safety"]["max_fault_duration"] = 21
        variants.append(config)
        config = copy.deepcopy(self.config)
        config["scenario"].update(type="load", load=1.9)
        variants.append(config)
        config = copy.deepcopy(self.config)
        config["scenario"]["steps"] = 7
        variants.append(config)
        config = copy.deepcopy(self.config)
        config["components"][1]["depends_on"] = ["portal"]
        variants.append(config)
        config = copy.deepcopy(self.config)
        config["components"][1]["depends_on"] = ["missing"]
        variants.append(config)
        config = copy.deepcopy(self.config)
        config["scenario"]["start"] = True
        variants.append(config)
        for config in variants:
            with self.subTest(config=config), self.assertRaises(ValueError):
                run(config)

    def test_unreachable_target_is_rejected(self):
        self.config["components"].append({"name": "other", "kind": "cloud"})
        self.config["safety"]["allowed_targets"].append("other")
        self.config["scenario"]["target"] = "other"
        with self.assertRaises(ValueError):
            run(self.config)


if __name__ == "__main__":
    unittest.main()
