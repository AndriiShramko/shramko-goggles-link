"""Shramko Goggles Link - native macOS app (window UI, no Terminal).

A small Cocoa window that shows whether the goggles are connected and streaming, the live bitrate and
frame rate, and gives Start/Stop and Disconnect buttons. The streaming pipeline (find goggles ->
service mode -> install receiver -> stream the screen) runs on a background thread and reports its
state back to the window.

Run by the app bundle's launcher through the project's private Python environment. For a plain
console version use shramko_goggles_link_mac.py instead.

AGPL-3.0-or-later.
"""
import os
import sys
import threading
import time
from types import SimpleNamespace
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _sub in ('orchestrator', 'eyepiece-pc'):
    _d = HERE / _sub
    if _d.is_dir():                        # dev tree; in a frozen build these are bundled modules
        sys.path.insert(0, str(_d))

import ep_protocol as ep                 # noqa: E402
import deploy_goggles3 as deploy          # noqa: E402
import eyepiece_pc                        # noqa: E402
import macusb                             # noqa: E402
import goggles_usb                        # noqa: E402

__version__ = '1.3.0-macos'

SUPPORT = Path.home() / 'Library' / 'Application Support' / 'ShramkoGogglesLink'
SETTINGS_FILE = SUPPORT / 'settings.json'
LOG_DIR = Path.home() / 'Library' / 'Logs' / 'ShramkoGogglesLink'

# What the three pop-up menus offer: (label, value)
MODES = [('Automatic', 'auto'), ('Hardware', 'hardware'), ('Software (x264)', 'software')]
RATES = [('Auto', 0), ('60 fps', 60), ('90 fps', 90), ('100 fps', 100), ('120 fps', 120)]
BITRATES = [('15 Mbit/s', 15), ('25 Mbit/s', 25), ('40 Mbit/s', 40), ('60 Mbit/s', 60)]
HARDWARE = ['vt_native', 'h264_videotoolbox']
SHORT_NAMES = {'vt_native': 'Native capture', 'h264_videotoolbox': 'VideoToolbox', 'libx264': 'x264'}
DEFAULTS = dict(mode='auto', fps=0, mbit=40, blind=[])


def load_settings():
    out = dict(DEFAULTS, blind=[])
    try:
        import json
        data = json.loads(SETTINGS_FILE.read_text(encoding='utf-8'))
        for k in DEFAULTS:
            if k in data and isinstance(data[k], type(DEFAULTS[k])):
                out[k] = data[k]
    except Exception:  # noqa: BLE001 - first run, or an unreadable file: defaults
        pass
    if out['mode'] not in [v for _l, v in MODES]:
        out['mode'] = 'auto'
    if out['fps'] not in [v for _l, v in RATES]:
        out['fps'] = 0
    if out['mbit'] not in [v for _l, v in BITRATES]:
        out['mbit'] = 40
    return out


def save_settings(settings):
    try:
        import json
        SUPPORT.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps(settings), encoding='utf-8')
    except OSError:
        pass


# =================================================================================================
# Backend: drives the whole pipeline on a thread, exposes a thread-safe status dict, no UI imports.
# =================================================================================================

