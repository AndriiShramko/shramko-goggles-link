#!/usr/bin/env python3
"""Menu-bar app for Shramko Goggles Link (DJI Goggles 3) on macOS — native PyObjC.

A "Goggles" item sits in the Mac's top menu bar. Click it to start/stop streaming the screen
into the goggles, pick the screen (desktop or test pattern) and the zoom. No Terminal needed.

Written with AppKit directly (not rumps): rumps 0.4.0 uses a deprecated NSStatusItem API that
draws an invisible item on recent macOS. The real streaming work lives in mac/goggles_link_mac.py,
which this app runs as a subprocess.

Run from Goggles.app (double-click), or: .venv-gui/bin/python mac/menubar_app.py
Needs a framework Python (.venv-gui) so the menu bar can draw — see mac/setup.sh.
"""
import collections
import os
import signal
import subprocess
import threading
from pathlib import Path

import objc
from AppKit import (NSApplication, NSApplicationActivationPolicyAccessory, NSImage, NSMenu,
                    NSMenuItem, NSStatusBar, NSTimer, NSVariableStatusItemLength)
from Foundation import NSObject
from PyObjCTools import AppHelper

ROOT = Path(__file__).resolve().parent.parent
PYTHON = str(ROOT / '.venv' / 'bin' / 'python')        # uv venv runs the actual streamer
LAUNCHER = str(ROOT / 'mac' / 'goggles_link_mac.py')
ICON = str(ROOT / 'mac' / 'menubar_icon.png')
NS_IMAGE_LEFT = 2                                       # NSCellImagePosition.NSImageLeft

ZOOMS = [('Whole screen', 1.0, 'zoomWhole:'),
         ('Zoom 1.5x', 1.5, 'zoomOneHalf:'),
         ('Zoom 2x', 2.0, 'zoomTwo:')]


def _log(*a):
    print('[menubar]', *a, flush=True)


class GogglesDelegate(NSObject):
    def applicationDidFinishLaunching_(self, _note):
        self.proc = None
        self.source = 'desktop'
        self.zoom = 1.0
        self._state = 'idle'       # idle | starting | live | error
        self._detail = ''
        self._lines = collections.deque(maxlen=200)

        bar = NSStatusBar.systemStatusBar()
        self.item = bar.statusItemWithLength_(NSVariableStatusItemLength)
        btn = self.item.button()
        btn.setTitle_('Goggles')
        if os.path.exists(ICON):
            img = NSImage.alloc().initByReferencingFile_(ICON)
            if img and img.isValid():
                img.setSize_((18, 18))
                btn.setImage_(img)
                btn.setImagePosition_(NS_IMAGE_LEFT)
        self._build_menu()
        self.timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            1.0, self, 'tick:', None, True)
        _log('menu bar item created')

    # ---- menu -----------------------------------------------------------
    @objc.python_method
    def _build_menu(self):
        menu = NSMenu.alloc().init()

        def add(parent, title, sel):
            mi = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, sel, '')
            if sel:
                mi.setTarget_(self)
            parent.addItem_(mi)
            return mi

        self.statusLine = add(menu, 'Not streaming', None)
        self.startItem = add(menu, 'Start', 'startStream:')
        self.stopItem = add(menu, 'Stop', 'stopStream:')
        menu.addItem_(NSMenuItem.separatorItem())

        screen = add(menu, 'Screen', None)
        sm = NSMenu.alloc().init()
        self.deskItem = add(sm, 'My screen', 'pickDesktop:')
        self.testItem = add(sm, 'Test pattern', 'pickTest:')
        screen.setSubmenu_(sm)

        zoom = add(menu, 'Zoom', None)
        zm = NSMenu.alloc().init()
        self.zoomItems = {}
        for label, val, sel in ZOOMS:
            self.zoomItems[val] = add(zm, label, sel)
        zoom.setSubmenu_(zm)

        menu.addItem_(NSMenuItem.separatorItem())
        add(menu, 'Quit', 'quitApp:')
        self.item.setMenu_(menu)
        self._sync_checks()

    @objc.python_method
    def _sync_checks(self):
        self.deskItem.setState_(1 if self.source == 'desktop' else 0)
        self.testItem.setState_(1 if self.source == 'test' else 0)
        for val, mi in self.zoomItems.items():
            mi.setState_(1 if abs(val - self.zoom) < 0.01 else 0)

    # ---- menu actions (method name foo_ -> selector 'foo:') -------------
    def startStream_(self, _s):
        self._start()

    def stopStream_(self, _s):
        self._stop()

    def pickDesktop_(self, _s):
        self.source = 'desktop'; self._sync_checks(); self._restart_if_live()

    def pickTest_(self, _s):
        self.source = 'test'; self._sync_checks(); self._restart_if_live()

    def zoomWhole_(self, _s):
        self.zoom = 1.0; self._sync_checks(); self._restart_if_live()

    def zoomOneHalf_(self, _s):
        self.zoom = 1.5; self._sync_checks(); self._restart_if_live()

    def zoomTwo_(self, _s):
        self.zoom = 2.0; self._sync_checks(); self._restart_if_live()

    def quitApp_(self, _s):
        self._stop()
        NSApplication.sharedApplication().terminate_(self)

    def tick_(self, _timer):
        self._refresh()

    # ---- streaming ------------------------------------------------------
    @objc.python_method
    def _start(self):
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

    @objc.python_method
    def _stop(self):
        p = self.proc
        if p and p.poll() is None:
            try:
                os.killpg(os.getpgid(p.pid), signal.SIGTERM)
            except ProcessLookupError:
                pass
        self.proc = None
        self._state, self._detail = 'idle', ''
        self._refresh()

    @objc.python_method
    def _restart_if_live(self):
        if self.proc and self.proc.poll() is None:
            self._stop()
            self._start()

    @objc.python_method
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
                self._state, self._detail = 'error', line[:70]
        proc.wait()
        if self.proc is proc:          # ended on its own, not via Stop
            if self._state != 'error':
                self._state = 'idle'
            self.proc = None

    # ---- refresh label + menu (runs on main thread via the timer) -------
    @objc.python_method
    def _refresh(self):
        src = 'test pattern' if self.source == 'test' else 'your screen'
        label, line = 'Goggles', 'Not streaming'
        if self._state == 'live':
            label, line = 'Goggles: live', 'Streaming %s' % src
        elif self._state == 'starting':
            label, line = 'Goggles: ...', 'Starting...'
        elif self._state == 'error':
            label, line = 'Goggles: !', 'Problem: %s' % (self._detail or 'see details')
        self.item.button().setTitle_(label)
        self.statusLine.setTitle_(line)
        running = self.proc is not None and self.proc.poll() is None
        self.startItem.setEnabled_(not running)
        self.stopItem.setEnabled_(running)


def main():
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    delegate = GogglesDelegate.alloc().init()
    app.setDelegate_(delegate)
    _log('starting run loop')
    AppHelper.runEventLoop()


if __name__ == '__main__':
    main()
