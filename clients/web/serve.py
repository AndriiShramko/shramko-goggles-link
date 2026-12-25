# -*- coding: utf-8 -*-
"""serve.py — the PC half of the #284 network viewer: a tiny HTTP server that hands
the iPhone the viewer page and the HLS stream the PC is sharing.

This is deliberately NOT #280 (the PC-side liveview receive-and-share). It only serves
two things, and it never opens a USB connection or talks to the goggles (issue #284
"Safety"):

  * ``/``            -> ``index.html`` from this folder, the thin viewer the iPhone opens.
  * ``/stream/<f>``  -> a file from the ``--stream`` directory, the HLS folder (the
                        ``live.m3u8`` playlist and its ``.ts`` / ``.m4s`` segments) that
                        ffmpeg writes, or that #280 will write later.

Why a server of our own and not ``python -m http.server``: Safari only starts an HLS
playback when the playlist and the segments come back with the MPEG-TS media types
(``application/vnd.apple.mpegurl`` and ``video/MP2T``). The stock ``http.server`` guesses
from the suffix table and on a plain Windows/Python install serves ``.m3u8`` as
``application/octet-stream``, which Safari refuses. The map below pins those types.

Who can reach it. By default the server listens on ``127.0.0.1`` only, so nothing outside
this PC sees the stream. A phone on the Wi-Fi can reach it only after the person running
it asks for that with ``--lan``; then the stream is visible to EVERY device on the same
local network, and the server says so when it starts. It sends no
``Access-Control-Allow-Origin`` header: the viewer page comes from the same address as the
stream, so other web pages open in a browser on that network cannot read the stream.

Run it on the PC, next to the folder ffmpeg is writing::

    python clients/web/serve.py --stream <folder-with-live.m3u8> --lan

then open the ``http://<LAN address>:8080/`` it prints in Safari on the iPhone. The viewer
plays ``/stream/live.m3u8``; pass ``?src=`` to play a different playlist path on the same
server (the page refuses a playlist from any other host).
"""
from __future__ import annotations

import argparse
import http.server
import os
import socket
import urllib.parse

# The media types Safari needs to accept an HLS playlist and its segments. Everything
# else falls back to octet-stream; the viewer page itself is served as HTML.
_MIME = {
    ".html": "text/html; charset=utf-8",
    ".m3u8": "application/vnd.apple.mpegurl",
    ".ts": "video/MP2T",
    ".m4s": "video/iso.segment",
    ".m4v": "video/mp4",
    ".mp4": "video/mp4",
    ".js": "text/javascript",
    ".css": "text/css",
}

_DEFAULT_STREAM_PATH = "/stream/live.m3u8"

# Loopback by default; every interface only behind --lan (an explicit act of the person).
LOCAL_HOST = "127.0.0.1"
LAN_HOST = "0.0.0.0"  # noqa: S104 (bound only when the person passes --lan)


def _mime_for(path: str) -> str:
    return _MIME.get(os.path.splitext(path)[1].lower(), "application/octet-stream")


def _safe_join(root: str, *parts: str) -> str | None:
    """Join parts under root and reject anything that climbs out of it (.. tricks)."""
    full = os.path.normpath(os.path.join(root, *parts))
    root_n = os.path.normpath(root)
    if full != root_n and not full.startswith(root_n + os.sep):
        return None
    return full


def lan_addresses() -> list[str]:
    """The PC's IPv4 addresses a phone on the same network can open (no loopback).

    The first one is the address of the default route: a UDP ``connect`` only picks the
    outgoing interface, it sends no packet. The host name's addresses follow, so a PC on
    both cable and Wi-Fi lists both. Empty when the PC has no network.
    """
    found: list[str] = []
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 9))  # TEST-NET-1: never routed, nothing is sent
        found.append(probe.getsockname()[0])
    except OSError:
        pass
    finally:
        probe.close()
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
    except OSError:
        infos = []
    for info in infos:
        found.append(info[4][0])
    out: list[str] = []
    for addr in found:
        if addr.startswith("127.") or addr == LAN_HOST or addr in out:
            continue
        out.append(addr)
    return out


def allowed_hosts(port: int, lan: bool, lan_addrs: list[str] | None = None) -> set[str]:
    """Host header values the server answers (DNS-rebinding guard).

    Loopback names always; with ``lan`` also this PC's addresses the server prints.
    """
    names = ["127.0.0.1", "localhost", "[::1]"]
    if lan:
        names += lan_addresses() if lan_addrs is None else lan_addrs
    return {f"{n}:{port}".lower() for n in names}


