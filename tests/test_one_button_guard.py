"""The one-button guard (lane 187-one-button): no text a person can see on Windows asks them to install
anything, run as administrator, do a setup step by hand, or set a network address. See the owner's law in
.claude/skills/goggles/references/one-button.md. Every allowed exception in ALLOW carries a reason and an
owner; the N3 lines are owned by lane 187-n3-whole, macOS/Linux by the owner's 1.9.0 note."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))

import one_button_guard as guard  # noqa: E402


def test_no_user_visible_text_asks_to_install_or_do_it_by_hand():
    found = guard.scan()
    assert found == [], 'one-button law broken:\n' + '\n'.join(
        '%s:%s  [%s]  %s' % v for v in found)


def test_every_allow_entry_has_a_reason_and_an_owner():
    for frag, pat, _snippet, reason, owner in guard.ALLOW:
        assert frag and reason and owner, (frag, pat, reason, owner)


def test_the_guard_catches_a_fresh_violation():
    # the scanner itself works: a planted install request is caught, an allowed snippet is not
    assert guard._hits('install DJI Assistant 2 (Consumer Drones Series)')
    assert guard._hits('run Zadig and replace the driver')
    assert guard._hits('winget install Gyan.FFmpeg')
    assert not guard._hits('close DJI Assistant 2 and try again')
    assert not guard._hits('the program sets up WinUSB itself, one Windows permission prompt')
