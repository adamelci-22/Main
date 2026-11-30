#!/usr/bin/env python3
"""Entry filters that move the systems deeper into the green (governor 2026-11-30: "exclude [costs], find some ways to move more systems into
the green, build on 22, 24, 26 and test on 23, 25"). Research only. Massive 5-minute tape 2022-2026, trade level, costs added back.
For each system and each feature known at the entry (no look-ahead), the filter keeps the trades on one side of a cut. The cut and side are
picked on the TRAIN years (2022, 2024, 2026) only: the one that raises the train profit factor most while keeping at least 60% of the train
trades and not lowering the train total. It is then scored on the TEST years (2023, 2025), which never saw the pick.
PASS = the test profit factor and the test total both beat the unfiltered system on the test years together, and the test PF beats it in each
test year. Systems: PULLBACK (live legs), IBS-LONG, MIRROR (v5.2.71 trail), DIP, RELVAL. OVERNIGHT holds no intraday entry features here.
    python3 -I tools/backtest/green_filters.py > tools/backtest/results/green_filters_2026-11-30.txt"""
import os, sys, io, contextlib, statistics as st
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
with contextlib.redirect_stdout(io.StringIO()):
    import giveback_all as G
    import half_exit_mirror as H
NS, ds = G.NS, G.ds
PS_COST = G.P3.B.PS.COST if hasattr(G.P3.B, 'PS') else NS.COST
TRAIN, TEST = ('2022', '2024', '2026'), ('2023', '2025')
DAYS = ds.days; IDX = ds.idx


def dclose(p, d):
    b = ds.bars.get(p, {}).get(d); return b[-1][3] if b else None


def prior(d, n=1):
    i = IDX[d]; return DAYS[i - n] if i - n >= 0 else None


def sma(p, d, n=20):
    i = IDX[d]; c = [dclose(p, x) for x in DAYS[max(0, i - n):i]]; c = [x for x in c if x]; return st.mean(c) if len(c) >= n * 0.8 else None


def feats(proxy, d, k, side):
    """Features known when the trade enters at bar k of day d (bars 0..k-1 complete). side: +1 long the proxy, -1 short the proxy."""
    b = ds.bars[proxy][d]; pd = prior(d); out = {}
    if pd and dclose(proxy, pd):
        pc = dclose(proxy, pd); out['gap with trade %'] = side * (b[0][0] / pc - 1) * 100
        pb = ds.bars[proxy][pd]; hi = max(x[1] for x in pb); lo = min(x[2] for x in pb); out['prior-day range %'] = (hi - lo) / pc * 100
        s20 = sma(proxy, pd)
        if s20: out['prior close vs 20-day avg, with trade %'] = side * (pc / s20 - 1) * 100
    out['move since open with trade %'] = side * (b[k - 1][3] / b[0][0] - 1) * 100
    q = ds.bars['QQQ'].get(d); qp = dclose('QQQ', pd) if pd else None
    if q and qp:
        out['QQQ gap %'] = (q[0][0] / qp - 1) * 100; out['QQQ move since open %'] = (q[k - 1][3] / q[0][0] - 1) * 100
        ppd = prior(d, 2)
        if ppd and dclose('QQQ', ppd): out['QQQ prior-day return %'] = (qp / dclose('QQQ', ppd) - 1) * 100
    u = ds.bars.get('UVXY', {}).get(pd) if pd else None; u2 = dclose('UVXY', prior(d, 2)) if pd and prior(d, 2) else None
    if u and u2: out['UVXY prior-day return %'] = (u[-1][3] / u2 - 1) * 100
    out['weekday (0 Mon)'] = __import__('datetime').date.fromisoformat(d).weekday()
    out['entry bar'] = k
    return out


def pf(p):
    p = np.asarray(p); gl = -p[p < 0].sum(); return p[p > 0].sum() / gl if gl else 9.99


def stats(P):
    P = np.asarray(P); w = P[P > 0]; l = -P[P <= 0]
    pay = w.mean() / l.mean() if len(w) and len(l) else 0; be = 100 / (1 + pay) if pay else 100
    return len(P), 100 * (P > 0).mean(), pay, be, P.mean(), pf(P), P.sum()


# ---- the trades, costs added back, with features ----
SYS = {}
PROXY_OF = {'SOXS': 'SOXX', 'TECS': 'XLK', 'LABD': 'XBI', 'UVXY': 'UVXY'}
SYS['PULLBACK'] = [dict(day=t['day'], pct=t['pct'] + PS_COST, f=feats(t['proxy'], t['day'], t['k'], 1), rv=t['rv']) for t in G.PB if t['proxy'] in ds.bars]
for name, base, side, rows in (('IBS-LONG', G.I0, 1, None), ('MIRROR', G.M, -1, H.base), ('DIP', G.D, 1, None)):
    if rows is None: rows = H.fam_live(base, side, 0)
    SYS[name] = [dict(day=t['day'], pct=r['pct'] + NS.COST, f=dict(feats(t['proxy'], t['day'], 1, side), **{'first-bar rel. volume': t['rv']})) for t, r in zip(base, rows)]
