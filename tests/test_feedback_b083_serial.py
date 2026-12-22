"""B-083 (1.8.4): a report never carries a DJI device's serial in its USB name <model prefix>-<serial>.

1.8.2/1.8.3 left `e3t-<14 chars>` (the Integra, and a Goggles 3 in its charger boot) in plain text in three spots of a
report: run.argv (`--goggles`, the window's selected row), the run log's "window session" line (gui/stream.py
OPTIONS_LINE) and the "bridge path: device" line (orchestrator/bridge_goggles2.py), seen on the Integra and the
Goggles 2 paths. The serials here are synthetic, with the shape of real ones.
"""
import json

import feedback as fb

SALT = b'fixed-test-salt-'
SERIALS = ('8QXRJ4C0021TKM', '4LPWG7B00152HV', '1581F5FAA2')
INTEGRA = 'e3t-8QXRJ4C0021TKM'
GOGGLES2 = 'DJI Goggles 2-4LPWG7B00152HV'


def ctx():
    return fb.Ctx(users=fb._names(('Pylvon',)), hosts=fb._names(('SYNTH-PC01',)), homes=(), salt=SALT)


def leaks(text):
    return [s for s in SERIALS if s in text]


def test_argv_goggles_value_masked_both_spellings():
    c = ctx()
    for argv in (['--goggles', INTEGRA, '--experimental-bridge'], ['--goggles=%s' % INTEGRA],
                 ['--goggles', 'e3t-1581F5FAA2'], ['--goggles', GOGGLES2]):
        out = fb.sanitise_argv(argv, c)
        assert not leaks(' '.join(out)), out
        assert any('-h:' in a for a in out), out          # the prefix stays, the serial is a salted hash
    assert fb.sanitise_argv(['--goggles', INTEGRA], c)[1].startswith('e3t-h:')


def test_window_session_line_masked():
    line = 'window session: 2; options: --goggles %s --experimental-bridge --cli' % INTEGRA
    out = fb.sanitise(line, ctx())
    assert not leaks(out), out
    assert out.startswith('window session: 2; options: --goggles e3t-h:') and out.endswith('--experimental-bridge --cli')


def test_bridge_path_device_lines_masked_integra_and_goggles2():
    for name, serial in ((INTEGRA, SERIALS[0]), (GOGGLES2, SERIALS[1])):
        line = ('bridge path: device %s (USB\\VID_2CA3&PID_001F\\%s) port 1-4; goggles-bridge 3ef20ed0 at '
                'C:\\Program Files\\Shramko Goggles Link\\goggles-bridge; settings fps=60; log x.log' % (name, serial))
        out = fb.sanitise(line, ctx())
        assert not leaks(out), out
        assert 'bridge path: device ' in out and 'port 1-4' in out


def test_whole_report_has_no_serial(tmp_path):
    log = tmp_path / 'run-20261220-153000.log'
    log.write_text('\n'.join((
        '15:30:00 window session: 1; options: --goggles %s' % INTEGRA,
        '15:30:02 bridge path: device %s (USB\\VID_2CA3&PID_001F\\%s) port 1-4; settings x' % (INTEGRA, SERIALS[0]),
        '15:30:03 bridge path: device %s (USB\\VID_2CA3&PID_0020\\%s) port 2-1; settings x' % (GOGGLES2, SERIALS[1]),
        'Problem: the goggles did not answer (%s)' % INTEGRA)), encoding='utf-8')
    b = fb.collect(log, 'user', release='1.8.4', argv=['--goggles', INTEGRA], ctx=ctx(),
                   goggles={INTEGRA: {'bus_name': INTEGRA}, 'bus_name': GOGGLES2})
    blob = json.dumps(b.groups, ensure_ascii=False) + b.problem
    assert not leaks(blob), leaks(blob)


def test_not_a_serial_stays():
    c = ctx()
    for keep in ('run-20261220-153000.log', 'A-20261220-0001', 'x86-64', 'UTF-8', 'goggles-bridge 3ef20ed0',
                 '{4D36E972-E325-11CE-BFC1-08002BE10318}', 'port 1-4', 'version 1.8.4-rc1'):
        assert fb.sanitise(keep, c) == keep, keep
