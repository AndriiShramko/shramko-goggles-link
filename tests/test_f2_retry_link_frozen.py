"""F2 (G8 1.8.4, P1: adb frozen 38 s): the picture-stop guard fired before the connection check, the one retry
ended 'lost: timed out' and the run ended with Problem instead of the reconnect loop.

Now a retry that ends because the link itself timed out (the send or the connect) ends the run with GogglesLost,
which the launcher's reconnect loop takes; a receiver that closes the connection and every other end of the retry
on a working connection still end with PictureStopped (rows of tests/test_shown_guard_states.py). Scripted fake
`session`, as Part A there. No adb, USB or goggles.
"""
import socket

import pytest

import eyepiece_pc as ep_pc
import test_shown_guard as g
from test_shown_guard_states import MORE, NOT_BACK, STOP, R, run_rows


def frozen_connect():
    try:
        raise socket.timeout('timed out')
    except socket.timeout as e:
        try:                                   # session's connect: `raise GogglesLost(...)` inside the except
            raise ep_pc.GogglesLost('cannot reach the receiver in the goggles (%s)' % e)
        except ep_pc.GogglesLost as lost:
            return lost


def check_reconnect(out, calls, log):
    assert isinstance(out, ep_pc.GogglesLost) and not isinstance(out, ep_pc.PictureStopped), (out, log)
    assert len(calls) == 2, log                                       # one retry, then the launcher's loop
    assert sum('Connecting once more' in ln for ln in log) == 1, log
    assert sum(ln.startswith('The connection to the goggles stopped carrying data') for ln in log) == 1, log
    assert not any('did not come back' in ln for ln in log), log


def test_retry_lost_timed_out_goes_to_the_reconnect_loop(monkeypatch):
    # P1: "The picture did not come back after the retry (lost: timed out)" -> Problem
    out, calls, back, total, log = run_rows(monkeypatch, STOP, [R('lost', 'timed out', lost_cause='timed out'), MORE])
    check_reconnect(out, calls, log)
    assert out.cause == 'timed out' and total['picture_state'] == ep_pc.PICTURE_NORMAL


def test_retry_send_timeout_by_type_goes_to_the_reconnect_loop(monkeypatch):
    # WinError 10060 has no 'timed out' in its text; session marks the timeout by type
    err = '[WinError 10060] A connection attempt failed because the connected party did not properly respond'
    out, calls, back, total, log = run_rows(monkeypatch, STOP, [R('lost', err, lost_cause=err, lost_timeout=True), MORE])
    check_reconnect(out, calls, log)


def test_retry_connect_timeout_goes_to_the_reconnect_loop(monkeypatch):
    lost = frozen_connect()
    out, calls, back, total, log = run_rows(monkeypatch, STOP, [lost, MORE])
    check_reconnect(out, calls, log)
    assert out is lost


def test_retry_raw_timeout_becomes_goggles_lost(monkeypatch):
    out, calls, back, total, log = run_rows(monkeypatch, STOP, [socket.timeout('timed out'), MORE])
    check_reconnect(out, calls, log)
    assert isinstance(out.__cause__, socket.timeout)


def test_working_connection_keeps_picture_stopped(monkeypatch):
    # the receiver closed the connection (t3-b r1 F1), refused it, or the picture did not come back in time
    for end in (R('lost', 'closed'), R('lost', 'connection reset', lost_cause='connection reset', lost_timeout=False),
                ep_pc.GogglesLost('refused'), R('restart', NOT_BACK), R('restart', 'encoder stalled')):
        out, calls, back, total, log = run_rows(monkeypatch, STOP, [end, MORE])
        assert isinstance(out, ep_pc.PictureStopped) and str(out) == ep_pc.PICTURE_STOPPED_TEXT, (end, out, log)
        assert len(calls) == 2 and not any('stopped carrying data' in ln for ln in log), (end, log)


def test_L6_receiver_closed_with_timed_out_in_ffmpeg_stderr_is_still_picture_stopped(monkeypatch):
    # review L6: the reader thread ended the connection (no OSError, so no lost_cause); `err` is ffmpeg's stderr tail
    end = R('lost', ' [tcp @ 0000] Connection timed out')
    out, calls, back, total, log = run_rows(monkeypatch, STOP, [end, MORE])
    assert isinstance(out, ep_pc.PictureStopped), (out, log)
    assert not ep_pc.link_timed_out(end)


@pytest.mark.parametrize('exc,frozen', [(socket.timeout('timed out'), True),
                                        (ConnectionResetError(10054, 'connection reset'), False)])
def test_L6_session_marks_the_link_timeout_by_type(monkeypatch, exc, frozen):
    # the real session(): its send raises after the stream runs (fake receiver and encoder of test_shown_guard)
    rx = g.AckReceiver([g.ack_first(10 ** 6)], life_s=20)
    args, lines = g.make_args(monkeypatch, rx)
    real, n = ep_pc.goggles_send, {'k': 0}

    def send(sock, data):
        n['k'] += 1
        if n['k'] >= 40:
            raise exc
        return real(sock, data)
    monkeypatch.setattr(ep_pc, 'goggles_send', send)
    try:
        r = ep_pc.session(args, 'ffmpeg', 'ddagrab', 'h264_nvenc', 100)
    finally:
        rx.close()
    assert r['reason'] == 'lost' and r['lost_cause'] == str(exc), (r['reason'], r.get('err'))
    assert r['lost_timeout'] is frozen and ep_pc.link_timed_out(r) is frozen


def test_timeout_outside_retry_is_the_old_lost(monkeypatch):
    # NORMAL state: the connection check fired first, as in Q1-Q4; unchanged
    out, calls, back, total, log = run_rows(monkeypatch, R('lost', 'timed out', lost_cause='timed out'), [MORE])
    assert isinstance(out, ep_pc.GogglesLost) and len(calls) == 1, (out, log)
    assert not any('stopped carrying data' in ln for ln in log), log
