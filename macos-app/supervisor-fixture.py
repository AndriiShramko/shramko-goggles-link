"""Device-free subprocesses for the Swift supervisor smoke harness."""

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time


def event(kind, **fields):
    print(json.dumps(dict(event=kind, **fields)), flush=True)


def wait_forever():
    while True:
        time.sleep(1)


def main():
    mode, pid_path = sys.argv[1:3]
    if mode == "descendant":
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        Path(pid_path).write_text(str(os.getpid()))
        wait_forever()

    pids = [os.getpid()]
    if mode in {"orphan", "unresponsive"}:
        child_path = pid_path + ".child"
        child = subprocess.Popen([sys.executable, __file__, "descendant", child_path])
        deadline = time.monotonic() + 2
        while not Path(child_path).exists():
            if time.monotonic() >= deadline or child.poll() is not None:
                child.kill()
                child.wait()
                raise RuntimeError("descendant did not start")
            time.sleep(0.01)
        pids.append(child.pid)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)

    if mode == "startup-timeout":
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    Path(pid_path).write_text(" ".join(map(str, pids)))
    if mode in {"slow-start", "startup-timeout"}:
        wait_forever()

    # Emit a real line split across writes followed by malformed and oversized input.
    print('{"event":"en', end="", flush=True)
    time.sleep(0.02)
    print('coder","encode_fps":60,"elapsed_seconds":0.1}', flush=True)
    print("{bad json}", flush=True)
    print("x" * 9000, flush=True)

    if mode == "orphan":
        os._exit(7)
    if mode == "crash":
        os.kill(os.getpid(), signal.SIGKILL)
    if mode == "disconnect":
        event("disconnected", message="Fixture receiver disconnected.")
        wait_forever()
    if mode == "unexpected-success":
        return
    if mode == "complete":
        event("session_average", average_mbps=2.5, frame_reports=20)
        event("sender_complete", sent=20, frame_reports=20)
        for index in range(600):
            print(f"diagnostic {index} " + "d" * 1000)
        print("trailing diagnostic", end="", flush=True)
        return
    wait_forever()


if __name__ == "__main__":
    main()
