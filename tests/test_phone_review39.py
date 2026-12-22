"""Review 39 (adversary) on --source phone (#383): the fixes, each with the attack it closes. No goggles.

F1: before the pairing code is checked the connection gets at most PAIRING_MAX_BYTES and
    PAIRING_TIMEOUT_S, read without rescanning; the listener and the stream have timeouts too.
F2: the stream gate is closed by default: an SPS it cannot read, a keyframe without its PPS, a
    second SPS, or a reference to a parameter set the stream has not sent stops the stream.
F3: the listener binds the address the user gives (default 127.0.0.1), never 0.0.0.0.
F4: --phone-fps stays in 10..100, the rates the PC already announces to the goggles.
F5: the phone's LAN address goes to the log with its last octet hidden.
Every test here fails on b29d1f9 (the merge of #383) except the positive controls marked so.
"""
import re
import socket
import threading
import time

import pytest

import eyepiece_pc as e
import phone_source as ps
from phone_nals import AUD, IDR, NON_IDR, PPS, SPS, TRUNCATED_SPS, pps, slice_nal, sps
from phone_source import PhoneReceiver, PhoneStreamError, StreamGate


class FakeConn:
    """A phone socket that hands out `data` in reads of at most n bytes, optionally slowly."""

    def __init__(self, data, delay=0.0, step=None):
        self.data = data
        self.pos = 0
        self.delay = delay
        self.step = step

    def recv(self, n):
        if self.delay:
            time.sleep(self.delay)
        n = min(n, self.step or n)
        chunk = self.data[self.pos:self.pos + n]
        self.pos += len(chunk)
        return chunk


def _receive(stream, **kw):
    r = PhoneReceiver('CODE', **kw)
    return list(r.serve(FakeConn(stream)))


# --- F2: the gate is closed by default --------------------------------------------------------

def test_positive_control_a_good_synthetic_stream_passes_and_its_rate_is_read():
    r = PhoneReceiver('CODE')
    aus = list(r.serve(FakeConn(b'CODE\n' + AUD + sps(fps=30) + PPS + IDR + AUD + NON_IDR)))
    assert len(aus) == 2
    assert r.gate.fps == pytest.approx(30.0)


def test_positive_control_a_1080p_high_sps_with_a_scaling_matrix_is_read_and_passes():
    assert len(_receive(b'CODE\n' + AUD + sps(profile=100, scaling=True) + PPS + IDR)) == 1


def test_a_720p_high_sps_with_a_scaling_matrix_is_read_and_refused():
    with pytest.raises(PhoneStreamError) as exc:
        _receive(b'CODE\n' + AUD + sps(1280, 720, profile=100, scaling=True) + PPS + IDR)
    assert '1280x720' in str(exc.value)


def test_a_truncated_sps_is_refused():
    with pytest.raises(PhoneStreamError) as exc:
        _receive(b'CODE\n' + AUD + TRUNCATED_SPS + PPS + IDR)
    assert 'SPS cannot be read' in str(exc.value)


def test_a_keyframe_without_its_pps_is_refused():
    with pytest.raises(PhoneStreamError) as exc:
        _receive(b'CODE\n' + AUD + SPS + IDR)
    assert 'PPS' in str(exc.value)


def test_the_gate_alone_refuses_a_picture_whose_pps_never_came():
    with pytest.raises(PhoneStreamError) as exc:
        StreamGate().check(AUD + SPS + IDR)
    assert 'PPS 0' in str(exc.value)


def test_a_second_sps_in_the_unit_is_checked_too():
    # SPS 0 is 1080p; SPS 1 is 720p with PPS 1 on it and the slice on PPS 1
    au = AUD + SPS + PPS + sps(1280, 720, sps_id=1) + pps(pps_id=1, sps_id=1) + slice_nal(True, pps_id=1)
    with pytest.raises(PhoneStreamError) as exc:
        _receive(b'CODE\n' + au)
    assert '1280x720' in str(exc.value)


def test_a_slice_on_a_pps_the_stream_never_sent_is_refused():
    with pytest.raises(PhoneStreamError) as exc:
        _receive(b'CODE\n' + AUD + SPS + PPS + slice_nal(True, pps_id=1))
    assert 'PPS 1' in str(exc.value)


def test_a_pps_on_an_sps_the_stream_never_sent_is_refused():
    with pytest.raises(PhoneStreamError) as exc:
        _receive(b'CODE\n' + AUD + SPS + pps(sps_id=3) + IDR)
    assert 'SPS 3' in str(exc.value)


# --- F1: little before the pairing code; timeouts ---------------------------------------------

def test_2mb_without_a_newline_before_pairing_is_closed_fast_after_a_few_kb():
    conn = FakeConn(b'A' * (2 * 1024 * 1024))
    t0 = time.perf_counter()
    with pytest.raises(PhoneStreamError) as exc:
        _ = list(PhoneReceiver('CODE').serve(conn))
    took = time.perf_counter() - t0
    assert 'longer than' in str(exc.value)
    assert conn.pos <= ps.PAIRING_MAX_BYTES + 256      # it stopped reading after the limit
    assert took < 0.5, took


