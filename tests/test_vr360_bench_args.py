"""scripts/vr360_bench.py refuses a bad --frames before it opens the GPU. No GL, no encoder."""
import importlib.util
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location('vr360_bench', os.path.join(ROOT, 'scripts', 'vr360_bench.py'))
vb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vb)


@pytest.mark.parametrize('frames', ['0', '-5'])
def test_non_positive_frames_is_refused_before_the_gpu(monkeypatch, capsys, frames):
    def no_bench(args):
        raise AssertionError('the bench started')

    monkeypatch.setattr(vb, 'bench', no_bench)
    assert vb.main(['--frames=' + frames]) == 2
    assert capsys.readouterr().err.splitlines() == ['--frames must be > 0']
