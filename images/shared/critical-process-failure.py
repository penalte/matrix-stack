"""Supervisor event listener that stops the container when a service gives up.

Supervisor leaves a process in FATAL after it exhausts its start retries. Ending
supervisord instead lets Docker's restart policy restart the whole container.
"""

import os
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
        print(
            "A critical service exhausted its startup retries. Stopping the container. "
            + payload.decode(errors="replace").strip(),
            file=sys.stderr,
            flush=True,
        )
        os.kill(os.getppid(), signal.SIGTERM)
        break
