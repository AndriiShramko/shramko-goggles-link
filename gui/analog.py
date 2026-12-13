"""Lane analog (gui/jsapi.AnalogApi). The Analog FPV panel's "Try it now" button (owner 12.12: "so the user
doesn't go off to another page"): downloads the sibling project's pinned one-click release, verifies it, and runs
its own, untouched launcher.ps1 in the background, in this window, instead of only linking to the project page.

What is reused instead of downloaded again: this program's own adb (orchestrator/deploy_goggles3.find_adb, best
effort: copied into the package's own ANALOG_ADB tools folder only when found, never required) and, on a frozen
build, this program's own executable as the package's `-GogglesLinkSetup` (the one-click scripts already read that
flag instead of looking for a separate installer in Downloads). Everything else — download, SHA-256 check, the
actual start, the restore, the report zip — stays the pinned v0.3.1 one-click package's own, tested logic
(release/oneclick in AndriiShramko/shramko-analog-fpv-link); nothing of it is re-implemented here.

Stop (12.12, after a live-goggles check found it unsafe, see HW-QUEUE HWQ-GGL-ANALOG-BUTTON-1): the package's own
start script already restores itself on SIGTERM or Ctrl-C (its own EXIT trap) and `oneclick_run.sh start` already
waits for it and runs the restore itself if it did not — this is the SAME, already-tested path a human uses by
pressing Enter in the status window. Stop must use that path (signal the recorded child pid, then wait for its own
summary.txt), never a second, separate `analog_stop.sh` invocation while the first one is still alive: that one
loses the lock race and leaves the goggles mid-change (confirmed on real Goggles 3, two restores running at once,
"NOT FULLY RESTORED"). The direct `-StopOnly` path stays, but only once the recorded pid is confirmed gone.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

import gui._ed25519 as ed25519
import gui.jsapi as js

ANALOG_REPO = 'https://github.com/AndriiShramko/shramko-analog-fpv-link'
DISCLAIMER_URL = ANALOG_REPO + '/blob/main/DISCLAIMER.md'
ISSUES_URL = ANALOG_REPO + '/issues'

# The owner's signing key for analog-manifest.json (gui/_ed25519.py verifies it; the matching
# private key never leaves the owner's machine, see release/sign_manifest.py in the analog repo).
ANALOG_MANIFEST_PUBKEY = bytes.fromhex('a4e84f41879d8f2e76a616d1dd4efe615136be3a72c770658a84e0ff20b05400')
MANIFEST_URL = ANALOG_REPO + '/releases/latest/download/analog-manifest.json'
MANIFEST_SIG_URL = MANIFEST_URL + '.sig'

# Offline fallback only (13.12: the button must not depend on a pinned analog version, so a
# release never needs a Goggles Link rebuild to be picked up) - used only when the manifest
# itself cannot be fetched at all (no network, GitHub unreachable), never after a manifest or a
# download has been seen and failed to verify.
FALLBACK_TAG = 'v0.3.1-alpha-oneclick'
FALLBACK_ZIP_NAME = 'Shramko-Analog-FPV-Link-oneclick-v0.3.1-alpha.zip'
FALLBACK_SHA256 = '9198c795008b288470b5d296d4908bb473a560d2c83a6346d66b5bd1bd1200d9'
FALLBACK_URL = '%s/releases/download/%s/%s' % (ANALOG_REPO, FALLBACK_TAG, FALLBACK_ZIP_NAME)
FALLBACK_MIN_GGL_VERSION = '0.0.0'

DOWNLOAD_TIMEOUT_S = 120
STOP_TIMEOUT_S = 180
RUN_DIR_TIMEOUT_S = 30
CHUNK = 1 << 20

DISCLAIMER_TEXT = (
    "Alpha, at your own risk. It is not made or supported by DJI. It runs a quiet check of Shramko Goggles Link "
    "to switch the goggles to service mode, and writes to the goggles' /vendor partition; that write keeps a "
    "SHA-256 backup and a tested restore, done automatically when you stop it or close this window, with a "
    "recovery path (reinstalling the DJI firmware) if the goggles do not come back. Read the full text before "
    "you start it.")

# Plain words for an exit code when the run's own RESULT.txt is not there to say it better (same wording the
# package's own oneclick_run.sh prints for these codes).
RC_TEXT = {
    0: 'The run finished.',
    130: 'The run was stopped.',
    2: 'No video: is the drone on, with an analog camera set to NTSC, one to three metres from the goggles?',
}


class AnalogApi:
    """The real lane. `session` is lane A's stream.Session (read only, to refuse a clash with a picture); `emit`
    is Bus.emit, unused today (the panel polls status() instead of listening for an event — a push event is a
    reasonable follow-up, not needed for a first version)."""

    def __init__(self, session, emit):
        self._session = session
        self._emit = emit
        self._lock = threading.Lock()
        self._state = {'state': 'idle', 'text': '', 'report_zip': None}
        self._paths = None    # set after a start: {'launcher', 'tools_dir', 'runs_dir', 'lock_dir'}
        self._run_dir = None  # the live run's own folder, found by _watch_run_dir once oneclick_run.sh creates it

    # -- paths -----------------------------------------------------------------------------------------------
    def _base_dir(self):
        root = os.environ.get('LOCALAPPDATA') or str(Path.home())
        return Path(root) / 'ShramkoGogglesLink' / 'analog'

    # -- the contract ------------------------------------------------------------------------------------------
    def disclaimer(self):
        return js.ok(text=DISCLAIMER_TEXT, url=DISCLAIMER_URL, version=FALLBACK_TAG)

    def devices(self):
        try:
            import winpnp
            import device_profiles as dp
        except Exception as e:  # noqa: BLE001
            return js.fail('failed', 'The USB list could not be read: %s' % e)
        try:
            devs = winpnp.dji_devices()
        except Exception as e:  # noqa: BLE001
            return js.fail('failed', 'The USB list could not be read: %s' % e)
        for d in devs or []:
            if d.get('kind') == 'other':
                continue
            code, verdict = d.get('code'), d.get('verdict')
            path = dp.dispatch(code, verdict, experimental=True)
            prof = dp.PROFILES.get(code)
            if path == 'receiver':
                return js.ok(supported=True, model=(prof.name if prof else 'DJI Goggles 3'), message='')
            if prof is not None:
                model = prof.name
            elif verdict == 'not_zv902':
                model = 'DJI Goggles 2 / Integra'
            else:
                model = 'an unrecognised DJI device'
            return js.ok(supported=False, model=model,
                         message='Not yet for %s. See the open issues: %s' % (model, ISSUES_URL))
        return js.ok(supported=False, model=None, message='')

    def status(self):
        with self._lock:
            s = dict(self._state)
        return js.ok(**s)

    def start(self, risk_ack):
        if risk_ack is not True:
            return js.fail('risk_not_accepted', 'Accept the risk notice first.')
        if os.name != 'nt':
            return js.fail('unsupported', "The in-app Analog receiver needs Windows for now; "
                                          "on another OS use the project page link instead.")
        try:
            if self._session.busy():
                return js.fail('busy', 'Stop the current picture or session first.')
        except Exception:  # noqa: BLE001 - a Session stub (tests): treat as not busy
            pass
        with self._lock:
            if self._state['state'] in ('downloading', 'verifying', 'running', 'stopping'):
                return js.fail('busy', 'An analog run is already under way.')
            self._state = {'state': 'downloading', 'text': 'Downloading the one-click package...', 'report_zip': None}
        threading.Thread(target=self._run, name='analog-run', daemon=True).start()
        return js.ok(started=True)

    def stop(self):
        if not self._paths:
            return js.ok(text='Nothing is running.')
        threading.Thread(target=self._stop_now, args=('button',), name='analog-stop', daemon=True).start()
        with self._lock:
            self._state['state'] = 'stopping'
            self._state['text'] = 'Stopping and putting the goggles back to normal...'
        return js.ok(text=self._state['text'])

    def _clean_stop(self, reason):
        self._stop_now(reason)

    # -- the work, off the window thread ------------------------------------------------------------------------
    def _set(self, **kv):
        with self._lock:
            self._state.update(kv)

    def _run(self):
        try:
            base = self._base_dir()
            base.mkdir(parents=True, exist_ok=True)
            info = self._manifest()
            if self._version_tuple(info['min_ggl_version']) > self._version_tuple(self._ggl_version()):
                self._set(state='needs_update',
                           text='This analog release (%s) needs Shramko Goggles Link %s or newer; '
                                'update the app first.' % (info['version'], info['min_ggl_version']))
                return
            self._set(state='downloading', text='Downloading %s...' % info['version'])
            pkg_root = self._ensure_package(base, info['url'], info['sha256'])
            launcher = pkg_root / '_oneclick' / 'launcher.ps1'
            if not launcher.is_file():
                self._set(state='error', text='The downloaded package is missing _oneclick/launcher.ps1.')
                return
            tools_dir = base / 'tools'
            runs_dir = base / 'runs'
            lock_dir = base / 'lock'
            tools_dir.mkdir(parents=True, exist_ok=True)
            runs_dir.mkdir(parents=True, exist_ok=True)
            with self._lock:
                self._run_dir = None
            self._paths = {'launcher': launcher, 'tools_dir': tools_dir, 'runs_dir': runs_dir, 'lock_dir': lock_dir}
            self._reuse_adb(tools_dir)
            ggl_setup = [str(sys.executable)] if getattr(sys, 'frozen', False) else []
            cmd = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden',
                   '-File', str(launcher), '-AcceptRisk', '-NoPause',
                   '-ToolsDir', str(tools_dir), '-RunsDir', str(runs_dir)]
            if ggl_setup:
                cmd += ['-GogglesLinkSetup', ggl_setup[0]]
            prior_state = self._read_state_file(runs_dir)
            threading.Thread(target=self._watch_run_dir, args=(runs_dir, prior_state),
                             name='analog-watch', daemon=True).start()
            self._set(state='running',
                       text='Running %s (a status window may open for the live picture)...' % info['version'])
            env = dict(os.environ, ANALOG_LOCK=self._posix(lock_dir))
            rc = self._stream(cmd, env)
            with self._lock:
                run_dir = self._run_dir
            zip_path = self._latest_report(runs_dir)
            state, text = self._final_text_and_state(run_dir, rc)
            self._set(state=state, text=text, report_zip=zip_path)
        except Exception as e:  # noqa: BLE001 - never leaves the window without a plain-words state
            self._set(state='error', text='Could not run it: %s' % e)

    # -- the manifest: fetched fresh every run, so a new analog release needs no Goggles Link rebuild -------------
    @staticmethod
    def _fallback_manifest():
        return {'tag': FALLBACK_TAG, 'zip_name': FALLBACK_ZIP_NAME, 'url': FALLBACK_URL,
                'sha256': FALLBACK_SHA256, 'version': FALLBACK_TAG,
                'min_ggl_version': FALLBACK_MIN_GGL_VERSION}

    @staticmethod
    def _version_tuple(v):
        try:
            return tuple(int(p) for p in str(v).lstrip('v').split('.')[:3])
        except ValueError:
            raise RuntimeError('not a plain X.Y.Z version: %r' % (v,)) from None

    @staticmethod
    def _ggl_version():
        import shramko_goggles_link as sl
        return sl.__version__

    def _manifest(self):
        """The current release's manifest: tag/zip_name/url/sha256/version/min_ggl_version, verified against
        ANALOG_MANIFEST_PUBKEY. Falls back to the pinned FALLBACK_* values only when the manifest itself cannot
        be fetched at all (no network); once a manifest IS fetched, a bad signature or a malformed field is an
        error, not a silent fallback - security rule item 1's whole point is that this fetch is as trustworthy
        as a rebuild would have been, so a fetch that answers but fails verification must not be treated as if
        it never answered."""
        try:
            with urllib.request.urlopen(MANIFEST_URL, timeout=DOWNLOAD_TIMEOUT_S) as r:
                manifest_bytes = r.read()
            with urllib.request.urlopen(MANIFEST_SIG_URL, timeout=DOWNLOAD_TIMEOUT_S) as r:
                sig_bytes = r.read()
        except Exception:  # noqa: BLE001 - no network reachable at all: use the offline fallback
            return self._fallback_manifest()
        if not ed25519.verify(ANALOG_MANIFEST_PUBKEY, manifest_bytes, sig_bytes):
            raise RuntimeError('the release manifest signature does not verify; refusing it')
        try:
            info = json.loads(manifest_bytes.decode('utf-8'))
            for key in ('tag', 'zip_name', 'url', 'sha256', 'version', 'min_ggl_version'):
                if not isinstance(info.get(key), str) or not info[key]:
                    raise KeyError(key)
            self._version_tuple(info['min_ggl_version'])  # malformed version -> raises here, not mid-run
        except RuntimeError:
            raise
        except Exception as e:
            raise RuntimeError('the release manifest is malformed: %s' % e) from e
        return info

    def _ensure_package(self, base, zip_url, zip_sha256):
        zip_path = base / 'pkg.zip'
        if not (zip_path.is_file() and self._sha256(zip_path) == zip_sha256):
            self._set(state='downloading', text='Downloading the one-click package...')
            tmp = base / 'pkg.zip.tmp'
            with urllib.request.urlopen(zip_url, timeout=DOWNLOAD_TIMEOUT_S) as r, open(tmp, 'wb') as f:
                while True:
                    chunk = r.read(CHUNK)
                    if not chunk:
                        break
                    f.write(chunk)
            self._set(state='verifying', text='Verifying the download...')
            got = self._sha256(tmp)
            if got != zip_sha256:
                tmp.unlink(missing_ok=True)
                raise RuntimeError('the downloaded file does not match the manifest SHA-256 (got %s); '
                                   'deleted it' % got)
            tmp.replace(zip_path)
        extract_dir = base / 'pkg'
        marker = base / 'pkg.sha256'
        if not (marker.is_file() and marker.read_text(encoding='utf-8').strip() == zip_sha256):
            if extract_dir.is_dir():
                shutil.rmtree(extract_dir, ignore_errors=True)
            with zipfile.ZipFile(zip_path) as z:
                z.extractall(extract_dir)
            marker.write_text(zip_sha256, encoding='utf-8')
        tops = [p for p in extract_dir.iterdir() if p.is_dir()]
        return tops[0] if len(tops) == 1 else extract_dir

    @staticmethod
    def _sha256(path):
        h = hashlib.sha256()
        with open(path, 'rb') as f:
            while True:
                chunk = f.read(CHUNK)
                if not chunk:
                    break
                h.update(chunk)
        return h.hexdigest()

    @staticmethod
    def _posix(path):
        return str(path).replace('\\', '/')

    @staticmethod
    def _reuse_adb(tools_dir):
        """Best effort only: if its SHA-256 does not match what the package's own manifest pins, launcher.ps1
        quietly re-downloads adb itself (same as it does with nothing pre-placed); this is never required."""
        try:
            from orchestrator import deploy_goggles3 as deploy
            adb = deploy.find_adb(log=lambda *a, **k: None)
        except BaseException:  # noqa: BLE001 - find_adb raises SystemExit when nothing answers
            return
        if not adb:
            return
        try:
            dest = tools_dir / 'adb' / 'platform-tools' / 'adb.exe'
            if not dest.is_file():
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(adb, dest)
        except Exception:  # noqa: BLE001
            pass

    def _stream(self, cmd, env=None):
        flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             creationflags=flags, env=env)
        for line in p.stdout:
            line = line.strip()
            if line:
                self._set(text=line)
        return p.wait()

    @staticmethod
    def _latest_report(runs_dir):
        try:
            zips = sorted(runs_dir.glob('analog-report-*.zip'), key=lambda p: p.stat().st_mtime, reverse=True)
        except OSError:
            return None
        return str(zips[0]) if zips else None

    @staticmethod
    def _latest_run_subdir(runs_dir, suffix=''):
        try:
            subs = [p for p in runs_dir.iterdir() if p.is_dir() and p.name.endswith(suffix)]
            subs.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        except OSError:
            return None
        return subs[0] if subs else None

    # -- the live run's own folder: discovered, never guessed (oneclick_run.sh names it by a timestamp it picks) --
    @staticmethod
    def _read_state_file(runs_dir):
        try:
            return (runs_dir / 'last_run.state').read_text(encoding='utf-8', errors='ignore').strip()
        except OSError:
            return ''

    def _watch_run_dir(self, runs_dir, prior_state):
        deadline = time.monotonic() + RUN_DIR_TIMEOUT_S
        while time.monotonic() < deadline:
            text = self._read_state_file(runs_dir)
            if text != prior_state and text.startswith('started '):
                with self._lock:
                    self._run_dir = Path(text[len('started '):].strip())
                return
            time.sleep(0.3)

    # -- reading the run's own truth: summary.txt / RESULT.txt, never our own guess of what happened -------------
    @staticmethod
    def _restore_status(run_dir):
        """'restored' | 'not_restored' | 'unknown', read from the run's own summary.txt. Never 'restored' on
        anything but that exact word, and 'NOT FULLY RESTORED' always wins (owner 12.12: a goggles check found
        the app saying "back to normal" when the real restore had failed)."""
        if not run_dir:
            return 'unknown'
        try:
            text = (run_dir / 'summary.txt').read_text(encoding='utf-8', errors='ignore')
        except OSError:
            return 'unknown'
        if 'NOT FULLY RESTORED' in text:
            return 'not_restored'
        if 'RESTORED' in text:
            return 'restored'
        return 'unknown'

    @staticmethod
    def _read_result_text(run_dir):
        if not run_dir:
            return None
        try:
            text = (run_dir / 'RESULT.txt').read_text(encoding='utf-8', errors='ignore').strip()
        except OSError:
            return None
        return text or None

    def _final_text_and_state(self, run_dir, rc=None):
        restore = self._restore_status(run_dir)
        result_text = self._read_result_text(run_dir)
        fallback = RC_TEXT.get(rc) if rc is not None else None
        if restore == 'restored':
            return 'done', (result_text or fallback or 'The goggles are back to normal.')
        text = result_text or fallback or 'The run ended without a confirmed restore.'
        if 'off and on' not in text.lower():
            text += ' Switch the goggles off and on to be sure.'
        return 'error', text

    # -- stopping: signal the live run first; a second, separate stop only once it is confirmed gone -------------
    @staticmethod
    def _read_child_pid(run_dir):
        if not run_dir:
            return None
        try:
            return int((run_dir / '.child.pid').read_text(encoding='utf-8', errors='ignore').strip())
        except (OSError, ValueError):
            return None

    @staticmethod
    def _pid_alive(pid):
        """True when unsure: a stop must never treat a live run as dead and race it."""
        try:
            flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0
            out = subprocess.run(['tasklist', '/FI', 'PID eq %d' % pid, '/NH'], timeout=10,
                                 capture_output=True, text=True, creationflags=flags).stdout
            return str(pid) in out
        except Exception:  # noqa: BLE001
            return True

    @staticmethod
    def _find_bash():
        """The same Git Bash launcher.ps1 itself would use (its own discovery order), so the stop signal reaches
        the run through the identical runtime, not a possibly different one."""
        for c in (Path(os.environ.get('ProgramFiles', r'C:\Program Files')) / 'Git' / 'usr' / 'bin' / 'bash.exe',
                  Path(os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)')) / 'Git' / 'usr' / 'bin' / 'bash.exe',
                  Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs' / 'Git' / 'usr' / 'bin' / 'bash.exe'):
            if c.is_file():
                return c
        found = shutil.which('bash')
        return Path(found) if found else None

    def _signal_graceful_stop(self, pid):
        """The same TERM the status window's own watcher sends on Enter (oneclick_run.sh: `kill -TERM
        "$(cat .child.pid)"`), which the start script's own EXIT trap turns into its own tested restore. Never a
        second analog_stop.sh invocation while this one is still alive: that loses the lock race (HWQ-GGL-ANALOG-
        BUTTON-1, 12.12, real Goggles 3: "NOT FULLY RESTORED")."""
        bash = self._find_bash()
        if not bash:
            return False
        try:
            flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0
            subprocess.run([str(bash), '-c', 'kill -TERM %d' % pid], timeout=15,
                           capture_output=True, text=True, creationflags=flags)
            return True
        except Exception:  # noqa: BLE001
            return False

    def _wait_for_terminal(self, run_dir, timeout_s):
        if not run_dir:
            return None
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self._restore_status(run_dir) != 'unknown':
                break
            time.sleep(1.0)
        return run_dir

    def _clear_stale_lock(self, paths, pid):
        """Only once the recorded pid is confirmed gone — never while it might still be live (that would race
        the still-running restore). The lock folder is the one this program itself pointed ANALOG_LOCK at, so its
        path is exact, not guessed from bash's own $TMP."""
        lock_dir = paths.get('lock_dir')
        if not lock_dir or not lock_dir.is_dir():
            return
        if pid is not None and self._pid_alive(pid):
            return
        try:
            (lock_dir / 'owner').unlink(missing_ok=True)
            lock_dir.rmdir()
        except OSError:
            pass

    def _run_direct_stop(self, paths):
        flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0
        cmd = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden',
               '-File', str(paths['launcher']), '-StopOnly', '-NoPause',
               '-ToolsDir', str(paths['tools_dir']), '-RunsDir', str(paths['runs_dir'])]
        env = dict(os.environ, ANALOG_LOCK=self._posix(paths['lock_dir']))
        try:
            subprocess.run(cmd, timeout=STOP_TIMEOUT_S, capture_output=True, text=True, creationflags=flags, env=env)
        except Exception:  # noqa: BLE001
            pass
        return self._latest_run_subdir(paths['runs_dir'], suffix='-stop')

    def _stop_now(self, reason):
        paths = self._paths
        if not paths:
            self._set(state='idle', text='Nothing is running.')
            return
        with self._lock:
            run_dir = self._run_dir
        pid = self._read_child_pid(run_dir)
        if pid is not None and self._pid_alive(pid):
            if not self._signal_graceful_stop(pid):
                self._set(state='error', text='Could not reach the running start script to stop it. '
                                              'Switch the goggles off and on to be sure.')
                return
            final_dir = self._wait_for_terminal(run_dir, STOP_TIMEOUT_S)
        else:
            self._clear_stale_lock(paths, pid)
            final_dir = self._run_direct_stop(paths)
        zip_path = self._latest_report(paths['runs_dir'])
        state, text = self._final_text_and_state(final_dir)
        self._set(state=state, text='Stopped (%s). %s' % (reason, text), report_zip=zip_path)
