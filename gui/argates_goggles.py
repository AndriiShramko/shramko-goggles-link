"""The goggles between this window and the AR program on the same PC (gui/argates_app.py).

After every power-on adb does not see the goggles until somebody raises service mode. The analog package does that with a
second copy of Goggles Link, and a second copy never runs beside an open window (orchestrator/instance_guard.py): whoever
pressed Open here would have to close this window first. So the AR program asks the window itself, by a file in its own folder:

  <base>/goggles/ask.json     the AR program: {"v": 1, "id": "<8-64 hex>", "pid": <its pid>, "lang": "ru"}
  <base>/goggles/answer.json  this window:    {"v": 1, "id": "<the same>", "state": "working" | "ready" | "no",
                                               "code": "<why not>", "text": "<a sentence for the person>"}

Both are written beside and renamed. "working" comes within a second, "ready" or "no" when the work is over (up to some
minutes). No answer in 3 s: no window is open, the program goes its own way. An ask older than ASK_S, or of a process that is
gone, is thrown away: nothing touches the goggles without somebody waiting for it.

The work itself is gui/analog.py AnalogApi.lend(): the gates, the one USB slot and the pinned reach of the Analog FPV panel.
Nothing is held afterwards: while the AR program flies (`flying()`), Start and the panel refuse; when it ends, the lock of its
flight goes with its process and the goggles are this window's again."""
import json
import os
import re
import threading
import time
from pathlib import Path

from gui import analog_runner as ar
from gui import argates_app as app
from gui.i18n import tr

ASK_S = 10.0
POLL_S = 0.5
MAX_ASK = 4096
TEXTS = {
    'working': 'Shramko Goggles Link is opening your goggles. Leave them on and the cable in.',
    'ready': 'Your goggles are ready.',
    'picture': 'Your PC screen is in the goggles now. Press Stop in Shramko Goggles Link, then try again here.',
    'receiving': 'Shramko Goggles Link is receiving the picture of the goggles. Press Stop on its tab Goggles → PC, then try '
                 'again here.',
    'analog': 'Analog FPV in Shramko Goggles Link is busy with the goggles. Wait until it is done, then try again here.',
    'assistant': 'DJI Assistant 2 is open. Close it, then try again here.',
    'none': 'DJI Goggles 3 are not on the cable. Switch them on, connect the USB cable and try again here.',
    'many': 'More than one DJI device is on the cable. Leave only your DJI Goggles 3, then try again here.',
    'closed': 'The goggles did not open. Switch them off and on with the cable in, then try again here.',
}
# each key written out: tests/test_gui_i18n.py reads them here
_SAY = {
    'working': lambda lang: tr('py.argates.goggles_working', TEXTS['working'], lang=lang),
    'ready': lambda lang: tr('py.argates.goggles_ready', TEXTS['ready'], lang=lang),
    'picture': lambda lang: tr('py.argates.goggles_picture', TEXTS['picture'], lang=lang),
    'receiving': lambda lang: tr('py.argates.goggles_receiving', TEXTS['receiving'], lang=lang),
    'analog': lambda lang: tr('py.argates.goggles_analog', TEXTS['analog'], lang=lang),
    'assistant': lambda lang: tr('py.argates.goggles_assistant', TEXTS['assistant'], lang=lang),
    'none': lambda lang: tr('py.argates.goggles_none', TEXTS['none'], lang=lang),
    'many': lambda lang: tr('py.argates.goggles_many', TEXTS['many'], lang=lang),
    'closed': lambda lang: tr('py.argates.goggles_closed', TEXTS['closed'], lang=lang),
}
# gui/analog.py lend(): its word -> the sentence; any other word: 'closed'
WHY = {'pc_screen': 'picture', 'busy': 'analog', 'run_live': 'analog', 'lock_held': 'analog', 'dji_assistant': 'assistant',
       'usb_none': 'none', 'usb_no_goggles3': 'none', 'usb_chosen_gone': 'none', 'usb_chosen_not_g3': 'none',
       'usb_other_dji': 'none', 'usb_model_unread': 'none', 'not_goggles3': 'none', 'usb_two': 'many', 'usb_adb_other': 'many',
       'adb_other': 'many'}


def folder(base=None):
    return Path(base or app.default_base()) / 'goggles'


def flying(base=None):
    """True while the AR program of this PC has something of its own on the goggles: its note stands (data/ar/ours.json) and
    its flight lock is held. The lock is only read: a locked byte cannot be read, and nothing of theirs is ever locked by us."""
    d = Path(base or app.default_base()) / 'data' / 'ar'
    try:
        if not (d / 'ours.json').is_file():
            return False
        with open(d / 'fly.lock', 'rb', buffering=0) as f:
            f.read(1)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return False


def _lend():
    """None, or why the goggles cannot be had now (a key of TEXTS)."""
    from gui import analog, stream
    if stream._receiving():
        return 'receiving'
    api = analog.ACTIVE
    if api is None:
        return 'closed'
    import shramko_goggles_link as sl
    why = api.lend(app.our_adb(), before=sl._stop_bundled_adb)
    return None if why is None else WHY.get(why, 'closed')


class Door:
    """Looks for an ask twice a second and answers it, one at a time. A test gives `lend`, `alive(pid)` and `now()`."""

    def __init__(self, base=None, lend=_lend, alive=None, now=time.time):
        self.dir = folder(base)
        self._lend, self._now = lend, now
        self._alive = alive or (lambda pid: ar.process_start_time(pid) is not None)
        self.end = threading.Event()

    def _ask(self):
        """The ask that waits, taken out of the folder, or None."""
        path = self.dir / 'ask.json'
        try:
            age = self._now() - path.stat().st_mtime
            with open(path, 'rb') as f:
                raw = f.read(MAX_ASK + 1)
            os.remove(path)
        except OSError:
            return None
        try:
            ask = json.loads(raw.decode('utf-8'))
            good = (len(raw) <= MAX_ASK and ask['v'] == 1 and re.fullmatch(r'[0-9a-f]{8,64}', ask['id'])
                    and type(ask['pid']) is int and -ASK_S < age < ASK_S and self._alive(ask['pid']))
        except (ValueError, KeyError, TypeError, RecursionError):
            return None
        return ask if good else None

    def _say(self, ask, state, code=None):
        lang = ask.get('lang') if isinstance(ask.get('lang'), str) else None
        key = code or state
        out = {'v': 1, 'id': ask['id'], 'state': state, 'text': _SAY[key](lang)}
        if code:
            out['code'] = code
        new = self.dir / 'answer.json.new'
        new.write_text(json.dumps(out, ensure_ascii=False), encoding='utf-8')
        for _ in range(20):                          # the one who waits may have it open just now
            try:
                os.replace(new, self.dir / 'answer.json')
                return
            except PermissionError:
                time.sleep(0.05)

    def look(self):
        """One look: True when an ask was answered."""
        ask = self._ask()
        if ask is None:
            return False
        try:
            self._say(ask, 'working')
            try:
                why = self._lend()
            except (Exception, SystemExit):  # noqa: BLE001 - whoever waits gets an answer, whatever broke; find_adb ends so
                why = 'closed'
            self._say(ask, 'no' if why else 'ready', why)
        except OSError:
            pass
        return True

    def run(self):
        while not self.end.wait(POLL_S):
            try:
                self.look()
            except (Exception, SystemExit):  # noqa: BLE001 - one ask that breaks never shuts the door for the next
                pass


def start(base=None):
    """gui/host.py main(), once per window."""
    door = Door(base)
    threading.Thread(target=door.run, name='ggl-argates-goggles', daemon=True).start()
    return door
