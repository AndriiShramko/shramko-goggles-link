"""lane 181-recv: the Goggles -> PC preview. ffmpeg turns H.264 units into JPEGs (<= 1280 wide), the receiver never
waits for it, and the window's UI server serves /recv/live.mjpg?k=<token> as multipart JPEG only with the right key
(same origin: the page CSP stays img-src 'self'). No goggles, no USB."""
import http.client
import io
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest

from gui import host
from gui.recv import preview as pv

FFMPEG = os.environ.get('SHRAMKO_FFMPEG') or shutil.which('ffmpeg')
JPEG = b'\xff\xd8\xff\xe0' + bytes(range(60)) + b'\xff\xd9'


def clip_units(folder, size, rate=10, seconds=2):
    if not FFMPEG or not os.path.isfile(FFMPEG):
        pytest.skip('ffmpeg is not installed (set SHRAMKO_FFMPEG)')
    out = Path(folder) / 'clip.h264'
    made = subprocess.run([FFMPEG, '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=%s:rate=%d' % (size, rate),
                           '-t', str(seconds), '-c:v', 'libx264', '-preset', 'ultrafast', '-tune', 'zerolatency',
                           '-g', str(rate), '-bf', '0', '-bsf:v', 'h264_metadata=aud=insert', '-f', 'h264', str(out)],
                          capture_output=True)
    if made.returncode:
        pytest.skip('this ffmpeg cannot make an H.264 test file (no libx264)')
    data = out.read_bytes()
    starts = [m.start() for m in re.finditer(re.escape(b'\x00\x00\x00\x01\x09'), data)]
    return [data[a:b] for a, b in zip(starts, starts[1:] + [len(data)])]


def jpeg_size(jpeg):
    """(width, height) from the JPEG's SOF0 segment."""
    at = jpeg.find(b'\xff\xc0')
    assert at > 0
    return int.from_bytes(jpeg[at + 7:at + 9], 'big'), int.from_bytes(jpeg[at + 5:at + 7], 'big')


def test_ffmpeg_turns_units_into_jpegs_scaled_to_1280_wide(tmp_path):
    units = clip_units(tmp_path, '1920x1080')
    p = pv.Preview(FFMPEG, queue_units=500)
    try:
        assert all(p.write(u) for u in units)
        end = time.monotonic() + 20
        while p.hub.frames < 3 and time.monotonic() < end:
            time.sleep(0.05)
        jpeg = next(p.hub.stream())
    finally:
        p.close()
    assert p.hub.frames >= 3 and jpeg[:2] == b'\xff\xd8' and jpeg_size(jpeg) == (1280, 720)
    assert p.dropped == 0 and not p.failed


def test_the_command_decodes_stdin_to_mpjpeg_without_waiting_to_probe():
    cmd = pv.preview_command('ffmpeg')
    assert cmd[cmd.index('-i') + 1] == 'pipe:0' and cmd[cmd.index('-f', cmd.index('-i')) + 1] == 'mpjpeg'
    assert "scale='min(1280,iw)':-2" in cmd and cmd[-1] == 'pipe:1' and '-probesize' in cmd


class _SlowFfmpeg:
    """A Popen stand-in whose stdin blocks until released and whose stdout says nothing: an ffmpeg that is behind."""

    def __init__(self, *a, **k):
        self.release = threading.Event()
        self.returncode = None
        self.stdout = io.BytesIO(b'')
        slow = self

        class In:
            def write(self, data):
                slow.release.wait(5)

            def flush(self):
                pass

            def close(self):
                pass
        self.stdin = In()

    def poll(self):
        return None

    def wait(self, timeout=None):
        self.release.set()
        self.returncode = 0
        return 0

    def kill(self):
        self.release.set()


def test_the_receiver_never_waits_for_a_slow_ffmpeg():
    made = []
    p = pv.Preview('ffmpeg', popen=lambda *a, **k: made.append(_SlowFfmpeg()) or made[-1], queue_units=2)
    t0 = time.monotonic()
    results = [p.write(b'\x00\x00\x00\x01\x65' + bytes(100)) for _ in range(50)]
    assert time.monotonic() - t0 < 1.0
    assert p.dropped >= 40 and results.count(False) == p.dropped
    p.close()


def test_a_stopped_ffmpeg_is_started_again_then_given_up():
    class Dead(_SlowFfmpeg):
        def poll(self):
            self.returncode = 1
            return 1
    made = []
    p = pv.Preview('ffmpeg', popen=lambda *a, **k: made.append(Dead()) or made[-1], restarts=2)
    for _ in range(5):
        p.write(b'x')
    assert len(made) == 3 and p.failed.startswith('ffmpeg stopped')
    p.close()


