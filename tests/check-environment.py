"""Check each service as its own UID. Docker root cannot always read other UIDs' environments."""

from pathlib import Path
import subprocess
import sys

checked = set()
for status in Path("/proc").glob("[0-9]*/status"):
    fields = dict(line.split(":", 1) for line in status.read_text().splitlines())
    pid = int(status.parent.name)
    if pid != 1 and int(fields["PPid"]) != 1:
        continue
    uid = int(fields["Uid"].split()[1])
    # Return only the result, never the contents of the environment.
    subprocess.run([sys.executable, "-c", """
import sys
entries = open(sys.argv[1], "rb").read().split(b"\\0")
if not any(entries) or any(entry.startswith(b"MATRIX_OIDC_CLIENT_SECRET=") for entry in entries):
    sys.exit("Empty environment or OIDC secret inherited by " + sys.argv[1])
""", str(status.parent / "environ")], user=uid, group=int(fields["Gid"].split()[1]), extra_groups=[], check=True)
    checked.add(pid)

# PID 1, the event listener, PostgreSQL, MAS, Synapse and nginx.
assert len(checked) == 6, checked
print("Checked all six service environments")
