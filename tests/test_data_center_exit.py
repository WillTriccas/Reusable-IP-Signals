import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from data_center_exit import assess


class AssessmentTests(unittest.TestCase):
    def setUp(self):
        self.inventory = json.loads((ROOT / "examples/data_center_inventory.json").read_text())

    def test_decisions_options_and_precedence(self):
        report = assess(self.inventory)
        decisions = {item["id"]: item for item in report["decisions"]}
        self.assertEqual(
            {key: value["path"] for key, value in decisions.items()},
            {"catalog": "modernize", "records": "retain", "transfer": "migrate_colocation",
             "archive": "retire", "portal": "migrate_cloud"},
        )
        self.assertTrue(all(item["reason"] and item["infrastructure"] for item in decisions.values()))
        self.assertTrue(decisions["records"]["evidence"]["on_prem_required"])
        self.assertTrue(next(o for o in decisions["catalog"]["options"] if o["path"] == "migrate_cloud")["eligible"])
        self.assertFalse(next(o for o in decisions["records"]["options"] if o["path"] == "migrate_cloud")["eligible"])
        app = self.inventory["applications"][1]
        app.update(cloud_ready=True, modernize=True, colocation_ready=True)
        self.assertEqual(assess(self.inventory)["decisions"][1]["path"], "retain")
        app["lifecycle"] = "retire"
        self.assertEqual(assess(self.inventory)["decisions"][1]["path"], "retire")

    def test_residual_shared_resources_and_dependencies(self):
        extra = copy.deepcopy(self.inventory["applications"][1])
        extra.update(id="other", name="Other", infrastructure=["shared-compute"], dependencies=[])
        self.inventory["applications"].append(extra)
        report = assess(self.inventory)
        self.assertEqual(report["residual_on_prem"]["infrastructure_ids"], ["legacy-host", "shared-compute"])
        self.assertEqual(report["residual_on_prem"]["totals"],
                         {"vcpu": 48, "memory_gb": 192, "storage_gb": 3000})
        self.assertEqual(report["unassigned_on_prem"]["infrastructure_ids"], ["unused-host"])
        dependencies = {(item["from"], item["to"]): item for item in report["dependencies"]}
        self.assertIn("retirement", dependencies["records", "archive"]["concern"])
        self.assertIn("connectivity", dependencies["catalog", "records"]["concern"])

    def test_unknown_readiness_retains_and_non_on_prem_not_counted(self):
        app = self.inventory["applications"][4]
        app.update(cloud_ready=False, colocation_ready=False)
        report = assess(self.inventory)
        self.assertEqual(report["decisions"][4]["path"], "retain")
        self.assertNotIn("cloud-service", report["residual_on_prem"]["infrastructure_ids"])

    def test_validation_rejects_bad_inventories(self):
        cases = []
        bad = copy.deepcopy(self.inventory)
        bad["applications"][0]["dependencies"] = ["missing"]
        cases.append(bad)
        bad = copy.deepcopy(self.inventory)
        bad["applications"][0]["infrastructure"] = []
        cases.append(bad)
        bad = copy.deepcopy(self.inventory)
        bad["applications"][0]["cloud_ready"] = "false"
        cases.append(bad)
        bad = copy.deepcopy(self.inventory)
        bad["infrastructure"][0]["vcpu"] = -1
        cases.append(bad)
        bad = copy.deepcopy(self.inventory)
        bad["infrastructure"][0]["memory_gb"] = float("nan")
        cases.append(bad)
        bad = copy.deepcopy(self.inventory)
        bad["applications"].append(copy.deepcopy(bad["applications"][0]))
        cases.append(bad)
        bad = copy.deepcopy(self.inventory)
        bad["applications"][0]["dependencies"] = ["catalog"]
        cases.append(bad)
        for inventory in cases:
            with self.subTest(inventory=inventory), self.assertRaises(ValueError):
                assess(inventory)

    def test_cli_report_and_errors(self):
        cli = ROOT / "src/data_center_exit.py"
        result = subprocess.run([sys.executable, str(cli), str(ROOT / "examples/data_center_inventory.json")],
                                capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout), assess(self.inventory))
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report.json"
            subprocess.run([sys.executable, str(cli), str(ROOT / "examples/data_center_inventory.json"),
                            "-o", str(output)], capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(output.read_text()), assess(self.inventory))
        bad = subprocess.run([sys.executable, str(cli), "/nonexistent/inventory.json"],
                             capture_output=True, text=True)
        self.assertEqual(bad.returncode, 2)
        self.assertIn("error:", bad.stderr)
        self.assertNotIn("Traceback", bad.stderr)


if __name__ == "__main__":
    unittest.main()
