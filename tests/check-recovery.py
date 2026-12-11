"""Check that supervisord stops once a service exhausts its start retries.

Runs inside an image: python - /opt/<image>/supervisord.conf < check-recovery.py
It starts supervisord with the image's FATAL listener and a program that always
fails, then expects supervisord to shut itself down.
"""

import configparser
from pathlib import Path
import subprocess
import sys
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
    completed = subprocess.run(
        ["/usr/bin/supervisord", "-n", "-c", str(path)],
        capture_output=True, text=True, timeout=20, check=True,
    )
    assert "entered FATAL state" in completed.stdout
    assert "received SIGTERM indicating exit request" in completed.stdout
print("Supervisor shuts down after a critical service becomes FATAL")
