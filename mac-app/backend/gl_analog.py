"""Analog FPV panel of Goggles Link for Mac: the Windows window's own panel (gui/analog.py AnalogApi), driven over
JSON lines instead of pywebview (lane 181-mac-analog).

    gl_backend.py analog

The Swift app writes one request per line on our stdin and reads events on our stdout (gl_events.Emitter):

    request  {"id": 3, "call": "start", "args": {"version": null, "consent": true}}
    reply    {"v": 1, "event": "analog_reply", "id": 3, "result": {...}}       the method's own answer
    push     {"v": 1, "event": "analog", "kind": "analog", "snapshot": {...}}  AnalogApi._set() of every state change

Nothing about the goggles is decided here. Check, Keep first, Try, Remove, On/Off, the signed channel, the writes
allowlist, the consent rule (CONSENT_VERBS), the keys by bus name and the runner (one verb of the checked package at
a time, journal, lock L) are the shared code in gui/. This module only gives AnalogApi the Mac's parts where the
Windows window gives Windows ones:

    usb_nodes   mac_usb_nodes(): the USB list from libusb descriptors, in winpnp.usb_nodes()' shape (bus name =
                the product string, as goggles_usb._open_libusb1 reads it; ADB mode = the ff/42/01 interface)
    assistant   mac_assistant(): DJI Assistant 2 processes from `ps` (read only, never closed)
    reach       mac_reach(): service mode exactly as the Mac's Start raises it (gl_session.reach_service_mode)

Consent is only ever the boolean true of the request; anything else is no consent. Unknown calls and malformed
requests are answered with code `usage` and reach nothing. When stdin ends (the app is gone) the panel's own
closing() runs: one Stop during a Try, a write verb is waited for, never ended.

Part of Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
"""
import json
import os
import threading
from pathlib import Path

DJI_VID = 0x2CA3
ADB_INTERFACE = (0xFF, 0x42, 0x01)
NAME_CAP = 80
VERSION_CAP = 40
ASSISTANT_NAME = 'dji assistant'
# call -> its arguments in AnalogApi's order: ('name', kind). kind 'name': a string or null, 'flag': a strict boolean
# (on/off), 'consent': true only when the request says the JSON boolean true.
CALLS = {
    'open': (('goggles', 'name'),),
    'check': (('goggles', 'name'),),
    'start': (('version', 'version'), ('consent', 'consent')),
    'install': (('consent', 'consent'),),
    'update': (('consent', 'consent'),),
    'boot': (('on', 'flag'), ('consent', 'consent')),
    'cancel': (), 'stop': (), 'remove': (), 'usb_off': (), 'clean_up': (), 'retry_restore': (), 'more': (),
    'snapshot': (),
}


class Usage(ValueError):
    """A request that is not one of CALLS with its arguments: nothing is called."""


# -- the Mac's parts ---------------------------------------------------------------------------------------------------
def _string(dev, index):
    import usb.util
    try:
        return usb.util.get_string(dev, index) if index else ''
    except Exception:  # noqa: BLE001 - a string that cannot be read: no name
        return ''


def mac_usb_nodes(devices=None, string=None):
    """Every DJI USB device as winpnp.usb_nodes() would list it on Windows: one device node (`mi` None, `bus_name` =
    the product string, `hwids` with REV_<bcdDevice> so tinkerglass' REV_0540 is seen) and one node per interface
    (`service` WINUSB and name 'ADB Interface' for the adb interface ff/42/01). Read from descriptors only: no
    interface is claimed, no DUML packet, no adb. `devices`, `string(dev, index)`: tests."""
    if devices is None:
        import usb.core
        devices = list(usb.core.find(find_all=True, idVendor=DJI_VID) or [])
    string = string or _string
    nodes = []
    for dev in devices:
        if getattr(dev, 'idVendor', None) != DJI_VID:
            continue
        product = string(dev, getattr(dev, 'iProduct', 0)) or ''
        where = '%s-%s' % (getattr(dev, 'bus', ''), '.'.join(str(p) for p in (getattr(dev, 'port_numbers', None) or ())))
        vidpid = 'VID_%04X&PID_%04X' % (dev.idVendor, dev.idProduct)
        node_id = 'USB\\%s\\%s' % (vidpid, where)
        nodes.append({'vid': dev.idVendor, 'pid': dev.idProduct, 'id': node_id, 'mi': None, 'parent': None,
                      'bus_name': product, 'location': where, 'service': '', 'name': product,
                      'hwids': ['USB\\%s&REV_%04X' % (vidpid, getattr(dev, 'bcdDevice', 0) or 0), 'USB\\%s' % vidpid]})
        try:
            interfaces = list(dev.get_active_configuration())
        except Exception:  # noqa: BLE001 - no configuration readable: the device node alone
            interfaces = []
        for intf in interfaces:
            adb = (intf.bInterfaceClass, intf.bInterfaceSubClass, intf.bInterfaceProtocol) == ADB_INTERFACE
            mi = intf.bInterfaceNumber
            nodes.append({'vid': dev.idVendor, 'pid': dev.idProduct, 'id': '%s&MI_%02X' % (node_id, mi), 'mi': mi,
                          'parent': node_id, 'bus_name': '', 'service': 'WINUSB' if adb else '',
                          'name': 'ADB Interface' if adb else '', 'hwids': ['USB\\%s&MI_%02X' % (vidpid, mi)]})
    return nodes