def test_a_pairing_line_that_never_ends_times_out():
    phone, pc = socket.socketpair()
    try:
        phone.sendall(b'CO')                            # then nothing: no newline, no close
        r = PhoneReceiver('CODE', pairing_timeout=0.3)
        t0 = time.perf_counter()
        with pytest.raises(PhoneStreamError) as exc:
            r.read_pairing(pc)
        assert 'within' in str(exc.value)
        assert time.perf_counter() - t0 < 2.0
    finally:
        phone.close()
        pc.close()


def test_a_trickling_pairing_line_hits_the_total_deadline():
    conn = FakeConn(b'C' * 1000, delay=0.05, step=1)    # one byte every 50 ms, never a newline
    r = PhoneReceiver('CODE', pairing_timeout=0.3)
    t0 = time.perf_counter()
    with pytest.raises(PhoneStreamError) as exc:
        r.read_pairing(conn)
    assert 'within' in str(exc.value)
    assert time.perf_counter() - t0 < 1.0


def test_a_phone_that_falls_silent_after_pairing_ends_the_stream():
    phone, pc = socket.socketpair()
    try:
        phone.sendall(b'CODE\n' + AUD + SPS + PPS + IDR + AUD + NON_IDR)   # then silence, no close
        r = PhoneReceiver('CODE', recv_timeout=0.3)
        got = []
        with pytest.raises(PhoneStreamError) as exc:
            for au in r.serve(pc):
                got.append(au)
        assert 'sent nothing' in str(exc.value)
        assert len(got) == 1
    finally:
        phone.close()
        pc.close()


class _Args:
    phone_pairing = 'CODE'
    phone_bind = '127.0.0.1'
    phone_port = 0
    phone_fps = 30
    host = '192.0.2.1'          # TEST-NET: reaching "the goggles" here would fail with GogglesLost
    port = 1


def _session_in_thread(args):
    """phone_session in a daemon thread; returns (thread, log lines, outcome dict)."""
    lines, out = [], {}

    def run():
        try:
            out['result'] = e.phone_session(args, lines.append)
        except Exception as exc:  # noqa: BLE001 - the test inspects it
            out['error'] = exc

    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t, lines, out


def _listening_port(lines, t, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        for line in list(lines):
            m = re.search(r'waiting for the phone on 127\.0\.0\.1:(\d+)', line)
            if m:
                return int(m.group(1))
        time.sleep(0.02)
    raise AssertionError('no listening line in %r' % lines)


def test_phone_session_closes_2mb_of_garbage_before_touching_the_goggles():
    t, lines, out = _session_in_thread(_Args())
    port = _listening_port(lines, t)
    phone = socket.create_connection(('127.0.0.1', port), timeout=5)
    t0 = time.perf_counter()
    try:
        phone.sendall(b'A' * (2 * 1024 * 1024))
    except OSError:
        pass                    # the PC closed the connection after the limit: that is the point
    t.join(5)
    took = time.perf_counter() - t0
    phone.close()
    assert not t.is_alive()
    assert isinstance(out.get('error'), e.StreamError), out
    assert 'longer than' in str(out['error'])           # refused at pairing, not GogglesLost
    assert took < 2.0, took


def test_phone_session_stops_waiting_for_a_phone_that_never_comes(monkeypatch):
    monkeypatch.setattr(ps, 'ACCEPT_TIMEOUT_S', 0.3)
    t, lines, out = _session_in_thread(_Args())
    t.join(5)
    assert not t.is_alive()
    assert 'no phone connected' in str(out.get('error')), out


# --- F3: the listener stays on the address the user picked -------------------------------------

def test_phone_session_refuses_to_listen_on_every_interface():
    class Args:                 # no port: the address is refused before anything is opened
        phone_pairing = 'CODE'
        phone_bind = '0.0.0.0'

    with pytest.raises(e.StreamError) as exc:
        e.phone_session(Args(), lambda msg: None)
    assert '0.0.0.0' in str(exc.value)


def test_listen_address_is_loopback_or_local_network_only():
    assert ps.check_listen_address('127.0.0.1') == '127.0.0.1'
    assert ps.check_listen_address(' 192.168.1.20 ') == '192.168.1.20'
    assert ps.check_listen_address('10.0.0.5') == '10.0.0.5'
    for bad in ('0.0.0.0', '8.8.8.8', 'phone', ''):
        with pytest.raises(PhoneStreamError):
            ps.check_listen_address(bad)


def test_the_phone_listener_defaults_to_this_pc_only():
    assert e.parse_args(['--source', 'phone']).phone_bind == '127.0.0.1'


# --- F4: --phone-fps within what the goggles take from the PC ---------------------------------

def test_phone_fps_is_held_to_10_to_100():
    assert e.parse_args(['--phone-fps', '100']).phone_fps == 100
    assert e.parse_args(['--phone-fps', '10']).phone_fps == 10
    for bad in ('1000', '0', '9', '101', 'x'):
        with pytest.raises(SystemExit):
            e.parse_args(['--phone-fps', bad])


# --- F5: the phone's address in the log --------------------------------------------------------

def test_the_phone_address_is_masked_for_the_log():
    assert ps.mask_ip('192.168.1.57') == '192.168.1.x'
    assert '57' not in ps.mask_ip('10.0.0.57')
