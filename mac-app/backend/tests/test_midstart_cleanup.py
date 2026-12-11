"""The app dies (or Stop is pressed) in the middle of a start: what is set back, and can the next start begin.

Simulated only: fakes stand in for USB, adb, the deploy and the stop (see fakes.py); nothing here talks to
goggles. The in-process tests follow each interruption point of a start; the child-process tests run the
real entry point and close its stdin while the fake deploy is blocked, as when the app is killed, and a
second, independent child then runs a whole start on the same lock name — so "the next start can begin"
is shown by a fresh backend process (guard, parent watch, session), not only by re-acquiring the guard
in-process. The two interrupt shields (run_stream's finally and make_stop_once) are covered jointly on
the run_stream-exit path and each on its own only where its responsibility is distinct; see the tests'
docstrings for exactly what each claim establishes."""
import dataclasses
import json
import os
import select
import signal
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

    @unittest.skipIf(os.name == 'nt', 'self-SIGINT is TerminateProcess on Windows, not this path')
    def test_a_sender_started_stop_survives_a_second_interrupt_by_itself(self):
        """The inner shield's own responsibility (gl_session.make_stop_once): the sender calls
        args.on_stop mid-stream — the Stop button — where run_stream's finally, the outer shield, has
        not run yet. A second SIGINT in the middle of that restore must not cut it.

        The real signal handling runs here (deps.shield is gl_session.ignore_interrupts, not the
        recording fake): a real SIG_IGN guards stop_receiver. On the run_stream-exit path the outer
        shield runs first and makes the inner one redundant — removing only the inner shield there is
        undetected by design of the layering — so this test covers only the site the outer shield
        cannot reach; the two sites are covered jointly on the exit path (see CORRECTIONS.md)."""
        session = {}
        deps, calls, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)], run_results=[{}], session=session)
        deps = dataclasses.replace(deps, shield=gl_session.ignore_interrupts)   # the real shield
        previous = signal.signal(signal.SIGINT, signal.default_int_handler)     # what gl_backend.main installs
        self.addCleanup(signal.signal, signal.SIGINT, previous)                 # hand it back to the suite

        def deploy(adb, log=print, warn=None):
            calls.append('deploy')
            session['selinux_wrote'] = session['receiver_started'] = True       # a receiver is up when Stop is pressed

        def stop_receiver(adb, log=print, warn=None):
            calls.append('stop_receiver')
            os.kill(os.getpid(), signal.SIGINT)             # a second interrupt in the middle of the restore
            time.sleep(0.05)
            session['receiver_started'] = session['selinux_wrote'] = False
            log('fixture: restore complete')

        def sender_runs(args, log=None):
            calls.append('run')
            args.on_stop()                                  # the sender's own Stop: only the inner shield is in scope
            return None

        deps.deploy.deploy = deploy
        deps.deploy.stop_receiver = stop_receiver
        deps.eyepiece_pc.run = sender_runs
        rec = Recorder()

        try:
            gl_session.run_stream(deps, FakeAdb(), StreamOptions(), rec.emitter)
        except KeyboardInterrupt:
            self.fail('the second interrupt cut a sender-started stop: the inner shield was not in place')

        self.assertEqual(calls.count('stop_receiver'), 1)   # a stop cut and retried by the finally would be 2
        self.assertEqual(rec.states(), ['deploying', 'starting_stream', 'stopping', 'stopped'])
        self.assertIn('fixture: restore complete', [e.get('text') for e in rec.of('log')])
        self.assertFalse(session.get('receiver_started') or session.get('selinux_wrote'))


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

    def run_child(self, stage, close_stdin_on_deploy=True):
        """One child on self.lock_name. With close_stdin_on_deploy the run is watched until the fake
        deploy blocks, the guard is checked to be held, then stdin is closed (the app is gone); a
        clean_start child is never interrupted and simply runs to its own end with stdin kept open."""
        child = subprocess.Popen([sys.executable, str(HERE / 'midstart_child.py'), self.lock_name, stage],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 bufsize=0)       # unbuffered: select() must not miss a line already read
        events = []
        try:
            deadline = time.monotonic() + self.TIMEOUT_S
            if close_stdin_on_deploy:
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

    def test_a_second_backend_child_starts_after_the_interrupted_one(self):
        """Subsequent startup as a second independent process: the first child is cut mid-start and
        finishes its owed cleanup, then a fresh child runs the backend's main() again — its own guard,
        parent watch and session — on the same lock name. Exit 0 with 'run' in its calls proves the
        first child's guard went with it (a held lock fails dispatch as second_copy, exit 3) and that
        a full start runs to its normal end afterwards. No device: the deploy and stop are fakes."""
        code1, events1, stderr1 = self.run_child('after_write')
        texts1 = [e.get('text', '') for e in events1 if e['event'] == 'log']
        self.assertEqual((code1, stderr1), (0, ''))
        self.assertIn('fixture: restore complete', texts1)     # the first child's cleanup finished

        code2, events2, stderr2 = self.run_child('clean_start', close_stdin_on_deploy=False)
        texts2 = [e.get('text', '') for e in events2 if e['event'] == 'log']
        states2 = [e['state'] for e in events2 if e['event'] == 'state']

        self.assertEqual((code2, stderr2), (0, ''))
        self.assertEqual(states2, ['starting', 'deploying', 'starting_stream', 'stopping', 'stopped'])
        self.assertIn('fixture: restore complete', texts2)     # its own owed restore ran, shielded
        final2 = [t for t in texts2 if t.startswith('fixture: calls=')]
        self.assertEqual(len(final2), 1)
        self.assertIn('"run"', final2[0])                      # the second start reached the picture
        self.assertIn('"stop_receiver"', final2[0])
        self.assertIn('"receiver_started": false, "selinux_wrote": false', final2[0])
        self.assertEqual([e['code'] for e in events2 if e['event'] == 'error'], [])
        self.assertEqual(events2[-1], {'v': 1, 'event': 'exit', 'code': 0})
        guard = instance_guard.acquire(name=self.lock_name)   # the second child's guard went with it too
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
