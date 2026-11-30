#!/usr/bin/env python3
"""Lock-then-trail stops for the 9:35 family (governor 2026-11-30: "like the pull back: beyond 1R move the stop to 0.15R and follow by 1R,
or at 0.75R move the stop to 0.15R and follow by 0.75R"). Research only. Massive 5-minute tape 2022-2026, giveback_all.py's book.
LOCK g m d: once the best g-bar close is m R up, the resting stop moves to +0.15R (a real stop: it fills intrabar). After that, on every g-bar
close the stop rises to (best g-bar close - d R) when that is higher. It never moves down. The 1% proxy stop and the 15:55 exit stay.
g = 1 (5-minute closes) or 3 (15-minute closes). R = 1% of the proxy = 3% on the leg.
Rows: each rule on MIRROR alone, IBS-LONG alone, DIP alone (the other two keep the live exit), and on all three.
    python3 -I tools/backtest/lock_trail_935.py > tools/backtest/results/lock_trail_935_2026-11-30.txt"""
import os, sys, io, contextlib
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
with contextlib.redirect_stdout(io.StringIO()):
    import giveback_all as G
NS, ds, verdict = G.NS, G.ds, G.verdict
I0, M, D = G.I0, G.M, G.D
BA, TB, SB = G.BA, G.TB, G.SB; dm, ovn = G.dm, G.ovn
LOCK = 0.15


def fam(base, side, sid, rule=None):
    out = []
    for t in base:
        b = ds.bars[t['proxy']][t['day']]; e = b[1][0]; r = e * 0.01; sp = e - side * r; g = None; xj = NS.END - 1; best = 0.0; armed = False
        for j in range(1, NS.END):
            o, h, l, c, v = b[j]; adv = l if side > 0 else h
            if (adv - sp) * side <= 0: g = ((sp if (o - sp) * side >= 0 else o) - e) * side; xj = j; break
            if rule and j % rule[0] == 0:
                cr = (c - e) * side / r; best = max(best, cr)
                if best >= rule[1]:
                    lvl = max(LOCK, best - rule[2]); ns = e + side * lvl * r
                    if (ns - sp) * side > 0: sp = ns
        if g is None: g = (b[NS.END][0] - e) * side
        out.append(dict(day=t['day'], k=1, xbar=xj, pct=3 * g / e * 100 - NS.COST, leg_risk=3.0, rv=t['rv'], sys=sid, proxy=t['proxy']))
    return out


def book(I, Mi, Di):
    r = (1 + BA.acct(dm, TB.byday(G.F0 + G.PB + I + Mi + Di), after_stop=False)[0]) * (1 + 0.5 * ovn) - 1
    e = np.cumprod(1 + r); return np.array(SB.yret(r)), float((1 - e / np.maximum.accumulate(e)).max() * 100)


def stt(T):
    p = np.array([t['pct'] for t in T]); return 100 * (p > 0).mean(), p.mean()


L = {'IBS-LONG': (I0, 1, 4), 'MIRROR': (M, -1, 5), 'DIP': (D, 1, 2)}
live = {k: fam(*v) for k, v in L.items()}
y0, dd0 = book(live['IBS-LONG'], live['MIRROR'], live['DIP'])
print(__doc__.split('\n')[0])
print(f"{'system / rule':<52}{'win':>5}{'avg':>8} | book 22 23 24 25 26                  | vs live | max DD | verdict")
for name in ('MIRROR', 'IBS-LONG', 'DIP'):
    w, a = stt(live[name]); print(f"{name + ' LIVE':<52}{w:>4.0f}%{a:>+7.2f}% | {' '.join(f'{x:+6.1f}' for x in y0)} |   +0.0 | {dd0:5.1f}% |")
    for g in (1, 3):
        for m, d in ((1.0, 1.0), (0.75, 0.75), (1.0, 0.75), (0.75, 1.0), (0.5, 0.75), (1.5, 1.0)):
            T = fam(*L[name], (g, m, d)); kw = dict(live); kw[name] = T
            y, dd = book(kw['IBS-LONG'], kw['MIRROR'], kw['DIP']); w, a = stt(T)
            tag = f"  {g * 5}-min: at {m:g}R lock +0.15R, then follow by {d:g}R"
            print(f"{tag:<52}{w:>4.0f}%{a:>+7.2f}% | {' '.join(f'{x:+6.1f}' for x in y)} | {y[:4].mean() - y0[:4].mean():+6.1f} | {dd:5.1f}% | {verdict(y)}")
    print()
print('ALL THREE together:')
for g in (1, 3):
    for m, d in ((1.0, 1.0), (0.75, 0.75)):
        T = {k: fam(*v, (g, m, d)) for k, v in L.items()}
        y, dd = book(T['IBS-LONG'], T['MIRROR'], T['DIP']); w, a = stt(T['IBS-LONG'] + T['MIRROR'] + T['DIP'])
        tag = f"  {g * 5}-min: at {m:g}R lock +0.15R, then follow by {d:g}R"
        print(f"{tag:<52}{w:>4.0f}%{a:>+7.2f}% | {' '.join(f'{x:+6.1f}' for x in y)} | {y[:4].mean() - y0[:4].mean():+6.1f} | {dd:5.1f}% | {verdict(y)}")
