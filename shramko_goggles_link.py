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


def main():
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
    subprocess.run([sys.executable, '-X', 'utf8', str(HERE / 'eyepiece-pc' / 'eyepiece_pc.py'),
                    '--source', 'desktop', '--keyframe-seconds', '1', '--headtrack'])


if __name__ == '__main__':
    main()
