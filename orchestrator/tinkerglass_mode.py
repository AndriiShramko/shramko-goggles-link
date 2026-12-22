# SPDX-License-Identifier: AGPL-3.0-or-later
"""The launcher's tinkerglass mode: the picture through tinkerglass' PC Display mod (docs/TINKERGLASS.md).

On goggles with firmware 01.00.1600 that run tinkerglass (installed by the user from its web app,
https://tinkerglass-org.github.io/tinkerglass/app/, where it stays until removed there) this program changes
nothing on the goggles: no service mode, no adb, no SELinux write, no file in /vendor or /data/local/tmp, no
watchdog. It asks tinkerglass to start PC Display (control link, control 1) and streams to it over the goggles'
USB video interface. Everything on the PC side (capture, encoders, autotune, guards, opentrack, 360) is the same
sender as on the Eyepiece path.

Only with the explicit `--tinkerglass` (console only for now); never chosen automatically. Without it, the
program's own path stops on such goggles (orchestrator/tinkerglass_guard.py, #170), so the two never act on the same
goggles.
"""
import re
import threading
import time

import goggles_link
import tg_usb
import tinkerglass_guard
from tg_wire import FILE_CHUNK

FLAG = '--tinkerglass'
NOT_STREAMING = ('--scan-report', '--uninstall', '--selfcheck', '--restore-usb')   # Eyepiece-path tools

WINDOW_TEXT = ('--tinkerglass runs in the console version for now: start the program with --cli --tinkerglass.\n'
               '  Nothing was sent to the goggles.')

WAIT_TEXT = ('Waiting for DJI Goggles 3 running tinkerglass on USB...\n'
             '  Switch the goggles on with the cable already plugged in. tinkerglass must be installed from its web\n'
             '  app (Install, not "Just try it") with "Start automatically at power-on" on, or started from the\n'
             '  web app (Start) after each power-on.')
WAIT_AGAIN_S = 60.0
NOT_RUNNING_HINT = ('  Open the tinkerglass web app (https://tinkerglass-org.github.io/tinkerglass/app/) in Chrome or '
                    'Edge,\n  Connect, and press Start (or turn on "Start automatically at power-on"). Close the '
                    'web app\'s tab\n  before streaming: its PC Display panel and this program cannot use the '
                    'video interface at once.')
REFUSED_HINT = ('  Nothing was changed on the goggles. Fix it in the tinkerglass web app, then run this program again.')
READY_STOP = ('Stop: close this window or press Ctrl+C (the goggles\' own screen comes back by itself).\n'
              'On the goggles: Back ends PC Display, OK recenters head tracking.')
NOTICE = ("tinkerglass mode: this run does not use the goggles' service mode and writes nothing to them;\n"
          "tinkerglass' PC Display shows the picture (the service-mode sentence above is about this program's\n"
          "own receiver, which is not used now). Works on firmware 01.00.1600 only; tinkerglass, installed from\n"
          "its web app, stays on the goggles until you remove it there.")
BACK_TEXT = 'PC Display was closed on the goggles (Back). The goggles show their own screen again.'
# review 39 (adversary of #397) m1: the Back line of the bridge's log can be lost, so the end is also read from
# tinkerglass' status (control 1): PC Display no longer runs while the goggles stay on USB = it ended on the goggles
LEFT_TEXT = ('PC Display is no longer running on the goggles (closed with Back, or it stopped there). This program\n'
             '  does not start it again over the goggles\' own screen: run this program again to stream.')
# no answer from the control link after such an end: that many ends in a row with the goggles still on USB, then stop
LEFT_MAX = 2
LEFT_MAX_TEXT = ('PC Display ended on the goggles %d times in a row and the goggles did not say why. This program\n'
                 '  stops here, so PC Display does not come back over the goggles\' own screen. Run it again to '
                 'stream.')
# m2: Launches in a row that did not bring the picture up (FAILED, TIMEOUT, NO_UI, no answer on the video
# interface); as SCREEN_HELD_MAX on the Eyepiece path. The goggles leaving USB, or a picture, start the count again.
START_MAX = 3
START_MAX_TEXT = ('PC Display did not start on the goggles %d times in a row (last: %s).\n'
                  '  This program stops asking the goggles to start it. Start PC Display once from the goggles\' menu '
                  'or the\n  tinkerglass web app to see what it says, then run this program again.')


def wanted(argv):
    """True only for an explicit --tinkerglass (never chosen automatically); never next to an Eyepiece-path tool."""
    return FLAG in argv and not any(f in argv for f in NOT_STREAMING)


def present(log=None):
    """Goggles in tinkerglass' USB mode are on USB (read-only): the guard's own detection (tinkerglass_guard), or a
    bridge on this PC for host tests (TG_PIPE_TCP=127.0.0.1:port; another host counts as nothing here, and
    tinkerglass_rounds refuses it at its start)."""
    try:
        return tg_usb.tcp_override() is not None or tinkerglass_guard.present(log=log)
    except Exception:  # noqa: BLE001 - never raises; the wait text says what to do
        return False


