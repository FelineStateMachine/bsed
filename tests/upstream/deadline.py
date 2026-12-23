"""Bound an Automake test script, including its subprocesses."""
import os
import signal
import subprocess
import sys

with subprocess.Popen(sys.argv[1:], start_new_session=True) as process:
    try:
        rc = process.wait(timeout=35)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        print('BSED: test group timed out', file=sys.stderr)
        rc = 99
sys.exit(rc if rc >= 0 else 128 - rc)
