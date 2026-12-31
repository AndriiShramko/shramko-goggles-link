"""ThreadSanitizer reports, one line per place: data races with their two accesses (file:line function) and the
variable, then any other warning kind (lock-order inversion, signal-unsafe call, ...) with its first frame.

Usage: python3 tsan_sum.py <folder with tsan.* logs>. Exit 1 if a log holds a ThreadSanitizer ERROR (a crash such
as SEGV, or a failed check), which sanitize.sh counts as a failure; warnings alone exit 0.
Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import glob
import re
import sys

if len(sys.argv) < 2:
    sys.exit('usage: tsan_sum.py <folder with tsan.* logs>')

races, others, errors = {}, {}, []
for path in sorted(glob.glob(sys.argv[1] + '/tsan.*')):
    text = open(path, encoding='utf-8', errors='replace').read()
    errors += re.findall(r'^.*ERROR: ThreadSanitizer.*$', text, re.M)
    for block in text.split('==================')[1:]:
        kind = re.search(r'WARNING: ThreadSanitizer: ([^(\n]+)', block)
        if not kind:
            continue
        kind = kind.group(1).strip()
        if kind == 'data race':
            accesses = re.findall(r'^\s*(Write|Read|Previous write|Previous read|Atomic write|Atomic read)'
                                  r'[^\n]*\n\s*#0 (\S+) (\S+)', block, re.M)
            loc = re.search(r"Location is (global|heap block)(?:[^\n]*?'(\w+)')?", block)
            key = tuple((a, f, s.split('/')[-1]) for a, f, s in accesses[:2])
            var = (loc.group(2) or loc.group(1)) if loc else '?'
            races.setdefault(key, [0, var])[0] += 1
        else:
            frame = re.search(r'#0 (\S+) (\S+)', block)
            key = (kind, '%s %s' % (frame.group(1), frame.group(2).split('/')[-1]) if frame else '?')
            others[key] = others.get(key, 0) + 1
for key, (n, var) in sorted(races.items(), key=lambda kv: -kv[1][0]):
    print('%3d  %-14s %s' % (n, var, '  |  '.join('%s %s %s' % k for k in key)))
for (kind, frame), n in sorted(others.items(), key=lambda kv: -kv[1]):
    print('%3d  %-14s %s' % (n, kind, frame))
if not races and not others:
    print('  (no report)')
for line in errors:
    print('ERROR', line.strip())
sys.exit(1 if errors else 0)
