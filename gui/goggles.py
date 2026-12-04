"""Lane B: `goggles.*` of the JS API (gui/jsapi.GogglesApi). The device table, Watch DeoVR 360 (YouTube 360, a pasted
address), a local 360 file, the live head pose, the Goggles 2 / Integra button and the N3 readiness report.

Every session goes through `Session.run_session` (lane A, gui/stream.py) with exactly the options the console gets for
the same choice; this file starts no thread, opens no USB device and runs no adb. Which path a device takes is decided
by the launcher (`bridge_path()`, `device_profiles.dispatch`), never here: the window only adds `--experimental-bridge`
after the risk box and `--goggles <bus name>` for the device chosen in the table. The table reads the Windows PnP list
only (`winpnp.dji_devices`): nothing is opened and nothing is sent.

Watch DeoVR 360 (lead 24 decision 1): after the session started, one GET to `DEOVR_COUNT_PATH` on the site, not
followed (http.client never follows a redirect), bounded by COUNT_TIMEOUT_S; any failure is ignored and never stops
the session. It runs after `run_session` returned, so it cannot delay or block the start.
"""
import http.client
import sys
import time
import urllib.parse

from gui import jsapi as js

COUNT_HOST = 'drony-bydgoszcz.flyreelstudio.eu'
COUNT_TIMEOUT_S = 3.0
BRIDGE_MODEL = 'DJI Goggles 2 / Goggles Integra'     # code None + the Goggles 2 / Integra USB layout (not_goggles3_text)
UNKNOWN_MODEL = 'DJI device (the model is read when a session starts)'
OTHER_MODEL = 'DJI device that is not goggles (drone, controller or camera)'
RISK_TEXT = 'Tick the box first: this path is experimental. Nothing was started.'
CHOOSE_TEXT = ('Several DJI devices are on USB. Click the Goggles 2 / Integra in the table first, then press the '
               'button again. Nothing was started.')
NO_POSE_TEXT = 'No head pose yet.'


def _launcher():
    import shramko_goggles_link as sl
    return sl


def device_state(dev):
    """One word for the table from PnP data only."""
    probs = [n.get('problem') for n in dev.get('nodes') or [] if n.get('problem')]
    if probs:
        return 'driver problem (code %s)' % probs[0]
    if 'adb' in (dev.get('layout') or {}).values():
        return 'service mode'
    return 'connected'


def device_rows(devs, selected=None):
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
        elif verdict == 'not_zv902':
            model = BRIDGE_MODEL
        else:
            model = UNKNOWN_MODEL
        bus = d.get('bus_name') or ''
        rows.append({'bus_name': bus, 'model': model, 'code': code, 'path': path,
                     'supported': bool(prof is not None and prof.supported and not other),
                     'experimental': path == 'bridge', 'state': device_state(d), 'kind': d.get('kind') or '',
                     'port': d.get('port') or '', 'selected': bool(selected) and bus == selected})
    return rows


def web360_options(target, fov):
    """`--web360=<target>` (+ `--web360-fov=<deg>`), the `--name=value` form the launcher hands to the sender. The
    target and the angle are checked by the launcher (`web360_check`: deovr, youtube or an address; 20..120 degrees)
    and refused there exactly as on the console; here only an empty paste or a non-number is stopped."""
    t = 'deovr' if target is None else str(target).strip()
    if not t:
        raise ValueError('Paste a 360 address first. Nothing was started.')
    if t.lower() in js.WEB360_TARGETS:
        t = t.lower()
    out = ['--web360=' + t]
    if fov not in (None, ''):
        if isinstance(fov, bool):
            raise ValueError('The field of view must be a number of degrees. Nothing was started.')
        try:
            v = float(fov)
        except (TypeError, ValueError):
            raise ValueError('The field of view must be a number of degrees. Nothing was started.') from None
        out.append('--web360-fov=%g' % v)
    return out


def count_path(version):
    return js.DEOVR_COUNT_PATH.format(version=urllib.parse.quote(str(version or ''), safe=''))


