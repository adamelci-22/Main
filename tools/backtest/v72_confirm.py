#!/usr/bin/env python3
"""v5.2.72 confirmation on the full live-rules book (governor 2026-11-30 "Do it"; promised check on the dashboard backtest). Research only.
Book = dash_backtest.py's universe book (RELVAL on SOXX IWM XLK DIA XLF XLRE XLE at 100% of cash, PULLBACK legs SOXS LABD TECS UVXY TECL, the 9:35
family on every live proxy plus SPY, overnight leg QQQ SOXX IWM XLK FXI at 50%, one shared account, costs in), with the v5.2.71 MIRROR trail.
Rows add the v5.2.72 changes one at a time, then all four. Train 2022/2024/2026, test 2023/2025.
    python3 -I tools/backtest/v72_confirm.py SCRATCH_OUT UNI_DIR > tools/backtest/results/v72_confirm_2026-11-30.txt"""
import os, sys, io, contextlib, statistics as st
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
out, uni = sys.argv[1], sys.argv[2]
sys.argv = [sys.argv[0], out, uni]
with contextlib.redirect_stdout(io.StringIO()):
    import dash_backtest as DB
NS, BA, TB, SB, dm, ovn, ds = DB.NS, DB.BA, DB.TB, DB.SB, DB.dm, DB.ovn, DB.dsu
DAYS = sorted({d for p in ds.bars for d in ds.bars[p]}); IDX = {d: i for i, d in enumerate(DAYS)}
TRAIN, TEST = [0, 2, 4], [1, 3]


def trail(t):
    b = ds.bars[t['proxy']][t['day']]; k = t['k']; e = b[k][0]; r = e * 0.01; sp = e + r; best = 0.0; leave = False; g = None; xj = NS.END - 1
    for j in range(k, NS.END):
        o, h, l, c, v = b[j]
        if leave: g = e - o; xj = j; break
        if h >= sp: g = e - (sp if o <= sp else o); xj = j; break
        if j % 3 == 0:
            cr = (e - c) / r; best = max(best, cr)
            if best >= 0.5 and cr <= best - 0.75: leave = True
    if g is None: g = e - b[NS.END][0]
    return dict(t, xbar=xj, pct=3 * g / e * 100 - NS.COST)


def dclose(p, d):
    b = ds.bars.get(p, {}).get(d); return b[-1][3] if b else None


def dip_ok(t):
    i = IDX[t['day']]; c = [dclose(t['proxy'], x) for x in DAYS[max(0, i - 21):i - 1]]; c = [x for x in c if x]; pc = dclose(t['proxy'], DAYS[i - 1])
    return not pc or len(c) < 16 or (pc / st.mean(c) - 1) * 100 >= -3.42


def mir_ok(t):
    q = ds.bars['QQQ'].get(t['day']); return not q or (q[0][3] / q[0][0] - 1) * 100 <= 0.16


M1 = [trail(t) for t in DB.M]
MF = [t for t in M1 if mir_ok(t)]; DF = [t for t in DB.D if dip_ok(t)]
RH = [dict(t, pct=t['pct'] * 0.5) for t in DB.F0]
PL = [t for t in DB.P0 if t['k'] >= 12]


def book(F0=DB.F0, P0=DB.P0, M=M1, D=DB.D):
    r = (1 + BA.acct(dm, TB.byday(F0 + P0 + DB.I0 + M + D), after_stop=False)[0]) * (1 + 0.5 * ovn) - 1
    e = np.cumprod(1 + r); return np.array(SB.yret(r)), float((1 - e / np.maximum.accumulate(e)).max() * 100), (e[-1] - 1) * 100


def comp(y, i): return (np.prod(1 + y[i] / 100) - 1) * 100


print(__doc__.split('\n')[0])
print(f"trades: MIRROR {len(M1)} -> {len(MF)}, DIP {len(DB.D)} -> {len(DF)}, RELVAL {len(DB.F0)}, PULLBACK {len(DB.P0)} -> {len(PL)}\n")
print(f"{'book':<40}| year returns 22 23 24 25 26             | 5-yr total | train   | test   | max DD | verdict")
y0, dd0, _ = book()
for tag, kw in (('v5.2.71 live-rules book', {}), ('+ MIRROR QQQ first-bar filter', dict(M=MF)), ('+ DIP 20-day floor', dict(D=DF)),
                ('+ both filters', dict(M=MF, D=DF)), ('+ RELVAL at 50%', dict(F0=RH)), ('+ PULLBACK from 10:30', dict(P0=PL)),
                ('v5.2.72 (all four)', dict(M=MF, D=DF, F0=RH, P0=PL))):
    y, dd, tot = book(**kw)
    q = comp(y, TRAIN) > comp(y0, TRAIN) and (y[TRAIN] > y0[TRAIN]).sum() >= 2
    v = '' if not kw else 'PASS' if q and comp(y, TEST) > comp(y0, TEST) else 'qual' if q else 'test better' if comp(y, TEST) > comp(y0, TEST) else 'worse'
    print(f"{tag:<40}| {' '.join(f'{x:+6.1f}' for x in y)} | {tot:>+9.0f}% | {comp(y, TRAIN):>+6.0f}% | {comp(y, TEST):>+5.0f}% | {dd:5.1f}% | {v}")
