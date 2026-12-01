"""Deploy the Eyepiece receiver to a rooted DJI Goggles 3 and stream the PC screen.

Assumes ADB root is already enabled (see goggles_usb.enable()). Ports toolya's
natartos install flow (grom-labs/toolya cli/src/natartos.rs, selinux.rs, AGPL-3.0):
SELinux permissive via devmem, remount /vendor rw, push loader + mods + bridge,
enable mods, inject the loader into dji_glasses, start the bridge, adb forward.

Then runs ../eyepiece-pc/eyepiece_pc.py so the monitor appears in the goggles.

Verified live 2026-11-28 on DJI Goggles 3 fw 01.00.1400: ~100 fps, head tracking.
"""
import argparse
import hashlib
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
# In the dev tree, put the orchestrator and sender dirs on sys.path so the
# imports below (and in-process eyepiece_pc) resolve. Frozen builds find these
# as bundled top-level modules regardless of sys.path.
for _p in (str(HERE), str(REPO / 'eyepiece-pc')):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from _paths import resource_path, bundled_exe  # noqa: E402
import notices

DIST = Path(resource_path('goggles-mods/dist'))
SENDER = REPO / 'eyepiece-pc' / 'eyepiece_pc.py'  # dev reference; frozen calls run() in-process

# Physical address of the kernel's selinux_state per firmware build; the enforcing byte is at +1.
# 01.00.1400: verified live 2026-11-28/29 (table address and the structural search agree).
KNOWN_BUILDS = {'01.00.1400': 0x17b6648}
# Second address of the toolya table (core/src/contract.rs, toolya 0.0.1): neither its git log nor
# ours names the build it belongs to. Table, unverified: it is reported, never written.
UNVERIFIED_ADDRS = [0x17e6888]
# 4 bytes at selinux_state read as a 32-bit word: disabled=0, enforcing=1/0, checkreqprot=0, initialized=1.
SELINUX_ENFORCING = 0x01000100
SELINUX_PERMISSIVE = 0x01000000
# What this process did to SELinux; stage 7 restores enforcing only from here. 'blocked' is set after
# a read-back mismatch: from then on this process never writes /dev/mem again.
SESSION = {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False}
EP_PORT = 42420
MODS = ['hook_overlay.so', 'hook_menu.so', 'mod_zuim_eyepiece.so']
BRIDGE_REMOTE = '/vendor/natartos/apps/eyepiece/eyepiece_bridge'


NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
# No mDNS discovery: without it adb opens no network socket, so Windows Firewall has nothing to ask about.
ADB_ENV = dict(os.environ, ADB_MDNS='0')


def find_adb(explicit=None):
    for c in [explicit, os.environ.get('SHRAMKO_ADB'), bundled_exe('adb.exe'),
              r'C:\dev\_tools\platform-tools\adb.exe', 'adb']:
        if not c:
            continue
        try:
            subprocess.run([c, 'version'], capture_output=True, check=True, env=ADB_ENV, creationflags=NO_WINDOW)
            return c
        except (OSError, subprocess.CalledProcessError):
            continue
    raise SystemExit('adb not found; set SHRAMKO_ADB or install platform-tools')


