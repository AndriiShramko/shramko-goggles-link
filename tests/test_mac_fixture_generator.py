"""Train 1.8.0, intake of PRs #357/#370/#377: three H.264 test vectors of mac-app/player-recorder are made from
a_idr_start.h264 by scripts/make_fixtures.py instead of being tracked as binary files (gate G6)."""
import hashlib
import importlib.util
import os
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'mac-app', 'player-recorder', 'scripts', 'make_fixtures.py')
WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'macos.yml')

_spec = importlib.util.spec_from_file_location('make_fixtures', SCRIPT)
mf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mf)


def test_derived_vectors_are_the_supplied_bytes():
    a = (mf.FIXTURES / mf.SOURCE).read_bytes()
    assert hashlib.sha256(a).hexdigest() == mf.SHA256[mf.SOURCE]
    made = mf.derive(a)
    assert sorted(made) == ['b_mid_gop_no_idr.h264', 'e_missing_params.h264', 'g_missing_reference.h264']
    for name, data in made.items():
        assert hashlib.sha256(data).hexdigest() == mf.SHA256[name], name
    assert [len(made[n]) for n in sorted(made)] == [41235, 43697, 42622]


def test_changed_source_writes_nothing(tmp_path):
    shutil.copy(mf.FIXTURES / mf.SOURCE, tmp_path / mf.SOURCE)
    data = bytearray((tmp_path / mf.SOURCE).read_bytes())
    data[-1] ^= 1
    (tmp_path / mf.SOURCE).write_bytes(bytes(data))
    assert mf.main(['--fixtures', str(tmp_path)]) == 1
    assert sorted(p.name for p in tmp_path.iterdir()) == [mf.SOURCE]


def test_ci_makes_the_vectors_before_swift_test():
    with open(WORKFLOW, encoding='utf-8') as f:
        code = '\n'.join(ln.split('#', 1)[0] for ln in f.read().splitlines())
    assert code.index('python3 mac-app/player-recorder/scripts/make_fixtures.py') < code.index('swift build && swift test')
