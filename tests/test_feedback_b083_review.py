"""B-083, the adversary's review of 595c72f0: names before serials, and short / digit-only / lower-case DJI serials.

Finding 1: a PC or user name of the form <NAME>-<8+ capitals and digits> (KOWALSKI-PC2024AB, a user name plus an asset
tag) became KOWALSKI-h:... on 595c72f0, the person's name in clear; on 732d3c0f it was <host> / <user>.
Finding 2: after a known DJI model prefix the repo's own bus-name samples (Integra-1A2B3C, WM170-1234567890,
DJI Goggles 2-6F5E4D, e3t-1ABCDEF, e3t-5vpdkca00399nq) went out unmasked. Words after such a prefix stay words.
"""
import pytest

import feedback as fb

SALT = b'fixed-test-salt-'


def ctx_for(env, hostname=''):
    c = fb.make_ctx(env=env, full_name='', hostname=hostname)
    c.salt = SALT
    return c


@pytest.mark.parametrize('host, text, want', [
    ('KOWALSKI-PC2024AB', 'PC: KOWALSKI-PC2024AB', 'PC: <host>'),
    ('ANNA-LAPTOP2024', '\\\\ANNA-LAPTOP2024\\share', '\\\\<host>\\share'),
    ('KOWALSKI-PC2024AB', 'bridge path: device e3t-5VPDKCA00399NQ on KOWALSKI-PC2024AB.',
     None),
])
def test_a_pc_name_with_a_serial_shaped_tail_is_still_host(host, text, want):
    out = fb.sanitise(text, ctx_for({'COMPUTERNAME': host}, hostname=host))
    if want is not None:
        assert out == want
    assert 'KOWALSKI' not in out and 'ANNA' not in out and '5VPDKCA00399NQ' not in out, out


def test_a_user_name_with_a_serial_shaped_tail_is_still_user():
    user = 'JKOWAL-AB12CD34'
    c = ctx_for({'USERNAME': user, 'USERPROFILE': 'C:\\Users\\' + user})
    assert fb.sanitise('user JKOWAL-AB12CD34 started it', c) == 'user <user> started it'
    for text in ('\\\\fileserver\\JKOWAL-AB12CD34\\clips', 'C:\\Users\\JKOWAL-AB12CD34\\Videos\\a.mp4',
                 '/home/JKOWAL-AB12CD34/x.log', 'owner=jkowal-ab12cd34'):
        out = fb.sanitise(text, c)
        assert 'JKOWAL' not in out.upper() and 'AB12CD34' not in out.upper(), (text, out)


@pytest.mark.parametrize('name, serial', [
    ('Integra-', '1A2B3C'), ('WM170-', '1234567890'), ('wm170-', '1581F4XYZ'), ('DJI Goggles 2-', '6F5E4D'),
    ('e3t-', '1ABCDEF'), ('e3t-', '5vpdkca00399nq'), ('DJI Goggles Integra-', '1A2B3C'), ('GogglesN3-', 'FAKE01'),
    ('DJI Goggles N3-', '1581f6z'), ('Goggles3-', '753XN9N702FSPF'), ('N3-', '1581F6Z9'),
])
def test_short_digit_only_and_lower_case_dji_serials_are_masked(name, serial):
    c = ctx_for({})
    for text in ('--goggles=%s%s' % (name, serial), 'bridge path: device %s%s (x) port 1-4' % (name, serial)):
        out = fb.sanitise(text, c)
        assert serial not in out and name + 'h:' in out, out
    assert serial not in ' '.join(fb.sanitise_argv(['--goggles', name + serial], c))


@pytest.mark.parametrize('keep', [
    'goggles-bridge 3ef20ed0', 'goggles2-bridge', 'integra-measure', 'Integra-shaped', 'Goggles 3-waarden',
    '--experimental-n3-stream', 'n3-onebutton', 'VID_2CA3&PID_0020', 'h264_nvenc hevc_amf libx264', 'version 1.8.4',
    'firmware 01.00.0900', 'E3T ZV902', 'e3t_zv902', 'error 0x80070005', '[WinError 121]', 'zv902', 'WM170',
    'DJI Goggles Integra', 'run-20261220-153000.log', 'Goggles3-Toolkit', 'N3-Firmware', 'Integra-SIMULATED',
])
def test_usb_ids_versions_encoders_and_error_codes_stay(keep):
    assert fb.sanitise(keep, ctx_for({})) == keep


def test_the_usb_instance_serial_ends_at_a_bracket_comma_or_semicolon():
    """Site's mask (APP_USB_INSTANCE_RE): ( ) , ; end the instance part, so the line keeps its ')' and ';'."""
    c = ctx_for({})
    out = fb.sanitise('bridge path: device e3t-5VPDKCA00399NQ (USB\\VID_2CA3&PID_001F\\5VPDKCA00399NQ) port 1-4; '
                      'ids USB\\VID_2CA3&PID_0020&MI_04\\6&2B1C&0&0004, USB\\VID_2CA3&PID_0020\\SYNTH01;', c)
    assert '5VPDKCA00399NQ' not in out and 'SYNTH01' not in out and '6&2B1C' not in out
    assert ('(USB\\VID_2CA3&PID_001F\\h:' in out and ') port 1-4; ids USB\\VID_2CA3&PID_0020&MI_04\\h:' in out
            and out.endswith(';')), out
    assert out.count(', USB\\VID_2CA3&PID_0020\\h:') == 1, out


def test_the_program_masks_what_the_site_masks():
    """Both sides mask the same strings: the site's own DJI pattern, copied here from its api/server.py."""
    import re
    site = re.compile(r'(?i)(?<![A-Za-z0-9.-])((?:DJI[ _]?)?Goggles[ _]?(?:\d|N3|Integra)?-|Integra-|N3-|WM170-|e3t-)'
                      r'(?=[A-Za-z0-9]*\d)([A-Za-z0-9]{6,32})(?![A-Za-z0-9-])')
    assert fb._DJI_SERIAL.pattern == site.pattern
    c = ctx_for({})
    for s in ('Goggles3-Toolkit', 'N3-Firmware', 'Integra-shaped', 'e3t-1ABCDEF', 'WM170-1234567890',
              'DJI Goggles 2-6F5E4D', 'GogglesN3-FAKE01', 'goggles2-bridge'):
        assert (fb.sanitise(s, c) != s) == bool(site.search(s)), s
