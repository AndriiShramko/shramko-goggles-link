"""A level head = a level view, always (B6 of u165-look, lead 36 after the worn check L36-4, 07.12; overrules
u164-pose, lead 32, which made R and Shift+R re-zero the pitch to the current head). Up/down and tilt follow gravity
and are never re-zeroed; R and Shift+R turn the front only, as Oculus Quest's recentre. In L36-4 R was pressed with the
head at pitch -87 and the level head saw the page 87 deg higher. Andrey 07.12: «Нахрена какие-то центрирования
нажимать? Я знаю, что в Oculus Quest всегда видео работает корректно.» Real pose samples: G8 of 06.12, goggles lying
still, as the goggles reported them and the simulator got them unchanged (`headLook()` probes in
U:/Temp/goggles-video/train-163/*/probes; P2 of docs/wip/train-164/u164-pose.md)."""
import threading

import pytest

from web360 import session, sites
from test_web360_simpose import _engaged, _event, _send

DESK = (0.0206, -4.5136, -9.9013)       # g8-release/probes/R3-R-before.json (yaw, pitch, roll)
MOVED = (3.63, -3.96, -11.08)           # g8-simpose: the goggles moved by themselves at 02:49:14-02:49:24
WORN = (12.0, -14.0, 1.5)               # a head 14 deg down (or goggles that read 14 deg down worn level)


def test_pose_map_r_turns_the_front_only_and_keeps_pitch_and_roll_from_gravity():
    pm = sites.PoseMap()
    assert pm.site(*DESK)[1] == pytest.approx(-4.5136)                     # pitch from level
    pm.recentre(DESK[0])
    y, p, r = pm.site(*DESK)
    assert y == pytest.approx(0.0) and p == pytest.approx(-4.5136) and r == pytest.approx(-9.9013)
    assert pm.site(*MOVED) == (pytest.approx(-3.6094), pytest.approx(-3.96), pytest.approx(-11.08))
    assert pm.site(0.0, 90.0, 0.0)[1] == 90.0                              # straight up stays within +-90
    assert pm.site(0.0, -90.0, 0.0)[1] == -90.0
    pm.recentre(float('nan'))                                              # never a NaN front
    assert pm.yaw0 == DESK[0]
    assert not hasattr(pm, 'pitch0')


def test_simulator_r_and_shift_r_turn_the_front_only(monkeypatch):
    assert {session.SIM_KEYS['KeyR'].lstrip('+'), session.SIM_KEYS['Shift+KeyR']} == {'recentre'}
    s, cdp, lines = _engaged(monkeypatch, head=DESK)
    # the start: the front only; the desk pose's pitch and roll reach the simulator from level
    assert _event(_send(s, *DESK)) == {'yaw': 0.0, 'pitch': -4.5136, 'roll': -9.9013}
    assert _event(_send(s, *WORN))['pitch'] == -14.0
    s._key('recentre')
    assert _event(_send(s, *WORN)) == {'yaw': 0.0, 'pitch': -14.0, 'roll': 1.5}
    assert _event(_send(s, 22.0, -4.0, 1.5)) == {'yaw': 10.0, 'pitch': -4.0, 'roll': 1.5}   # 10 right, 10 up
    assert session.FRONT_LINE in lines


class _Rec:
    """A 360 site's adapter (YouTube, DeoVR direct, DeoVR gyroscope all take `set(site yaw, site pitch, roll)`)."""

    def __init__(self):
        self.got = []

    def set(self, yaw, pitch, roll=0.0, extra=''):
        self.got.append((yaw, pitch, roll))


def test_the_360_sites_get_the_pitch_from_gravity_after_r():
    stats = {'pose_event': threading.Event(), 'pose': dict(zip(('yaw', 'pitch', 'roll'), WORN), t_dev_us=1)}
    lines = []
    s = session.Web360Session('https://deovr.com/00ypyv', stats, say=lines.append, status_every=1e9)
    s.predict.pose = lambda y, p, r, *a: (y, p, r)        # raw pose: exact numbers below
    a = _Rec()

    def send(yaw, pitch, roll):
        assert s._send((yaw, pitch, roll, {'t_dev_us': 2}), adapter=a)
        return a.got[-1]

    assert send(*WORN) == (pytest.approx(-12.0), pytest.approx(-14.0), pytest.approx(1.5))     # before R
    s._key('recentre')
    assert send(*WORN) == (pytest.approx(0.0), pytest.approx(-14.0), pytest.approx(1.5))
    # head 10 right and 10 up: site yaw -10 (the view turns right), site pitch -4 (the head's, from level)
    assert send(22.0, -4.0, 1.5) == (pytest.approx(-10.0), pytest.approx(-4.0), pytest.approx(1.5))
    assert lines == [session.FRONT_LINE]
