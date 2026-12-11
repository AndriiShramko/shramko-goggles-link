"""Live A/B for `--experimental-integra-native-capture` on a real DJI Goggles Integra (lead 38, lane 168-integra).

NOT a user tool and not in the installer. The lead runs it once, with the Integra alone on USB, powered, on the
cable, and the lock free. It never kills a process: every launcher run ends by --bridge-seconds (the program's own
normal exit); a run that does not end is waited for and the operator is told to stop it in its console.

    python -X utf8 tools/integra-measure/measure.py --plan              # prints the plan and the key, touches nothing
    python -X utf8 tools/integra-measure/measure.py --seconds 120 --pairs 2

What one measurement does (in this order):
 1. takes the lock C:/dev/.goggles-lock (a directory + owner.txt; refused when it exists) and refuses inputs that
    were measured already (evidence key = commit + hash of the flag and the two files it changes; --again overrides);
 2. state BEFORE: the DJI devices on USB by bus name (winpnp.dji_devices, read only): exactly one, its bus name not
    another model's; the primary monitor's mode; the launcher's own identity probe (--experimental-bridge
    --bridge-probe: one identity request, it ends by itself; its reply must be E3T ZV901, else nothing runs);
 3. runs A (flag off) and B (flag on) alternately, `--pairs` times (A1 B1 A2 B2): the launcher from this tree with
    --experimental-bridge --bridge-seconds=N; each run's console output, run-*.log, bridge-*.jsonl and prewarm logs
    are copied; CPU of the launcher's ffmpeg children and of the whole PC is sampled every second (psutil, if present);
 4. state AFTER: the same three readings; the monitor's mode must be the one of BEFORE (B switches it for the run);
 5. writes summary.json and summary.md: per run fps (the engine's 'stats' rows, the first one dropped as warm-up),
    queue/send p95 (PC side, from the encoder output to the USB write), CPU; the A/A and B/B spread is the noise; a
    difference counts only above 2x that noise and a floor (`decide`). Latency to the goggles' screen is NOT measured
    here (the Integra runs DJI's own receiver; eyepiece-pc/latency.py needs ours): the GoPro stand (G9) films the
    runs, aligned by the start/end wall times in summary.json.

Evidence: U:/Temp/goggles-video/main-pc/integra-measure/<key>/ (key = <commit12>-<sha10>).

Part of Shramko Goggles Link, AGPL-3.0-or-later.
"""
import argparse
import hashlib
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'orchestrator'))
sys.path.insert(0, str(ROOT / 'eyepiece-pc'))

FLAG = '--experimental-integra-native-capture'
BRIDGE = '--experimental-bridge'
LAUNCHER = ROOT / 'shramko_goggles_link.py'
KEYED_FILES = ('orchestrator/integra_native.py', 'orchestrator/bridge_goggles2.py')
LOCK = Path('C:/dev/.goggles-lock')
MARK = 'holder=integra-measure lane=168-integra'
EVIDENCE = Path('U:/Temp/goggles-video/main-pc/integra-measure')
LOGS = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'ShramkoGogglesLink' / 'logs'
TEST_SWITCHES = ('SHRAMKO_BRIDGE_ENC', 'SHRAMKO_BRIDGE_F1', 'SHRAMKO_BRIDGE_PREWARM', 'SHRAMKO_RX_METRICS')
OVERRUN_S = 180            # past --bridge-seconds: tell the operator every 60 s; never kill
APPLIED_TEXT = 'NVENC takes the captured picture as it is'
# decide(): a difference counts only above max(2 x the A/A or B/B spread, this floor); better = higher fps or lower
METRICS = {'fps': (1.0, +1), 'queue_ms_p95': (1.0, -1), 'send_ms_p95': (1.0, -1), 'ffmpeg_cpu': (2.0, -1),
           'system_cpu': (2.0, -1)}
MIN_STATS = 3              # 'stats' rows (5 s each) after the warm-up one for a run to count


# ---- inputs, key, lock ---------------------------------------------------------------------------------------------
def evidence_key(root=ROOT, commit=None):
    """<commit12>-<sha10>: the commit of the tree and a hash of the flag and the files it changes (memory
    expensive-checks-keyed-on-own-inputs): a change of either gives a new key, the same inputs the same one."""
    if commit is None:
        commit = subprocess.run(['git', '-C', str(root), 'rev-parse', 'HEAD'], capture_output=True, text=True,
                                check=True).stdout.strip()
    h = hashlib.sha256(FLAG.encode())
    for rel in KEYED_FILES:
        h.update(b'\0' + rel.encode() + b'\0' + (Path(root) / rel).read_bytes())
    return '%s-%s' % (commit[:12], h.hexdigest()[:10])


