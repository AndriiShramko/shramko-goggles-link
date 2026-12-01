"""Stage 1 of t1-c: notices are non-empty, ASCII, <= 80 columns, honest."""
import notices


def _all():
    return {n: getattr(notices, n) for n in notices.__all__}


def test_non_empty():
    for name, text in _all().items():
        assert text.strip(), name


def test_ascii_and_width():
    for name, text in _all().items():
        text.encode('ascii')
        for line in text.splitlines():
            assert len(line) <= 80, (name, line)


def test_banner_one_line_and_placeholders():
    b = notices.BANNER
    assert '\n' not in b
    assert '{version}' in b and 'NO WARRANTY' in b and 'Not affiliated with DJI' in b
    assert b.format(version='1.3.0').startswith('Shramko Goggles Link 1.3.0')


def test_contents():
    assert 'ABSOLUTELY NO WARRANTY' in notices.FIRST_RUN
    assert '"yes"' in notices.FIRST_RUN
    assert 'github.com/AndriiShramko/shramko-goggles-link' in notices.ABOUT
    assert 'Affero' in notices.ABOUT
    r = notices.RECOVERY
    order = [r.index(k) for k in ('Power-cycle', '--uninstall', 'DJI Assistant 2', 'DJI support')]
    assert order == sorted(order)
    assert '--uninstall' in notices.FIRST_RUN


def test_uninstall_done_matches_selinux_restore():
    # --uninstall sets SELinux back to enforcing (restore_enforcing) or prints RECOVERY; the text
    # must not say permissive stays until power-off.
    flat = ' '.join(notices.UNINSTALL_DONE.split())
    assert 'enforcing' in flat and 'recovery' in flat
    assert 'permissive last until' not in flat
    assert 'until the goggles are powered off' in flat and '--restore-usb' in flat


def test_no_overclaims():
    low = ' '.join(t.lower() for t in _all().values())
    for bad in ('fully reversible', 'no permanent', 'everything is removed', 'stock state',
                'in rare cases', 'network and pc'):
        assert bad not in low


def test_format_works():
    for text in _all().values():
        text.format(version='1.3.0')
