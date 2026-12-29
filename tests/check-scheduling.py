"""Verify scheduling across midnight, failed uploads and retention in a disposable image."""
from datetime import datetime, timezone, timedelta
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
            (folder / (name + ".tar")).write_bytes(b"fixture")
            (folder / (name + ".json")).write_text(json.dumps({
                "role": name, "version": release, "created": datetime.now(timezone.utc).isoformat()}))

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
        send.side_effect = OSError
        try:
            m.upload(role, version, first)
        except OSError:
            pass
        assert (first / ".pending-upload").exists()
        send.side_effect = None
        for pending in sorted(parent.glob("*Z/.pending-upload")):
            m.upload(role, version, pending.parent)
        m.rotate(role, version)
        assert len(list(parent.glob("*Z"))) == 1
        diagnostics.backup_status(role, version, strict=True)
        manifest, = parent.glob("*Z/*.json")
        meta = json.loads(manifest.read_text())
        meta["created"] = (datetime.now(timezone.utc) - timedelta(hours=27)).isoformat()
        manifest.write_text(json.dumps(meta))
        fail(lambda: diagnostics.backup_status(role, version, strict=True), "1")
print("Midnight scheduling, failed upload retention and backup health passed")