def take_lock(lock=LOCK, mark=MARK):
    """mkdir is atomic: the lock is ours, or somebody else's and this run is refused (never waited out, never
    broken)."""
    try:
        lock.mkdir()
    except FileExistsError:
        owner = lock / 'owner.txt'
        text = owner.read_text(encoding='utf-8', errors='replace').strip() if owner.exists() else '(no owner.txt)'
        raise SystemExit('The goggles lock %s is held: %s. Nothing was run.' % (lock, text)) from None
    try:
        (lock / 'owner.txt').write_text('%s pid=%d since=%s\n' % (mark, os.getpid(),
                                                                 time.strftime('%Y-%m-%d %H:%M:%S')), encoding='utf-8')
    except BaseException:       # review 38: no lock without an owner (release_lock would never remove it)
        (lock / 'owner.txt').unlink(missing_ok=True)
        lock.rmdir()
        raise


def release_lock(lock=LOCK, mark=MARK):
    """Only our own lock is removed."""
    owner = lock / 'owner.txt'
    if owner.exists() and owner.read_text(encoding='utf-8', errors='replace').startswith(mark):
        owner.unlink()
        lock.rmdir()


# ---- readings ------------------------------------------------------------------------------------------------------
def usb_state():
    """The DJI devices on USB, read only (PnP): [{bus_name, code, problem, port}] and the verdict for this run."""
    import device_profiles
    import winpnp
    devs = winpnp.dji_devices()
    rows = [dict(bus_name=d.get('bus_name'), code=d.get('code'), port=d.get('port'), problem=d.get('problem'))
            for d in devs]
    ok, why = len(devs) == 1, 'one DJI device'
    if len(devs) != 1:
        why = '%d DJI devices on USB (exactly one, the Integra, is needed)' % len(devs)
    else:
        code = device_profiles._name_code(devs[0].get('bus_name') or '')
        if code not in (None, 'zv901'):
            ok, why = False, 'the bus name %r is another model (%s)' % (devs[0].get('bus_name'), code)
    return dict(devices=rows, ok=ok, why=why)


def monitor_mode():
    """The primary monitor's mode now (name, width, height, Hz), or the reason it was not read. Read only."""
    try:
        import autotune
        from web360.display import Win32Display
        analysis = autotune.analyse()
        m = autotune.resolve_monitor(analysis, None)
        cur = Win32Display().current(m.get('name') or '')
        return dict(name=m.get('name'), width=cur.width, height=cur.height, hz=cur.hz) if cur else dict(error='unread')
    except Exception as e:  # noqa: BLE001 - recorded, the run decides with it
        return dict(error='%s: %s' % (type(e).__name__, e))


def launcher_cmd(extra, python=sys.executable):
    return [python, '-X', 'utf8', str(LAUNCHER), BRIDGE] + list(extra)


def child_env():
    env = dict(os.environ)
    for k in TEST_SWITCHES:                     # the test switches at their defaults: A and B differ by the flag only
        env.pop(k, None)
    return env


class CpuSampler:
    """CPU of the launcher's ffmpeg children (% of one core, summed) and of the PC, once a second. Read only."""

    def __init__(self, pid):
        try:
            import psutil
        except ImportError:
            self.psutil, self.why = None, 'psutil not installed: CPU not recorded'
            return
        self.psutil, self.why, self.pid, self.seen = psutil, None, pid, {}
        self.ffmpeg, self.system = [], []
        psutil.cpu_percent(None)

    def sample(self):
        if self.psutil is None:
            return
        ps = self.psutil
        total = 0.0
        try:
            kids = [p for p in ps.Process(self.pid).children(recursive=True) if 'ffmpeg' in p.name().lower()]
        except ps.Error:
            kids = []
        for p in kids:
            try:
                proc = self.seen.setdefault(p.pid, p)
                total += proc.cpu_percent(None)
            except ps.Error:
                pass
        if kids:
            self.ffmpeg.append(total)
        self.system.append(ps.cpu_percent(None))

    def result(self):
        if self.psutil is None:
            return dict(cpu_note=self.why)
        ff = self.ffmpeg[2:]                     # the first readings of a new process are 0 by psutil's design
        return dict(ffmpeg_cpu=round(statistics.mean(ff), 1) if ff else None,
                    system_cpu=round(statistics.mean(self.system[2:]), 1) if len(self.system) > 2 else None,
                    cpu_samples=len(self.system))