def test_mpjpeg_parts_are_read_by_their_length():
    body = b''.join(b'--ffmpeg\r\nContent-type: image/jpeg\r\nContent-length: %d\r\n\r\n%s\r\n' % (len(j), j)
                    for j in (JPEG, JPEG[:-2] + b'\x0d\x0a\xff\xd9'))
    got = []
    pv.read_mpjpeg(io.BytesIO(body), got.append)
    assert got == [JPEG, JPEG[:-2] + b'\x0d\x0a\xff\xd9']


class FakeReceive:
    def __init__(self):
        self.hub = pv.FrameHub()

    def _preview_feed(self, token):
        return self.hub.stream(wait_s=0.2) if token == 'right-key' else None


@pytest.fixture
def server():
    rx = FakeReceive()
    srv = host.UiServer(api=None, receive=rx).start()
    stop = threading.Event()

    def frames():
        while not stop.is_set():
            rx.hub.put(JPEG)
            time.sleep(0.03)
    t = threading.Thread(target=frames, daemon=True)
    t.start()
    yield srv
    stop.set()
    rx.hub.close()
    srv.close()


def get(srv, path, host_header=None):
    conn = http.client.HTTPConnection('127.0.0.1', srv.port, timeout=5)
    conn.putrequest('GET', path, skip_host=host_header is not None)
    if host_header is not None:
        conn.putheader('Host', host_header)
    conn.endheaders()
    return conn, conn.getresponse()


def read_part(resp):
    """One multipart part of the live stream: (headers, JPEG bytes)."""
    line = resp.fp.readline()
    while line.strip() == b'':
        line = resp.fp.readline()
    assert line.strip() == b'--' + pv.BOUNDARY.encode()
    headers = {}
    while True:
        h = resp.fp.readline().strip()
        if not h:
            break
        k, _, v = h.partition(b':')
        headers[k.strip().lower()] = v.strip()
    return headers, resp.fp.read(int(headers[b'content-length']))


def test_the_preview_route_serves_multipart_jpeg_with_the_right_key(server):
    conn, resp = get(server, '/recv/live.mjpg?k=right-key')
    try:
        assert resp.status == 200
        assert resp.getheader('Content-Type') == 'multipart/x-mixed-replace; boundary=' + pv.BOUNDARY
        assert resp.getheader('Cache-Control') == 'no-store'
        for _ in range(3):
            headers, body = read_part(resp)
            assert headers[b'content-type'] == b'image/jpeg' and body == JPEG
    finally:
        conn.close()


@pytest.mark.parametrize('path', ['/recv/live.mjpg?k=wrong', '/recv/live.mjpg', '/recv/live.mjpg?k=',
                                  '/recv/live.mjpg?x=right-key'])
def test_the_preview_route_needs_the_session_key(server, path):
    conn, resp = get(server, path)
    assert resp.status == 403
    conn.close()


def test_the_preview_route_refuses_a_foreign_host(server):
    conn, resp = get(server, '/recv/live.mjpg?k=right-key', host_header='evil.example:%d' % server.port)
    assert resp.status == 403
    conn.close()


def test_without_a_receiver_the_route_is_forbidden():
    srv = host.UiServer(api=None).start()
    try:
        conn, resp = get(srv, '/recv/live.mjpg?k=anything')
        assert resp.status == 403
        conn.close()
    finally:
        srv.close()


def test_several_viewers_and_a_viewer_that_leaves_do_not_break_the_stream(server):
    first, r1 = get(server, '/recv/live.mjpg?k=right-key')
    second, r2 = get(server, '/recv/live.mjpg?k=right-key')
    assert read_part(r1)[1] == JPEG and read_part(r2)[1] == JPEG
    first.close()                                           # one viewer goes away
    for _ in range(3):
        assert read_part(r2)[1] == JPEG
    third, r3 = get(server, '/recv/live.mjpg?k=right-key')  # a reconnect
    assert read_part(r3)[1] == JPEG
    second.close()
    third.close()


def test_the_window_server_gets_the_desktop_receive_api():
    import gui.jsapi as js
    marker = FakeReceive()
    d = js.Desktop(js.HomeApi(), js.GogglesApi(), js.ReportApi(), js.Session(), receive=marker)
    srv = host.UiServer(api=d)
    try:
        assert srv.receive is marker
    finally:
        srv.httpd.server_close()
