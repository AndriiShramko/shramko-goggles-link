"""Child process for test_midstart_cleanup: the real backend entry point (gl_backend.main with
--watch-parent, the real parent watch, the real SIGINT and the real interrupt shield) around a fake
deploy that blocks part-way. No USB, no adb, no goggles: every upstream call is a fake from fakes.py.

    python midstart_child.py LOCK_NAME after_write|before_write|clean_start

The test closes our stdin while the fake deploy is blocked, as the app's pipe closes when the app dies
in the middle of a start. A fake that was never interrupted gives up after DEPLOY_LIMIT_S, so a broken
parent watch fails the test instead of hanging it. A clean_start child is never interrupted: its deploy
and sender return at once, so it runs a whole start (guard, parent watch, session, owed restore) to its
normal end on the same lock name — the second, independent app after the first one died."""
import dataclasses
import json
import os
import signal
import sys
import time
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fakes  # noqa: E402,F401  (puts the backend and orchestrator/ on the path)
from fakes import FakeAdb, FakeGoggles, make_deps  # noqa: E402

import gl_backend  # noqa: E402
import gl_events  # noqa: E402
import gl_session  # noqa: E402
import instance_guard  # noqa: E402

DEPLOY_LIMIT_S = 10.0


def main(lock_name, stage):
    session = {}
    deps, calls, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)], run_results=[{}], session=session)
    deps = dataclasses.replace(deps, shield=gl_session.ignore_interrupts)      # the real shield

    def blocked_deploy(adb, log=print, warn=None):
        calls.append('deploy')
        if stage == 'clean_start':                  # the second app: nothing blocks, the start completes
            session['selinux_wrote'] = session['receiver_started'] = True
            return
        if stage == 'after_write':
            session['selinux_wrote'] = True         # what the real deploy owes back from here on
        log('fixture: deploy blocked (%s)' % stage)
        end = time.monotonic() + DEPLOY_LIMIT_S
        while time.monotonic() < end:
            time.sleep(0.02)
        raise RuntimeError('fixture: deploy was never interrupted')

    def stop_receiver(adb, log=print, warn=None):
        calls.append('stop_receiver')
        os.kill(os.getpid(), signal.SIGINT)         # a second interrupt in the middle of the restore
        time.sleep(0.2)
        session['receiver_started'] = session['selinux_wrote'] = False
        log('fixture: restore complete')

    deps.deploy.deploy = blocked_deploy
    deps.deploy.stop_receiver = stop_receiver

    def dispatch(args, events):
        guard = instance_guard.acquire(name=lock_name)
        if guard is None:
            raise gl_session.Fatal('second_copy', 'fixture lock held')
        try:
            gl_session.run_stream(deps, FakeAdb(), gl_session.StreamOptions(source='test'), events)
        finally:
            events.log('fixture: calls=%s session=%s' % (json.dumps(calls), json.dumps(session, sort_keys=True)))

    with mock.patch.object(gl_backend, 'dispatch', dispatch):
        return gl_backend.main(['--watch-parent', 'run', '--source', 'test'], events=gl_events.Emitter())


if __name__ == '__main__':
    sys.exit(main(sys.argv[1], sys.argv[2]))
