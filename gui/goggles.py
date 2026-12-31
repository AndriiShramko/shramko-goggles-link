"""Lane B: `goggles.*` of the JS API (gui/jsapi.GogglesApi). The device table, Watch DeoVR 360 (YouTube 360, a pasted
address), a local 360 file, the live head pose, the Goggles 2 / Integra button and the N3 readiness report.

Every session goes through `Session.run_session` (lane A, gui/stream.py) with exactly the options the console gets for
the same choice; this file starts no thread, opens no USB device and runs no adb. Which path a device takes is decided
by the launcher (`bridge_path()`, `device_profiles.dispatch`), never here: the window only adds `--experimental-bridge`,
`--goggles <bus name>` for the device chosen in the table and, from the Goggles screen's ticked risk box on a Goggles 2
(or goggles the USB list cannot name), `--goggles2-consent` (contract C1). The table reads the Windows PnP list
only (`winpnp.dji_devices`): nothing is opened and nothing is sent.

Watch DeoVR 360 (lead 24 decision 1): after the session started, one GET to `DEOVR_COUNT_PATH` on the site, not
followed (http.client never follows a redirect), bounded by COUNT_TIMEOUT_S; any failure is ignored and never stops
the session. It runs after `run_session` returned, so it cannot delay or block the start. Then a watcher thread
(`deovr_watch`) waits for that 360 session to end and sends its seconds in one GET to `DEOVR_TIME_PATH` (how long the
browser was open, how long a DeoVR video played with the head turning the view); a session ended by closing the program
may end before that GET goes. On a PC with SHRAMKO_GOGGLES_LINK_TEST_PC=1 (ours) both carry &t=1: the site keeps them
apart from the people the program brings to DeoVR.
"""
import http.client
import json
from pathlib import Path
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser

from gui import jsapi as js
from gui.i18n import tr

COUNT_HOST = 'drony-bydgoszcz.flyreelstudio.eu'
COUNT_TIMEOUT_S = 3.0
TEST_PC_ENV = 'SHRAMKO_GOGGLES_LINK_TEST_PC'   # '1' on our own PCs: counts carry &t=1 and are kept apart on the site
WATCH_POLL_S = 0.5      # the DeoVR time watcher looks at the session this often
WATCH_APPEAR_S = 120.0  # the 360 browser opens at the first picture; no session by then: nothing is sent
# u161-ux S1 item 3 (owner 05.12: "Integra is not experimental: we have it and it works. Goggles 2 stays experimental"):
# a bridge device named Goggles 2 (zv900) keeps the experimental label and the risk box; the Integra (zv901 by name, or
# the Goggles 2 / Integra USB layout with no model in its name: the owner's Integra shows as e3t-<serial>) is supported.
# The bridge still reads the identity first and streams only to E3T ZV900 / ZV901 (bridge_goggles2.match_identity).
INTEGRA_MODEL = 'DJI Goggles Integra'
BRIDGE_MODEL = INTEGRA_MODEL                          # code None + the Goggles 2 / Integra USB layout (see above)
RISK_CODES = ('zv900',)                               # the bridge models that still need the risk box
UNKNOWN_MODEL = 'DJI device (the model is read when a session starts)'
E3T_MODEL = 'DJI Goggles 3 or Goggles Integra (the model is read when a session starts)'   # device_profiles.asks_model
OTHER_MODEL = 'DJI device that is not goggles (drone, controller or camera)'
RISK_TEXT = 'Tick the box first: this path is experimental. Nothing was started.'
# 181-n3 (bug B-063): the firmware gate texts; English fallbacks for tr(). The N3 cannot report its
# firmware over USB until the root channel is up, so the window asks for it before anything is sent.
N3_FW_ASK_TEXT = ('First tell the program which firmware your N3 runs (goggles Settings > About, or DJI '
                  'Assistant 2). The experimental picture runs only on 01.00.0900 or 01.00.0400, because it '
                  'crashed Windows for a user on other firmware. Nothing was started.')
N3_FW_BLOCKED_TEXT = ('The experimental picture does not run on N3 firmware {fw}: it crashed Windows for a '
                      'user on firmware 01.00.1100, and nobody has confirmed it is safe on yours. It runs only '
                      'on 01.00.0900 or 01.00.0400. How to check or roll back your firmware is on the N3 '
                      'firmware help page. Nothing was started.')
N3_FW_0500_TEXT = 'On 01.00.0500 one owner has switched developer access on; nobody has tried the picture there yet.'
N3_NO_PACKAGE_TEXT = ('The analog package for the N3 on 01.00.0900 is not available right now (no network, or the analog '
                      'channel offers no Try for it yet). Nothing was started.')
N3_ANALOG_DOWNGRADE_TEXT = ("The one-button N3 analog runs only on 01.00.0900; these goggles are on {fw}. DJI closed the way "
                            "in on 01.00.1000 and newer. A one-time downgrade to 01.00.0900 in DJI Assistant 2 is your own "
                            "step: this program never changes the goggles' firmware. Nothing was changed on the goggles. "
                            "That DJI Assistant 2 can put 01.00.0900 back is known only from an analysis of the firmware; "
                            "we know of nobody who has reported doing it.")
N3_ANALOG_OTHER_TEXT = ('The one-button N3 analog runs only on 01.00.0900; these goggles are on {fw}. Nothing was changed '
                        'on the goggles.')
N3_FW_OTHER_TEXT = ('The experimental picture runs only on N3 firmware 01.00.0900 or 01.00.0400. On any other '
                    'firmware it is refused before anything is sent: it crashed Windows for a user on 01.00.1100, '
                    'and nobody has confirmed it is safe elsewhere. How to check or roll back your firmware is on '
                    'the N3 firmware help page. Nothing was started.')
