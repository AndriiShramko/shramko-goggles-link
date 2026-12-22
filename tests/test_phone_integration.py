"""#287 step 2 (sender integration): the phone's checked stream goes to the goggles as EP_VIDEO, no goggles.

phone_forward is the pass-through: every access unit PhoneReceiver already checked leaves as one
EP_VIDEO message on the goggles' Eyepiece connection (the keyframe flag from is_idr), and a stream
that fails the check is refused before any of its pictures go out. These tests drive phone_forward
over a synthetic phone stream (the NAL constants test_phone_source.py uses) with a fake phone socket
and a recording goggles socket -- no real network, no real goggles. The negative control is the
point: a planted bad picture must stop the stream and send nothing. The third test is the sender's
own guard: --source phone without a pairing code is refused before anything is opened.
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'eyepiece-pc'))
import eyepiece_pc as e  # noqa: E402
from phone_source import PhoneReceiver, PhoneStreamError  # noqa: E402
# review 39 F2: a complete 1080p SPS; the old 3-byte `67 42 00 1f` only passed because the gate let
# an SPS it could not read through. TRUNCATED_SPS is that old one, now refused.
from phone_nals import AUD, IDR, NON_IDR, PPS, SPS, TRUNCATED_SPS  # noqa: E402

PAIRING = b'CODE\n'                     # the pairing code line the phone sends before its stream


class FakePhoneConn:
    """The phone side of the connection: hands out the pairing line and the stream, then closes."""

    def __init__(self, data):
        self.data = data
        self.pos = 0

    def recv(self, n):
        chunk = self.data[self.pos:self.pos + n]
        self.pos += len(chunk)
        return chunk


class RecordingSock:
    """The goggles side: records everything the sender writes (sendall) and nothing else."""

    def __init__(self):
        self.sent = bytearray()

    def sendall(self, data):
        self.sent.extend(data)


def _ep_messages(sock):
    """Parse what RecordingSock recorded into the (type, flags, payload) of each EP message."""
    return e.ep.Reader().feed(bytes(sock.sent))


def test_phone_forward_passes_a_good_stream_as_ep_video():
    receiver = PhoneReceiver('CODE')
    sock = RecordingSock()
    stream = PAIRING + AUD + SPS + PPS + IDR + AUD + NON_IDR
    sent = e.phone_forward(receiver, FakePhoneConn(stream), sock)
    assert sent == 2
    msgs = _ep_messages(sock)
    assert [m[0] for m in msgs] == [e.ep.EP_VIDEO, e.ep.EP_VIDEO]
    # the first picture is the IDR keyframe: it carries the keyframe flag and its SPS/PPS
    assert msgs[0][1] & e.ep.EP_FLAG_KEY
    assert msgs[0][2][12:] == AUD + SPS + PPS + IDR      # past the 12-byte ep_video_t metadata
    # the second is a plain frame: no keyframe flag
    assert not (msgs[1][1] & e.ep.EP_FLAG_KEY)
    assert msgs[1][2][12:] == AUD + NON_IDR


def test_phone_forward_refuses_a_bad_stream_and_sends_nothing():
    receiver = PhoneReceiver('CODE')
    sock = RecordingSock()
    # the second picture holds two slices (the goggles decoder takes one per frame): the stream
    # must be refused and not one of its pictures may reach the goggles
    stream = PAIRING + AUD + SPS + PPS + IDR + AUD + NON_IDR + NON_IDR + AUD
    with pytest.raises(PhoneStreamError):
        e.phone_forward(receiver, FakePhoneConn(stream), sock)
    assert bytes(sock.sent) == b''


def test_phone_forward_refuses_a_truncated_sps_and_sends_nothing():
    # review 39 F2: the gate is closed by default; an SPS it cannot read stops the stream
    receiver = PhoneReceiver('CODE')
    sock = RecordingSock()
    stream = PAIRING + AUD + TRUNCATED_SPS + PPS + IDR + AUD + NON_IDR + AUD
    with pytest.raises(PhoneStreamError) as exc:
        e.phone_forward(receiver, FakePhoneConn(stream), sock)
    assert 'SPS cannot be read' in str(exc.value)
    assert bytes(sock.sent) == b''


def test_phone_session_needs_a_pairing_code():
    class Args:
        phone_pairing = ''

    with pytest.raises(e.StreamError):
        e.phone_session(Args(), lambda msg: None)


def test_phone_session_logs_the_experimental_label():
    # #287 (the issue's "the window shows the source honestly"): the label is logged when the
    # session starts, before the pairing guard, so it shows even when the session is refused at once
    lines = []

    class Args:
        phone_pairing = ''

    with pytest.raises(e.StreamError):
        e.phone_session(Args(), lines.append)
    assert e.PHONE_EXPERIMENTAL_LINE in lines
    assert lines[0] == e.PHONE_EXPERIMENTAL_LINE
    # the words themselves are the point of #287: a reworded label must fail here
    assert e.PHONE_EXPERIMENTAL_LINE == 'phone source: experimental, not tested on goggles.'