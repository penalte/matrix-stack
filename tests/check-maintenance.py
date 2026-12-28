"""Repository-level regression tests for monitoring and security review."""
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("security_review", ROOT / ".github/security_review.py")
security = importlib.util.module_from_spec(spec)
spec.loader.exec_module(security)


class MaintenanceTests(unittest.TestCase):
    def test_release_review(self):
        inventory = {"components": [{"name": "example"}], "vulnerabilities": [{"id": "known"}]}
        report = {"Results": [{"Vulnerabilities": [
            {"VulnerabilityID": "known"}, {"VulnerabilityID": "new", "FixedVersion": "2.0"},
            {"VulnerabilityID": "new"},
        ]}]}
        self.assertEqual(security.review(inventory, report), ({"new"}, {"new"}, 3))
        with self.assertRaises(ValueError):
            security.review(inventory, {})

    def test_monitoring(self):
        directory = ROOT / "deploy/monitoring"
        jobs = (directory / "prometheus.yml").read_text()
        for role, ports in (("matrix-suite", [9090, 9091]), ("matrix-rtc", [9092])):
            project = ROOT / "deploy" / role
            base = (project / "compose.yaml").read_text()
            overlay = (project / "compose.metrics.yaml").read_text()
            for port in ports:
                self.assertIn(f"127.0.0.1:{port}:{port}", overlay)
                self.assertIn(f"127.0.0.1:{port}", jobs)
                self.assertNotIn(f":{port}", base)
            dashboard = json.loads((directory / f"{role}.json").read_text())
            self.assertTrue(dashboard["panels"])
            for panel in dashboard["panels"]:
                self.assertEqual(panel["datasource"]["uid"], "${DS_PROMETHEUS}")
                for target in panel["targets"]:
                    job = target["expr"].split('job="')[1].split('"')[0]
                    self.assertIn(f"job_name: {job}\n", jobs)


if __name__ == "__main__":
    unittest.main()
