"""Find Chrome or Edge, start it with its own profile folder and a random debugging port, close it cleanly.

The debugging port is chosen by the browser itself (`--remote-debugging-port=0`) and read from the
`DevToolsActivePort` file in our profile folder; it listens on 127.0.0.1 only. We never touch the user's own
browser profile and never kill a process we did not start: "ours" means started by us, or carrying our
profile folder in its command line.
"""
import os
import shutil
import subprocess
import sys
import time

from . import cdp_ws

_WIN = os.name == 'nt'
_NOWINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def find_browser():
    """Path of Chrome, else Edge, else None."""
    cands = []
    if _WIN:
        roots = [os.environ.get(k) for k in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA')]
        roots = [r for r in roots if r]
        for r in roots:
            cands.append(os.path.join(r, 'Google', 'Chrome', 'Application', 'chrome.exe'))
        for r in roots:
            cands.append(os.path.join(r, 'Microsoft', 'Edge', 'Application', 'msedge.exe'))
    else:
        for n in ('google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'microsoft-edge'):
            p = shutil.which(n)
            if p:
                cands.append(p)
        if sys.platform == 'darwin':
            cands += ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
                      '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge']
    for p in cands:
        if os.path.isfile(p):
            return p
    return None


def process_ids_with_profile(profile_dir):
    """Pids of running processes whose command line holds our profile folder (browser and its helpers)."""
    needle = os.path.abspath(profile_dir)
    try:
        if _WIN:
            ps = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and "
                  "$_.CommandLine.Contains($env:W360_NEEDLE) } | ForEach-Object { $_.ProcessId }")
            out = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', ps],
                                 capture_output=True, text=True, timeout=30, creationflags=_NOWINDOW,
                                 env=dict(os.environ, W360_NEEDLE=needle)).stdout
            return sorted(int(x) for x in out.split() if x.strip().isdigit())
        out = subprocess.run(['ps', '-eo', 'pid=,args='], capture_output=True, text=True, timeout=15).stdout
        return sorted(int(ln.split(None, 1)[0]) for ln in out.splitlines() if needle in ln)
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


class Browser:
    """One browser process tree of ours. Use `Browser.launch(...)`; `close()` is safe to call twice."""

    def __init__(self, proc, profile_dir, port, exe, own_profile):
        self.proc, self.profile_dir, self.port, self.exe = proc, profile_dir, port, exe
        self._own_profile = own_profile
        self.closed = False

    @classmethod
    def launch(cls, profile_dir, url='about:blank', headless=False, exe=None, window_size=None,
               extra_args=(), start_timeout=20.0):
        exe = exe or find_browser()
        if not exe:
            raise FileNotFoundError('neither Chrome nor Edge found')
        profile_dir = os.path.abspath(profile_dir)
        os.makedirs(profile_dir, exist_ok=True)
        port_file = os.path.join(profile_dir, 'DevToolsActivePort')
        if os.path.exists(port_file):
            os.remove(port_file)
        args = [exe, '--remote-debugging-port=0', '--remote-debugging-address=127.0.0.1',
                '--user-data-dir=' + profile_dir, '--no-first-run', '--no-default-browser-check',
                '--autoplay-policy=no-user-gesture-required', '--disable-backgrounding-occluded-windows',
                '--disable-renderer-backgrounding', '--disable-background-timer-throttling']
        if headless:
            args.append('--headless=new')
        if window_size:
            args.append('--window-size=%d,%d' % window_size)
        args += list(extra_args)
        args.append(url)
        proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, creationflags=_NOWINDOW if headless else 0)
        b = cls(proc, profile_dir, None, exe, False)
        try:
            b.port = b._wait_port(port_file, start_timeout)
        except Exception:
            b.close()
            raise
        return b

    def _wait_port(self, port_file, timeout):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.proc.poll() is not None:
                raise RuntimeError('browser exited at start (code %s)' % self.proc.returncode)
            try:
                with open(port_file, encoding='ascii') as f:
                    port = int(f.readline().strip())
                cdp_ws.http_json(port, '/json/version', timeout=2.0)
                return port
            except (OSError, ValueError):
                time.sleep(0.05)
        raise RuntimeError('browser did not open its debugging port in %.0f s' % timeout)

    def connect_page(self):
        return cdp_ws.connect_page(self.port)

    def pids(self):
        return process_ids_with_profile(self.profile_dir)

    def close(self, timeout=8.0):
        """Ask the browser to quit; whatever of ours is left after `timeout` is ended by process tree."""
        if self.closed:
            return
        self.closed = True
        if self.port and self.proc.poll() is None:
            try:
                c = cdp_ws.connect_browser(self.port, timeout=3.0)
                try:
                    c.send('Browser.close', timeout=3.0)
                except cdp_ws.CDPError:
                    pass
                c.close()
            except Exception:
                pass
        try:
            self.proc.wait(timeout)
        except subprocess.TimeoutExpired:
            pass
        end = time.monotonic() + timeout
        while time.monotonic() < end and process_ids_with_profile(self.profile_dir):
            time.sleep(0.2)
        left = process_ids_with_profile(self.profile_dir)
        if self.proc.poll() is None:
            left = sorted(set(left) | {self.proc.pid})
        for pid in left:
            self._kill_tree(pid)
        try:
            self.proc.wait(3)
        except subprocess.TimeoutExpired:
            pass

    @staticmethod
    def _kill_tree(pid):
        try:
            if _WIN:
                subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'], capture_output=True, timeout=15,
                               creationflags=_NOWINDOW)
            else:
                os.kill(pid, 9)
        except (OSError, subprocess.SubprocessError):
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
