#!/usr/bin/env python3
"""v5.2.73 book check and the PULLBACK "skip after a QQQ day down more than 2%" detail (governor 2026-12-01: "tell me more about this one"). Research only.
Base = v5.2.73: v5.2.72 book with RELVAL back at 100% of cash and the DIP prior-day range filter (0.93%). Full live-rules book, costs in.
    python3 -I tools/backtest/v73_pb_detail.py SCRATCH_OUT UNI_DIR > tools/backtest/results/v73_pb_detail_2026-12-01.txt"""
import os, sys, io, contextlib
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
with contextlib.redirect_stdout(io.StringIO()):
    import v73_research as R
C, comp, TRAIN, TEST = R.C, R.comp, R.TRAIN, R.TEST
DR = [t for t in C.DF if R.prange(t) >= 0.93]
B73 = dict(F0=R.size(R.R0, 1.0), P0=C.PL, M=C.MF, D=DR, w=0.5)


def show(tag, **kw):
    a = dict(B73); a.update(kw); y, dd, tot, mar = R.book(**a)
    print(f"{tag:<52}| {' '.join(f'{x:+6.1f}' for x in y)} | {tot:>+7.0f}% | {comp(y, TRAIN):>+6.0f}% | {comp(y, TEST):>+5.0f}% | {dd:5.1f}% | {mar:5.2f}")
    return y, dd


print(__doc__.split('\n')[0])
print(f"{'book':<52}| year returns 22 23 24 25 26             | 5-yr    | train  | test  | max DD | MAR")
show('v5.2.72 (RELVAL 50%, no DIP range filter)', F0=R.size(R.R0, 0.5), D=C.DF)
show('v5.2.73 live (RELVAL 100% + DIP range filter)')
print('\nPULLBACK: skip after a QQQ day down more than X% (on the v5.2.73 book)')
for x in (-1.0, -1.5, -2.0, -2.5, -3.0):
    PQ = [t for t in C.PL if R.qprior(t['day']) >= x]; show(f"  skip after QQQ < {x:+.1f}% ({len(C.PL) - len(PQ)} trades cut)", P0=PQ)
print('\nPULLBACK trades split by the prior QQQ day (leg % per trade, costs in)')
for lo, hi, tag in ((-99, -2.0, 'after QQQ down more than 2%'), (-2.0, 0, 'after QQQ down 0-2%'), (0, 99, 'after QQQ up')):
    T = [t for t in C.PL if lo <= R.qprior(t['day']) < hi]
    for yrs, nm in ((('2022', '2024', '2026'), 'train'), (('2023', '2025'), 'test')):
        P = np.array([t['pct'] for t in T if t['day'][:4] in yrs])
        if len(P): print(f"  {tag:<30} {nm:<5} n {len(P):3d} | win {100 * (P > 0).mean():3.0f}% | avg {P.mean():+.2f}% | PF {R.pf([t for t in T if t['day'][:4] in yrs]):.2f} | sum {P.sum():+.1f}%")
    by = {}
    for t in T: by.setdefault(t['day'][:4], []).append(t['pct'])
    print(f"  {'':<30} per year: " + ' '.join(f"{y} n{len(v)} {sum(v):+.1f}%" for y, v in sorted(by.items())))
