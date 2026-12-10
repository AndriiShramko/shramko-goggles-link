"""Simulator frame cap at the stream's rate, only while a stream runs.

The goggles show 100 (or 60) pictures per second. A sim that renders e.g. 240 fps on a 165 Hz
monitor is grabbed unevenly (some steps 6 ms, some 12 ms), which judders in the goggles; capped at
exactly the stream rate every step is the same. So the cap is set once the picture is up and the
pilot's own value is put back when the program stops (normal stop, Ctrl+C, closing the window
through deadman). If the program died anyway, the next start puts the old value back first.
A sim that is still open when the program stops keeps the cap in memory and saves it again: its
value goes back once it closes (a hidden helper waits for it) and stays noted until the next start.
Only a cap of this program is taken back: a value that is something else by then (the pilot set a new one, a driver
update or the sim reset it) stays.
A sim reads its settings at launch: start (or restart) it after the picture is up.

Every game on an NVIDIA graphics card: the driver's global "Max Frame Rate" (nvcap.py), so any
sim (Velocidrone, Liftoff, TRYP, The Zone, Uncrashed, DCL, ...) is covered with no list. A game
with its own NVIDIA profile limit keeps that (this module never touches per-game profiles).
On top of that (and for AMD/Intel cards) the sims' own settings files, which cap inside the game:
  Unreal (GameUserSettings.ini FrameRateLimit): Uncrashed, TRYP FPV, DCL - The Game,
    FPV Kamikaze Drone
  Godot (settings.cfg fps_limit): The Zone
Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import json
import os
import re
import threading
from pathlib import Path

GOGGLES_FPS = 100                      # default when the caller does not say
_LOCK = threading.RLock()              # apply() runs on its own thread (start()); a stop may ask for restore() meanwhile


class _Rule:
    """How one settings key is read and written. `pattern` has one group: the value; `fmt` writes a
    frame rate in the file's own form."""

    def __init__(self, pattern, fmt, strip=''):
        self.pattern, self.fmt, self.strip = pattern, fmt, strip

    def capped(self, fps):
        return self.fmt % fps

    def is_capped(self, v, fps):
        try:
            return abs(float(v.strip(self.strip)) - fps) < 0.01
        except ValueError:
            return False


RULES = {
    'FrameRateLimit': _Rule(r'^FrameRateLimit=([^\r\n]*)', '%d.000000'),
    'fps_limit': _Rule(r'^fps_limit=([^\r\n]*)', '"%d"', strip='"'),
}


def _local():
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home())))


def _roaming():
    return Path(os.environ.get('APPDATA', str(Path.home())))


def sims():
    """[(name, settings path, process name, key)] for every known sim installed on this PC."""
    found = []
    unreal = (('Uncrashed', 'Uncrashed', 'Uncrashed'), ('TRYP FPV', 'TrypFPV', 'TrypFPV'),
              ('DCL - The Game', 'DCGame', 'DCGame'),
              ('FPV Kamikaze Drone', 'FPVKamikazeDrone', 'FPVKamikazeDrone'))
    for name, folder, process in unreal:
        for sub in ('WindowsNoEditor', 'Windows'):
            p = _local() / folder / 'Saved' / 'Config' / sub / 'GameUserSettings.ini'
            if p.exists():
                found.append((name, p, process, 'FrameRateLimit'))
    p = _roaming() / 'Godot' / 'app_userdata' / 'The Zone' / 'settings.cfg'
    if p.exists():
        found.append(('The Zone', p, 'thezone', 'fps_limit'))
    return found


def _state_file():
    return _local() / 'ShramkoGogglesLink' / 'simcaps.json'


def _find(raw, key):
    return re.search(RULES[key].pattern.encode('ascii'), raw, re.M)


def _get(raw, key):
    m = _find(raw, key)
    return m.group(1).strip().decode('latin-1') if m else None


def _replace(path, data):
    """The whole new file or the whole old one: the close of the window ends this program at a fixed time, and a
    sim whose settings file is empty starts with none of the pilot's settings."""
    tmp = '%s.sgl-tmp' % path
    try:
        with open(tmp, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _set(path, key, value):
    """Only the value changes: every other byte of the sim's file stays (line ends, names that are not UTF-8)."""
    path = os.path.realpath(path)          # a settings file that is a link stays one
    raw = Path(path).read_bytes()
    m = _find(raw, key)
    if not m:
        return False
    _replace(path, raw[:m.start(1)] + value.encode('latin-1') + raw[m.end(1):])
    return True


def _system(*parts):
    """A Windows program by its full path: a bare name is looked up in the app's and the current folder first."""
    return os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', *parts)


def running(process):
    """True when a process whose name starts with `process` runs (Windows tasklist)."""
    try:
        import subprocess
        # ascii: the list comes in the console's code page; one name with an umlaut must not hide an open sim
        out = subprocess.run([_system('tasklist.exe'), '/fo', 'csv', '/nh'], capture_output=True,
                             encoding='ascii', errors='replace', creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), timeout=10).stdout
        return any(line.lower().startswith('"%s' % process.lower()) for line in out.splitlines())
    except Exception:  # noqa: BLE001
        return False


