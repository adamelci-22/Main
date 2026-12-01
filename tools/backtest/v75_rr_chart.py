#!/usr/bin/env python3
"""Each live system on the risk:reward vs win-rate chart under v5.2.75 (governor 2026-12-01: "which is the best and worst, which need the most help to
enter the green"). Research only. Full live-rules universe (dash_backtest tape), trade level, leg % per trade, costs in. Break-even win rate = 1 / (1 + R:R).
Edge = win rate - break-even. Train 2022/2024/2026, test 2023/2025.
    python3 -I tools/backtest/v75_rr_chart.py SCRATCH_OUT UNI_DIR > tools/backtest/results/v75_rr_chart_2026-12-01.txt"""
import os, sys, io, contextlib
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
with contextlib.redirect_stdout(io.StringIO()):
    import v74_pb_up as V
R, C, X = V.R, V.C, V.X; DB = C.DB
PB = [t for t in V.PB if V.R.qprior(t['day']) <= 1.0]
OV = []
for d, v in DB.S.items():
    c = [t for t in v if t['kind'] == 'long']
    if c: t = max(c, key=lambda t: t['rv']); OV.append(dict(day=d, pct=t['pct']))
SYS = [('PULLBACK', PB), ('IBS-LONG', DB.I0), ('MIRROR', C.MF), ('DIP', X.DR), ('RELVAL', R.R0), ('OVERNIGHT', OV)]


def st(P):
    P = np.asarray(P); w = P[P > 0]; l = -P[P <= 0]; rr = w.mean() / l.mean() if len(w) and len(l) else 0
    be = 100 / (1 + rr) if rr else 100; gl = l.sum(); pf = w.sum() / gl if gl else 9.99
    return len(P), 100 * (P > 0).mean(), w.mean() if len(w) else 0, -l.mean() if len(l) else 0, rr, be, P.mean(), pf


print(__doc__.split('\n')[0])
print(f"{'system':<10}{'trades':>7}{'win':>6}{'avg win':>9}{'avg loss':>9}{'R:R':>8}{'BE win':>8}{'edge':>7}{'per trade':>10}{'PF':>6} | {'train PF':>8} {'test PF':>8} | per-year PF 22 23 24 25 26")
for nm, T in SYS:
    n, w, aw, al, rr, be, mu, pf = st([t['pct'] for t in T])
    tr = st([t['pct'] for t in T if t['day'][:4] in V.TRY])[7]; te = st([t['pct'] for t in T if t['day'][:4] in V.TEY])[7]
    py = ' '.join(f"{st([t['pct'] for t in T if t['day'][:4] == y])[7]:4.2f}" for y in ('2022', '2023', '2024', '2025', '2026'))
    print(f"{nm:<10}{n:>7}{w:>5.0f}%{aw:>+8.2f}%{al:>+8.2f}%{'1:' + format(rr, '.2f'):>8}{be:>7.0f}%{w - be:>+6.0f}{mu:>+9.2f}%{pf:>6.2f} | {tr:>8.2f} {te:>8.2f} | {py}")
