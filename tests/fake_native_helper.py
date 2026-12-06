"""Stand-in for windows-native/sgl-capture-win in sender tests: SGLF records on stdout, commands on stdin.

    python fake_native_helper.py LOG [--fps 100] [--ref-every N] [--pan PPD] [--keyint N] ...

Writes one picture per 1/fps (an IDR first and every --keyint, P pictures between, every --ref-every-th
of them a reference), each with the record time on the perf_counter clock as the real helper does, and
in pan mode an SGLV record with the newest `pose` before each picture. Obeys `budget N` / `budget off`,
`idr` (the next picture is an IDR) and `quit`; exits when stdin closes. Every command line it got goes
to LOG, one per line, with the number of pictures written so far.
"""
import struct
import sys
import threading
import time

HDR = struct.Struct('<4sIBQ')
AUD = b'\x00\x00\x00\x01\x09\xf0'
SPS = b'\x00\x00\x00\x01\x67\x64\x00\x28'
PPS = b'\x00\x00\x00\x01\x68\xee\x3c\x80'


def opt(name, default, cast=int):
    a = sys.argv
    return cast(a[a.index(name) + 1]) if name in a else default


def main():
    log_path = sys.argv[1]
    fps = opt('--fps', 100)
    ref_every = opt('--ref-every', 1)
    keyint = opt('--keyint', 0)
    pan = opt('--pan', 0.0, float)
    control = '--control' in sys.argv
    state = {'budget': None, 'idr': True, 'quit': False, 'pose': None, 'written': 0}
    lock = threading.Lock()
    log = open(log_path, 'a', buffering=1)

    def reader():
        for raw in sys.stdin:
            line = raw.strip()
            with lock:
                log.write('%d %s\n' % (state['written'], line))
                parts = line.split()
                if not parts:
                    continue
                if parts[0] == 'budget':
                    state['budget'] = None if parts[1] == 'off' else int(parts[1])
                elif parts[0] == 'idr':
                    state['idr'] = True
                elif parts[0] == 'pose':
                    state['pose'] = (float(parts[1]), float(parts[2]))
                elif parts[0] == 'quit':
                    state['quit'] = True
        with lock:
            state['quit'] = True
    if control:
        threading.Thread(target=reader, daemon=True).start()
    out = sys.stdout.buffer
    since_idr = 0
    n = 0
    period = 1.0 / fps
    t_next = time.perf_counter()
    while True:
        with lock:
            if state['quit']:
                break
            budget = state['budget']
            can = budget is None or state['written'] < budget
            idr = state['idr'] or (keyint and since_idr >= keyint)
            pose = state['pose']
        now = time.perf_counter()
        if not can or now < t_next:
            time.sleep(0.0005)
            continue
        t_next = max(t_next + period, now - period)
        ref = idr or ref_every <= 1 or since_idr % ref_every == 0
        if idr:
            au = AUD + SPS + PPS + b'\x00\x00\x00\x01\x65\x88' + bytes([n & 0xff]) * 40
            since_idr = 1
        else:
            au = AUD + b'\x00\x00\x00\x01' + (b'\x41' if ref else b'\x01') + b'\x9a' + bytes([n & 0xff]) * 20
            since_idr += 1
        t_us = int(time.perf_counter() * 1e6)
        try:
            if pan and pose is not None:
                out.write(HDR.pack(b'SGLV', 16, 0, t_us) + struct.pack('<4f', pose[0], pose[1], pan, pan))
            out.write(HDR.pack(b'SGLF', len(au), (1 if idr else 0) | (0 if ref else 2), t_us) + au)
            out.flush()
        except OSError:
            break
        n += 1
        with lock:
            state['written'] += 1
            if idr:
                state['idr'] = False
    sys.stderr.write('RESULT out %d pictures\n' % n)


if __name__ == '__main__':
    main()
