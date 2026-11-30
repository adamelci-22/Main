#!/usr/bin/env python3
"""Lagging profit-protect exits for the 9:35 family (governor 2026-11-30: "find stagnating or fading trades to take profit", after SOXS
reached about +4% and fell back under the entry). Research only. Massive 5-minute tape 2022-2026, live book (giveback_all.py's book),
train 2022/2024/2026, test 2023/2025, QUALIFIES / PASSES as in the other studies. R = 1% of the proxy = 3% on the leg.
Each rule arms only after the best 5-minute close reaches m R, then sells at the next bar's open when it fires:
  GIVE f m   : a close gives back f of the best close's gain.
  EMA n m    : a close crosses back through the n-bar EMA of the proxy closes (against the trade).
  STALL N m  : N bars pass with no new best close.
  LOCK m     : a close at or under the entry (break-even lock).
Rows: the rule on the whole family (IBS-LONG, MIRROR, DIP) and on MIRROR alone.
    python3 -I tools/backtest/lag_exit_935.py > tools/backtest/results/lag_exit_935_2026-11-30.txt"""
import os, sys, io, contextlib
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
with contextlib.redirect_stdout(io.StringIO()):
    import giveback_all as G
NS, ds, bk, verdict, yb = G.NS, G.ds, G.bk, G.verdict, G.yb
I0, M, D = G.I0, G.M, G.D


def fam(base, side, sid, rule=None):
    out = []
    for t in base:
        b = ds.bars[t['proxy']][t['day']]; e = b[1][0]; sp = e * (1 - side * 0.01); r = e * 0.01; g = None; bestc = 0.0; xj = NS.END - 1
        leave = False; ema = b[0][3]; since = 0; mfe = 0.0
        for j in range(1, NS.END):
            o, h, l, c, v = b[j]; fav, adv = (h, l) if side > 0 else (l, h)
            if leave: g = (o - e) * side; xj = j; break
            if (adv - sp) * side <= 0: g = ((sp if (o - sp) * side >= 0 else o) - e) * side; xj = j; break
            mfe = max(mfe, (fav - e) * side / r); cr = (c - e) * side / r
            if cr > bestc: bestc = cr; since = 0
            else: since += 1
            if rule:
                kind, a, m = rule
                if kind == 'EMA': ema = ema + (2 / (a + 1)) * (c - ema)
                if bestc >= m:
                    if kind == 'GIVE' and cr < (1 - a) * bestc: leave = True
                    elif kind == 'EMA' and (c - ema) * side < 0: leave = True
                    elif kind == 'STALL' and since >= a: leave = True
                    elif kind == 'LOCK' and cr <= 0: leave = True
        if g is None: g = (b[NS.END][0] - e) * side
        out.append(dict(day=t['day'], k=1, xbar=xj, pct=3 * g / e * 100 - NS.COST, leg_risk=3.0, rv=t['rv'], sys=sid, proxy=t['proxy'], mfe=mfe, R=g / r))
    return out


def row(tag, **kw):
    y = bk(**kw); print(f"   {verdict(y):<5}{tag:<40} {' '.join(f'{a:+7.1f}' for a in y)} | avg 22-25 {y[:4].mean():+6.1f} ({y[:4].mean() - yb[:4].mean():+5.1f})")


def stats(T):
    p = np.array([t['pct'] for t in T]); return f"n {len(p)} win {100 * (p > 0).mean():.0f}% avg {p.mean():+.2f}%"


print(__doc__.split('\n')[0])
print(f"   live book: {' '.join(f'{a:+7.1f}' for a in yb)} | avg 22-25 {yb[:4].mean():+.1f}   (years 2022 2023 2024 2025 2026)")
base = dict(I=fam(I0, 1, 4), Mi=fam(M, -1, 5), Di=fam(D, 1, 2))
print(f"   live trades: IBS-LONG {stats(base['I'])} | MIRROR {stats(base['Mi'])} | DIP {stats(base['Di'])}\n")
RULES = [('GIVE', f, m) for m in (0.5, 0.75, 1.0, 1.25) for f in (0.3, 0.5, 0.7)]
RULES += [('EMA', n, m) for m in (0.5, 0.75, 1.0, 1.5) for n in (6, 9, 20)]
RULES += [('STALL', n, m) for m in (0.5, 0.75, 1.0, 1.5) for n in (6, 12, 18, 24)]
RULES += [('LOCK', 0, m) for m in (0.5, 0.75, 1.0, 1.5)]
for rule in RULES:
    k, a, m = rule
    tag = {'GIVE': f"give back {a:.0%} once {m:g}R", 'EMA': f"{a}-bar EMA cross once {m:g}R", 'STALL': f"{a * 5} min no new high once {m:g}R",
           'LOCK': f"break-even lock once {m:g}R"}[k]
    Mr = fam(M, -1, 5, rule)
    row('family: ' + tag, I=fam(I0, 1, 4, rule), Mi=Mr, Di=fam(D, 1, 2, rule))
    row('MIRROR: ' + tag, Mi=Mr)
    print(f"         MIRROR trades with the rule: {stats(Mr)}")
