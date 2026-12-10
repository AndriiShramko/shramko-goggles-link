"""The app dies (or Stop is pressed) in the middle of a start: what is set back, and can the next start begin.

Simulated only: fakes stand in for USB, adb, the deploy and the stop (see fakes.py); nothing here talks to
goggles. The in-process tests follow each interruption point of a start; the child-process test runs the
real entry point and closes its stdin while the fake deploy is blocked, as when the app is killed."""
import json
import os
import select
import subprocess
import sys
import time
import unittest
import uuid
from pathlib import Path

import fakes
from fakes import FakeAdb, FakeGoggles, Recorder, make_deps

import gl_session
import instance_guard
from gl_session import StreamOptions

HERE = Path(__file__).resolve().parent


def deploy_that_is_interrupted(calls, session, wrote):
    """A deploy that has already changed `wrote` on the goggles when the interrupt arrives."""
    def deploy(adb, log=print, warn=None):
        calls.append('deploy')
        session.update(wrote)
        raise KeyboardInterrupt
    return deploy


class InterruptedStart(unittest.TestCase):
    def interrupted_deploy(self, wrote):
        session = {}
        deps, calls, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)], run_results=[{}], session=session)
        deps.deploy.deploy = deploy_that_is_interrupted(calls, session, wrote)
        rec = Recorder()
        with self.assertRaises(KeyboardInterrupt):
            gl_session.run_stream(deps, FakeAdb(), StreamOptions(), rec.emitter)
        return deps, session, calls, rec

    def test_every_owed_restore_runs_when_the_start_is_cut_during_the_deploy(self):
        for wrote in ({'selinux_wrote': True},
                      {'selinux_wrote': True, 'receiver_started': True},
                      {'unrestorable': True}):
            with self.subTest(wrote=wrote):
                _, session, calls, rec = self.interrupted_deploy(wrote)

                self.assertEqual(calls.count('stop_receiver'), 1)
                self.assertLess(calls.index('shield'), calls.index('stop_receiver'))
                self.assertNotIn('run', calls)                  # no picture after an interrupted start
                self.assertEqual(rec.states(), ['deploying', 'stopping', 'stopped'])
                self.assertFalse(session.get('selinux_wrote') or session.get('receiver_started'))

    def test_a_deploy_cut_before_it_wrote_anything_sends_no_stop(self):
        _, _, calls, rec = self.interrupted_deploy({})

        self.assertNotIn('stop_receiver', calls)
        self.assertEqual(rec.states(), ['deploying', 'stopped'])

    def test_a_start_cut_while_waiting_for_the_goggles_deploys_and_stops_nothing(self):
        deps, calls, _ = make_deps(open_results=[fakes.NotConnected(), KeyboardInterrupt()], run_results=[{}])
        rec = Recorder()

        with self.assertRaises(KeyboardInterrupt):
            gl_session.run_stream(deps, FakeAdb(), StreamOptions(), rec.emitter)

        self.assertEqual([calls.count(c) for c in ('deploy', 'run', 'stop_receiver')], [0, 0, 0])
        self.assertEqual(rec.states(), ['waiting_usb', 'stopped'])

    def test_the_next_start_after_an_interrupted_one_runs_normally(self):
        deps, session, calls, _ = self.interrupted_deploy({'selinux_wrote': True, 'receiver_started': True})
        deps.deploy.deploy = lambda adb, log=print, warn=None: calls.append('deploy')
        del calls[:]
        rec = Recorder()

        gl_session.run_stream(deps, FakeAdb(), StreamOptions(), rec.emitter)

        self.assertEqual(calls, ['parse_args', 'open', 'deploy', 'reset_stats_progress', 'run', 'shield'])
        self.assertEqual(rec.states(), ['deploying', 'starting_stream', 'stopped'])


@unittest.skipIf(os.name == 'nt', 'the parent watch and SIGINT are the macOS app path')
class AppDiesInTheMiddleOfAStart(unittest.TestCase):
    """A real child process: the backend's own main(), parent watch, SIGINT and shield; fake deploy."""
    TIMEOUT_S = 20.0

    def setUp(self):
        self.lock_name = 'shramko-midstart-test-%s' % uuid.uuid4().hex
        self.addCleanup(self.remove_lock_file)

    def remove_lock_file(self):
        try:
            os.remove(instance_guard.lock_path(self.lock_name))
        except FileNotFoundError:
            pass

    def run_child(self, stage):
        child = subprocess.Popen([sys.executable, str(HERE / 'midstart_child.py'), self.lock_name, stage],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 bufsize=0)       # unbuffered: select() must not miss a line already read
        events = []
        try:
            deadline = time.monotonic() + self.TIMEOUT_S
            while not any('fixture: deploy blocked' in e.get('text', '') for e in events):
                left = deadline - time.monotonic()
                self.assertGreater(left, 0, 'the fixture never reached the deploy: %r' % events)
                if select.select([child.stdout], [], [], left)[0]:
                    line = child.stdout.readline()
                    self.assertTrue(line, 'the fixture ended before the deploy: %r' % events)
                    events.append(json.loads(line))
            self.assertIsNone(instance_guard.acquire(name=self.lock_name))    # the running start holds it
            child.stdin.close()                       # the app is gone: its end of the pipe closes
            code = child.wait(timeout=self.TIMEOUT_S)
            events += [json.loads(line) for line in child.stdout.read().splitlines()]
            return code, events, child.stderr.read().decode()
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
            for pipe in (child.stdin, child.stdout, child.stderr):
                pipe.close()

    def test_the_owed_restore_completes_and_the_next_start_can_begin(self):
        code, events, stderr = self.run_child('after_write')
        texts = [e.get('text', '') for e in events if e['event'] == 'log']
        states = [e['state'] for e in events if e['event'] == 'state']

        self.assertEqual((code, stderr), (0, ''))
        self.assertEqual(states, ['starting', 'deploying', 'stopping', 'stopped'])
        self.assertIn('fixture: restore complete', texts)   # the second SIGINT in the restore did not cut it
        self.assertIn('Stopped.', texts)
        final = [t for t in texts if t.startswith('fixture: calls=')]
        self.assertEqual(len(final), 1)
        self.assertIn('"stop_receiver"', final[0])
        self.assertNotIn('"run"', final[0])
        self.assertIn('"receiver_started": false, "selinux_wrote": false', final[0])
        self.assertEqual([e['code'] for e in events if e['event'] == 'error'], [])
        self.assertEqual(events[-1], {'v': 1, 'event': 'exit', 'code': 0})
        guard = instance_guard.acquire(name=self.lock_name)  # the one-copy guard went with the process
        self.assertIsNotNone(guard)
        guard.release()

    def test_a_start_cut_before_any_write_ends_without_a_stop(self):
        code, events, stderr = self.run_child('before_write')
        texts = [e.get('text', '') for e in events if e['event'] == 'log']

        self.assertEqual((code, stderr), (0, ''))
        self.assertEqual([e['state'] for e in events if e['event'] == 'state'], ['starting', 'deploying', 'stopped'])
        self.assertNotIn('fixture: restore complete', texts)
        self.assertEqual(events[-1], {'v': 1, 'event': 'exit', 'code': 0})


if __name__ == '__main__':
    unittest.main()