def send_count(version, connect=None, timeout=COUNT_TIMEOUT_S):
    """The one DeoVR click count: GET https://COUNT_HOST + count_path(version). Not followed (a 302 is the answer),
    the body is not read, every failure is swallowed. Returns the HTTP status or None."""
    conn = None
    try:
        conn = (connect or http.client.HTTPSConnection)(COUNT_HOST, timeout=timeout)
        conn.request('GET', count_path(version),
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

    def __init__(self, session, emit, pnp=None, count=None, version=None, live_pose=None):
        self._session, self._emit = session, emit
        self._bus = getattr(emit, '__self__', None)        # host.Bus (lane A docs): its last 'pose' event
        self._pnp = pnp
        self._count = count or send_count
        self._version = version
        self._live_pose = live_pose or web360_live_pose
        self._selected = None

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

    # -- the contract --------------------------------------------------------------------------------------
    def devices(self):
        try:
            rows = device_rows(self._devices(), self._selected)
        except Exception as e:  # noqa: BLE001
            return js.fail('failed', 'The USB list could not be read: %s' % e)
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
        return js.ok(devices=rows, selected=self._selected, **notes)

    def select(self, bus_name):
        if bus_name in (None, ''):
            self._selected = None
            return js.ok(bus_name=None)
        name = str(bus_name)
        try:
            names = [r['bus_name'] for r in device_rows(self._devices())]
        except Exception as e:  # noqa: BLE001
            return js.fail('failed', 'The USB list could not be read: %s' % e)
        if name not in names:
            return js.fail('unknown', 'No DJI device named %r is on USB now.' % name)
        self._selected = name
        return js.ok(bus_name=name)

    def watch_web360(self, target, fov):
        try:
            options = web360_options(target, fov)
        except ValueError as e:
            return js.fail('invalid', str(e))
        res = self._session.run_session('web360', self._with_goggles(options))
        if isinstance(res, dict) and res.get('ok') and options[0] == '--web360=deovr':
            self._count(self._version_text())
        return res

    def play360(self, path):
        p = str(path or '').strip().strip('"').strip()
        if not p:
            return js.fail('invalid', 'Choose a 360 video file first. Nothing was started.')
        return self._session.run_session('play360', self._with_goggles(['--play360=' + p]))

    def pose(self):
        if not self._session.busy():
            return js.fail('no_pose', NO_POSE_TEXT)
        p = None
        try:
            p = self._live_pose()
        except Exception:  # noqa: BLE001
            p = None
        if p is None and self._bus is not None:
            p = (getattr(self._bus, 'last', None) or {}).get('pose')
        if not p:
            return js.fail('no_pose', NO_POSE_TEXT)
        try:
            age = p.get('age_ms')
            return js.ok(yaw=round(float(p['yaw']), 1), pitch=round(float(p['pitch']), 1),
                         roll=round(float(p.get('roll') or 0.0), 1),
                         age_ms=None if age is None else round(float(age), 1))
        except (KeyError, TypeError, ValueError):
            return js.fail('no_pose', NO_POSE_TEXT)

    def start_bridge(self, risk_ack):
        if risk_ack is not True:
            return js.fail('risk_not_accepted', RISK_TEXT)
        import device_profiles as dp
        target = self._selected
        if not target:
            try:
                rows = [r for r in device_rows(self._devices()) if r['kind'] != 'other']
            except Exception:  # noqa: BLE001 - no table: the launcher's own device choice (one-device rule) decides
                rows = []
            if len(rows) > 1:
                cands = [r['bus_name'] for r in rows if r['path'] == 'bridge' and r['bus_name']]
                if len(cands) != 1:
                    return js.fail('choose', CHOOSE_TEXT)
                target = cands[0]
        return self._session.run_session('bridge', [dp.BRIDGE_FLAG] + (['--goggles', target] if target else []))

    def n3_report(self, risk_ack):
        if risk_ack is not True:
            return js.fail('risk_not_accepted', RISK_TEXT)
        return self._session.run_session('n3_report', [_launcher().N3_REPORT_FLAG])
