import base64
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import configure_mail as mail


class MailDeployTests(unittest.TestCase):
    def test_only_expected_keys_and_no_extra_lines(self):
        env = {field: "mock-value-123456" for field in mail.FIELDS}
        env["UNRELATED"] = "ignored"
        self.assertEqual(len(mail.payload(env).splitlines()), 3)
        for bad in ("", "mock-value-123456\nINJECT=x", "a" * 257, "a" * 20 + "$"):
            with self.assertRaises(SystemExit):
                mail.payload(dict(env, RESEND_API_KEY=bad))

    def test_reject_host_key_mismatch(self):
        key = b"test host key"
        line = "server ecdsa-sha2-nistp256 " + base64.b64encode(key).decode()
        expected = "SHA256:" + base64.b64encode(hashlib.sha256(key).digest()).decode().rstrip("=")
        self.assertEqual(mail.pinned_host(line, expected), line + "\n")
        with self.assertRaises(SystemExit):
            mail.pinned_host(line, expected + "x")

    def test_truncated_transfer_preserves_previous_file(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / ".mail.env"
            target.write_bytes(b"previous")
            program = mail.REMOTE.replace("'/root/acm-forever-data/.mail.env'", repr(str(target)))
            command = [sys.executable, "-c", program, "6"]
            failed = subprocess.run(command, input=b"short", capture_output=True)
            self.assertNotEqual(failed.returncode, 0)
            self.assertEqual(target.read_bytes(), b"previous")
            subprocess.run(command, input=b"value\n", check=True)
            self.assertEqual(target.read_bytes(), b"value\n")
            if os.name == "posix":
                self.assertEqual(target.stat().st_mode & 0o777, 0o600)