def mac_assistant(names=None):
    """The DJI Assistant 2 processes of this Mac (names only, from `ps` through the shared
    gui/analog_runner.process_names: this helper starts no program itself; the panel never closes them)."""
    if names is None:
        from gui import analog_runner as ar
        names = ar.process_names
    return [name for name in names() if ASSISTANT_NAME in name.lower()]


def mac_reach(deps, adb, events, assistant=None):
    """Service mode as the Mac's Start raises it (gl_session.reach_service_mode, the shared service_mode.reach).
    A refusal is the panel's NotRead: 'dji_assistant' while DJI Assistant 2 runs, else 'reach'."""
    import gl_session
    from gui import analog
    try:
        gl_session.reach_service_mode(deps, adb, events)
    except (gl_session.Fatal, SystemExit) as e:
        try:
            busy = bool((assistant or mac_assistant)())
        except Exception:  # noqa: BLE001
            busy = False
        raise analog.NotRead('dji_assistant' if busy else 'reach', str(e)) from None


def data_root(env=None):
    """Where the panel keeps its channel, packages, runs and facts: ~/Library/Application Support. The shared code
    takes LOCALAPPDATA (Windows) as that root; set here once so channel store, runner and its child agree."""
    env = os.environ if env is None else env
    env.setdefault('LOCALAPPDATA', str(Path.home() / 'Library' / 'Application Support'))
    return env['LOCALAPPDATA']


def build_api(deps, events):
    """The panel with the Mac's parts; nothing here reads USB, adb or the network (as gui/analog.py window_api)."""
    data_root()
    from gui import analog
    from gui import analog_channel as ch
    from gui import analog_runner as ar
    store = ch.ChannelStore()
    return analog.AnalogApi(runner=ar.Runner(), packages=ch.PackageStore(), channel=store.refresh,
                            usb_nodes=mac_usb_nodes, assistant=mac_assistant,
                            reach=lambda adb: mac_reach(deps, adb, events),
                            emit=lambda kind, data: events.emit('analog', kind=kind, snapshot=data))


# -- requests ------------------------------------------------------------------------------------------------------------
def _arg(kind, value):
    if kind == 'consent':
        return value is True
    if kind == 'flag':
        if not isinstance(value, bool):
            raise Usage('on/off must be true or false')
        return value
    cap = NAME_CAP if kind == 'name' else VERSION_CAP
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or len(value) > cap:
        raise Usage('bad %s' % kind)
    return value.strip()


def parse_request(line):
    """(id, call, positional arguments) of one request line, or Usage."""
    try:
        req = json.loads(line)
    except ValueError:
        raise Usage('not JSON') from None
    if not isinstance(req, dict):
        raise Usage('not an object')
    rid, call, args = req.get('id'), req.get('call'), req.get('args') or {}
    if not isinstance(rid, int) or isinstance(rid, bool) or call not in CALLS or not isinstance(args, dict):
        raise Usage('unknown call')
    if set(args) - {name for name, _kind in CALLS[call]}:
        raise Usage('unknown argument')
    return rid, call, [_arg(kind, args.get(name)) for name, kind in CALLS[call]]


def _answer(api, rid, call, args, events):
    try:
        result = api.snapshot() if call == 'snapshot' else getattr(api, call)(*args)
    except Exception as e:  # noqa: BLE001 - the app always gets an answer
        events.log('analog %s: %s: %s' % (call, type(e).__name__, e), level='warn')
        result = {'ok': False, 'code': 'internal'}
    events.emit('analog_reply', id=rid, result=result)


def serve(api, lines, events, spawn=None):
    """Answer every request line until `lines` ends, each in its own thread (as pywebview calls the Windows panel),
    then the panel's closing(). Returns the threads started (tests join them)."""
    spawn = spawn or (lambda target, args: threading.Thread(target=target, args=args, daemon=True))
    threads = []
    for raw in lines:
        line = raw.decode('utf-8', 'replace') if isinstance(raw, bytes) else raw
        if not line.strip():
            continue
        try:
            rid, call, args = parse_request(line)
        except Usage as e:
            events.log('analog request refused: %s' % e, level='warn')
            try:
                rid = json.loads(line).get('id')
            except Exception:  # noqa: BLE001
                rid = None
            events.emit('analog_reply', id=rid if isinstance(rid, int) else None,
                        result={'ok': False, 'code': 'usage'})
            continue
        t = spawn(_answer, (api, rid, call, args, events))
        t.start()
        threads.append(t)
    events.log('The app closed the Analog FPV panel.')
    api.closing()
    return threads


def run(deps, events, stdin=None):
    """`gl_backend.py analog`: the panel until stdin ends."""
    from gui import analog
    api = build_api(deps, events)
    analog.set_active(api)
    try:
        serve(api, stdin if stdin is not None else _stdin_lines(), events)
    finally:
        analog.set_active(None)


def _stdin_lines():
    import sys
    stream = os.fdopen(os.dup(sys.stdin.fileno()), 'rb', buffering=0)
    buf = b''
    while True:
        chunk = stream.read(4096)
        if not chunk:
            break
        buf += chunk
        while b'\n' in buf:
            line, buf = buf.split(b'\n', 1)
            yield line
    if buf.strip():
        yield buf