def choose():
    """The one goggles in tinkerglass' USB mode this round uses (tg_usb.choose: the one on USB, or the one
    --goggles names; two raise tg_usb.TwoTinkerglass). None with a TCP bridge (tests)."""
    if tg_usb.tcp_override() is not None:
        return None
    return tg_usb.choose()


# ---------------------------------------------------------------------------------------------
# heat / battery pause over the control link (contract 2, same limits as deploy_goggles3.parse_health)
# ---------------------------------------------------------------------------------------------

THERMAL = '/sys/class/thermal/thermal_zone%d'
MAX_ZONES = 32
MAX_TRIPS = 12
HEALTH_TIMEOUT_S = 3.0
# The battery: the pack's MCU report that dji_sys logs about every 2 s ("DUSS7F : 1,10,real_soc:51,
# bat_on_charge:1,...,temperature:230,..."), as tinkerglass' tgd reads it (contract paths.blackbox_log). While the
# picture streams the log grows by tens of KiB a second, so the newest report is searched backwards from the end
# (tgd's own 64 KiB window then often has none: its status says "battery": null). Measured live 2026-12-05 on a
# Goggles 3, fw 01.00.1600: /sys is mounted but has no /sys/class/thermal (nor hwmon, power_supply): no
# temperature of the goggles at all, as on the Eyepiece path.
BATTERY_LOG = '/blackbox/system/system.log'
BATTERY_LOG_ROTATED = BATTERY_LOG + '.1'
BATTERY_SCAN_CHUNKS = 24             # 24 x 12 KiB backwards at most
BATTERY_STALE_S = 30.0               # older than this against the log's newest line: not today's battery
BATTERY_KEEP_S = 60.0                # a report found within this is used when a probe finds none
_TS = re.compile(r'^\d\d-\d\d (\d\d):(\d\d):(\d\d)(?:\.(\d+))?')
_REPORT = re.compile(r'real_soc:(\d+)')
NO_TEMP_NOTE = ('Low-battery pause: on ({battery}). No heat pause: these goggles report no temperature of their own '
                '(no /sys/class/thermal). Take breaks and stop if they feel hot.')


def _seconds(line):
    m = _TS.match(line)
    if not m:
        return None
    h, mi, sec, frac = m.groups()
    return int(h) * 3600 + int(mi) * 60 + int(sec) + (float('0.' + frac) if frac else 0.0)


def battery_report(text):
    """{'soc', 'charging', 'temp_c'} from the newest complete report line in `text`, or None."""
    for line in reversed(text.splitlines()):
        m = _REPORT.search(line)
        if not m:
            continue
        soc = int(m.group(1))
        if not 0 <= soc <= 100:
            return None
        ch = re.search(r'bat_on_charge:(\d+)', line)
        t = re.search(r'temperature:(-?\d+)', line)
        return dict(soc=soc, charging=bool(ch and ch.group(1) != '0'),
                    temp_c=int(t.group(1)) / 10.0 if t else None, at=_seconds(line))
    return None


