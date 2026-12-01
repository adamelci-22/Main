#!/usr/bin/env python3
"""v77_deep follow-up: the exit changes that held up (DIP full take-profit at +2R, DIP variable stop, MIRROR stop to +1R after +2R), alone and together.
Research only. Same book and metrics as v77_deep (base v5.2.76).
    python3 -I tools/backtest/v77_combo.py SCRATCH_OUT UNI_DIR > tools/backtest/results/v77_combo_2026-12-01.txt"""
import os, sys, io, contextlib
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
with contextlib.redirect_stdout(io.StringIO()):
    import v77_deep as D
print(__doc__.split('\n')[0]); print(D.HEAD); D.line('v5.2.76 book (base)')
fam, X, C = D.fam, D.X, D.C
d_tp = [fam(t, 1, 1.0, tp=2.0) for t in X.DR]; d_atr = [fam(t, 1, 1.0, atr=True) for t in X.DR]; d_both = [fam(t, 1, 1.0, tp=2.0, atr=True) for t in X.DR]
d_h2 = [fam(t, 1, 1.0, half=2.0) for t in X.DR]
m_lk = [fam(t, -1, 1.0, trail=(3, 0.5, 0.75), lock=(2.0, 1.0)) for t in C.MF]
D.line('DIP take all at +2R', d_tp, D=d_tp)
D.line('DIP half at +2R, rest normal exit', d_h2, D=d_h2)
D.line('DIP ATR stop 1', d_atr, D=d_atr)
D.line('DIP ATR stop 1 + take all at +2 ATR-R', d_both, D=d_both)
D.line('MIRROR after +2R stop to +1R', m_lk, M=m_lk)
D.line('DIP take all +2R + MIRROR lock', None, D=d_tp, M=m_lk)
D.line('DIP ATR stop 1 + take +2 ATR-R + MIRROR lock', None, D=d_both, M=m_lk)
