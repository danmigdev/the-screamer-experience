"""compare.py DIR_A DIR_B [DIR_C ...]: stats of the traced runs side by side, per map."""
import json, os, sys
import ptrace as T
maps = ['MAP1', 'MAP2', 'MAP3', 'MAP4', 'MAP5', 'MAP6', 'crash']
dirs = sys.argv[1:]
allstats = {}
for d in dirs:
    cache = os.path.join(d, 'stats2.json')
    if os.path.exists(cache) and all(os.path.getmtime(cache) > os.path.getmtime(os.path.join(d, m + '.trc')) for m in maps if os.path.exists(os.path.join(d, m + '.trc'))):
        allstats[d] = json.load(open(cache))
        continue
    st = {}
    for m in maps:
        f = os.path.join(d, m + '.trc')
        if os.path.exists(f):
            st[m] = T.stats(T.load(f))
    json.dump(st, open(cache, 'w'), indent=1)
    allstats[d] = st
keys = [k for k in allstats[dirs[0]]['MAP1'] if k != 'wheel_where']
print('%-34s' % '', ' '.join('%-*s' % (9 * len(dirs), m) for m in maps))
for k in keys:
    row = []
    for m in maps:
        row.append(' '.join('%8.3g' % allstats[d].get(m, {}).get(k, float('nan')) for d in dirs))
    print('%-34s' % k, '  '.join(row))
for w in ['banked', 'kerb_step', 'crown_twist', 'flat']:
    for q in ['share_pct', 'mean_mm', 'p95_mm', 'max_mm']:
        row = []
        for m in maps:
            row.append(' '.join('%8.3g' % allstats[d].get(m, {}).get('wheel_where', {}).get(w, {}).get(q, float('nan')) for d in dirs))
        print('%-34s' % (w + ' ' + q), '  '.join(row))