class Health:
    """A probe for health.HealthMonitor over the control link, with deploy_goggles3's limits.

    With thermal zones (none on Goggles 3 so far): the HEALTH_CMD lines and deploy_goggles3.parse_health. Without:
    the battery alone (pause at BATTERY_STOP_PCT, warning at BATTERY_WARN_PCT) and one line saying that there is no
    heat pause; the pack's temperature is shown, never used as the goggles' temperature. Nothing readable: state
    'unknown' (never pauses), as read_health fails closed."""

    def __init__(self, client=None, log=None, clock=time.monotonic):
        self.client = client
        self.log = log
        self.clock = clock
        self.zones = None              # [(zone dir, type, [trip strings])]
        self._noted = False
        self._last = None              # (the last report found, clock time it was found)
        self._lock = threading.Lock()
        self._worker = self._box = None   # the probe in flight (one at most) and where it puts its answer

    def _client(self):
        return self.client or goggles_link.control()

    def _text(self, path):
        f = self._client().read_file(path, 256)
        return None if f is None else f['data'].decode('ascii', 'replace').strip()

    def _find_zones(self):
        zones = []
        for i in range(MAX_ZONES):
            z = THERMAL % i
            if self._text(z + '/temp') is None:
                break
            trips = []
            for j in range(MAX_TRIPS):
                t = self._text('%s/trip_point_%d_temp' % (z, j))
                if t is None:
                    break
                trips.append(t)
            zones.append((z, self._text(z + '/type') or '', trips))
        return zones

    def _scan(self, path, newest=None):
        """(newest report in `path`, its newest line's time). The report is None when there is none in the last
        BATTERY_SCAN_CHUNKS pieces, or when it is more than BATTERY_STALE_S older than `newest` (default: the
        file's own newest line)."""
        c = self._client()
        f = c.read_file(path, offset=-FILE_CHUNK)
        if f is None or not f['data']:
            return None, None
        text = f['data'].decode('utf-8', 'replace')
        own = next((t for t in (_seconds(ln) for ln in reversed(text.splitlines())) if t is not None), None)
        newest = own if newest is None else newest
        off = f['offset']
        for _ in range(BATTERY_SCAN_CHUNKS):
            b = battery_report(text)
            if b is not None:
                if newest is not None and b['at'] is not None and (newest - b['at']) % 86400 > BATTERY_STALE_S:
                    return None, own
                return b, own
            if off <= 0:
                return None, own
            start = max(0, off - FILE_CHUNK)
            g = c.read_file(path, length=off - start, offset=start)
            if g is None:
                return None, own
            head = text.split('\n', 1)[0]               # a line cut by the chunk boundary is joined again
            text = g['data'].decode('utf-8', 'replace') + head
            off = start
        return None, own

    def battery(self):
        """The newest battery report, or None. Looks in the log, then in the one rotated away (dji_sys starts a new
        system.log at 32 MiB, about every 15 min while streaming), then keeps the last good report for
        BATTERY_KEEP_S: one missed read never turns the state to 'unknown' (seen once in a 22 min live run)."""
        b, newest = self._scan(BATTERY_LOG)
        if b is None:
            b, _ = self._scan(BATTERY_LOG_ROTATED, newest)
        now = self.clock()
        if b is not None:
            self._last = (b, now)
            return b
        if self._last is not None and now - self._last[1] <= BATTERY_KEEP_S:
            return dict(self._last[0], kept=True)
        return None

    def probe(self):
        import deploy_goggles3 as deploy
        if self.zones is None:
            self.zones = self._find_zones()
        bat = self.battery()
        pack = ''
        if bat is not None:
            pack = 'battery %d %%%s%s' % (bat['soc'], ', charging' if bat['charging'] else '',
                                         ', pack %.1f C' % bat['temp_c'] if bat['temp_c'] is not None else '')
            if bat.get('kept'):
                pack += ' (read %.0f s ago)' % (self.clock() - self._last[1])
        if self.zones:
            out = []
            for z, kind, trips in self.zones:
                out.append('TZ %s %s %s' % (z, self._text(z + '/temp') or '', kind))
                out.extend('TRIP %s' % t for t in trips)
            if bat is not None:
                out.append('PS tinkerglass Battery %d' % bat['soc'])
            res = deploy.parse_health('\n'.join(out))
            if pack:
                res['why'] = (res.get('why') or '') + ('; ' if res.get('why') else '') + pack
            return res
        res = {'temp_c': None, 'battery_pct': None, 'free_vendor_kb': None, 'state': 'unknown',
               'pack_temp_c': None}
        if bat is None:
            res['why'] = ('no temperature on these goggles (no /sys/class/thermal) and no battery report in '
                          '%s' % BATTERY_LOG)
            return res
        res.update(battery_pct=bat['soc'], pack_temp_c=bat['temp_c'])
        state = 'ok'
        if bat['soc'] <= deploy.BATTERY_STOP_PCT:
            state = 'stop'
        elif bat['soc'] <= deploy.BATTERY_WARN_PCT:
            state = 'warn'
        res['state'] = state
        res['why'] = pack + '; no goggles temperature (no heat pause)'
        if not self._noted and self.log is not None:
            self._noted = True
            self.log(NO_TEMP_NOTE.format(battery=pack))
        return res

    def _work(self, box):
        try:
            box['res'] = self.probe()
        except Exception as e:  # noqa: BLE001 - contract 2: any probe failure -> 'unknown'
            box['err'] = '%s: %s' % (type(e).__name__, e)

    def __call__(self):
        """At most one probe in flight. A hung ReadFile holds the control link's lock; while that read still runs,
        a call waits on it again instead of starting another thread, so threads never pile up."""
        with self._lock:
            th, box = self._worker, self._box
            earlier = th is not None and th.is_alive()
            if not earlier:
                box = {}
                th = threading.Thread(target=self._work, args=(box,), name='tg-health', daemon=True)
                self._worker, self._box = th, box
                th.start()
        th.join(HEALTH_TIMEOUT_S if self.zones is not None else HEALTH_TIMEOUT_S * 3)   # the first walk is longer
        fail = {'temp_c': None, 'battery_pct': None, 'free_vendor_kb': None, 'state': 'unknown'}
        if th.is_alive():
            return dict(fail, why='health read over the tinkerglass link timed out'
                        + (' (the earlier read is still running)' if earlier else ''))
        if 'err' in box:
            return dict(fail, why='health read over the tinkerglass link failed: ' + box['err'][:120])
        return box['res']

