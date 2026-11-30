#!/usr/bin/env python3
"""Menu-bar app for Shramko Goggles Link (DJI Goggles 3) on macOS.

A small icon sits in the Mac's top bar. Click it to start/stop streaming the screen into the
goggles, pick the screen (your desktop or a test pattern) and the zoom. No Terminal needed.

It just drives mac/goggles_link_mac.py as a subprocess, so all the real work lives there.
Run it from the Goggles.app bundle (double-click), or directly: .venv/bin/python mac/menubar_app.py
"""
import collections
import os
import signal
import subprocess
import threading
from pathlib import Path

import rumps

ROOT = Path(__file__).resolve().parent.parent
PYTHON = str(ROOT / '.venv' / 'bin' / 'python')
LAUNCHER = str(ROOT / 'mac' / 'goggles_link_mac.py')

ZOOMS = [('Whole screen', 1.0), ('Zoom 1.5x', 1.5), ('Zoom 2x', 2.0)]


class GogglesApp(rumps.App):
    def __init__(self):
        super().__init__('Goggles', title='🥽')
        self.proc = None
        self.source = 'desktop'          # 'desktop' or 'test'
        self.zoom = 1.0
        self._state = 'idle'             # idle | starting | live | error
        self._detail = ''
        self._lines = collections.deque(maxlen=200)

        self.status = rumps.MenuItem('Not streaming')
        self.status.set_callback(None)   # non-clickable label
        self.start_item = rumps.MenuItem('Start', callback=self.start)
        self.stop_item = rumps.MenuItem('Stop', callback=self.stop)

        screen_menu = rumps.MenuItem('Screen')
        self.m_desktop = rumps.MenuItem('My screen', callback=self.pick_desktop)
        self.m_test = rumps.MenuItem('Test pattern', callback=self.pick_test)
        screen_menu.add(self.m_desktop)
        screen_menu.add(self.m_test)

        zoom_menu = rumps.MenuItem('Zoom')
        self.zoom_items = {}
        for label, val in ZOOMS:
            it = rumps.MenuItem(label, callback=lambda s, v=val: self.pick_zoom(v))
            self.zoom_items[val] = it
            zoom_menu.add(it)

        self.menu = [self.status, self.start_item, self.stop_item, None,
                     screen_menu, zoom_menu, None]
        self._sync_checks()
        self._refresh()
        rumps.Timer(self._refresh, 1).start()
        try:
            rumps.notification('Goggles', 'Menu-bar app running',
                               'Look for the 🥽 icon in your menu bar (check behind the notch).')
        except Exception:  # noqa: BLE001 - notifications need the app bundle; not fatal
            pass

    # ---- settings toggles ------------------------------------------------
    def pick_desktop(self, _):
        self.source = 'desktop'; self._sync_checks(); self._restart_if_live()

    def pick_test(self, _):
        self.source = 'test'; self._sync_checks(); self._restart_if_live()

    def pick_zoom(self, val):
        self.zoom = val; self._sync_checks(); self._restart_if_live()

    def _sync_checks(self):
        self.m_desktop.state = self.source == 'desktop'
        self.m_test.state = self.source == 'test'
        for val, it in self.zoom_items.items():
            it.state = abs(val - self.zoom) < 0.01

    # ---- start / stop ----------------------------------------------------
    def start(self, _=None):
        if self.proc and self.proc.poll() is None:
            return
        self._state, self._detail = 'starting', ''
        self._lines.clear()
        cmd = [PYTHON, LAUNCHER, '--source', self.source]
        if self.zoom > 1.0:
            cmd += ['--zoom', str(self.zoom)]
        try:
            self.proc = subprocess.Popen(
                cmd, cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1, start_new_session=True)
        except OSError as e:
            self._state, self._detail = 'error', str(e)
            return
        threading.Thread(target=self._reader, args=(self.proc,), daemon=True).start()
        self._refresh()

    def stop(self, _=None):
        p = self.proc
        if p and p.poll() is None:
            try:
                os.killpg(os.getpgid(p.pid), signal.SIGTERM)
            except ProcessLookupError:
                pass
        self.proc = None
        self._state, self._detail = 'idle', ''
        self._refresh()

    def _restart_if_live(self):
        if self.proc and self.proc.poll() is None:
            self.stop()
            rumps.Timer(lambda t: (t.stop(), self.start()), 1).start()

    # ---- read the launcher's output, work out what state we're in --------
    def _reader(self, proc):
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            self._lines.append(line)
            low = line.lower()
            if 'picture in goggles' in low:
                self._state = 'live'
            elif self._state != 'live' and ('not found on usb' in low or 'did not' in low
                                            or 'error' in low or 'traceback' in low):
                self._state, self._detail = 'error', line
            elif self._state == 'starting' and 'streaming to the goggles' in low:
                self._detail = 'warming up...'
        code = proc.wait()
        if self.proc is proc:          # ended on its own, not via Stop
            if self._state != 'error':
                self._state = 'idle'
            self.proc = None

    # ---- menu-bar label + menu text --------------------------------------
    def _refresh(self, _=None):
        src = 'test pattern' if self.source == 'test' else 'your screen'
        if self._state == 'live':
            self.title = '🟢'
            self.status.title = 'Streaming %s' % src
        elif self._state == 'starting':
            self.title = '🟡'
            self.status.title = 'Starting... %s' % (self._detail or '')
        elif self._state == 'error':
            self.title = '🔴'
            self.status.title = 'Problem: %s' % (self._detail or 'see details')[:60]
        else:
            self.title = '🥽'
            self.status.title = 'Not streaming'
        running = self.proc is not None and self.proc.poll() is None
        self.start_item.set_callback(None if running else self.start)
        self.stop_item.set_callback(self.stop if running else None)


if __name__ == '__main__':
    GogglesApp().run()