class Backend:
    def __init__(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._logfh = None
        self.lock = threading.Lock()
        self._status = dict(phase='idle', goggles='absent', streaming=False, message='Ready.',
                            mbit=0.0, fps=0.0, shown=0, dropped=0, encoder='', version=__version__,
                            mac_ms=None, goggles_ms=None)
        self.settings = load_settings()
        self._restart = False
        self.want = threading.Event()         # the user wants to be streaming
        self.stopev = threading.Event()       # stop the current stream (eyepiece_pc watches this)
        self.quitev = threading.Event()
        self.deployed = False
        self._disconnecting = False
        self.adb = None
        try:
            self.adb = deploy.Adb(deploy.find_adb())
        except SystemExit as e:
            self._set(phase='error', message='adb not found (%s)' % e)

    # ---- status ----------------------------------------------------------
    def status(self):
        with self.lock:
            return dict(self._status)

    def _set(self, **kw):
        with self.lock:
            # compare the start only, so a counting message ('... (12 s)') is logged once
            changed = 'message' in kw and kw['message'][:28] != (self._status.get('message') or '')[:28]
            self._status.update(kw)
        if changed:
            self._file('[%s] %s' % (kw.get('phase') or self._status.get('phase'), kw['message']))

    def _log(self, line):
        self._file(str(line))
        self._set(message=str(line).strip()[:220])

    def _file(self, text):
        """Append a line to this run's log in ~/Library/Logs/ShramkoGogglesLink."""
        try:
            if self._logfh is None:
                LOG_DIR.mkdir(parents=True, exist_ok=True)
                for old in sorted(LOG_DIR.glob('app-*.log'))[:-19]:
                    old.unlink(missing_ok=True)
                self._logfh = open(LOG_DIR / time.strftime('app-%Y%m%d-%H%M%S.log'), 'w',
                                   encoding='utf-8', errors='replace')
                self._logfh.write('Shramko Goggles Link %s\n' % __version__)
            self._logfh.write('%s  %s\n' % (time.strftime('%H:%M:%S'), text.rstrip()))
            self._logfh.flush()
        except OSError:
            pass

    def _on_metrics(self, m):
        self._set(mbit=m['mbit'], fps=m.get('shown_fps', m['fps']), shown=m['shown'], dropped=m['dropped'],
                  mac_ms=m.get('mac_ms'), goggles_ms=m.get('goggles_ms'),
                  encoder=SHORT_NAMES.get(m['encoder'], m['encoder']))

    def _on_blind(self, encoder):
        """The goggles displayed nothing with this encoder: skip it in Automatic mode from now on."""
        if encoder not in self.settings['blind']:
            self.settings['blind'].append(encoder)
            save_settings(self.settings)

    def _allowed(self):
        mode = self.settings['mode']
        if mode == 'hardware':
            return list(HARDWARE)
        if mode == 'software':
            return ['libx264']
        allowed = [e for e in eyepiece_pc.ENCODERS if e not in self.settings['blind']]
        return allowed or None

    def apply_settings(self, **changes):
        """Called by the pop-up menus. Saves, and restarts the picture if it is running."""
        if all(self.settings.get(k) == v for k, v in changes.items()):
            return
        self.settings.update(changes)
        if changes.get('mode') == 'hardware':
            self.settings['blind'] = []           # an explicit choice: try the hardware paths again
        save_settings(self.settings)
        if self.want.is_set():
            self._restart = True
            self.stopev.set()
            self._set(message='Applying the new settings...')

    def _on_picture(self, capture, encoder, fps, stats):
        self._set(phase='streaming', streaming=True, goggles='service',
                  message='Streaming to the goggles.')

    # ---- lifecycle -------------------------------------------------------
    def launch(self):
        self._thread.start()

    # ---- user actions (called from the UI thread) ------------------------
    def start(self):
        self.stopev.clear()
        self.want.set()
        self._set(message='Starting...')

    def stop(self):
        self.stopev.set()
        self.want.clear()
        self._set(message='Stopping...')

    def disconnect(self):
        self._disconnecting = True
        self.stopev.set()
        self.want.clear()
        self.deployed = False
        self._set(streaming=False, message='Disconnecting...')

    def shutdown(self):
        self.quitev.set()
        self.stopev.set()
        self.want.clear()

    # ---- pipeline --------------------------------------------------------
    def _args(self):
        return SimpleNamespace(
            host='127.0.0.1', port=ep.EP_PORT, source='desktop', display=0,
            fps=self.settings['fps'], mbit=self.settings['mbit'],
            keyframe_seconds=1, frames=0, headtrack=True, opentrack_port=4242,
            encoder=None, capture=None, encoders=self._allowed(), blind_seconds=10.0, ffmpeg=None, quiet=True,
            stop_event=self.stopev, on_metrics=self._on_metrics, on_picture=self._on_picture,
            on_blind=self._on_blind,
            on_stats=lambda line: None, on_goggles_log=lambda line: self._file('[goggles] %s' % line))

    def _probe_goggles(self):
        """Light presence check for the idle screen."""
        try:
            if self.adb and self.adb.find_goggles():
                return 'service'
            st = macusb.find_goggles()
            return st['mode'] if st['present'] else 'absent'
        except Exception:  # noqa: BLE001
            return 'absent'

    def _ensure_service_mode(self):
        """Wait for the goggles and switch them into service (ADB) mode. Honors stop/quit."""
        adb_since = None
        restarts = 0
        while self.want.is_set() and not self.quitev.is_set() and not self.stopev.is_set():
            if self.adb.find_goggles():
                return True
            st = macusb.find_goggles()
            if not st['present']:
                adb_since = None
                self._set(phase='searching', goggles='absent',
                          message='Waiting for the goggles — connect them and switch them on.')
                time.sleep(1.0)
                continue
            if st['mode'] == 'adb':
                # Service mode is on; adb has to attach to the goggles now. Usually seconds. If it
                # does not happen, restart adb's background server (a stale one is the usual cause).
                now = time.monotonic()
                if adb_since is None:
                    adb_since, restarts = now, 0
                    self._file('adb: %s' % self.adb.adb)
                waited = now - adb_since
                if waited >= 15 + 25 * restarts:
                    restarts += 1
                    self._file('adb sees: %r - restarting the adb server (%d)' % (self.adb.devices(), restarts))
                    self.adb.kill_server()
                if waited < 40:
                    msg = 'Service mode on — waiting for adb (%d s)...' % waited
                else:
                    # Seen on real goggles: left in service mode from an earlier session, their adb
                    # service stops answering until they are restarted.
                    msg = 'The goggles are not answering. Switch them off and on, and it continues by itself.'
                self._set(phase='preparing', goggles='service', message=msg)
                time.sleep(1.0)
                continue
            adb_since = None
            self._set(phase='preparing', goggles='found', message='Goggles found — enabling service mode...')
            try:
                g = goggles_usb.Goggles.open()
            except goggles_usb.NotConnected:
                time.sleep(1.0)
                continue
            if g.adb_mode:
                time.sleep(1.0)
                continue
            try:
                info = g.detect()
            except goggles_usb.UsbBusy:
                self._set(message='Goggles are busy — close DJI Assistant or other USB apps.')
                time.sleep(2.0)
                continue
            if not info.get('handshake_ok'):
                self._set(goggles='found', message='Goggles connected — waiting for them to respond...')
                time.sleep(2.0)
                continue
            model = info.get('model') or 'DJI goggles'
            self._set(message='%s (fw %s) — turning on service mode...' % (model, info.get('firmware')))
            try:
                g.enable(log=self._log)
            except goggles_usb.UsbBusy:
                time.sleep(1.0)
                continue
            time.sleep(2.0)
        return False

    def _run(self):
        while not self.quitev.is_set():
            if not self.want.is_set():
                g = self._probe_goggles()
                cur = self.status()
                phase = 'stopped' if cur['phase'] == 'stopped' else 'idle'
                self._set(phase=phase, streaming=False, goggles=g)
                time.sleep(0.7)
                continue
            try:
                if not self._ensure_service_mode():
                    time.sleep(0.2)
                    continue
                if not self.want.is_set() or self.quitev.is_set():
                    continue
                if not self.deployed:
                    self._set(phase='preparing', goggles='service', message='Installing the receiver in the goggles...')
                    deploy.deploy(self.adb, log=self._log)
                    self.deployed = True
                self._set(phase='streaming', goggles='service', message='Starting the picture...')
                self.stopev.clear()
                eyepiece_pc.run(self._args(), log=self._log)
                if self._restart and self.want.is_set():
                    self._restart = False             # settings changed: start again with the new ones
                    self.stopev.clear()
                    self._set(streaming=False, mbit=0.0, fps=0.0)
                    continue
                self._restart = False
                if self.stopev.is_set() or not self.want.is_set():
                    self.want.clear()
                    if self._disconnecting:
                        self._disconnecting = False
                        self._set(phase='idle', streaming=False, message='Disconnected.', mbit=0.0, fps=0.0)
                    else:
                        self._set(phase='stopped', streaming=False, message='Streaming stopped.',
                                  mbit=0.0, fps=0.0)
            except eyepiece_pc.GogglesLost:
                self.deployed = False
                self._set(phase='searching', streaming=False, goggles='absent', mbit=0.0, fps=0.0,
                          message='Goggles disconnected — waiting for them to come back...')
                time.sleep(2.0)
            except eyepiece_pc.StreamError:
                self.want.clear()
                hint = ('The goggles showed no picture with the hardware encoder. Choose Encoder: Software.'
                        if self.settings['mode'] == 'hardware' else
                        'Could not capture the screen. Allow Screen Recording for this app in '
                        'System Settings > Privacy & Security, then try again.')
                self._set(phase='error', streaming=False, mbit=0.0, fps=0.0, message=hint)
            except Exception as e:  # noqa: BLE001
                self.want.clear()
                self._set(phase='error', streaming=False, mbit=0.0, fps=0.0, message=str(e)[:220])


# =================================================================================================
# UI: a small native Cocoa window. Imported lazily so the module stays importable off-macOS.
# =================================================================================================

def run_gui(backend):
    import objc
    from Foundation import NSObject, NSTimer
    from AppKit import NSApplication, NSWindow, NSTextField, NSButton, NSPopUpButton, NSColor, NSFont

    # style masks / enums (hardcoded to avoid import-name churn across PyObjC versions)
    TITLED, CLOSABLE, MINIATURIZABLE = 1 << 0, 1 << 1, 1 << 2
    BACKING_BUFFERED = 2
    POLICY_REGULAR = 0
    BEZEL_ROUNDED = 1

    W, H = 420, 410
    CONTROL_SMALL = 1

    def label(text, x, y, w, h, size=13, bold=False, mono=False, color=None):
        f = NSTextField.alloc().initWithFrame_(((x, y), (w, h)))
        f.setStringValue_(text)
        f.setBezeled_(False)
        f.setDrawsBackground_(False)
        f.setEditable_(False)
        f.setSelectable_(False)
        if mono:
            f.setFont_(NSFont.monospacedDigitSystemFontOfSize_weight_(size, 0.0))
        elif bold:
            f.setFont_(NSFont.boldSystemFontOfSize_(size))
        else:
            f.setFont_(NSFont.systemFontOfSize_(size))
        if color is not None:
            f.setTextColor_(color)
        return f

    def make_popup(target, view, title, items, selected, x, w):
        view.addSubview_(label(title, x + 2, H - 250, w, 16, size=10, color=NSColor.secondaryLabelColor()))
        pop = NSPopUpButton.alloc().initWithFrame_pullsDown_(((x, H - 280), (w, 26)), False)
        pop.addItemsWithTitles_(items)
        pop.selectItemAtIndex_(selected)
        pop.setControlSize_(CONTROL_SMALL)
        pop.setFont_(NSFont.systemFontOfSize_(11))
        pop.setTarget_(target)
        pop.setAction_('settingsChanged:')
        view.addSubview_(pop)
        return pop

    class Controller(NSObject):
        def initWithBackend_(self, be):
            self = objc.super(Controller, self).init()
            if self is None:
                return None
            self.be = be
            return self

        def build(self):
            style = TITLED | CLOSABLE | MINIATURIZABLE
            win = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
                ((0, 0), (W, H)), style, BACKING_BUFFERED, False)
            win.setTitle_('Shramko Goggles Link')
            win.center()
            win.setDelegate_(self)
            self.win = win
            v = win.contentView()

            v.addSubview_(label('Shramko Goggles Link', 24, H - 52, W - 48, 26, size=18, bold=True))
            v.addSubview_(label('Mirror your screen to DJI Goggles 3', 24, H - 74, W - 48, 18,
                                size=11, color=NSColor.secondaryLabelColor()))

            self.gogDot = label('●', 24, H - 116, 18, 20, size=15, color=NSColor.systemGrayColor())
            self.gogTxt = label('Goggles: not connected', 44, H - 116, W - 70, 20, size=13)
            v.addSubview_(self.gogDot)
            v.addSubview_(self.gogTxt)

            self.strDot = label('●', 24, H - 142, 18, 20, size=15, color=NSColor.systemGrayColor())
            self.strTxt = label('Streaming: off', 44, H - 142, W - 70, 20, size=13)
            v.addSubview_(self.strDot)
            v.addSubview_(self.strTxt)

            self.metrics = label('', 24, H - 182, W - 48, 20, size=15, mono=True)
            v.addSubview_(self.metrics)
            self.encTxt = label('', 24, H - 204, W - 48, 18, size=11, color=NSColor.secondaryLabelColor())
            v.addSubview_(self.encTxt)

            # three small pop-up menus: encoder, frame rate, bitrate
            st = self.be.settings
            col = (W - 48 - 16) // 3
            self.modePop = make_popup(self, v, 'Encoder', [t for t, _v in MODES],
                                       [x for _t, x in MODES].index(st['mode']), 24, col)
            self.ratePop = make_popup(self, v, 'Frame rate', [t for t, _v in RATES],
                                       [x for _t, x in RATES].index(st['fps']), 24 + col + 8, col)
            self.bitPop = make_popup(self, v, 'Bitrate', [t for t, _v in BITRATES],
                                      [x for _t, x in BITRATES].index(st['mbit']), 24 + 2 * (col + 8), col)

            self.msg = label('Ready.', 24, 74, W - 48, 40, size=11, color=NSColor.secondaryLabelColor())
            self.msg.setLineBreakMode_(0)      # wrap
            if hasattr(self.msg.cell(), 'setWraps_'):
                self.msg.cell().setWraps_(True)
            v.addSubview_(self.msg)

            self.startBtn = NSButton.alloc().initWithFrame_(((24, 24), (168, 32)))
            self.startBtn.setTitle_('Start streaming')
            self.startBtn.setBezelStyle_(BEZEL_ROUNDED)
            self.startBtn.setTarget_(self)
            self.startBtn.setAction_('startStop:')
            self.startBtn.setKeyEquivalent_('\r')
            v.addSubview_(self.startBtn)

            self.discBtn = NSButton.alloc().initWithFrame_(((W - 24 - 168, 24), (168, 32)))
            self.discBtn.setTitle_('Disconnect')
            self.discBtn.setBezelStyle_(BEZEL_ROUNDED)
            self.discBtn.setTarget_(self)
            self.discBtn.setAction_('disconnect:')
            v.addSubview_(self.discBtn)

            win.makeKeyAndOrderFront_(None)
            self.timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                0.5, self, 'tick:', None, True)
            return self

        # ---- actions ----
        def settingsChanged_(self, sender):
            self.be.apply_settings(mode=MODES[self.modePop.indexOfSelectedItem()][1],
                                   fps=RATES[self.ratePop.indexOfSelectedItem()][1],
                                   mbit=BITRATES[self.bitPop.indexOfSelectedItem()][1])

        def startStop_(self, sender):
            st = self.be.status()
            if st['streaming'] or self.be.want.is_set():
                self.be.stop()
            else:
                self.be.start()

        def disconnect_(self, sender):
            self.be.disconnect()

        def windowWillClose_(self, note):
            self.be.shutdown()
            NSApplication.sharedApplication().terminate_(self)

        # ---- refresh ----
        def tick_(self, timer):
            s = self.be.status()
            connected = s['goggles'] in ('found', 'service')
            self.gogDot.setTextColor_(NSColor.systemGreenColor() if connected else NSColor.systemGrayColor())
            self.gogTxt.setStringValue_('Goggles: connected' if connected else 'Goggles: not connected')

            streaming = s['streaming']
            self.strDot.setTextColor_(NSColor.systemGreenColor() if streaming else NSColor.systemGrayColor())
            self.strTxt.setStringValue_('Streaming: on' if streaming else 'Streaming: off')

            if streaming:
                self.metrics.setStringValue_('%4.1f Mbit/s   •   %3.0f fps' % (s['mbit'], s['fps']))
                parts = [s['encoder'] or '']
                if s.get('mac_ms') is not None:
                    parts.append('Mac %.0f ms' % s['mac_ms'])
                if s.get('goggles_ms') is not None:
                    parts.append('goggles %.0f ms' % s['goggles_ms'])
                parts.append('%d dropped' % s['dropped'])
                self.encTxt.setStringValue_('  •  '.join(parts))
            else:
                self.metrics.setStringValue_('—')
                self.encTxt.setStringValue_('')

            err = s['phase'] == 'error'
            self.msg.setTextColor_(NSColor.systemRedColor() if err else NSColor.secondaryLabelColor())
            self.msg.setStringValue_(s['message'])

            want = self.be.want.is_set() or streaming
            self.startBtn.setTitle_('Stop streaming' if want else 'Start streaming')

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(POLICY_REGULAR)
    ctrl = Controller.alloc().initWithBackend_(backend)
    ctrl.build()
    app.activateIgnoringOtherApps_(True)
    app.run()


def main():
    backend = Backend()
    backend.launch()
    try:
        run_gui(backend)
    finally:
        backend.shutdown()


if __name__ == '__main__':
    main()