def _process_of(path):
    for name, p, process, key in sims():
        if str(p) == str(path):
            return process
    return None


def _restore_later(path, key, value, process, caps=None):
    """The sim still runs and keeps the goggles cap in memory: it writes it back into its settings
    when it saves (settings menu, quitting). A hidden helper waits until the sim has closed, then
    puts the pilot's value back in place of a cap of `caps` (None: of any value). Returns True if the helper
    started."""
    if os.name != 'nt':
        return False
    import base64
    import subprocess
    pat = RULES[key].pattern.replace('(', '(?<v>', 1)
    enc = base64.b64encode(_HELPER.encode('utf-16-le')).decode()
    # The values go through the child's environment, never into the script: PowerShell ends a quoted string at
    # the typographic quotes too (a folder named O'Brien with a curly one) and would run the rest as code.
    env = dict(os.environ, SGL_SIM_FILE=os.path.realpath(path), SGL_SIM_PROCESS=process, SGL_SIM_PATTERN=pat,
               SGL_SIM_VALUE=value, SGL_SIM_CAPS=','.join('%d' % c for c in caps or ()))
    try:
        subprocess.Popen([_system('WindowsPowerShell', 'v1.0', 'powershell.exe'), '-NoProfile', '-WindowStyle',
                          'Hidden', '-EncodedCommand', enc], env=env, cwd=_system(),   # not the app's folder
                         creationflags=0x00000200 | 0x08000000,   # own group, no window: outlives the app
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         close_fds=True)
        return True
    except OSError:
        return False


# A name that starts with the sim's counts, as in running() (Uncrashed and Uncrashed-Win64-Shipping). Latin-1 maps
# every byte to one character and back, so only the value changes.
_HELPER = (
    "$f=$env:SGL_SIM_FILE;$p=$env:SGL_SIM_PROCESS;$k=$env:SGL_SIM_PATTERN;$v=$env:SGL_SIM_VALUE;"
    "$c=$env:SGL_SIM_CAPS;$n=$f+'.sgl-tmp';$x=0.0;"
    "$o=[StringComparison]::OrdinalIgnoreCase;"
    "while(@([Diagnostics.Process]::GetProcesses()|Where-Object{$_.ProcessName.StartsWith($p,$o)}).Count)"
    "{[Threading.Thread]::Sleep(2000)};"
    "[Threading.Thread]::Sleep(3000);"
    "$e=[Text.Encoding]::GetEncoding(28591);"
    "$t=$e.GetString([IO.File]::ReadAllBytes($f));$m=[regex]::Match($t,$k,'Multiline');"
    "if($m.Success){$g=$m.Groups['v'];"
    "$d=[double]::TryParse($g.Value.Trim().Trim('\"'),[Globalization.NumberStyles]::Float,"
    "[Globalization.CultureInfo]::InvariantCulture,[ref]$x);"
    "if(!$c -or ($d -and @($c.Split(',')|Where-Object{[Math]::Abs($x-[double]$_) -lt 0.01}).Count)){try{"
    "[IO.File]::WriteAllBytes($n,$e.GetBytes($t.Substring(0,$g.Index)+$v+$t.Substring($g.Index+$g.Length)));"
    "[IO.File]::Replace($n,$f,[NullString]::Value)}catch{[IO.File]::Delete($n)}}}"
)


def _note(saved):
    """Write the pilot's values down (or drop the note when there is none left). In one step: a half-written note
    would lose them."""
    sf = _state_file()
    if not saved:
        try:
            sf.unlink()
        except OSError:
            pass
        return
    sf.parent.mkdir(parents=True, exist_ok=True)
    _replace(sf, json.dumps(saved).encode('utf-8'))


def _load():
    """The note: {path: (name, key, the pilot's value, the caps this program set there)}. FileNotFoundError: none."""
    saved = {}
    try:
        for path, (name, key, value, *caps) in json.loads(_state_file().read_text(encoding='utf-8')).items():
            saved[path] = (name, key, value, caps[0] if caps else None)
    except (ValueError, TypeError, AttributeError):     # not a note of ours
        pass
    return saved


def _ours(key, now, caps):
    """True when the value `now` is a cap this program set (`caps` None: the note does not say which)."""
    if caps is None:
        return True
    if key == 'nvidia':
        return now in caps
    return any(RULES[key].is_capped(now, fps) for fps in caps)


def _entry(note, name, key, now, fps):
    """The note for a value `now` that is capped at `fps` next. `note`: the one an earlier run could not settle; its
    value is still the pilot's, unless `now` is neither that value nor a cap of ours."""
    if note and (now == note[2] or _ours(key, now, note[3])):
        return name, key, note[2], sorted({fps, *(note[3] or ())})
    return name, key, now, [fps]


CHANGED = '%s: the frame limit was changed meanwhile, it stays as it is (%s).'


