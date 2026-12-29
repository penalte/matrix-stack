"""Supervisor event listener that stops the container when a service gives up.

Supervisor leaves a process in FATAL after it exhausts its start retries. Ending
supervisord instead lets Docker's restart policy restart the whole container.
"""

import os
from pathlib import Path
import signal
import sys


while True:
    print("READY", flush=True)
    header = sys.stdin.buffer.readline()
    if not header:
        break
    fields = dict(item.split(b":", 1) for item in header.split())
    payload = sys.stdin.buffer.read(int(fields[b"len"]))
    print("RESULT 2\nOK", end="", flush=True)
    if fields.get(b"eventname") == b"PROCESS_STATE_FATAL":
        details = dict(item.split(b":", 1) for item in payload.split() if b":" in item)
        process = details.get(b"processname")
        if process in (b"matrix-backup", b"matrix-upload"):
            name = process.decode()
            print(f"Maintenance degraded: {name} exhausted its startup retries", file=sys.stderr, flush=True)
            try:
                (Path("/run") / Path(__file__).parent.name / (name + ".failed")).touch()
            except OSError:
                print("Cannot record maintenance status", file=sys.stderr, flush=True)
            continue
        print(
            "A critical service exhausted its startup retries. Stopping the container. "
            + payload.decode(errors="replace").strip(),
            file=sys.stderr,
            flush=True,
        )
        os.kill(os.getppid(), signal.SIGTERM)
        break
