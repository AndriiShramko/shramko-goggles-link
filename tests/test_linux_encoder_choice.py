"""L4 of #111: which encoder the sender picks on Linux, and in which order it tries them.

The sender is loaded a second time as on Linux (sys.platform 'linux'), so these tests also run on the Windows CI.
probe() is a fake: no ffmpeg, no graphics card, no goggles. As on a real Linux PC, the list of graphics adapters
is empty (it comes from Windows only), so no encoder is skipped for its vendor."""
import importlib.util
import sys
from pathlib import Path

import pytest

import eyepiece_pc     # noqa: F401  (its imports load first under the real platform, then the copy below reuses them)

SENDER = Path(__file__).resolve().parents[1] / 'eyepiece-pc' / 'eyepiece_pc.py'
LINUX_ORDER = ['h264_nvenc', 'h264_vaapi', 'h264_qsv', 'libx264']


@pytest.fixture(scope='module')
def linux_sender():
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(sys, 'platform', 'linux')
        spec = importlib.util.spec_from_file_location('eyepiece_pc_linux_l4', SENDER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    assert module.IS_LINUX and not module.IS_MAC and not module.IS_WINDOWS
    return module


@pytest.fixture
def sender(linux_sender, monkeypatch):
    """The Linux sender with a fake probe: `works` is the set of encoders that open, `tried` records each probe."""
    tried, works = [], set()

    def probe(ffmpeg, source, capture, encoder, fps, display, gpu_path=False):
        tried.append((capture, encoder, fps))
        return (True, '') if encoder in works else (False, '%s: no such device' % encoder)

    monkeypatch.setattr(linux_sender, 'probe', probe)
    monkeypatch.setattr(linux_sender, '_adapter_names', lambda: [])
    linux_sender.tried, linux_sender.works = tried, works
    return linux_sender


def _pairs(sender, **kw):
    log = kw.pop('log', None) or (lambda _line: None)
    return list(sender.working_pipelines('ffmpeg', kw.pop('source', 'desktop'), None, log=log, **kw))


def test_linux_tries_nvidia_then_vaapi_then_intel_then_the_processor(linux_sender):
    assert linux_sender.ENCODERS == LINUX_ORDER
    assert linux_sender.CAPTURES == ['x11grab']          # Wayland only with --capture pipewire (opt-in)


def test_linux_never_tries_the_windows_or_mac_encoders(linux_sender):
    assert 'h264_amf' not in linux_sender.ENCODERS and 'h264_videotoolbox' not in linux_sender.ENCODERS


def test_linux_has_no_capture_backend_and_walks_its_own_list(linux_sender):
    assert linux_sender._default_backend() is None


def test_every_encoder_that_works_is_offered_best_first(sender):
    sender.works.update(LINUX_ORDER)
    assert _pairs(sender) == [('x11grab', e) for e in LINUX_ORDER]


@pytest.mark.parametrize('works, first', [
    ({'h264_vaapi', 'h264_qsv', 'libx264'}, 'h264_vaapi'),     # no NVIDIA card: VAAPI (Intel or AMD)
    ({'h264_qsv', 'libx264'}, 'h264_qsv'),                     # no VAAPI driver: Intel Quick Sync
    ({'libx264'}, 'libx264'),                                  # no hardware encoder at all: the processor
], ids=['vaapi', 'qsv', 'x264'])
def test_a_failing_encoder_falls_back_to_the_next_one(sender, works, first):
    sender.works.update(works)
    assert _pairs(sender)[0] == ('x11grab', first)


def test_hardware_is_tried_at_100_fps_and_the_processor_at_50(sender):
    sender.works.add('libx264')
    _pairs(sender)
    assert sender.tried == [('x11grab', e, 100) for e in LINUX_ORDER[:-1]] + [('x11grab', 'libx264', 50)]
    assert sender.SOFTWARE_FPS == 50


def test_the_first_failure_of_the_grabber_is_kept_for_the_message(sender):
    sender.works.add('libx264')
    failed = {}
    _pairs(sender, failed=failed)
    assert failed == {'x11grab': 'h264_nvenc: no such device'}


def test_nothing_works_offers_nothing(sender):
    failed = {}
    assert _pairs(sender, failed=failed) == []
    assert [t[1] for t in sender.tried] == LINUX_ORDER and 'x11grab' in failed


def test_each_try_is_logged(sender):
    sender.works.add('h264_vaapi')
    lines = []
    _pairs(sender, log=lines.append)
    assert lines[0].startswith('  try x11grab  + h264_nvenc') and 'no (h264_nvenc: no such device)' in lines[0]
    assert lines[1].startswith('  try x11grab  + h264_vaapi') and lines[1].endswith(': ok')


def test_an_encoder_asked_for_is_the_only_one_tried(sender):
    sender.works.update(LINUX_ORDER)
    assert _pairs(sender, want_encoder='h264_vaapi') == [('x11grab', 'h264_vaapi')]
    assert sender.tried == [('x11grab', 'h264_vaapi', 100)]


def test_an_encoder_asked_for_that_fails_gives_no_fallback(sender):
    sender.works.add('libx264')
    assert _pairs(sender, want_encoder='h264_nvenc') == []


def test_wayland_capture_goes_through_the_same_encoder_order(sender):
    sender.works.update({'h264_vaapi', 'libx264'})
    assert _pairs(sender, want_capture='pipewire') == [('pipewire', 'h264_vaapi'), ('pipewire', 'libx264')]
    assert {t[0] for t in sender.tried} == {'pipewire'}


def test_the_test_pattern_needs_no_screen_grabber(sender):
    sender.works.add('h264_nvenc')
    assert _pairs(sender, source='test')[0] == ('test', 'h264_nvenc')