N3_FIRMWARE_URL = 'https://github.com/AndriiShramko/shramko-goggles-link/blob/main/docs/n3-firmware.md'   # = community n3_firmware
MONITOR_ID = re.compile(r'[0-9]{1,3}')     # 1101-n3: a row id of home.monitors() (the `--list-monitors` number), nothing else
CHOOSE_TEXT = ('Several DJI devices are on USB. Click the Goggles 2 / Integra in the table first, then press the '
               'button again. Nothing was started.')
NO_POSE_TEXT = 'No head pose yet.'
# u161-ux S1 item 2: the 360 tab on goggles without head tracking (the bridge path) opens the site in the PC browser
# on the streamed desktop; on a Goggles 3 a running picture is switched to the 360 session through the stop path.
FLAT_TEXT = ("These goggles have no head tracking here: 360 videos don't turn with your head; normal videos play "
             "as usual.")
FLAT_URLS = {'deovr': 'https://deovr.com/', 'youtube': 'https://www.youtube.com/'}   # = web360.session.START_URLS
FLAT_WAIT_S = 180.0           # a started bridge waits for Virtual Flight; the page opens when the picture shows
FLAT_LATE_TEXT = 'The picture did not start, so the page was not opened.'
RISK_FIRST_TEXT = ('These goggles start on the Goggles screen first (tick the box there); then press this button '
                   'again. Nothing was started.')
SWITCH_KINDS = ('picture', 'web360', 'play360')   # a Goggles 3 session the 360 click may stop and replace
SWITCH_LATE_TEXT = 'The running picture did not stop in time, so the 360 session was not started.'
SWITCH_REASON = 'switch to 360'
# review 27 (S1): M1 contract C1, the risk-box consent the bridge needs for a Goggles 2; M2 the own-video button on
# goggles without head tracking; m4 a Stop pressed during the 360 click wins (nothing starts after it)
CONSENT_FLAG = '--goggles2-consent'                   # = shramko_goggles_link.GOGGLES2_CONSENT_FLAG
ANY_BRIDGE = '*'                                      # item 10: the refused device had no chosen name
ANSWERED_G2_MODEL = 'DJI Goggles 2 (answered as)'     # item 10: the row of a device that answered as a Goggles 2
PLAY360_FLAT_TEXT = ('Your own 360 video needs the head tracking of DJI Goggles 3. On these goggles, open the file in '
                     'your video player on the streamed screen. Nothing was started.')
STOPPED_TEXT = 'Stopped.'
# u164-fix F4 (owner 06.12): the head-tracking session opens the program's own browser (its own profile folder, it
# keeps logins: web360/browser.py); one line under the start until that browser has run once (`profile_used`)
OWN_BROWSER_TEXT = ("This is the program's own browser window: sign in to the site here once, it remembers you next "
                    "time.")
SELECT_BUSY_TEXT = 'The goggles cannot be changed while a session runs. Press Stop first.'
CHOOSE_360_TEXT = ('Several goggles are on USB. Click the ones you are using in the table on the Goggles screen first. '
                   'Nothing was started.')


def bridge_risk(code):
    """True when the window asks for the risk box before a bridge start: a Goggles 2 (zv900) only."""
    return code in RISK_CODES


class Goggles2Marks:
    """Review 28 (M1, A2, m4): the devices the bridge refused as a Goggles 2 (its consent refusal), by their USB bus
    name. ANY_BRIDGE only when the refused device had no name, and only while a bridge device stays on USB. One object
    per window, kept on the Bus (marks_for): the Goggles table (risk box, consent at its Start) and Home's Start (the
    bar, Home, the Simulator tab: gui/home.with_marks) read the same marks, so such a device starts only through the
    ticked risk box. A mark goes when its device leaves the USB list."""

    def __init__(self):
        self._names = set()
        self._lock = threading.Lock()

    def add(self, bus_name):
        with self._lock:
            self._names.add(str(bus_name or ANY_BRIDGE).lower())

    def names(self):
        with self._lock:
            return frozenset(self._names)

    def covers(self, bus_name):
        names = self.names()
        return bool(names) and ((str(bus_name or '').lower() in names) or ANY_BRIDGE in names)

    def keep(self, rows):
        """Drop the marks of devices no longer in `rows` (device_rows of a fresh USB list)."""
        present = {(r.get('bus_name') or '').lower() for r in rows or ()}
        bridge = any(r.get('path') == 'bridge' for r in rows or ())
        with self._lock:
            self._names = {n for n in self._names if (bridge if n == ANY_BRIDGE else n in present)}


_MARKS_LOCK = threading.Lock()


def marks_for(bus):
    """The window's one Goggles2Marks, kept on the Bus (a fresh one when there is no bus)."""
    if bus is None:
        return Goggles2Marks()
    with _MARKS_LOCK:
        marks = getattr(bus, 'g2_marks', None)
        if not isinstance(marks, Goggles2Marks):
            marks = Goggles2Marks()
            try:
                bus.g2_marks = marks
            except Exception:  # noqa: BLE001 - a bus without attributes: this api keeps its own
                pass
        return marks


def flat_url(target):
    """The address the PC browser opens on goggles without head tracking: DeoVR (with the app's UTM, as the 360
    session marks it), YouTube, or a pasted http(s) address as it is. Anything else raises ValueError."""
    t = str(target or '').strip()
    if t.lower() in FLAT_URLS:
        url = FLAT_URLS[t.lower()]
    else:
        parts = urllib.parse.urlsplit(t)
        if parts.scheme.lower() not in ('http', 'https') or not parts.netloc or any(c.isspace() for c in t):
            raise ValueError('This address cannot be opened: paste an http or https address. Nothing was started.')
        url = t
    try:
        from web360.session import deovr_utm
        return deovr_utm(url)
    except Exception:  # noqa: BLE001 - no sender module here: the address as it is
        return url


