"""Run a child session and clean up only processes created in that session."""

import os
import signal
import subprocess
from contextlib import contextmanager


@contextmanager
def owned_process(command, **kwargs):
    process = subprocess.Popen(command, start_new_session=True, **kwargs)
    old_handlers = {}

    def interrupted(signum, frame):
        raise SystemExit(128 + signum)

    try:
        for signum in (signal.SIGINT, signal.SIGTERM):
            old_handlers[signum] = signal.signal(signum, interrupted)
        yield process
    finally:
        # This session was created by this launcher; never discover groups via ports or names.
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
        finally:
            # Reap remaining workers even when the group leader exited first.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            for signum, handler in old_handlers.items():
                signal.signal(signum, handler)


def run_process(command, **kwargs):
    with owned_process(command, **kwargs) as process:
        return process.wait()
