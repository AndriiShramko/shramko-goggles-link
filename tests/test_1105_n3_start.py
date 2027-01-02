"""B-147 (1.10.5): Start on Home, in the bar and on the Simulator tab starts nothing on a DJI Goggles N3; the answer says
where its own button is and the window goes there. Beside test_first_screen_models.py. No goggles, no adb, no USB."""
from test_gui_ui_rules import SCREENS, SHELL, scripts

from gui import home, host


class Session:
    def __init__(self):
        self.runs = []

    def run_session(self, *a):
        self.runs.append(a)
        return {'ok': True}


class Watch:
    def read(self):
        return {'state': 'ready', 'device': home.N3_DEVICE, 'path': 'n3', 'risk': True}


def test_home_start_starts_nothing_on_an_n3():
    session = Session()
    api = home.HomeApi(session, host.Bus())
    api._devices = Watch()
    r = api.start({})
    assert session.runs == []
    assert r['ok'] is False and r['error'] == {'code': 'n3', 'text': home.N3_HOME_TEXT} and r['screen'] == 'goggles'


def test_the_window_follows_every_answer_that_names_a_screen():
    assert 'if (r && !r.ok && r.screen) ggl.go(r.screen);' in scripts(SHELL)
    sim = scripts(SCREENS / 'sim.html')
    assert "if (r && !r.ok && r.screen) {" in sim and 'ggl.go(r.screen); return;' in sim
