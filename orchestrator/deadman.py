"""What the PC does when it is closed without Ctrl+C (lane t1-d).

Closing the console window, logging off and shutting Windows down give a console program about 5 s
before Windows ends it; the clean stop (deploy_goggles3.stop_receiver) takes 5-11 s. So this handler
does not try the clean stop: it sends the goggles one short command (deploy_goggles3.request_stop: the
watchdog on the goggles does the stop at once) and ends the process within EXIT_BUDGET_S. When even
that command does not get through (cable pulled, PC asleep, killed by force), the watchdog acts by
itself after its no-client timeout.

Handled: Windows CTRL_CLOSE / CTRL_LOGOFF / CTRL_SHUTDOWN / CTRL_BREAK (SetConsoleCtrlHandler through
ctypes), SIGBREAK, SIGTERM, and SIGHUP on macOS and Linux. Ctrl+C is left to the normal path
(KeyboardInterrupt -> the clean stop in the launcher's finally). Note from the Windows docs: a console
program that has loaded user32.dll does not get LOGOFF and SHUTDOWN; then the watchdog's timeout covers it.
"""
import os
import signal
import threading
import time

CTRL_C, CTRL_BREAK, CTRL_CLOSE, CTRL_LOGOFF, CTRL_SHUTDOWN = 0, 1, 2, 5, 6
EVENT_NAMES = {CTRL_BREAK: 'Ctrl+Break', CTRL_CLOSE: 'the window was closed', CTRL_LOGOFF: 'Windows log-off',
               CTRL_SHUTDOWN: 'Windows shutdown'}
EXIT_BUDGET_S = 3.0          # from the event to os._exit; Windows allows about 5 s
REQUEST_TIMEOUT_S = 2.5      # the one adb command gets at most this long
EXIT_CODE = 130

_KEEP = []                   # the ctypes callback must stay referenced while installed


class Deadman:
    """request(why): send the stop request if a receiver of this session runs, then exit.
    active() -> bool says whether the goggles have our receiver (deploy_goggles3.SESSION)."""

    def __init__(self, send, active, log=print, exit=os._exit, budget_s=EXIT_BUDGET_S,
                 request_timeout_s=REQUEST_TIMEOUT_S):
        self.send, self.active, self.log, self.exit = send, active, log, exit
        self.budget_s, self.request_timeout_s = budget_s, request_timeout_s
        self.fired = threading.Event()

    def _send(self, result):
        try:
            self.send(self.request_timeout_s)
            result['ok'] = True
        except Exception as e:  # noqa: BLE001 - the watchdog's timeout is the fallback
            result['err'] = str(e)[:200]

    def request(self, why):
        if self.fired.is_set():       # a second event while the first one is being handled
            return
        self.fired.set()
        t0 = time.monotonic()
        try:
            if self.active():
                result = {}
                th = threading.Thread(target=self._send, args=(result,), daemon=True)
                th.start()
                th.join(max(0.1, self.budget_s - 0.3))
                if result.get('ok'):
                    self._say(f'{why}: asked the goggles to return to their own state now')
                else:
                    self._say(f'{why}: the goggles did not take the stop request '
                              f'({result.get("err", "no answer in time")}); they return to their own '
                              'state by themselves within about 20 s')
            else:
                self._say(f'{why}: nothing of ours runs on the goggles')
        except Exception:  # noqa: BLE001 - never block the exit
            pass
        self._say('exit after %.1f s' % (time.monotonic() - t0))
        self.exit(EXIT_CODE)

    def _say(self, text):
        try:
            self.log(text)
        except Exception:  # noqa: BLE001
            pass

    # -- Windows console events -----------------------------------------------------------------
    def on_ctrl(self, ctrl_type):
        """HandlerRoutine body. False for Ctrl+C (the normal KeyboardInterrupt path); for the other
        events the request, then exit (does not return when exit is os._exit)."""
        if ctrl_type == CTRL_C:
            return False
        self.request(EVENT_NAMES.get(ctrl_type, f'console event {ctrl_type}'))
        return True

    def on_signal(self, signum, _frame=None):
        try:
            name = signal.Signals(signum).name
        except ValueError:
            name = str(signum)
        self.request(f'signal {name}')


def install(adb, active, log=print, request_stop=None):
    """Install the handlers for this process. request_stop(adb, timeout) defaults to
    deploy_goggles3.request_stop. Returns the Deadman (tests call its methods directly)."""
    if request_stop is None:
        import deploy_goggles3
        request_stop = deploy_goggles3.request_stop
    dm = Deadman(lambda timeout: request_stop(adb, timeout=timeout), active, log=log)
    if os.name == 'nt':
        try:
            import ctypes
            from ctypes import wintypes
            proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)
            cb = proto(lambda t: bool(dm.on_ctrl(t)))
            if ctypes.windll.kernel32.SetConsoleCtrlHandler(cb, True):
                _KEEP.append(cb)
        except Exception as e:  # noqa: BLE001
            log(f'console close handler not installed ({e}); the watchdog on the goggles still covers it')
    for name in ('SIGBREAK', 'SIGTERM', 'SIGHUP'):
        sig = getattr(signal, name, None)
        if sig is None:
            continue
        try:
            signal.signal(sig, dm.on_signal)
        except (ValueError, OSError):      # not the main thread, or not allowed here
            pass
    return dm
