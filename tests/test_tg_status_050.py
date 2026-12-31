"""tinkerglass 0.5.0-dev: `tgd status` answers in lines, its JSON holds only an error. Real answer of Goggles 3
(01.00.1600, 29.12.2026); before this the start ended with B3, "cannot tell its state"."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'orchestrator'))
import tg_coexist as tc  # noqa: E402

ERR = ('{"ok":false,"error":"tinkerglass 0.5.0-dev-0274146 on the goggles needs a newer tinkerglass web app: first uninstall it '
       'with the web app you installed it with (likely dev.tinkerglass.org), or use that web app instead"}')
LINES = """tgd: 0.5.0-dev-0274146
installed: yes
version: 0.5.0-dev-0274146
dir: v0.5.0-dev-0274146-d241aca9
mods: core.display 1.1.1 (core), core.hub 1.0.0 (core), analog 0.9.0, network 0.3.0, screencast 0.5.0
other_versions: -
tree: -
ram: no
boot_start_installed: yes
boot_trigger: yes
armed: yes
disabled: no
session: boot, tgd 2339 (0.5.0-dev-0274146), ui 2395, healthy, dir v0.5.0-dev-0274146-d241aca9
stock_ui: stopped
"""


@pytest.mark.parametrize('nl', ['\n', '\r\n'])
@pytest.mark.parametrize('word, want', [('no', False), ('yes', True)])
def test_the_line_is_read_when_the_json_is_only_an_error(word, want, nl):
    text = LINES.replace('ram: no', 'ram: ' + word) + ERR + '\n'
    assert tc.status_ram(text.replace('\n', nl)) is want


@pytest.mark.parametrize('word, want', [('no', False), ('yes', True)])
def test_the_lines_alone_are_read_the_same_way(word, want):
    """0.6.0 drops the JSON object."""
    assert tc.status_ram(LINES.replace('ram: no', 'ram: ' + word)) is want


@pytest.mark.parametrize('text', [
    LINES.replace('installed: yes', 'installed: no'),           # the lines alone, nothing installed
    LINES.replace('ram: no\n', ''),                             # the lines alone, cut
    ERR,                                                        # no lines at all
    LINES.replace('ram: no\n', '') + ERR,                       # the line is missing
    LINES.replace('ram: no', 'ram: ?') + ERR,                   # another word
    LINES.replace('ram: no', 'ram: no\nram: yes') + ERR,        # two answers
    LINES.replace('installed: yes', 'installed: no') + ERR,     # it says that nothing is installed
    LINES.replace('ram: no\n', 'note: ram: no\n') + ERR,        # only inside another line
    LINES + ERR[:60],                                           # a cut answer
    LINES + ERR.replace('"ok":false', '"ok":false,"ram":"no"'),  # the JSON has the field, but not a bool
])
def test_doubt_stays_doubt(text):
    assert tc.status_ram(text) is None
