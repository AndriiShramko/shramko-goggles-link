"""Lane analog (gui/jsapi.AnalogApi). The Analog FPV panel's "Try it now" button (owner 12.12: "so the user
doesn't go off to another page"): downloads the sibling project's pinned one-click release, verifies it, and runs
its own, untouched launcher.ps1 in the background, in this window, instead of only linking to the project page.

What is reused instead of downloaded again: this program's own adb (orchestrator/deploy_goggles3.find_adb, best
effort: copied into the package's own ANALOG_ADB tools folder only when found, never required) and, on a frozen
build, this program's own executable as the package's `-GogglesLinkSetup` (the one-click scripts already read that
flag instead of looking for a separate installer in Downloads). Everything else — download, SHA-256 check, the
actual start, the restore, the report zip — stays the pinned v0.3.1 one-click package's own, tested logic
(release/oneclick in AndriiShramko/shramko-analog-fpv-link); nothing of it is re-implemented here.
"""
import hashlib
import os
import shutil
import subprocess
import sys
import threading
import urllib.request
import zipfile
from pathlib import Path

import gui.jsapi as js

RELEASE_TAG = 'v0.3.1-alpha-oneclick'
ZIP_NAME = 'Shramko-Analog-FPV-Link-oneclick-v0.3.1-alpha.zip'
ZIP_SHA256 = '9198c795008b288470b5d296d4908bb473a560d2c83a6346d66b5bd1bd1200d9'
ANALOG_REPO = 'https://github.com/AndriiShramko/shramko-analog-fpv-link'
DOWNLOAD_URL = '%s/releases/download/%s/%s' % (ANALOG_REPO, RELEASE_TAG, ZIP_NAME)
DISCLAIMER_URL = ANALOG_REPO + '/blob/main/DISCLAIMER.md'
ISSUES_URL = ANALOG_REPO + '/issues'
DOWNLOAD_TIMEOUT_S = 120
STOP_TIMEOUT_S = 180
CHUNK = 1 << 20

DISCLAIMER_TEXT = (
    "Alpha, at your own risk. It is not made or supported by DJI. It runs a quiet check of Shramko Goggles Link "
    "to switch the goggles to service mode, and writes to the goggles' /vendor partition; that write keeps a "
    "SHA-256 backup and a tested restore, done automatically when you stop it or close this window, with a "
    "recovery path (reinstalling the DJI firmware) if the goggles do not come back. Read the full text before "
    "you start it.")


class AnalogApi:
    """The real lane. `session` is lane A's stream.Session (read only, to refuse a clash with a picture); `emit`
    is Bus.emit, unused today (the panel polls status() instead of listening for an event — a push event is a
    reasonable follow-up, not needed for a first version)."""

    def __init__(self, session, emit):
        self._session = session
        self._emit = emit
        self._lock = threading.Lock()
        self._state = {'state': 'idle', 'text': '', 'report_zip': None}
        self._paths = None   # set after a start: {'launcher', 'tools_dir', 'runs_dir'}

    # -- paths -----------------------------------------------------------------------------------------------
    def _base_dir(self):
        root = os.environ.get('LOCALAPPDATA') or str(Path.home())
        return Path(root) / 'ShramkoGogglesLink' / 'analog'

    # -- the contract ------------------------------------------------------------------------------------------
    def disclaimer(self):
        return js.ok(text=DISCLAIMER_TEXT, url=DISCLAIMER_URL, version=RELEASE_TAG)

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
            pkg_root = self._ensure_package(base)
            launcher = pkg_root / '_oneclick' / 'launcher.ps1'
            if not launcher.is_file():
                self._set(state='error', text='The downloaded package is missing _oneclick/launcher.ps1.')
                return
            tools_dir = base / 'tools'
            runs_dir = base / 'runs'
            tools_dir.mkdir(parents=True, exist_ok=True)
            runs_dir.mkdir(parents=True, exist_ok=True)
            self._paths = {'launcher': launcher, 'tools_dir': tools_dir, 'runs_dir': runs_dir}
            self._reuse_adb(tools_dir)
            ggl_setup = [str(sys.executable)] if getattr(sys, 'frozen', False) else []
            cmd = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden',
                   '-File', str(launcher), '-AcceptRisk', '-NoPause',
                   '-ToolsDir', str(tools_dir), '-RunsDir', str(runs_dir)]
            if ggl_setup:
                cmd += ['-GogglesLinkSetup', ggl_setup[0]]
            self._set(state='running', text='Running (a status window may open for the live picture)...')
            rc = self._stream(cmd)
            zip_path = self._latest_report(runs_dir)
            if rc in (0, 130):
                text = 'The run finished.' if rc == 0 else 'The run was stopped; the goggles are back to normal.'
                self._set(state='done', text=text, report_zip=zip_path)
            else:
                self._set(state='error', text='The run ended with exit code %d. See the report zip for logs.' % rc,
                          report_zip=zip_path)
        except Exception as e:  # noqa: BLE001 - never leaves the window without a plain-words state
            self._set(state='error', text='Could not run it: %s' % e)

    def _ensure_package(self, base):
        zip_path = base / 'pkg.zip'
        if not (zip_path.is_file() and self._sha256(zip_path) == ZIP_SHA256):
            self._set(state='downloading', text='Downloading the one-click package...')
            tmp = base / 'pkg.zip.tmp'
            with urllib.request.urlopen(DOWNLOAD_URL, timeout=DOWNLOAD_TIMEOUT_S) as r, open(tmp, 'wb') as f:
                while True:
                    chunk = r.read(CHUNK)
                    if not chunk:
                        break
                    f.write(chunk)
            self._set(state='verifying', text='Verifying the download...')
            got = self._sha256(tmp)
            if got != ZIP_SHA256:
                tmp.unlink(missing_ok=True)
                raise RuntimeError('downloaded file does not match the pinned SHA-256 (got %s)' % got)
            tmp.replace(zip_path)
        extract_dir = base / 'pkg'
        marker = base / 'pkg.sha256'
        if not (marker.is_file() and marker.read_text(encoding='utf-8').strip() == ZIP_SHA256):
            if extract_dir.is_dir():
                shutil.rmtree(extract_dir, ignore_errors=True)
            with zipfile.ZipFile(zip_path) as z:
                z.extractall(extract_dir)
            marker.write_text(ZIP_SHA256, encoding='utf-8')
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

    def _stream(self, cmd):
        flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             creationflags=flags)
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

    def _stop_now(self, reason):
        paths = self._paths
        if not paths:
            self._set(state='idle', text='Nothing is running.')
            return
        try:
            flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0
            cmd = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden',
                   '-File', str(paths['launcher']), '-StopOnly', '-NoPause',
                   '-ToolsDir', str(paths['tools_dir']), '-RunsDir', str(paths['runs_dir'])]
            subprocess.run(cmd, timeout=STOP_TIMEOUT_S, capture_output=True, text=True, creationflags=flags)
            zip_path = self._latest_report(paths['runs_dir'])
            self._set(state='done', text='Stopped (%s). The goggles are back to normal.' % reason, report_zip=zip_path)
        except Exception as e:  # noqa: BLE001
            self._set(state='error', text='The stop did not finish cleanly: %s. '
                                          'Switch the goggles off and on to be sure.' % e)
