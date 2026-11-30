"""Shramko Goggles Link (macOS) - plug in the goggles, see your Mac's screen.

The macOS counterpart of shramko_goggles_link.py. Run it and it does the rest:

  1. waits for DJI Goggles 3 on USB (plug them in in any order);
  2. reaches the goggles directly through libusb - macOS needs no DJI driver and none to install;
  3. turns on the goggles' service mode (temporary, gone after a power cycle), installs the
     receiver and starts streaming the desktop;
  4. picks an encoder that works on this Mac (Apple VideoToolbox, then the processor with x264)
     and only says "ready" once the goggles report frames on their display;
  5. keeps a log of every run in ~/Library/Logs/ShramkoGogglesLink.

    python3 shramko_goggles_link_mac.py            # the normal run
    python3 shramko_goggles_link_mac.py --selfcheck

Before the first run (one time):
    brew install ffmpeg libusb android-platform-tools
    pip3 install pyusb
and grant Screen Recording permission to your terminal (System Settings -> Privacy & Security ->
Screen Recording) so ffmpeg can capture the screen.

AGPL-3.0-or-later.
"""
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

__version__ = '1.3.0-macos'

HERE = Path(__file__).resolve().parent
for _sub in ('orchestrator', 'eyepiece-pc'):
    _d = HERE / _sub
    if _d.is_dir():                        # dev tree; in a frozen build these are bundled modules
        sys.path.insert(0, str(_d))

ISSUES = 'https://github.com/AndriiShramko/shramko-goggles-link/issues'

POWER_ON = 'press the power button once, then press it again and hold for 2 seconds'


# ---------------------------------------------------------------------------------------------
# Log: everything the window shows also goes to a file, so a failed run can be read afterwards
# ---------------------------------------------------------------------------------------------

class Tee:
    def __init__(self, stream, fh):
        self.stream, self.fh = stream, fh

    def write(self, s):
        try:
            self.stream.write(s)
        except Exception:  # noqa: BLE001
            pass
        try:
            self.fh.write(s)
            self.fh.flush()
        except Exception:  # noqa: BLE001
            pass
        return len(s)

    def flush(self):
        try:
            self.stream.flush()
        except Exception:  # noqa: BLE001
            pass

    def isatty(self):
        return False


LOG = {'path': None, 'fh': None, 'console': None}


def log_base():
    return Path.home() / 'Library' / 'Logs' / 'ShramkoGogglesLink'


def start_log():
    base = log_base()
    try:
        base.mkdir(parents=True, exist_ok=True)
        for f in sorted(base.glob('run-*.log'))[:-19]:
            f.unlink(missing_ok=True)
        path = base / time.strftime('run-%Y%m%d-%H%M%S.log')
        fh = open(path, 'w', encoding='utf-8', errors='replace')
    except OSError:
        return
    LOG.update(path=path, fh=fh, console=sys.stdout)
    sys.stdout = Tee(sys.stdout, fh)
    sys.stderr = Tee(sys.stderr, fh)


def log_only(text):
    if LOG['fh']:
        try:
            LOG['fh'].write(text.rstrip('\n') + '\n')
            LOG['fh'].flush()
        except Exception:  # noqa: BLE001
            pass


def console_status(line):
    out = LOG['console'] or sys.stdout
    try:
        out.write('\r' + line[:118].ljust(118))
        out.flush()
    except Exception:  # noqa: BLE001
        pass


def say(text=''):
    print(text, flush=True)


class Fatal(Exception):
    """A problem the person has to act on; the message says what to do."""


# ---------------------------------------------------------------------------------------------

