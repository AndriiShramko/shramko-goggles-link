#!/usr/bin/env python3
"""TCP dual-listener relay for eyepiece_bridge -R (adb reverse) and eyepiece_pc.py.

On DJI Goggles N3 under Enforcing SELinux, inbound tcp:42420 via adb forward
and RNDIS can fail/timeout, while `adb reverse tcp:19000 tcp:19000` with
`eyepiece_bridge -R -p 19000` connects out reliably to 127.0.0.1:19000 on PC.

Usage:
    adb reverse tcp:19000 tcp:19000
    python eyepiece-pc/reverse_relay.py --dev-port 19000 --pc-port 19001
    adb shell "stop dji_glasses; /data/local/tmp/eyepiece_bridge -R -p 19000 -H -K -D sw -O plane:1 -M -1; start dji_glasses"
    python eyepiece-pc/eyepiece_pc.py --host 127.0.0.1 --port 19001 --source desktop --encoder libx264 --x264-threads 4 --fps 50
"""

from __future__ import annotations

import argparse
import pathlib
import socket
import threading
import time


def _bind_listener(port: int) -> socket.socket:
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(('127.0.0.1', port))
    srv.listen(1)
    return srv


def _pipe(name: str, src: socket.socket, dst: socket.socket, log_fn) -> None:
    tot = 0
    try:
        while True:
            data = src.recv(65536)
            if not data:
                log_fn(f'{name}: EOF total={tot}')
                break
            tot += len(data)
            dst.sendall(data)
    except OSError as exc:
        log_fn(f'{name}: ERR {exc} total={tot}')
    finally:
        try:
            dst.shutdown(socket.SHUT_WR)
        except OSError:
            pass


def start_relay(dev_port: int, pc_port: int, log_fn=print, ready_file=None):
    """Bind both listeners now (raises OSError if a port is taken), then accept and pipe in a daemon thread.

    Returns (serve_thread, dev_listener, pc_listener). Both listeners are bound when this returns, so the
    bridge's -R connect-out and the sender's connect both find them ready - the caller does not have to race
    the bind. Closing the two listener sockets ends the relay; the serve thread is a daemon, so it never
    holds the process open."""
    s_dev = _bind_listener(dev_port)
    s_pc = _bind_listener(pc_port)
    log_fn(f'LISTENING dev=127.0.0.1:{dev_port} pc=127.0.0.1:{pc_port}')

    def _serve():
        c_dev = c_pc = None
        try:
            c_dev, addr_d = s_dev.accept()
            c_dev.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            log_fn(f'DEV_CONNECTED {addr_d}')
            if ready_file is not None:
                ready_file.write_text('1', encoding='utf-8')
            c_pc, addr_p = s_pc.accept()
            c_pc.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            log_fn(f'PC_CONNECTED {addr_p}')
            t1 = threading.Thread(target=_pipe, args=('DEV->PC', c_dev, c_pc, log_fn), daemon=True)
            t2 = threading.Thread(target=_pipe, args=('PC->DEV', c_pc, c_dev, log_fn), daemon=True)
            t1.start()
            t2.start()
            t1.join()
            t2.join()
            log_fn('RELAY_DONE')
        except OSError as exc:
            log_fn(f'RELAY_ERR {exc}')
        finally:
            for sock in (c_dev, c_pc):
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass

    t = threading.Thread(target=_serve, daemon=True)
    t.start()
    return t, s_dev, s_pc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description='Dual-listener TCP relay for eyepiece_bridge -R <-> eyepiece_pc.py')
    ap.add_argument('--dev-port', type=int, default=19000, help='Port where adb reverse connects (default: 19000)')
    ap.add_argument('--pc-port', type=int, default=19001, help='Port where eyepiece_pc.py connects (default: 19001)')
    ap.add_argument('--ready-file', type=pathlib.Path, default=None, help='Optional file created once bridge connects')
    ap.add_argument('--log-file', type=pathlib.Path, default=None, help='Optional log file path')
    args = ap.parse_args(argv)

    t0 = time.monotonic()
    lock = threading.Lock()

    def log(msg: str) -> None:
        line = f'[+{time.monotonic() - t0:5.2f}s] {msg}'
        with lock:
            print(line, flush=True)
            if args.log_file is not None:
                with args.log_file.open('a', encoding='utf-8') as f:
                    f.write(line + '\n')

    serve, s_dev, s_pc = start_relay(args.dev_port, args.pc_port, log_fn=log, ready_file=args.ready_file)
    try:
        serve.join()
    except KeyboardInterrupt:
        pass
    finally:
        for sock in (s_dev, s_pc):
            try:
                sock.close()
            except OSError:
                pass
    return 0


if __name__ == '__main__':
    raise SystemExit(main())