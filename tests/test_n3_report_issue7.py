"""#7: two parsing bugs of --experimental-n3-report found on a real N3 (01.00.09.00) by @koderkolyok.

1. `id` longer than 200 characters: the cut fell inside `context=u:r:su:s0`, check "context" said DIFFERS.
2. /proc/cpuinfo of a 5.x kernel starts with "processor : 0": check "cpu" read that line and said unknown.
Fake adb only; nothing here reaches USB, adb or goggles.
"""
import json
import pathlib
import re

import n3_report as nr
from test_n3_report import G3_LIKE, _run  # noqa: F401 - rig fixture comes with the module

FIX = json.loads((pathlib.Path(__file__).parent / 'fixtures' / 'n3_report' / 'koderkolyok-n3-0900.json')
                 .read_text(encoding='utf-8'))
CTX = {'arch': 'aarch64'}


def test_fixture_matches_what_his_report_printed():
    assert len(FIX['id'].strip()) > 200
    assert FIX['id'].strip()[:200] == FIX['report_id_cut']
    assert re.sub(r'\s+', ' ', FIX['cpuinfo'].splitlines()[0]) == FIX['report_cpuinfo_first']


def test_long_id_keeps_the_whole_context():
    assert nr.j_context(FIX['id'], CTX) == (nr.SAME, 'context=u:r:su:s0')


def test_long_id_root_still_same_and_report_line_stays_short():
    verdict, line = nr.j_root(FIX['id'], CTX)
    assert verdict == nr.SAME and len(line) <= 200


def test_cpuinfo_with_per_core_lines_first_reads_the_architecture_line():
    assert nr.j_cpuinfo(FIX['cpuinfo'], CTX) == (nr.SAME, 'CPU architecture: 8')


def test_cpuinfo_of_goggles3_layout_is_still_same():
    verdict, _ = nr.j_cpuinfo(G3_LIKE['cat /proc/cpuinfo'], CTX)
    assert verdict == nr.SAME


def test_cpuinfo_without_architecture_line_shows_the_processor_name_not_a_core_number():
    out = 'processor\t: 0\nProcessor\t: AArch64 Processor rev 4 (aarch64)\n'
    assert nr.j_cpuinfo(out, CTX) == (nr.SAME, 'Processor\t: AArch64 Processor rev 4 (aarch64)')
    assert nr.j_cpuinfo('processor\t: 0\nprocessor\t: 1\n', CTX) == (nr.UNKNOWN, '(no answer)')


def test_whole_report_with_his_answers_says_same_for_cpu_and_context(tmp_path):
    answers = dict(G3_LIKE, **{'id': FIX['id'], 'cat /proc/cpuinfo': FIX['cpuinfo']})
    r = _run(answers=answers, tmp_path=tmp_path)
    text = r.path.read_text(encoding='utf-8')
    verdict = {m.group(1): m.group(2) for m in re.finditer(r'^\s*\d+\. (\S+)\s+(.+)$', text, re.M)}
    assert verdict['cpu'] == verdict['context'] == verdict['root'] == nr.SAME
    assert 'context=u:r:su:s0' in text