def _chrome_or_edge():
    """True/False: Chrome or Edge is on this PC (the head-tracking session's browser; the launcher's `web360_check`
    refuses without one). None when that cannot be read here (the launcher's gate decides, as before)."""
    try:
        from web360.browser import find_browser
        return bool(find_browser())
    except Exception:  # noqa: BLE001
        return None


def _browser_not_used_yet():
    """True while the program's own browser profile has never run (u164-fix F4: the "sign in here once" line)."""
    try:
        from web360.browser import profile_used
        return not profile_used()
    except Exception:  # noqa: BLE001 - no sender module here: no line
        return False


def open_flat(url):
    """Open `url` full screen in Chrome / Edge (a new window of the person's own browser), else the default
    browser. Never raises; False when nothing could be opened."""
    try:
        from web360.browser import find_browser
        exe = find_browser()
    except Exception:  # noqa: BLE001
        exe = None
    if exe:
        try:
            subprocess.Popen([exe, '--new-window', '--start-fullscreen', url], close_fds=True,
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            return True
        except Exception:  # noqa: BLE001
            pass
    try:
        return webbrowser.open(url, new=1) is not False
    except Exception:  # noqa: BLE001
        return False


def chip_flags():
    """u161-quality B1 item 3: the saved Quality chip as the bridge's `--fps=` / `--bridge-bitrate-mbps=`
    (gui/home.BRIDGE_CHIPS; Auto or an unreadable setting: none, the bridge's own default)."""
    try:
        from gui.home import bridge_flags, saved_bridge_manual, saved_preset
        return bridge_flags(saved_preset(), saved_bridge_manual())     # B2: with the manual bridge settings
    except Exception:  # noqa: BLE001 - the bridge's default, as before
        return []


def _launcher():
    import shramko_goggles_link as sl
    return sl


def _log(text):
    """One line of the 360 tab in the run log (as the launcher's own lines); never raises."""
    try:
        sl = _launcher()
        line = '360 tab: ' + text
        path = None if sl.LOG.get('fh') else sl.LOG.get('path')
        if path is not None and Path(path).is_file():
            # u164 I3: no session runs, so log_only() writes nothing; the report reads sl.LOG['path'] (it stays after a
            # run), so the window-level line goes to the end of that last run log. No run yet = no log to carry it.
            with open(path, 'a', encoding='utf-8') as fh:
                fh.write(line + '\n')
        else:
            sl.log_only(line)
    except Exception:  # noqa: BLE001
        pass


def device_state(dev):
    """One word for the table from PnP data only."""
    probs = [n.get('problem') for n in dev.get('nodes') or [] if n.get('problem')]
    if probs:
        return 'driver problem (code %s)' % probs[0]
    if 'adb' in (dev.get('layout') or {}).values():
        return 'service mode'
    return 'connected'


def device_rows(devs, selected=None, answered_g2=()):
    """Table rows from `winpnp.dji_devices()` entries. `path` is what the launcher's `device_profiles.dispatch` gives
    the device with the experimental flag (the Goggles 2 / Integra button), so a Goggles 3 shows 'receiver', a Goggles
    2 / Integra 'bridge', an N3 or another named model 'refused'; a drone or a controller is 'refused' as in
    `winpnp.pick_device`, which never takes it."""
    import device_profiles as dp
    rows = []
    for d in devs or []:
        code, verdict = d.get('code'), d.get('verdict')
        other = d.get('kind') == 'other'
        path = 'refused' if other else dp.dispatch(code, verdict, experimental=True)
        prof = dp.PROFILES.get(code)
        if other:
            model = OTHER_MODEL
        elif prof is not None:
            model = prof.name
        elif verdict == 'not_zv902' and dp.asks_model(d, devs):
            model = E3T_MODEL                 # 1.7.1: a Goggles 3 switched on by charging can show like this too
        elif verdict == 'not_zv902':
            model = BRIDGE_MODEL
        else:
            model = UNKNOWN_MODEL
        bus = d.get('bus_name') or ''
        risk = path == 'bridge' and bridge_risk(code)
        # u161-ux S2 item 10: a bridge device whose identity answered Goggles 2 (the bridge's consent refusal; its USB
        # name, e.g. e3t-<serial>, did not say so) gets the Goggles 2 row, its risk box and the consent at Start
        answered = path == 'bridge' and not risk and bool(answered_g2) and (
            bus.lower() in answered_g2 or ANY_BRIDGE in answered_g2)
        if answered:
            risk, model = True, ANSWERED_G2_MODEL
        rows.append({'bus_name': bus, 'model': model, 'code': code, 'path': path,
                     'supported': bool(prof is not None and prof.supported and not other)
                     or (path == 'bridge' and not risk),
                     'experimental': risk, 'risk': risk, 'state': device_state(d), 'kind': d.get('kind') or '',
                     'port': d.get('port') or '', 'selected': bool(selected) and bus == selected})
    return rows


def goggles_option(options):
    """The value of `--goggles <name>` / `--goggles=<name>` in launcher options, or ''."""
    opts = [str(a) for a in options or ()]
    for i, a in enumerate(opts):
        if a == '--goggles' and i + 1 < len(opts):
            return opts[i + 1]
        if a.startswith('--goggles='):
            return a.split('=', 1)[1]
    return ''


def web360_options(target, fov, drag=None):
    """`--web360=<target>` (+ `--web360-fov=<deg>`), the `--name=value` form the launcher hands to the sender. The
    target and the angle are checked by the launcher (`web360_check`: deovr, youtube or an address; 20..120 degrees)
    and refused there exactly as on the console. Only custom addresses accept signed mouse sensitivities."""
    t = 'deovr' if target is None else str(target).strip()
    if not t:
        raise ValueError('Paste a 360 address first. Nothing was started.')
    if t.lower() in js.WEB360_TARGETS:
        t = t.lower()
    out = ['--web360=' + t]
    if drag is not None and t not in js.WEB360_TARGETS:
        if (not isinstance(drag, (list, tuple)) or len(drag) != 2 or
                not all(type(v) in (int, float) and 0.1 <= abs(v) <= 5 for v in drag)):
            raise ValueError(tr('py.goggles.drag_sensitivity', 'Mouse sensitivity must be between 0.1 and 5.'))
        out.append('--web360-drag=%g,%g' % tuple(drag))
    if fov not in (None, ''):
        if isinstance(fov, bool):
            raise ValueError('The field of view must be a number of degrees. Nothing was started.')
        try:
            v = float(fov)
        except (TypeError, ValueError):
            raise ValueError('The field of view must be a number of degrees. Nothing was started.') from None
        out.append('--web360-fov=%g' % v)
    return out


def own_pc():
    return os.environ.get(TEST_PC_ENV, '').strip() == '1'


def _test_mark():
    return '&t=1' if own_pc() else ''


def count_path(version):
    return js.DEOVR_COUNT_PATH.format(version=urllib.parse.quote(str(version or ''), safe='')) + _test_mark()


def time_path(version, open_s, track_s):
    """The DeoVR time GET: whole seconds (the site rounds them to 10 s and caps them at 12 h)."""
    return js.DEOVR_TIME_PATH.format(version=urllib.parse.quote(str(version or ''), safe=''), open=max(0, int(open_s)),
                                     track=max(0, min(int(track_s), int(open_s)))) + _test_mark()


def send_count(version, connect=None, timeout=COUNT_TIMEOUT_S, path=None):
    """The one DeoVR click count: GET https://COUNT_HOST + count_path(version) (or `path`: the time GET). Not followed
    (a 302 is the answer), the body is not read, every failure is swallowed. Returns the HTTP status or None."""
    conn = None
    try:
        conn = (connect or http.client.HTTPSConnection)(COUNT_HOST, timeout=timeout)
        conn.request('GET', path or count_path(version),
                     headers={'User-Agent': 'ShramkoGogglesLink/%s' % (version or ''), 'Connection': 'close'})
        return conn.getresponse().status
    except Exception:  # noqa: BLE001 - the count never stops or slows a session beyond the timeout
        return None
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass


def web360_sessions():
    """The 360 browser sessions of this process that are not stopped yet (eyepiece_pc keeps them in `_WEB360_OPEN`)."""
    ep = sys.modules.get('eyepiece_pc')
    return list(getattr(ep, '_WEB360_OPEN', None) or ())


def deovr_watch(version, before=(), sessions=web360_sessions, send=None, poll_s=WATCH_POLL_S, appear_s=WATCH_APPEAR_S,
                clock=time.monotonic, sleep=time.sleep):
    """The DeoVR time of the 360 session one Watch DeoVR 360 click started: the first session in `sessions()` whose
    id is not in `before` (the ones open at the click), waited for up to `appear_s`; then looked at every `poll_s`
    until it ended (not alive, or gone from the list); its `deovr_time.seconds()` go in ONE GET (time_path). Returns
    (open, track) as sent, or None when no session came. Never raises."""
    try:
        send = send or (lambda path: send_count(version, path=path))
        deadline = clock() + appear_s
        s = None
        while s is None:
            s = next((x for x in sessions() if id(x) not in before and getattr(x, 'deovr_time', None) is not None), None)
            if s is None:
                if clock() >= deadline:
                    return None
                sleep(poll_s)
        while getattr(s, 'alive', False) and any(x is s for x in sessions()):
            sleep(poll_s)
        open_s, track = s.deovr_time.seconds()
        send(time_path(version, open_s, track))
        return open_s, track
    except Exception:  # noqa: BLE001 - the count never touches the session
        return None


def start_deovr_watch(version, before):
    t = threading.Thread(target=deovr_watch, args=(version, before), name='deovr-time', daemon=True)
    t.start()
    return t


def web360_live_pose():
    """The head pose our 360 browser is fed right now (read only): the sender's `stats['pose']` through the open
    web360 session of this process (eyepiece_pc keeps them in `_WEB360_OPEN` until stopped). None without one."""
    ep = sys.modules.get('eyepiece_pc')
    for s in reversed(list(getattr(ep, '_WEB360_OPEN', None) or ())):
        if not getattr(s, 'alive', False):
            continue
        from web360.session import read_pose
        p = read_pose(s.pose_source)
        if p is None:
            return None
        meta = getattr(s, 'pose_meta', None)
        pt = meta()[1] if callable(meta) else None
        return {'yaw': p[0], 'pitch': p[1], 'roll': p[2],
                'age_ms': (time.perf_counter() - pt) * 1000.0 if pt else None}
    return None


class GogglesApi(js.GogglesApi):

    def __init__(self, session, emit, pnp=None, count=None, version=None, live_pose=None, opener=None,
                 flat_wait_s=FLAT_WAIT_S, time_watch=None, page_opener=None):
        self._session, self._emit = session, emit
        self._open_page = page_opener or webbrowser.open     # 181-n3: the N3 firmware page (tests inject it)
        self._bus = getattr(emit, '__self__', None)        # host.Bus (lane A docs): its last 'pose' event
        self._pnp = pnp
        self._count = count or send_count
        # an injected `count` (tests) never starts the real time watcher: it could send a real GET to the site
        self._time_watch = time_watch or (start_deovr_watch if count is None else (lambda version, before: None))
        self._version = version
        self._live_pose = live_pose or web360_live_pose
        self._selected = None
        self._open_flat = opener or open_flat
        self._flat_wait_s = flat_wait_s
        self._flat_thread = None      # the waiter that opens the page once a just-started picture shows (tests join)
        self._marks = marks_for(self._bus)   # item 10 / review 28 M1: devices that answered as a Goggles 2
        sinks = getattr(self._bus, 'sinks', None)
        if isinstance(sinks, list):
            sinks.append(self._on_event)

    def _on_event(self, name, payload):
        """u161-ux S2 item 10: the bridge's consent refusal (gui/texts.needs_consent) marks the device it was about
        (review 28 m4: that device, not the run): the session's `--goggles`, else the chosen one, else the only bridge
        device on USB, else ANY_BRIDGE (until no bridge device is on USB). Never raises."""
        try:
            from gui import texts
            if name in ('status', 'session_end') and texts.needs_consent(payload):
                name = self._refused_name()
                self._marks.add(name)
                _log('Goggles 2 consent refusal: the Goggles screen shows the risk box for %s'
                     % (name or 'the bridge device'))
        except Exception:  # noqa: BLE001
            pass

    def _refused_name(self):
        opts = [str(a) for a in getattr(self._session, 'last_options', None) or ()]
        name = goggles_option(opts)
        if name or self._selected:
            return name or self._selected
        try:
            bridge = [r['bus_name'] for r in device_rows(self._devices()) if r['path'] == 'bridge']
        except Exception:  # noqa: BLE001
            bridge = []
        return bridge[0] if len(bridge) == 1 and bridge[0] else ANY_BRIDGE

    def _rows(self):
        """device_rows of a fresh USB list with the marks applied; marks of devices that left are dropped."""
        rows = device_rows(self._devices(), self._selected, self._marks.names())
        self._marks.keep(rows)
        return rows

    # -- helpers -------------------------------------------------------------------------------------------
    def _devices(self):
        if self._pnp is not None:
            return self._pnp()
        import winpnp
        return winpnp.dji_devices()

    def _version_text(self):
        if self._version is None:
            try:
                self._version = _launcher().__version__
            except Exception:  # noqa: BLE001
                self._version = ''
        return self._version

    def _with_goggles(self, options):
        return options + (['--goggles', self._selected] if self._selected else [])

    def _status(self):
        return (getattr(self._bus, 'last', None) or {}).get('status') or {}

    def _bridge_row(self):
        """(rows read, the bridge row this click is about or None): the chosen row, else the only goggles row. Rows
        None when the USB list could not be read (then the launcher's own gates decide, as before)."""
        try:
            rows = [r for r in self._rows() if r['kind'] != 'other']
        except Exception:  # noqa: BLE001
            return None, None
        pick = [r for r in rows if r['bus_name'] == self._selected] if self._selected else rows
        if len(pick) == 1 and pick[0]['path'] == 'bridge':
            return rows, pick[0]
        return rows, None

    def _ambiguous_with_bridge(self, rows):
        """True when several goggles are on USB, none is chosen, and one of them takes the bridge path: the 360
        session (Goggles 3 only) must not start on a guess."""
        return bool(rows) and not self._selected and len(rows) > 1 and any(r['path'] == 'bridge' for r in rows)

    def _open_when_picture(self, url, start_status):
        """After a start: open `url` once the status says 'picture'; give up when the session ends or after
        flat_wait_s. Runs in its own thread (the start call returns at once)."""
        def wait():
            end = time.monotonic() + self._flat_wait_s
            while time.monotonic() < end:
                st = self._status()
                state = st.get('state')
                if state == 'picture':
                    self._open_flat(url)
                    return
                if st is not start_status and state in ('ended', 'error', 'idle'):
                    break
                time.sleep(0.2)
            # no picture: the session's own end text says why; the page stays closed (FLAT_LATE_TEXT in the log)
            _log(FLAT_LATE_TEXT)
        th = threading.Thread(target=wait, name='ggl-flat360', daemon=True)
        self._flat_thread = th
        th.start()
        return th

    def _watch_flat(self, target, row, was_busy, st):
        """S1 item 2, goggles without head tracking: the site in the PC browser on the streamed desktop. A running
        picture: open now. Starting: open when it shows. Nothing runs: start the same bridge session the Goggles
        screen starts (a Goggles 2 needs its risk box there first), then open. `was_busy`/`st`: what ran at the
        click (m4: a session that was busy then is never followed by a start here)."""
        try:
            url = flat_url(target)
        except ValueError as e:
            return js.fail('invalid', str(e))
        if was_busy or row is None:
            state = st.get('state')
            if state == 'picture':
                opened = self._open_flat(url)
                if opened is False:
                    return js.fail('no_browser', tr('py.goggles.no_browser', 'Could not open the browser. Open {url} in Chrome or Edge.', url=url))
                return js.ok(kind='flat', url=url, note=tr('py.goggles.flat', FLAT_TEXT), opened=True)
            if state in ('starting', 'waiting') and st.get('kind') == 'bridge':
                self._open_when_picture(url, st)
                return js.ok(kind='flat', url=url, note=tr('py.goggles.flat', FLAT_TEXT), opened=False)
            return js.fail('busy', tr('py.goggles.busy', 'A session is already running. Stop it first.'))
        if row['risk']:
            return dict(js.fail('bridge', tr('py.goggles.risk_first', RISK_FIRST_TEXT)), screen='goggles')
        res = self.start_bridge(False)
        if not (isinstance(res, dict) and res.get('ok')):
            return res
        self._open_when_picture(url, self._status())
        return js.ok(kind='flat', url=url, note=tr('py.goggles.flat', FLAT_TEXT), opened=False)

    def _switch_to_360(self, was_busy, st):
        """S1 item 2, Goggles 3: a running picture (or 360) session ends through the one stop path (clean_stop, as
        the Stop button), then the 360 session starts. Never a kill: a stop that did not end clean starts nothing.
        `was_busy`/`st` are read at the click, before the USB list (m4): a session that was busy then and ended
        without this switch stopping it (the person's Stop came first: clean_stop answers NOTHING_RUNS) starts
        nothing and the answer is STOPPED_TEXT. None = go on with the start; a dict = the answer to return.
        Review 28 R1-1: decided by clean_stop's `code`, never by its `text` (shown in the window's language)."""
        if not was_busy:
            return None
        from gui.stream import NOTHING_RUNS_CODE
        if st.get('state') in ('starting', 'waiting', 'picture') and st.get('kind') in SWITCH_KINDS:
            # R2-1: the person's Stop may have begun during the USB read: then it is their stop, not this switch's,
            # and nothing starts after it
            if self._status().get('state') not in ('starting', 'waiting', 'picture'):
                _log('360 click after a Stop: ' + STOPPED_TEXT)
                return js.ok(kind=None, stopped=True, note=tr('py.goggles.stopped', STOPPED_TEXT))
            res = self._session.clean_stop(SWITCH_REASON)
            if not (isinstance(res, dict) and res.get('ok') and res.get('clean')):
                return js.fail('busy', tr('py.goggles.switch_late', SWITCH_LATE_TEXT))
            if res.get('code') != NOTHING_RUNS_CODE:
                return None           # this switch stopped it: the 360 session starts
        elif self._session.busy():
            return None               # run_session answers 'busy' as before (a stop, uninstall, report...)
        _log('360 click after a Stop: ' + STOPPED_TEXT)
        return js.ok(kind=None, stopped=True, note=tr('py.goggles.stopped', STOPPED_TEXT))

    # -- the contract --------------------------------------------------------------------------------------
    def devices(self):
        try:
            rows = self._rows()
        except Exception as e:  # noqa: BLE001
            return js.fail('failed', tr('py.goggles.usb_failed', 'The USB list could not be read: {error}', error=e))
        notes = {}
        try:
            import bridge_goggles2 as bridge
            notes = {'bridge_notice': bridge.EXPERIMENTAL_NOTICE, 'virtual_flight': bridge.VIRTUAL_FLIGHT_HINT}
        except Exception:  # noqa: BLE001 - the bridge module missing: the button's run says "not available"
            pass
        try:
            import n3_report
            notes['n3_consent'] = n3_report.CONSENT
        except Exception:  # noqa: BLE001
            pass
        return js.ok(devices=rows, selected=self._selected, taken=self._taken(), usb_restore=os.name == 'nt', **notes)

    def _taken(self):
        """1.10.3: the Analog FPV panel or the Goggles -> PC tab uses the goggles now: run_session would refuse, so the
        page does not offer the removal. A session of this window is not looked at here: the page knows its state."""
        from gui import stream
        return stream._receiving() or stream._analog_gate(self._selected) == 'analog_busy'

    def select(self, bus_name):
        # review 28 A3: the table the window shows locked is locked here too while a session runs
        if self._session.busy():
            return js.fail('busy', tr('py.goggles.select_busy', SELECT_BUSY_TEXT))
        if bus_name in (None, ''):
            self._selected = None
            return js.ok(bus_name=None)
        name = str(bus_name)
        try:
            names = [r['bus_name'] for r in device_rows(self._devices())]
        except Exception as e:  # noqa: BLE001
            return js.fail('failed', tr('py.goggles.usb_failed', 'The USB list could not be read: {error}', error=e))
        if name not in names:
            return js.fail('unknown', tr('py.goggles.unknown_device', 'No DJI device named {name} is on USB now.', name=repr(name)))
        self._selected = name
        return js.ok(bus_name=name)

    def watch_web360(self, target, fov, drag=None):
        try:
            options = web360_options(target, fov, drag)
        except ValueError as e:
            return js.fail('invalid', str(e))
        flat = target if target is not None else 'deovr'
        return self._route_360(options, lambda row, was_busy, st: self._watch_flat(flat, row, was_busy, st))

    def _open_head_tracked(self, url, flat):
        """u163-simpose stage B (the Simulator tab): `url` in the Goggles 3 head-tracking session, routed exactly as
        watch_web360 routes a site (the same refusals, the switch of a running Goggles 3 session through clean_stop,
        the launcher's own web360 gates, monitor switch and restores). A bridge stream or bridge goggles, or no
        Goggles 3 running or on USB: `flat()` answers (the page in the person's browser). No Chrome or Edge on this
        PC (review 31 m5): the launcher's web360 gate would refuse the session, so `flat()` answers at once."""
        if _chrome_or_edge() is False:
            return flat()
        return self._route_360(['--web360=' + str(url)], lambda row, was_busy, st: flat(), need_g3=True)

    def _goggles3_here(self, rows, was_busy, st):
        """A Goggles 3 session runs (a switchable kind; a bridge stream was routed before) or the chosen goggles,
        else any goggles on USB, take the receiver path."""
        if was_busy and st.get('kind') in SWITCH_KINDS:
            return True
        pick = [r for r in rows or () if r['bus_name'] == self._selected] if self._selected else list(rows or ())
        return any(r.get('path') == 'receiver' for r in pick)

    def _route_360(self, options, flat, need_g3=False):
        # m4: what runs is read at the click, before the USB list (a Stop pressed during that read wins)
        was_busy, st = self._session.busy(), self._status()
        if was_busy and st.get('kind') == 'bridge':
            return flat(None, was_busy, st)    # m3: a bridge stream runs: the site opens in it
        # S1 item 2: route by the goggles on USB, never the Goggles 3 360 session on a bridge device (it ended in
        # "not a Goggles 3" on an Integra, report A-20261205-0005)
        _rows, row = self._bridge_row()
        if row is not None:
            return flat(row, was_busy, st)
        if self._ambiguous_with_bridge(_rows):
            return js.fail('choose', tr('py.goggles.choose_360', CHOOSE_360_TEXT))   # review 27 round 2: never the 360 session on a guess
        if need_g3 and not self._goggles3_here(_rows, was_busy, st):
            return flat(None, was_busy, st)
        # review 28 A3: the switch restarts on the goggles of the session it stops, never on a newer table choice
        running = goggles_option(getattr(self._session, 'last_options', None)) if was_busy else ''
        late = self._switch_to_360(was_busy, st)
        if late is not None:
            return late
        first = _browser_not_used_yet()
        before = {id(x) for x in web360_sessions()}     # the DeoVR time is of the session THIS click starts
        res = self._session.run_session('web360', options + ['--goggles', running] if running
                                        else self._with_goggles(options))
        if isinstance(res, dict) and res.get('ok') and options[0] == '--web360=deovr':
            self._count(self._version_text())
            try:
                self._time_watch(self._version_text(), before)
            except Exception:  # noqa: BLE001 - the count never stops the session
                pass
        if isinstance(res, dict) and res.get('ok') and first:
            res = dict(res, hint=tr('py.web360.own_browser', OWN_BROWSER_TEXT))
        return res

    def play360(self, path):
        p = str(path or '').strip().strip('"').strip()
        if not p:
            return js.fail('invalid', tr('py.goggles.choose_file', 'Choose a 360 video file first. Nothing was started.'))
        # M2 (review 27): the own video is the Goggles 3 360 session (head tracking). On goggles without it (the
        # chosen or only bridge row, or a running bridge stream) a refusal, logged: a 360 file played flat in a
        # browser shows the stretched whole sphere, while the person's own player on the streamed screen plays it.
        busy_bridge = self._session.busy() and self._status().get('kind') == 'bridge'
        rows, row = self._bridge_row()
        if busy_bridge or row is not None:
            _log(PLAY360_FLAT_TEXT)
            return js.fail('no_head_tracking', tr('py.goggles.play360_flat', PLAY360_FLAT_TEXT))
        if self._ambiguous_with_bridge(rows):
            return js.fail('choose', tr('py.goggles.choose_360', CHOOSE_360_TEXT))
        return self._session.run_session('play360', self._with_goggles(['--play360=' + p]))

    def pose(self):
        if not self._session.busy():
            return js.fail('no_pose', tr('py.goggles.no_pose', NO_POSE_TEXT))
        p = None
        try:
            p = self._live_pose()
        except Exception:  # noqa: BLE001
            p = None
        if p is None and self._bus is not None:
            p = (getattr(self._bus, 'last', None) or {}).get('pose')
        if not p:
            return js.fail('no_pose', tr('py.goggles.no_pose', NO_POSE_TEXT))
        try:
            age = p.get('age_ms')
            return js.ok(yaw=round(float(p['yaw']), 1), pitch=round(float(p['pitch']), 1),
                         roll=round(float(p.get('roll') or 0.0), 1),
                         age_ms=None if age is None else round(float(age), 1))
        except (KeyError, TypeError, ValueError):
            return js.fail('no_pose', tr('py.goggles.no_pose', NO_POSE_TEXT))

    def start_bridge(self, risk_ack):
        import device_profiles as dp
        # S1 item 3: the risk box only for a Goggles 2 (or when the USB list cannot say which goggles these are)
        rows, row = self._bridge_row()
        rows = rows or []
        if row is None and not self._selected and len(rows) > 1:
            cands = [r for r in rows if r['path'] == 'bridge' and r['bus_name']]
            row = cands[0] if len(cands) == 1 else None      # the one the start below would take
        if risk_ack is not True and (row is None or row['risk']):
            return js.fail('risk_not_accepted', tr('py.goggles.risk', RISK_TEXT))
        target = self._selected
        if not target:
            if len(rows) > 1:
                cands = [r['bus_name'] for r in rows if r['path'] == 'bridge' and r['bus_name']]
                if len(cands) != 1:
                    return js.fail('choose', tr('py.goggles.choose', CHOOSE_TEXT))
                target = cands[0]
        # contract C1 (M1, review 27): the consent only from this ticked start on a Goggles 2 row or goggles the USB
        # list cannot name; Home, the Simulator tab and the 360 flat start (start_bridge(False)) never add it
        consent = [CONSENT_FLAG] if risk_ack is True and (row is None or row['risk']) else []
        # B1 item 3 + A (review 29, lead): the saved chip's flags only together with `--goggles <bus name>` of a
        # Goggles 2 / Integra row the USB list names (the chosen one, else the only row). Nothing named, a Goggles 3
        # or an unreadable list: no chip flags, so a device the launcher finds at launch never gets the chip's --fps.
        chips = chip_flags()
        pin = target or (row['bus_name'] if row is not None and len(rows) == 1 else None)
        if not (pin and any(r['path'] == 'bridge' and r['bus_name'] == pin for r in rows)):
            if chips and not pin:
                from gui.home import log_unpinned
                log_unpinned()             # r2-m2: no USB name: said in the run log, not dropped silently
            chips = []
        name = target or (pin if chips else None)
        return self._session.run_session('bridge', [dp.BRIDGE_FLAG] + (['--goggles', name] if name else [])
                                         + consent + chips)

    def n3_report(self, risk_ack):
        if risk_ack is not True:
            return js.fail('risk_not_accepted', tr('py.goggles.risk', RISK_TEXT))
        return self._session.run_session('n3_report', [_launcher().N3_REPORT_FLAG])

    def n3_stream(self, risk_ack, firmware=None, monitor=None):
        """172-n3 / 181-n3: the experimental N3 picture, from the window. Same session mechanism and the same
        flag the console uses (--experimental-n3-stream). Before any session starts, the firmware gate (bug
        B-063) refuses unless the user picked a firmware where a user got the picture (01.00.0900 / 01.00.0400):
        the N3 cannot report its firmware over USB until the root channel is up, so the window asks for it and
        the number is passed on as --n3-firmware=NUMBER. The launcher (n3_adb.refuse_usb) still refuses unless
        the one DJI device on USB is an N3 by its bus name, so a Goggles 3 / Integra next to it is never
        touched. The launcher runs the whole OpenN3Display v0.6.3 chain (orchestrator/n3_screen.py over
        orchestrator/n3_transport.py), not the old n3_video0/n3_adb picture path. Stop is the normal Session
        stop: the chain brings the DJI screen back and removes the receiver; the receiver also restores the DJI
        screen itself if the PC link drops.
        1101-n3: `monitor` = the id of the screen the person picked (a home.monitors() row; the card asks only when
        the PC has more than one). It goes on as --monitor=ID; no pick, or anything that is not such a number,
        leaves the options as they were and the launcher takes the main screen."""
        if risk_ack is not True:
            return js.fail('risk_not_accepted', tr('py.goggles.risk', RISK_TEXT))
        launcher = _launcher()             # puts orchestrator/ on the path for n3_firmware
        import n3_firmware
        fw = firmware.strip() if isinstance(firmware, str) else ''
        if not fw:
            return js.fail('n3_firmware_missing', tr('py.goggles.n3_firmware_ask', N3_FW_ASK_TEXT))
        key = n3_firmware.canonical(fw)
        if key is None:                    # 'another number' or anything not in the N3 table
            return dict(js.fail('n3_firmware_blocked', tr('py.goggles.n3_firmware_other', N3_FW_OTHER_TEXT)), help=True)
        if not n3_firmware.is_allowed(key):
            text = tr('py.goggles.n3_firmware_blocked', N3_FW_BLOCKED_TEXT, fw=key)
            if key == n3_firmware.ACCESS_ONLY_FIRMWARE:
                text += ' ' + tr('py.goggles.n3_fw_0500', N3_FW_0500_TEXT)
            return dict(js.fail('n3_firmware_blocked', text), help=True)
        options = [launcher.N3_STREAM_FLAG, '%s=%s' % (launcher.N3_FW_FLAG, key)]
        if isinstance(monitor, str) and MONITOR_ID.fullmatch(monitor):
            options.append('--monitor=%s' % monitor)
        return self._session.run_session('n3_stream', options)

    def n3_analog(self, risk_ack, firmware=None):
        """181-n3-onebutton: ONE start for the N3 analog Try, as a Goggles 3 runs it. The firmware preflight first
        (n3_firmware.onebutton_refusal: 01.00.0900 only; 1000 and newer get the text that a one-time downgrade in
        DJI Assistant 2 is the user's own step, downgrade=True; nothing starts). Then the analog panel's checked
        package for the N3 (AnalogApi.n3_package), then one Session: the window's DJI Assistant 2 check and the
        launcher's assistant_gate, the temp-root (n3_adb), the analog package's Try and on every end its `end`
        and the rollback (--experimental-n3-analog, orchestrator/n3_onebutton.py)."""
        if risk_ack is not True:
            return js.fail('risk_not_accepted', tr('py.goggles.risk', RISK_TEXT))
        launcher = _launcher()             # puts orchestrator/ on the path for n3_firmware
        import n3_firmware
        fw = firmware.strip() if isinstance(firmware, str) else ''
        if not fw:
            return js.fail('n3_firmware_missing', tr('py.goggles.n3_firmware_ask', N3_FW_ASK_TEXT))
        if n3_firmware.onebutton_refusal(fw):
            down = n3_firmware.needs_downgrade(fw)
            shown = n3_firmware.canonical(fw) or fw
            text = (tr('py.goggles.n3_analog_downgrade', N3_ANALOG_DOWNGRADE_TEXT, fw=shown) if down
                    else tr('py.goggles.n3_analog_other', N3_ANALOG_OTHER_TEXT, fw=shown))
            return dict(js.fail('n3_firmware_blocked', text), help=True, downgrade=down)
        from gui import analog
        panel = analog.ACTIVE
        try:
            pkg = panel.n3_package() if panel is not None else None
        except Exception:  # noqa: BLE001 - a package that cannot be prepared starts nothing
            pkg = None
        if not pkg or not pkg.get('folder'):
            return js.fail('n3_no_package', tr('py.goggles.n3_analog_no_package', N3_NO_PACKAGE_TEXT))
        # the channel's validated `writes` of that version: the launcher judges the Try's real writes against them
        import tempfile
        fd, writes_file = tempfile.mkstemp(prefix='gl-n3-writes-', suffix='.json')
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(list(pkg.get('writes') or []), f)
        return self._session.run_session('n3_analog', [launcher.N3_ANALOG_FLAG,
                                                       '%s=%s' % (launcher.N3_FW_FLAG, n3_firmware.ANALOG_FIRMWARE),
                                                       '%s=%s' % (launcher.N3_ANALOG_PKG_FLAG, pkg['folder']),
                                                       '%s=%s' % (launcher.N3_ANALOG_WRITES_FLAG, writes_file)])

    def n3_firmware_help(self):
        """181-n3: open the N3 firmware page (how to check, update or roll back) in the browser. The window shows
        this next to a refused firmware pick; it is a fixed page of this repository, nothing goes to the goggles."""
        import n3_firmware
        url = N3_FIRMWARE_URL
        try:
            opened = self._open_page(url)
        except Exception:  # noqa: BLE001
            opened = False
        if opened is False:
            return js.fail('no_browser', tr('py.goggles.no_browser', 'Could not open the browser. Open {url} in Chrome or Edge.', url=url))
        return js.ok(url=url, doc=n3_firmware.GATE_DOC)
