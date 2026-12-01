#!/usr/bin/env python3
"""RELVAL best size and further "greener" changes (governor 2026-12-01: "what is the relval best sizing and are there any other ways I can change the
systems to be greener like from those charts"). Research only. Full live-rules book of v72_confirm.py (dash_backtest universe, one shared account,
costs in), base = v5.2.72 (MIRROR trail + QQQ first-bar filter, DIP 20-day floor, RELVAL 50%, PULLBACK from 10:30). Train 2022/2024/2026, test 2023/2025.
MAR = 5-yr CAGR / max drawdown (higher = smoother growth per unit of pain).
    python3 -I tools/backtest/v73_research.py SCRATCH_OUT UNI_DIR > tools/backtest/results/v73_research_2026-12-01.txt"""
import os, sys, io, contextlib, statistics as st
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
with contextlib.redirect_stdout(io.StringIO()):
    import v72_confirm as C
DB, NS, BA, TB, SB, dm, ds = C.DB, C.NS, C.BA, C.TB, C.SB, C.dm, C.ds
U = DB.U; DAYS, IDX = C.DAYS, C.IDX; TRAIN, TEST = C.TRAIN, C.TEST
RP = ['SOXX', 'IWM', 'XLK', 'DIA', 'XLF', 'XLRE', 'XLE']


def prev(d, n=1): i = IDX[d]; return DAYS[i - n] if i - n >= 0 else None
def qgap(d):
    q = ds.bars['QQQ'].get(d); p = prev(d); pc = C.dclose('QQQ', p) if p else None; return (q[0][0] / pc - 1) * 100 if q and pc else 0.0
def qprior(d):
    p, pp = prev(d), prev(d, 2); a, b = (C.dclose('QQQ', p), C.dclose('QQQ', pp)) if p and pp else (None, None); return (a / b - 1) * 100 if a and b else 0.0
def prange(t):
    p = prev(t['day']); b = ds.bars[t['proxy']].get(p) if p else None; pc = b[-1][3] if b else None
    return (max(x[1] for x in b) - min(x[2] for x in b)) / pc * 100 if b else 9.0


def relval(tm=0.5, sm=1.0, a=48, z=72, xm=1.0, ksd=2.5, end=None):
    end = end or NS.END; out = []
    for p in RP:
        L = U.NEW[p][0] if p in U.NEW else 3
        for d in dm:
            b = ds.bars[p].get(d); q = ds.bars['QQQ'].get(d)
            if not b or not q or len(b) < 78 or len(q) < 78: continue
            i = IDX[d]; hist = [ds.bars[p][x][-1][3] / ds.bars[p][x][0][0] - ds.bars['QQQ'][x][-1][3] / ds.bars['QQQ'][x][0][0]
                                for x in DAYS[max(0, i - 20):i] if x in ds.bars[p] and x in ds.bars['QQQ']]
            if len(hist) < 15: continue
            sd = st.pstdev(hist) or 1e-9
            for j in range(a, z):
                rp = b[j][3] / b[0][0] - q[j][3] / q[0][0]
                if abs(rp) * 100 >= xm and abs(rp) >= ksd * sd:
                    s = -1 if rp > 0 else 1; k = j + 1; e = b[k][0]; gap = abs(rp) * e; stop = e - s * gap * sm; T = e + s * gap * tm; px = None; x = end - 1
                    for jj in range(k, end):
                        o, h, l, c, v = b[jj]; fav, adv = (h, l) if s > 0 else (l, h)
                        if (adv - stop) * s <= 0: px = stop if (o - stop) * s >= 0 else o; x = jj; break
                        if (fav - T) * s >= 0: px = T if (o - T) * s <= 0 else o; x = jj; break
                    if px is None: px = b[end][0]
                    out.append(dict(day=d, k=k, xbar=x, pct=(px - e) * s / e * L * 100 - NS.COST, lr=L * abs(rp) * sm * 100, rv=ds.rvol(p, d, k), sys=0, proxy=p)); break
    return out


def size(T, f=None, risk=None):
    if risk: return [dict(t, leg_risk=t['lr'] * 3 / risk) for t in T]
    return [dict(t, pct=t['pct'] * f, leg_risk=1e-6) for t in T]


