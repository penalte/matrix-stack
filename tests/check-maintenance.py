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
        item = dict(VulnerabilityID="known", PkgName="pkg", InstalledVersion="1", Severity="HIGH")
        report = {"Results": [{"Target": "service", "Vulnerabilities": [item, item]}]}
        rows = security.classify(report)
        self.assertEqual(len(rows), 1)
        self.assertFalse(security.review(rows, rows, "changes"))
        for key, value in (("PkgName", "new"), ("FixedVersion", "2"), ("Severity", "CRITICAL")):
            item[key] = value
            self.assertTrue(security.review(security.classify(report), rows, "changes"))
            item.update(PkgName="pkg", FixedVersion="", Severity="HIGH")
        self.assertFalse(security.review(rows, [], "critical-fix"))
        item.update(Severity="CRITICAL", FixedVersion="2")
        self.assertTrue(security.review(security.classify(report), [], "critical-fix"))
        report["Results"][0].update(Class="os-pkgs", Target="/image.tar (debian 13)")
        archive = security.classify(report)
        report["Results"][0]["Target"] = "registry/image:1.0.0 (debian 13)"
        self.assertEqual(archive, security.classify(report))
        with self.assertRaises(ValueError):
            security.classify({})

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
