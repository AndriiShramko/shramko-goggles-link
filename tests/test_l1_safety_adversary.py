"""Review of lane 1 (train 1.7.0), goggles-safety adversary. Each test pins one exit of the new code against a
harmful variant: (1) the three new lost-transport exits of deploy (after [4/6], at the inject launch, at a loader
poll) still leave through deploy's own stop (stop_receiver: bridge, stock dji_glasses, enforcing, /vendor ro);
(2) earlier setup losses never turn a wrong read-back byte into softer words: the last round's SelinuxWriteMismatch
keeps the reflash list. Fakes only: no goggles, no adb."""
import pytest

import deploy_goggles3 as dg
import shramko_goggles_link as sl
from test_deploy_stale_bridge import clean, run  # noqa: F401 - clean is the deploy rig's fixture
from test_loader_wait import LOST, rig as deploy_rig
from test_setup_link_lost import LOST_LINE, rig  # noqa: F401 - rig is the launcher rig's fixture

EXITS = {
    'after [4/6]': dict(after_ro=LOST + '\n'),
    'at the inject launch': dict(launch='error: device offline\n'),
    'at a loader poll': dict(polls=['', '', 'adb: error: closed\n']),
}


@pytest.mark.parametrize('where', sorted(EXITS))
def test_every_lost_transport_exit_leaves_through_deploys_stop(clean, monkeypatch, where):  # noqa: F811
    real, stops = dg.stop_receiver, []

    def spy(adb, log=print, warn=None):
        stops.append(where)
        return real(adb, log=log, warn=warn)
    monkeypatch.setattr(dg, 'stop_receiver', spy)
    adb, _seen = deploy_rig(**EXITS[where])
    err, _lines = run(adb)
    assert err is not None and str(err).startswith('adb lost the goggles during setup')
    assert stops == [where]             # the stop ran once, inside deploy, before the round ended


def test_earlier_losses_never_hide_the_reflash_list_of_a_wrong_byte(rig):  # noqa: F811
    import notices
    lost = (SystemExit(dg.NOT_SUPPORTED), False)
    r = rig([lost] * 4 + [(dg.SelinuxWriteMismatch('SELinux read-back 0x00, expected 0x00'), True)])
    assert (notices.RECOVERY or '  Switch the goggles off and on.').strip() in r.text
    assert sl.SETUP_LINK_LOST_TEXT not in r.text and LOST_LINE % 4 in r.text
