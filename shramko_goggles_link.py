"""Shramko Goggles Link - one launcher: plug in the goggles, see your monitor.

Goggles 3 path (verified live): detect model over USB -> enable ADB (temporary
root, hidden) -> deploy the Eyepiece receiver -> stream the desktop into the
goggles with head tracking.

    python shramko_goggles_link.py

For Integra / Goggles 2 the stock goggles-bridge path applies instead (no root);
see docs/ARCHITECTURE.md. This launcher currently drives the Goggles 3 path.

AGPL-3.0-or-later.
"""
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'orchestrator'))
sys.path.insert(0, str(HERE / 'eyepiece-pc'))


def selfcheck():
    """Print one PASS/FAIL line per prerequisite. Return 0 if all pass else 1.

    Works from the dev tree and a frozen build (bundled ffmpeg/adb when frozen).
    """
    ok = True

    # 1. ffmpeg with h264_nvenc (encoder) and ddagrab (filter)
    try:
        import eyepiece_pc
        ff = eyepiece_pc.find_ffmpeg()
        enc = subprocess.run([ff, '-hide_banner', '-encoders'], capture_output=True, text=True)
        filt = subprocess.run([ff, '-hide_banner', '-filters'], capture_output=True, text=True)
        nvenc = 'h264_nvenc' in (enc.stdout or '')
        ddagrab = 'ddagrab' in (filt.stdout or '')
        if nvenc and ddagrab:
            print('PASS  ffmpeg: %s (h264_nvenc + ddagrab present)' % ff)
        else:
            ok = False
            print('FAIL  ffmpeg: %s (h264_nvenc=%s ddagrab=%s)' % (ff, nvenc, ddagrab))
    except SystemExit as e:
        ok = False
        print('FAIL  ffmpeg: %s' % e)
    except Exception as e:  # noqa: BLE001
        ok = False
        print('FAIL  ffmpeg: %r' % e)

    # 2. adb version works
    try:
        import deploy_goggles3 as deploy
        adb = deploy.find_adb()
        r = subprocess.run([adb, 'version'], capture_output=True, text=True)
        ver = (r.stdout or '').splitlines()[0].strip() if r.stdout else ''
        if r.returncode == 0:
            print('PASS  adb: %s (%s)' % (adb, ver))
        else:
            ok = False
            print('FAIL  adb: %s returned %d' % (adb, r.returncode))
    except SystemExit as e:
        ok = False
        print('FAIL  adb: %s' % e)
    except Exception as e:  # noqa: BLE001
        ok = False
        print('FAIL  adb: %r' % e)

    # 3. libusb0_dji.dll present in System32
    try:
        import goggles_usb
        dll = goggles_usb._find_dji_dll()
        print('PASS  libusb0_dji.dll: %s' % dll)
    except Exception as e:  # noqa: BLE001
        ok = False
        print('FAIL  libusb0_dji.dll: %s' % e)

    # 4. DJI goggles USB VID:PID 2CA3:0020 enumerated
    try:
        import goggles_usb
        g = goggles_usb.Goggles.open()
        print('PASS  goggles USB 2CA3:0020 enumerated (%d node(s), adb_mode=%s)'
              % (len(g.devices), g.adb_mode))
    except Exception as e:  # noqa: BLE001
        ok = False
        print('FAIL  goggles USB 2CA3:0020: %s' % e)

    print('selfcheck: %s' % ('PASS' if ok else 'FAIL'))
    return 0 if ok else 1


def main():
    if '--selfcheck' in sys.argv[1:]:
        raise SystemExit(selfcheck())

    import goggles_usb
    import deploy_goggles3 as deploy

    adb_path = deploy.find_adb()
    adb = deploy.Adb(adb_path)

    print('== Shramko Goggles Link ==')
    if not adb.online():
        print('Goggles not in ADB mode yet - detecting over USB...')
        g = goggles_usb.Goggles.open()
        info = g.detect()
        if info.get('adb'):
            print('  ADB already enabled.')
        else:
            model = info.get('model') or 'goggles'
            print('  %s, firmware %s - enabling (temporary root, hidden)...'
                  % (model, info.get('firmware')))
            if 'Goggles 3' not in (info.get('model') or ''):
                print('  Note: this launcher path targets DJI Goggles 3.')
            g.enable(log=lambda s: print('   ', s))
            print('  waiting for ADB...')
            for _ in range(15):
                time.sleep(1)
                if adb.online():
                    break
            else:
                raise SystemExit('goggles did not come up in ADB mode')
    print('ADB online. Deploying receiver and starting the stream...\n')
    deploy.deploy(adb)
    print('\nPut on the goggles - your monitor is live. Ctrl+C to stop.\n')
    # In-process so this works both from the dev tree and a frozen build (no
    # python/sys.executable script to relaunch when frozen).
    import eyepiece_pc
    eyepiece_pc.main(['--source', 'desktop', '--keyframe-seconds', '1', '--headtrack'])


if __name__ == '__main__':
    main()
