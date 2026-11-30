#!/usr/bin/env python3
"""Half sold at a fixed target no matter what (governor 2026-11-30: "what about half sold on R1 no matter what"). Research only.
Massive 5-minute tape 2022-2026, giveback_all.py's book. A resting limit sells half the shares the moment the proxy touches +T R (intrabar).
The other half keeps: MIRROR the v5.2.71 15-minute trail ('trail') or the trail with its stop moved to break-even after the half ('trail+BE');
IBS-LONG and DIP the live exit ('hold') or the live exit with the stop at break-even after the half ('BE'). R = 1% of the proxy.
Baseline = the live book from Tue 2026-12-01 (v5.2.71).
    python3 -I tools/backtest/half_target.py > tools/backtest/results/half_target_2026-11-30.txt"""
import os, sys, io, contextlib
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
with contextlib.redirect_stdout(io.StringIO()):
    import giveback_all as G
NS, ds = G.NS, G.ds; BA, TB, SB = G.BA, G.TB, G.SB; dm, ovn = G.dm, G.ovn
TR = (3, 0.5, 0.75)


def run(t, side, sid, T=None, rest='hold'):
    b = ds.bars[t['proxy']][t['day']]; e = b[1][0]; r = e * 0.01; sp = e - side * r; tgt = e + side * T * r if T else None
    rem, g, xj, best, leave, done = 1.0, 0.0, NS.END - 1, 0.0, False, False
    trail = rest.startswith('trail')
    for j in range(1, NS.END):
        o, h, l, c, v = b[j]; fav, adv = (h, l) if side > 0 else (l, h)
        if leave: g += rem * (o - e) * side; rem = 0; xj = j; break
        if (adv - sp) * side <= 0: g += rem * ((sp if (o - sp) * side >= 0 else o) - e) * side; rem = 0; xj = j; break
        if tgt is not None and not done and (fav - tgt) * side >= 0:
            px = tgt if (o - tgt) * side <= 0 else o; g += 0.5 * (px - e) * side; rem = 0.5; done = True
            if rest.endswith('BE'): sp = e
        if trail and j % TR[0] == 0:
            cr = (c - e) * side / r; best = max(best, cr)
            if best >= TR[1] and cr <= best - TR[2]: leave = True
    if rem > 0: g += rem * (b[NS.END][0] - e) * side
    return dict(day=t['day'], k=1, xbar=xj, pct=3 * g / e * 100 - NS.COST, leg_risk=3.0, rv=t['rv'], sys=sid, proxy=t['proxy'])


LIVE = dict(I=[run(t, 1, 4) for t in G.I0], M=[run(t, -1, 5, None, 'trail') for t in G.M], D=[run(t, 1, 2) for t in G.D])


def book(I, M, D):
    rr = (1 + BA.acct(dm, TB.byday(G.F0 + G.PB + I + M + D), after_stop=False)[0]) * (1 + 0.5 * ovn) - 1
    e = np.cumprod(1 + rr); return np.array(SB.yret(rr)), float((1 - e / np.maximum.accumulate(e)).max() * 100)


y0, dd0 = book(**LIVE)


def st(T):
    p = np.array([t['pct'] for t in T]); w = p[p > 0]; l = -p[p <= 0]; return 100 * len(w) / len(p), p.mean(), w.mean() / l.mean()


def verdict(y):
    q = np.prod(1 + y[[0, 2, 4]] / 100) > np.prod(1 + y0[[0, 2, 4]] / 100) and (y[[0, 2, 4]] > y0[[0, 2, 4]]).sum() >= 2
    return 'PASS' if q and (y[[1, 3]] > y0[[1, 3]]).all() else 'qual' if q else ''


print(__doc__.split('\n')[0])
print(f"LIVE v5.2.71 book: {' '.join(f'{x:+6.1f}' for x in y0)} | avg 22-25 {y0[:4].mean():+.1f} | max DD {dd0:.1f}%\n")
print(f"{'rule':<46}{'win':>5}{'avg':>8}{'R:R':>8} | book 22 23 24 25 26                  | vs live | max DD | verdict")
for key, side, sid, base, rests in (('M', -1, 5, G.M, ('trail', 'trail+BE')), ('I', 1, 4, G.I0, ('hold', 'BE')), ('D', 1, 2, G.D, ('hold', 'BE'))):
    name = {'M': 'MIRROR', 'I': 'IBS-LONG', 'D': 'DIP'}[key]; w, a, pr = st(LIVE[key])
    print(f"{name + ' live':<46}{w:>4.0f}%{a:>+7.2f}%{'1:' + format(pr, '.2f'):>8} |")
    for T in (0.75, 1.0, 1.5):
        for rest in rests:
            Tr = [run(t, side, sid, T, rest) for t in base]; kw = dict(LIVE); kw[key] = Tr; y, dd = book(**kw); w, a, pr = st(Tr)
            print(f"{f'  half at +{T:g}R, rest {rest}':<46}{w:>4.0f}%{a:>+7.2f}%{'1:' + format(pr, '.2f'):>8} | {' '.join(f'{x:+6.1f}' for x in y)} | {y[:4].mean() - y0[:4].mean():+6.1f} | {dd:5.1f}% | {verdict(y)}")
    print()
