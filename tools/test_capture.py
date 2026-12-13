#!/usr/bin/env python3
"""Exercise the real capture command with disposable output."""
import pathlib
import subprocess
import sys
import tempfile
import unittest


CAPTURE = pathlib.Path(__file__).resolve().with_name("capture.py")


class CaptureTests(unittest.TestCase):
    def test_spawn_failure_preserves_existing_evidence(self):
        with tempfile.TemporaryDirectory() as root:
            directory = pathlib.Path(root)
            receipt = directory / "receipt.log"
            receipt.write_bytes(b"prior captured output\n")
            result = subprocess.run(
                [sys.executable, str(CAPTURE), str(receipt), str(directory / "missing-runner")],
                capture_output=True,
                timeout=5,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(receipt.read_bytes(), b"prior captured output\n")

    def test_launched_child_replaces_old_receipt_and_keeps_its_status(self):
        with tempfile.TemporaryDirectory() as root:
            receipt = pathlib.Path(root) / "receipt.log"
            receipt.write_bytes(b"stale output that must not remain\n")
            result = subprocess.run(
                [sys.executable, str(CAPTURE), str(receipt), sys.executable, "-c",
                 "import sys; print('new', flush=True); print('failure', file=sys.stderr); sys.exit(4)"],
                capture_output=True,
                timeout=5,
            )
            self.assertEqual(result.returncode, 4)
            self.assertEqual(result.stdout, b"new\nfailure\n")
            self.assertEqual(receipt.read_bytes(), result.stdout)


if __name__ == "__main__":
    unittest.main()
