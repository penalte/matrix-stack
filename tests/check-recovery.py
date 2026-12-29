"""Check that supervisord stops once a service exhausts its start retries.

Runs inside an image: python - /opt/<image>/supervisord.conf < check-recovery.py
It starts supervisord with the image's FATAL listener and a program that always
fails, then expects supervisord to shut itself down.
"""

import configparser
from pathlib import Path
import subprocess
import sys
import time
from tempfile import TemporaryDirectory


config = configparser.ConfigParser(interpolation=None)
config.read(sys.argv[1] if len(sys.argv) > 1 else "/opt/matrix-suite/supervisord.conf")
with TemporaryDirectory() as working:
    probe = configparser.ConfigParser(interpolation=None)
    probe["supervisord"] = {
        "nodaemon": "true", "logfile": "/dev/null", "pidfile": f"{working}/supervisor.pid",
    }
    listener = "eventlistener:critical-process-failure"
    probe[listener] = dict(config[listener], stdout_logfile=f"{working}/listener.log")
    probe["program:probe"] = {"command": "/bin/false", "startsecs": "1", "startretries": "0"}
    path = Path(working) / "supervisord.conf"
    with path.open("w") as file:
        probe.write(file)
    # Trigger real FATAL events independently, without a core failure masking them.
    for name in ("matrix-backup", "matrix-upload"):
        probe["program:" + name] = dict(probe["program:probe"])
    del probe["program:probe"]
    auxiliary = Path(working) / "aux.conf"
    with auxiliary.open("w") as file:
        probe.write(file)
    process = subprocess.Popen(["/usr/bin/supervisord", "-n", "-c", str(auxiliary)],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        time.sleep(5)
        assert process.poll() is None, "maintenance failure stopped the container"
    finally:
        if process.poll() is None:
            process.terminate()
        output = process.communicate(timeout=10)[0]
    for name in ("matrix-backup", "matrix-upload"):
        assert "Maintenance degraded: " + name in output, output
    completed = subprocess.run(
        ["/usr/bin/supervisord", "-n", "-c", str(path)],
        capture_output=True, text=True, timeout=20, check=True,
    )
    assert "entered FATAL state" in completed.stdout
    assert "received SIGTERM indicating exit request" in completed.stdout
print("Supervisor shuts down after a critical service becomes FATAL")
