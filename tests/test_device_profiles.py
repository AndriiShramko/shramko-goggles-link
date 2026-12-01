"""Stage 1 of t1-a: device registry lookups (contract 5)."""
import device_profiles as dp
import duml


def test_goggles3_supported_and_service_mode_allowed():
    p = dp.lookup('e3t_zv902')
    assert p.code == 'zv902'
    assert p.name == 'DJI Goggles 3'
    assert p.path == 'receiver'
    assert p.service_mode_allowed is True
    assert p.supported is True


def test_integra_bridge_never_service_mode():
    p = dp.lookup('WM170_ZV901')
    assert p.code == 'zv901'
    assert p.path == 'bridge'
    assert p.service_mode_allowed is False
    assert p.supported is False


def test_goggles2_bridge_never_service_mode():
    p = dp.lookup('zv900')
    assert p.code == 'zv900'
    assert p.path == 'bridge'
    assert p.service_mode_allowed is False
    assert p.supported is False


def test_n3_refused_with_issue_link():
    p = dp.lookup('e3t_zv300')
    assert p.code == 'zv300'
    assert p.path == 'refused'
    assert p.service_mode_allowed is False
    assert p.supported is False
    assert 'issues/7' in p.why


def test_unknown_refused():
    for dev in (None, '', 'wm260', 'zv902 zv901'):
        p = dp.lookup(dev)
        assert p.code is None, dev
        assert p.path == 'refused'
        assert p.service_mode_allowed is False
        assert p.supported is False


def test_duml_models_come_from_registry():
    assert duml.MODELS == dp.model_names()
    assert duml.model_name('e3t_zv902') == 'DJI Goggles 3'
    assert duml.model_name('zv300') == 'DJI Goggles N3'
