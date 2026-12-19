"""DJI's tile "Share Liveview to Mobile Device via Wi-Fi", switched by this program in service mode.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

With the tile off the goggles send no video to the relay (gui/recv/source.py AdbLiveSource), and DJI switches it
off at every goggles power-on. Measured 18.12.2026 on a Goggles 3 in service mode (adb shell is root): DJI's own
menu tool /system/bin/test_binder reads and sets the parameter behind the tile, exactly as DJI's
/system/bin/test_wifi_share_switch.sh does and as the tile itself does (media_binder_set_bool
liveview_wifi_share_enable_state). Off: 0 video units in 7 s; after the set: about 55 units a second from 0.1 s,
starting with an IDR. During full-screen Album playback DJI refuses the set ("Liveview workmode is not started yet").

Safety (public-surface-security.md item 9, goggles): only the four fixed command strings below are ever sent, all
literals, none built from any input. Menu items 9 (get) and 8 (set) only; never any other item of test_binder (item
5 formats the storage). Before any 9 or 8 the menu itself is read (MENU_COMMAND sends no item number) and must list
exactly "8 : Set parameter" and "9 : Get parameter" (each once; spaces collapsed): another firmware could
number its items differently. No write to /system,
no property set, no process signalled. Any failure (no test_binder, another menu, output that does not parse, a
refusal, a timeout) leaves the tile as it is and writes one line to the run log.
"""
import re

TEST_BINDER = '/system/bin/test_binder'
#: The menu only: test_binder prints it, then gets "x" (exit) and no item number.
MENU_COMMAND = '(sleep 1; echo x) | /system/bin/test_binder'
#: What the menu must list before item 9 or 8 is sent: item, colon, text, runs of spaces collapsed (DJI pads its
#: table with spaces and ends lines with CRLF). Read from DJI Goggles 3 firmware 01.00.1600 on 18.12.2026 (live check
#: of the review fixes): '            8 : Set parameter       ' and '            9 : Get parameter       '.
MENU_ITEMS = {'8': 'Set parameter', '9': 'Get parameter'}
_MENU_LINE = re.compile(r'^(\w)\s*:\s*(.*)$')
#: Read: menu item 9 (get param), parameter type 1 (bool); the answer line carries valBool.
READ_COMMAND = '(echo 9; echo "liveview_wifi_share_enable_state 1"; sleep 1; echo x) | /system/bin/test_binder'
#: Set on / off: menu item 8 (set param), type 1 (bool), value 1 / 0; the answer is "cmd excute succeed" (DJI's sic).
ON_COMMAND = '(echo 8; echo "liveview_wifi_share_enable_state 1 1"; sleep 2; echo x) | /system/bin/test_binder'
OFF_COMMAND = '(echo 8; echo "liveview_wifi_share_enable_state 1 0"; sleep 2; echo x) | /system/bin/test_binder'
#: Everything this module may send to the goggles.
COMMANDS = (MENU_COMMAND, READ_COMMAND, ON_COMMAND, OFF_COMMAND)
TIMEOUT_S = 10

_STATE = re.compile(r'get param succeed: valInt -?\d+ valBool ([01])\b')
_SET_OK = 'cmd excute succeed'
_REASON = re.compile(r'(fail|error|not started|not found|denied|timed out|refus)', re.IGNORECASE)


def run_log(text):
    """One line to the program's run log: a PC -> goggles session's open log, else this tab's own (gui/recv/runlog.py,
    G8 59c28050 F2a). Nothing when the launcher module is not there, as in a bare test."""
    try:
        from gui.recv import runlog
        runlog.line(text)
    except Exception:  # noqa: BLE001 - a log line never ends the receive session
        pass


def _text(out):
    if isinstance(out, bytes):
        return out.decode('utf-8', errors='replace')
    return out if isinstance(out, str) else ''


def _reason(text):
    """A short printable reason from test_binder's or adb's answer (the line naming the failure), for the log."""
    for line in text.splitlines():
        if _REASON.search(line):
            line = ''.join(ch if ' ' <= ch <= '~' else '?' for ch in line.strip())
            return line[:120]
    return 'no answer of test_binder' if not text.strip() else 'an answer that does not parse'


class ShareSwitch:
    """switch_on() at the source's open(), switch_back() at its close(): the tile goes back off only when
    switch_on() was the one that switched it on (confirmed by a second read)."""

    def __init__(self, goggles, log=None):
        self._goggles = goggles
        self._log = log or run_log
        self.switched = False           # this program switched the tile on and has not switched it back yet

    def _send(self, cmd):
        if cmd not in COMMANDS:
            raise ValueError('not one of the fixed share commands')
        try:
            return _text(self._goggles.shell(cmd, timeout=TIMEOUT_S))
        except Exception as error:  # noqa: BLE001 - adb gone or timed out: the caller logs and leaves the tile
            return 'adb failed: %s' % type(error).__name__

    def _menu_ok(self):
        """True when test_binder's menu has item 8 exactly as MENU_ITEMS['8'] and 9 as MENU_ITEMS['9'] (one line
        each, nothing else numbered 8 or 9); else one run-log line and False, and nothing more is sent."""
        text = self._send(MENU_COMMAND)
        found = {n: [] for n in MENU_ITEMS}
        for line in text.splitlines():
            item = _MENU_LINE.match(line.strip())
            if item and item.group(1) in found:
                found[item.group(1)].append(' '.join(item.group(2).split()))
        if found == {n: [text_] for n, text_ in MENU_ITEMS.items()}:
            return True
        self._log('share tile: the test_binder menu does not list "8 : Set parameter" and "9 : Get parameter" (%s); '
                  'left as it is' % _reason(text))
        return False

    def _read(self):
        """(state, answer): 1 on, 0 off, None not known."""
        text = self._send(READ_COMMAND)
        found = _STATE.search(text)
        return (int(found.group(1)) if found else None), text

    def _set(self, cmd):
        text = self._send(cmd)
        return _SET_OK in text, text

    def switch_on(self):
        """Switch the tile on when it is off. True when it is on now (it was, or this call switched it)."""
        if not self._menu_ok():
            return False
        state, text = self._read()
        if state is None:
            self._log('share tile: state not read (%s); left as it is' % _reason(text))
            return False
        if state == 1:
            return True
        ok, text = self._set(ON_COMMAND)
        if not ok:
            self._log('share tile: switching on refused (%s); left off' % _reason(text))
            return False
        state, text = self._read()
        if state != 1:
            self._log('share tile: switched on but reads %s (%s)' % (state, _reason(text)))
            return False
        self.switched = True
        self._log('share tile: switched on by this program (it was off)')
        return True

    def switch_back(self):
        """Switch the tile off again, only when switch_on() switched it on."""
        if not self.switched:
            return
        self.switched = False
        if not self._menu_ok():
            return
        ok, text = self._set(OFF_COMMAND)
        self._log('share tile: switched back off' if ok else
                  'share tile: switching back off failed (%s); left on' % _reason(text))
