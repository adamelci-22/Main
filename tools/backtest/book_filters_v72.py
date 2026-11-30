#!/usr/bin/env python3
"""Book-level test of the two entry filters from green_filters (governor 2026-11-30 "Do it"): DIP skips a signal when the prior close is more
than 3.42% under its 20-day average; MIRROR skips a signal when QQQ's first 5-minute bar (9:30-9:35) rose more than 0.16%. Research only.
Massive 5-minute tape 2022-2026. Book = the live systems from 2026-12-01 (v5.2.71): PULLBACK (giveback_all's live legs), the 9:35 family
(IBS-LONG and DIP on the 1% stop and 15:55, MIRROR on its 15-minute trail), RELVAL (SOXX IWM XLK XLF, stop = gap, target = half), the overnight
leg at 50%. FADE is cut and not in the book. One shared account (BA.acct), costs included. Train 2022/2024/2026, test 2023/2025.
    python3 -I tools/backtest/book_filters_v72.py > tools/backtest/results/book_filters_v72_2026-11-30.txt"""
import os, sys, io, contextlib, statistics as st
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
with contextlib.redirect_stdout(io.StringIO()):
    import giveback_all as G
    import half_exit_mirror as H
NS, ds = G.NS, G.ds; BA, TB, SB = G.BA, G.TB, G.SB; dm, ovn = G.dm, G.ovn; DAYS, IDX = ds.days, ds.idx
TRAIN, TEST = [0, 2, 4], [1, 3]


def dclose(p, d):
    b = ds.bars.get(p, {}).get(d); return b[-1][3] if b else None


def dip_ok(t):
    i = IDX[t['day']]; pd = DAYS[i - 1]; c = [dclose(t['proxy'], x) for x in DAYS[max(0, i - 21):i - 1]]; c = [x for x in c if x]
    pc = dclose(t['proxy'], pd)
    if not pc or len(c) < 16: return True
    return (pc / st.mean(c) - 1) * 100 >= -3.42


def mir_ok(t):
    q = ds.bars['QQQ'].get(t['day']); return not q or (q[0][3] / q[0][0] - 1) * 100 <= 0.16


def rel_trades():
    out = []
    for p in ('SOXX', 'IWM', 'XLK', 'XLF'):
        for d in dm:
            b = ds.bars[p].get(d); q = ds.bars['QQQ'].get(d)
            if not b or not q or len(b) < 78 or len(q) < 78: continue
            i = IDX[d]; hist = [ds.bars[p][x][-1][3] / ds.bars[p][x][0][0] - ds.bars['QQQ'][x][-1][3] / ds.bars['QQQ'][x][0][0]
                                for x in DAYS[max(0, i - 20):i] if x in ds.bars[p] and x in ds.bars['QQQ']]
            if len(hist) < 15: continue
            sd = st.pstdev(hist) or 1e-9
            for j in range(48, 72):
                rp = b[j][3] / b[0][0] - q[j][3] / q[0][0]
                if abs(rp) * 100 >= 1.0 and abs(rp) >= 2.5 * sd:
                    s = -1 if rp > 0 else 1; k = j + 1; e = b[k][0]; gap = abs(rp) * e; stop = e - s * gap; T = e + s * gap / 2; px = None; x = NS.END - 1
                    for jj in range(k, NS.END):
                        o, h, l, c, v = b[jj]; fav, adv = (h, l) if s > 0 else (l, h)
                        if (adv - stop) * s <= 0: px = stop if (o - stop) * s >= 0 else o; x = jj; break
                        if (fav - T) * s >= 0: px = T if (o - T) * s <= 0 else o; x = jj; break
                    if px is None: px = b[NS.END][0]
                    out.append(dict(day=d, k=k, xbar=x, pct=(px - e) * s / e * 300 - NS.COST, leg_risk=1e-6, rv=1.0, sys=0, proxy=p)); break
    return out


IL = H.fam_live(G.I0, 1, 4); DL = H.fam_live(G.D, 1, 2); ML = H.base; RL = rel_trades()
DF = [t for t, b in zip(DL, G.D) if dip_ok(b)]; MF = [t for t, b in zip(ML, G.M) if mir_ok(b)]


def book(M, D, I=IL, PB=G.PB, REL=RL):
    r = (1 + BA.acct(dm, TB.byday(PB + I + M + D + REL), after_stop=False)[0]) * (1 + 0.5 * ovn) - 1
    e = np.cumprod(1 + r); y = np.array(SB.yret(r))
    ydd = [float((1 - (np.cumprod(1 + r[[d[:4] == yy for d in dm]]) / np.maximum.accumulate(np.cumprod(1 + r[[d[:4] == yy for d in dm]])))).max() * 100) for yy in SB.YEARS]
    return y, float((1 - e / np.maximum.accumulate(e)).max() * 100), ydd, (np.prod(1 + r) - 1) * 100


def comp(y, idx): return (np.prod(1 + y[idx] / 100) - 1) * 100


def pf(P):
    P = np.array([t['pct'] for t in P]); gl = -P[P < 0].sum(); return P[P > 0].sum() / gl if gl else 9.99


rows = [('v5.2.71 book (no filters)', ML, DL), ('+ DIP 20-day filter', ML, DF), ('+ MIRROR first-5-minute filter', MF, DL), ('+ both filters (v5.2.72)', MF, DF)]
print(__doc__.split('\n')[0])
print(f"trades: DIP {len(DL)} -> {len(DF)} kept (PF {pf(DL):.2f} -> {pf(DF):.2f}); MIRROR {len(ML)} -> {len(MF)} kept (PF {pf(ML):.2f} -> {pf(MF):.2f}); RELVAL {len(RL)}; PULLBACK {len(G.PB)}\n")
base = None
print(f"{'book':<34}| year returns 22 23 24 25 26             | 5-yr total | train 22/24/26 | test 23/25 | max DD | worst-year DD | verdict")
for tag, M, D in rows:
    y, dd, ydd, tot = book(M, D)
    if base is None: base = (y, dd)
    v = ''
    if base is not None and tag != rows[0][0]:
        q = comp(y, TRAIN) > comp(base[0], TRAIN) and (y[TRAIN] > base[0][TRAIN]).sum() >= 2
        v = 'PASS' if q and comp(y, TEST) > comp(base[0], TEST) and dd <= base[1] + 0.5 else 'qual' if q else 'fails'
    print(f"{tag:<34}| {' '.join(f'{x:+6.1f}' for x in y)} | {tot:>+9.0f}% | {comp(y, TRAIN):>+13.0f}% | {comp(y, TEST):>+9.0f}% | {dd:5.1f}% | {max(ydd):12.1f}% | {v}")
