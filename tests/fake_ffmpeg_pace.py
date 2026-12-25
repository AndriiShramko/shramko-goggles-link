"""Stand-in for ffmpeg with a ddagrab graph (lane 187-capture-rate): one H.264-shaped picture per token on stdin when the
graph reads tokens; else what ddagrab does by itself at 100 asked on Windows: a picture every 15.625 ms (64 a second).
With `-f null` it is the test run: it ends with 0 after six tokens, or with 1 when PACE_REFUSE is in the graph."""
import sys
import time

KEY = b'\x00\x00\x00\x01\x09\x10' + b'\x00\x00\x00\x01\x65' + b'\x88' * 200
P = b'\x00\x00\x00\x01\x09\x30' + b'\x00\x00\x00\x01\x41' + b'\x9a' * 60
TOKEN = 4096


def tokens():
    while True:
        got = b''
        while len(got) < TOKEN:
            data = sys.stdin.buffer.raw.read(TOKEN - len(got))
            if not data:
                return
            got += data
        yield


def main():
    argv = sys.argv[1:]
    graph = argv[argv.index('-filter_complex') + 1]
    if 'null' in argv:
        if 'PACE_REFUSE' in graph:
            sys.stderr.write('Error configuring filter graph: Function not implemented\n')
            return 1
        source = tokens()
        for _ in range(6):
            next(source)
        return 0
    out, n, t0 = sys.stdout.buffer, 0, time.perf_counter()
    if 'movie=' in graph:
        for _ in tokens():
            out.write(P if n % 50 else KEY)
            out.flush()
            n += 1
        return 0
    while True:
        out.write(P if n % 50 else KEY)
        out.flush()
        n += 1
        time.sleep(max(0.0, t0 + n / 64.0 - time.perf_counter()))


if __name__ == '__main__':
    sys.exit(main())
