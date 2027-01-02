"""The Analog FPV panel's Python side (1.7.1 spec A2 "Reading the goggles", A2 rows, A3; lane 171-analog stage 5).

`AnalogApi` is the jsapi namespace `analog` (the window wiring, texts and DOM are stage 6). It owns:
- the read path, one USB user at a time: opening reads the USB list and the channel only, no adb. Check is refused
  while the PC screen runs, a panel run or a live journal exists, DJI Assistant 2 runs (never closed here) or a live
  pid holds the package's lock (ANALOG_LOCK, read only: the CLI makes that file itself); then it takes the session
  slot (`SLOT`); tinkerglass' USB mode (guard path): never `reach()`, never DUML, on only when adb is already online;
  else `reach()` as Start uses. One transport id (`-t`), `ro.product.device` == e3t_zv902 (model gate), then
  `ro.build.version.incremental`, 10 s each, only `^\\d+$` after stripping CR/LF counts. A known key: the package is
  fetched and checked, then `status --json`. Slot released; the result is a view only;
- every verb that changes the goggles (try and the write verbs) repeats the gates, re-takes the slot until its own
  exit, re-reads the identity (same serial, same incremental, else "the goggles changed"), runs `status` and passes
  `--expect-device`, `--expect-incremental`, `--label` (the runner adds `--adb`, `--no-service-mode`);
- the A3 state machine under one lock: check and spawn are atomic, a second click is a no-op (`busy`); a Stop while
  `starting` is pending and sent once the try runs; `--accept-risk` only after the consent box (try, install);
- the A2 row choice (`choose_row`, one fixture table in tests/fixtures/analog/a2_rows.json);
- the report context without adb (the run log tail, never an adb call while a run lives);
- the PC screen's gate (`pc_screen_gate`): refused while the panel holds the goggles, and after a Try until a package
  `status` showed nothing running (A8 q7), and on goggles with a Keep fact (kept per goggles by the sha256 of their USB
  serial, never the serial; goggles not known yet are refused while any Keep fact is set). Lane 172-keep-screen: a
  Keep fact lets through a window start that carries the person's yes to the P1 question (`pause_consent`, one start;
  the launcher's coexist path then pauses Analog FPV until the next power-off), never a console start.
- one chosen Goggles 3 (lane 171-multi-panel, GAP 1): the row chosen on the Goggles screen (the page passes it to
  open() and check()), else the only Goggles 3 on USB. Other DJI devices may stay on USB and are never addressed.
  Refused with nothing read or written: two Goggles 3, a chosen row that is not a Goggles 3, a chosen device not on
  USB, another DJI device in ADB mode, more than one adb device, an adb device that is not e3t_zv902. Service mode is
  raised with the chosen bus name pinned (SHRAMKO_GOGGLES); every adb command goes with `-t` of the one verified
  transport; before every CLI run (status, each verb, the Stop's end) `_adb_devices` checks it all again.
"""
from __future__ import annotations

import contextlib
import hashlib
import itertools
import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path

from gui import analog_channel as ch
from gui import analog_runner as ar

GOGGLES3_DEVICE = 'e3t_zv902'
GOGGLES3_CODE = 'zv902'             # the model code of its USB identity answer "E3T ZV902" (item 6)
DJI_VID = 0x2CA3
TINKERGLASS_REVS = ('REV_0540', 'REV_0541', 'REV_0542')     # = tinkerglass_guard.MODE_BCDS (a test keeps them equal)
GETPROP_TIMEOUT_S = 10
LABEL_PREFIX = 'gl-'
MODEL_NAMES = {'zv901': 'DJI Goggles Integra', 'zv900': 'DJI Goggles 2', 'zv300': 'DJI Goggles N3'}
# T17-7 (1.8.0, analog lead 17.12; the #169 rule: 1.7.0 once took a Goggles 3 for an Integra by its USB name): the model
# and the exact firmware of goggles come only from the goggles themselves: getprop ro.product.device and the getprop
# list over adb (read only), or the answer to the identity request (item 6). Never from the USB name. A model not in
# these tables, an empty or unread answer = 'unknown' = not a Goggles 3: nothing is offered (model_of, model_status).
PRODUCT_MODELS = {'e3t_zv902': 'g3', 'e3t_zv300': 'n3', 'e3t_zv900': 'g2', 'e3t_zv901': 'integra'}
MODEL_PRODUCTS = ('e3t_zv300', 'e3t_zv900', 'e3t_zv901')     # 1.8.1: the products model_key() facts may name
N3_PRODUCT, N3_INCREMENTAL = 'e3t_zv300', '29024'   # 181-n3-onebutton: the one-button N3 Try's firmware (01.00.0900)
CODE_MODELS = {'zv902': 'g3', 'zv300': 'n3', 'zv900': 'g2', 'zv901': 'integra'}
N3_ANALOG_FW = '01.00.0900'         # the only N3 firmware the analog is being prepared for (analog lead 17.12)
_PROP_LINE = re.compile(r'\s*\[([^\]]*)\]:\s*\[([^\]]*)\]')
_DJI_FW = re.compile(r'\d{2}\.\d{2}\.\d{4}\Z')
STATES = ('idle', 'checking', 'downloading', 'verifying', 'starting', 'running', 'writing', 'stopping', 'installed',
          'restored', 'removed', 'not_as_declared', 'not_restored', 'error', 'power_cycle')
BUSY_STATES = frozenset(('checking', 'downloading', 'verifying', 'starting', 'writing', 'stopping', 'power_cycle'))
ENDING_STATES = frozenset(('starting', 'writing', 'stopping'))   # a verb runs or is about to: a closing window waits
CONSENT_VERBS = frozenset(('try', 'install', 'boot-on', 'usb-on'))
TRY_OK_STATES = frozenset(('not_installed',))
INSTALL_OK_STATES = frozenset(('not_installed',))
_DEVICE = re.compile(r'[a-z0-9_]{1,40}\Z')
_DIGITS = re.compile(r'[0-9]{1,12}\Z')
_LOCK_PID = re.compile(r'\s*(?:pid[=: ]\s*)?([0-9]{1,10})\s*(?:\r?\n|\Z)')
_LOCK_OWNER_PID = re.compile(r'\bpid (\d{1,10})\b')
_TRANSPORT = re.compile(r'\btransport_id:(\d{1,9})\b')
GOGGLES_ENV = 'SHRAMKO_GOGGLES'     # the launcher's --goggles: winpnp.pick_device, Goggles.open, Adb.find_goggles
NAME_CAP = 80                       # a bus name the page passes: longer is not a name
PANEL_STATE = 'panel-state.json'
KEEP_FACTS = 'keep_goggles'     # panel-state.json: goggles_key() of every pair of goggles with a Keep fact
# panel-state.json: goggles_key() of goggles where a Try started, or a remove/end came back restored while its read-back
# did not say stock_now (the contract's "a Temporary that still runs, a removed version still in memory"): the PC
# screen waits until a read of the same goggles says stock_now true (review 7f blocker)
POWER_CYCLE_FACTS = 'power_cycle_goggles'
# panel-state.json: the power-cycle fact under the unknown key (D8, 14.12 (2)): a restored Remove/End on goggles without
# a bus name whose read-back leaves the analog possibly in memory. Every goggles wait; a restored Remove or End whose
# read-back says stock_now true and nothing in memory clears it, and (D14, 14.12 (3)) a Check under a known bus key
# that reads stock and nothing in memory: since D13 the Start path's coexist gate (deploy_goggles3.coexist_gate)
# refuses while an analog process is still in memory, so a wrongly cleared fact cannot give the PC screen to it
CYCLE_UNKNOWN = 'power_cycle_unknown'
# panel-state.json: True once this PC's panel saw the analog on any goggles (a read other than not installed, or any
# fact set); never cleared. D13 (14.12 (3)): the PC screen's coexist gate (orchestrator/deploy_goggles3.py
# analog_seen) counts a failed read of the goggles' processes as "in memory" only on such a PC.
ANALOG_SEEN = 'analog_seen'


_BUS_UNIT = re.compile(r'\s*(?:goggles3|e3t)-([A-Za-z0-9]{1,64})\s*\Z', re.IGNORECASE)


def goggles_key(unit):
    """The facts' key for one pair of goggles (lead decision D2, 14.12): the sha256 of the UNIT serial inside the
    Windows bus name (Goggles3-<SN>, e3t-<SN>; the serial itself is never stored). Never the adb serial: DJI goggles
    share one (987654321ABCDEF, orchestrator/deploy_goggles3.py D9), so it cannot tell goggles apart."""
    return hashlib.sha256(str(unit).upper().encode('utf-8')).hexdigest()


def bus_key(bus_name):
    """goggles_key() of the unit serial in a Windows bus name, or None when the name holds none (not Windows, no
    --goggles, a layout without a name, any doubt): an unknown key, under which every stored fact blocks."""
    m = _BUS_UNIT.match(bus_name) if isinstance(bus_name, str) else None
    return goggles_key(m.group(1)) if m else None


# 1.8.1 review 39 M4: the unit serial at the end of an N3 / Goggles 2 bus name (`<name>-<SN>`, 6-64 letters and digits,
# at least one digit), as _BUS_UNIT is for a Goggles 3; a name without one gives the unknown key
_MODEL_BUS_UNIT = re.compile(r'.*-(?=[A-Za-z]*[0-9])([A-Za-z0-9]{6,64})\s*\Z', re.DOTALL)


def model_key(product, bus_name):
    """1.8.1 (lead 18.12): the facts' key of N3 / Goggles 2 goggles of a model the channel's `models` lists: the sha256
    of the product they answered (ro.build.product) and the UNIT serial inside the Windows bus name of that device
    (the serial itself is never stored); None with either missing (review 39 M4: a bus name without a unit serial is
    the unknown key, under which every stored fact blocks and Try / Keep are refused: two N3 units never share facts).
    Never a Goggles 3 key (bus_key stays theirs)."""
    m = _MODEL_BUS_UNIT.match(bus_name) if isinstance(bus_name, str) else None
    if not (isinstance(product, str) and product and m):
        return None
    return hashlib.sha256(('%s|%s' % (product, m.group(1).upper())).encode('utf-8')).hexdigest()


def _facts(saved, name):
    """The keys listed under `name`, or None when they cannot be read."""
    keys = saved.get(name, [])
    if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
        return None
    return keys


def keep_gate(saved, bus=None, pause_ok=False, key=None):
    """'keep', 'after_try', 'power_cycle' or None from panel-state.json's facts, for the goggles with the Windows bus
    name `bus` (None or a name without a unit serial: the key is unknown, so every stored fact blocks): 'keep' for
    goggles with a Keep fact, for the one PC-wide flag (a Keep read on goggles whose key was unknown) and for facts that
    cannot be read (the PC screen waits rather than start over a Permanent install); 'after_try' while the PC-wide Try
    flag is set (also with no panel: console, restart; D2, review 7h); 'power_cycle' the same way as 'keep' for goggles
    where analog may still run from this power-on, and for the PC-wide power-cycle flag (CYCLE_UNKNOWN, D8).
    `pause_ok` (172-keep-screen): the person said yes to P1 for this start, so a readable Keep fact does not refuse
    (the launcher's coexist gate reads the goggles and asks P1 through the window's hooks); facts that cannot be read,
    a Try and a power-cycle fact still refuse."""
    if not isinstance(saved, dict):
        return 'keep'
    key = bus_key(bus) if key is None else key      # 1.8.1: `key` = model_key() of N3 / Goggles 2 goggles
    keys = _facts(saved, KEEP_FACTS)
    if keys is not None and key is None and isinstance(bus, str) and bus.strip() \
            and any(model_key(p, bus) in keys for p in MODEL_PRODUCTS):
        # 1.8.1 (lead 18.12): Keep on N3 / Goggles 2 goggles with this bus name (the product came from their getprop at
        # Keep, never from the name). No record gives a way to pause it on these models, so even a yes to P1 does not
        # pass it: the PC screen does not start over it ('keep_model', the window and the console say why)
        return 'keep_model'
    if keys is None or ((saved.get('keep') is True or (keys and (key is None or key in keys))) and not pause_ok):
        return 'keep'
    if saved.get('try_up'):
        return 'after_try'
    cycle = _facts(saved, POWER_CYCLE_FACTS)
    if cycle is None or saved.get(CYCLE_UNKNOWN) is True or (cycle and (key is None or key in cycle)):
        return 'power_cycle'
    return None