def run_launcher(extra, out_dir, label, expect_s, say=print, python=sys.executable):
    """One launcher run to its own end. Returns (exit code, start, end, cpu dict). Never kills it."""
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = launcher_cmd(extra, python)
    (out_dir / 'command.txt').write_text(' '.join(cmd) + '\n', encoding='utf-8')
    t0 = time.time()
    with open(out_dir / 'console.txt', 'wb') as fh:
        proc = subprocess.Popen(cmd, cwd=str(ROOT), env=child_env(), stdin=subprocess.DEVNULL, stdout=fh,
                                stderr=subprocess.STDOUT)
        try:
            cpu = CpuSampler(proc.pid)
            told = 0
            while proc.poll() is None:
                cpu.sample()
                time.sleep(1.0)
                late = time.time() - t0 - expect_s - OVERRUN_S
                if late > told:
                    say('%s: the run has not ended %d s after its --bridge-seconds. End it in its console with '
                        'Ctrl+C (its own stop). This script does not kill it.' % (label, int(late + OVERRUN_S)))
                    told = late + 60
        except BaseException:
            wait_own_end(proc, label, say)     # review 38 M3: the lock stays ours while the launcher still runs
            raise
    return proc.returncode, t0, time.time(), cpu.result()


def wait_own_end(proc, label, say=print):
    """Ctrl+C (it reaches the launcher too: one console) or an error here: wait for the launcher's own end, never
    kill it, and only then let the caller release the lock. A further Ctrl+C is answered and the wait goes on."""
    while True:
        try:
            if proc.poll() is not None:
                return proc.returncode
            say('%s: waiting for the launcher to end by itself (its own stop); the goggles lock stays held until '
                'then. This script does not kill it.' % label)
            return proc.wait()
        except KeyboardInterrupt:
            continue


def collect_logs(since, out_dir, logs=LOGS):
    """Copy the program's logs written since `since` (run-*.log, bridge-*.jsonl, prewarm logs) into out_dir."""
    got = []
    for p in sorted(Path(logs).glob('*')) if Path(logs).is_dir() else ():
        if p.is_file() and p.stat().st_mtime >= since - 1 and (p.name.startswith(('run-', 'bridge-'))):
            shutil.copy2(p, out_dir / p.name)
            got.append(p.name)
    return got


# ---- reading a run -----------------------------------------------------------------------------------------------
def parse_jsonl(lines):
    """The engine's rows of one run -> fps / queue / send figures (first 'stats' row dropped as warm-up)."""
    rows = []
    for line in lines:
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    stats = [r for r in rows if r.get('event') == 'stats'][1:]

    def med(key):
        vals = [r[key] for r in stats if isinstance(r.get(key), (int, float))]
        return round(statistics.median(vals), 2) if vals else None
    fps = sorted(r['fps'] for r in stats if isinstance(r.get('fps'), (int, float)))
    prewarm = next((r for r in rows if r.get('event') == 'prewarm'), None)
    return dict(stats_rows=len(stats), fps=med('fps'), fps_p10=fps[int(len(fps) * 0.1)] if fps else None,
                queue_ms_p95=med('queue_ms_p95'), send_ms_p95=med('send_ms_p95'),
                frame_bytes_max=max((r.get('frame_bytes_max') or 0 for r in stats), default=None),
                oversize_frames=sum(r.get('oversize_frames') or 0 for r in stats),
                encoder_spawns=sum(1 for r in rows if r.get('event') == 'encoder_spawn'),
                errors=[r.get('message') or r.get('error') for r in rows if r.get('event') == 'error'],
                prewarm=prewarm)


def flag_line(text):
    """The run log's LAST line of the flag (integra_native.NativeCapture.text), or None. Review 38 M2: the bridge
    writes a second line, 'not used', when the encoder test settled on settings without the native graph."""
    return next((ln.strip() for ln in reversed(text.splitlines()) if FLAG in ln and 'bridge path:' in ln), None)


def judge_run(label, code, figures, line):
    """(valid, why) of one run: normal exit, enough stats rows, the encoder test at the asked settings; A without
    the flag's line, B with it applied."""
    if code != 0:
        return False, 'exit code %s' % code
    if (figures.get('stats_rows') or 0) < MIN_STATS:
        return False, 'only %s stats rows' % figures.get('stats_rows')
    pre = figures.get('prewarm') or {}
    if pre and pre.get('result') != 'ok':      # review 38 M2: a fallback fps / encoder is another comparison
        return False, 'the encoder test settled on other settings (%s, %s fps, %s)' % (
            pre.get('result'), pre.get('fps'), pre.get('encoder'))
    if label.startswith('A') and line is not None:
        return False, 'the flag line appeared in an A run'
    if label.startswith('B') and (line is None or APPLIED_TEXT not in line):
        return False, 'the flag was not applied: %s' % (line or 'no flag line in the run log')
    return True, 'ok'