R0 = relval()
BASE = dict(F0=size(R0, 0.5), P0=C.PL, M=C.MF, D=C.DF, w=0.5)


def book(F0, P0, M, D, w=0.5, I=None):
    I = DB.I0 if I is None else I
    r = (1 + BA.acct(dm, TB.byday(F0 + P0 + I + M + D), after_stop=False)[0]) * (1 + w * DB.ovn) - 1
    e = np.cumprod(1 + r); dd = float((1 - e / np.maximum.accumulate(e)).max() * 100)
    cagr = (e[-1] ** (252 / len(r)) - 1) * 100; return np.array(SB.yret(r)), dd, (e[-1] - 1) * 100, cagr / dd


def comp(y, i): return (np.prod(1 + y[i] / 100) - 1) * 100
yb, ddb, _, _ = book(**BASE)


def line(tag, **kw):
    a = dict(BASE); a.update(kw); y, dd, tot, mar = book(**a)
    q = comp(y, TRAIN) > comp(yb, TRAIN) and (y[TRAIN] > yb[TRAIN]).sum() >= 2
    v = 'PASS' if q and comp(y, TEST) > comp(yb, TEST) else 'qual' if q else 'test better' if comp(y, TEST) > comp(yb, TEST) else ''
    if dd < ddb - 0.5 and v in ('', 'test better') and comp(y, TEST) > comp(yb, TEST) * 0.97: v = (v + ' smoother').strip()
    print(f"{tag:<46}| {' '.join(f'{x:+6.1f}' for x in y)} | {tot:>+7.0f}% | {comp(y, TRAIN):>+6.0f}% | {comp(y, TEST):>+5.0f}% | {dd:5.1f}% | {mar:4.2f} | {v}")


def pf(T):
    P = np.array([t['pct'] for t in T]); gl = -P[P < 0].sum(); return P[P > 0].sum() / gl if gl else 9.99


H = f"{'':<46}| year returns 22 23 24 25 26             | 5-yr    | train  | test  | max DD | MAR  | verdict vs v5.2.72"
print(__doc__.split('\n')[0]); print(H)
line('v5.2.72 book (base)')
print('\n1. RELVAL SIZE (fraction of cash, or fixed % of the account at risk to the leg stop)')
for f in (0.0, 0.25, 0.33, 0.5, 0.67, 0.75, 1.0): line(f"  RELVAL {f:.0%} of cash", F0=size(R0, f))
for rk in (1.5, 2, 3, 4, 5): line(f"  RELVAL {rk:g}% risk (capped at 100% of cash)", F0=size(R0, risk=rk))
print(f"  RELVAL trades {len(R0)}, PF {pf(R0):.2f}, median leg stop {np.median([t['lr'] for t in R0]):.1f}%")
print('\n2. RELVAL EXIT GEOMETRY (R:R chart: target and stop as multiples of the gap; 50% size)')
for tm, sm in ((0.5, 0.75), (0.75, 1.0), (1.0, 1.0), (0.5, 0.5), (0.33, 1.0), (0.75, 0.75)):
    T = relval(tm, sm); line(f"  target {tm:g} gap, stop {sm:g} gap (PF {pf(T):.2f})", F0=size(T, 0.5))
T = relval(end=72); line(f"  exit 15:30 instead of 15:55 (PF {pf(T):.2f})", F0=size(T, 0.5))
print('\n3. ENTRY FILTERS THAT PASSED green_filters (not yet in the book)')
RF = [t for t in R0 if qgap(t['day']) <= 0.92]; line(f"  RELVAL skip QQQ gap > +0.92% ({len(RF)}/{len(R0)})", F0=size(RF, 0.5))
DR = [t for t in C.DF if prange(t) >= 0.93]; line(f"  DIP + prior-day range >= 0.93% ({len(DR)}/{len(C.DF)})", D=DR)
PQ = [t for t in C.PL if qprior(t['day']) >= -2.0]; line(f"  PULLBACK skip after QQQ day < -2% ({len(PQ)}/{len(C.PL)})", P0=PQ)
line("  all three", F0=size(RF, 0.5), D=DR, P0=PQ)
print('\n4. OVERNIGHT LEG SIZE (R:R 1:0.98, the flattest system)')
for w in (0.0, 0.25, 0.75, 1.0): line(f"  overnight at {w:.0%} of cash", w=w)