def selfcheck():
    """Print one PASS/FAIL line per prerequisite. Return 0 if all pass else 1."""
    ok = True
    import eyepiece_pc
    import deploy_goggles3 as deploy
    import macusb
    try:
        ff = eyepiece_pc.find_ffmpeg()
        enc = subprocess.run([ff, '-hide_banner', '-encoders'], capture_output=True, text=True).stdout or ''
        have = [e for e in eyepiece_pc.ENCODERS if e in enc]
        if 'libx264' in have:
            say('PASS  ffmpeg: %s (encoders: %s)' % (ff, ', '.join(have)))
        else:
            ok = False
            say('FAIL  ffmpeg: %s has no software encoder (found: %s). Try `brew install ffmpeg`.'
                % (ff, ', '.join(have) or 'none'))
    except BaseException as e:  # noqa: BLE001
        ok = False
        say('FAIL  ffmpeg: %s' % e)
    try:
        adb = deploy.find_adb()
        r = subprocess.run([adb, 'version'], capture_output=True, text=True, env=deploy.ADB_ENV)
        say('PASS  adb: %s (%s)' % (adb, (r.stdout or '').splitlines()[0].strip()))
    except BaseException as e:  # noqa: BLE001
        ok = False
        say('FAIL  adb: %s' % e)
    try:
        import usb.core  # noqa: F401
        found = macusb.libusb_backend()
        say('%s  pyusb + libusb: %s' % (('PASS', 'libusb-1.0 found') if found else
                                         ('FAIL', 'PyUSB ok but libusb not found - `brew install libusb`')))
        if not found:
            ok = False
    except BaseException as e:  # noqa: BLE001
        ok = False
        say('FAIL  pyusb/libusb: %s (run `pip3 install pyusb` and `brew install libusb`)' % e)
    try:
        mods = [m for m in deploy.MODS + ['natartos_loader.so', 'eyepiece_bridge', 'inject.sh']
                if not (deploy.DIST / m).is_file()]
        if mods:
            ok = False
            say('FAIL  receiver files missing: %s' % ', '.join(mods))
        else:
            say('PASS  receiver files for the goggles: %s' % deploy.DIST)
    except BaseException as e:  # noqa: BLE001
        ok = False
        say('FAIL  receiver files: %s' % e)
    try:
        st = macusb.find_goggles()
        if not st['present']:
            say('INFO  goggles: not connected right now (connect them and run the program)')
        else:
            say('PASS  goggles on USB: %s, mode %s%s' % (st['name'], st['mode'],
                                                         ' (busy - another program holds them)' if st['busy'] else ''))
    except BaseException as e:  # noqa: BLE001
        say('INFO  goggles probe: %s' % e)
    say('selfcheck: %s' % ('PASS' if ok else 'FAIL'))
    return 0 if ok else 1


# ---------------------------------------------------------------------------------------------

HINT_AFTER_S = 12
REMIND_EVERY_S = 60
SILENT_HINT_S = 25


