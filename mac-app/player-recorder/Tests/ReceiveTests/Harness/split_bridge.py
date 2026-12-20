import os
from pathlib import Path
import re
import runpy
import sys
import time

simulation = runpy.run_path(os.environ['SIM_SOURCE'])
base = simulation['RealtimeSession']
bridge = simulation['bridge']

class SplitSession(base):
    def pump(self, timeout=0.05):
        if self.next_unit:
            time.sleep(min(timeout, 0.02))
            return
        raw = Path(os.environ['GL_SIM_FIXTURE']).read_bytes()
        starts = [match.start() for match in re.finditer(b'\x00\x00\x01[\x25\x45\x65\x21\x41\x61\x01]', raw)]
        end = (starts[24]+starts[25])//2 if os.environ['CASE']=='split' else len(raw)
        for offset in range(0, end, 4096):
            unit = raw[offset:min(offset+4096,end)]
            parts = [unit[pos:pos+256] for pos in range(0,len(unit),256)]
            for index, part in enumerate(parts):
                data = simulation['packet'](self.seq+8*index,index,len(parts),part)
                self.box[0](simulation['Datagram'](data))
            self.seq += len(parts)*8
            self.next_unit += 1
        self.log.write('complete units=%d bytes=%d source=%d\n' % (self.next_unit,end,len(raw)))

    def close(self):
        super().close()
        self.log.close()

simulation['sim_stack'].__globals__['RealtimeSession'] = SplitSession
assert bridge.build_usb_stack is simulation['sim_stack']
Path(os.environ['GL_SIM_CTRL'],'pid').write_text(str(os.getpid()))
sys.exit(bridge.main())
