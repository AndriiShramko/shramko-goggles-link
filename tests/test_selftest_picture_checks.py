"""Self-test (gate G2) picture checks from PR #12 (JF-Belanger): every picture starts with an access unit
delimiter, every keyframe carries its SPS, and the decoded stream has one reference frame.

The goggles' decoder takes one reference frame and AUD-led pictures (the sender asks every encoder for
`-refs 1 -aud 1`); before this the self-test passed a stream that broke either. No ffmpeg, no goggles: the
FakeReceiver gets hand-made EP messages over a local socket, `checks` gets hand-made probe results.
"""
import socket

import ep_protocol as ep
import selftest

AUD = b'\0\0\0\1\x09\xf0'
SPS = b'\0\0\0\1\x67\x64\x00\x28'
PPS = b'\0\0\0\1\x68\xee\x3c\x80'
IDR = b'\0\0\0\1\x65\x88\x84\x00'
P = b'\0\0\0\1\x41\x9a\x02\x00'


def _receive(pictures, tmp_path):
    """Send (au, key) pictures to a FakeReceiver; return its result."""
    rx = selftest.FakeReceiver(tmp_path / 'rx.h264')
    rx.start()
    with socket.create_connection(('127.0.0.1', rx.port), timeout=5) as s:
        s.sendall(ep.stream_msg(1920, 1080, 100))
        for i, (au, key) in enumerate(pictures):
            s.sendall(ep.video_msg(au, i * 10000, key))
        # half-close, then read INFO and the FRAME acks to the end: closing with unread bytes is a reset on
        # Windows, and the receiver would drop what it had not read yet
        s.shutdown(socket.SHUT_WR)
        while s.recv(1 << 16):
            pass
    rx.join(timeout=5)
    assert not rx.is_alive()
    return rx.result


def test_well_formed_pictures_count_no_malformed(tmp_path):
    r = _receive([(AUD + SPS + PPS + IDR, True), (AUD + P, False), (AUD + P, False)], tmp_path)
    assert (r['video'], r['keys'], r['key_mismatch'], r['malformed']) == (3, 1, 0, 0)


def test_picture_without_aud_and_keyframe_without_sps_are_malformed(tmp_path):
    r = _receive([(AUD + PPS + IDR, True),       # keyframe without its SPS
                  (P, False),                    # no AUD in front
                  (AUD + P, False)], tmp_path)
    assert (r['video'], r['key_mismatch'], r['malformed']) == (3, 0, 2)


def _rx(malformed=0):
    return dict(first_type=ep.EP_STREAM, stream=dict(w=1920, h=1080, codec=0, fps=100), video=300,
                keys=6, key_mismatch=0, bytes=1, malformed=malformed)


PROBE = {'width': 1920, 'height': 1080, 'refs': 1, 'has_b_frames': 0}
STATS = {'sent': 300, 'fps': 100}


def test_checks_fail_on_malformed_pictures():
    assert all(selftest.checks(_rx(), PROBE, STATS, 300).values())
    assert not selftest.checks(_rx(malformed=1), PROBE, STATS, 300)[
        'every picture starts with an AUD, keyframes carry SPS']


def test_checks_want_exactly_one_reference_frame():
    assert selftest.checks(_rx(), PROBE, STATS, 300)['one reference frame']
    for refs in (3, 0, None):
        probe = dict(PROBE, refs=refs) if refs is not None else {k: v for k, v in PROBE.items() if k != 'refs'}
        assert not selftest.checks(_rx(), probe, STATS, 300)['one reference frame'], refs