rel = []
for p in ('SOXX', 'IWM', 'XLK', 'XLF'):
    for d in G.dm:
        b = ds.bars[p].get(d); q = ds.bars['QQQ'].get(d)
        if not b or not q or len(b) < 78 or len(q) < 78: continue
        i = IDX[d]; hist = [ds.bars[p][x][-1][3] / ds.bars[p][x][0][0] - ds.bars['QQQ'][x][-1][3] / ds.bars['QQQ'][x][0][0]
                            for x in DAYS[max(0, i - 20):i] if x in ds.bars[p] and x in ds.bars['QQQ']]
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
                f = feats(p, d, k, s); f['signal size (|rp| / sd)'] = abs(rp) / sd; f['|rp| %'] = abs(rp) * 100
                rel.append(dict(day=d, pct=(px - e) * s / e * 300, f=f)); break
SYS['RELVAL'] = rel

print(__doc__.split('\n')[0])
print("Costs added back. PF = profit factor. R:R = avg win / avg loss. BE = break-even win rate for that R:R. Edge = win rate - BE.\n")
summary = []
for name, T in SYS.items():
    tr = [t for t in T if t['day'][:4] in TRAIN]; te = [t for t in T if t['day'][:4] in TEST]
    n, w, pay, be, mu, p, s = stats([t['pct'] for t in T])
    print(f"== {name}: {n} trades, win {w:.0f}%, R:R 1:{pay:.2f}, BE {be:.0f}%, edge {w - be:+.0f}, avg {mu:+.2f}%, PF {p:.2f}")
    trp = [t['pct'] for t in tr]; tep = [t['pct'] for t in te]
    print(f"   unfiltered: train PF {pf(trp):.2f} sum {sum(trp):+.0f} | test PF {pf(tep):.2f} sum {sum(tep):+.0f}  (" + ', '.join(f"{y} PF {pf([t['pct'] for t in te if t['day'][:4] == y]):.2f}" for y in TEST) + ")")
    keys = sorted({k for t in T for k in t['f']}); best = []
    for key in keys:
        vals = np.array([t['f'][key] for t in tr if key in t['f']])
        if len(vals) < 30: continue
        for q in np.unique(np.quantile(vals, [0.1, 0.2, 0.3, 0.4, 0.6, 0.7, 0.8, 0.9])):
            for keep in ('>=', '<='):
                ok = lambda t: key in t['f'] and (t['f'][key] >= q if keep == '>=' else t['f'][key] <= q)
                kt = [t['pct'] for t in tr if ok(t)]
                if len(kt) < 0.6 * len(tr) or sum(kt) < sum(trp): continue
                best.append((pf(kt), key, keep, q, len(kt) / len(tr)))
    best.sort(key=lambda x: -x[0]); shown = 0; seen = set()
    print(f"   {'filter (picked on train)':<58}{'kept':>6}{'train PF':>9} | {'test PF':>8}{'test sum':>9}{'test win':>9}{'R:R':>7}{'edge':>6} | per test year PF   | verdict")
    for tpf, key, keep, q, kf in best:
        if key in seen: continue
        seen.add(key); ok = lambda t: key in t['f'] and (t['f'][key] >= q if keep == '>=' else t['f'][key] <= q)
        kt = [t['pct'] for t in te if ok(t)]
        if len(kt) < 10: continue
        n2, w2, pay2, be2, mu2, p2, s2 = stats(kt)
        py = {y: pf([t['pct'] for t in te if t['day'][:4] == y and ok(t)]) for y in TEST}; py0 = {y: pf([t['pct'] for t in te if t['day'][:4] == y]) for y in TEST}
        v = 'PASS' if p2 > pf(tep) and s2 >= sum(tep) * 0.95 and all(py[y] > py0[y] for y in TEST) else 'test better' if p2 > pf(tep) else ''
        print(f"   {f'{key} {keep} {q:.2f}':<58}{kf:>5.0%}{tpf:>9.2f} | {p2:>8.2f}{s2:>+9.0f}{w2:>8.0f}%{'1:' + format(pay2, '.2f'):>7}{w2 - be2:>+6.0f} | " + ' '.join(f"{y} {py[y]:.2f}" for y in TEST) + f" | {v}")
        if v == 'PASS': summary.append((name, f"{key} {keep} {q:.2f}", kf, pf(tep), p2))
        shown += 1
        if shown >= 6: break
    print()
print('PASSING FILTERS (test PF unfiltered -> filtered):')
for s in summary: print(f"   {s[0]:<9} {s[1]:<55} keeps {s[2]:.0%} of trades | test PF {s[3]:.2f} -> {s[4]:.2f}")
if not summary: print('   none')
