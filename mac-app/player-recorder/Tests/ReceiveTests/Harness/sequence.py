import os,struct,sys,json,time
from pathlib import Path
root=Path(__file__).parent
case=(root/'case').read_text()
raw=(root/'raw').read_bytes()
n=0
def put(data):
    global n
    sys.stdout.buffer.write(struct.pack('<I',len(data))+data)
    sys.stdout.buffer.flush()
    n+=1
def send(data):
    for i in range(0,len(data),4096): put(data[i:i+4096])
def emit(e,**kw):
    print(json.dumps(dict(event=e,**kw)),file=sys.stderr,flush=True)
def stats():
    emit('stats',units=n,accepted=n,dropped=0,protocol_dropped=0,refused_after_error=0,framing_skipped_bytes=0,framing_errors=0,stalls=0)
def wait(marker):
    until=time.monotonic()+18
    while not (root/marker).exists() and time.monotonic()<until: time.sleep(.005)
emit('state',state='streaming')
if case=='recovery':
    send(raw[:23990])
    stats()
    (root/'sent').touch()
    wait('go')
    send((raw*10)[23990:])
    stats()
    wait('done')
    send((root/'g_missing_reference').read_bytes()+(root/'b_mid_gop_no_idr').read_bytes()*8)
else:
    for i in range(0,8192,4096):
        put(raw[i:i+4096])
        time.sleep(.25)
    stats()
    for i in range(8192,len(raw),128): put(raw[i:i+128])
    if case=='shedAnchored':
        time.sleep(.3)
        for i in range(0,len(raw),4096):
            put(raw[i:i+4096])
            time.sleep(.025)
stats()
emit('ended',reason='duration',code=0)
