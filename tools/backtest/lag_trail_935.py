#!/usr/bin/env python3
"""Lagged trailing stops for the 9:35 family (governor 2026-11-30: "better trend based stops like lag for 10 min or lag for 15, I am ok with a
higher win rate but lower return", after SOXS went +3.7% and then hit its 1% proxy stop). Research only. Massive 5-minute tape 2022-2026.
Rule TRAIL g d m: judge only on g-bar closes (g = 2 -> 10 minutes, 3 -> 15 minutes). Once the best g-bar close is m R up, sell at the next bar's
open when a g-bar close is d R under that best close. The 1% proxy stop and the 15:55 exit stay. R = 1% of the proxy = 3% on the leg.
Rule BE g m: once the best g-bar close is m R up, sell when a g-bar close falls back to the entry (break-even, lagged).
Reports per rule: win rate and average trade for MIRROR and for the whole family, book return by year, max drawdown, train/test verdict.
    python3 -I tools/backtest/lag_trail_935.py > tools/backtest/results/lag_trail_935_2026-11-30.txt"""
import os, sys, io, contextlib
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
with contextlib.redirect_stdout(io.StringIO()):
    import giveback_all as G
NS, ds, verdict, yb = G.NS, G.ds, G.verdict, G.yb
I0, M, D = G.I0, G.M, G.D
P3 = G.P3; BA, TB, SB = G.BA, G.TB, G.SB; dm, ovn = G.dm, G.ovn


def fam(base, side, sid, rule=None):
    out = []
    for t in base:
        b = ds.bars[t['proxy']][t['day']]; e = b[1][0]; sp = e * (1 - side * 0.01); r = e * 0.01; g = None; xj = NS.END - 1
        leave = False; best = 0.0
        for j in range(1, NS.END):
            o, h, l, c, v = b[j]; adv = l if side > 0 else h
            if leave: g = (o - e) * side; xj = j; break
            if (adv - sp) * side <= 0: g = ((sp if (o - sp) * side >= 0 else o) - e) * side; xj = j; break
            if rule and j % rule[1] == 0:                     # a g-bar close (bars 1..: 9:35 is bar 1; judge at the end of each g-bar block)
                cr = (c - e) * side / r; best = max(best, cr)
                kind, gg, d, m = rule
                if best >= m:
                    if kind == 'TRAIL' and cr <= best - d: leave = True
                    if kind == 'BE' and cr <= 0: leave = True
        if g is None: g = (b[NS.END][0] - e) * side
        out.append(dict(day=t['day'], k=1, xbar=xj, pct=3 * g / e * 100 - NS.COST, leg_risk=3.0, rv=t['rv'], sys=sid, proxy=t['proxy']))
    return out


def book(I, Mi, Di):
    r = (1 + BA.acct(dm, TB.byday(G.F0 + G.PB + I + Mi + Di), after_stop=False)[0]) * (1 + 0.5 * ovn) - 1
    e = np.cumprod(1 + r); return np.array(SB.yret(r)), float((1 - e / np.maximum.accumulate(e)).max() * 100)


def st(T):
    p = np.array([t['pct'] for t in T]); return 100 * (p > 0).mean(), p.mean()


y0, dd0 = book(fam(I0, 1, 4), fam(M, -1, 5), fam(D, 1, 2))
print(__doc__.split('\n')[0])
L = (fam(I0, 1, 4), fam(M, -1, 5), fam(D, 1, 2)); wm, am = st(L[1]); wf, af = st(L[0] + L[1] + L[2])
print(f"{'rule':<44}{'MIRROR win':>11}{'avg':>8}{'family win':>12}{'avg':>8} | book by year 22 23 24 25 26           | avg 22-25 | max DD | verdict")
def line(tag, I, Mi, Di):
    y, dd = book(I, Mi, Di); wm, am = st(Mi); wf, af = st(I + Mi + Di)
    print(f"{tag:<44}{wm:>10.0f}%{am:>+7.2f}%{wf:>11.0f}%{af:>+7.2f}% | {' '.join(f'{a:+6.1f}' for a in y)} | {y[:4].mean():+7.1f} ({y[:4].mean() - y0[:4].mean():+5.1f}) | {dd:5.1f}% | {verdict(y)}")
line('LIVE: 1% proxy stop, out 15:55', *L)
for g in (2, 3):
    for m in (0.5, 0.75, 1.0):
        for d in (0.5, 0.75, 1.0):
            rule = ('TRAIL', g, d, m)
            line(f"{g * 5}-min closes: trail {d:g}R once {m:g}R up", fam(I0, 1, 4, rule), fam(M, -1, 5, rule), fam(D, 1, 2, rule))
    for m in (0.5, 0.75, 1.0):
        rule = ('BE', g, 0, m)
        line(f"{g * 5}-min closes: break-even once {m:g}R up", fam(I0, 1, 4, rule), fam(M, -1, 5, rule), fam(D, 1, 2, rule))
print('\nMIRROR only (the other two keep the live exit):')
for g in (2, 3):
    for m, d in ((0.5, 0.5), (0.75, 0.75), (1.0, 0.75), (1.0, 1.0)):
        rule = ('TRAIL', g, d, m)
        line(f"MIRROR {g * 5}-min: trail {d:g}R once {m:g}R up", L[0], fam(M, -1, 5, rule), L[2])
