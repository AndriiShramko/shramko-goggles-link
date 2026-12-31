import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import dualgpu_bench


@pytest.mark.parametrize('seconds', ['0', '-1', '-10'])
def test_reject_non_positive_seconds(seconds, tmp_path, capsys, monkeypatch):
    output = tmp_path / 'out.json'

    def unexpected_run(*args, **kwargs):
        pytest.fail('Benchmark must not run for invalid duration')

    monkeypatch.setattr(dualgpu_bench, 'run_row', unexpected_run)

    result = dualgpu_bench.main([str(output), '--seconds', seconds])

    assert result == 2
    assert '--seconds must be' in capsys.readouterr().err
    assert not output.exists()