def _shown(limit):
    return 'driver default' if limit is None else limit or 'off'


def restore(log=print):
    """Put back every value apply() changed (also left over from a crashed run). A sim that is
    still open would save the goggles cap again: its value goes back once it closes, and stays
    noted until the next start in case that didn't happen. So does a value that could not be put back."""
    with _LOCK:                            # waits for a cap that is being set right now, then takes it back
        _restore(log)


def _restore(log):
    try:
        saved = _load()
    except FileNotFoundError:
        return
    keep = {}
    for path, (name, key, value, caps) in saved.items():
        if key == 'nvidia':
            try:
                import nvcap
                now = nvcap.get_limit()
                if _ours(key, now, caps):
                    nvcap.set_limit(value)
                    log('%s: frame limit back to your setting (%s).' % (name, _shown(value)))
                elif now != value:
                    log(CHANGED % (name, _shown(now)))
            except Exception as e:  # noqa: BLE001
                keep[path] = saved[path]
                log('%s: could not put the frame limit back (%s), the next start tries again' % (name, e))
            continue
        process = _process_of(path)
        if process is None or key not in RULES:     # uninstalled since, or not a file of a sim: nothing to write
            continue
        try:
            now = _get(Path(path).read_bytes(), key)
            if now not in (None, value) and not _ours(key, now, caps):
                log(CHANGED % (name, now))
                continue
            back = now not in (None, value) and _set(path, key, value)
        except OSError as e:
            back = False
            keep[path] = saved[path]
            log('%s: could not put the frame limit back (%s), the next start tries again' % (name, e))
        if running(process):
            keep[path] = saved[path]
            later = _restore_later(path, key, value, process, caps)
            log('%s is still open: your frame limit (%s) goes back when you close it%s.'
                % (name, value, '' if later else ' and start this app once more'))
        elif back:
            log('%s: frame limit back to your setting (%s).' % (name, value))
    try:
        _note(keep)
    except OSError:
        pass


def start(log=print, fps=GOGGLES_FPS, failed=None):
    """apply() on a thread of its own: the caller is the loop that sends the picture and answers the goggles, and
    one look at the process list alone takes a second. Returns stop(log): no cap from then on, every value back."""
    over = threading.Event()

    def cap():
        try:
            apply(log=log, fps=fps, over=over.is_set)
        except Exception as e:  # noqa: BLE001 - a failed cap leaves the stream as it was
            if failed is not None:
                failed(e)

    threading.Thread(target=cap, name='ggl-sim-cap', daemon=True).start()

    def stop(log=print):
        over.set()
        restore(log)
    return stop


def apply(log=print, fps=GOGGLES_FPS, over=lambda: False):
    """Cap every known sim at the stream's rate `fps` until restore(). Returns the sims changed. `over()` True = the
    stream has ended meanwhile: nothing more is capped."""
    with _LOCK:
        return [] if over() else _apply(log, fps, over)


def _apply(log, fps, over):
    _restore(lambda *_: None)
    try:                                   # values of sims that were still open last time
        saved = _load()
    except FileNotFoundError:
        saved = {}
    changed = []
    try:
        import nvcap
        old = nvcap.get_limit()
        if old != fps:
            note = saved.get('nvidia:global')      # the driver refused to take an earlier cap back
            saved['nvidia:global'] = _entry(note, 'NVIDIA (all games)', 'nvidia', old, fps)
            _note(saved)                   # before the change: a killed program must leave the value behind
            try:
                nvcap.set_limit(fps)
            except Exception:
                if note:
                    saved['nvidia:global'] = note
                else:
                    del saved['nvidia:global']
                _note(saved)
                raise
            changed.append('NVIDIA (all games)')
            log('All games (NVIDIA Max Frame Rate): %d fps while this app runs (yours: %s). '
                'Start or restart the sim after this app.'
                % (fps, _shown(saved['nvidia:global'][2])))
    except Exception as e:  # noqa: BLE001
        log('NVIDIA frame limit not available (%s); set your sim to %d fps.' % (e, fps))
    for name, path, process, key in sims():
        if over():
            break
        rule = RULES[key]
        try:
            old = _get(path.read_bytes(), key)
        except OSError:
            continue
        if old is None or rule.is_capped(old, fps):
            continue
        noted = saved.get(str(path))       # its sim was still open last time: the note holds the pilot's value
        saved[str(path)] = _entry(noted, name, key, old, fps)
        try:
            _note(saved)
            ok = _set(path, key, rule.capped(fps))
        except OSError as e:
            if noted:                      # nothing was changed
                saved[str(path)] = noted
            else:
                del saved[str(path)]
            try:
                _note(saved)
            except OSError:
                pass
            log('%s: could not set the frame limit (%s)' % (name, e))
            continue
        if ok:
            changed.append(name)
            if not noted:
                note = (' Restart %s so it takes effect.' % name) if running(process) else ''
                log('%s: frame limit %d fps for the goggles while this app runs (yours: %s).%s'
                    % (name, fps, old, note))
    return changed
