# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Analog drawer's two modes, behind CommunityApi.analog_menu(action, risk_ack).

Temporary (nothing of it starts again after power-off):
  firmware 01.00.1400: Shramko Analog FPV Link v0.4 from this PC;
  firmware 01.00.1600: tinkerglass' analog loaded into the goggles' memory only (a RAM disk), ANALOG in Select Aircraft.
Permanent (firmware 01.00.1600 only; stays after power-off): tinkerglass' analog installed in the goggles' own menu.
All goggles work is orchestrator/analog_menu.py; this file only maps its answers to what the window shows. It touches
adb only when an action is called (the drawer opens without reading anything).
"""
import importlib.util

ACTIONS = ('read', 'install', 'remove', 'boot_off', 'boot_on', 'try', 'end')
WRITES = ('install', 'remove', 'boot_off', 'boot_on', 'try', 'end')
MENU_ONLY = ('install', 'try', 'boot_on')       # the ways out (remove, end, boot_off) work on any Goggles 3 firmware


def pc_runner_present():
    """True when this build has the in-window PC runner (gui.analog, PR #301); False: the release link is shown."""
    try:
        return importlib.util.find_spec('gui.analog') is not None
    except (ImportError, ValueError):
        return False


def modes(info):
    """What each mode offers for the route `info` (analog_menu.route()). Pure; the window renders it."""
    route = info.get('route')
    fw = info.get('firmware') or ('build %s' % (info.get('build') or '?'))
    kind = {'pc': 'pc', 'menu': 'ram'}.get(route)
    return {
        'temporary': {'available': kind is not None, 'kind': kind, 'tested_on': '01.00.1400 (from this PC), 01.00.1600 (in memory)',
                      'why': None if kind else 'unsupported'},
        'permanent': {'available': route == 'menu', 'needs': '01.00.1600', 'yours': fw,
                      'why': None if route == 'menu' else 'needs_1600'},
    }


def run(action, risk_ack, busy, api=None, connect=None, log=None):
    """{'ok': True, ...} or {'ok': False, 'code', 'text'} (the caller wraps it in jsapi ok()/fail())."""
    if action not in ACTIONS:
        return {'ok': False, 'code': 'unknown', 'text': 'unknown action'}
    if action in WRITES and risk_ack is not True:
        return {'ok': False, 'code': 'risk', 'text': 'Tick the box first: this writes to the goggles.'}
    if busy():
        return {'ok': False, 'code': 'busy', 'text': 'A session is running: stop it first.'}
    if api is None:
        import analog_menu as api
    adb = None
    try:
        say = log or (lambda *_: None)
        if connect is None:     # stock goggles answer adb only in service mode: the program's own path brings it
            adb = api.connect(None, None, say, enable_service_mode=api.default_service_mode())
        else:
            adb = connect(None, None, say)
        info = api.route(adb)
        if action == 'read':        # read-only on any Goggles 3 firmware: the way out needs the state (review M5)
            st = api.status(adb)
            out = {'ok': True, 'route': info['route'], 'firmware': info['firmware'], 'state': st['state'],
                   'modes': modes(info), 'pc_runner': pc_runner_present()}
            if st.get('error'):
                out['notes'] = [st['error']]
            return out
        if action in MENU_ONLY and info['route'] != 'menu':
            what = ("Temporary in the goggles' memory" if action == 'try' else "The goggles' own menu")
            return {'ok': False, 'code': 'firmware', 'text': '%s needs firmware 01.00.1600; yours: %s. Nothing was changed.'
                    % (what, info['firmware'] or 'unknown')}
        if action == 'install':
            res = api.install(adb, None, True, None, log)
        elif action == 'try':
            res = api.try_ram(adb, None, log)
        elif action in ('remove', 'end'):      # End and Remove are one tgd uninstall: RAM session, install or leftovers
            res = api.uninstall(adb, log)
        elif action == 'boot_off':
            res = api.boot_off(adb, log)
        else:
            res = api.boot_on(adb, log)
        st = api.status(adb)
        out = {'ok': True, 'route': info['route'], 'firmware': info['firmware'], 'state': st['state']}
        notes = (res or {}).get('notes') if isinstance(res, dict) else None
        if notes:
            out['notes'] = list(notes)
        return out
    except api.AnalogMenuError as e:
        out = {'ok': False, 'code': 'analog_menu', 'text': str(e)}
        if adb is not None and action != 'read':    # the window shows what is there now, not the state from before
            try:
                out['state'] = api.status(adb)['state']
            except Exception:  # noqa: BLE001 - no state: the window asks for Check
                pass
        return out
