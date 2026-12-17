"""171 coexist (rule L, docs/wip/train-plan/171-analog-coexist.md): the macOS backend never takes the analog lock L, so on
goggles with tinkerglass' Analog FPV deploy's coexist_gate refuses B6n before any write. gl_session._deploy and
run_uninstall end the session with that refusal's own text (code 'tinkerglass'), never "Setting up ... failed", and it
is never retried. With fakes (no goggles needed)."""
import unittest
from types import SimpleNamespace

import fakes
from fakes import FakeAdb, FakeGoggles, Recorder, make_deps

import deploy_goggles3 as dg
import gl_session
import tg_coexist as tc
from gl_session import Fatal, StreamOptions

T1_ONLY = 't1=1\nt1dir=1\ntg_check=done\n'      # tinkerglass installed (the gate decides B6n before the rest)


class TgShell(FakeAdb):
    """adb whose goggles have tinkerglass installed; records every shell command."""

    def __init__(self):
        super().__init__()
        self.calls = []

    def shell(self, cmd, timeout=60):
        self.calls.append(cmd)
        return T1_ONLY if cmd.startswith('D=/data/tinkerglass;') else ''


def gate_deps(adb, **kw):
    """make_deps whose deploy and uninstall run the real coexist_gate (the step of deploy_goggles3 that refuses)."""
    deps, calls, slept = make_deps(open_results=[FakeGoggles(adb_mode=True)], **kw)
    deps.deploy.TgRefused = tc.TgRefused

    def gate(*_a, kind='deploy', **_k):
        calls.append(kind)
        dg.coexist_gate(adb, log=lambda s: None, wd_sha='a' * 64, kind=kind)
    deps.deploy.deploy = gate
    deps.deploy.uninstall = lambda *a, **k: gate(*a, kind='uninstall', **k)
    return deps, calls


class MacHoldsNoAnalogLock(unittest.TestCase):
    def setUp(self):
        self.held = tc.LOCK.held
        tc.LOCK.held = False                 # the backend process never takes lock L
        self.session = dict(dg.SESSION)

    def tearDown(self):
        tc.LOCK.held = self.held
        dg.SESSION.clear()
        dg.SESSION.update(self.session)

    def test_stream_on_tinkerglass_goggles_ends_with_b6n_and_zero_writes(self):
        adb = TgShell()
        deps, calls = gate_deps(adb)
        rec = Recorder()
        with self.assertRaises(Fatal) as ctx:
            gl_session.run_stream(deps, adb, StreamOptions(), rec.emitter)
        self.assertEqual((ctx.exception.code, str(ctx.exception)), ('tinkerglass', tc.TEXTS['B6n']))
        self.assertEqual(calls.count('deploy'), 1)                       # never retried
        self.assertNotIn('stop_receiver', calls)                         # nothing of this session to stop
        self.assertEqual(len(adb.calls), 1)
        self.assertTrue(adb.calls[0].startswith('D=/data/tinkerglass;'))  # the one read; nothing written

    def test_uninstall_on_tinkerglass_goggles_ends_with_b6n(self):
        adb = TgShell()
        deps, calls = gate_deps(adb)
        with self.assertRaises(Fatal) as ctx:
            gl_session.run_uninstall(deps, adb, Recorder().emitter)
        self.assertEqual((ctx.exception.code, str(ctx.exception)), ('tinkerglass', tc.TEXTS['B6n_u']))
        self.assertNotIn('PC screen', str(ctx.exception))                # uninstall never says the screen did not start
        self.assertEqual((calls.count('uninstall'), len(adb.calls)), (1, 1))

    def test_a_tinkerglass_refusal_is_not_called_a_setup_failure(self):
        deps, calls, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)],
                                   deploy_results=[tc.refusal('B6n')])
        deps.deploy.TgRefused = tc.TgRefused
        with self.assertRaises(Fatal) as ctx:
            gl_session.run_stream(deps, fakes.FakeAdb(), StreamOptions(), Recorder().emitter)
        self.assertEqual(ctx.exception.code, 'tinkerglass')
        self.assertNotIn('failed', str(ctx.exception))

    def test_without_tinkerglass_the_gate_lets_the_session_through(self):
        adb = TgShell()
        adb.shell = lambda cmd, timeout=60: (adb.calls.append(cmd), 't1=0\nt1dir=0\ntg_check=done\n')[1]
        deps, calls = gate_deps(adb)
        deps.eyepiece_pc.run = lambda *a, **k: SimpleNamespace()
        gl_session.run_stream(deps, adb, StreamOptions(), Recorder().emitter)
        self.assertEqual(calls.count('deploy'), 1)


if __name__ == '__main__':
    unittest.main()