def _ago(seconds):
    return '%d min' % (seconds // 60) if seconds >= 60 else '%d s' % seconds


class AbsentWait:
    """The goggles are not on USB. Keep the person informed instead of showing one line forever."""

    def __init__(self, macusb, first=True):
        self.macusb = macusb
        self.t0 = time.monotonic()
        self.hinted = False
        self.last_line = self.t0
        self.last_scan = 0.0
        self.baseline = {}
        self.told = {}
        try:
            self.baseline = {macusb.inventory_key(n): n for n in macusb.inventory()}
        except Exception as e:  # noqa: BLE001
            log_only('USB list failed: %r' % e)
        say('Waiting for the goggles: switch DJI Goggles 3 on and connect them to this Mac '
            'with the USB-C cable...' if first else
            'Waiting for the goggles to appear on USB again...')
        log_only('USB devices at this moment: %s'
                 % ('; '.join(macusb.usb_label(n) for n in self.baseline.values()) or 'none'))

    def _new_devices(self):
        try:
            devs = {self.macusb.inventory_key(n): n for n in self.macusb.inventory()}
        except Exception:  # noqa: BLE001
            return
        for key in [k for k in self.told if k not in devs]:
            del self.told[key]
        for key, n in devs.items():
            if key in self.baseline or key in self.told:
                continue
            self.told[key] = n
            if n['is_dji'] and self.macusb.usb_kind(n.get('name')) != 'goggles':
                say('A DJI device appeared on USB, but it is not the goggles: %s.\n'
                    '  This program works with DJI Goggles 3.' % self.macusb.usb_label(n))
            elif not n['is_dji']:
                say('A USB device appeared, but it is not the goggles: %s.' % self.macusb.usb_label(n))
        for key in [k for k in self.baseline if k not in devs]:
            del self.baseline[key]

    def _sees(self):
        try:
            dji = self.macusb.other_dji()
        except Exception:  # noqa: BLE001
            dji = []
        if dji:
            return 'a DJI device that is not the goggles: %s' % ', '.join(self.macusb.usb_label(n) for n in dji)
        return 'no DJI device on any USB port'

    def tick(self):
        now = time.monotonic()
        if now - self.last_scan < 2.0:
            return
        self.last_scan = now
        try:
            self._new_devices()
            waited = now - self.t0
            if not self.hinted and waited >= HINT_AFTER_S:
                self.hinted = True
                self.last_line = now
                say()
                say('No goggles on USB after %d seconds. This Mac sees right now:' % waited)
                say('  - ' + self._sees())
                say('What to do - leave the cable connected and put the goggles on:')
                say('  1. Their screen stays dark: they are switched off (goggles nobody wears fall asleep\n'
                    '     and switch off after 10 minutes). Switch them on:\n     %s.' % POWER_ON)
                say('  2. Their screen is lit, but this window still waits: switch the goggles off and on\n'
                    '     again with the cable connected. Goggles switched on before the cable went in keep\n'
                    '     their USB port in "phone" mode, and the Mac does not see them at all.')
                say('  3. Still nothing: the cable or the port. Use the USB-C cable from the goggles\' box (a\n'
                    '     charge-only cable gives power and nothing else) and a port on the Mac itself, not a hub.\n'
                    '     On a Mac without USB-C, use a good USB-C-to-USB-C cable into a powered adapter.')
                say('This window keeps waiting and goes on by itself as soon as the goggles appear.')
                say()
            elif self.hinted and now - self.last_line >= REMIND_EVERY_S:
                self.last_line = now
                say('Still waiting for the goggles (%s). This Mac sees %s.' % (_ago(waited), self._sees()))
        except Exception as e:  # noqa: BLE001
            log_only('wait hint failed: %r' % e)


def _busy_hint():
    return ('Another program is using the goggles over USB. Close DJI Assistant 2 and any other DJI\n'
            '  program. If nothing else is open, macOS may be denying USB access - try running this with\n'
            '  `sudo`, or unplug and replug the goggles. This window continues by itself.')


def reach_service_mode(adb, first=True):
    """Bring the goggles into service (ADB) mode whatever state the Mac and goggles are in."""
    import goggles_usb
    import macusb
    wait = None
    seen = False
    absent_since = None
    busy_rounds = 0
    silent_since = None
    silent_line = 0.0
    adb_since = None
    while True:
        if adb.find_goggles():
            if wait is not None:
                say('The goggles are back on USB.')
            return
        st = macusb.find_goggles()
        if not st['present']:
            now = time.monotonic()
            if absent_since is None:
                absent_since = now
            if wait is None and (not seen or now - absent_since > 5):
                wait = AbsentWait(macusb, first and not seen)
            if wait is not None:
                wait.tick()
            adb_since = silent_since = None
            time.sleep(1.0)
            continue
        absent_since = None
        seen = True
        if wait is not None:
            say('Goggles found on USB (%s).' % st['name'])
            wait = None
            time.sleep(2.0)
            continue
        if st['mode'] == 'adb':
            if adb_since is None:
                adb_since = time.monotonic()
                say('Service mode is on. Waiting for adb to see the goggles (the first time can take a minute)...')
            waited = time.monotonic() - adb_since
            if waited > 45 and int(waited) % 30 == 0:
                adb.kill_server()
            if waited > 150:
                raise Fatal('The goggles are in service mode but adb did not attach them.\n'
                            '  Unplug the USB cable, plug it in again and run this program again.')
            time.sleep(1.0)
            continue
        # stock (or unknown) mode: open the DUML link and send the service-mode command
        adb_since = None
        try:
            g = goggles_usb.Goggles.open()
        except goggles_usb.NotConnected:
            time.sleep(1.0)
            continue
        except goggles_usb.NoDriver as e:
            # On macOS libusb needs no driver; this means the control interface could not be read.
            log_only('USB open issue: %s' % e)
            time.sleep(2.0)
            continue
        if g.adb_mode:
            time.sleep(1.0)
            continue
        log_only('USB link: %s; interfaces: %s' % (g.driver, '; '.join(g.iface_summary)))
        try:
            info = g.detect()
        except goggles_usb.UsbBusy as e:
            busy_rounds += 1
            log_only('USB link busy: %s' % e)
            if busy_rounds == 1 or busy_rounds % 10 == 0:
                say(_busy_hint())
            if busy_rounds > 150:
                raise Fatal('Another program keeps the goggles busy, or macOS denies USB access.\n'
                            '  Close DJI Assistant 2, or run this program with `sudo`, and try again.')
            time.sleep(2.0)
            continue
        if not info.get('handshake_ok'):
            now = time.monotonic()
            if silent_since is None:
                silent_since = now
                silent_line = 0.0
                log_only('handshake: %d byte(s) back on iface %s ep %s (%s)'
                         % (info.get('raw_len', 0), info.get('iface'), info.get('ep'), g.driver))
                say('The goggles are connected but not answering yet (they may still be starting up). Waiting...')
            quiet = now - silent_since
            if quiet >= SILENT_HINT_S and not silent_line:
                silent_line = now
                say()
                say('The goggles are on USB but have been silent for %d seconds.' % quiet)
                say('  Most likely they are switched off and only charging: goggles left alone fall asleep\n'
                    '  and switch off after 10 minutes, and off-but-charging still looks connected.\n'
                    '  Switch them on: %s.\n'
                    '  If they are on and show their normal view, switch them off and on again.' % POWER_ON)
                say('This window keeps waiting and goes on by itself.')
                say()
            elif silent_line and now - silent_line >= REMIND_EVERY_S:
                silent_line = now
                say('Still no answer from the goggles (%s). Switch them on:\n  %s.' % (_ago(quiet), POWER_ON))
            time.sleep(2.0)
            continue
        silent_since = None
        model = info.get('model') or ('DJI goggles (%s)' % info.get('device_id'))
        say('%s, firmware %s - turning on service mode (temporary, until the goggles are switched off)...'
            % (model, info.get('firmware')))
        if 'Goggles 3' not in model:
            say('Note: this version is tested on DJI Goggles 3. Trying anyway.')
        try:
            ok = g.enable(log=lambda s: log_only('    ' + s))
        except goggles_usb.UsbBusy:
            time.sleep(1.0)
            continue
        if not ok:
            raise Fatal('The goggles refused the service-mode command (firmware %s).\n'
                        '  Tell us the firmware version: %s' % (info.get('firmware'), ISSUES))
        time.sleep(2.0)


def environment_report():
    import macusb
    lines = ['Shramko Goggles Link %s' % __version__,
             'macOS: %s' % platform.platform(),
             'Processor: %s (%s logical cores)' % (platform.processor() or platform.machine(), os.cpu_count()),
             'Displays/GPU: %s' % '; '.join(macusb.display_adapters())]
    try:
        st = macusb.find_goggles()
        lines.append('Goggles on USB: %s' % ('%s, mode %s' % (st['name'], st['mode']) if st['present'] else 'none'))
        lines.append('Other DJI devices on USB: %s'
                     % (', '.join(macusb.usb_label(n) for n in macusb.other_dji()) or 'none'))
    except Exception as e:  # noqa: BLE001
        lines.append('environment probe failed: %r' % e)
    return '\n'.join(lines)


def main():
    argv = sys.argv[1:]
    start_log()
    if '--selfcheck' in argv:
        raise SystemExit(selfcheck())
    if '--version' in argv:
        say(__version__)
        return

    import deploy_goggles3 as deploy
    import eyepiece_pc

    say('== Shramko Goggles Link %s ==' % __version__)
    log_only(environment_report())
    adb = deploy.Adb(deploy.find_adb())
    stream_args = ['--source', 'desktop', '--keyframe-seconds', '1', '--headtrack', '--quiet']
    stream_args += [a for a in argv if a.startswith('--encoder') or a.startswith('--capture')
                    or a.startswith('--fps') or a.startswith('--frames') or a.startswith('--display')]
    args = eyepiece_pc.parse_args(stream_args)
    state = {'n': 0}

    def on_stats(line):
        state['n'] += 1
        console_status(line)
        if state['n'] % 10 == 1:
            log_only(line)

    def on_picture(capture, encoder, fps, stats):
        say()
        say('READY: the goggles are showing your screen (%d frames on their display so far).' % stats['shown'])
        say('Put the goggles on. Leave this window open; close it or press Ctrl+C to stop.')
        say()
        log_only('picture confirmed: %s + %s at %d fps' % (capture, encoder, fps))

    args.on_stats = on_stats
    args.on_picture = on_picture
    args.on_goggles_log = lambda line: log_only('[goggles] ' + line)

    rounds = 0
    while True:
        rounds += 1
        reach_service_mode(adb, first=(rounds == 1))
        say('Service mode is on. Installing the receiver in the goggles...')
        try:
            deploy.deploy(adb, log=log_only)
        except (RuntimeError, SystemExit) as e:
            if not adb.find_goggles() and rounds < 5:
                say('The goggles went away during setup. Starting over...')
                time.sleep(2)
                continue
            raise Fatal('Setting up the receiver in the goggles failed: %s\n'
                        '  Switch the goggles off and on, connect them again and run this program again.\n'
                        '  If it repeats, send us the report file named below - it has the firmware version.' % e)
        say('Receiver is running. Starting the picture...')
        try:
            eyepiece_pc.run(args, log=say)
            return
        except eyepiece_pc.GogglesLost as e:
            say()
            say('The connection to the goggles ended (%s).' % e)
            if '--once' in argv:
                return
            say('Leave this window open: the picture comes back by itself when the goggles are there again.')
            time.sleep(3)
        except eyepiece_pc.StreamError as e:
            raise Fatal('%s\n  This Mac could not encode the screen. Check that your terminal has Screen\n'
                        '  Recording permission (System Settings -> Privacy & Security -> Screen Recording)\n'
                        '  and run this program again.' % e)


def run():
    code = 0
    try:
        main()
    except KeyboardInterrupt:
        say('\nStopped.')
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        if code and not isinstance(e.code, int) and e.code is not None:
            say('\nProblem: %s' % e.code)
    except Fatal as e:
        code = 1
        say('\nProblem: %s' % e)
    except Exception as e:  # noqa: BLE001
        code = 1
        import traceback
        log_only(traceback.format_exc())
        say('\nUnexpected problem: %s' % e)
    if code and LOG['path']:
        say('\nA report of this run was saved here:\n  %s' % LOG['path'])
        say('If it keeps happening, send that file to us: %s' % ISSUES)
    return code


if __name__ == '__main__':
    sys.exit(run())
