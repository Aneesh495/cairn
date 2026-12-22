#!/usr/bin/env python3
"""Exercise the real capture command with disposable output."""
import pathlib
import select
import subprocess
import sys
import tempfile
import unittest


CAPTURE = pathlib.Path(__file__).resolve().with_name("capture.py")


class CaptureTests(unittest.TestCase):
    def test_receipt_setup_error_does_not_launch_the_child(self):
        with tempfile.TemporaryDirectory() as root:
            directory = pathlib.Path(root)
            sentinel = directory / "child-ran"
            blocked_parent = directory / "not-a-folder"
            blocked_parent.write_bytes(b"keep")
            for receipt in (directory, blocked_parent / "receipt.log"):
                with self.subTest(receipt=receipt):
                    result = subprocess.run(
                        [sys.executable, str(CAPTURE), str(receipt), sys.executable, "-c",
                         "import pathlib, sys; pathlib.Path(sys.argv[1]).touch()", str(sentinel)],
                        capture_output=True, timeout=5,
                    )
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(b"cannot open capture receipt", result.stderr)
                    self.assertNotIn(b"Traceback", result.stderr)
                    self.assertFalse(sentinel.exists())
            self.assertEqual(blocked_parent.read_bytes(), b"keep")

    @unittest.skipUnless(pathlib.Path("/dev/null").exists(), "requires /dev/null")
    def test_capture_rejects_non_regular_receipt_before_launch(self):
        with tempfile.TemporaryDirectory() as root:
            sentinel = pathlib.Path(root) / "child-ran"
            result = subprocess.run(
                [sys.executable, str(CAPTURE), "/dev/null", sys.executable, "-c",
                 "import pathlib, sys; pathlib.Path(sys.argv[1]).touch()", str(sentinel)],
                capture_output=True, timeout=5,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn(b"receipt must be a regular file", result.stderr)
            self.assertNotIn(b"Traceback", result.stderr)
            self.assertFalse(sentinel.exists())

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
            self.assertEqual(result.returncode, 127, result.stderr)
            self.assertIn(b"cannot start capture command", result.stderr)
            self.assertNotIn(b"Traceback", result.stderr)
            self.assertEqual(receipt.read_bytes(), b"prior captured output\n")

    def test_spawn_failure_leaves_missing_receipt_absent(self):
        with tempfile.TemporaryDirectory() as root:
            directory = pathlib.Path(root)
            receipt = directory / "receipt.log"
            result = subprocess.run(
                [sys.executable, str(CAPTURE), str(receipt), str(directory / "missing-runner")],
                capture_output=True,
                timeout=5,
            )
            self.assertEqual(result.returncode, 127, result.stderr)
            self.assertFalse(receipt.exists(), "a failed spawn is not a captured test result")

    def test_missing_command_does_not_create_an_empty_receipt(self):
        with tempfile.TemporaryDirectory() as root:
            receipt = pathlib.Path(root) / "receipt.log"
            result = subprocess.run(
                [sys.executable, str(CAPTURE), str(receipt)], capture_output=True, timeout=5,
            )
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn(b"usage:", result.stderr)
            self.assertNotIn(b"Traceback", result.stderr)
            self.assertFalse(receipt.exists())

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


    @unittest.skipUnless(pathlib.Path("/dev/full").exists(), "requires /dev/full")
    def test_unwritable_console_does_not_cut_off_evidence_or_replace_child_status(self):
        with tempfile.TemporaryDirectory() as root, open("/dev/full", "wb") as console:
            receipt = pathlib.Path(root) / "receipt.log"
            # Exceed one read chunk so a mirror failure can interrupt capture.
            payload = b"x" * 131072
            result = subprocess.run(
                [sys.executable, str(CAPTURE), str(receipt), sys.executable, "-c",
                 "import sys; sys.stdout.buffer.write(b'x' * 131072); sys.exit(4)"],
                stdout=console, stderr=subprocess.PIPE, timeout=5,
            )
            self.assertEqual(result.returncode, 4, result.stderr)
            self.assertEqual(receipt.read_bytes(), payload)


    def test_partial_line_reaches_console_and_receipt_before_child_exits(self):
        with tempfile.TemporaryDirectory() as root:
            receipt = pathlib.Path(root) / "receipt.log"
            script = (
                "import pathlib, sys, time; "
                "stop = pathlib.Path(sys.argv[1]); "
                "sys.stdout.buffer.write(b'working...'); sys.stdout.buffer.flush(); "
                "exec('while not stop.exists(): time.sleep(0.01)'); print('done')"
            )
            stop = pathlib.Path(root) / "stop"
            with subprocess.Popen(
                [sys.executable, str(CAPTURE), str(receipt), sys.executable, "-c", script, str(stop)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            ) as process:
                try:
                    readable, _, _ = select.select([process.stdout], [], [], 2)
                    self.assertTrue(readable, "partial progress was buffered until newline or exit")
                    prefix = process.stdout.read(len(b"working..."))
                    self.assertEqual(prefix, b"working...")
                    self.assertEqual(receipt.read_bytes(), prefix)
                finally:
                    stop.touch()
                    try:
                        remainder, errors = process.communicate(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.communicate()
                        raise
                self.assertEqual(process.returncode, 0, errors)
                self.assertEqual(receipt.read_bytes(), prefix + remainder)
                self.assertEqual(prefix + remainder, b"working...done\n")


if __name__ == "__main__":
    unittest.main()
