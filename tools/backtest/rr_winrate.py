#!/usr/bin/env python3
"""Where each live system sits on the risk:reward vs win-rate chart (governor 2026-11-30, the RR/win-rate cheatsheet). Research only.
Massive 5-minute tape 2022-2026 trades per system: win rate, average win and average loss (% of the leg), payoff = avg win / avg loss (the chart's
1:X), break-even win rate = 1 / (1 + payoff), edge = win rate - break-even, expectancy per trade, profit factor.
    python3 -I tools/backtest/rr_winrate.py > tools/backtest/results/rr_winrate_2026-11-30.txt"""
import os, sys, io, contextlib, statistics as st
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
with contextlib.redirect_stdout(io.StringIO()):
    import giveback_all as G
    import half_exit_mirror as H
NS, ds = G.NS, G.ds


def fam(base, side):
    out = []
    for t in base:
        b = ds.bars[t['proxy']][t['day']]; e = b[1][0]; sp = e * (1 - side * 0.01); g = None
        for j in range(1, NS.END):
            o, h, l, c, v = b[j]; adv = l if side > 0 else h
            if (adv - sp) * side <= 0: g = ((sp if (o - sp) * side >= 0 else o) - e) * side; break
        if g is None: g = (b[NS.END][0] - e) * side
        out.append(3 * g / e * 100 - NS.COST)
    return out


def rel():
    out = []
    for p in ('SOXX', 'IWM', 'XLK', 'DIA', 'XLF'):
        if p not in ds.bars: continue
        for d in G.dm:
            b = ds.bars[p].get(d); q = ds.bars['QQQ'].get(d)
            if not b or not q or len(b) < 78 or len(q) < 78: continue
            i = ds.idx[d]; hist = [ds.bars[p][x][-1][3] / ds.bars[p][x][0][0] - ds.bars['QQQ'][x][-1][3] / ds.bars['QQQ'][x][0][0]
                                   for x in ds.days[max(0, i - 20):i] if x in ds.bars[p] and x in ds.bars['QQQ']]
            if len(hist) < 15: continue
            sd = st.pstdev(hist) or 1e-9
            for j in range(48, 72):
                rp = b[j][3] / b[0][0] - q[j][3] / q[0][0]
                if abs(rp) * 100 >= 1.0 and abs(rp) >= 2.5 * sd:
                    s = -1 if rp > 0 else 1; k = j + 1; e = b[k][0]; gap = abs(rp) * e; stop = e - s * gap; T = e + s * gap / 2; px = None
                    for jj in range(k, NS.END):
                        o, h, l, c, v = b[jj]; fav, adv = (h, l) if s > 0 else (l, h)
                        if (adv - stop) * s <= 0: px = stop if (o - stop) * s >= 0 else o; break
                        if (fav - T) * s >= 0: px = T if (o - T) * s <= 0 else o; break
                    if px is None: px = b[NS.END][0]
                    out.append((px - e) * s / e * 300 - NS.COST); break
    return out


SYS = [('PULLBACK', [t['pct'] for t in G.PB]), ('IBS-LONG', fam(G.I0, 1)), ('MIRROR old (stop, 15:55)', fam(G.M, -1)),
       ('MIRROR v5.2.71 (15-min trail)', [t['pct'] for t in H.base]), ('DIP', fam(G.D, 1)), ('RELVAL', rel()),
       ('OVERNIGHT', [x * 100 for x in G.ovn if x != 0])]
print(__doc__.split('\n')[0])
print(f"{'system':<32}{'trades':>7}{'win':>6}{'avg win':>9}{'avg loss':>10}{'reward:risk':>13}{'break-even':>12}{'edge':>7}{'per trade':>11}{'PF':>6}")
for name, P in SYS:
    P = np.array(P); w = P[P > 0]; l = -P[P <= 0]; aw, al = w.mean(), l.mean(); pay = aw / al; be = 1 / (1 + pay) * 100; wr = 100 * len(w) / len(P)
    print(f"{name:<32}{len(P):>7}{wr:>5.0f}%{aw:>+8.2f}%{-al:>+9.2f}%{'1:' + format(pay, '.2f'):>13}{be:>11.0f}%{wr - be:>+6.0f}%{P.mean():>+10.2f}%{w.sum() / l.sum():>6.2f}")
