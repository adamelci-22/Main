#!/usr/bin/env python3
"""Follow-up to v76_fix (governor 2026-12-01 "Let's fix relval and ibs long"): RELVAL by side (the inverse leg loses on train and test), IBS-LONG stop width
(1R is too tight), at full size and at constant 3% risk, then the combination. Research only. Same book, base v5.2.75, costs in. Train 2022/2024/2026, test 2023/2025.
    python3 -I tools/backtest/v76_fix2.py SCRATCH_OUT UNI_DIR > tools/backtest/results/v76_fix2_2026-12-01.txt"""
import os, sys, io, contextlib
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
with contextlib.redirect_stdout(io.StringIO()):
    import v76_fix as F
R, line, tl, HEAD, F0 = F.R, F.line, F.tl, F.HEAD, F.F
R0, I0 = F.R0, F.I0
print(__doc__.split('\n')[0]); print(HEAD)
line('v5.2.75 book (base)')
print('\nRELVAL by side')
LG = [t for t in R0 if t['side'] > 0]; IV = [t for t in R0 if t['side'] < 0]
line(f"RELVAL long leg only ({F.tl(LG)})", F0=F0(LG))
line("RELVAL long leg 100%, inverse leg 50%", F0=F0(LG) + R.size(IV, 0.5))
for p in R.RP:
    a = [t for t in R0 if t['proxy'] == p]
    print(f"    {p:<5} long {F.tl([t for t in a if t['side'] > 0])} | inverse {F.tl([t for t in a if t['side'] < 0])}")
L125 = [t for t in F.rel(sm=1.25) if t['side'] > 0]; line(f"RELVAL long leg only, stop 1.25 gap ({F.tl(L125)})", F0=F0(L125))
print('\nIBS-LONG stop width (full size = 100% of cash; 3% risk = shares cut so the leg stop risks 3% of the account)')
for s in (1.25, 1.5, 1.75, 2.0):
    T = [F.ibs_sim(t, stop=s) for t in I0]
    line(f"stop {s:g}R, full size ({F.tl(T)})", I=T)
    line(f"stop {s:g}R, 3% risk ({100 / s:.0f}% of cash)", I=[dict(t, leg_risk=3.0 * s) for t in T])
print('\nCOMBINED')
I15 = [F.ibs_sim(t, stop=1.5) for t in I0]
line("RELVAL long only + IBS-LONG stop 1.5R full size", F0=F0(LG), I=I15)
line("RELVAL long only + IBS-LONG stop 1.5R 3% risk", F0=F0(LG), I=[dict(t, leg_risk=4.5) for t in I15])
print('\nFINAL CANDIDATES (IBS-LONG stop 1.75R full size)')
I175 = [F.ibs_sim(t, stop=1.75) for t in I0]
line("IBS-LONG 1.75R alone", I=I175)
line("IBS-LONG 1.75R + RELVAL inverse leg at 50%", F0=F0(LG) + R.size(IV, 0.5), I=I175)
line("IBS-LONG 1.75R + RELVAL long leg only", F0=F0(LG), I=I175)
