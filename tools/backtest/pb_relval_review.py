#!/usr/bin/env python3
"""PULLBACK and RELVAL review (governor 2026-11-30 "Do it": stronger entry conditions, plus the option of cutting their size until they prove
out). Research only. Massive 5-minute tape 2022-2026, the v5.2.71 book of book_filters_v72.py (costs included). Train 2022/2024/2026, test
2023/2025. Each row changes only PULLBACK or only RELVAL. Size cuts scale the trade's return (half size = half the % move on the account).
Stronger entries: PULLBACK by first-bar relative volume, entry time, and leg; RELVAL by signal strength (sd multiple, minimum move) and window.
    python3 -I tools/backtest/pb_relval_review.py > tools/backtest/results/pb_relval_review_2026-11-30.txt"""
import os, sys, io, contextlib, statistics as st
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
with contextlib.redirect_stdout(io.StringIO()):
    import book_filters_v72 as V
G, NS, ds, dm, DAYS, IDX = V.G, V.NS, V.ds, V.dm, V.DAYS, V.IDX
TRAIN, TEST = V.TRAIN, V.TEST
y0, dd0, _, tot0 = V.book(V.ML, V.DL)


def rel(ksd=2.5, xm=1.0, a=48, z=72):
    out = []
    for p in ('SOXX', 'IWM', 'XLK', 'XLF'):
        for d in dm:
            b = ds.bars[p].get(d); q = ds.bars['QQQ'].get(d)
            if not b or not q or len(b) < 78 or len(q) < 78: continue
            i = IDX[d]; hist = [ds.bars[p][x][-1][3] / ds.bars[p][x][0][0] - ds.bars['QQQ'][x][-1][3] / ds.bars['QQQ'][x][0][0]
                                for x in DAYS[max(0, i - 20):i] if x in ds.bars[p] and x in ds.bars['QQQ']]
            if len(hist) < 15: continue
            sd = st.pstdev(hist) or 1e-9
            for j in range(a, z):
                rp = b[j][3] / b[0][0] - q[j][3] / q[0][0]
                if abs(rp) * 100 >= xm and abs(rp) >= ksd * sd:
                    s = -1 if rp > 0 else 1; k = j + 1; e = b[k][0]; gap = abs(rp) * e; stop = e - s * gap; T = e + s * gap / 2; px = None; x = NS.END - 1
                    for jj in range(k, NS.END):
                        o, h, l, c, v = b[jj]; fav, adv = (h, l) if s > 0 else (l, h)
                        if (adv - stop) * s <= 0: px = stop if (o - stop) * s >= 0 else o; x = jj; break
                        if (fav - T) * s >= 0: px = T if (o - T) * s <= 0 else o; x = jj; break
                    if px is None: px = b[NS.END][0]
                    out.append(dict(day=d, k=k, xbar=x, pct=(px - e) * s / e * 300 - NS.COST, leg_risk=1e-6, rv=1.0, sys=0, proxy=p)); break
    return out


def scale(T, f): return [dict(t, pct=t['pct'] * f) for t in T]


def pf(T):
    P = np.array([t['pct'] for t in T]); gl = -P[P < 0].sum(); return P[P > 0].sum() / gl if gl else 9.99


def tpf(T, years): return pf([t for t in T if t['day'][:4] in years])


def line(tag, PB=None, REL=None):
    PB = G.PB if PB is None else PB; REL = V.RL if REL is None else REL
    y, dd, ydd, tot = V.book(V.ML, V.DL, PB=PB, REL=REL)
    q = V.comp(y, TRAIN) > V.comp(y0, TRAIN) and (y[TRAIN] > y0[TRAIN]).sum() >= 2
    v = 'PASS' if q and V.comp(y, TEST) > V.comp(y0, TEST) else 'qual' if q else ('test better' if V.comp(y, TEST) > V.comp(y0, TEST) else '')
    print(f"{tag:<52}| {' '.join(f'{x:+6.1f}' for x in y)} | {tot:>+7.0f}% | {V.comp(y, TRAIN):>+6.0f}% | {V.comp(y, TEST):>+5.0f}% | {dd:5.1f}% | {v}")


print(__doc__.split('\n')[0])
print(f"{'change (only this system)':<52}| year returns 22 23 24 25 26             | 5-yr    | train  | test  | max DD | verdict")
line('v5.2.71 book')
print('\nPULLBACK size')
for f in (0.75, 0.5, 0.0): line(f"  PULLBACK at {f:.0%} size", PB=scale(G.PB, f))
print('\nPULLBACK stronger entries (trade-level PF train -> test shown after each)')
for name, fn in (('rel. volume >= 1.5', lambda t: t['rv'] >= 1.5), ('rel. volume >= 2.0', lambda t: t['rv'] >= 2.0), ('entry by 11:30', lambda t: t['k'] <= 24),
                 ('entry after 10:30', lambda t: t['k'] >= 12), ('SOXS and TECS only', lambda t: t['proxy'] in ('SOXS', 'TECS')), ('no UVXY', lambda t: t['proxy'] != 'UVXY'),
                 ('no LABD', lambda t: t['proxy'] != 'LABD')):
    T = [t for t in G.PB if fn(t)]; line(f"  PULLBACK {name} ({len(T)}/{len(G.PB)})", PB=T)
    print(f"{'':<54}trade PF train {tpf(T, ('2022', '2024', '2026')):.2f} test {tpf(T, ('2023', '2025')):.2f} (all: {tpf(G.PB, ('2022', '2024', '2026')):.2f} / {tpf(G.PB, ('2023', '2025')):.2f})")
print('\nRELVAL size')
for f in (0.75, 0.5, 0.0): line(f"  RELVAL at {f:.0%} size", REL=scale(V.RL, f))
print('\nRELVAL stronger entries')
for name, kw in (('2.5 sd -> 3.0 sd', dict(ksd=3.0)), ('2.5 sd -> 3.5 sd', dict(ksd=3.5)), ('min move 1% -> 1.5%', dict(xm=1.5)), ('min move 1% -> 2%', dict(xm=2.0)),
                 ('window 13:35-14:30 only', dict(z=60)), ('window 14:00-15:30 only', dict(a=54))):
    T = rel(**kw); line(f"  RELVAL {name} ({len(T)}/{len(V.RL)})", REL=T)
    print(f"{'':<54}trade PF train {tpf(T, ('2022', '2024', '2026')):.2f} test {tpf(T, ('2023', '2025')):.2f} (all: {tpf(V.RL, ('2022', '2024', '2026')):.2f} / {tpf(V.RL, ('2023', '2025')):.2f})")
