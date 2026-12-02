"""Exercise the shipped Simulation process under a real SIGKILL of its Swift owner."""

from contextlib import closing
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import tempfile


def check(executable, directory, mode):
    pid_file = directory / (mode + ".pid")
    args = [executable, "--lifetime-worker", mode, str(pid_file)]
    with closing(select.kqueue()) as queue, subprocess.Popen(args, stdout=subprocess.PIPE) as owner:
        fixture_pid = None
        registered = False
        exited = False
        try:
            readable, _, _ = select.select([owner.stdout], [], [], 6)
            line = owner.stdout.readline() if readable else b""
            prefix, pid = line.strip().split() if line else (None, None)
            assert prefix == b"ready", (mode, line)
            fixture_pid = int(pid)
            assert os.getpgid(fixture_pid) == fixture_pid, (mode, fixture_pid)
            event = select.kevent(fixture_pid, filter=select.KQ_FILTER_PROC,
                                  flags=select.KQ_EV_ADD | select.KQ_EV_ONESHOT,
                                  fflags=select.KQ_NOTE_EXIT)
            queue.control([event], 0, 0)
            registered = True
            owner.kill()
            assert owner.wait(timeout=3) == -signal.SIGKILL
            # Register before SIGKILL so even a fast exit is captured without PID polling.
            exited = any(item.ident == fixture_pid and item.fflags & select.KQ_NOTE_EXIT
                         for item in queue.control(None, 1, 0.8))
            assert exited, "%s fixture survived abrupt supervisor exit" % mode
        finally:
            if owner.poll() is None:
                owner.terminate()
            if registered and not exited and not queue.control(None, 1, 0):
                # Cleanup also permits running the negative control against the older fixture.
                try:
                    os.kill(fixture_pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                assert queue.control(None, 1, 3), "fixture failed to exit during test cleanup"
            owner.wait(timeout=6)


def main():
    executable = str(Path(sys.argv[1]).resolve())
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        failures = []
        for mode in ("starting", "running"):
            try:
                check(executable, directory, mode)
                print("PASS abrupt supervisor termination during " + mode, flush=True)
            except AssertionError as error:
                failures.append(str(error))
                print("FAIL " + str(error), flush=True)
        subprocess.run([executable, "--lifetime-worker", "recovery", str(directory / "recovery.pid")],
                       check=True, timeout=8)
        print("PASS new session after abrupt supervisor loss", flush=True)
        return bool(failures)


if __name__ == "__main__":
    sys.exit(main())
