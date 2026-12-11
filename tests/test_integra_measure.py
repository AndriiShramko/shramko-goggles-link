"""Lead 38: the pure parts of tools/integra-measure/measure.py (the live A/B harness). Nothing here runs the launcher,
opens USB or takes the real lock: key, lock on a temporary path, the run's figures, the decision rule."""
import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('integra_measure', ROOT / 'tools' / 'integra-measure' / 'measure.py')
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)


def test_key_is_commit_plus_hash_of_the_flag_and_its_files(tmp_path):
    for rel in m.KEYED_FILES:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes(b'one')
    k1 = m.evidence_key(tmp_path, commit='a' * 40)
    assert re.fullmatch(r'a{12}-[0-9a-f]{10}', k1) and m.evidence_key(tmp_path, commit='a' * 40) == k1
    assert m.evidence_key(tmp_path, commit='b' * 40) != k1
    (tmp_path / m.KEYED_FILES[0]).write_bytes(b'two')
    assert m.evidence_key(tmp_path, commit='a' * 40).split('-')[1] != k1.split('-')[1]


def test_lock_is_refused_when_held_and_only_our_own_is_removed(tmp_path):
    lock = tmp_path / '.goggles-lock'
    m.take_lock(lock)
    with pytest.raises(SystemExit, match='is held'):
        m.take_lock(lock)
    m.release_lock(lock)
    assert not lock.exists()
    lock.mkdir()
    (lock / 'owner.txt').write_text('holder=run_live lane=train-2-live', encoding='utf-8')
    m.release_lock(lock)
    assert lock.exists()                                  # somebody else's: left alone


def rows(fps, q=5.0):
    out = [dict(event='prewarm', result='passed'), dict(event='encoder_spawn')]
    out += [dict(event='stats', fps=f, queue_ms_p95=q, send_ms_p95=1.0, frame_bytes_max=40000, oversize_frames=0)
            for f in fps]
    return [json.dumps(r) for r in out] + ['not json']


def test_figures_drop_the_warm_up_row():
    f = m.parse_jsonl(rows([10.0, 99.0, 100.0, 98.0]))
    assert f['stats_rows'] == 3 and f['fps'] == 99.0 and f['encoder_spawns'] == 1 and f['prewarm']


@pytest.mark.parametrize('label, code, n, line, ok', [
    ('A1', 0, 4, None, True),
    ('A1', 1, 4, None, False),
    ('A1', 0, 1, None, False),
    ('B1', 0, 4, 'bridge path: %s: the monitor X is at 1920x1080; %s ...' % (m.FLAG, m.APPLIED_TEXT), True),
    ('B1', 0, 4, 'bridge path: %s: not used (no USB bus name); the usual capture chain runs.' % m.FLAG, False),
    ('B1', 0, 4, None, False),
])
def test_a_run_counts_only_as_what_it_was_meant_to_be(label, code, n, line, ok):
    assert m.judge_run(label, code, dict(stats_rows=n), line)[0] is ok


def run(label, fps, cpu, valid=True):
    return dict(label=label, valid=valid, figures=dict(fps=fps, queue_ms_p95=5.0, send_ms_p95=1.0, ffmpeg_cpu=cpu,
                                                         system_cpu=20.0))


def test_decision_needs_a_difference_beyond_the_noise():
    better = m.decide([run('A1', 99, 30), run('B1', 99, 12), run('A2', 99.5, 31), run('B2', 99.2, 13)])
    assert better['verdict'] == 'better with the flag' and better['better'] == ['ffmpeg_cpu']
    noisy = m.decide([run('A1', 99, 30), run('B1', 99, 20), run('A2', 99, 15), run('B2', 99, 18)])
    assert noisy['verdict'] == 'not better or within noise'
    mixed = m.decide([run('A1', 99, 30), run('B1', 90, 12), run('A2', 99, 30), run('B2', 90, 12)])
    assert mixed['verdict'] == 'not better or within noise' and mixed['worse'] == ['fps']
    assert m.decide([run('A1', 99, 30), run('B1', 99, 12)])['verdict'] == 'invalid'
    assert m.decide([run('A1', 99, 30), run('B1', 99, 12, False), run('A2', 99, 30),
                     run('B2', 99, 12)])['verdict'] == 'invalid'


def test_plan_names_the_flag_only_in_b_and_the_harness_never_kills(tmp_path):
    args = type('A', (), dict(pairs=2, seconds=120, out=tmp_path, python='py'))()
    text = m.plan_text(args, 'k')
    a_line = next(x for x in text.splitlines() if x.strip().startswith('A:'))
    b_line = next(x for x in text.splitlines() if x.strip().startswith('B:'))
    assert m.FLAG not in a_line and b_line.endswith(m.FLAG) and '--bridge-seconds=120' in a_line
    src = (ROOT / 'tools' / 'integra-measure' / 'measure.py').read_text(encoding='utf-8')
    assert not re.search(r'\.(kill|terminate)\(|taskkill|timeout=', src)
