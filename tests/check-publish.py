"""Exercise the release ordering and failure paths without contacting GHCR."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".github"))
import publish


class DockerTests(unittest.TestCase):
    def test_platform_digest(self):
        descriptor = '{"Id":"parent","Descriptor":{"mediaType":"application/vnd.oci.image.index.v1+json"}}'
        with patch.object(publish, "docker", side_effect=["[" + descriptor + "]", "amd64"]):
            image = publish.image_id("matrix-suite:ci")
        self.assertEqual(image, publish.Image("amd64", "pulled"))
        self.assertEqual(image.local_id, "parent")
        with patch.object(publish, "docker") as docker, patch.object(publish, "remote", return_value=image):
            publish.push(image, "target")
            docker.assert_any_call("tag", "parent", "target")
            docker.assert_any_call("push", "--platform", "linux/amd64", "target")

    def test_registry_error(self):
        with patch.object(publish.subprocess, "run") as run:
            run.return_value.returncode = 1
            run.return_value.stderr = "connection refused"
            with self.assertRaises(RuntimeError):
                publish.remote("example")
            run.return_value.stderr = "example: not found"
            self.assertIsNone(publish.remote("example"))


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.registry = {}
        self.writes = []
        self.failure = None
        mocks = patch.multiple(publish, remote=self.registry.get,
                               image_id=lambda ref: ref.split(":")[0], push=self.push)
        mocks.start()
        self.addCleanup(mocks.stop)

    def push(self, source, target):
        self.writes.append(target)
        self.registry[target] = source
        if target == self.failure:
            self.failure = None
            raise RuntimeError("interrupted")

    def test_partial_release(self):
        self.registry["r/matrix-suite:1.0.0"] = "matrix-suite"
        publish.publish("r", "1.0.0", "sha")
        self.assertEqual(self.writes, ["r/matrix-rtc:1.0.0"] + [
            f"r/{image}:{tag}" for tag in ("sha", "edge", "latest") for image in publish.IMAGES])
        self.writes.clear()
        publish.publish("r", "1.0.0", "sha")
        self.assertFalse(self.writes)

    def test_conflict(self):
        self.registry["r/matrix-rtc:1.0.0"] = "other"
        with self.assertRaises(RuntimeError):
            publish.publish("r", "1.0.0", "sha")
        self.assertFalse(self.writes)

    def test_missing_release(self):
        with self.assertRaises(RuntimeError):
            publish.publish("r", "1.0.0")
        self.assertFalse(self.writes)

    def test_rollback(self):
        for image in publish.IMAGES:
            self.registry[f"r/{image}:latest"] = "old-" + image
            self.registry[f"r/{image}:1.0.0"] = image
        self.failure = "r/matrix-rtc:latest"
        before = self.registry.copy()
        with self.assertRaises(RuntimeError):
            publish.publish("r", "1.0.0")
        self.assertEqual(before, self.registry)


if __name__ == "__main__":
    unittest.main()