def _state_file(path):
    """panel-state.json as a dict: {} when it does not exist, None when it exists but cannot be read."""
    try:
        d = json.loads(Path(path).read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None


def ok(**values):
    return {'ok': True, **values}


def fail(code, **values):
    return {'ok': False, 'code': str(code), **values}


# -- one USB user ------------------------------------------------------------------------------------------------------
class UsbSlot:
    """The goggles' one USB user between the PC screen and this panel. The panel takes it for a check and for a run
    (from its start to its own exit); the PC screen's Start asks `AnalogApi.pc_screen_gate()` first."""

    def __init__(self):
        self._lock = threading.Lock()
        self._owner = None

    def take(self, owner, busy=None):
        """The owner is set BEFORE the PC screen is asked (`busy`): a Start that reads `holder()` under its own lock
        either sees it, or ran first and makes `busy()` true here (no window where both go on)."""
        with self._lock:
            if self._owner is not None and self._owner is not owner:
                return False
            prev, self._owner = self._owner, owner
            if busy is not None and busy():
                self._owner = prev
                return False
            return True

    def release(self, owner):
        with self._lock:
            if self._owner is owner:
                self._owner = None

    def holder(self):
        return self._owner


def _ar_flies():
    """The AR program of this PC flies with the goggles (gui/argates_goggles.py). The Mac app carries this file without that
    one (mac-app/scripts/build_app.sh ANALOG_CORE): there is no AR program there."""
    try:
        from gui import argates_goggles
    except ImportError:
        return False
    return argates_goggles.flying()


SLOT = UsbSlot()
ACTIVE = None                   # the window's AnalogApi (set_active; Desktop.analog, stage 6b)
_SHUTDOWN = [None, None]        # the window's ShutdownBlockReasonCreate/Destroy hooks (gui/host.py)
POLL_S = 1.0                    # Update: how often the USB list is read while the goggles are switched off and on
READ_FRESH_S = 60.0             # 172 item 7: an older read is checked again before Stop ends a Try another run left
UPDATE_WAIT_S = 15 * 60.0       # Update: how long the window waits for that power cycle
STAY_MORE_S = 60.0              # after NOT SURE THAT IT IS OVER: "one more minute" (the package's contract)
LEND_S = 120.0                  # lend(): goggles that sleep or are off the cable are waited for no longer than this
WAIT_STEP_S = 0.5               # how often a closing window looks whether the writing is over (AnalogApi.wait_over)
STAY_FROM = (0, 8, 0)           # the analog version whose try, end, install and remove write to the system memory
_CLOSE = [None]                 # gui/host.py: what the person's answer to the close question goes to


def set_active(api, session_busy=None):
    """The window's panel: the PC screen's gate, the exit wait and the shutdown hooks go to it. `session_busy` is the
    window's PC screen `Session.busy` (gui/jsapi.py Desktop): the panel's slot asks it before it takes the goggles."""
    global ACTIVE
    ACTIVE = api
    if api is not None:
        if session_busy is not None:
            api._session_busy = session_busy
        _apply_shutdown(api)


def window_api(emit=None):
    """gui/host.py build(): the window's panel with its production parts. Nothing here reads USB, adb or the network;
    the page's open() and check() do. gui/jsapi.py Desktop makes it active with the PC screen's Session.busy."""
    store = ch.ChannelStore()
    return AnalogApi(runner=ar.Runner(), packages=ch.PackageStore(), channel=store.refresh, emit=emit)


def set_shutdown_hooks(create, destroy):
    """gui/host.py: ShutdownBlockReasonCreate/Destroy on the window's own thread, for the runner's write verbs."""
    _SHUTDOWN[:] = [create, destroy]
    if ACTIVE is not None:
        _apply_shutdown(ACTIVE)


def _apply_shutdown(api):
    power = getattr(api._runner, 'power', None)
    if power is not None and _SHUTDOWN[0] is not None:
        power.shutdown_create, power.shutdown_destroy = _SHUTDOWN


_P1 = threading.local()        # 172-keep-screen: the window session thread of a start the person said yes to P1 for


@contextlib.contextmanager
def pause_consent(on=True):
    """gui/stream.py, around one window session (its own thread): the person pressed Continue on the P1 question
    (orchestrator/tg_coexist.py TEXTS['P1']) for this start. Only in this thread, only while it runs: the launcher's own
    gate in main() (shramko_goggles_link.analog_gate -> pc_screen_gate) lets a Keep fact through. The console never
    sets it, so `--cli` (with or without --pause-analog) keeps today's gate."""
    prev = getattr(_P1, 'yes', False)
    _P1.yes = on is True
    try:
        yield
    finally:
        _P1.yes = prev


def pause_consented():
    return getattr(_P1, 'yes', False) is True


def pc_screen_gate(bus=None, pause_ok=None):
    """For gui/stream.py's Start (lead item 1) and the console: None, or why the PC screen must not start
    ('analog_busy', 'after_try', 'keep', 'power_cycle'). `bus`: the Windows bus name of the goggles when the caller
    chose them by it (--goggles); None: not known, every stored fact blocks (D2). Without a panel in this window: a
    live journal (a run another window left) still says busy, and the facts are read from panel-state.json.
    `pause_ok`: the person's yes to P1 for this start (keep_gate); None = this thread's `pause_consent`."""
    if pause_ok is None:
        pause_ok = pause_consented()
    api = ACTIVE
    if api is not None:
        if pause_ok is True:
            return api.pc_screen_gate(bus, pause_ok=True)
        return api.pc_screen_gate() if bus is None else api.pc_screen_gate(bus)
    base = ar.default_base()
    if ar.journal_live(base) is not None:
        return 'analog_busy'
    return keep_gate(_state_file(base / PANEL_STATE), bus, pause_ok is True)


def writes_system_memory(read):
    """A version this panel would run on the goggles of `read`, or the one on them, is STAY_FROM or later: the person is
    told about the battery before any of its buttons (the package's own `needs_risk` text is never asked for: the
    consent boxes stand in its place)."""
    r = read or {}
    cards = [r.get('main'), r.get('newer')] + list(r.get('others') or [])
    for v in [c.get('version') for c in cards if isinstance(c, dict)] + [r.get('installed_version')]:
        m = re.match(r'v?(\d+)\.(\d+)\.(\d+)', str(v or ''))
        if m and tuple(int(n) for n in m.groups()) >= STAY_FROM:
            return True
    return False


def writing_now():
    """gui/host.py, the close button of the window: the goggles must not lose power now (the package said so)."""
    api = ACTIVE
    return api is not None and (api.stay_on() or {}).get('state') == ar.STAY_ON


def wait_over(sleep=time.sleep):
    """gui/host.py, the last step before the window goes, however it was closed (AnalogApi.wait_over)."""
    api = ACTIVE
    if api is not None:
        api.wait_over(sleep)


def set_close_answer(fn):
    """gui/host.py: `fn(yes)` gets the answer to the question it asked when the window was to close."""
    _CLOSE[0] = fn


def closing(timeout=None):
    """Every exit of the window process (gui/host.py): during a Try one Stop, during a write verb no Stop, then wait."""
    api = ACTIVE
    return True if api is None else api.closing(timeout)


# menu-cli/1 refusals (analog release 13.12) -> the panel's code; each has its own text (6b-2): exit 64 `usage`,
# `tampered` (a file in the unpacked package that is not in its SHA256SUMS), `busy` (the CLI's lock is held by a live
# process: another window or a run by hand; `cli_busy`, not the panel's own `busy`), `refused` (DJI Assistant 2 open:
# `dji_assistant`; any other refusal keeps the CLI's own sentence as `last.text`).
CLI_REFUSALS = ('usage', 'tampered', 'cli_busy', 'dji_assistant', 'refused')
TEXT_CAP = 600


def _plain(text, cap=TEXT_CAP):
    """A CLI sentence as data for the page (shown with textContent): str, no control characters, at most `cap`."""
    if not isinstance(text, str):
        return None
    return ''.join(c if c.isprintable() else ' ' for c in text)[:cap]


def panel_code(run):
    """The panel's code for a finished run: the CLI's refusals mapped (CLI_REFUSALS), anything else as the run said."""
    code = run.code
    fin = run.final if isinstance(run.final, dict) else {}
    text = fin.get('text') if isinstance(fin.get('text'), str) else ''
    if code == 'busy':
        return 'cli_busy'
    if code == 'refused' and 'DJI Assistant' in text:     # CLI change 2: its refusal has no code of its own
        return 'dji_assistant'
    return code


def run_facts(run):
    """What the panel shows after a verb (`last` of the snapshot): the code, the CLI's own sentence (passed through,
    e.g. install's "... so it no longer starts at power-on: run usb-off, then boot-on"), and where the goggles are now
    as the CLI read them back, also after `failed` (CLI change 5): state, tinkerglass_usb, stock_now,
    needs_power_cycle, left (top level, else in `result`; v0.5.1 fills it only inside a status result)."""
    fin = run.final if isinstance(run.final, dict) else {}
    res = fin.get('result') if isinstance(fin.get('result'), dict) else {}
    usb = fin.get('tinkerglass_usb')
    left = fin['left'] if 'left' in fin else res.get('left')

    def flag(v):
        return v if isinstance(v, bool) else None
    return {'verb': run.verb, 'outcome': run.outcome, 'code': panel_code(run), 'rc': run.rc,
            'text': _plain(fin.get('text')),
            'state': fin.get('state') if fin.get('state') in ar.STATES else None,
            'tinkerglass_usb': ({'now': flag(usb.get('now')), 'at_power_on': flag(usb.get('at_power_on'))}
                                if isinstance(usb, dict) else None),
            'stock_now': flag(fin.get('stock_now')), 'needs_power_cycle': flag(fin.get('needs_power_cycle')),
            'left': [_plain(p, 200) for p in left[:20] if isinstance(p, str)] if isinstance(left, list) else None}


def lock_owner(path):
    """The pid that holds the CLI's lock, None when there is no lock, -1 when it cannot be read (counted as held).
    menu-cli/1 v0.5.1 (analog_cli.py take_lock) makes the lock a FOLDER with an `owner` line ('analog <v> <verb>,
    pid N, <time>'); the CLI takes over the folder of a dead owner, so only a live pid holds it. A plain file (an
    older package or a run by hand) has the pid as its first line. Read only here; the gate clears a marker of a run that
    is over first (analog_runner.sweep_lock, B-124), never a live one."""
    p = Path(path)
    try:
        if p.is_dir():
            try:
                text = (p / 'owner').read_text(encoding='ascii', errors='replace')[:300]
            except FileNotFoundError:
                return -1               # the CLI is writing its owner line right now: held
            m = _LOCK_OWNER_PID.search(text)
            return int(m.group(1)) if m else -1
        text = p.read_text(encoding='ascii', errors='replace')[:200]
    except FileNotFoundError:
        return None
    except OSError:
        return -1
    m = _LOCK_PID.match(text)
    return int(m.group(1)) if m else -1


# -- the USB list (no adb, no DUML) --------------------------------------------------------------------------------------
def usb_census(nodes):
    """One entry per DJI USB device; every node with vendor 2CA3 counts, unknown ones and tinkerglass' layout too.
    `g3`: a Goggles 3 by the bus name or tinkerglass' layout; `adb`: the device is in ADB (service) mode by its PnP
    interfaces (winpnp.mode; nothing is opened)."""
    import device_profiles
    import winpnp
    devs = {}
    for n in nodes or ():
        if n.get('vid') != DJI_VID:
            continue
        key = (n['id'] if n.get('mi') is None else (n.get('parent') or n['id'])).upper()
        d = devs.setdefault(key, {'bus_name': '', 'hwids': [], 'nodes': []})
        if n.get('mi') is None and n.get('bus_name'):
            d['bus_name'] = n['bus_name']
        d['hwids'].extend(str(h).upper() for h in (n.get('hwids') or ()))
        d['nodes'].append({'mi': n.get('mi'), 'service': n.get('service') or '', 'name': n.get('name') or ''})
    out = []
    for key, d in devs.items():
        code, verdict = device_profiles.classify_usb(d['bus_name'], {})
        tg = any(rev in h for h in d['hwids'] for rev in TINKERGLASS_REVS)
        adb = winpnp.mode(d['nodes']) == 'adb'
        out.append({'key': key, 'bus_name': d['bus_name'], 'code': code, 'verdict': verdict, 'tinkerglass': tg,
                    'g3': tg or verdict == 'zv902', 'adb': adb,
                    'asks': len(devs) == 1 and not tg and verdict != 'zv902' and _asks_model(key, d, adb, nodes)})
    return out


def _asks_model(key, d, adb, nodes):
    """172 item 6: the one DJI device on USB named e3t-<serial> (a Goggles 3 switched on by its cable, or an Integra:
    name and interfaces cannot tell them apart) is a Goggles 3 candidate. In stock mode only with exactly the layout
    both share (device_profiles.asks_model): Check asks its model first (the identity request, nothing else before
    the answer). In service mode the adb identity (getprop, identity()) decides before anything is read."""
    import device_profiles
    import winpnp
    if (d['bus_name'] or '').split('-')[0].strip().lower() != device_profiles.E3T_NAME:
        return False
    if adb:
        return True
    try:
        dji = winpnp.dji_devices(list(nodes or ()))
    except Exception:  # noqa: BLE001 - a list that cannot be read: not a candidate
        return False
    dev = next((x for x in dji if str(x.get('instance_id') or '').upper() == key), None)
    return dev is not None and device_profiles.asks_model(dev, dji)


def chosen_name(value):
    """The bus name the page passed (the row chosen on the Goggles screen), or None for no choice."""
    if not isinstance(value, str) or not value.strip() or len(value) > NAME_CAP:
        return None
    return value.strip()


def usb_facts(census, chosen=None):
    """The panel's USB facts (no adb): which goggles it acts on. `chosen`: the bus name of the row chosen on the Goggles
    screen (None: the only Goggles 3 on USB). Other DJI devices may stay on USB; they are never addressed. Refused
    (`usb` other than 'goggles3'): two Goggles 3 ('two', adb cannot tell them apart), a chosen row that is not a
    Goggles 3 ('chosen_not_g3') or is not on USB ('chosen_gone'), another DJI device in ADB mode ('adb_other')."""
    g3 = [d for d in census if d['g3']]
    if chosen:
        named = [d for d in census if d['bus_name'] and d['bus_name'].lower() == chosen.lower()]
        if not named:
            return {'usb': 'chosen_gone', 'chosen': chosen}
        if len(named) > 1:
            return {'usb': 'two'}
        if not (named[0]['g3'] or named[0].get('asks')):
            return {'usb': 'chosen_not_g3', 'chosen': chosen}
        target = named[0]
    elif not census:
        return {'usb': 'none'}
    elif not g3 and len(census) == 1 and census[0].get('asks'):
        target = census[0]                          # item 6: its model is read on Check
    elif not g3:
        if len(census) > 1:
            return {'usb': 'no_goggles3'}
        d = census[0]
        if d['code'] in MODEL_NAMES:
            # T17-7 (#169 rule): the USB name never says the model; in ADB mode Check reads it (getprop only)
            return {'usb': 'model_unread', 'adb': bool(d['adb']), 'key': d['key'], 'bus': d['bus_name']}
        return {'usb': 'other_dji'}
    else:
        target = g3[0]
    if len(g3) > 1:
        return {'usb': 'two'}
    if any(d['adb'] for d in census if d is not target):
        return {'usb': 'adb_other'}
    f = {'usb': 'goggles3', 'guard': bool(target['tinkerglass']), 'bus': target['bus_name'], 'adb': bool(target['adb'])}
    if not target['g3']:
        f['asks'] = True            # item 6: a Goggles 3 candidate; Check asks the model before anything else
    return f


@contextlib.contextmanager
def pinned(bus):
    """SHRAMKO_GOGGLES = `bus` while service mode is raised (the launcher's own --goggles path: winpnp.pick_device and
    Goggles.open take only that device, Adb.find_goggles ties adb to it), then back as it was."""
    before = os.environ.get(GOGGLES_ENV)
    os.environ[GOGGLES_ENV] = bus
    try:
        yield
    finally:
        if before is None:
            os.environ.pop(GOGGLES_ENV, None)
        else:
            os.environ[GOGGLES_ENV] = before


# -- reading over adb ----------------------------------------------------------------------------------------------------
def getprop(adb, name):
    """One read-only getprop on the tied transport, 10 s; the answer with CR/LF stripped, '' on any failure."""
    try:
        out = adb.shell('getprop ' + name, timeout=GETPROP_TIMEOUT_S)
    except Exception:  # noqa: BLE001 - an adb that fails answers nothing
        return ''
    return (out or '').strip('\r\n') if isinstance(out, str) else ''


def strict_device(text):
    return text if _DEVICE.match(text or '') else None


def strict_incremental(text):
    return text if _DIGITS.match(text or '') else None


def one_adb_rows(adb):
    """Every row of `adb devices -l` [(serial, state, description)]: a question to the adb server only, no device is
    asked anything. Raises NotRead('adb') when adb cannot answer."""
    try:
        return list(adb.devices())
    except Exception as e:  # noqa: BLE001 - a broken adb answers nothing
        raise NotRead('adb', str(e)) from None


def one_adb(adb):
    """(serial, transport id) of the one device adb lists (one_adb_rows). Raises NotRead: 'adb_other' for more than one
    device in any state, 'no_adb' for none or one that is not ready or has no transport id."""
    rows = one_adb_rows(adb)
    if len(rows) > 1:
        raise NotRead('adb_other', '%d adb devices' % len(rows))
    if not rows:
        raise NotRead('no_adb')
    serial, state, desc = rows[0]
    m = _TRANSPORT.search(str(desc or ''))
    if state != 'device' or not serial or not m:
        raise NotRead('no_adb')
    if not ar.serial_ok(str(serial)):   # C3: a row without a usable serial is never asked; the CLI would refuse it
        raise NotRead('serial')
    return str(serial), m.group(1)


def identity(adb):
    """(serial, transport, device, incremental) of the one adb device, pinned by its transport id (every later adb
    command of `adb` goes with `-t`); raises NotRead. More than one adb device: refused before any device is asked.
    The model gate comes before the firmware read; nothing else is asked."""
    serial, transport = one_adb(adb)
    adb.serial, adb.transport = serial, transport
    device = strict_device(getprop(adb, 'ro.product.device'))
    if device is None:
        raise NotRead('model_unread')
    if device != GOGGLES3_DEVICE:
        raise NotRead('wrong_model', device)
    incremental = strict_incremental(getprop(adb, 'ro.build.version.incremental'))
    if incremental is None:
        raise NotRead('firmware_unread')
    return serial, transport, device, incremental


def identity_model(adb, product):
    """1.8.1: identity() for N3 / Goggles 2 goggles of a listed model: (serial, transport, product, incremental) of the
    one adb device, pinned by its transport id, only when ro.build.product is `product` and ro.product.device names the
    same model; raises NotRead ('wrong_model' for other goggles). Read-only getprop, as identity()."""
    serial, transport = one_adb(adb)
    adb.serial, adb.transport = serial, transport
    device = strict_device(getprop(adb, 'ro.product.device'))
    got = strict_device(getprop(adb, 'ro.build.product'))
    model = model_of(device=product)
    if got != product or model in ('g3', 'unknown') or model_of(device=device) != model:
        raise NotRead('wrong_model', got or '')
    incremental = strict_incremental(getprop(adb, 'ro.build.version.incremental'))
    if incremental is None:
        raise NotRead('firmware_unread')
    return serial, transport, product, incremental


def model_kept_on(shell, view=None):
    """1.8.1 "kept from another PC" on N3 / Goggles 2 goggles with a shell (the N3 PC screen, before its bridge): the
    paths of the channel's `models` writes for the product they answer (`getprop ro.build.product`) that exist on them,
    by one read-only `ls -d`. [] for a product no record lists, an unread product, no channel or no listed path.
    `view`: the channel (default: the last good copy, ChannelStore.cached())."""
    if view is None:
        view = ch.ChannelStore().cached()
    models = ((getattr(view, 'channel', None) or {}).get('models') or {}) if view is not None else {}
    try:
        product = strict_device((shell('getprop ro.build.product') or '').strip())
    except Exception:  # noqa: BLE001 - an adb that fails answers nothing
        return []
    m = models.get(product) if product else None
    # B-127 (1.10.1): a folder under /data/local/tmp is a staging folder that goes on a reboot, not a kept install, and
    # the N3 one (odji) is OpenN3Display's own. An N3 owner for whom OpenN3Display works has it, so counting it here
    # refused the very goggles 1.10.1 is meant to reach ("Analog FPV (Keep) is installed"). A really running Analog is
    # still caught by n3_screen's check_analog (its status file keeps changing); a kept install lives in /vendor.
    paths = sorted({ch._bare(w)[0] for fw in (m or {}).get('firmwares', {}).values() for v in fw['versions']
                    for w in v['writes'] if ch.model_write_allowed(w, product)
                    and not any(ch._under(ch._bare(w)[0], d) for d in ch.MODEL_TMP_ALLOWED_DIRS)})
    if not paths:
        return []
    try:
        out = shell('ls -d %s 2>/dev/null' % ' '.join(paths)) or ''
    except Exception:  # noqa: BLE001
        return []
    return [ln.strip() for ln in out.splitlines() if ln.strip() in paths]


def model_of(device=None, code=None):
    """T17-7: 'g3', 'n3', 'g2', 'integra' or 'unknown' from what the goggles answered: ro.product.device (`device`),
    else the identity answer's model code (`code`). Anything else, empty or unread is 'unknown' (not a Goggles 3)."""
    if isinstance(device, str) and device.strip():
        return PRODUCT_MODELS.get(device.strip().lower(), 'unknown')
    if isinstance(code, str) and code.strip():
        return CODE_MODELS.get(code.strip().lower(), 'unknown')
    return 'unknown'


def firmware_in(listing):
    """T17-7: the DJI firmware number (NN.NN.NNNN) in a `getprop` list: the first property whose name has 'version'
    (the rule of deploy_goggles3.firmware_of and n3_report.j_firmware), else None."""
    for ln in listing.splitlines() if isinstance(listing, str) else ():
        m = _PROP_LINE.match(ln)
        if m and 'version' in m.group(1) and _DJI_FW.match(m.group(2).strip()):
            return m.group(2).strip()
    return None


def model_status(model, firmware=None):
    """T17-7: the panel's status of goggles that read as `model` (row other_goggles, never an install offer): 'n3_fw'
    (the firmware the N3 analog is prepared for), 'n3' (another or an unread firmware), 'g2' (research), 'integra'
    (not possible yet); None for a Goggles 3 and for an unknown model."""
    if model == 'n3':
        return 'n3_fw' if firmware == N3_ANALOG_FW else 'n3'
    return {'g2': 'g2', 'integra': 'integra'}.get(model)


def read_other_model(adb, device, guard=False):
    """T17-7: goggles whose ro.product.device names a known model other than Goggles 3: their firmware by one more
    read-only getprop (the property list) and the not_goggles3 read; None for a Goggles 3 or an unknown device."""
    model = model_of(device=device)
    if model in ('g3', 'unknown'):
        return None
    try:
        listing = adb.shell('getprop', timeout=GETPROP_TIMEOUT_S)
    except Exception:  # noqa: BLE001 - an adb that fails: the firmware is not read
        listing = ''
    code = device.strip().lower().split('_')[-1]
    # 1.8.1 rule 1: the analog offer goes by `getprop ro.build.product` (the analog dispatcher's key), read in a shell on
    # the goggles; it counts only when it names the same model as ro.product.device. Read-only, like the list above
    product = strict_device(getprop(adb, 'ro.build.product'))
    product = product if product and model_of(device=product) == model else None
    return {'ok': False, 'why': 'not_goggles3', 'detail': code, 'firmware': firmware_in(listing), 'guard': guard,
            'product': product, 'incremental': strict_incremental(getprop(adb, 'ro.build.version.incremental'))}


class NotRead(Exception):
    def __init__(self, why, detail=''):
        super().__init__(why)
        self.why, self.detail = why, detail


# -- the A2 rows ---------------------------------------------------------------------------------------------------------
INSTALLED = frozenset(ar.INSTALLED_STATES)


# 172-keep-screen 1c: a person is never told to press Check my goggles by a text the row shows no Check for. The rows
# whose analog.row.* text asks for it, and the analog.code.* codes whose text does NOT (any other code does: its own
# text or analog.code.usb / analog.code.other, as shell.html anaCodeText picks them); tests/test_analog_dead_end_172.py
# pins both lists against gui/ui/i18n/en.json
CHECK_ROWS = frozenset(('adb_other', 'goggles3', 'dji_assistant', 'lock_held', 'removed', 'firmware_changed', 'not_read',
                        'not_restored', 'goggles3_asks', 'not_restored_other', 'running_outside'))
# 172-c review B1: panel-state.json key of the goggles a restore did not finish on (goggles_key(), the per-goggles facts'
# key); None or missing (a 1.7.1 fact, goggles without a unit serial in their bus name) = unknown goggles
RESTORE_ON = 'restore_on'
NO_CHECK_CODES = frozenset(('busy', 'consent', 'foreign', 'not_startable', 'pc_screen', 'run_live', 'write_verb',
                            'usb_guard', 'nothing_to_cancel', 'usage', 'refused', 'arguments', 'serial', 'no_browser',
                            'no_panel', 'not_ours', 'not_needed', 'started_outside'))
ROW_SAYS_CODES = frozenset(('usb_chosen_not_g3', 'usb_chosen_gone', 'usb_adb_other', 'usb_no_goggles3'))  # = ANA_ROW_SAYS

# 172 lead item 8 (analog v0.5.4 moved its install folder): its status says `ours` (installed by this package) and
# `ours_reason`; over an install of v0.5.0-v0.5.3 it says ours=false, ours_reason 'older_ours'. Only install, try and
# resume refuse that (code not_ours); end, remove and boot-off never ask, so every package of ours restores it.
OLDER_OURS, OTHER_TINKERGLASS = 'older_ours', 'other_tinkerglass'
NOT_OURS_VERBS = frozenset(('try', 'install'))      # the panel's verbs a package refuses over an older version's install
_REASON = re.compile(r'[a-z][a-z0-9_]{0,39}\Z')


def cli_ours(fin):
    """(ours_pkg, ours_reason) as a CLI answer said them, at the top level or in `result` (v0.5.4); None for a field
    left out (v0.5.0-v0.5.3) or not of the contract's form."""
    fin = fin if isinstance(fin, dict) else {}
    res = fin.get('result') if isinstance(fin.get('result'), dict) else {}
    pkg = next((d['ours'] for d in (fin, res) if isinstance(d.get('ours'), bool)), None)
    reason = next((d['ours_reason'] for d in (fin, res)
                   if isinstance(d.get('ours_reason'), str) and _REASON.match(d['ours_reason'])), None)
    return pkg, reason


def older_version_on(read):
    """Item 8 (d): an earlier analog version of ours is on the goggles (the package's own ours false, 'older_ours'):
    Try and Install are never sent (the package would refuse not_ours); Stop, Remove and Clean up still work."""
    r = read if isinstance(read, dict) else {}
    return r.get('ours_pkg') is False and r.get('ours_reason') == OLDER_OURS


def restore_needed(verb, read):
    """Lead 38 item 5 (device safety): does the goggles' read show that this restore verb is still needed? 'end' only
    on a Temporary that runs or our leftovers; 'remove' only on an installed or firmware-changed state or our
    leftovers; 'boot-off' only on 'on_at_power_on'. Never `end` on goggles that only have Keep."""
    r = read if isinstance(read, dict) else {}
    st = r.get('state')
    ours_left = st == 'leftovers' and r.get('ours') is True
    if verb == 'end':
        return st == 'temporary_until_power_off' or ours_left
    if verb == 'remove':
        return st in INSTALLED or st == 'firmware_changed' or ours_left
    if verb == 'boot-off':
        return st == 'on_at_power_on'
    return False


def restore_needed_unknown(verb, read):
    """172-c B1: the restore rule for a not_restored fact of unknown goggles (saved by 1.7.1, or goggles without a unit
    serial): the fresh read itself must need it, and a Keep install (an installed state, its boot setting) never counts:
    it may be the person's own setup on other goggles; its row offers the person's own Remove and boot switch."""
    r = read if isinstance(read, dict) else {}
    return restore_needed(verb, r) and r.get('state') in ('temporary_until_power_off', 'leftovers') \
        and not outside_temporary(r)      # 172-c round 2: a Temporary that is not ours never gets `end` from a keyless fact


WAY_OUT_VERBS = frozenset(('end', 'remove', 'boot-off'))     # 172-c M1: gated on the write gate's fresh status


def meaningful_now(verb, read, held=False):
    """172-c M1: the person's own End (Clean up) / Remove / boot switch off makes sense on this read: End on a running
    Temporary or our leftovers; Remove on an installed or firmware-changed state or leftovers, or while `held` (an
    unfinished install/remove, or a fact of these goggles that only a restored Remove clears: the D2 way out);
    boot-off on 'on_at_power_on'. Other verbs: their own gates."""
    r = read if isinstance(read, dict) else {}
    st = r.get('state')
    if verb == 'end':
        return restore_needed('end', r)
    if verb == 'remove':
        return st in INSTALLED or st in ('firmware_changed', 'leftovers') or bool(held)
    if verb == 'boot-off':
        return st == 'on_at_power_on'
    return True


def outside_temporary(read):
    """172-c m1: an ok read of a Temporary that is not ours (tinkerglass' own, ours_reason other_tinkerglass, or a label
    that is not ours; a read that does not say `ours` at all is not judged here)."""
    r = read if isinstance(read, dict) else {}
    return bool(r.get('ok')) and r.get('state') == 'temporary_until_power_off' \
        and (bool(r.get('foreign')) or r.get('ours') is False)


def try_left_up(read):
    """Lead 38 item 7: an ok read that shows a Try session of ours (another run left it up): Stop ends it."""
    r = read if isinstance(read, dict) else {}
    return bool(r.get('ok')) and r.get('ours') is True and r.get('state') in ('temporary_until_power_off', 'leftovers')


def asks_check(code):
    """True when the text the page shows for this panel code tells the person to press Check my goggles."""
    base = str(code or '').split(':')[0]
    return bool(base) and base not in NO_CHECK_CODES and base not in ROW_SAYS_CODES


def choose_row(f):
    """The A2 row for facts `f` (a dict; see tests/fixtures/analog/a2_rows.json): {'row', 'primary', 'actions',
    'banner', 'try_only', 'params'}. First match wins, in the order of the spec's table. 1c: `check` joins the actions
    of a row whose text, or a code in f['codes'] (the answer's code, the last code) whose text, asks for Check."""
    r = _choose_row(f)
    codes = f.get('codes') or ()
    if r['primary'] != 'check' and 'check' not in r['actions'] \
            and (r['row'] in CHECK_ROWS or any(asks_check(c) for c in codes)):
        r['actions'].append('check')
    return r


def _choose_row(f):
    params = {}
    banner = {'check_failed': 'check_failed', 'offline': 'offline'}.get(f.get('channel_problem'))
    try_only = f.get('channel_problem') == 'offline' or not f.get('install_allowed', True)

    def row(name, primary=None, actions=(), **p):
        params.update(p)
        acts = [a for a in actions if not (try_only and a in ('install', 'update'))]
        return {'row': name, 'primary': primary, 'actions': acts, 'banner': banner, 'try_only': try_only,
                'params': params}

    if f.get('journal_live') or f.get('runner') == 'write':
        return row('run_live')
    if f.get('channel_problem') == 'contract_newer':
        return row('contract_newer', 'update_program')
    usb = f.get('usb')
    if usb == 'none':
        return row('none')
    if usb == 'two':
        return row('two')
    if usb in ('chosen_not_g3', 'chosen_gone'):      # the person picks another row on the Goggles screen
        return row(usb, chosen=f.get('chosen'))
    if usb == 'adb_other':
        return row('adb_other', 'check')
    if usb == 'no_goggles3':
        return row('no_goggles3')
    if usb == 'other_goggles':
        return row('other_goggles', 'ask_analog', model=f.get('model'), code=f.get('code'))
    if usb == 'model_unread':           # T17-7: not a Goggles 3 by its USB name; the model only by Check's getprop
        r = f.get('read') or {}
        r = r if r.get('usb_key') == f.get('key') else {}   # a read of this very device only
        if not (r.get('model') and f.get('adb')):
            # 1.8.1: a read of a model the channel's `models` lists goes on below, exactly as a Goggles 3 read
            if r.get('why') == 'not_goggles3':
                return _other_row(row, r)
            if r.get('why') == 'adb_other':
                return row('adb_other', 'check')
            if not f.get('adb') and f.get('model_needs'):
                # 1.8.1 rule 4: no shell (stock N3 / Goggles 2, no root): what is needed, nothing sent to the goggles
                return row('model_no_shell', None, need=N3_ANALOG_FW, needs=list(f['model_needs']))
            return row('model_unread', 'check' if f.get('adb') else None, need=N3_ANALOG_FW)
    elif usb != 'goggles3':
        return row('other_dji')
    r = f.get('read') or {}
    if usb == 'model_unread':
        r = r if r.get('usb_key') == f.get('key') else {}
    older = bool(r) and r.get('known') and not r.get('main_fw')
    if f.get('not_restored_other') and not r and f.get('runner') != 'try':
        # 172-c B1: the restore that did not finish was on other goggles; these get nothing for it, a Check reads them
        return row('not_restored_other', 'check')
    if f.get('not_restored') and f.get('runner') != 'try':
        # a way out that did not restore: its own row (Try again, report) even when the Temporary still runs
        return row('not_restored', 'retry_restore', ['report'])
    if outside_temporary(r) and f.get('runner') != 'try':
        # 172-c m1: a Temporary started outside this program (tinkerglass' own web app, another label): no Stop (this
        # program never ends it), no Check loop; it ends when the goggles are switched off
        return row('running_outside', 'check')
    if f.get('runner') == 'try' or r.get('state') == 'temporary_until_power_off':
        return row('running_older' if older else 'running', 'stop')
    if f.get('pc_screen'):
        return row('pc_screen', 'stop_pc_screen')
    if f.get('dji_assistant'):
        return row('dji_assistant', 'check')
    if f.get('lock_held'):
        return row('lock_held')
    if not r:
        if not f.get('channel_present'):
            return row('internet_once', 'retry', size_mb=f.get('size_mb'))
        if f.get('asks'):           # item 6: an e3t-<serial> device; its model is read on Check, nothing sent before
            return row('goggles3_asks', 'check')
        return row('goggles3', 'check', size_mb=f.get('size_mb'))
    if not r.get('ok'):
        if r.get('why') == 'not_goggles3':                  # item 6: it answered another model: nothing else sent
            return _other_row(row, r)
        if r.get('why') in ('adb_other', 'wrong_model'):    # adb lists more than one device, or not a Goggles 3
            return row('adb_other', 'check')
        return row('not_read', 'check', why=r.get('why'))
    state = r.get('state')
    if r.get('foreign') or (state == 'leftovers' and not r.get('ours')):
        return row('foreign')
    if f.get('unfinished'):
        return row('unfinished', 'remove', verb=f.get('unfinished'))
    # D20: tinkerglass' guard makes the row 'guard' whatever the read's state (not_installed, leftovers, firmware_changed,
    # unknown firmware, no channel); USB off, plus Remove only when the analog is installed (firmware_changed counts:
    # DJI updated the firmware after Keep, the analog's files are still there and Remove is the way out); never start,
    # install, update or boot_switch
    if f.get('guard') or (state in INSTALLED and r.get('usb_at_power_on')):
        return row('guard', 'usb_off', ['remove'] if state in INSTALLED or state == 'firmware_changed' else [])
    if state == 'firmware_changed':
        return row('firmware_changed', 'remove')
    if not f.get('channel_present'):
        return row('internet_once', 'retry', size_mb=f.get('size_mb'))
    if not r.get('known'):
        return row('fw_unknown', 'tell_firmware', ['remove'] if state in INSTALLED else [],
                   fw=r.get('incremental'), fw_list=list(r.get('fw_list') or []))
    if state == 'leftovers':
        return row('leftovers', 'clean_up')
    if state in INSTALLED:
        if r.get('withdrawn'):
            return row('installed_withdrawn', 'remove', reason=r['withdrawn'].get('reason'),
                       version=r['withdrawn'].get('next_version'))
        newer = r.get('newer')
        if newer and r.get('model') and not r['model'].get('update'):
            # 1.8.1: a model whose restart this program cannot follow (N3: root ADB is opened again each power-on): no
            # Update; the text says Remove, then Keep
            return row('installed_newer_model', None, ['boot_switch', 'remove'], old=r.get('installed_version'),
                       new=newer.get('version'))
        if newer:
            return row('update', 'update', ['remove', 'boot_switch'], old=r.get('installed_version'),
                       new=newer.get('version'), headline=newer.get('headline'))
        return row('installed', None, ['boot_switch', 'remove'], version=r.get('installed_version'))
    if f.get('removed') and r.get('needs_power_cycle'):
        return row('removed')
    if older_version_on(r):
        # item 8 (d): an earlier version of ours is on the goggles; this version neither starts nor installs over it.
        # A Temporary shows 'running' (Stop) above, Keep the installed rows (Remove, Update); here: Remove first
        return row('older_ours', 'remove')
    # D2: a Check never clears a fact; goggles that read back with one still stored (Keep, Try, power cycle) get Remove
    # as the way out: a restored Remove whose read-back says stock_now clears them
    held = ['remove'] if f.get('held') else []
    cards = list((r.get('main') or {}).get('cards') or [])
    if not cards:
        if r.get('model'):
            # 1.8.1 review 39 H1: no runnable version of this model (no `writes` in the record, or writes outside its
            # rule): no Keep and no Try, the text says there is no analog for this model yet
            return row('model_no_analog', None, held)
        if older:
            return row('older_not_startable', None, held, fw_name=r.get('fw_name'))
        return row('nothing_startable', 'tell_firmware', held, fw_name=r.get('fw_name'))
    if older:
        return row('ready_older', 'start', ['start'] + held, fw_name=r.get('fw_name'))
    # T17-4 (owner 17.12): Keep is the default offer, so Install is the primary whenever Keep is open; Try stays the
    # second choice, and the only one when Keep is not allowed (offline, install_allowed false). Gates unchanged.
    acts = (['install'] if 'permanent' in cards else []) + ['start'] + held
    ready = row('ready', 'start', acts, fw_name=r.get('fw_name'), version=(r.get('main') or {}).get('version'))
    if 'install' in ready['actions']:
        ready['primary'] = 'install'
    return ready


def _other_row(row, r):
    """T17-7: goggles that answered a model other than Goggles 3 (getprop or the identity answer): the honest status of
    that model (model_status) and the firmware read, only Ask for analog; never Keep, Try, Update or Remove.
    1.8.1: only for a model the channel's `models` does not list (a listed one gets the Goggles 3 rows)."""
    code = r.get('detail')
    return row('other_goggles', 'ask_analog', model=MODEL_NAMES.get(code), code=code,
               status=model_status(model_of(code=code), r.get('firmware')), fw=r.get('firmware'), need=N3_ANALOG_FW)


# -- the API ---------------------------------------------------------------------------------------------------------------
def _default_usb_nodes():
    import winpnp
    return winpnp.usb_nodes()


def _default_guard():
    import tinkerglass_guard
    return tinkerglass_guard.present(log=None)


def _default_assistant():
    import winpnp
    return list(winpnp.dji_assistant_processes())


def _default_adb_path():
    import deploy_goggles3
    return deploy_goggles3.find_adb(log=lambda *_a, **_k: None)


def _default_adb_factory(path):
    import deploy_goggles3
    return deploy_goggles3.Adb(path)


def _default_adb_version(path):
    r = subprocess.run([str(path), 'version'], capture_output=True, text=True, timeout=20,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    return ch.parse_adb_version(r.stdout or '')


def _default_reach(adb, limit_s=None):
    """Service mode as the PC screen's Start raises it (the launcher's own path, Windows), except that the panel never
    closes DJI Assistant 2: on a busy claim with it open the reach ends and the panel refuses (lead item 3). `limit_s`:
    the whole reach ends after that many seconds (lend()); None, the panel's own steps: no limit."""
    import shramko_goggles_link as sl
    try:
        if limit_s is None:
            sl.reach_service_mode(adb, close_assistant=False)
        else:
            sl.reach_within(adb, 1, {'close_assistant': False}, limit_s, total_s=limit_s)
    except sl.Fatal as e:
        try:
            assistant = bool(_default_assistant())
        except Exception:  # noqa: BLE001
            assistant = False
        raise NotRead('dji_assistant' if assistant else 'reach', str(e)) from None


def _default_ask_model(bus):
    """172 item 6: the model of the one e3t device by the identity request (00/ff), through the stream path's own
    goggles_usb: Goggles.open of the pinned bus name opens it as unknown (device_profiles.asks_model, ask_every_open,
    never a driver setup), detect() sends a link not known as zv902 the identity request and nothing more when it
    answers another model. The model code the answer named ('zv902', 'zv901', ...), else None (silence, no driver,
    not opened, two answers that disagree)."""
    import goggles_usb
    try:
        g = goggles_usb.Goggles.open(bus_name=bus)
    except goggles_usb.NotGoggles3 as e:
        return e.code or None
    except Exception:  # noqa: BLE001 - not opened: the model is not read
        return None
    if getattr(g, 'adb_mode', False) or not getattr(g, 'asked', False):
        return None                 # not the asks path (service mode, or another device than the candidate)
    try:
        info = g.detect()
    except Exception:  # noqa: BLE001 - busy, gone: the model is not read
        return None
    codes = {getattr(link, 'model_code', None) for link in g.links} - {None}
    if isinstance(info, dict) and info.get('refused'):
        codes.add(info.get('device_id'))
    return codes.pop() if len(codes) == 1 else None


class AnalogApi:
    """jsapi namespace `analog` (see the module text). Everything that touches the PC or the goggles is injectable:
    `usb_nodes()`, `guard()` (tinkerglass_guard.present), `assistant()` (DJI Assistant 2 processes, read only),
    `adb_path`, `adb_factory(path)`, `adb_version(path)`, `reach(adb[, limit_s])` (the seconds: lend() only),
    `ask_model(bus)` (item 6: the identity request to an e3t candidate), `channel()` -> ChannelView, `packages`
    (PackageStore), `runner` (analog_runner.Runner; its `adb_devices` and `on_event` are set here), `session_busy()`
    (the PC screen's Session.busy), `pid_alive(pid)`, `cli_adb(path, version)` (analog_runner.adb_copy)."""

    def __init__(self, *, runner, packages, channel, usb_nodes=None, guard=None, assistant=None, adb_path=None,
                 adb_factory=None, adb_version=None, reach=None, session_busy=None, pid_alive=None, cli_adb=None,
                 slot=None, emit=None, opener=None, ask_model=None):
        self._runner = runner
        self._ask_model = ask_model or _default_ask_model
        self._open = opener or _default_open
        self._packages = packages
        self._channel = channel
        self._usb_nodes = usb_nodes or _default_usb_nodes
        self._guard = guard or _default_guard
        self._assistant = assistant or _default_assistant
        self._adb_path = adb_path
        self._adb_factory = adb_factory or _default_adb_factory
        self._adb_version_of = adb_version or _default_adb_version
        self._reach = reach or _default_reach
        self._session_busy = session_busy or (lambda: False)
        self._pid_alive = pid_alive or (lambda pid: ar.process_start_time(pid) is not None)
        self._cli_adb = cli_adb or (lambda path, version: ar.adb_copy(path, version))
        self._slot = slot if slot is not None else SLOT
        self._emit = emit
        self._lock = threading.Lock()
        self._state = 'idle'
        self._still_working = False
        self._view = None
        self._usb = {'usb': 'none'}
        self._usb_guard = False                         # the USB list's own guard at the last look (7r)
        self._bus = self._run_key = self._pre = None     # D2: bus name of the chosen goggles, its key at a spawn
        self._chosen = None             # the row chosen on the Goggles screen (bus name) at the last open/check
        self._pin = None                # (serial, transport, bus key, choice) of the Goggles 3 identity last verified
        self._read = None
        self._read_at, self._read_seq, self._nr_seq = None, 0, 0     # 172 items 5, 7: age and order of the read
        self._seq = itertools.count(1)
        self._gates = {}
        self._adb = None
        self._adb_ver = None
        self._pending_stop = False
        self._cancel = threading.Event()
        self._update = None             # Update in progress: {'old', 'new', 'offer'}
        self._sleep, self._clock = time.sleep, time.monotonic
        self._step = None
        self._history = []
        self._last_code = None
        self._last = None               # run_facts() of the last verb the panel ran (or of its refusing status)
        self._pkg = self._run_version = None
        self._stay = None               # lane 1103: {'state', 'text', 'at'} while the goggles must stay on
        self._left_run = None           # (run folder, what its log said) of a run that another window left
        self._looked = False            # the first look for such a run is done
        self._ending = False            # closing() was called: no new verb starts from here
        self._follower = None           # the thread of Install's own second step (_follow), which still may
        self._state_path = Path(runner.base) / PANEL_STATE
        self._saved = self._load()
        runner.adb_devices = self._adb_devices
        runner.on_event = self._on_event

    # -- persisted facts (not restored, unfinished, a Try that may still be up) ------------------------------------
    def _load(self):
        try:
            d = json.loads(self._state_path.read_text(encoding='utf-8'))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self, **kw):
        if not self._saved.get(ANALOG_SEEN) and any(kw.get(k) for k in (KEEP_FACTS, POWER_CYCLE_FACTS, 'try_up',
                                                                         CYCLE_UNKNOWN, 'keep')):
            kw[ANALOG_SEEN] = True
        self._saved.update(kw)
        try:
            ar._write_atomic(self._state_path, json.dumps(self._saved, sort_keys=True))
        except OSError:
            pass

    # -- state -------------------------------------------------------------------------------------------------------
    def _set(self, state, **extra):
        self._state = state
        self._history.append(state)
        del self._history[:-20]
        if self._emit is not None:
            try:
                self._emit('analog', dict(self.snapshot(), **extra))
            except Exception:  # noqa: BLE001 - a broken window never stops a run
                pass

    def stay_on(self):
        """None, or why the goggles must stay on and connected: {'state': 'on'} from the package's KEEP THE GOGGLES ON until
        its OVER, {'state': 'unsure', 'left_s'} for STAY_MORE_S after its NOT SURE or after a run that ended without
        either; 'text' is the package's own line. A run that another window left is read from its log. No adb."""
        if not self._runner.busy():
            self._look_left_run()
        s = self._stay
        if s is None:
            return None
        left = STAY_MORE_S - (self._clock() - s['at']) if s['state'] == ar.STAY_UNSURE else None
        if left is not None and left <= 0:
            if self._stay is s:
                self._stay = None
            return None
        return {'state': s['state'], 'text': s['text'], 'left_s': None if left is None else round(left, 1)}

    def _stay_said(self, state, text=None):
        self._stay = (None if state == ar.STAY_OVER else
                      {'state': state, 'text': _plain(text), 'at': self._clock()})

    def _just_died(self):
        """The folder of a run that ended with its window less than STAY_MORE_S ago (its record is still there), or None."""
        run_dir = (self._runner.journal.read() or {}).get('run_dir')
        try:
            return run_dir if time.time() - (Path(run_dir) / ar.RUN_LOG).stat().st_mtime < STAY_MORE_S else None
        except (OSError, TypeError, ValueError):
            return None

    def _look_left_run(self):
        rec = self._runner.journal.live()
        run_dir = rec.get('run_dir') if rec is not None else (self._left_run or (None,))[0]
        if rec is None and not self._looked:
            run_dir = self._just_died()
        self._looked = True
        if not isinstance(run_dir, str):
            return
        said = ar.stay_in(ar.log_text(run_dir))
        if rec is None and said == ar.STAY_ON:
            said = ar.STAY_UNSURE           # it ended while the goggles had to stay on
        if said is not None and self._left_run != (run_dir, said):
            self._stay_said(said)
        self._left_run = (run_dir, said) if rec is not None else None

    def snapshot(self, code=None):
        # 6b-2: `news` (A1 items 1 and 5) and `read` (the check's view: fw_name, cards with their texts and writes,
        # other versions) are data for the page, shown with textContent only
        # `goggles`: the bus name of the goggles the panel acts on (None: no Goggles 3 it may act on)
        # `code` (172 1c): the code of the answer this snapshot goes with; its text and the last code's choose the row's
        # Check too (choose_row)
        f = dict(self.facts(), codes=[c for c in (code, self._last_code) if c])
        return {'state': self._state, 'still_working': self._still_working, 'step': self._step,
                'last_code': self._last_code, 'last': self._last, 'row': choose_row(f),
                'news': self._news(), 'read': self._read, 'stay_on': self.stay_on(),
                'charge_first': writes_system_memory(self._read),
                'goggles': (self._bus or None) if self._usb.get('usb') == 'goggles3' else None}

    def _news(self):
        """What's new: the recommended version for the firmware the check read; before a check the newest Goggles 3
        firmware's recommended one. Texts only (headline, status_text, the channel's limits lines, notes_url)."""
        v = self._view
        if v is None or not v.channel:
            return None
        r = self._read or {}
        main, fw_name = (r.get('main'), r.get('fw_name')) if r.get('known') else (None, None)
        if main is None and r.get('known'):
            return None                 # a known firmware without a main entry: never another firmware's version
        if main is None:
            fws = [fw for fw in v.channel['firmwares'].values() if fw['device'] == GOGGLES3_DEVICE]
            if not fws:
                return None
            top = max(fws, key=lambda fw: int(fw['incremental']))
            g = v.for_goggles(GOGGLES3_DEVICE, top['incremental'])
            main, fw_name = (_card(g.get('main')), g.get('fw_name')) if g.get('known') else (None, None)
        if not main:
            return None
        return {'version': main['version'], 'headline': main.get('headline'), 'status_text': main.get('status_text'),
                'limits': list(main.get('limits') or [])[:6], 'notes_url': main.get('notes_url'),
                'colour': main.get('colour'), 'fw_name': fw_name, 'source': v.source,
                'date': str(v.channel.get('published') or '')[:10]}

    def more(self):
        """"More on GitHub" (A1 item 13), the panel's only link out: the shown version's notes_url (the channel allows
        it only under the analog repository), else the repository. The page never passes an address."""
        n = self._news() or {}
        url = n.get('notes_url')
        if not (isinstance(url, str) and ch.notes_url_ok(url)):
            url = ch.ANALOG_REPO_URL
        try:
            opened = self._open(url)
        except Exception:  # noqa: BLE001 - no browser: the page says so
            opened = False
        return ok(url=url) if opened is not False else fail('no_browser', url=url)

    def facts(self):
        v = self._view
        cur = self._runner.current
        f = dict(self._usb)
        f.update(self._gates)
        nr = bool(self._saved.get('not_restored'))
        other = nr and self._restore_elsewhere()
        f.update({'journal_live': not self._runner.busy() and self._runner.journal.live() is not None,
                  'runner': None if cur is None else ('write' if cur.write else ('try' if cur.verb == 'try'
                                                                                  else None)),
                  'channel_present': bool(v is not None and v.channel),
                  'channel_problem': v.problem if v is not None else None,
                  'install_allowed': bool(v is not None and v.install_allowed),
                  'not_restored': nr and not other, 'not_restored_other': other,
                  'unfinished': self._saved.get('unfinished'),
                  'removed': self._saved.get('last') == 'remove',
                  'held': keep_gate(self._saved, self._bus, key=self._key()) is not None,
                  'size_mb': self._size_mb(), 'read': self._read})
        # 1.8.1: the needs the channel's `models` names (row model_no_shell for goggles with no shell yet)
        models = (v.channel or {}).get('models') or {} if v is not None else {}
        f['model_needs'] = sorted({m['needs'] for m in models.values() if m.get('needs') in ch.MODEL_NEEDS})
        return f

    def _size_mb(self):
        v = self._view
        if v is None or not v.channel:
            return None
        g = v.for_goggles(GOGGLES3_DEVICE, max((fw['incremental'] for fw in v.channel['firmwares'].values()
                                                if fw['device'] == GOGGLES3_DEVICE), key=int, default='0'))
        main = g.get('main') if g.get('known') else None
        return round(main['zip_size'] / 1e6, 1) if main else None

    def status(self):
        return ok(**self.snapshot())

    def _fail(self, code):
        """fail(code) with the snapshot that goes with it (its row shows Check when the code's text asks for it)."""
        return fail(code, **self.snapshot(code))

    # -- gates before any adb --------------------------------------------------------------------------------------------
    def _gate(self, for_ar=False):
        """The reasons not to touch the goggles now, asked without adb. Fills self._gates for the row. `for_ar`: the AR
        program itself asks (`lend`), so its own flight is no reason."""
        g = {'pc_screen': False, 'dji_assistant': False, 'lock_held': False}
        self._gates = g
        if self._no_more():
            return 'busy'
        if self._runner.busy() or self._runner.journal.live() is not None:
            return 'run_live'
        if self._session_busy():
            g['pc_screen'] = True
            return 'pc_screen'
        try:
            if self._assistant():
                g['dji_assistant'] = True
                return 'dji_assistant'
        except Exception:  # noqa: BLE001 - the process list cannot be read: not a reason to go on blind
            g['dji_assistant'] = True
            return 'dji_assistant'
        ar.sweep_lock(self._runner.lock_path, self._pid_alive)      # B-124: a marker of a run that is over never blocks the buttons
        pid = lock_owner(self._runner.lock_path)
        if pid is not None and (pid < 0 or self._pid_alive(pid)):
            g['lock_held'] = True
            return 'lock_held'
        if not for_ar and _ar_flies():                  # the AR program flies with them (the same row and text)
            g['lock_held'] = True
            return 'lock_held'
        return None

    def _choose(self, goggles):
        """The row chosen on the Goggles screen, as the page passed it (None: no row). Another choice than the one the
        last read was made for drops that read: the next action needs a Check of the goggles now chosen. While a run
        lives or a Try session is up the choice stays: Stop ends the Temporary on the goggles it runs on."""
        name = chosen_name(goggles)
        if name == self._chosen or self._runner.busy() or self._runner.session:
            return
        self._chosen = name
        self._read = None
        self._pin = None                # the verified transport belonged to the old choice

    def _look_usb(self):
        """The USB list (no adb); `_bus`: the Windows bus name of the Goggles 3 the panel acts on (the chosen row, else
        the only Goggles 3; usb_facts), None when it may act on none (D2: its unit serial keys the facts; '' or None =
        unknown key)."""
        try:
            census = usb_census(self._usb_nodes())
            self._usb = usb_facts(census, self._chosen)
            self._bus = self._usb.get('bus') if self._usb.get('usb') == 'goggles3' else None
        except Exception:  # noqa: BLE001
            self._usb, self._bus = {'usb': 'none'}, None
        # 7r: what the USB list says now, kept apart; a read decides its guard from this and tinkerglass_guard.present()
        # only, never from an earlier read (the D19 copy below is for the row and the actions)
        self._usb_guard = bool(self._usb.get('guard'))
        # 172-c M1: goggles that left USB (or other goggles now) may come back switched off and on: their read is
        # dropped (the next action checks first); kept while a run, a Try session or an Update's wait owns it
        r = self._read
        if r and r.get('ok') and 'bus_key' in r and self._state not in BUSY_STATES and not self._runner.busy() \
                and self._runner.session is None and not self._on_usb(r):
            self._read = None
        # D19: the guard the read took (tinkerglass_guard.present(), another source than the USB list) is kept here,
        # in the one place every look passes through, while the bus key is the one the read answered for
        r = self._read
        if r and r.get('ok') and r.get('guard') and 'bus_key' in r and self._usb.get('usb') == 'goggles3' \
                and bus_key(self._bus) == r['bus_key']:
            self._usb['guard'] = True
        return self._usb

    def _refresh_channel(self):
        try:
            self._view = self._channel()
        except Exception:  # noqa: BLE001 - the store answers problems itself; a crash is "offline"
            self._view = None
        if self._view is not None and self._adb_ver is not None:
            self._view.adb_version = self._adb_ver
        return self._view

    def open(self, goggles=None):
        """The panel opens: the USB list and the channel only, no adb. `goggles`: the bus name of the row chosen on the
        Goggles screen (None: no row chosen)."""
        with self._lock:
            if self._state in BUSY_STATES:
                return ok(**self.snapshot())
            self._choose(goggles)
        self._look_usb()
        self._refresh_channel()
        return ok(**self.snapshot())

    # -- adb ---------------------------------------------------------------------------------------------------------------
    def _adb_obj(self):
        if self._adb is None:
            path = self._adb_path if self._adb_path is not None else _default_adb_path()
            self._adb_path = path
            self._adb = self._adb_factory(path)
        return self._adb

    def _adb_devices(self):
        """For the runner, before every CLI run (status, each verb, the status after a restore, the Stop's end): [the
        serial] of the Goggles 3 the last identity verified, only when all of it holds again now, else [] (nothing is
        started): the goggles it was chosen as are still the one Goggles 3 on the USB list under the same bus key, no
        other DJI device is in ADB mode, adb lists exactly one device, on that transport id, and its ro.product.device
        read again over that transport is e3t_zv902."""
        pin = self._pin
        if not pin:
            return []
        serial, transport, key, chosen = pin
        try:
            f = usb_facts(usb_census(self._usb_nodes()), chosen)
            pm = getattr(self, '_pin_model', None)      # 1.8.1: the listed model the pin was taken for
            listed = f.get('usb') == 'model_unread' and f.get('adb') and pm and model_key(pm, f.get('bus')) == key
            if not listed and (f.get('usb') != 'goggles3' or bus_key(f.get('bus')) != key):
                return []
            adb = self._adb_obj()
            if one_adb(adb) != (serial, transport):
                return []
            adb.serial, adb.transport = serial, transport
            if listed:      # 1.8.1: the listed model read again (ro.build.product and the model of ro.product.device)
                if strict_device(getprop(adb, 'ro.build.product')) != pm \
                        or model_of(device=strict_device(getprop(adb, 'ro.product.device'))) != model_of(device=pm):
                    return []
            elif strict_device(getprop(adb, 'ro.product.device')) != GOGGLES3_DEVICE:
                return []
        except Exception:  # noqa: BLE001 - NotRead or a broken list: no device, nothing starts
            return []
        return [serial]

    def _reach_chosen(self, adb, *limit_s):
        """Service mode on the chosen Goggles 3 only. Before it, adb's device list (the adb server only): a device in
        it that is not the chosen goggles in ADB mode by the USB list (more than one, or one while the goggles are in
        stock mode) refuses, so the reach's own adb reads never ask another device. The reach runs with the chosen bus
        name pinned (`pinned`): the USB open and the DUML go to that device only. `limit_s`: lend()'s only."""
        rows = one_adb_rows(adb)
        if len(rows) > 1 or (rows and not self._usb.get('adb')):
            raise NotRead('adb_other', '%d adb devices' % len(rows))
        if not self._bus:               # no bus name to pin the reach to: never a device the reach would guess
            raise NotRead('no_name')
        if self._usb.get('asks'):
            # item 6: a Goggles 3 candidate (e3t-<serial>). In service mode nothing goes over USB: identity()'s getprop
            # model gate decides. In stock mode first the identity request alone, as the stream path asks it
            # (goggles_usb's asks path); the reach (service mode) only after the answer "ZV902"
            if self._usb.get('adb'):
                return
            with pinned(self._bus):
                model = self._ask_model(self._bus)
            if model != GOGGLES3_CODE:
                raise NotRead('not_goggles3' if model in MODEL_NAMES else 'model_unread', str(model or ''))
        with pinned(self._bus):
            self._reach(adb, *limit_s)

    def lend(self, adb_path, before=None):
        """The AR program on this PC asks for the goggles (gui/argates_goggles.py): service mode on the one Goggles 3,
        through this panel's own gates, its slot and its pinned reach. `adb_path`: another adb than the bundled one, whose
        server would end with this window; `before()` runs first, with the slot taken. The reach ends after LEND_S: whoever
        asked waits at another program, and nothing goes to goggles that wake up later. None, or why not."""
        with self._lock:
            if self._state in BUSY_STATES:
                return 'busy'
            self._look_usb()
            why = self._gate(for_ar=True)
            if why is None and self._usb['usb'] != 'goggles3':
                why = 'usb_' + self._usb['usb']
            if why is None and not self._slot.take(self, self._session_busy):
                why = 'pc_screen'
            if why is not None:
                return why
            was = self._state
            self._set('checking')
        try:
            if before is not None:
                before()
            adb = self._adb_factory(adb_path)
            self._reach_chosen(adb, LEND_S)
            adb.serial, adb.transport = one_adb(adb)
            return None if strict_device(getprop(adb, 'ro.product.device')) == GOGGLES3_DEVICE else 'not_goggles3'
        except NotRead as e:
            return e.why
        except Exception:  # noqa: BLE001 - whatever broke, the panel is not left in `checking`
            return 'error'
        finally:
            self._set(was)
            self._slot.release(self)

    def _bundled_version(self):
        if self._adb_ver is None:
            self._adb_ver = self._adb_version_of(self._adb_path)
            if self._view is not None:
                self._view.adb_version = self._adb_ver
        return self._adb_ver

    # -- Check my goggles ----------------------------------------------------------------------------------------------
    def check(self, goggles=None):
        """Check my goggles on the row chosen on the Goggles screen (`goggles`, its bus name; None: no row chosen, the
        only Goggles 3 on USB)."""
        with self._lock:
            if self._state in BUSY_STATES:
                return self._fail('busy')
            self._choose(goggles)
            self._look_usb()
            why = self._gate()
            # T17-7: not a Goggles 3 by its USB name but in ADB mode already: Check reads its model (getprop) only
            model_only = why is None and self._usb['usb'] == 'model_unread' and bool(self._usb.get('adb'))
            if why is None and self._usb['usb'] != 'goggles3' and not model_only:
                why = 'usb_' + self._usb['usb']
            if why is None and not self._slot.take(self, self._session_busy):
                self._gates['pc_screen'] = True
                why = 'pc_screen'
            if why is not None:
                return self._fail(why)
            self._read = None
            self._cancel.clear()
            self._set('checking')
        code = None
        try:
            if model_only:
                self._read = self._read_model_only()
                if not self._read.get('ok'):        # not a listed model: its 1.8.0 row, nothing else asked
                    self._set('idle')
                    return ok(**self.snapshot())
            else:
                self._refresh_channel()
                self._read = self._read_goggles()
            if self._read.get('ok'):
                self._mark_read()
            if self._read.get('ok'):
                # D15 (14.12 (3)): USB again after the status read (no adb); other goggles than the key taken before
                # the read (unplugged, swapped, a layout change): no fact is noted from it, the goggles changed
                key_before = self._read.get('bus_key')
                self._look_usb()
                if self._key() != key_before:
                    self._read = {'ok': False, 'why': 'changed', 'guard': self._read.get('guard')}
                    code = self._last_code = 'changed'
            if self._read.get('ok') and self._read.get('status_outcome') == 'done':
                # a Check sets a Keep fact on an installed read (D2); D7 (14.12 (2)): a Check of goggles with a known
                # bus key whose read says not installed, stock_now and nothing in memory clears that key's facts
                self._note_keep(self._read.get('bus_key'), self._read.get('state'))
                self._note_stock(self._read)
                self._note_seen(self._read)
            if self._read.get('why') == 'dji_assistant':     # seen by reach(): refused, never closed (item 3)
                self._gates['dji_assistant'] = True
                code = 'dji_assistant'
            self._set('idle')
        except _Cancelled:
            self._read = {'ok': False, 'why': 'cancelled'}
            code = self._last_code = 'cancelled'
            self._set('idle')
        except Exception as e:  # noqa: BLE001 - the check never leaves the panel stuck in `checking`
            self._read = {'ok': False, 'why': 'error', 'detail': str(e)}
            self._set('idle')
        finally:
            self._slot.release(self)
        return self._fail(code) if code else ok(**self.snapshot())

    def _read_model_only(self):
        """T17-7: the one DJI device on USB, not a Goggles 3 by its USB name, already in ADB mode: its model and firmware
        by getprop only (exactly one adb device, its transport pinned). No service mode, no USB packet, no package, no
        CLI, nothing written. A device that answers e3t_zv902 here gets nothing either (its name said another model)."""
        adb = self._adb_obj()
        try:
            serial, transport = one_adb(adb)
        except NotRead as e:
            return {'ok': False, 'why': e.why, 'detail': e.detail, 'guard': False, 'usb_key': self._usb.get('key')}
        adb.serial, adb.transport = serial, transport
        device = strict_device(getprop(adb, 'ro.product.device'))
        other = read_other_model(adb, device) if device else None
        if other is not None and other.get('product') and other.get('incremental'):
            # 1.8.1 (lead 18.12): a product the channel's `models` lists gets the Goggles 3 read from here on (the
            # package's read-only status, the same rows and verbs), keyed by model_key (product + this bus name)
            self._refresh_channel()
            v = self._view
            info = v.model_info(other['product']) if v is not None and v.channel else None
            if info is not None:
                info = dict(info, need=N3_ANALOG_FW, update=info['needs'] in ch.MODEL_UPDATE_NEEDS)
                r = self._read_tail(serial, transport, other['product'], other['incremental'], False,
                                    model_key(other['product'], self._usb.get('bus')), info)
                return dict(r, usb_key=self._usb.get('key'))
        return dict(other or {'ok': False, 'why': 'model_unread', 'detail': device or '', 'guard': False},
                    usb_key=self._usb.get('key'))

    def _key(self):
        """The facts' key of the goggles the panel acts on now: bus_key() of the Goggles 3 (as before); 1.8.1: for
        goggles of a listed model, model_key() of the product its read answered and the bus name of the device that
        read was made on (None when the USB list shows another device)."""
        if self._usb.get('usb') == 'model_unread':
            r = self._read or {}
            p = (r.get('model') or {}).get('product')
            return model_key(p, self._usb.get('bus')) if p and r.get('usb_key') == self._usb.get('key') else None
        return bus_key(self._bus)

    def _on_usb(self, r):
        """True when the USB list now shows the goggles read `r` was made on (Goggles 3: its bus key, as before;
        1.8.1: a listed model in ADB mode, the same device and model key)."""
        if self._usb.get('usb') == 'goggles3':
            return bus_key(self._bus) == r.get('bus_key')
        return (self._usb.get('usb') == 'model_unread' and bool(self._usb.get('adb')) and bool(r.get('model'))
                and self._key() == r.get('bus_key'))

    def _read_goggles(self):
        adb = self._adb_obj()
        guard = self._usb_guard          # 7r: the USB list now, never the guard a previous read left in self._usb
        if not guard:
            try:
                guard = bool(self._guard())
            except Exception:  # noqa: BLE001
                guard = False
        try:
            if guard:                   # tinkerglass' USB mode: never reach(), never DUML; adb only if already there
                if not one_adb_rows(adb):
                    raise NotRead('guard_no_adb')
            else:
                self._reach_chosen(adb)
            serial, transport, device, incremental = identity(adb)
        except NotRead as e:
            other = read_other_model(adb, e.detail, guard) if e.why == 'wrong_model' else None
            return other or {'ok': False, 'why': e.why, 'detail': e.detail, 'guard': guard}
        return self._read_tail(serial, transport, device, incremental, guard, bus_key(self._bus))

    def _read_tail(self, serial, transport, device, incremental, guard, key, model=None):
        """The read after the identity: the channel's firmware card and the package's read-only `status`. `key`: the
        facts' key (bus_key of a Goggles 3; 1.8.1: model_key of a listed model, `model` its name and needs)."""
        self._pin = (serial, transport, key, self._chosen)
        self._pin_model = (model or {}).get('product')      # 1.8.1: None for a Goggles 3
        if not ar.serial_ok(serial):    # the CLI would answer exit 64 / not_goggles3 (CLI changes 1, 7): never pass it
            return {'ok': False, 'why': 'serial', 'detail': '', 'guard': guard}
        r = {'ok': True, 'serial': serial, 'transport': transport, 'device': device, 'incremental': incremental,
             'guard': guard, 'state': None, 'known': False, 'bus_key': key}
        self._usb['guard'] = guard
        self._bundled_version()
        v = self._view
        g = v.for_goggles(device, incremental) if v is not None and v.channel else {'known': False, 'fw_list': []}
        if model is not None:       # review 39 L3: `tested_live` of the model's main version (the note shows when False)
            r['model'] = dict(model, tested_live=bool((g.get('model') or {}).get('tested_live')))
        r['known'], r['fw_name'] = g['known'], g.get('fw_name')
        r['fw_list'] = g.get('fw_list') or []
        r['key'] = g.get('key') or '%s/%s' % (device, incremental)
        r['main_fw'] = r['key'] in ch.PERMANENT_KEYS or bool(g.get('model'))   # 1.8.1: a listed model's firmware
        r['main'] = _card(g.get('main'))
        r['others'] = [_card(o) for o in g.get('others') or []]
        offer, pkg = self._maintenance(device, incremental)
        if pkg is None:
            r['status_why'] = 'not_known'
            return r
        run = self._runner.start('status', pkg, adb=self._cli_adb(self._adb_path, self._adb_ver),
                                 expect_device=serial, expect_incremental=incremental,
                                 **_model_run(r, offer, self._packages, pkg))     # 1.8.1 review 39: {} for a G3
        run.wait()
        fin = run.final if isinstance(run.final, dict) else {}
        r['status_outcome'] = run.outcome
        if run.outcome != 'done':
            r['status_why'] = panel_code(run) or 'status_failed'
            self._last = run_facts(run)
            return r
        return self._status_read(r, fin)

    def _status_read(self, base, fin):
        """The read of the goggles that a done `status` answer `fin` gives, on top of `base` (the identity part of an
        ok read: serial, device, incremental, bus key, firmware card). A Check's read, and (172-c M1) the write gate's
        fresh status right before end / remove / boot-off."""
        r = dict(base)
        for k in ('installed_version', 'installed_sha', 'newer', 'withdrawn'):
            r.pop(k, None)
        v = self._view
        device, incremental = r.get('device'), r.get('incremental')
        g = v.for_goggles(device, incremental) if v is not None and v.channel else {'known': False}
        r['status_outcome'] = 'done'
        r['state'] = fin.get('state')
        res = fin.get('result') if isinstance(fin.get('result'), dict) else {}
        usb = fin.get('tinkerglass_usb') if isinstance(fin.get('tinkerglass_usb'), dict) else {}
        r['usb_at_power_on'] = usb.get('at_power_on') is True
        r['needs_power_cycle'] = fin.get('needs_power_cycle') is True
        r['stock_now'] = fin.get('stock_now') is True
        r['nothing_in_memory'] = fin.get('needs_power_cycle') is False      # said, not missing (D7)
        # review 7o (D13): the analog in memory or in tinkerglass' USB mode, whatever the folder reads (each said, so a
        # read-back that leaves a field out does not count): _note_seen records analog_seen from it
        r['analog_in_memory'] = (fin.get('needs_power_cycle') is True or fin.get('stock_now') is False
                                 or usb.get('now') is True or usb.get('at_power_on') is True)
        # item 8: the CLI's own ours/ours_reason are kept apart (ours_pkg); `ours` (Stop of a Try left up, the
        # restore rule, the rows) = our label or an earlier version of ours, which every package of ours restores
        r['ours_pkg'], r['ours_reason'] = cli_ours(fin)
        r['foreign'] = 'foreign' in (fin.get('tinkerglass'), res.get('tinkerglass')) \
            or r['ours_reason'] == OTHER_TINKERGLASS
        # G8 1.7.2 (F1): the status reply's top-level `label` is the status run's own --label (every run of this
        # program is gl-...), never the label of the install it reads, so it cannot tell whose the analog is. The
        # package's own `ours` decides: false (not an earlier version of ours) or a foreign marker = not ours;
        # true, or not said (v0.5.0-v0.5.3, leftover files) = ours unless marked foreign.
        r['ours'] = r['ours_reason'] == OLDER_OURS or (r['ours_pkg'] is not False and not r['foreign'])
        installed = self._packages.installed()
        mine = [(rec.get('at', 0), sha, rec) for sha, rec in installed.items() if rec.get('key') == r['key']]
        if r['state'] in INSTALLED and mine:
            _at, sha, rec = max(mine)
            r['installed_version'], r['installed_sha'] = rec.get('version'), sha
            r['withdrawn'] = v.installed_withdrawn(device, incremental, sha) if v is not None and v.channel else None
            main = g.get('main') if g.get('known') else None
            if main and main['zip_sha256'] != sha and 'permanent' in main['cards'] and not r['withdrawn']:
                r['newer'] = {'version': main['version'], 'headline': main.get('headline')}
        elif r['state'] in INSTALLED:
            # 172-d F5: the package's own `ours` true = the install is this package's (its top-level `version`, the one
            # that ran the status); `pinned_bundle` is tinkerglass' bundle (0.3.0-dev-...), not the analog's version
            r['installed_version'] = (fin.get('version') if r['ours_pkg'] is True
                                      else fin.get('pinned_bundle') or fin.get('version'))
        return r

    def _maintenance(self, device, incremental):
        """(offer, prepared package) that runs status and the way-out verbs: the firmware's recommended entry when it is
        startable, else the cached package that made the install; (None, None) when there is neither."""
        v = self._view
        offer = v.maintenance_entry(device, incremental) if v is not None and v.channel else None
        if offer is not None:
            self._set('downloading')
            try:
                return offer, self._packages.prepare(offer, v, progress=self._progress, cancel=self._cancel.is_set)
            except ch.PackageError as e:
                if e.why == 'cancelled':
                    raise _Cancelled() from None   # Cancel: no fallback to the cached package, no status
            except (ch.ChannelError, OSError):
                pass
            finally:
                self._state = 'checking'
        # status and the way-out verbs only (try and install always come with their own offer): the installing
        # package of this firmware first, then the newest one of the same device whatever its firmware, since after a
        # DJI update of Keep goggles the new build may be unlisted and only that package can read and remove its install
        key = '%s/%s' % (device, incremental)
        same = [(rec.get('at', 0), sha) for sha, rec in self._packages.installed().items() if rec.get('key') == key]
        other = [(rec.get('at', 0), sha) for sha, rec in self._packages.installed().items()
                 if rec.get('key') != key and str(rec.get('key') or '').split('/')[0] == device]
        mine = sorted(same, reverse=True) + sorted(other, reverse=True)
        for _at, sha in mine:
            try:
                return None, self._packages.prepare_installed(sha)
            except (ch.PackageError, OSError):
                continue
        return None, None

    def _progress(self, done, total):
        self._step = {'done_mb': round(done / 1e6, 1), 'total_mb': round(total / 1e6, 1)}
        if self._emit is not None:      # "Downloading ...: {done} of {total} MB" with Cancel (A3)
            try:
                self._emit('analog', dict(self.snapshot(), state='downloading'))
            except Exception:  # noqa: BLE001
                pass

    # -- verbs that change the goggles -----------------------------------------------------------------------------------
    def start(self, version=None, consent=False):
        """Start analog (Try) with the main or an Other version of the read firmware. Contract 1 has no
        `needs_channel` and menu-cli/1 no `--channel` (the goggles scan the channels): a version that says
        `needs_channel` is never startable (analog_channel.start_problems), and nothing passes a band or channel."""
        return self._act('try', version=version, consent=consent)

    def update(self, consent=False):
        """Keep's Update (A2): step 1 of 2 `remove` of the installed version, then the person switches the goggles off
        and on (the window waits for them to leave USB and come back), step 2 of 2 `install` of the newer version and
        its `usb-off`. Needs the install consent; Cancel during the wait leaves the goggles as `remove` left them."""
        return self._act('remove', consent=consent, update=True)

    def cancel(self):
        """Cancel (A3): while a package downloads (the download stops at its next chunk and keeps nothing) or while an
        Update waits for the power cycle. Never during a run on the goggles."""
        with self._lock:
            if self._state in ('downloading', 'verifying'):
                self._cancel.set()
                return ok(pending=True, **self.snapshot())
            if self._state == 'power_cycle':
                self._update = None
                self._last_code = 'cancelled'
                self._slot.release(self)
                self._set('removed')
                return ok(**self.snapshot())
            return self._fail('nothing_to_cancel')

    def install(self, consent=False):
        """Keep: install, then usb-off (the contract: PC screen and ANALOG on one pair of goggles)."""
        return self._act('install', consent=consent)

    def remove(self):
        return self._act('remove')

    def boot(self, on, consent=False):
        return self._act('boot-on' if on else 'boot-off', consent=consent)

    def usb_off(self):
        return self._act('usb-off')

    def clean_up(self):
        return self._act('end', cleanup=True)

    def _check_first(self):
        """The Check on the chosen row, as the page's check(name), for a verb that needs a read of the goggles now.
        None when it read them; else the answer to give (its own refusal, or `not_read:<why>`, never not_checked)."""
        res = self.check(self._chosen)
        if res.get('ok') and (self._read or {}).get('ok'):
            return None
        if res.get('ok'):
            return self._fail('not_read:' + str((self._read or {}).get('why') or 'error'))
        return res

    def _mark_read(self):
        """An ok read of the goggles was taken now (a Check, a verb's read-back): its age and order (172 items 5, 7)."""
        self._read_at, self._read_seq = time.monotonic(), next(self._seq)

    def retry_restore(self):
        """Try the restore again (the not_restored row's primary). 172-keep-screen 1a: with no ok read (a new window,
        another row chosen, a `changed` refusal dropped it), or a read older than the not_restored fact (lead item 5:
        it may be older than a power cycle), the Check runs first on the chosen row; a Check that cannot read answers
        itself; a stock read that cleared the fact (_note_stock) is the end of it. Item 5 (device safety): the saved
        verb runs only when the read shows that restore is still needed (restore_needed); otherwise the fact ends
        (Keep and power-cycle facts stay) and the row for what is on the goggles shows.
        172-c B1: the fact carries the key of the goggles the restore did not finish on (RESTORE_ON). Other goggles on USB
        or in the read: no verb, no fact cleared, `restore_other` (its text: those are other goggles, press Check). A fact
        of unknown goggles (1.7.1, no unit serial): always the Check first, and the verb only when that fresh read itself
        needs it without counting a Keep install (restore_needed_unknown); else the fact ends."""
        with self._lock:
            if self._state in BUSY_STATES or self._runner.busy():
                return self._fail('busy')
        on = self._restore_on()
        self._look_usb()                # no adb: other goggles on USB get nothing, not even the Check
        if self._saved.get('not_restored') and self._restore_elsewhere():
            return self._fail('restore_other')
        r = self._read or {}
        if on is None or not r.get('ok') or self._read_seq <= self._nr_seq or r.get('bus_key') != self._key():
            answer = self._check_first()
            if answer is not None:
                return answer
            if not self._saved.get('not_restored'):
                return ok(**self.snapshot())
        if on is not None and (self._read or {}).get('bus_key') != on:
            return self._fail('restore_other')
        verb = self._saved.get('restore_verb') or 'end'
        verb = verb if verb in ar.RESTORE_VERBS else 'end'
        rule = restore_needed if on is not None else restore_needed_unknown
        if not rule(verb, self._read):
            with self._lock:
                if self._state in BUSY_STATES or self._runner.busy():
                    return self._fail('busy')
                self._save(not_restored=False, restore_verb=None, **{RESTORE_ON: None})
                self._set('idle')
            return ok(**self.snapshot())
        return self._act(verb, gate='restore' if on is not None else 'restore_unknown')    # M1: the same rule, fresh

    def _restore_on(self):
        """The key of the goggles the not_restored fact belongs to, None when unknown (172-c B1)."""
        on = self._saved.get(RESTORE_ON)
        return on if isinstance(on, str) and on else None

    def _restore_elsewhere(self):
        """172-c B1: the not_restored fact belongs to known goggles and the Goggles 3 on USB now are others (another
        unit serial, or none in the bus name: never taken for the same goggles)."""
        on = self._restore_on()
        return on is not None and self._usb.get('usb') == 'goggles3' and bus_key(self._bus) != on

    def n3_package(self):
        """181-n3-onebutton: {'folder', 'writes'} of the checked analog package for the one-button N3 Try (the channel's
        `models` entry for e3t_zv300 on 01.00.0900, build 29024, a version with the temporary card), prepared by this
        panel's own PackageStore with the same checks as every Goggles 3 package. None when this panel runs a verb or
        the channel has no such Try. A new method only: it reads its own copy of the channel and leaves this panel's
        view, read, state and runner as they were, so the Goggles 3 panel works exactly as before."""
        if self._runner.busy():
            return None
        try:
            v = self._channel()
        except Exception:  # noqa: BLE001 - offline / no channel: no package, nothing started
            return None
        if v is None or not getattr(v, 'channel', None):
            return None
        g = v.for_goggles(N3_PRODUCT, N3_INCREMENTAL)
        if not g.get('known'):
            return None
        pool = ([g['main']] if g.get('main') else []) + list(g.get('others') or [])
        offer = next((o for o in pool if o is not None and 'temporary' in (o.get('cards') or ())), None)
        if offer is None:
            return None
        pkg = self._packages.prepare(offer, v)
        writes = [w for w in (offer.get('writes') or []) if ch.model_write_allowed(w, N3_PRODUCT)]
        return {'folder': str(Path(getattr(pkg, 'entry', pkg)).parent), 'writes': writes}

    def _offer_for(self, verb, version):
        r = self._read or {}
        v = self._view
        if v is None or not v.channel or not r.get('ok'):
            return None
        g = v.for_goggles(r['device'], r['incremental'])
        if not g.get('known'):
            return None
        pool = [g['main']] + list(g['others']) if g.get('main') else list(g['others'])
        want = 'temporary' if verb == 'try' else 'permanent'
        for o in pool:
            if o is not None and (version is None or o['version'] == version) and want in o['cards']:
                return o
        return None

    def _act(self, verb, version=None, consent=False, cleanup=False, update=False, gate=None):
        """`gate` (172-c M1): the rule the write gate's fresh status must pass before end / remove / boot-off: 'restore'
        (restore_needed), 'restore_unknown' (restore_needed_unknown), 'stop_left' (try_left_up), else the person's own
        button (meaningful_now); an Update's remove: the fresh state is installed."""
        gate = gate or ('update' if update else None)
        with self._lock:
            if self._state in BUSY_STATES or self._runner.busy():
                return self._fail('busy')
            r = self._read or {}
            if not r.get('ok'):
                return self._fail('not_checked')
            if (verb in CONSENT_VERBS or update) and not consent:
                return self._fail('consent')
            plan = None
            if update:                  # the newer Keep version of the read firmware, else no Update
                new = self._offer_for('install', None)
                if r.get('state') not in INSTALLED or not r.get('newer') or new is None \
                        or new['version'] != r['newer'].get('version') \
                        or (r.get('model') and not r['model'].get('update')):     # 1.8.1: Remove, then Keep
                    return self._fail('not_startable')
                plan = {'old': r.get('installed_version'), 'new': new['version'], 'offer': new}
            if verb in ('try', 'install') and (r.get('foreign') or r.get('state') == 'leftovers'
                                              and not r.get('ours')):
                return self._fail('foreign')
            if cleanup and (r.get('state') != 'leftovers' or not r.get('ours')):
                return self._fail('foreign')
            if verb in NOT_OURS_VERBS and older_version_on(r):     # item 8 (d): never sent, the package refuses it
                return self._fail('not_ours')
            offer = None
            if verb in ('try', 'install'):
                offer = self._offer_for(verb, version)
                if offer is None:
                    return self._fail('not_startable')
            self._pending_stop = False
            self._still_working = False
            self._cancel.clear()
            self._update = plan
            if plan is not None:
                self._step = {'n': 1, 'm': 2, 'verb': 'remove', 'update': True, 'old': plan['old'], 'new': plan['new']}
            else:
                self._step = ({'n': 1, 'm': 1 if r.get('model') else 2, 'verb': verb, 'flow': 'install'}
                              if verb == 'install'
                              else {'n': 1, 'm': 1, 'verb': verb, 'flow': verb})
            self._set('starting' if verb == 'try' else 'writing')
        try:
            run = self._spawn_checked(verb, offer, accept_risk=bool(consent) or verb not in CONSENT_VERBS, gate=gate)
        except _Refused as e:
            with self._lock:
                self._last_code = e.code
                self._update = None
                self._set('idle' if e.code in ('changed', 'cancelled', 'not_needed') else 'error')
                self._slot.release(self)
                self._pending_stop = False
            return self._fail(e.code)
        return ok(label=run.label, **self.snapshot())

    def _spawn_checked(self, verb, offer, accept_risk, gate=None):
        """Gates, slot, identity re-read, status, then the verb; raises _Refused before any write. 172-c M1: end,
        remove and boot-off go only when that status passes `gate`'s rule (_act); else `not_needed`, nothing sent, and
        that status becomes the panel's read (_take_fresh)."""
        why = self._gate()
        if why is not None:
            raise _Refused(why)
        if not self._slot.take(self, self._session_busy):
            self._gates['pc_screen'] = True
            raise _Refused('pc_screen')
        r = self._read
        # D2: the adb serial is shared, so the bus name tells the goggles apart; GAP 1: the USB list first (no adb), the
        # chosen goggles still the one Goggles 3 the read was made on, else refused with nothing asked of any device
        self._look_usb()
        key = self._key()               # 1.8.1: model_key of a listed model (product + bus name), else bus_key
        if not self._on_usb(r) or (key is None and verb in ('try', 'install')):    # a fact set here could never be cleared again
            self._read = None
            raise _Refused('changed')
        adb = self._adb_obj()
        try:
            if r.get('model'):          # 1.8.1: the same getprop identity, by ro.build.product
                serial, transport, _d, incremental = identity_model(adb, r['device'])
            else:
                serial, transport, _d, incremental = identity(adb)
        except NotRead as e:
            raise _Refused('changed' if e.why == 'wrong_model' else 'not_read:' + e.why) from None
        if serial != r['serial'] or incremental != r['incremental']:
            self._read = None
            raise _Refused('changed')
        self._pin = (serial, transport, key, self._chosen)   # the transport may be new after a power cycle (Update)
        self._pin_model = (r.get('model') or {}).get('product')     # 1.8.1: None for a Goggles 3
        if offer is not None:
            offer = self._fresh_offer(verb, offer)
            back, step = self._state, self._step
            self._state = 'downloading'     # Cancel works here: nothing has run on the goggles yet
            try:
                pkg = self._packages.prepare(offer, self._view, progress=self._progress, cancel=self._cancel.is_set)
            except (ch.PackageError, ch.ChannelError, OSError) as e:
                why = getattr(e, 'why', 'os')
                raise _Refused('cancelled' if why == 'cancelled' else 'package:%s' % why) from None
            finally:
                self._state, self._step = back, step
        else:
            _offer, pkg = self._maintenance(r['device'], incremental)
            self._state = 'starting' if verb == 'try' else 'writing'
            if pkg is None:
                raise _Refused('no_package')
        cli_adb = self._cli_adb(self._adb_path, self._bundled_version())
        mw = _model_run(r, offer, self._packages, pkg)  # 1.8.1 review 39: {} for a Goggles 3 (its runs as before)
        st = self._start_run('status', pkg, adb=cli_adb, expect_device=serial, expect_incremental=incremental, **mw)
        st.wait()
        fin = st.final if isinstance(st.final, dict) else {}
        if st.outcome != 'done':
            self._last = run_facts(st)
            code = panel_code(st)
            raise _Refused(code if code in CLI_REFUSALS else 'status:%s' % (st.code or st.outcome))
        pkg_ours, reason = cli_ours(fin)
        if 'foreign' in (fin.get('tinkerglass'), (fin.get('result') or {}).get('tinkerglass')) \
                or reason == OTHER_TINKERGLASS:
            raise _Refused('foreign')
        if verb in NOT_OURS_VERBS and older_version_on({'ours_pkg': pkg_ours, 'ours_reason': reason}):
            raise _Refused('not_ours')      # item 8 (d): the status right before it says an earlier version is on
        if verb == 'try' and fin.get('state') not in TRY_OK_STATES:
            raise _Refused('state:%s' % fin.get('state'))
        if verb == 'install' and fin.get('state') not in INSTALL_OK_STATES:
            raise _Refused('state:%s' % fin.get('state'))
        if verb in WAY_OUT_VERBS:
            fresh = self._status_read(r, fin)
            if not self._needed_now(verb, fresh, gate):
                self._take_fresh(fresh, gate)
                raise _Refused('not_needed')
        if self._no_more():     # lane 1103: closed while that status was read: no fact of a verb that will not run
            raise _Refused('busy')
        # D2 (review 7h): the facts of these goggles as they were before the spawn; a refused or needs_risk verb wrote
        # nothing on the goggles and puts exactly these back (it never clears a fact it did not set)
        self._run_key = key
        self._run_model = bool(r.get('model'))     # 1.8.1: an install on N3 / Goggles 2 has no usb-off after it
        self._pre = self._fact_snapshot(key)
        if verb == 'install':
            self._packages.mark_installed(offer)    # before the spawn: never deleted, the way out (stage 3)
            self._keep(key, True)                   # the PC screen waits from here (pc_screen_gate 'keep')
        if verb in ('install', 'remove'):
            self._save(unfinished=verb)
        if verb == 'try':
            self._save(try_up=True, try_on=key)     # try_on: the Check of these goggles may clear try_up (D7)
            self._power_cycle(key, True)            # these goggles wait for a stock read-back of them
        self._pkg, self._serial, self._incremental, self._cli = pkg, serial, incremental, cli_adb
        self._run_version = (offer or {}).get('version')
        if mw:      # 1.8.1 review 39 H1/M4: the model's own validated writes, never None (never "skip the check")
            self._writes = mw['writes']
        else:
            self._writes = (offer or {}).get('writes') or _installed_writes(self._packages, pkg)
        return self._start_run(verb, pkg, adb=cli_adb, expect_device=serial, expect_incremental=incremental,
                               writes=self._writes, accept_risk=accept_risk, **({'model': mw['model']} if mw else {}))

    def _needed_now(self, verb, fresh, gate):
        """172-c M1: does the write gate's fresh read pass the rule of this press? (see _act)"""
        if gate == 'restore':
            return restore_needed(verb, fresh)
        if gate == 'restore_unknown':
            return restore_needed_unknown(verb, fresh)
        if gate == 'stop_left':
            return verb == 'end' and try_left_up(fresh)
        if gate == 'update':
            return verb == 'remove' and fresh.get('state') in INSTALLED
        held = bool(self._saved.get('unfinished')) or keep_gate(self._saved, self._bus, key=self._key()) is not None
        return meaningful_now(verb, fresh, held)

    def _take_fresh(self, fresh, gate):
        """172-c M1: a press the fresh status refused: that status is the panel's read now (the row matches the goggles
        as they are), with the facts a Check notes from it; a restore no longer needed ends the not_restored fact."""
        self._read = fresh
        self._mark_read()
        self._note_keep(fresh.get('bus_key'), fresh.get('state'))
        self._note_stock(fresh)
        self._note_seen(fresh)
        if gate in ('restore', 'restore_unknown') and self._saved.get('not_restored'):
            self._save(not_restored=False, restore_verb=None, **{RESTORE_ON: None})

    def _fresh_offer(self, verb, offer):
        """The channel again right before a download and a run: a withdrawal published after the check, a changed zip
        or the 24 h Install limit reached since then refuse the press (nothing has run on the goggles yet)."""
        self._refresh_channel()
        v = self._view
        new = self._offer_for(verb, offer['version'])
        if new is None or new.get('zip_sha256') != offer.get('zip_sha256') or new.get('runnable') is False \
                or (verb == 'install' and not (v is not None and v.install_allowed)):
            raise _Refused('offer_changed')
        return new

    def _note_keep(self, key, state):
        """A read of the goggles with this bus key (a Check's status or a verb's read-back) sets their Keep fact on an
        installed or firmware-changed state. Clearing: _note_stock (a Check) and a restored Remove/End (_finished)."""
        if state in INSTALLED or state == 'firmware_changed':
            self._keep(key, True)
        if state not in (None, 'not_installed') and not self._saved.get(ANALOG_SEEN):
            self._save(**{ANALOG_SEEN: True})

    def _note_seen(self, r):
        """Review 7o (D13): a Check whose read says the analog is in memory or in tinkerglass' USB mode (needs_power_cycle
        true, stock_now false, tinkerglass_usb now or at power-on) records analog_seen also when the folder reads
        not_installed, so D13's coexist gate counts a later failed read of the goggles' processes as "in memory"."""
        if r.get('analog_in_memory') is True and not self._saved.get(ANALOG_SEEN):
            self._save(**{ANALOG_SEEN: True})

    def _note_stock(self, r):
        """D7 (14.12 (2)): a Check whose read of the goggles with a known bus key says not installed, stock_now true
        and nothing in memory (needs_power_cycle false) clears every fact of that key (Keep, power cycle) and try_up
        when the Try ran on that key. The goggles' own read-back after the power cycle is the strongest evidence. A
        Check under the unknown key (no bus name) clears nothing; a Check of other goggles leaves these facts.
        D14 (14.12 (3)): such a Check also clears the unknown key's power-cycle fact (CYCLE_UNKNOWN): after the power
        cycle the goggles come back with a bus name, and D13's coexist gate reads the goggles' own state at Start.
        172-keep-screen 1b: the same read also ends the not_restored fact (the goggles read back stock, nothing of the
        analog left or in memory: there is nothing to restore). 172-c B1: only the fact of these goggles (RESTORE_ON is
        this key); a fact of other or unknown goggles stays."""
        key = r.get('bus_key')
        if not (isinstance(key, str) and key) or r.get('state') != 'not_installed' or r.get('stock_now') is not True \
                or r.get('nothing_in_memory') is not True:
            return
        if (self._saved.get('not_restored') or self._saved.get('restore_verb')) and self._restore_on() == key:
            self._save(not_restored=False, restore_verb=None, **{RESTORE_ON: None})
        self._keep(key, False)
        self._power_cycle(key, False)
        if self._saved.get(CYCLE_UNKNOWN) is True:      # D14 (14.12 (3)): D8's main sentence, now that D13 is the guard
            self._save(**{CYCLE_UNKNOWN: False})
        if self._saved.get('try_up') and self._saved.get('try_on') == key:
            self._save(try_up=False, try_on=None)

    def _fact_snapshot(self, key):
        """The facts a verb on the goggles with this key may change: restored by _restore_facts after a refusal."""
        return {'try_up': self._saved.get('try_up'), 'try_on': self._saved.get('try_on'),
                'keep': key is not None and key in (_facts(self._saved, KEEP_FACTS) or ()),
                'cycle': key is not None and key in (_facts(self._saved, POWER_CYCLE_FACTS) or ())}

    def _restore_facts(self, key, pre):
        if not isinstance(pre, dict):
            return
        self._save(try_up=pre['try_up'], try_on=pre.get('try_on'))
        if key is not None:
            self._keep(key, pre['keep'])
            self._power_cycle(key, pre['cycle'])

    def _power_cycle(self, key, on):
        """Sets or clears the power-cycle fact of the goggles with this bus key (POWER_CYCLE_FACTS). A set with an
        unknown key (None) sets the PC-wide power-cycle flag CYCLE_UNKNOWN (never try_up, D8), so every goggles wait;
        a clear with an unknown key clears nothing (a restored Remove/End with nothing in memory, _finished, or a
        stock Check under a known bus key, _note_stock, D14)."""
        if not (isinstance(key, str) and key):
            if on:
                self._save(**{CYCLE_UNKNOWN: True})
            return
        cycle = _facts(self._saved, POWER_CYCLE_FACTS)
        if cycle is None:               # facts that cannot be read already keep every goggles waiting: left as they are
            return
        new = sorted(set(cycle) | {key}) if on else sorted(set(cycle) - {key})
        if new != sorted(cycle):
            self._save(**{POWER_CYCLE_FACTS: new})

    def _keep(self, key, on):
        """Sets or clears the Keep fact of the goggles with this bus key only (D2). A set with an unknown key (None)
        sets the PC-wide flag, so every goggles wait; a clear with an unknown key clears nothing: the PC-wide flag ends
        only on a restored Remove/End whose read-back says stock_now true, under any key (D8, _finished)."""
        raw = self._saved.get(KEEP_FACTS)
        keys = [k for k in raw if isinstance(k, str)] if isinstance(raw, list) else []
        if not (isinstance(key, str) and key):
            if on:
                self._save(keep=True)
            return
        new = sorted(set(keys) | {key}) if on else sorted(set(keys) - {key})
        if new != sorted(keys):
            self._save(**{KEEP_FACTS: new})

    def _absorb(self, run):
        """A verb's own read-back (its final JSON: state, USB mode, power cycle) becomes the panel's read of the
        goggles, so the row follows what the verb did, never the check made before it. Refusals wrote nothing; a way
        out that did not restore keeps its own row (not_restored, Try again) whatever it read back."""
        fin = run.final if isinstance(run.final, dict) else {}
        st = fin.get('state')
        r = self._read
        if not (isinstance(r, dict) and r.get('ok')) or run.outcome in ('refused', 'needs_risk', 'not_restored') \
                or not (isinstance(st, str) and _DEVICE.match(st)):
            return
        r = dict(r, state=st, needs_power_cycle=fin.get('needs_power_cycle') is True)
        usb = fin.get('tinkerglass_usb')
        if isinstance(usb, dict):
            r['usb_at_power_on'] = usb.get('at_power_on') is True
        if st in INSTALLED:
            if run.verb == 'install':
                r['installed_version'] = self._run_version or r.get('installed_version')
                r['installed_sha'] = getattr(self._pkg, 'sha256', None)
                r.pop('newer', None)
                r['withdrawn'] = None
        else:
            for k in ('installed_version', 'installed_sha', 'newer', 'withdrawn'):
                r.pop(k, None)
        r['stock_now'] = fin.get('stock_now') is True
        if run.verb == 'try' and run.outcome == 'done':
            r['ours'], r['foreign'] = True, False      # 172-c m1: our own Try runs it, never the outside row
        pkg_ours, reason = cli_ours(fin)    # item 8: the verb's own word on whose install it is, when it says one
        if pkg_ours is not None or reason is not None:
            r['ours_pkg'], r['ours_reason'] = pkg_ours, reason
        elif run.verb in ar.RESTORE_VERBS and run.outcome == 'restored':
            r['ours_pkg'] = r['ours_reason'] = None     # the earlier version's install was what this restored
        self._read = r
        self._mark_read()
        self._note_keep(getattr(self, '_run_key', None), st)

    def _no_more(self):
        """The window is closing: nothing new goes to the goggles, except the second step of an Install that runs."""
        return self._ending and self._follower != threading.get_ident()

    def _start_run(self, verb, pkg, **kw):
        """The runner's start; its own refusals (nothing started) become the panel's: `arguments` (a value the CLI
        would refuse with exit 64), `run_live` (a run of another window started in between)."""
        if self._no_more():
            raise _Refused('busy')
        try:
            return self._runner.start(verb, pkg, **kw)
        except ar.Busy:
            raise _Refused('run_live') from None
        except ar.RunError:
            raise _Refused('arguments') from None

    # -- Stop analog -----------------------------------------------------------------------------------------------------
    def stop(self):
        """Stop analog: pending while `starting` (sent once the try runs), else through the runner (stop.request, then
        `end` after `try` exits; with a Try session up: `end` now). Never during a write verb."""
        with self._lock:
            cur = self._runner.current
            if self._state == 'starting' and (cur is None or cur.verb != 'try'):
                self._pending_stop = True
                return ok(pending=True, **self.snapshot())
            if self._state == 'writing' or (cur is not None and cur.write):
                return self._fail('write_verb')
            if self._state == 'stopping':
                return ok(**self.snapshot())
            if not self._slot.take(self):
                return self._fail('pc_screen')
            self._set('stopping')
        run = self._runner.request_stop()
        if run is None:
            with self._lock:
                self._slot.release(self)
                self._set('idle')
            return self._stop_left_try()
        return ok(**self.snapshot())

    def _stop_left_try(self):
        """Lead 38 item 7 (live 1.7.1): this runner has no run and no Try session of its own, but the goggles may run a
        Try another program run left up (a new window). With no ok read or one older than READ_FRESH_S the Check runs
        first; a read that shows our Try ends it with `end` through _act (every write-verb gate: identity re-read, slot,
        --expect-device/--expect-incremental). A read that shows no Try: nothing_runs, with Check on screen (1c)."""
        if not (self._read or {}).get('ok') or self._read_at is None \
                or not 0 <= time.monotonic() - self._read_at <= READ_FRESH_S:
            answer = self._check_first()
            if answer is not None:
                return answer
        if try_left_up(self._read):
            return self._act('end', gate='stop_left')       # 172-c M1: the write gate's fresh status must show it too
        if outside_temporary(self._read):
            return self._fail('started_outside')            # 172-c m1: never ended here; nothing sent, no Check loop
        return self._fail('nothing_runs')

    def closing(self, timeout=None):
        """The window closes: during a try one Stop and wait; during a write verb no Stop, wait. A Try on an older
        firmware (runs only while this window is open) is ended too."""
        with self._lock:
            self._ending = True                     # no new verb from here (_gate, _start_run), no step 2 of an Update
            if self._state == 'power_cycle':        # an Update waiting for the power cycle never goes on after this
                self._update = None
                self._slot.release(self)
                self._set('removed')
        older = bool((self._read or {}).get('known')) and not (self._read or {}).get('main_fw')
        return self._runner.close(timeout, stop_session=older)

    def wait_over(self, sleep=time.sleep):
        """After closing(): returns when the window may go. This window runs nothing, no run of another window lives, and
        the goggles need not stay on (the write and the minute after a NOT SURE are over). While the package writes there
        is no end to this wait but the end of its process. When nothing is known to write (a run of another window whose
        log says nothing or OVER, a step of the panel that hangs), it is STAY_MORE_S: the window can always be closed."""
        quiet = 0.0
        while quiet <= STAY_MORE_S:
            try:
                # stay_on() last: what a run said at its end is known before the runner is idle
                mine = self._runner.busy()
                open_ = mine or self._state in ENDING_STATES or self._runner.journal.live() is not None
                stay = self.stay_on()
            except Exception:  # noqa: BLE001 - not readable now: ask again, but not for ever
                mine, open_, stay = False, True, None
            if not open_ and stay is None:
                return
            quiet = 0.0 if mine or stay is not None else quiet + WAIT_STEP_S
            sleep(WAIT_STEP_S)

    # -- runner events -----------------------------------------------------------------------------------------------------
    def _on_event(self, kind, run, data):
        if kind == 'started' and run.verb == 'try':
            send = False
            with self._lock:
                if self._pending_stop:
                    self._pending_stop, send = False, True
                    self._set('stopping')
            if send:
                self._runner.request_stop()
        elif kind == 'still_working':
            self._still_working = True
            if self._emit is not None:      # issue #302 item 1: push the "Still working" status like every other run
                try:                        # status, so the drawer shows it through the `analog` event, no polling
                    self._emit('analog', self.snapshot())
                except Exception:  # noqa: BLE001 - a broken window never stops a run
                    pass
        elif kind == 'stay':
            self._stay_said(data['state'], data['text'])
            if self._emit is not None:
                try:
                    self._emit('analog', self.snapshot())
                except Exception:  # noqa: BLE001 - a broken window never stops a run
                    pass
        elif kind == 'finished' and run.verb != 'status':
            self._finished(run)

    def _finished(self, run):
        follow = wait = None
        with self._lock:
            last = run.stop_run or run
            self._last_code = panel_code(last)
            self._last = run_facts(last)
            out = last.outcome
            # the goggles this verb ran on, by the bus key taken at its spawn (D2; never the shared adb serial)
            ran_on = getattr(self, '_run_key', None)
            self._absorb(last)
            if self._ending or not (last.verb == 'remove' and out == 'restored' or last.verb == 'install' and out == 'done'):
                self._update = None     # an Update goes on only after its remove and its install, in a window that stays
            # item 8 (e): `not_ours` is a refusal before any write, whatever exit code carried it
            refused = out in ('refused', 'needs_risk') or self._last_code == 'not_ours'
            if out == 'not_as_declared':
                self._set('not_as_declared')
            elif last.verb in ar.RESTORE_VERBS and out != 'restored' and self._last_code == 'not_ours':
                # never the not_restored row (Try the restore again would ask the same package again in a loop)
                if last.verb == 'remove':
                    self._save(unfinished=None)
                self._set('error')
            elif last.verb in ar.RESTORE_VERBS:
                if out == 'restored':
                    # review 7f: judge() calls a remove/end 'restored' also when its read-back says stock_now false
                    # (a removed version still in memory, a Temporary that still runs): then the Keep fact becomes a
                    # power-cycle fact of the same goggles and try_up stays, until a read says stock_now true
                    # D2: a fact ends here on a read-back with stock_now and nothing in memory under a known bus key (or
                    # by a stock Check, D7); review 7m: stock_now alone (files gone, needs_power_cycle true or no
                    # answer) leaves the analog possibly in memory, so the goggles wait for the power cycle (D8, the
                    # same in_memory rule under a known key as under the unknown key)
                    fin = last.final if isinstance(last.final, dict) else {}
                    stock_now = fin.get('stock_now') is True
                    in_memory = fin.get('needs_power_cycle') is not False      # said false, or it may still run
                    if self._restore_on() in (None, ran_on):    # 172-c B1: never the fact of other goggles
                        self._save(not_restored=False, restore_verb=None, **{RESTORE_ON: None})
                    self._save(last=last.verb,
                               unfinished=None if last.verb == 'remove' else self._saved.get('unfinished'))
                    if stock_now:
                        # D8: the PC-wide keep and a try_up of the unknown key end on a stock read-back under any key;
                        # a try_up of these goggles and the PC-wide power-cycle flag only when nothing is in memory
                        self._save(keep=False)
                        try_on = self._saved.get('try_on')
                        if try_on is None or (try_on == ran_on and not in_memory):
                            self._save(try_up=False, try_on=None)
                        if not in_memory:
                            self._save(**{CYCLE_UNKNOWN: False})
                    if ran_on is not None:
                        # the Keep fact becomes the power-cycle fact of these goggles while the analog may be in memory
                        self._power_cycle(ran_on, in_memory or not stock_now)
                        if last.verb == 'remove' or stock_now:
                            self._keep(ran_on, False)
                    elif in_memory or not stock_now:
                        self._power_cycle(None, True)       # D8: the unknown key's power-cycle fact, never try_up
                    if last.verb == 'remove' and self._update is not None:     # Update: the slot stays taken
                        self._step = {'n': 1, 'm': 2, 'verb': 'power_cycle', 'update': True,
                                      'old': self._update['old'], 'new': self._update['new']}
                        self._set('power_cycle')
                        wait = True
                    else:
                        self._set('removed' if last.verb == 'remove' else 'restored')
                else:
                    # 172-c B1: with the key of the goggles it ran on (None: unknown goggles, never acted on by key)
                    self._save(not_restored=True, restore_verb=last.verb, **{RESTORE_ON: ran_on})
                    self._nr_seq = next(self._seq)      # a read from before this is older than the fact (item 5)
                    self._set('not_restored')
            elif last.verb == 'try':
                if out == 'done':
                    self._save(last='try')
                    self._set('running')
                else:
                    # a failed try may have left the Temporary up (CLI change 5 reads the goggles back): the PC screen
                    # waits (try_up, the power-cycle fact) until a restored End/Remove; a refused or needs_risk Try
                    # wrote nothing and puts back the facts as they were before its spawn (D2, review 7h)
                    if refused:
                        self._restore_facts(ran_on, getattr(self, '_pre', None))
                    self._set('error')
            elif last.verb == 'install':
                if out == 'done' and getattr(self, '_run_model', False):
                    # 1.8.1: N3 / Goggles 2 have no tinkerglass USB mode (v0.6.0 verbs: no usb-off); Keep ends here
                    self._save(unfinished=None, last='install')
                    self._set('installed')
                elif out == 'done':
                    self._step = {'n': 2, 'm': 2, 'verb': 'usb-off', 'flow': 'install'}
                    follow = 'usb-off'
                else:
                    if refused:     # exit 2/3/64 or not_ours: the CLI refused before any write
                        self._save(unfinished=None)
                        self._restore_facts(ran_on, getattr(self, '_pre', None))   # never clears what it did not set
                    self._set('error')
            else:                       # boot-on, usb-off, usb-on
                if out == 'done':
                    if self._saved.get('unfinished') == 'install':
                        self._save(unfinished=None)
                    self._save(last=last.verb)
                    self._set('installed')
                else:
                    self._set('error')
            if follow is None and wait is None:
                self._slot.release(self)
        if follow is not None:
            threading.Thread(target=self._follow, args=(follow,), name='analog-follow', daemon=True).start()
        if wait is not None:
            threading.Thread(target=self._await_power_cycle, name='analog-update-wait', daemon=True).start()

    def _await_power_cycle(self):
        """Update between its two steps: the goggles leave USB and come back (switched off and on), then service mode
        as Check raises it and step 2 of 2: `install` of the newer version (the usual gates, identity and `status`
        first), then its `usb-off`. Any other state meanwhile (Cancel, the window closing) ends the wait; nothing more
        is written then. No answer within UPDATE_WAIT_S: the goggles stay as `remove` left them."""
        seen_off, t0 = False, self._clock()
        while True:
            self._sleep(POLL_S)
            with self._lock:
                if self._state != 'power_cycle' or self._update is None:
                    return
                if self._clock() - t0 > UPDATE_WAIT_S:
                    self._update = None
                    self._last_code = 'update_timeout'
                    self._slot.release(self)
                    self._set('removed')
                    return
            if not self._back_on_usb():
                seen_off = True
            elif seen_off:
                break
        with self._lock:
            if self._state != 'power_cycle' or self._update is None:
                return
            plan = self._update
            self._step = {'n': 2, 'm': 2, 'verb': 'install', 'update': True, 'old': plan['old'], 'new': plan['new']}
            self._set('writing')
        try:
            if self._usb.get('guard'):
                raise _Refused('usb_guard')
            # device safety (ADV-1): service mode only to the goggles the Update's read was made on; other goggles on
            # USB after the power cycle (no row chosen: "the only Goggles 3") get nothing, not even the switch
            key = self._key()           # 1.8.1: model_key (product + bus name) of a listed model, else bus_key
            if key is None or key != (self._read or {}).get('bus_key'):
                self._read = None
                raise _Refused('changed')
            if not (self._read or {}).get('model'):     # N3 / Goggles 2: no service mode; adb is already there
                try:
                    self._reach_chosen(self._adb_obj())
                except NotRead as e:
                    raise _Refused('dji_assistant' if e.why == 'dji_assistant' else 'not_read:' + e.why) from None
            self._spawn_checked('install', plan['offer'], accept_risk=True)    # identity (by getprop) first
        except _Refused as e:
            with self._lock:
                self._update = None
                self._last_code = e.code
                self._set('error')
                self._slot.release(self)

    def _back_on_usb(self):
        """Update's wait: the goggles are on USB again. Goggles 3: the USB list says goggles3 (as before). 1.8.1, a
        listed model: the device the read was made on (its USB key, the bus-name pick) in ADB mode; its product and
        model key are checked by getprop right after (_key, identity_model in _spawn_checked)."""
        usb = self._look_usb()
        r = self._read or {}
        if r.get('model'):
            return usb['usb'] == 'model_unread' and bool(usb.get('adb')) and usb.get('key') == r.get('usb_key')
        return usb['usb'] == 'goggles3'

    def _follow(self, verb):
        self._follower = threading.get_ident()
        try:
            self._spawn_checked(verb, None, accept_risk=True)
        except _Refused as e:
            with self._lock:
                self._last_code = e.code
                self._set('error')
                self._slot.release(self)
        finally:
            self._follower = None

    # -- outside the panel -------------------------------------------------------------------------------------------------
    def pc_screen_gate(self, bus=None, pause_ok=False):
        """None when the PC screen may start; else the reason: the panel holds the goggles ('analog_busy'), or a Try
        ran and no restored End/Remove read stock_now since ('after_try'), or keep_gate's per-goggles facts by the bus
        name `bus` (None = not known, refused while any fact is set; D2). No adb. `pause_ok`: the person's yes to P1 for
        this one window start (keep_gate)."""
        if self._slot.holder() is self or self._runner.busy() or self._runner.journal.live() is not None:
            # (the journal is read only when this window runs nothing: a reader blocks the runner's rename on Windows)
            return 'analog_busy'
        if self._saved.get('try_up'):
            return 'after_try'
        # Keep is on these goggles (install, or a read of an installed state): the 1.7.0 PC screen path would end
        # tgd's UI and run a second one (coexist design section 1); without the person's yes it waits (the window turns
        # 'keep' into the P1 question); with it, coexist rule C (orchestrator/tg_coexist.py handover) pauses Analog FPV
        # until the next power-off, after the launcher's own reads and refusals (172-keep-screen)
        return keep_gate(self._saved, bus, pause_ok is True)

    def report_context(self):
        """What "Send what I saw" attaches: versions, firmware name, mode, the last states and the run log tail.
        Never asks adb (a run may be writing to the goggles)."""
        r = self._read or {}
        cur = self._runner.current
        return {'analog_version': (r.get('main') or {}).get('version') or r.get('installed_version'),
                'firmware': r.get('fw_name') or r.get('incremental'), 'mode': (self._step or {}).get('verb'),
                'states': list(self._history[-10:]), 'run_log': list(cur.lines)[-40:] if cur is not None else []}


def _page_base():
    from gui import jsapi
    return jsapi.AnalogApi


class AnalogPage(_page_base()):
    """jsapi namespace `analog` as pywebview exposes it: only the page's methods (gui/jsapi.py AnalogApi). The panel
    (AnalogApi above) is private here, so the page can never call closing() (ends a Try and waits), pc_screen_gate(),
    facts() or status() (gui/report.py rule, adversary M3)."""

    def __init__(self, api):
        self._api = api

    def open(self, goggles=None):
        """`goggles`: the bus name of the row chosen on the Goggles screen (api.goggles.devices() `selected`)."""
        return self._api.open(goggles)

    def check(self, goggles=None):
        return self._api.check(goggles)

    def start(self, version=None, consent=False):
        return self._api.start(version, consent)

    def install(self, consent=False):
        return self._api.install(consent)

    def update(self, consent=False):
        return self._api.update(consent)

    def cancel(self):
        return self._api.cancel()

    def stop(self):
        return self._api.stop()

    def remove(self):
        return self._api.remove()

    def boot(self, on, consent=False):
        return self._api.boot(on, consent)

    def usb_off(self):
        return self._api.usb_off()

    def clean_up(self):
        return self._api.clean_up()

    def retry_restore(self):
        return self._api.retry_restore()

    def more(self):
        return self._api.more()

    def report_context(self):
        return self._api.report_context()

    def snapshot(self):
        return self._api.snapshot()

    def close_window(self, yes=False):
        if _CLOSE[0] is not None:
            _CLOSE[0](yes is True)
        return ok()


class _Refused(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class _Cancelled(Exception):
    """Cancel during the check's download."""


def _card(o):
    if not o:
        return None
    return {'version': o['version'], 'status': o['status'], 'cards': list(o['cards']), 'runnable': o['runnable'],
            'why_not': list(o['why_not']), 'headline': o.get('headline'), 'zip_size': o['zip_size'],
            'writes': list(o.get('writes') or []), 'needs_channel': bool(o.get('needs_channel')),
            'status_text': o.get('status_text'), 'limits': list(o.get('limits') or [])[:6],
            'notes_url': o.get('notes_url'), 'colour': o.get('colour'),
            'use': [s for s in o.get('use') or [] if isinstance(s, str)][:8] if isinstance(o.get('use'), list) else []}


def _default_open(url):
    import webbrowser
    return webbrowser.open(url)


def _installed_writes(packages, pkg):
    sha = getattr(pkg, 'sha256', None)
    rec = packages.installed().get(sha) if sha else None
    return list(rec.get('writes') or []) if rec else None


def _model_run(read, offer, packages, pkg):
    """1.8.1 review 39 H1/M3: the runner's extra arguments for a run on N3 / Goggles 2 goggles (`read` has `model`):
    {'model': product, 'writes': [...]} with the paths the run is judged by: the offer's validated writes, else the
    installed package's, each kept only when the model's rule takes it (analog_channel.model_write_allowed), else []
    (nothing declared: any reported write fails). Never None, so the post-run check always runs. {} for a Goggles 3."""
    product = ((read or {}).get('model') or {}).get('product')
    if not product:
        return {}
    writes = offer.get('writes') if offer is not None else _installed_writes(packages, pkg)
    return {'model': product, 'writes': [w for w in (writes or []) if ch.model_write_allowed(w, product)]}
