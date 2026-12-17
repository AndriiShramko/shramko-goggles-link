"""FAKE analog_cli.py, for the Goggles Link tests only. It speaks the menu-cli/1 shape of the analog contract
(docs/goggles-link-contract.md, v0.5.1) and never runs adb, never touches USB and never uses the network: the goggles
are a JSON file.

    python -X utf8 -I analog_cli.py <verb> --json [--accept-risk] [--adb X] [--out RUN_DIR] [--lock F]
        [--expect-device S] [--expect-incremental B] [--label L] [--no-service-mode]

Last stdout line: one JSON object {contract, protocol, version, verb, ok, code, text, state, run_dir, result,
tinkerglass_usb: {now, at_power_on}, stock_now, needs_power_cycle, firmware, pinned_bundle, label}; log lines on
stderr and in RUN_DIR/timeline.txt; RUN_DIR/result.json. Exit codes: 0 done, 1 failed, 2 needs_risk, 3 refused,
64 usage.

Test controls (environment):
- FAKE_ANALOG_GOGGLES: the goggles file {serial, device, incremental, online, state, usb_now, usb_at_power_on};
  missing: one online e3t_zv902 on 38460, nothing installed. Changed by every write verb.
- FAKE_ANALOG_SCRIPT: {verb: {sleep, hold, hold_max, exit, code, ok, state, text, wrote, no_json, raw_tail}} to make
  a verb slow, fail, lie or print no JSON; `probe` writes RUN_DIR/probe.json (sys.path, bytecode flag, cwd, env). `hold`: after the session is up the run stays and polls
  RUN_DIR/stop.request every 50 ms (at most hold_max s, default 30), then ends the session and exits by itself.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

VERSION = 'v0.5.1-alpha'
PROTOCOL = 'menu-cli/1'
PINNED_BUNDLE = '0.3.0-dev-f5042f0'
HERE = Path(__file__).resolve().parent
VERBS = ('status', 'try', 'end', 'install', 'remove', 'boot-on', 'boot-off', 'usb-off', 'usb-on')
NEXT_STATE = {'try': 'temporary_until_power_off', 'end': 'not_installed', 'install': 'on_at_power_on',
              'remove': 'not_installed', 'boot-off': 'installed_not_at_power_on', 'boot-on': 'on_at_power_on'}
WROTE = {'try': ['/vendor/tinkerglass', '/data/tinkerglass'], 'end': ['/vendor/tinkerglass', '/data/tinkerglass'],
         'install': ['/vendor/tinkerglass', '/data/tinkerglass', '/cache/upgrade_test/upgrade_info'],
         'remove': ['/vendor/tinkerglass', '/data/tinkerglass', '/cache/upgrade_test/upgrade_info'],
         'boot-on': ['/data/tinkerglass'], 'boot-off': ['/data/tinkerglass'], 'usb-off': ['/data/tinkerglass'],
         'usb-on': ['/data/tinkerglass']}
GOGGLES = {'serial': 'FAKE0001', 'device': 'e3t_zv902', 'incremental': '38460', 'online': True,
           'state': 'not_installed', 'usb_now': False, 'usb_at_power_on': False}


def _load(env, default):
    p = os.environ.get(env)
    if p and Path(p).is_file():
        return json.loads(Path(p).read_text(encoding='utf-8'))
    return default


def check_sums(folder):
    sums = folder / 'SHA256SUMS.txt'
    if not sums.is_file():
        return ['SHA256SUMS.txt']
    bad = []
    for line in sums.read_text(encoding='utf-8').splitlines():
        parts = line.split()
        if len(parts) == 2:
            p = folder / parts[1].lstrip('*')
            if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != parts[0]:
                bad.append(parts[1])
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser(prog='analog_cli.py')
    ap.add_argument('verb', choices=VERBS)
    ap.add_argument('--accept-risk', action='store_true')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--adb', default='adb')
    ap.add_argument('--ggl-setup')
    ap.add_argument('--out')
    ap.add_argument('--lock', default=os.environ.get('ANALOG_LOCK') or os.path.join(
        os.environ.get('TMP') or os.environ.get('TEMP') or '.', 'shramko-analog-goggles.lock'))
    ap.add_argument('--serial')
    ap.add_argument('--expect-device')
    ap.add_argument('--expect-incremental')
    ap.add_argument('--label', default='')
    ap.add_argument('--no-service-mode', action='store_true')
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return 64 if e.code else 0
    if a.label and not re.fullmatch(r'[A-Za-z0-9._-]{1,40}', a.label):
        return 64
    script = _load('FAKE_ANALOG_SCRIPT', {}).get(a.verb, {})
    gpath = os.environ.get('FAKE_ANALOG_GOGGLES')
    g = dict(GOGGLES, **_load('FAKE_ANALOG_GOGGLES', {}))
    res = {'contract': 1, 'protocol': PROTOCOL, 'version': VERSION, 'verb': a.verb, 'ok': False, 'code': 'failed',
           'text': '', 'state': None, 'run_dir': None, 'result': None, 'tinkerglass_usb': None, 'stock_now': None,
           'needs_power_cycle': None, 'firmware': None, 'pinned_bundle': PINNED_BUNDLE, 'label': a.label or None}
    run_dir = None

    def say(text):
        line = '%s %s' % (time.strftime('%H:%M:%S'), text)
        print(line, file=sys.stderr if a.json else sys.stdout, flush=True)
        if run_dir is not None:
            with open(run_dir / 'timeline.txt', 'a', encoding='utf-8') as f:
                f.write(line + '\n')

    def finish(rc, **kw):
        res.update(kw)
        if run_dir is not None:
            (run_dir / 'result.json').write_text(json.dumps(res, indent=1) + '\n', encoding='utf-8')
        if script.get('raw_tail'):
            print(script['raw_tail'], flush=True)
        elif not script.get('no_json'):
            print(json.dumps(res) if a.json else ('DONE: ' if res['ok'] else 'STOPPED: ') + res['text'], flush=True)
        return rc

    if a.verb != 'status' and not a.accept_risk:
        return finish(2, code='needs_risk', text='%s changes the goggles: add --accept-risk' % a.verb)
    run_dir = Path(a.out) if a.out else HERE / 'runs' / ('%s-%s%s' % (
        time.strftime('%Y%m%d-%H%M%S'), a.verb, '-' + a.label if a.label else ''))
    run_dir.mkdir(parents=True, exist_ok=True)
    res['run_dir'] = str(run_dir)
    if script.get('probe'):         # what the runner's hidden mode gave this run
        (run_dir / 'probe.json').write_text(json.dumps({
            'sys_path': sys.path, 'dont_write_bytecode': sys.dont_write_bytecode, 'cwd': os.getcwd(),
            'argv': sys.argv, 'env': {k: os.environ.get(k) for k in (
                'PYTHONPATH', 'PYTHONHOME', 'ANALOG_LOCK', 'PYTHONDONTWRITEBYTECODE', 'PYINSTALLER_RESET_ENVIRONMENT')}}),
            encoding='utf-8')
    bad = check_sums(HERE)
    if bad:
        return finish(3, code='tampered', text='these files differ from the pinned SHA-256: %s' % ', '.join(bad))
    lock = Path(a.lock)
    if lock.exists():
        return finish(3, code='busy', text='another analog run holds %s' % lock)
    lock.write_text('%d\n' % os.getpid(), encoding='ascii')
    try:
        say('FAKE Shramko Analog FPV Link %s: %s' % (VERSION, a.verb))
        if not g['online']:
            return finish(3, code='needs_service_mode', text='no adb device; service mode is not raised by this run')
        if a.expect_device and g['serial'] != a.expect_device:
            return finish(3, code='wrong_device', text='the adb device is %s, not %s' % (g['serial'], a.expect_device))
        if g['device'] != 'e3t_zv902':
            return finish(3, code='not_goggles3', text='the adb device is not a DJI Goggles 3 (e3t_zv902)')
        res['firmware'] = g['incremental']
        if a.expect_incremental and g['incremental'] != a.expect_incremental:
            return finish(3, code='wrong_device', text='firmware %s, not %s' % (g['incremental'], a.expect_incremental))
        time.sleep(float(script.get('sleep', 0)))
        if a.verb == 'end' and g['state'] not in ('not_installed', 'temporary_until_power_off', 'leftovers'):
            return finish(3, code='refused', text='Permanent mode (state %s): use remove' % g['state'])
        g['state'] = NEXT_STATE.get(a.verb, g['state'])
        if a.verb == 'install':
            g['usb_at_power_on'] = True             # tinkerglass' own USB mode is on by default
        elif a.verb in ('usb-off', 'usb-on'):
            g['usb_at_power_on'] = a.verb == 'usb-on'
        elif a.verb == 'remove':
            g['usb_at_power_on'] = False
        if script.get('hold') and a.verb == 'try':
            say('session up; polling %s' % (run_dir / 'stop.request'))
            end = time.monotonic() + float(script.get('hold_max', 30))
            while time.monotonic() < end and not (run_dir / 'stop.request').exists():
                time.sleep(0.05)
            if (run_dir / 'stop.request').exists():
                say('stop.request seen: ending the session')
                g['state'] = 'not_installed'
        if gpath:
            Path(gpath).write_text(json.dumps(g, indent=1), encoding='utf-8')
        state = script.get('state', g['state'])
        usb = {'now': bool(g['usb_now']), 'at_power_on': bool(g['usb_at_power_on'])}
        rc = int(script.get('exit', 0))
        ok = script.get('ok', rc == 0)
        say('DONE: %s' % a.verb if ok else 'FAILED: %s' % a.verb)
        return finish(rc, ok=ok, code=script.get('code', 'done' if rc == 0 else 'failed'), state=state,
                      text=script.get('text', 'State of the goggles: %s.' % state),
                      result={'state': state, 'wrote': script.get('wrote', [] if a.verb == 'status' else
                                                                  WROTE.get(a.verb, []))},
                      tinkerglass_usb=usb, stock_now=state == 'not_installed' and not usb['now'],
                      needs_power_cycle=state in ('temporary_until_power_off', 'leftovers')
                      or usb['now'] != usb['at_power_on'])
    finally:
        lock.unlink()


if __name__ == '__main__':
    sys.exit(main())
