import json
from pathlib import Path

for path in sorted(Path(__file__).with_name('h1').glob('stall-*.json')):
    trace = json.loads(path.read_text())
    frames = trace['frames']
    assert frames == sorted(set(frames))
    reports = trace['reports']
    assert all(report['accepted'] >= report['written'] for report in reports)
    keys = ('stalls','dropped','protocol_dropped','refused_after_error','framing_skipped_bytes','framing_errors')
    for start in range(0,len(frames)-1,19):
        for end in range(start,min(start+901,len(frames)),13):
            if frames[end]-frames[start]!=end-start:
                continue
            previous = dict.fromkeys(keys+('written',),0)
            for current in reports:
                increases = [key for key in keys if current[key]>previous[key]]
                low, high = previous['written']-65,current['accepted']+33
                if increases and low<=end+1 and high>=start:
                    if low>start+1 and high<end+1:
                        print(path.name, 'span', start+1, end+1, 'source',frames[start],frames[end],
                              'contiguous',end-start+1,'change', increases, 'interval',low,high,
                              'watermarks',previous['written'],current['accepted'])
                    break
                if current['written']>=end+67:
                    break
                previous=current
