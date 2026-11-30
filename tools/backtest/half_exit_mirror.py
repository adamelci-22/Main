#!/usr/bin/env python3
"""Half-exit on two moves down for MIRROR (governor 2026-11-30: "beyond 1R after 10 min of two moves down we sell half?"). Research only.
Massive 5-minute tape 2022-2026, giveback_all.py's book. Baseline = v5.2.71 (MIRROR 15-minute trail 0.75R armed at 0.5R).
HALF g m: once the best g-bar close is m R up, two g-bar closes in a row each lower (against the trade) than the one before sell half at the next
bar's open. The other half keeps either the v5.2.71 trail ('+trail'), the old live exit ('+hold': 1% stop, 15:55), or the trail plus its stop moved
to break-even after the half ('+trail+BE'). g = 1 (two 5-minute moves = 10 minutes) or 2 (two 10-minute moves). R = 1% of the proxy.
    python3 -I tools/backtest/half_exit_mirror.py > tools/backtest/results/half_exit_mirror_2026-11-30.txt"""
import os, sys, io, contextlib
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
with contextlib.redirect_stdout(io.StringIO()):
    import giveback_all as G
NS, ds, verdict = G.NS, G.ds, G.verdict
I0, M, D = G.I0, G.M, G.D
BA, TB, SB = G.BA, G.TB, G.SB; dm, ovn = G.dm, G.ovn
TR = (3, 0.5, 0.75)   # v5.2.71


def run(t, side, half=None, rest='trail'):
    b = ds.bars[t['proxy']][t['day']]; e = b[1][0]; r = e * 0.01; sp = e - side * r
    rem, g = 1.0, 0.0; xj = NS.END - 1; best3 = 0.0; leave = False; bestc = 0.0; prev = None; down = 0; halfdone = False; sell_half = False
    for j in range(1, NS.END):
        o, h, l, c, v = b[j]; adv = l if side > 0 else h
        if sell_half and not halfdone:
            g += 0.5 * (o - e) * side; rem -= 0.5; halfdone = True; sell_half = False
            if rest == 'trail+BE' and (e - sp) * side > 0: sp = e
        if leave: g += rem * (o - e) * side; rem = 0; xj = j; break
        if (adv - sp) * side <= 0: g += rem * ((sp if (o - sp) * side >= 0 else o) - e) * side; rem = 0; xj = j; break
        if rest in ('trail', 'trail+BE') and j % TR[0] == 0:
            cr = (c - e) * side / r; best3 = max(best3, cr)
            if best3 >= TR[1] and cr <= best3 - TR[2]: leave = True
        if half and not halfdone and j % half[0] == 0:
            cr = (c - e) * side / r; bestc = max(bestc, cr)
            if prev is not None: down = down + 1 if cr < prev else 0
            prev = cr
            if bestc >= half[1] and down >= 2: sell_half = True
    if rem > 0: g += rem * (b[NS.END][0] - e) * side
    return dict(day=t['day'], k=1, xbar=xj, pct=3 * g / e * 100 - NS.COST, leg_risk=3.0, rv=t['rv'], sys=5, proxy=t['proxy'], half=halfdone)


def fam_live(base, side, sid):
    out = []
    for t in base:
        b = ds.bars[t['proxy']][t['day']]; e = b[1][0]; sp = e * (1 - side * 0.01); g = None; xj = NS.END - 1
        for j in range(1, NS.END):
            o, h, l, c, v = b[j]; adv = l if side > 0 else h
            if (adv - sp) * side <= 0: g = ((sp if (o - sp) * side >= 0 else o) - e) * side; xj = j; break
        if g is None: g = (b[NS.END][0] - e) * side
        out.append(dict(day=t['day'], k=1, xbar=xj, pct=3 * g / e * 100 - NS.COST, leg_risk=3.0, rv=t['rv'], sys=sid, proxy=t['proxy']))
    return out


IL, DL = fam_live(I0, 1, 4), fam_live(D, 1, 2)


def book(Mi):
    r = (1 + BA.acct(dm, TB.byday(G.F0 + G.PB + IL + Mi + DL), after_stop=False)[0]) * (1 + 0.5 * ovn) - 1
    e = np.cumprod(1 + r); return np.array(SB.yret(r)), float((1 - e / np.maximum.accumulate(e)).max() * 100)


def st(T):
    p = np.array([t['pct'] for t in T]); return 100 * (p > 0).mean(), p.mean(), sum(t.get('half', False) for t in T)


base = [run(t, -1, None, 'trail') for t in M]; yb, ddb = book(base)
old = [run(t, -1, None, 'hold') for t in M]; yo, ddo = book(old)
print(__doc__.split('\n')[0])
print(f"{'MIRROR exit':<46}{'win':>5}{'avg':>8}{'halves':>8} | book 22 23 24 25 26                  | vs v5.2.71 | max DD | verdict vs v5.2.71")
def line(tag, T, y, dd):
    w, a, nh = st(T); q = np.prod(1 + y[[0, 2, 4]] / 100) > np.prod(1 + yb[[0, 2, 4]] / 100) and (y[[0, 2, 4]] > yb[[0, 2, 4]]).sum() >= 2
    v = 'PASS' if q and (y[[1, 3]] > yb[[1, 3]]).all() else 'qual' if q else ''
    print(f"{tag:<46}{w:>4.0f}%{a:>+7.2f}%{nh:>8} | {' '.join(f'{x:+6.1f}' for x in y)} | {y[:4].mean() - yb[:4].mean():+8.1f} | {dd:5.1f}% | {v}")
line('old live (1% stop, 15:55)', old, yo, ddo)
line('v5.2.71 trail (baseline)', base, yb, ddb)
for g in (1, 2):
    for m in (0.75, 1.0, 1.25, 1.5):
        for rest in ('trail', 'trail+BE', 'hold'):
            T = [run(t, -1, (g, m), rest) for t in M]; y, dd = book(T)
            line(f"half at {m:g}R + two {g * 5}-min moves down, {'+' + rest}", T, y, dd)
