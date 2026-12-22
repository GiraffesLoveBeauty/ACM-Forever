"""Transfer production mail settings outside the application archive."""
import base64
import hashlib
import hmac
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

FIELDS = ("RESEND_API_KEY", "TURNSTILE_SITE_KEY", "TURNSTILE_SECRET_KEY")
REMOTE = """
import os, sys, tempfile
from pathlib import Path
target = Path('/root/acm-forever-data/.mail.env')
data = sys.stdin.buffer.read()
if len(data) != int(sys.argv[1]):
    sys.exit('Incomplete mail configuration')
output = tempfile.NamedTemporaryFile(dir=target.parent, delete=False)
try:
    with output:
        output.write(data)
        output.flush()
        os.fsync(output.fileno())
    os.replace(output.name, target)
finally:
    if os.path.exists(output.name):
        os.unlink(output.name)
"""


def payload(env):
    lines = []
    for name in FIELDS:
        value = env.get(name, "").rstrip("\r\n")
        if not re.fullmatch(r"[a-zA-Z0-9_.-]{16,256}", value):
            raise SystemExit(f"Missing or invalid {name}")
        lines.append(f"{name}={value}\n")
    return "".join(lines).encode("ascii")


def pinned_host(scan, expected):
    for line in scan.splitlines():
        parts = line.split()
        if len(parts) != 3 or not parts[1].startswith("ecdsa-sha2-"):
            continue
        digest = hashlib.sha256(base64.b64decode(parts[2], validate=True)).digest()
        fingerprint = "SHA256:" + base64.b64encode(digest).decode().rstrip("=")
        if hmac.compare_digest(fingerprint, expected.strip()):
            return line + "\n"
    raise SystemExit("Server host fingerprint mismatch")


def main():
    data = payload(os.environ)
    host, port = os.environ["SERVER_HOST"], os.environ["SERVER_PORT"]
    # No credentials in child environments, command arguments or diagnostic output.
    clean = {"PATH": "/usr/bin:/bin"}
    scan = subprocess.run(["ssh-keyscan", "-T", "10", "-p", port, "-t", "ecdsa", host],
                          capture_output=True, text=True, check=True, env=clean)
    verified = pinned_host(scan.stdout, os.environ["SERVER_FINGERPRINT"])
    with tempfile.TemporaryDirectory() as directory:
        known = Path(directory) / "known_hosts"
        key = Path(directory) / "identity"
        known.write_text(verified, encoding="ascii")
        key.touch(mode=0o600)
        key.write_text(os.environ["SERVER_SSH_KEY"].strip() + "\n", encoding="ascii")
        subprocess.run([
            "ssh", "-F", "/dev/null", "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
            "-o", "StrictHostKeyChecking=yes", "-o", "GlobalKnownHostsFile=/dev/null",
            "-o", f"UserKnownHostsFile={known}", "-i", str(key), "-p", port,
            f"{os.environ['SERVER_USER']}@{host}", f"python3 -c {shlex.quote(REMOTE)} {len(data)}",
        ], input=data, check=True, timeout=45, env=clean)


if __name__ == "__main__":
    main()