class Adb:
    """adb pinned to the goggles, so a phone with USB debugging on the same PC does not confuse it."""

    def __init__(self, adb, serial=None):
        self.adb = adb
        self.serial = serial

    def _run(self, args, timeout=60, targeted=True):
        cmd = [self.adb] + (['-s', self.serial] if targeted and self.serial else []) + list(args)
        try:
            return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace',
                                  timeout=timeout, env=ADB_ENV, creationflags=NO_WINDOW)
        except subprocess.TimeoutExpired:
            return subprocess.CompletedProcess(cmd, 124, '', 'adb timed out after %d s' % timeout)

    def shell(self, cmd, check=False, timeout=60):
        r = self._run(['shell', cmd], timeout=timeout)
        if check and r.returncode:
            raise RuntimeError('adb shell failed: %s\n%s' % (cmd, r.stderr))
        return (r.stdout or '') + (r.stderr or '')

    def push(self, local, remote):
        # local must be a native Windows path; remote stays literal
        r = self._run(['push', str(local), remote], timeout=120)
        if r.returncode:
            raise RuntimeError('push %s -> %s failed: %s' % (local, remote, r.stderr))

    def forward(self, port):
        r = self._run(['forward', 'tcp:%d' % port, 'tcp:%d' % port])
        if r.returncode:
            raise RuntimeError('adb forward failed: %s' % (r.stderr or r.stdout))

    def devices(self):
        """[(serial, state, description)] as adb sees them now."""
        out = self._run(['devices', '-l'], timeout=30, targeted=False).stdout or ''
        rows = []
        for ln in out.splitlines()[1:]:
            parts = ln.split()
            if len(parts) >= 2:
                rows.append((parts[0], parts[1], ' '.join(parts[2:])))
        return rows

    def find_goggles(self):
        """Serial of the goggles in service mode, or None. Remembers it for the next commands."""
        ready = [(s, d) for s, st, d in self.devices() if st == 'device']
        for s, d in ready:
            low = d.lower()
            if 'zv90' in low or 'e3t' in low or 'dji' in low:
                self.serial = s
                return s
        for s, _d in ready:       # description did not say: ask the device itself
            r = subprocess.run([self.adb, '-s', s, 'shell', 'pidof dji_glasses'], capture_output=True, text=True,
                               env=ADB_ENV, creationflags=NO_WINDOW)
            if (r.stdout or '').strip():
                self.serial = s
                return s
        return None

    def online(self):
        return bool(self.find_goggles())

    def exec_out(self, cmd, timeout=120):
        """Raw bytes of a shell command's output (adb exec-out does no line-ending translation)."""
        full = [self.adb] + (['-s', self.serial] if self.serial else []) + ['exec-out', cmd]
        try:
            return subprocess.run(full, capture_output=True, timeout=timeout, env=ADB_ENV,
                                  creationflags=NO_WINDOW).stdout or b''
        except subprocess.TimeoutExpired:
            return b''

    def kill_server(self):
        self._run(['kill-server'], timeout=20, targeted=False)


def _selinux_is_permissive(adb):
    out = adb.shell('getenforce 2>/dev/null; cat /sys/fs/selinux/enforce 2>/dev/null')
    return 'permissive' in out.lower() or out.strip().endswith('0')


def find_selinux_state(adb):
    """Physical address of the kernel's selinux_state, found by its shape. None unless exactly one fits."""
    found = selinux_candidates(adb)
    return found[0] if len(found) == 1 else None


