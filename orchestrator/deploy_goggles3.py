"""Deploy the Eyepiece receiver to a rooted DJI Goggles 3 and stream the PC screen.

Assumes ADB root is already enabled (see goggles_usb.enable()). Ports toolya's
natartos install flow (grom-labs/toolya cli/src/natartos.rs, selinux.rs, AGPL-3.0):
SELinux permissive via devmem, remount /vendor rw, push loader + mods + bridge,
enable mods, inject the loader into dji_glasses, start the bridge, adb forward.

Then runs ../eyepiece-pc/eyepiece_pc.py so the monitor appears in the goggles.

Verified live 2026-11-28 on DJI Goggles 3 fw 01.00.1400: ~100 fps, head tracking.
"""
import argparse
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

DIST = Path(resource_path('goggles-mods/dist'))
SENDER = REPO / 'eyepiece-pc' / 'eyepiece_pc.py'  # dev reference; frozen calls run() in-process

# SELinux selinux_state addresses per kernel build (toolya contract); enforce +1.
SELINUX_ADDRS = ['0x17b6648', '0x17e6888']
EP_PORT = 42420
MODS = ['hook_overlay.so', 'hook_menu.so', 'mod_zuim_eyepiece.so']
BRIDGE_REMOTE = '/vendor/natartos/apps/eyepiece/eyepiece_bridge'


def find_adb(explicit=None):
    for c in [explicit, os.environ.get('SHRAMKO_ADB'), bundled_exe('adb.exe'),
              r'C:\dev\_tools\platform-tools\adb.exe', 'adb']:
        if not c:
            continue
        try:
            subprocess.run([c, 'version'], capture_output=True, check=True)
            return c
        except (OSError, subprocess.CalledProcessError):
            continue
    raise SystemExit('adb not found; set SHRAMKO_ADB or install platform-tools')


class Adb:
    def __init__(self, adb):
        self.adb = adb

    def shell(self, cmd, check=False):
        r = subprocess.run([self.adb, 'shell', cmd], capture_output=True, text=True)
        if check and r.returncode:
            raise RuntimeError('adb shell failed: %s\n%s' % (cmd, r.stderr))
        return (r.stdout or '') + (r.stderr or '')

    def push(self, local, remote):
        # local must be a native Windows path; remote stays literal
        r = subprocess.run([self.adb, 'push', str(local), remote], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError('push %s -> %s failed: %s' % (local, remote, r.stderr))

    def forward(self, port):
        subprocess.run([self.adb, 'forward', 'tcp:%d' % port, 'tcp:%d' % port], check=True)

    def online(self):
        out = subprocess.run([self.adb, 'devices'], capture_output=True, text=True).stdout
        return any('\tdevice' in ln for ln in out.splitlines())


def _selinux_is_permissive(adb):
    out = adb.shell('getenforce 2>/dev/null; cat /sys/fs/selinux/enforce 2>/dev/null')
    return 'permissive' in out.lower() or out.strip().endswith('0')


def selinux_permissive(adb, wait_s=30.0):
    """Clear selinux_state.enforcing through /dev/mem, then wait until the kernel sees it.

    The write goes through an uncached /dev/mem mapping while the kernel reads its own cached copy,
    so getenforce can still say Enforcing right after a successful write. Seen live 2026-11-29 on a
    freshly booted Goggles 3: the old one-shot check failed although the byte was already 0, and the
    goggles reported Permissive minutes later. So: check first, write once, then poll, touching a
    few MB of memory between polls so the stale cache line gets evicted.
    """
    if _selinux_is_permissive(adb):
        return True
    addrs = ' '.join(SELINUX_ADDRS)
    adb.shell('for A in %s; do V=$(busybox devmem $A 32 2>/dev/null) || continue; '
              'case "$V" in 0x01000100|0x01000000) '
              'busybox devmem $(printf 0x%%X $((A+1))) 8 0x00; break;; esac; done' % addrs)
    t0 = time.time()
    while time.time() - t0 < wait_s:
        if _selinux_is_permissive(adb):
            print('      permissive after %.1f s' % (time.time() - t0), flush=True)
            return True
        adb.shell('busybox dd if=/dev/zero of=/dev/null bs=4M count=8 2>/dev/null')
        time.sleep(0.5)
    return False


def deploy(adb):
    print('[1/6] SELinux permissive...', flush=True)
    if not selinux_permissive(adb):
        raise SystemExit('could not set SELinux permissive (unknown kernel address?). '
                         'Turn the goggles off and on, connect them again and run this again.')
    print('[2/6] remount /vendor rw + dirs...', flush=True)
    adb.shell('mount -o remount,rw /vendor')
    adb.shell('mkdir -p /vendor/natartos/mods /vendor/natartos/enabled '
              '/vendor/natartos/apps/eyepiece /data/local/tmp; chmod 777 /data/local/tmp')
    print('[3/6] push loader + mods + bridge + inject...', flush=True)
    adb.push(DIST / 'natartos_loader.so', '/vendor/natartos/natartos_loader.so')
    for m in MODS:
        adb.push(DIST / m, '/vendor/natartos/mods/' + m)
    adb.push(DIST / 'eyepiece_bridge', BRIDGE_REMOTE)
    adb.push(DIST / 'inject.sh', '/vendor/natartos/inject.sh')
    adb.shell('chmod 644 /vendor/natartos/natartos_loader.so /vendor/natartos/mods/*.so; '
              'chmod 755 %s /vendor/natartos/inject.sh' % BRIDGE_REMOTE)
    print('[4/6] enable mods...', flush=True)
    adb.shell('for m in %s; do touch /vendor/natartos/enabled/$m; done; sync' % ' '.join(MODS))
    print('[5/6] inject loader into dji_glasses...', flush=True)
    adb.shell('busybox pkill -9 eyepiece_bridge 2>/dev/null; '
              'rm -f /data/local/tmp/natartos_inject.log /data/local/tmp/fb_stop /data/local/tmp/fb_override; '
              'setsid sh /vendor/natartos/inject.sh </dev/null >/dev/null 2>&1 &')
    for _ in range(12):
        time.sleep(1)
        env = adb.shell('P=$(pidof dji_glasses); tr "\\0" "\\n" < /proc/$P/environ 2>/dev/null | grep LD_PRELOAD')
        if 'natartos_loader.so' in env:
            print('      dji_glasses up with loader', flush=True)
            break
    else:
        raise SystemExit('dji_glasses did not come up with the loader')
    print('[6/6] start bridge + forward...', flush=True)
    adb.shell('rm -f /data/local/tmp/eyepiece.lock /data/local/tmp/eyepiece.log; '
              'setsid sh -c "exec %s -l /data/local/tmp/eyepiece.log" </dev/null >/dev/null 2>&1 &' % BRIDGE_REMOTE)
    time.sleep(3)
    listening = '0100007F:A5B4' in adb.shell('cat /proc/net/tcp')
    if not listening:
        raise SystemExit('bridge not listening on %d; see adb shell cat /data/local/tmp/eyepiece.log' % EP_PORT)
    adb.forward(EP_PORT)
    print('      bridge listening on %d, port forwarded' % EP_PORT, flush=True)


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
