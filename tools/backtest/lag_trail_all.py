#!/usr/bin/env python3
"""Best lagged trailing stop per system (governor 2026-11-30: "what is the best time frame and best R for the trailing and can this be applied to
the rest of the open systems"). Research only. Massive 5-minute tape 2022-2026.
TRAIL g m d: judged on g-bar closes (g x 5 minutes). Once the best g-bar close is m R up, sell at the next bar's open when a g-bar close is d R
under that best close. The system's own stop and clock exit stay.
Part 1, the 9:35 family (IBS-LONG, MIRROR, DIP), one system at a time inside the book of giveback_all.py (the other two keep the live exit);
R = 1% of the proxy. Train 2022/2024/2026, test 2023/2025, PASS / qual as in the other studies.
Part 2, RELVAL (live rule: stop = the signal gap, target = half the gap, out 15:55; R = the gap), trade level on SOXX IWM XLK DIA XLF:
the trail with the target kept, and the trail replacing the target.
PULLBACK already trails its runner (20-EMA close, 3R giveback) and OVERNIGHT holds no intraday bars, so they are not in this grid.
    python3 -I tools/backtest/lag_trail_all.py > tools/backtest/results/lag_trail_all_2026-11-30.txt"""
import os, sys, io, contextlib, statistics as st
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
with contextlib.redirect_stdout(io.StringIO()):
    import giveback_all as G
NS, ds, verdict = G.NS, G.ds, G.verdict
I0, M, D = G.I0, G.M, G.D
BA, TB, SB = G.BA, G.TB, G.SB; dm, ovn = G.dm, G.ovn
YEARS = ('2022', '2023', '2024', '2025', '2026')


def fam(base, side, sid, rule=None):
    out = []
    for t in base:
        b = ds.bars[t['proxy']][t['day']]; e = b[1][0]; sp = e * (1 - side * 0.01); r = e * 0.01; g = None; xj = NS.END - 1; leave = False; best = 0.0
        for j in range(1, NS.END):
            o, h, l, c, v = b[j]; adv = l if side > 0 else h
            if leave: g = (o - e) * side; xj = j; break
            if (adv - sp) * side <= 0: g = ((sp if (o - sp) * side >= 0 else o) - e) * side; xj = j; break
            if rule and j % rule[0] == 0:
                cr = (c - e) * side / r; best = max(best, cr)
                if best >= rule[1] and cr <= best - rule[2]: leave = True
        if g is None: g = (b[NS.END][0] - e) * side
        out.append(dict(day=t['day'], k=1, xbar=xj, pct=3 * g / e * 100 - NS.COST, leg_risk=3.0, rv=t['rv'], sys=sid, proxy=t['proxy']))
    return out


def book(I, Mi, Di):
    r = (1 + BA.acct(dm, TB.byday(G.F0 + G.PB + I + Mi + Di), after_stop=False)[0]) * (1 + 0.5 * ovn) - 1
    e = np.cumprod(1 + r); return np.array(SB.yret(r)), float((1 - e / np.maximum.accumulate(e)).max() * 100)


def stt(T):
    p = np.array([t['pct'] for t in T]); return 100 * (p > 0).mean(), p.mean()


GRID = [(g, m, d) for g in (1, 2, 3, 4, 6) for m in (0.5, 0.75, 1.0, 1.5) for d in (0.5, 0.75, 1.0, 1.5)]
L = {'IBS-LONG': (I0, 1, 4), 'MIRROR': (M, -1, 5), 'DIP': (D, 1, 2)}
live = {k: fam(*v) for k, v in L.items()}
y0, dd0 = book(live['IBS-LONG'], live['MIRROR'], live['DIP'])
print(__doc__.split('\n')[0])
print(f"LIVE BOOK: {' '.join(f'{a:+6.1f}' for a in y0)} | avg 22-25 {y0[:4].mean():+.1f} | max DD {dd0:.1f}%\n")
print('PART 1: the 9:35 family, one system at a time (top 8 by 2022-25 average, then every PASS)')
for name, args in L.items():
    w0, a0 = stt(live[name]); rows = []
    for rule in GRID:
        T = fam(*args, rule); kw = dict(live); kw[name] = T
        y, dd = book(kw['IBS-LONG'], kw['MIRROR'], kw['DIP']); w, a = stt(T)
        rows.append((y[:4].mean() - y0[:4].mean(), rule, w, a, y, dd, verdict(y)))
    rows.sort(key=lambda x: -x[0])
    print(f"\n== {name}: live win {w0:.0f}% avg {a0:+.2f}% | {len(live[name])} trades")
    print(f"   {'rule':<36}{'win':>5}{'avg':>8} | book 22 23 24 25 26                  | vs live | max DD | verdict")
    shown = set()
    for i, (dv, rule, w, a, y, dd, v) in enumerate(rows):
        if i < 8 or v == 'PASS':
            g, m, d = rule
            print(f"   {f'{g * 5}-min closes, trail {d:g}R once {m:g}R up':<36}{w:>4.0f}%{a:>+7.2f}% | {' '.join(f'{x:+6.1f}' for x in y)} | {dv:+6.1f} | {dd:5.1f}% | {v}")
    tf = {}
    for dv, rule, *_ in rows: tf.setdefault(rule[0], []).append(dv)
    print('   by time frame, average of all its rules: ' + ', '.join(f"{g * 5} min {np.mean(v):+.1f}" for g, v in sorted(tf.items())))

