"""Verify scheduling across midnight, failed uploads and retention in a disposable image."""
from contextlib import redirect_stdout
from datetime import datetime, timezone, timedelta
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, "/opt/matrix-rtc")
import diagnostics
import maintenance as m
import snapshots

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
        import archive_health as ah
        import shutil
        pointer = parent / ".latest"
        selected = archive.parent
        future = parent / tomorrow.strftime("%Y%m%dT%H%M%S%fZ")
        shutil.copytree(selected, future)
        (future / archive.name).write_bytes(b"")
        diagnostics.backup_status(role, version, strict=True)  # .latest wins after clock corrections
        (future / archive.name).write_bytes(archive.read_bytes())
        (selected / ".scheduled").unlink()
        fail(lambda: diagnostics.backup_status(role, version, strict=True), "1")
        (selected / ".scheduled").write_text(role)
        for bad in ("../" + selected.name, "20000101T000000000000Z", ""):
            pointer.write_text(bad)
            fail(lambda: diagnostics.backup_status(role, version, strict=True), "1")
        pointer.unlink()
        pointer.symlink_to(selected / ".scheduled")
        fail(lambda: diagnostics.backup_status(role, version, strict=True), "1")
        pointer.unlink()
        legacy = dict(meta)
        del legacy["size"]
        (future / manifest.name).write_text(json.dumps(legacy))
        diagnostics.backup_status(role, version, strict=True)
        with patch.object(ah, "pointer", side_effect=[selected.name, future.name, future.name, future.name]):
            assert ah.latest(parent, role, version)[0]
        shutil.rmtree(future)
        pointer.write_text(selected.name)
        archive.write_bytes(b"")
        fail(lambda: diagnostics.backup_status(role, version, strict=True), "1")
        archive.write_bytes(b"x" * 10240)
        for key in ("sha256", "version", "role", "logical", "created"):
            manifest.write_text(json.dumps({k: v for k, v in meta.items() if k != key}))
            fail(lambda: diagnostics.backup_status(role, version, strict=True), "1")
        meta["created"] = (datetime.now(timezone.utc) - timedelta(hours=27)).isoformat()
        manifest.write_text(json.dumps(meta))
        fail(lambda: diagnostics.backup_status(role, version, strict=True), "1")

def scheduled(health, error=None):
    """Return the log of two scheduler passes, with rotation failing or services unhealthy."""
    output = io.StringIO()
    with patch.object(m.subprocess, "run") as probe, patch.object(m, "rotate", side_effect=error) as rotate, patch.object(
            m.time, "sleep", side_effect=[None, KeyboardInterrupt]), redirect_stdout(output):
        probe.return_value.returncode = health
        try:
            m.scheduler(Path("/tmp"), role, version)
        except KeyboardInterrupt:
            pass
    assert rotate.called == (health == 0)
    return output.getvalue().splitlines()


with tempfile.TemporaryDirectory() as work:
    m.TARGET = Path(work)
    os.environ.update(MATRIX_BACKUP_TIME="00:00", MATRIX_OFFSITE="false")
    log, = scheduled(1)
    assert "waiting for healthy services" in log
    dump = ["runuser", "-u", "postgres", "--", "/usr/lib/postgresql/17/bin/pg_basebackup", "-D", "/private"]
    for error, expected in (
            (SystemExit("Pending upload limit reached."), "failed: Pending upload limit reached. Retrying"),
            (OSError(28, "No space left on device"), "No space left on device"),
            (subprocess.CalledProcessError(1, dump), "failed: pg_basebackup exited with status 1. Retrying")):
        log, = scheduled(0, error)
        assert expected in log and "/private" not in log, log

    # A killed rotation leaves a partial archive. Never touch unrelated directories.
    parent = m.TARGET / ("scheduled-" + role)
    parent.mkdir(mode=0o700)
    for name, content in ((".partial-abcd1234", role + ".tar"), ("tmpabcd1234", role + ".tar"),
                          ("tmpnotes123", "notes.txt"), ("operator", role + ".tar")):
        (parent / name).mkdir(mode=0o700)
        (parent / name / content).write_text("x")
    (parent / ".partial-link5678").symlink_to(parent / "operator")
    with m.rotation_lock(parent):
        fail(lambda: m.rotation_lock(parent).__enter__(), "Another backup rotation")
        m.remove_abandoned(parent, role)
    assert {path.name for path in parent.iterdir()} == {".lock", "tmpnotes123", "operator", ".partial-link5678"}
    assert (parent / "operator" / (role + ".tar")).exists()

    # A database copy is removed once its backup is gone, and kept while that backup runs.
    snapshots.LOCK = m.TARGET / "lock"
    with patch.object(tempfile, "tempdir", work):
        stale = Path(work) / "matrix-backup-abandoned"
        stale.mkdir()
        (stale / snapshots.WORK_MARKER).touch()
        other = Path(work) / "matrix-backup-operator"
        other.mkdir()
        (other / "notes").touch()
        with snapshots.workspace() as first:
            assert not stale.exists() and (other / "notes").is_file()
            with snapshots.workspace() as second:
                assert Path(first).exists() and Path(second).exists()
        assert not Path(first).exists()

    # Backup rejections name the file.
    snapshots.DATA = Path(work) / "data"
    snapshots.DATA.mkdir()
    (snapshots.DATA / "shortcut").symlink_to("/etc/hostname")
    fail(lambda: snapshots.create(Path(work) / "rejected.tar", role, False), "'shortcut'")
print("Midnight scheduling, failed upload retention and backup health passed")
