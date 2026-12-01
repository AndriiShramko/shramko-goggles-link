"""Fake adb for tests: answers shell commands from a model of the goggles, records every call.

Never starts adb and never touches a device. Used in place of deploy_goggles3.Adb.

Model:
  mem       {physical address: byte} read/written by `busybox devmem ADDR 8|32 [VALUE]`
  props     {name: value} returned by `getprop`
  dump      bytes returned by `exec-out busybox dd if=/dev/mem ...` (structural search input)
  stuck     set of addresses whose byte writes are ignored (read-back mismatch)
  enforcing True until the enforcing byte of `selinux_addr` reads 0
  files     {remote path: sha256} set by `push` (local file read), answered by `sha256sum`,
            moved by `mv -f A B`, dropped by `rm -f A`
  corrupt   set of local file names whose pushed copy gets a wrong hash
"""
import hashlib
import re
from pathlib import Path


class FakeAdb:
    def __init__(self, mem=None, props=None, dump=b'', stuck=(), selinux_addr=None, handlers=None,
                 files=None, corrupt=()):
        self.files = dict(files or {})
        self.corrupt = set(corrupt)
        self.mem = dict(mem or {})
        self.props = dict(props or {})
        self.dump = dump
        self.stuck = set(stuck)
        self.selinux_addr = selinux_addr
        self.handlers = list(handlers or [])   # [(regex, callable(match) -> str)] tried first
        self.calls = []                        # every shell / exec_out / push / forward, in order
        self.serial = 'FAKE'

    # -- what tests look at --------------------------------------------------------------
    def devmem_writes(self):
        return [c for c in self.calls if re.search(r'busybox devmem 0x[0-9A-Fa-f]+ \d+ 0x', c)]

    # -- model ---------------------------------------------------------------------------
    def _word(self, addr, width):
        n = width // 8
        return sum(self.mem.get(addr + i, 0) << (8 * i) for i in range(n))

    def _enforcing(self):
        if self.selinux_addr is None:
            return True
        return self.mem.get(self.selinux_addr + 1, 1) != 0

    def _devmem(self, m):
        addr, width, value = int(m.group(1), 16), int(m.group(2)), m.group(3)
        if value is None:
            if addr not in self.mem:
                return ''
            return f'0x{self._word(addr, width):0{width // 4}X}\n'
        if addr not in self.stuck:
            v = int(value, 16)
            for i in range(width // 8):
                self.mem[addr + i] = (v >> (8 * i)) & 0xFF
        return ''

    # -- Adb interface -------------------------------------------------------------------
    def shell(self, cmd, check=False, timeout=60):
        self.calls.append(cmd)
        for rx, fn in self.handlers:
            m = re.search(rx, cmd)
            if m:
                return fn(m)
        m = re.search(r'busybox devmem (0x[0-9A-Fa-f]+) (8|16|32)(?: (0x[0-9A-Fa-f]+))?', cmd)
        if m:
            return self._devmem(m)
        m = re.match(r'sha256sum (\S+)', cmd)
        if m:
            h = self.files.get(m.group(1))
            return f'{h}  {m.group(1)}\n' if h else ''
        m = re.match(r'mv -f (\S+) (\S+)$', cmd)
        if m and m.group(1) in self.files:
            self.files[m.group(2)] = self.files.pop(m.group(1))
            return ''
        m = re.match(r'rm -f (\S+)$', cmd)
        if m:
            self.files.pop(m.group(1), None)
            return ''
        if cmd.startswith('getenforce'):
            return 'Enforcing\n1\n' if self._enforcing() else 'Permissive\n0\n'
        if cmd.startswith('getprop'):
            parts = cmd.split()
            if len(parts) > 1 and not parts[1].startswith('2>'):
                return self.props.get(parts[1], '') + '\n'
            return ''.join(f'[{k}]: [{v}]\n' for k, v in self.props.items())
        return ''

    def exec_out(self, cmd, timeout=120):
        self.calls.append('exec-out ' + cmd)
        if 'if=/dev/mem' in cmd:
            return self.dump
        return b''

    def push(self, local, remote):
        self.calls.append(f'push {local} {remote}')
        data = Path(local).read_bytes()
        if Path(local).name in self.corrupt:
            data += b'\0'
        self.files[remote] = hashlib.sha256(data).hexdigest()

    def forward(self, port):
        self.calls.append(f'forward {port}')

    def find_goggles(self):
        return self.serial

    def online(self):
        return True