def decide(runs):
    """The rule of the plan: per metric, mean B - mean A against max(2 x spread within A and within B, floor).
    'better' only when at least one metric is better beyond that and none is worse beyond it; 'invalid' when a run
    did not count or there are fewer than two valid A and two valid B runs (no noise estimate)."""
    bad = [r['label'] for r in runs if not r['valid']]
    a = [r for r in runs if r['valid'] and r['label'].startswith('A')]
    b = [r for r in runs if r['valid'] and r['label'].startswith('B')]
    if bad or len(a) < 2 or len(b) < 2:
        return dict(verdict='invalid', why='runs not counted: %s; valid A %d, B %d (2 each needed)'
                    % (', '.join(bad) or 'none', len(a), len(b)), metrics={})
    out, better, worse = {}, [], []
    for name, (floor, sign) in METRICS.items():
        va = [r['figures'].get(name) for r in a]
        vb = [r['figures'].get(name) for r in b]
        if any(v is None for v in va + vb):
            out[name] = dict(note='not recorded')
            continue
        noise = max(max(va) - min(va), max(vb) - min(vb))
        delta = statistics.mean(vb) - statistics.mean(va)
        limit = max(2 * noise, floor)
        word = 'within noise'
        if abs(delta) > limit:
            word = 'better' if delta * sign > 0 else 'worse'
            (better if word == 'better' else worse).append(name)
        out[name] = dict(a=va, b=vb, delta=round(delta, 2), noise=round(noise, 2), limit=round(limit, 2), word=word)
    verdict = 'better with the flag' if better and not worse else 'not better or within noise'
    return dict(verdict=verdict, better=better, worse=worse, metrics=out)


# ---- the measurement ---------------------------------------------------------------------------------------------
def state(out_dir, name, python, say):
    s = dict(usb=usb_state(), monitor=monitor_mode())
    d = out_dir / ('state-' + name)
    code, t0, t1, _ = run_launcher(['--bridge-probe'], d, 'probe-' + name, 60, say, python)
    lines = (d / 'console.txt').read_text(encoding='utf-8', errors='replace').splitlines()
    s['probe'] = dict(exit=code, seconds=round(t1 - t0, 1), tail=lines[-6:],
                      reply=next((ln.strip() for ln in lines if 'Identity probe: reply' in ln), None))
    collect_logs(t0, d)
    return s


def before_ok(before):
    """(ok, why): the runs start only with one DJI device whose bus name is not another model's AND whose identity
    reply was E3T ZV901. Review 38 M4: an unnamed `e3t-...` device answering ZV902 (a Goggles 3) would otherwise get
    A1..B2, and the launcher hands a ZV902 answer over to the Goggles 3 path (it deploys to those goggles)."""
    usb, probe = before.get('usb') or {}, before.get('probe') or {}
    if not usb.get('ok'):
        return False, 'before: %s' % usb.get('why')
    if probe.get('exit') != 0:
        return False, 'before: probe exit %s' % probe.get('exit')
    if 'ZV901' not in (probe.get('reply') or ''):
        return False, 'before: the identity reply is not E3T ZV901 (%s)' % (probe.get('reply') or 'no reply line')
    return True, 'ok'


def plan_text(args, key):
    labels = [x for k in range(args.pairs) for x in ('A%d' % (k + 1), 'B%d' % (k + 1))]
    return '\n'.join([
        'integra-measure plan (nothing is run with --plan)',
        '  key %s -> %s' % (key, args.out / key),
        '  lock %s (refused when held)' % LOCK,
        '  before/after: USB by bus name (read only), primary monitor mode, %s' % ' '.join(
            launcher_cmd(['--bridge-probe'], args.python)),
        '  runs %s, each %d s:' % (' '.join(labels), args.seconds),
        '    A: %s' % ' '.join(launcher_cmd(['--bridge-seconds=%d' % args.seconds], args.python)),
        '    B: %s' % ' '.join(launcher_cmd(['--bridge-seconds=%d' % args.seconds, FLAG], args.python)),
        '  test switches removed from the runs\' environment: %s' % ', '.join(TEST_SWITCHES)])


