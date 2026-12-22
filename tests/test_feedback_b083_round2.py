"""B-083, review round 2 on 031b1878: R2-1 (Goggles<n?>- serials 1.8.3 masked), R2-2 (a name equal to the prefix only),
R2-3 (an unknown prefix goes whole, as on the site).

The site's patterns below are copied from shramko-drony-bydgoszcz api/server.py (APP_USB_INSTANCE_RE, APP_MODEL_SERIAL_RE,
and APP_DJI_SERIAL_RE with the R2-1 prefix that the site gets in the same round), with its app_mask_serials order:
USB instance, DJI prefix (the prefix stays), any other <prefix>-<serial> whole. Salts differ, so hashes compare as h:#.
"""
import re

import pytest

import feedback as fb

SALT = b'fixed-test-salt-'
SITE_DJI = re.compile(r'(?i)(?<![A-Za-z0-9.-])((?:DJI[ _]?)?Goggles[ _]?(?:\d|N3|Integra)?-|Integra-|N3-|WM170-|e3t-)'
                      r'(?=[A-Za-z0-9]*\d)([A-Za-z0-9]{6,32})(?![A-Za-z0-9-])')
SITE_MODEL = re.compile(r'(?<![\w.-])([A-Za-z0-9]{1,16}-)(?=[A-Z0-9]*[A-Z])(?=[A-Z0-9]*\d)([A-Z0-9]{8,32})(?![\w-])')
SITE_USB = re.compile(r'(?i)(VID_[0-9A-F]{4}&PID_[0-9A-F]{4}(?:&MI_[0-9A-F]{2})?\\)([^\s\\"\'(),;]+)')
HASH = re.compile(r'h:[0-9a-f]{8}')


def ctx(users=(), hosts=('SYNTHPC',)):
    return fb.Ctx(users=fb._names(users), hosts=fb._names(hosts), homes=(), salt=SALT)


def site(s):
    h = 'h:00000000'
    s = SITE_USB.sub(lambda m: m.group(0) if m.group(2).startswith('h:') else m.group(1) + h, s)
    s = SITE_DJI.sub(lambda m: m.group(1) + h, s)
    return SITE_MODEL.sub(lambda m: h, s)


@pytest.mark.parametrize('name, serial', [('Goggles-', '6F5E4D'), ('Goggles-', '1a2b3c4d5e'), ('Goggles4-', '6F5E4D'),
                                          ('DJI Goggles-', '6F5E4D')])
def test_r2_1_goggles_with_any_or_no_number_is_masked_again(name, serial):
    out = fb.sanitise('device %s%s on USB' % (name, serial), ctx())
    assert serial not in out and name + 'h:' in out, out


@pytest.mark.parametrize('word', ['Goggles-scherm', 'Goggles-safety', 'goggles-bridge', 'Goggles3-Toolkit'])
def test_r2_1_words_without_a_digit_stay(word):
    assert fb.sanitise(word, ctx()) == word


def test_r2_1_the_program_pattern_is_the_sites_word_for_word():
    assert fb._DJI_SERIAL.pattern == SITE_DJI.pattern
    assert fb._MODEL_SERIAL.pattern == SITE_MODEL.pattern and fb._USB_INSTANCE.pattern == SITE_USB.pattern


@pytest.mark.parametrize('users, hosts, text, serial', [
    (('integra',), ('SYNTHPC',), 'device Integra-1A2B3C', '1A2B3C'),
    ((), ('E3T',), 'device e3t-5VPDKCA00399NQ', '5VPDKCA00399NQ'),
])
def test_r2_2_a_name_equal_to_the_prefix_only_keeps_nothing(users, hosts, text, serial):
    out = fb.sanitise(text, ctx(users, hosts))
    assert serial not in out, out


def test_r2_2_a_name_that_covers_the_serial_is_still_a_name():
    assert fb.sanitise('PC: KOWALSKI-PC2024AB', ctx(hosts=('KOWALSKI-PC2024AB',))) == 'PC: <host>'


@pytest.mark.parametrize('text', [
    'KOWALSKI-PC2024AB', 'zv300-5VPDKCA00399NQ', 'e3t-5VPDKCA00399NQ', 'DJI Goggles 2-6F5E4D', 'Goggles-6F5E4D',
    'bridge path: device e3t-5VPDKCA00399NQ (USB\\VID_2CA3&PID_001F\\5VPDKCA00399NQ) port 1-4; log x',
    '--goggles WM170-1234567890', 'Goggles3-Toolkit N3-Firmware Integra-shaped', 'run-20261220-153000.log',
])
def test_r2_3_the_program_sends_what_the_site_would_make_of_it(text):
    out = fb.sanitise(text, ctx())
    assert HASH.sub('h:#', out) == HASH.sub('h:#', site(text)), (out, site(text))
    assert 'KOWALSKI' not in out
