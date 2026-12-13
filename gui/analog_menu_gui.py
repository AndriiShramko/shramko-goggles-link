# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Analog drawer's two modes, behind CommunityApi.analog_menu(action, risk_ack).

Temporary: Shramko Analog FPV Link from this PC (firmware 01.00.1400; wiped at power-off).
Permanent: tinkerglass' analog in the goggles' own Select Aircraft menu (firmware 01.00.1600 only; stays after power-off).
All goggles work is orchestrator/analog_menu.py; this file only maps its answers to what the window shows. It touches
adb only when an action is called (the drawer opens without reading anything).
"""
import importlib.util

ACTIONS = ('read', 'install', 'remove', 'boot_off', 'boot_on')
WRITES = ('install', 'remove', 'boot_off', 'boot_on')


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
    return {
        'temporary': {'available': route == 'pc', 'tested_on': '01.00.1400', 'why': None if route == 'pc' else 'tested_1400'},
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
    try:
        say = log or (lambda *_: None)
        if connect is None:     # stock goggles answer adb only in service mode: the program's own path brings it
            adb = api.connect(None, None, say, enable_service_mode=api.default_service_mode())
        else:
            adb = connect(None, None, say)
        info = api.route(adb)
        if action == 'read':
            st = api.status(adb) if info['route'] == 'menu' else {'state': 'not_installed'}
            return {'ok': True, 'route': info['route'], 'firmware': info['firmware'], 'state': st['state'],
                    'modes': modes(info), 'pc_runner': pc_runner_present()}
        if info['route'] != 'menu':
            return {'ok': False, 'code': 'firmware', 'text': "The goggles' own menu needs firmware 01.00.1600; "
                    'yours: %s. Nothing was changed.' % (info['firmware'] or 'unknown')}
        if action == 'install':
            api.install(adb, None, True, None, log)
        elif action == 'remove':
            api.uninstall(adb, log)
        elif action == 'boot_off':
            api.boot_off(adb, log)
        else:
            api.boot_on(adb, log)
        st = api.status(adb)
        return {'ok': True, 'route': info['route'], 'firmware': info['firmware'], 'state': st['state']}
    except api.AnalogMenuError as e:
        return {'ok': False, 'code': 'analog_menu', 'text': str(e)}