def measure(args, say=print):
    key = evidence_key()
    out = args.out / key
    if (out / 'summary.json').exists() and not args.again:
        raise SystemExit('Measured already for these inputs: %s (--again to measure once more).' % out)
    take_lock()
    try:
        out.mkdir(parents=True, exist_ok=True)
        summary = dict(key=key, started=time.strftime('%Y-%m-%d %H:%M:%S'), seconds=args.seconds, pairs=args.pairs,
                       env={k: os.environ.get(k) for k in ('SHRAMKO_GOGGLES_BRIDGE', 'SHRAMKO_FFMPEG')}, runs=[])
        summary['before'] = before = state(out, 'before', args.python, say)
        ok, why = before_ok(before)
        if not ok:
            summary['verdict'] = dict(verdict='not run', why=why)
            return write_summary(out, summary)
        for k in range(args.pairs):
            for label, extra in (('A%d' % (k + 1), []), ('B%d' % (k + 1), [FLAG])):
                d = out / label
                say('%s: %d s %s' % (label, args.seconds, 'with the flag' if extra else 'without the flag'))
                code, t0, t1, cpu = run_launcher(['--bridge-seconds=%d' % args.seconds] + extra, d, label,
                                                 args.seconds, say, args.python)
                names = collect_logs(t0, d)
                jl = [n for n in names if n.endswith('.jsonl')]
                rl = [n for n in names if n.startswith('run-')]
                figures = parse_jsonl((d / jl[-1]).read_text(encoding='utf-8', errors='replace').splitlines()
                                      if jl else [])
                figures.update(cpu)
                line = flag_line((d / rl[-1]).read_text(encoding='utf-8', errors='replace') if rl else '')
                valid, why = judge_run(label, code, figures, line)
                summary['runs'].append(dict(label=label, flag=bool(extra), exit=code, start=t0, end=t1,
                                            start_text=time.strftime('%H:%M:%S', time.localtime(t0)),
                                            end_text=time.strftime('%H:%M:%S', time.localtime(t1)),
                                            flag_line=line, figures=figures, valid=valid, why=why))
                write_summary(out, summary)            # a checkpoint after every run
        summary['after'] = after = state(out, 'after', args.python, say)
        summary['monitor_restored'] = after['monitor'] == before['monitor']
        summary['verdict'] = decide(summary['runs'])
        if not summary['monitor_restored']:
            summary['verdict']['monitor'] = 'the monitor mode after differs from before: put it back by hand'
        return write_summary(out, summary)
    finally:
        release_lock()


def write_summary(out, summary):
    (out / 'summary.json').write_text(json.dumps(summary, indent=1, default=str), encoding='utf-8')
    v = summary.get('verdict') or {}
    lines = ['# integra-measure %s' % summary['key'], '', 'Verdict: **%s**' % v.get('verdict', 'running'), '']
    if v.get('why'):
        lines += [v['why'], '']
    lines += ['| run | flag | exit | valid | fps | fps p10 | queue p95 ms | send p95 ms | ffmpeg CPU % | PC CPU % |',
              '|---|---|---|---|---|---|---|---|---|---|']
    for r in summary['runs']:
        f = r['figures']
        lines.append('| %s %s-%s | %s | %s | %s | %s | %s | %s | %s | %s | %s |' % (
            r['label'], r['start_text'], r['end_text'], 'on' if r['flag'] else 'off', r['exit'],
            'yes' if r['valid'] else 'no: ' + r['why'], f.get('fps'), f.get('fps_p10'), f.get('queue_ms_p95'),
            f.get('send_ms_p95'), f.get('ffmpeg_cpu'), f.get('system_cpu')))
    for name, m in (v.get('metrics') or {}).items():
        lines.append('- %s: %s' % (name, m.get('note') or '%s (delta %s, limit %s)' % (m['word'], m['delta'],
                                                                                       m['limit'])))
    lines += ['', 'Latency to the goggles screen: not measured by this script (GoPro stand G9, times above).',
              'Not live-verified until the lead reads this file and the camera video.']
    (out / 'summary.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return summary


def main(argv=None):
    p = argparse.ArgumentParser(description='Live A/B of %s on a DJI Goggles Integra (lead only).' % FLAG)
    p.add_argument('--seconds', type=int, default=120, choices=range(30, 601), metavar='30..600')
    p.add_argument('--pairs', type=int, default=2, choices=range(2, 6), metavar='2..5')
    p.add_argument('--out', type=Path, default=EVIDENCE)
    p.add_argument('--python', default=sys.executable, help='the Python that runs the launcher')
    p.add_argument('--again', action='store_true', help='measure inputs that were measured already')
    p.add_argument('--plan', action='store_true', help='print the plan and the key; nothing is run')
    args = p.parse_args(argv)
    if args.plan:
        print(plan_text(args, evidence_key()))
        return 0
    summary = measure(args)
    print('%s: %s' % (args.out / summary['key'], (summary.get('verdict') or {}).get('verdict')))
    return 0


if __name__ == '__main__':
    sys.exit(main())
