"""Train 1.6.1, lane u161-f1 stage B item 2: honest status on the Goggles 2 / Integra path.

Owner 05.12 (A-20261205-0005): the first Start on his Integra - the window acted as if it works, the goggles kept the
DJI Virtual Flight screen. The bridge only knows that it sends: after READY the window says "Sending the picture to
the goggles…", never "The goggles are showing your screen." and never a 'confirmed' step; 5 s later the hint "If
the goggles still show the Virtual Flight screen, press Stop and Start again." Fakes only (Events fed run-log lines,
a fake timer); no launcher, no goggles.
"""
from gui import stream

from test_gui_bridge_steps import RUN_LOG, Rec

SENDING = 'Sending the picture to the goggles…'
HINT = 'If the goggles still show the Virtual Flight screen, press Stop and Start again.'
PICTURE = 'The goggles are showing your screen.'


class Timers:
    def __init__(self):
        self.armed = []

    def __call__(self, seconds, fn):
        timers = self

        class T:
            daemon = False

            def start(self):
                timers.armed.append((seconds, fn))
        return T()

    def fire(self):
        armed, self.armed = self.armed, []
        for _s, fn in armed:
            fn()


def bridge_run():
    rec, timers = Rec(), Timers()
    ev = stream.Events(rec, 'bridge')
    ev.timer = timers
    ev.status('starting')
    ev.checks_passed()
    for line in RUN_LOG:
        ev.line(line)
    return rec, ev, timers


def test_ready_says_sending_never_showing_and_no_confirmed_step():
    rec, ev, timers = bridge_run()
    st = rec.of('status')
    assert [p['step_id'] for p in st] == ['starting', 'looking', 'answered', 'sending']
    assert st[-1]['state'] == 'picture' and st[-1]['text'] == SENDING        # state 'picture': Stop works
    assert not any(p['text'] == PICTURE or p['step_id'] == 'confirmed' for p in st)
    ev.picture('ddagrab', 'nvenc', 100, {})            # even the Goggles 3 hook cannot confirm on this path
    assert not any(p['step_id'] == 'confirmed' for p in rec.of('status'))
    assert [s for s, _ in timers.armed] == [5.0]


def test_after_5_s_the_stop_start_hint_stays():
    rec, ev, timers = bridge_run()
    timers.fire()
    last = rec.of('status')[-1]
    assert last['step_id'] == 'sending_check' and last['state'] == 'picture'
    assert last['text'] == SENDING + ' ' + HINT and last['hint'] == HINT
    ev.line('[bridge] sent 49.1 fps | largest frame 43 KB | oversize 0 | guard 0 | usb send p95 9.52 ms')
    assert rec.of('status')[-1]['step_id'] == 'sending_check'                # numbers do not take it back
    ev.line('The picture is back.')                     # a reconnect: sending again, the hint after 5 s again
    assert rec.of('status')[-1]['text'] == SENDING and len(timers.armed) == 1


def test_the_hint_never_comes_after_stop():
    rec, ev, timers = bridge_run()
    ev.status('request')
    timers.fire()
    assert rec.of('status')[-1]['step_id'] == 'request'
    assert not any(p['step_id'] == 'sending_check' for p in rec.of('status'))
