#!/usr/bin/env python3
"""Preserve test output without losing the child process's exit status."""
import os
import pathlib
import stat
import subprocess
import sys

if len(sys.argv) < 3:
    print("usage: capture.py RECEIPT COMMAND [ARG ...]", file=sys.stderr)
    raise SystemExit(2)

path = pathlib.Path(sys.argv[1])
# Open without truncating: a failed launch must leave the prior receipt intact.
# Track whether this invocation created the receipt so it cannot leave a false
# empty result when there was no previous capture.
created = False
try:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if not stat.S_ISREG(path.stat().st_mode):
            raise OSError("receipt must be a regular file")
    except FileNotFoundError:
        pass
    try:
        output = path.open('xb')
        created = True
    except FileExistsError:
        output = path.open('ab')
except OSError as error:
    print(f"cannot open capture receipt: {error}", file=sys.stderr)
    raise SystemExit(1) from None
with output:
    try:
        process = subprocess.Popen(sys.argv[2:], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except OSError as error:
        if created:
            path.unlink(missing_ok=True)
        print(f"cannot start capture command: {error}", file=sys.stderr)
        raise SystemExit(127 if isinstance(error, FileNotFoundError) else 126) from None
    output.truncate(0)
    mirror = True
    for chunk in iter(lambda: process.stdout.read1(65536), b''):
        output.write(chunk)
        output.flush()
        if mirror:
            try:
                sys.stdout.buffer.write(chunk)
                sys.stdout.buffer.flush()
            except OSError:
                # The console mirror may close or fail independently. Record every byte
                # and use the test process's own status. Redirect the descriptor
                # so Python's final flush cannot replace the intended status.
                with open(os.devnull, 'wb') as sink:
                    os.dup2(sink.fileno(), sys.stdout.fileno())
                mirror = False
    status = process.wait()
    # subprocess uses a negative signal number; the shell expects 128 + signal.
    raise SystemExit(128 - status if status < 0 else status)
