"""Verify scheduling across midnight, failed uploads and retention in a disposable image."""
from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, "/opt/matrix-rtc")
import diagnostics
import maintenance as m

role = "matrix-rtc"
version = "test"


def fail(operation, expected):
    try:
        operation()
    except SystemExit as exc:
        assert expected in str(exc), exc
    else:
        raise AssertionError("Expected failure")


with tempfile.TemporaryDirectory() as work:
    m.TARGET = Path(work)
    parent = m.TARGET / ("scheduled-" + role)
    os.environ.update(MATRIX_BACKUP_TIME="23:55", MATRIX_BACKUP_KEEP="1",
                      MATRIX_OFFSITE="true", MATRIX_PENDING_LIMIT="2")

    def snapshot(command, name, release, folder):
        if command == "backup":
            (folder / (name + ".tar")).write_bytes(b"x" * 10240)
            (folder / (name + ".json")).write_text(json.dumps({
                "role": name, "version": release, "logical": False, "size": 10240,
                "sha256": hashlib.sha256(b"x" * 10240).hexdigest(), "created": datetime.now(timezone.utc).isoformat()}))

    with patch.object(m, "check_mounts"), patch.object(m, "snapshot", snapshot), patch.object(
            Path, "is_mount", return_value=True), patch.object(m.offsite, "run") as send:
        config = m.supervisor_config("")
        assert "matrixctl scheduler" in config and "matrixctl uploader" in config
        m.rotate(role, version, scheduled=True)
        first, = parent.glob("*Z")
        send.assert_not_called()
        tomorrow = datetime.now(timezone.utc) + timedelta(days=1)
        with patch.object(m, "datetime", wraps=datetime) as clock, patch.object(
                m.subprocess, "run") as health, patch.object(m.time, "sleep", side_effect=KeyboardInterrupt):
            clock.now.return_value = tomorrow.replace(hour=23, minute=55)
            health.return_value.returncode = 0
            try:
                m.scheduler(Path("/tmp"), role, version)
            except KeyboardInterrupt:
                pass
        assert len(list(parent.glob("*Z/.pending-upload"))) == 2
        fail(lambda: m.rotate(role, version), "Pending upload limit")
        fail(lambda: diagnostics.backup_status(role, version, strict=True), "1")
        assert m.pending_versions(role) == {"test": 2}
        fail(lambda: m.check_pending(role), "original image")
        send.side_effect = OSError
        try:
            m.upload(role, version, first)
        except OSError:
            pass
        assert (first / ".pending-upload").exists()
        send.side_effect = None
        # Completing an older upload last must not discard the newest copy.
        queue = sorted(parent.glob("*Z/.pending-upload"), reverse=True)
        for pending in queue:
            m.upload(role, version, pending.parent)
        assert not first.exists() and queue[0].parent.exists()
        m.check_pending(role)
        assert len(list(parent.glob("*Z"))) == 1
        m.rotate(role, version)
        assert len(list(parent.glob("*Z"))) == 1
        diagnostics.backup_status(role, version, strict=True)
        manifest, = parent.glob("*Z/*.json")
        meta = json.loads(manifest.read_text())
        archive = manifest.with_suffix(".tar")
        archive.write_bytes(b"")
        fail(lambda: diagnostics.backup_status(role, version, strict=True), "1")
        archive.write_bytes(b"x" * 10240)
        for key in ("sha256", "version", "role", "logical", "created"):
            manifest.write_text(json.dumps({k: v for k, v in meta.items() if k != key}))
            fail(lambda: diagnostics.backup_status(role, version, strict=True), "1")
        meta["created"] = (datetime.now(timezone.utc) - timedelta(hours=27)).isoformat()
        manifest.write_text(json.dumps(meta))
        fail(lambda: diagnostics.backup_status(role, version, strict=True), "1")
print("Midnight scheduling, failed upload retention and backup health passed")
