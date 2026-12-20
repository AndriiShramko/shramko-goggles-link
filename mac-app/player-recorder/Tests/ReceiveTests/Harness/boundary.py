import json
import os
from pathlib import Path
import re
import signal
import struct
import sys
import time

root = Path(__file__).parent
name = (root / 'case').read_text()
raw = (root / 'raw').read_bytes()
starts = [match.start() for match in re.finditer(b'\x00\x00\x01[\x25\x45\x65\x21\x41\x61\x01]', raw)]
middle = (starts[24] + starts[25]) // 2
cuts = {'startcode': starts[23]+2, 'boundary': starts[23]-1, 'multinal': len(raw)+12}
cut = cuts.get(name, middle)
chunk = {'startcode': 997, 'boundary': 2048, 'multinal': 1559}.get(name, 4096)
count = 0
stopped = []

def emit(event, **fields):
    print(json.dumps(dict(event=event, **fields)), file=sys.stderr, flush=True)

def report(loss=0):
    emit('stats', units=count, accepted=count, dropped=loss, protocol_dropped=0,
         refused_after_error=0, framing_skipped_bytes=0, framing_errors=0, stalls=0)

def send(data):
    global count
    for offset in range(0, len(data), chunk):
        part = data[offset:offset+chunk]
        sys.stdout.buffer.write(struct.pack('<I', len(part))+part)
        sys.stdout.buffer.flush()
        count += 1

def wait(marker):
    deadline = time.monotonic()+25
    while not (root / marker).exists() and not stopped and time.monotonic()<deadline:
        time.sleep(0.005)

signal.signal(signal.SIGINT, lambda *args: stopped.append(True))
whole = name in ['whole','death','onlyEnd','stale','badStats','wholePartial','bothStops','badFrame','prefix']
emit('state', state='streaming')
if whole:
    (root/'whole').touch()
    if name == 'stale':
        report()
    send(raw[:middle] if name in ['wholePartial','bothStops'] else raw)
    (root/'sent').touch()
    wait('stop')
    if name == 'death':
        signal.signal(signal.SIGINT, signal.SIG_DFL)
        os.kill(os.getpid(), signal.SIGINT)
    if name == 'badFrame':
        sys.stdout.buffer.write(struct.pack('<I', 128)+b'short')
        sys.stdout.buffer.flush()
    if name == 'badStats':
        print('{"event":"stats","dropped":1,', file=sys.stderr, flush=True)
    elif name not in ['onlyEnd','stale']:
        report()
    if name == 'prefix':
        emit('error', code='transport_failure', text='offline fixture')
        emit('ended', reason='transport_failure', code=1)
        sys.exit(1)
    emit('ended', reason='stop_requested', code=0)
else:
    stream = raw*10
    send(stream[:cut])
    report(int(name == 'early'))
    (root/'sent').touch()
    wait('go')
    send(stream[cut:len(raw)*2])
    if name == 'overlap':
        report(1)
    if name in ['late','uncovered','post','postFailure']:
        wait('report')
    loss = int(name in ['early','late','overlap'])
    if name != 'uncovered':
        send(stream[len(raw)*2:])
        report(loss)
    wait('done')
    if name in ['post','postFailure']:
        send(raw)
        loss = 1
    report(loss)
    if name == 'postFailure':
        emit('error', code='transport_failure', text='after verified clip')
        emit('ended', reason='transport_failure', code=1)
        sys.exit(1)
    emit('ended', reason='duration', code=0)