def _handler_class(stream_dir: str, web_root: str, lan: bool = False):
    """Build the request handler bound to the HLS folder and the viewer folder.

    A factory (rather than instance state) because ``BaseHTTPRequestHandler`` is
    instantiated by the server once per request and its ``__init__`` signature is fixed.
    """

    class ViewerHandler(http.server.BaseHTTPRequestHandler):
        server_version = "ShramkoGogglesLinkViewer/1.0"

        def do_GET(self) -> None:  # noqa: N802 (http.server naming)
            # A page on another site can point its own name at this PC (DNS rebinding) and
            # then read the stream as "same origin"; its Host header gives it away.
            host = (self.headers.get("Host") or "").strip().lower()
            if host not in allowed_hosts(self.server.server_address[1], lan):
                self.send_error(403, "unexpected Host header")
                return
            route = urllib.parse.urlparse(self.path).path
            if route in ("/", "/index.html"):
                self._send_file(os.path.join(web_root, "index.html"))
                return
            if route.startswith("/stream/"):
                rel = urllib.parse.unquote(route[len("/stream/"):])
                full = _safe_join(stream_dir, *rel.split("/")) if rel else None
                if full is None or not os.path.isfile(full):
                    self.send_error(404, "not in the stream folder")
                    return
                self._send_file(full)
                return
            self.send_error(404, "the viewer serves / and /stream/ only")

        def _send_file(self, path: str) -> None:
            try:
                with open(path, "rb") as fh:
                    body = fh.read()
            except OSError:
                self.send_error(404, "no such file")
                return
            self.send_response(200)
            self.send_header("Content-Type", _mime_for(path))
            # A live playlist must not be cached, or the iPhone keeps asking for a stale
            # window of segments; the segments themselves are immutable per name.
            # index.html changes with the program, so it is revalidated like the playlist.
            fresh = path.endswith((".m3u8", "index.html"))
            self.send_header("Cache-Control", "no-cache" if fresh else "public, max-age=3600")
            self.send_header("Content-Length", str(len(body)))
            # No Access-Control-Allow-Origin: the page and the stream share one origin,
            # and a wildcard would let any page in a browser on the network read it.
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt: str, *args) -> None:  # keep the console quiet
            pass

    return ViewerHandler


class _ViewerHTTPServer(http.server.ThreadingHTTPServer):
    # Python's HTTPServer sets allow_reuse_address = True (SO_REUSEADDR).
    # On Windows that lets a second process silently bind the same port.
    allow_reuse_address = (os.name != 'nt')


def make_server(stream_dir: str, web_root: str, host: str = LOCAL_HOST, port: int = 0, lan: bool = False):
    """Return a non-running ``ThreadingHTTPServer`` for the viewer + the HLS folder.

    Threaded because Safari asks for the playlist and several segments at once, and one
    stalled client must not hold the others. ``port=0`` lets the OS pick a free port (the
    tests use this); the real port is then ``server.server_address[1]``. Call
    ``serve_forever()`` on it from a thread to run it.
    """
    return _ViewerHTTPServer((host, port), _handler_class(stream_dir, web_root, lan))


def main(argv: list[str] | None = None) -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description="Serve the #284 network viewer and its HLS stream folder.")
    ap.add_argument("--stream", required=True, help="the folder holding live.m3u8 and its segments")
    ap.add_argument(
        "--lan",
        action="store_true",
        help="let other devices on the local network (the phone) open it; without this "
        "the server listens on 127.0.0.1 only. The stream is then visible to the whole network.",
    )
    ap.add_argument("--port", type=int, default=8080, help="port (default 8080)")
    args = ap.parse_args(argv)

    stream_dir = os.path.abspath(args.stream)
    if not os.path.isfile(os.path.join(stream_dir, "live.m3u8")):
        print(f"warning: no live.m3u8 in {stream_dir} yet - start ffmpeg first; the viewer will wait.")

    if not (1 <= args.port <= 65535):
        print(f"Cannot start viewer: port {args.port} is out of range (1-65535). Try --port with another number.")
        return 1

    host = LAN_HOST if args.lan else LOCAL_HOST
    try:
        httpd = make_server(stream_dir, here, host, args.port, args.lan)
    except (OSError, OverflowError):
        print(f"Cannot start viewer: port {args.port} is already in use. Try --port with another number.")
        return 1
    port = httpd.server_address[1]
    if args.lan:
        addrs = lan_addresses()
        print("WARNING: --lan is on. Every device on this local network can open the viewer and watch")
        print("the stream until you stop the server. Use it only on a network you trust.")
        if addrs:
            for addr in addrs:
                print(f"Open http://{addr}:{port}/ in Safari on a phone on the same Wi-Fi.")
        else:
            print(f"No network address found; on the phone open http://<this PC's IPv4 from ipconfig>:{port}/")
    else:
        print(f"Serving the viewer on http://{LOCAL_HOST}:{port}/ for this PC only "
              f"(stream at {_DEFAULT_STREAM_PATH}).")
        print("A phone cannot reach this address; run again with --lan to share it on the local network.")
    print("Ctrl+C to stop.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