# PART 2: RELVAL at trade level
print('\n\nPART 2: RELVAL (trade level; R = the signal gap; live = stop 1R, target 0.5R, out 15:55)')
ctx = G.P3.ctx if hasattr(G.P3, 'ctx') else None
END = NS.END
def rel_trades():
    out = []
    for p in ('SOXX', 'IWM', 'XLK', 'DIA', 'XLF'):
        if p not in ds.bars: continue
        for d in dm:
            b = ds.bars[p].get(d); q = ds.bars['QQQ'].get(d)
            if not b or not q or len(b) < 78 or len(q) < 78: continue
            i = ds.idx[d]; hist = []
            for x in ds.days[max(0, i - 20):i]:
                if x in ds.bars[p] and x in ds.bars['QQQ']:
                    hist.append(ds.bars[p][x][-1][3] / ds.bars[p][x][0][0] - ds.bars['QQQ'][x][-1][3] / ds.bars['QQQ'][x][0][0])
            if len(hist) < 15: continue
            sd = st.pstdev(hist) or 1e-9
            for j in range(48, 72):
                rp = b[j][3] / b[0][0] - q[j][3] / q[0][0]
                if abs(rp) * 100 >= 1.0 and abs(rp) >= 2.5 * sd:
                    s = -1 if rp > 0 else 1; k = j + 1; out.append((d, p, b, k, s, b[k][0], abs(rp) * b[k][0])); break
    return out
RT = rel_trades()
def rel_run(tr, rule=None, target=True):
    d, p, b, k, s, e, gap = tr; stop = e - s * gap; T = e + s * gap / 2 if target else None; best = 0.0; leave = False
    for j in range(k, END):
        o, h, l, c, v = b[j]; fav, adv = (h, l) if s > 0 else (l, h)
        if leave: return (o - e) * s / e * 300 - NS.COST
        if (adv - stop) * s <= 0: return ((stop if (o - stop) * s >= 0 else o) - e) * s / e * 300 - NS.COST
        if T is not None and (fav - T) * s >= 0: return ((T if (o - T) * s <= 0 else o) - e) * s / e * 300 - NS.COST
        if rule and (j - k + 1) % rule[0] == 0:
            cr = (c - e) * s / gap; best = max(best, cr)
            if best >= rule[1] and cr <= best - rule[2]: leave = True
    return (b[END][0] - e) * s / e * 300 - NS.COST
def rel_stats(P, days):
    P = np.array(P); gl = -P[P < 0].sum(); pf = P[P > 0].sum() / gl if gl else 9.99
    yr = {y: P[[dd[:4] == y for dd in days]].sum() for y in YEARS}
    return f"n {len(P)} win {100 * (P > 0).mean():.0f}% avg {P.mean():+.2f}% PF {pf:.2f} | sum by year " + ' '.join(f"{yr[y]:+6.1f}" for y in YEARS)
days = [t[0] for t in RT]
base = [rel_run(t) for t in RT]
print(f"   LIVE (target 0.5R):                          {rel_stats(base, days)}")
print(f"   no target, stop and 15:55 only:              {rel_stats([rel_run(t, None, False) for t in RT], days)}")
rows = []
for rule in [(g, m, d) for g in (1, 2, 3) for m in (0.25, 0.5, 0.75) for d in (0.25, 0.5, 0.75)]:
    for tgt in (True, False):
        P = [rel_run(t, rule, tgt) for t in RT]; rows.append((np.mean(P), rule, tgt, P))
rows.sort(key=lambda x: -x[0])
for mu, rule, tgt, P in rows[:10]:
    g, m, d = rule
    print(f"   {f'{g * 5}-min, trail {d:g}R once {m:g}R, ' + ('target kept' if tgt else 'no target'):<44} {rel_stats(P, days)}")
