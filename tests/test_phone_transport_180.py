"""Train 1.8.0: --source phone (#287) and --transport tinkerglass (#397) met in one parse_args.

phone_session forwards the phone's stream over the Eyepiece bridge only (TCP --host:--port). Without a check,
`--source phone --transport tinkerglass` would drop the transport quietly and open the Eyepiece port instead,
so parse_args refuses that pair with a clear message; each option alone still parses.
"""
import pytest

import eyepiece_pc as e


def test_phone_with_tinkerglass_is_refused_in_words(capsys):
    with pytest.raises(SystemExit) as exc:
        e.parse_args(['--source', 'phone', '--transport', 'tinkerglass'])
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert 'Eyepiece bridge only' in err
    assert '--transport tinkerglass' in err


def test_each_option_alone_still_parses():
    a = e.parse_args(['--source', 'phone'])
    assert (a.source, a.transport) == ('phone', 'eyepiece')
    b = e.parse_args(['--transport', 'tinkerglass'])
    assert (b.source, b.transport) == ('desktop', 'tinkerglass')
    c = e.parse_args(['--source', 'phone', '--transport', 'eyepiece'])
    assert (c.source, c.transport) == ('phone', 'eyepiece')
