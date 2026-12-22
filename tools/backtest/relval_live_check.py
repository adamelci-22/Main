#!/usr/bin/env python3
"""RELVAL live signals against the backtest code (governor 2026-12-22 "Do all 7", item 6). Research only.
Every session in live_5m.json.gz: the backtest path (sector minus QQQ from the open, sd of the prior 20 sessions recomputed from bars, new_systems.relval rules)
against the live path (relval.first_trigger with the stored daily rows), and what the live account recorded. Also the pace on the 2-year tape."""
import collections, gzip, json, os, statistics as st, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE)); sys.path.insert(0, os.path.join(ROOT, 'tools', 'live'))
import relval as R
d5 = json.load(gzip.open(os.path.join(HERE, 'data', 'live_5m.json.gz'), 'rt')); store = R.jload(R.DAILY, {}); state = R.jload(R.STATE, {})
B = lambda p, d: ([tuple(x[1:]) for x in d5[p][d][:78]] if d in d5.get(p, {}) and len(d5[p][d]) >= 78 else None)
days = [d for d in sorted(d5['QQQ']) if B('QQQ', d)]; rel = {p: {d: B(p, d)[-1][3] / B(p, d)[0][0] - B('QQQ', d)[-1][3] / B('QQQ', d)[0][0] for d in days if B(p, d)} for p in R.PROXIES}
n = bad = 0; print(f"R.A {R.A} R.Z {R.Z} min {R.XM}% k {R.KSD} sd; sessions {len(days)} {days[0]}..{days[-1]}")
for i, d in enumerate(days):
    if d < '2026-11-20': continue
    out = []; near = []
    for p in R.proxies(d):
        pb, qb = B(p, d), B('QQQ', d)
        if not pb: out.append(f"{p} NO BARS"); continue
        h = [rel[p][x] for x in days[max(0, i - 20):i] if x in rel[p]]; sb = R.rel_sd(h) if len(h) >= 20 else None; sl = R.sd_today(store, p, d)[0]
        fb = next(((j, pb[j][3] / pb[0][0] - qb[j][3] / qb[0][0]) for j in range(R.A, R.Z) if sb and abs(pb[j][3] / pb[0][0] - qb[j][3] / qb[0][0]) >= max(R.XM / 100, R.KSD * sb)), None)
        fl = R.first_trigger(pb, qb, sl, R.Z - 1); n += 1
        if (fb is None) != (fl is None) or (fb and fb[0] != fl[0]): bad += 1; out.append(f"{p} MISMATCH backtest {fb} live {fl} (sd {sb} / {sl})")
        elif fl: out.append(f"{p} SIGNAL bar {fl[0]} {fl[1]*100:+.2f}%")
        if sl: near.append((max(abs(pb[j][3] / pb[0][0] - qb[j][3] / qb[0][0]) for j in range(R.A, R.Z)) / max(R.XM / 100, R.KSD * sl), p))
    m = max(near) if near else (0, '-'); print(d, '; '.join(out) or 'no signal', f"| closest {m[1]} {m[0]:.0%} of its trigger | live: {state.get(d, {}).get('status', 'none')} {state.get(d, {}).get('ticker', '')}")
print(f"{n} proxy-days compared, {bad} mismatches")
t = [x for x in json.load(open(os.path.join(HERE, 'results', 'v80_book2y_trades_2026-12-02.json'))) if x['system'] == 'RELVAL']; c = collections.Counter(x['day'] for x in t)
from datetime import date, timedelta
al = []; x = date(2025, 1, 3)
while x <= date(2026, 10, 30):
    if x.weekday() < 5: al.append(x.isoformat())
    x += timedelta(days=1)
w = [sum(c[y] for y in al[i:i + 15]) for i in range(len(al) - 14)]; print(f"2-year tape: {len(t)} trades, 15-weekday windows: mean {st.mean(w):.1f}, zero trades in {100 * sum(v == 0 for v in w) / len(w):.1f}%, one or fewer in {100 * sum(v <= 1 for v in w) / len(w):.1f}%")
