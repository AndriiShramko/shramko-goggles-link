"""Terminal-event variations over an identical, positively delimited tail."""
import os, json, struct, sys
from pathlib import Path
root = Path(os.environ['GL_SIM_CTRL'])
(root/'pid').write_text(str(os.getpid()))
case = os.environ['CASE']
def line(s):
    with (root/'sent.jsonl').open('a') as h:
        print(s,file=h)
    print(s,file=sys.stderr,flush=True)
def event(e, **k):
    line(json.dumps(dict(event=e, **k)))
def put(b):
    sys.stdout.buffer.write(struct.pack('<I',len(b))+b)
    sys.stdout.buffer.flush()
raw=Path(os.environ['GL_SIM_FIXTURE']).read_bytes()
event('state',state='streaming')
for i in range(0,len(raw),4096):
    put(raw[i:i+4096])
put(bytes.fromhex('0000000109f0')+raw[:8])
stats=dict(units=12,accepted=12,bytes=len(raw)+14,dropped=0,protocol_dropped=0,
           refused_after_error=0,framing_skipped_bytes=0,framing_errors=0,stalls=0,
           write_timeouts=0,dropped_at_close=0,output_failed=False)
def end():
    event('ended',reason='duration',code=0)
if case=='prior_bad':
    event('stats',**stats)
event('state',state='stopped')
if case=='after':
    end()
if case=='less':
    stats.update(accepted=11)
if case=='over':
    stats.update(units=78,accepted=78)
if case=='type':
    stats.update(protocol_dropped='1')
if case=='stall':
    stats.update(stalls=1)
if case=='prior_bad':
    line('{"event":"stats","units":12,"protocol_dropped":1,')
elif case!='missing':
    event('stats',**stats)
if case!='after':
    end()
event('exit',code=0)
