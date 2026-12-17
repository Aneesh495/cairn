#!/usr/bin/env python3
"""Preserve test output without losing the child process's exit status."""
import os
import pathlib
import subprocess
import sys
path = pathlib.Path(sys.argv[1])
path.parent.mkdir(parents=True, exist_ok=True)
# Open without truncating: a failed launch must leave the prior receipt intact.
with path.open('ab') as output:
    process = subprocess.Popen(sys.argv[2:], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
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
