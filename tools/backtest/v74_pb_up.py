#!/usr/bin/env python3
"""PULLBACK after a QQQ up day (governor 2026-12-01: "check the pull back after qqq up"). Research only. Base = v5.2.74 book: v5.2.73 plus the PULLBACK
skip after QQQ fell more than 2%. Trade splits (leg %, costs in) by the size of the prior QQQ up day, QQQ's trend (prior close vs its 20-day average),
today's QQQ gap, the leg, and the year; then the candidate filters on the full live-rules book. Train 2022/2024/2026, test 2023/2025.
    python3 -I tools/backtest/v74_pb_up.py SCRATCH_OUT UNI_DIR > tools/backtest/results/v74_pb_up_2026-12-01.txt"""
import os, sys, io, contextlib, statistics as st
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
with contextlib.redirect_stdout(io.StringIO()):
    import v73_pb_detail as X
R, C, comp, TRAIN, TEST = X.R, X.C, X.comp, X.TRAIN, X.TEST
TRY, TEY = ('2022', '2024', '2026'), ('2023', '2025')
PB = [t for t in C.PL if R.qprior(t['day']) >= -2.0]
B74 = dict(X.B73, P0=PB)


def qtrend(d):
    p = R.prev(d); i = R.IDX[p]; c = [C.dclose('QQQ', x) for x in R.DAYS[max(0, i - 20):i]]; c = [x for x in c if x]; pc = C.dclose('QQQ', p)
    return (pc / st.mean(c) - 1) * 100 if pc and len(c) >= 16 else 0.0


def leg(t): return t.get('ticker') or t.get('proxy') or t.get('leg') or '?'


def row(tag, T):
    out = []
    for yrs in (TRY, TEY):
        P = np.array([t['pct'] for t in T if t['day'][:4] in yrs])
        out.append(f"n {len(P):3d} win {100 * (P > 0).mean():3.0f}% avg {P.mean():+.2f}% PF {R.pf([t for t in T if t['day'][:4] in yrs]):4.2f}" if len(P) else f"{'n   0':<32}")
    by = {}
    for t in T: by.setdefault(t['day'][:4], []).append(t['pct'])
    print(f"  {tag:<36}| train {out[0]} | test {out[1]} | " + ' '.join(f"{y[2:]}:{sum(v):+5.1f}" for y, v in sorted(by.items())))


def show(tag, **kw):
    a = dict(B74); a.update(kw); y, dd, tot, mar = R.book(**a)
    print(f"  {tag:<50}| {' '.join(f'{x:+6.1f}' for x in y)} | {tot:>+7.0f}% | {comp(y, TRAIN):>+6.0f}% | {comp(y, TEST):>+5.0f}% | {dd:5.1f}% | {mar:5.2f}")


print(__doc__.split('\n')[0])
print(f"PULLBACK trades on the v5.2.74 book: {len(PB)}. Keys seen: {sorted(PB[0].keys())}\n")
up = [t for t in PB if R.qprior(t['day']) >= 0]
print('A. PULLBACK split by the prior QQQ day (leg %, costs in; per-year sums at the right)')
for lo, hi in ((-2, 0), (0, 0.5), (0.5, 1.0), (1.0, 2.0), (2.0, 99)):
    row(f"QQQ prior day {lo:+.1f}% to {hi:+.1f}%", [t for t in PB if lo <= R.qprior(t['day']) < hi])
print('\nB. After a QQQ up day, split by QQQ trend (prior close vs its 20-day average)')
for lo, hi, nm in ((-99, -2, 'QQQ more than 2% under its 20-day'), (-2, 0, 'QQQ 0-2% under its 20-day'), (0, 2, 'QQQ 0-2% over its 20-day'), (2, 99, 'QQQ more than 2% over its 20-day')):
    row(nm, [t for t in up if lo <= qtrend(t['day']) < hi])
print('\nC. After a QQQ up day, split by today\'s QQQ gap')
for lo, hi in ((-99, -0.3), (-0.3, 0.3), (0.3, 99)):
    row(f"QQQ gap {lo:+.1f}% to {hi:+.1f}%", [t for t in up if lo <= R.qgap(t['day']) < hi])
print('\nD. After a QQQ up day, split by leg')
for lg in sorted({leg(t) for t in up}): row(f"leg {lg}", [t for t in up if leg(t) == lg])
print('\nE. Candidate filters on the full live-rules book')
print(f"  {'':<50}| year returns 22 23 24 25 26             | 5-yr    | train  | test  | max DD | MAR")
show('v5.2.74 book (base)')
for x in (0.5, 1.0, 1.5, 2.0):
    T = [t for t in PB if R.qprior(t['day']) < x]; show(f"skip after QQQ up more than {x:g}% ({len(PB) - len(T)} cut)", P0=T)
T = [t for t in PB if not (R.qprior(t['day']) >= 0 and qtrend(t['day']) >= 0)]; show(f"skip after QQQ up while QQQ over its 20-day ({len(PB) - len(T)} cut)", P0=T)
T = [t for t in PB if not (R.qprior(t['day']) >= 0 and R.qgap(t['day']) >= 0.3)]; show(f"skip after QQQ up and gap up 0.3%+ ({len(PB) - len(T)} cut)", P0=T)
T = [t for t in PB if R.qprior(t['day']) < 0]; show(f"PULLBACK only after QQQ down 0-2% ({len(PB) - len(T)} cut)", P0=T)
show('PULLBACK off entirely', P0=[])
