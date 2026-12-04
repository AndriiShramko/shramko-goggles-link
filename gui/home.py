"""Lane A: `home.*` of the JS API (gui/jsapi.HomeApi). Home: one Start/Stop, live numbers, state.

Every session goes through `Session.run_session` (gui/stream.py); Stop is `Session.clean_stop('button')` (S1).
`start(opts)` builds exactly the options the console gets for the same choice: `--preset X --monitor M
--goggles NAME`, over the options the program was started with (`--gui --preset fps` keeps `--preset fps` unless
Home picks another preset). Picture / Diagnostics / About / settings (stage A4) answer `not_ready` until they land.
"""
import os
import subprocess
import sys

from gui import jsapi as js

PRESETS = ('latency', 'fps', 'quality')
VALUE_OPTIONS = {'preset': '--preset', 'monitor': '--monitor', 'goggles': '--goggles'}
NOT_READY = 'This part of the window comes in the next step.'


def set_option(options, flag, value):
    """`options` with `flag value` replaced (or appended); both the `--flag value` and `--flag=value` forms."""
    out, i = [], 0
    while i < len(options):
        a = options[i]
        if a == flag:
            i += 2
            continue
        if a.startswith(flag + '='):
            i += 1
            continue
        out.append(a)
        i += 1
    return out + [flag, str(value)]


def start_options(opts, base_options=()):
    """The launcher options for Home's Start: base options of this program run, then Home's choices."""
    opts = opts or {}
    if not isinstance(opts, dict):
        raise ValueError('start options must be an object')
    out = [str(a) for a in base_options]
    unknown = sorted(set(opts) - set(VALUE_OPTIONS))
    if unknown:
        raise ValueError('unknown start option %s' % unknown[0])
    preset = opts.get('preset')
    if preset not in (None, '') and preset not in PRESETS:
        raise ValueError('unknown preset %r' % (preset,))
    for key in ('preset', 'monitor', 'goggles'):
        v = opts.get(key)
        if v in (None, ''):
            continue
        v = str(v).strip()
        if not v or v.startswith('-') or '\n' in v:
            raise ValueError('bad value for %s' % key)
        out = set_option(out, VALUE_OPTIONS[key], v)
    return out


class HomeApi(js.HomeApi):

    def __init__(self, session, bus, base_options=(), version=''):
        self._session, self._bus = session, bus
        self._base = [str(a) for a in base_options]
        self._version = version

    def start(self, opts):
        try:
            options = start_options(opts, self._base)
        except ValueError as e:
            return js.fail('invalid', str(e))
        return self._session.run_session('picture', options)

    def stop(self):
        return self._session.clean_stop('button')

    def status(self):
        last = self._bus.last.get('status') or {'state': 'idle', 'kind': None, 'text': 'Ready.'}
        return js.ok(state=last.get('state'), kind=last.get('kind'), text=last.get('text', ''),
                     version=self._version, busy=self._session.busy())

    def stats(self):
        return js.ok(stats=self._bus.last.get('stats') or {})

    def environment(self):
        try:
            import shramko_goggles_link as sl
            return js.ok(text=sl.environment_report())
        except Exception as e:  # noqa: BLE001
            return js.fail('failed', 'The diagnostics could not be read: %s' % e)

    def monitors(self):
        return js.fail('not_ready', NOT_READY)

    def get_settings(self):
        return js.fail('not_ready', NOT_READY)

    def set_settings(self, values):
        return js.fail('not_ready', NOT_READY)

    def about(self):
        try:
            import notices
            import shramko_goggles_link as sl
            text = sl.notice(notices.ABOUT) if hasattr(sl, 'notice') else notices.ABOUT
        except Exception:  # noqa: BLE001
            text = ''
        return js.ok(version=self._version, text=text or '', contributors=[], links={})

    def uninstall(self):
        return self._session.run_session('uninstall', ['--uninstall'])

    def restore_usb(self):
        return self._session.run_session('restore_usb', ['--restore-usb'])

    def open_logs(self):
        try:
            import feedback
            folder = str(feedback.base_dir())
            if os.name == 'nt':
                os.startfile(folder)  # noqa: S606 - Explorer on the program's own folder
            else:
                subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', folder])
            return js.ok(path=folder)
        except Exception as e:  # noqa: BLE001
            return js.fail('failed', 'The log folder could not be opened: %s' % e)