def selinux_candidates(adb):
    """Every physical address that has the shape of the kernel's selinux_state (list, maybe empty).

    For firmware not in KNOWN_BUILDS. Read-only: the kernel data area named in
    /proc/iomem is copied out and searched for the one place that looks like
        bool disabled=0, enforcing, checkreqprot, initialized=1, policycap[...], (padding), *avc, *ss
    with two distinct kernel pointers. On fw 01.00.1400 this finds 0x17b6648 and nothing else
    (checked 2026-11-29), the same address the table has.
    """
    import re
    import struct
    m = re.search(r'([0-9a-fA-F]+)-([0-9a-fA-F]+)\s*:\s*Kernel data', adb.shell('cat /proc/iomem'))
    if m:
        start = int(m.group(1), 16) & ~0xFFF
        end = (int(m.group(2), 16) + 0x1000) & ~0xFFF
    else:
        # While SELinux is still enforcing /proc/iomem is not readable (seen live 2026-11-29), so
        # take the low memory where this chip's kernel image sits. The read may stop early at a
        # reserved area; what was read before that is still searched.
        start, end = 0x00080000, 0x02000000
    if not 0 < end - start <= (64 << 20) or start == 0:
        return []
    data = adb.exec_out('busybox dd if=/dev/mem bs=4096 skip=%d count=%d 2>/dev/null'
                        % (start // 4096, (end - start) // 4096))
    if len(data) < (4 << 20):
        return []

    def kernel_pointer(v):
        return (v >> 48) == 0xFFFF and (v & 7) == 0 and v < 0xFFFFFFFFFFFFF000

    found = []
    for off in range(0, len(data) - 64, 4):
        b = data[off:off + 4]
        if b[0] != 0 or b[1] != 1 or b[2] not in (0, 1) or b[3] != 1:      # enforcing=1, initialized=1
            continue
        for ncap in range(4, 13):
            if any(c not in (0, 1) for c in data[off + 4:off + 4 + ncap]):
                break
            p = (off + 4 + ncap + 7) & ~7
            if any(data[off + 4 + ncap:p]):
                continue
            avc, ss = struct.unpack_from('<QQ', data, p)
            if kernel_pointer(avc) and kernel_pointer(ss) and avc != ss:
                found.append(start + off)
                break
    return found


class SelinuxWriteMismatch(Exception):
    """The one /dev/mem write did not read back. Not a RuntimeError: callers must not retry."""


def firmware_of(adb):
    """Firmware version like '01.00.1400' from getprop, or None. Read-only.

    Which property carries it on the Goggles 3 is not verified live (no live runs in lanes): any
    property whose name has 'version' and whose value looks like NN.NN.NNNN is taken.
    """
    import re
    for ln in adb.shell('getprop 2>/dev/null', timeout=20).splitlines():
        m = re.match(r'\s*\[([^\]]*)\]:\s*\[([^\]]*)\]', ln)
        if m and 'version' in m.group(1) and re.fullmatch(r'\d{2}\.\d{2}\.\d{4}', m.group(2).strip()):
            return m.group(2).strip()
    return None


def _devmem_read(adb, addr, width):
    """Value read by busybox devmem at a physical address (width 8 or 32), or None. Read-only."""
    out = adb.shell(f'busybox devmem 0x{addr:X} {width} 2>/dev/null').strip()
    try:
        return int(out.split()[-1], 16)
    except (IndexError, ValueError):
        return None


def _report_line(rep):
    return ', '.join(f'{k}={v}' for k, v in rep.items() if v is not None)


def _hex(v, width=0):
    return 'unreadable' if v is None else f'0x{v:0{width}X}'


def _refuse(rep, log, why):
    log(f'      SELinux not touched: {why}')
    log('SELinux report (nothing written): ' + _report_line(rep))


def scan_report(adb, log=print):
    """Read-only SELinux report for volunteers (--scan-report): never writes. Returns the dict."""
    fw = firmware_of(adb)
    found = selinux_candidates(adb)
    rep = {'firmware': fw or 'unknown', 'table': _hex(KNOWN_BUILDS[fw]) if fw in KNOWN_BUILDS else 'none',
           'matches': len(found), 'candidates': ' '.join(_hex(a) for a in found) or 'none'}
    for a in sorted(set(found) | set(KNOWN_BUILDS.values()) | set(UNVERIFIED_ADDRS)):
        rep['read_' + _hex(a)] = _hex(_devmem_read(adb, a, 32), 8)
    log('SELinux scan report (read-only): ' + _report_line(rep))
    return rep


def selinux_permissive(adb, wait_s=30.0, log=print, firmware=None):
    """Clear selinux_state.enforcing through /dev/mem, then wait until the kernel sees it.

    The write goes through an uncached /dev/mem mapping while the kernel reads its own cached copy,
    so getenforce can still say Enforcing right after a successful write. Seen live 2026-11-29 on a
    freshly booted Goggles 3: the old one-shot check failed although the byte was already 0, and the
    goggles reported Permissive minutes later. So: check first, write once, then poll, touching a
    few MB of memory between polls so the stale cache line gets evicted.

    Device-safety rule 4: the address comes from KNOWN_BUILDS for this firmware, else the structural
    search must give exactly one match (SHRAMKO_SELINUX_SCAN=1 forces the search). In both cases the
    4 bytes at the address are read right before the write and must be SELINUX_ENFORCING (or
    SELINUX_PERMISSIVE: then nothing is written); else refuse with zero writes. Then exactly one
    single-byte write and a read-back. A read-back mismatch raises SelinuxWriteMismatch and blocks
    every later write in this process. Every refusal logs a read-only report (_refuse).
    """
    if _selinux_is_permissive(adb):
        return True
    if SESSION['blocked']:
        raise SelinuxWriteMismatch('an earlier SELinux write in this session did not read back; '
                                   'no further writes. Power the goggles off and on.')
    fw = firmware if firmware is not None else firmware_of(adb)
    rep = {'firmware': fw or 'unknown', 'source': None, 'matches': None, 'address': None, 'read': None}
    addr = None if os.environ.get('SHRAMKO_SELINUX_SCAN') else KNOWN_BUILDS.get(fw)
    if addr is not None:
        rep['source'] = 'table'
    else:
        found = selinux_candidates(adb)
        rep['source'], rep['matches'] = 'search', len(found)
        rep['candidates'] = ' '.join(_hex(a) for a in found)
        if len(found) != 1:
            _refuse(rep, log, f'the search found {len(found)} places that look like the SELinux state, '
                    'need exactly one')
            return False
        addr = found[0]
    rep['address'] = _hex(addr)
    word = _devmem_read(adb, addr, 32)
    rep['read'] = _hex(word, 8)
    if word == SELINUX_PERMISSIVE:
        log(f'      SELinux state at {_hex(addr)} already reads permissive; nothing written')
    elif word != SELINUX_ENFORCING:
        _refuse(rep, log, 'the bytes at the SELinux address are not the expected ones')
        return False
    else:
        log(f'      SELinux state at {_hex(addr)} ({rep["source"]}, firmware {rep["firmware"]}): one byte write')
        adb.shell(f'busybox devmem {_hex(addr + 1)} 8 0x00')
        back = _devmem_read(adb, addr + 1, 8)
        if back != 0:
            SESSION['blocked'] = True
            rep['read_back'] = _hex(back, 2)
            log('SELinux report (read-back mismatch): ' + _report_line(rep))
            log(notices.RECOVERY or 'Power the goggles off and on.')
            raise SelinuxWriteMismatch(f'the SELinux byte did not read back as 0 after the write '
                                       f'({rep["read_back"]}); no second write is made')
        SESSION['selinux_addr'], SESSION['selinux_wrote'] = addr, True
    t0 = time.time()
    while time.time() - t0 < wait_s:
        if _selinux_is_permissive(adb):
            log('      permissive after %.1f s' % (time.time() - t0))
            return True
        adb.shell('busybox dd if=/dev/zero of=/dev/null bs=4M count=8 2>/dev/null')
        time.sleep(0.5)
    return False


VENDOR = '/vendor'
GOGGLES3_PRODUCT = 'e3t_zv902'
VENDOR_SPARE_KB = 1024      # free space kept on /vendor above the payload
PAYLOAD = ['natartos_loader.so', *MODS, 'eyepiece_bridge', 'inject.sh']


class VendorRefused(SystemExit):
    """/vendor must not be made writable (verity, wrong model, no space). Nothing was written."""


def _vendor_mount(mount_out):
    """(device, options) of the /vendor line of `mount` output, or None.

    Accepts the toolbox/busybox form `DEV on /vendor type FS (OPTS)` and the /proc/mounts form
    `DEV /vendor FS OPTS 0 0`."""
    for line in mount_out.splitlines():
        t = line.split()
        if len(t) >= 6 and t[1] == 'on' and t[2] == VENDOR:
            return t[0], t[5].strip('()')
        if len(t) >= 4 and t[1] == VENDOR:
            return t[0], t[3]
    return None


def _is_dm(dev):
    return dev.startswith(('/dev/block/dm-', '/dev/block/mapper/', '/dev/dm-'))


def _vendor_free_kb(df_out):
    """Available KB of /vendor from `df -k /vendor` output, or None if it cannot be parsed."""
    t = df_out.split()
    if VENDOR not in t:
        return None
    i = len(t) - 1 - t[::-1].index(VENDOR)     # last token: the 'Mounted on' column of the data row
    if i < 2:
        return None
    try:
        return int(t[i - 2])                    # ... Available Use% /vendor
    except ValueError:
        return None


def payload_kb():
    """Size of everything deploy pushes to /vendor, in KB (rounded up)."""
    return sum(-(-(DIST / n).stat().st_size // 1024) for n in PAYLOAD)


def vendor_gate(adb, need_kb, log=print):
    """Device-safety rule 5: refuse before `remount,rw /vendor` unless all of these hold:
    /vendor is not a device-mapper (dm-verity) device, the goggles report ro.product.device
    e3t_zv902 (Goggles 3), and with need_kb > 0 at least need_kb + 1 MB is free on /vendor.
    need_kb=0 (uninstall) skips the space check. Raises VendorRefused; returns the free KB."""
    m = _vendor_mount(adb.shell('mount'))
    if m is None:
        raise VendorRefused('/vendor not found in the mount table; nothing was changed')
    dev, opts = m
    if _is_dm(dev):
        raise VendorRefused(f'/vendor is a verified (dm) device {dev}; nothing was changed')
    product = adb.shell('getprop ro.product.device').strip()
    if product != GOGGLES3_PRODUCT:
        raise VendorRefused(f'these goggles report ro.product.device={product or "(empty)"}, '
                            f'only {GOGGLES3_PRODUCT} (Goggles 3) is supported; nothing was changed')
    free = _vendor_free_kb(adb.shell(f'df -k {VENDOR}'))
    if need_kb > 0:
        if free is None:
            raise VendorRefused('free space on /vendor not readable; nothing was changed')
        if free < need_kb + VENDOR_SPARE_KB:
            raise VendorRefused(f'/vendor has {free} KB free, {need_kb + VENDOR_SPARE_KB} KB needed; '
                                'nothing was changed')
    log(f'      /vendor gate ok: {dev} ({opts}), {product}, free {free} KB')
    return free


def vendor_readonly(adb, log=print):
    """After the writes: remount /vendor ro and confirm it with `mount`. Returns True if ro."""
    adb.shell(f'mount -o remount,ro {VENDOR}')
    m = _vendor_mount(adb.shell('mount'))
    if m and 'ro' in m[1].split(','):
        log('      /vendor is read-only again')
        return True
    log('      WARNING: /vendor could not be made read-only again; it stays writable until the '
        'goggles are powered off')
    return False


OUR_DIRS = ['/vendor/natartos', '/vendor/natartos/mods', '/vendor/natartos/enabled',
            '/vendor/natartos/apps', '/vendor/natartos/apps/eyepiece']
REMOTE = {'natartos_loader.so': '/vendor/natartos/natartos_loader.so',
          **{m: '/vendor/natartos/mods/' + m for m in MODS},
          'eyepiece_bridge': BRIDGE_REMOTE,
          'inject.sh': '/vendor/natartos/inject.sh'}


class DistTampered(SystemExit):
    """A local receiver file does not match SHA256SUMS.txt. Nothing was pushed."""


class PushMismatch(SystemExit):
    """A pushed file has the wrong hash on the goggles. It was not moved into place."""


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 16), b''):
            h.update(block)
    return h.hexdigest()


def verify_dist(names=PAYLOAD, dist=None):
    """Check every file to push against goggles-mods/dist/SHA256SUMS.txt (idea from the IIIEBA fork).
    Returns {name: sha256}; raises DistTampered on a missing entry, missing file or wrong hash."""
    dist = Path(dist or DIST)
    try:
        text = (dist / 'SHA256SUMS.txt').read_text(encoding='utf-8')
    except OSError as e:
        raise DistTampered(f'receiver files: SHA256SUMS.txt not readable ({e}); nothing was pushed') from e
    sums = {}
    for line in text.splitlines():
        t = line.split()
        if len(t) == 2:
            sums[t[1].lstrip('*')] = t[0].lower()
    for n in names:
        if n not in sums:
            raise DistTampered(f'receiver file {n} is not listed in SHA256SUMS.txt; nothing was pushed')
        if not (dist / n).is_file():
            raise DistTampered(f'receiver file {n} is missing; nothing was pushed')
        if _sha256(dist / n) != sums[n]:
            raise DistTampered(f'receiver file {n} does not match SHA256SUMS.txt (damaged or changed); '
                               'nothing was pushed')
    return {n: sums[n] for n in names}


def _remote_sha(adb, path):
    t = adb.shell(f'sha256sum {path} 2>/dev/null').split()
    return t[0].lower() if t else ''


def push_verified(adb, name, remote, want, log=print):
    """Device-safety rule 6: skip if the goggles already have this hash; else push to <remote>.tmp,
    check `sha256sum` on the goggles, then `mv` into place. Mismatch: remove the .tmp, no mv."""
    if _remote_sha(adb, remote) == want:
        log(f'      {name}: already on the goggles, unchanged')
        return False
    tmp = remote + '.tmp'
    adb.push(DIST / name, tmp)
    got = _remote_sha(adb, tmp)
    if got != want:
        adb.shell(f'rm -f {tmp}')
        raise PushMismatch(f'{name} arrived damaged on the goggles (sha256 {got or "not readable"}); '
                           'the old file was left in place')
    adb.shell(f'mv -f {tmp} {remote}')
    return True


def deploy(adb, log=print):
    sums = verify_dist()
    log('[1/6] SELinux permissive...')
    if not selinux_permissive(adb, log=log):
        raise SystemExit('this goggles firmware is not supported yet (its protection could not be '
                         'switched to permissive)')
    log('[2/6] remount /vendor rw + dirs...')
    vendor_gate(adb, payload_kb(), log=log)
    adb.shell('mount -o remount,rw /vendor')
    try:
        adb.shell(f'mkdir -p {" ".join(OUR_DIRS)} /data/local/tmp; chmod 755 {" ".join(OUR_DIRS)}; '
                  'chmod 777 /data/local/tmp')
        log('[3/6] push loader + mods + bridge + inject (verified)...')
        for name in PAYLOAD:
            push_verified(adb, name, REMOTE[name], sums[name], log=log)
        adb.shell('chmod 644 /vendor/natartos/natartos_loader.so /vendor/natartos/mods/*.so; '
                  f'chmod 755 {BRIDGE_REMOTE} /vendor/natartos/inject.sh')
        log('[4/6] enable mods...')
        adb.shell('for m in %s; do touch /vendor/natartos/enabled/$m; done; sync' % ' '.join(MODS))
    finally:
        vendor_readonly(adb, log=log)
    log('[5/6] inject loader into dji_glasses...')
    adb.shell('busybox pkill -9 eyepiece_bridge 2>/dev/null; '
              'rm -f /data/local/tmp/natartos_inject.log /data/local/tmp/fb_stop /data/local/tmp/fb_override; '
              'setsid sh /vendor/natartos/inject.sh </dev/null >/dev/null 2>&1 &')
    for _ in range(12):
        time.sleep(1)
        env = adb.shell('P=$(pidof dji_glasses); tr "\\0" "\\n" < /proc/$P/environ 2>/dev/null | grep LD_PRELOAD')
        if 'natartos_loader.so' in env:
            log('      dji_glasses up with loader')
            break
    else:
        raise SystemExit('dji_glasses did not come up with the loader')
    log('[6/6] start bridge + forward...')
    adb.shell('rm -f /data/local/tmp/eyepiece.lock /data/local/tmp/eyepiece.log; '
              'setsid sh -c "exec %s -l /data/local/tmp/eyepiece.log" </dev/null >/dev/null 2>&1 &' % BRIDGE_REMOTE)
    time.sleep(3)
    listening = '0100007F:A5B4' in adb.shell('cat /proc/net/tcp')
    if not listening:
        raise SystemExit('bridge not listening on %d; see adb shell cat /data/local/tmp/eyepiece.log' % EP_PORT)
    adb.forward(EP_PORT)
    log('      bridge listening on %d, port forwarded' % EP_PORT)


# Stage 7: stop and uninstall. Restarting stock dji_glasses (without LD_PRELOAD) live is not proven:
# inject.sh stops the init service and runs dji_glasses itself in a respawn loop; nothing shows that
# `start dji_glasses` after killing that loop brings the stock UI back safely. So the loop and the
# loaded mods stay until power-off; the overlay is told to repaint the normal view (fb_stop).
# Root ADB and service mode: duml.py knows only the enable packet (0x64, payload 01); no disable is
# documented, so both stay on until power-off (STAYS_ON is printed).
STAYS_ON = ('Root ADB and service mode stay on until the goggles are powered off; the PC driver is undone '
            'with --restore-usb. Files on the goggles are removed with --uninstall; the rest resets on '
            'power-off.')
TMP = '/data/local/tmp'
# Every file our receiver writes in /data/local/tmp (inject.sh, deploy, strings of the .so and the bridge).
# natartos_inject.pid is removed only when its inject loop is gone (it guards a second loop).
OUR_TMP_FILES = ['eyepiece.lock', 'eyepiece.log', 'fb_shared', 'fb_stop', 'fb_override', 'fb_write.bin',
                 'natartos.log', 'natartos_inject.log', 'natartos_restart', 'screencap.bin', 'screencap.log']
INJECT_PID = TMP + '/natartos_inject.pid'


class UninstallFailed(SystemExit):
    """--uninstall finished its commands but `ls` still shows some of our files."""


def restore_enforcing(adb, log=print):
    """Set SELinux back to enforcing, only if this process wrote permissive (stage 4 rule): the address
    is the one SESSION recorded, the 4 bytes read right before must be SELINUX_PERMISSIVE, then one
    single-byte write and a read-back. A mismatch never triggers another write. Returns True if
    enforcing was written and read back; False if nothing was written or it did not read back."""
    addr = SESSION['selinux_addr']
    if not SESSION['selinux_wrote'] or addr is None:
        log('      SELinux: this session did not change it; nothing written')
        return False
    if SESSION['blocked']:
        log('      SELinux: an earlier write did not read back; nothing written. '
            + (notices.RECOVERY or 'Power the goggles off and on.'))
        return False
    word = _devmem_read(adb, addr, 32)
    if word != SELINUX_PERMISSIVE:
        log(f'SELinux report (nothing written): address={_hex(addr)}, read={_hex(word, 8)}, '
            'expected the permissive value this session wrote')
        return False
    adb.shell(f'busybox devmem {_hex(addr + 1)} 8 0x01')
    back = _devmem_read(adb, addr + 1, 8)
    if back != 1:
        SESSION['blocked'] = True
        log(f'SELinux report (read-back mismatch on restore): address={_hex(addr)}, read_back={_hex(back, 2)}')
        log(notices.RECOVERY or 'Power the goggles off and on.')
        return False
    SESSION['selinux_wrote'] = False
    log(f'      SELinux state at {_hex(addr)} set back to enforcing')
    return True


def stop_receiver(adb, log=print, restore_selinux=True):
    """Stop hook (contract 3): stop the bridge, let the overlay repaint the normal view, restore
    enforcing if this session wrote permissive. Never raises (it runs in a finally)."""
    try:
        adb.shell(f'busybox pkill -9 eyepiece_bridge 2>/dev/null; touch {TMP}/fb_stop')
        for _ in range(5):          # inject.sh removes fb_stop when dji_glasses respawns
            time.sleep(1)
            if 'fb_stop' not in adb.shell(f'ls {TMP}/fb_stop 2>/dev/null'):
                log('      bridge stopped, goggles back to their normal view')
                break
        else:
            log('      bridge stopped; the goggles did not confirm the normal view '
                '(power them off and on if the picture stays frozen)')
        if restore_selinux:
            restore_enforcing(adb, log=log)
    except Exception as e:  # noqa: BLE001
        log(f'      stopping the receiver failed ({e}). ' + (notices.RECOVERY or 'Power the goggles off and on.'))
    if restore_selinux:             # the quit path; uninstall prints it once at its end
        log(STAYS_ON)


def uninstall(adb, log=print):
    """--uninstall: stop, permissive (guarded, as deploy), vendor_gate, remove /vendor/natartos and our
    /data/local/tmp files, remount ro + check, read back with ls, restore enforcing if written here."""
    stop_receiver(adb, log=log, restore_selinux=False)
    if not selinux_permissive(adb, log=log):
        raise VendorRefused('the goggles protection could not be switched to permissive; nothing was removed')
    vendor_gate(adb, 0, log=log)
    if OUR_DIRS[0] != '/vendor/natartos':       # the rm below is literal; refuse if the constant drifted
        raise VendorRefused('internal check failed: unexpected receiver folder; nothing was removed')
    adb.shell('mount -o remount,rw /vendor')
    try:
        adb.shell('rm -rf /vendor/natartos')
        adb.shell(f'cd {TMP} && rm -f {" ".join(OUR_TMP_FILES)}')
        adb.shell(f'P=$(cat {INJECT_PID} 2>/dev/null); [ -n "$P" ] && kill -0 "$P" 2>/dev/null '
                  f'|| rm -f {INJECT_PID}')
        adb.shell('sync')
    finally:
        vendor_readonly(adb, log=log)
    left = adb.shell('ls -d /vendor/natartos ' + ' '.join(f'{TMP}/{n}' for n in OUR_TMP_FILES) + ' 2>/dev/null')
    left = [w for w in left.split() if w.startswith(('/vendor/natartos', TMP))]
    restore_enforcing(adb, log=log)
    if left:
        raise UninstallFailed('some receiver files are still on the goggles: ' + ' '.join(left))
    log(notices.UNINSTALL_DONE or 'Receiver files removed from the goggles.')
    log(STAYS_ON)


def main():
    p = argparse.ArgumentParser(description='Deploy Eyepiece to Goggles 3 and stream the PC screen.')
    p.add_argument('--adb')
    p.add_argument('--no-stream', action='store_true', help='deploy only, do not start the sender')
    p.add_argument('--source', choices=('desktop', 'test'), default='desktop')
    p.add_argument('--keyframe-seconds', type=int, default=1)
    args, rest = p.parse_known_args()

    adb = Adb(find_adb(args.adb))
    if not adb.online():
        raise SystemExit('no adb device. Enable ADB first: python goggles_usb.py then enable().')
    deploy(adb)
    if args.no_stream:
        print('Deployed. Start the stream with: python eyepiece-pc/eyepiece_pc.py', flush=True)
        return
    print('Streaming the desktop to the goggles (Ctrl+C to stop)...', flush=True)
    # In-process so this works both from the dev tree and a frozen build (no
    # python/sys.executable script to relaunch when frozen).
    import eyepiece_pc
    eyepiece_pc.main(['--source', args.source, '--keyframe-seconds', str(args.keyframe_seconds),
                      '--headtrack', *rest])


if __name__ == '__main__':
    main()
