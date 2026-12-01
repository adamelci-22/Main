#!/usr/bin/env python3
"""Fix RELVAL and IBS-LONG (governor 2026-12-01: "Let's fix relval and ibs long ... the exit system are all good cause you said this before and we had to
fix mirror today"). Research only. Full live-rules book (dash_backtest universe, one shared account, costs in), base = v5.2.75. Train 2022/2024/2026,
test 2023/2025. Exits are re-tested from scratch (stop, target, break-even, trail, time). Entry filters: each feature's cut and side are PICKED ON THE TRAIN
YEARS ONLY (best train PF keeping at least 70% of train trades without lowering the train sum), then scored on the book. PASS = train better overall and
in 2 of 3 train years, and test better overall. Both test years better is marked '2/2'.
    python3 -I tools/backtest/v76_fix.py SCRATCH_OUT UNI_DIR > tools/backtest/results/v76_fix_2026-12-01.txt"""
import os, sys, io, contextlib, statistics as st
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
with contextlib.redirect_stdout(io.StringIO()):
    import v74_pb_up as V
R, C, X = V.R, V.C, V.X; DB, NS, ds, comp = C.DB, C.NS, C.ds, R.comp; N2 = DB.N2
TRAIN, TEST, TRY, TEY = R.TRAIN, R.TEST, V.TRY, V.TEY; END = NS.END
PB75 = [t for t in V.PB if R.qprior(t['day']) <= 1.0]
B75 = dict(X.B73, P0=PB75)
y0, dd0, tot0, mar0 = R.book(**B75)


def pf(P):
    P = np.asarray(P); gl = -P[P < 0].sum(); return P[P > 0].sum() / gl if gl else 9.99


def tl(T):
    a = [t['pct'] for t in T if t['day'][:4] in TRY]; b = [t['pct'] for t in T if t['day'][:4] in TEY]
    return f"trades {len(T)}, win {100 * np.mean([t['pct'] > 0 for t in T]):.0f}%, train PF {pf(a):.2f}, test PF {pf(b):.2f}"


def line(tag, **kw):
    a = dict(B75); a.update(kw); y, dd, tot, mar = R.book(**a)
    q = comp(y, TRAIN) > comp(y0, TRAIN) and (y[TRAIN] > y0[TRAIN]).sum() >= 2
    v = 'PASS' if q and comp(y, TEST) > comp(y0, TEST) else 'qual' if q else 'test better' if comp(y, TEST) > comp(y0, TEST) else ''
    if v == 'PASS' and (y[TEST] > y0[TEST]).all(): v += ' 2/2'
    print(f"  {tag:<58}| {' '.join(f'{x:+6.1f}' for x in y)} | {tot:>+7.0f}% | {comp(y, TRAIN):>+6.0f}% | {comp(y, TEST):>+5.0f}% | {dd:5.1f}% | {mar:5.2f} | {v}")


HEAD = f"  {'':<58}| year returns 22 23 24 25 26             | 5-yr    | train  | test  | max DD | MAR   | verdict vs v5.2.75"


def pick(T, feats):
    """For each feature: the train-picked cut, the kept trades."""
    tr = [t for t in T if t['day'][:4] in TRY]; base = sum(t['pct'] for t in tr); out = []
    for nm, fn in feats.items():
        vals = {id(t): fn(t) for t in T}; tv = np.array([vals[id(t)] for t in tr if vals[id(t)] is not None])
        if len(tv) < 30: continue
        best = None
        for q in np.unique(np.quantile(tv, [0.1, 0.2, 0.3])) .tolist() + np.unique(np.quantile(tv, [0.7, 0.8, 0.9])).tolist():
            for side in ('>=', '<='):
                ok = lambda t, q=q, side=side: vals[id(t)] is None or (vals[id(t)] >= q if side == '>=' else vals[id(t)] <= q)
                kt = [t['pct'] for t in tr if ok(t)]
                if len(kt) < 0.7 * len(tr) or sum(kt) < base: continue
                if best is None or pf(kt) > best[0]: best = (pf(kt), q, side, ok)
        if best and best[0] > pf([t['pct'] for t in tr]) + 0.05: out.append((nm, best[1], best[2], [t for t in T if best[3](t)]))
    return out


def prevc(p, d, n=1):
    x = R.prev(d, n); return C.dclose(p, x) if x else None


def uvxy(d):
    a, b = prevc('UVXY', d), prevc('UVXY', d, 2); return (a / b - 1) * 100 if a and b else None


# ---------------- IBS-LONG ----------------
def ibs_sim(t, stop=1.0, tgt=None, be=None, trail=None, tex=None):
    b = ds.bars[t['proxy']][t['day']]; e = b[1][0]; r = e * 0.01; sp = e - stop * r; end = tex or END; leave = False; best = 0.0; g = None; xj = end - 1
    for j in range(1, end):
        o, h, l, c, v = b[j]
        if leave: g = o - e; xj = j; break
        if l <= sp: g = (sp if o >= sp else o) - e; xj = j; break
        if tgt and h >= e + tgt * r: T = e + tgt * r; g = (T if o <= T else o) - e; xj = j; break
        if be and (h - e) / r >= be: sp = max(sp, e)
        if trail and j % trail[0] == 0:
            cr = (c - e) / r; best = max(best, cr)
            if best >= trail[1] and cr <= best - trail[2]: leave = True
    if g is None: g = b[end][0] - e
    return dict(t, xbar=xj, pct=3 * g / e * 100 - NS.COST)


I0 = DB.I0; IS = [ibs_sim(t) for t in I0]
print(__doc__.split('\n')[0])
print(f"\nBase v5.2.75 book: 5-yr {tot0:+.0f}%, max DD {dd0:.1f}%, MAR {mar0:.2f}")
print(f"\n==== IBS-LONG ({len(I0)} trades; simulator check: book mean {np.mean([t['pct'] for t in I0]):+.3f}% vs re-sim {np.mean([t['pct'] for t in IS]):+.3f}%) ====")
mfe = []
for t in I0:
    b = ds.bars[t['proxy']][t['day']]; e = b[1][0]; hi = 0.0
    for j in range(1, END):
        if b[j][2] <= e * 0.99: break
        hi = max(hi, (b[j][1] / e - 1) * 100)
    mfe.append((hi, t['pct']))
L = [m for m, p in mfe if p <= 0]; W = [m for m, p in mfe if p > 0]
print(f"  diagnostics: losers {len(L)}, of which reached +0.5R first {100 * np.mean([m >= 0.5 for m in L]):.0f}%, +1R first {100 * np.mean([m >= 1 for m in L]):.0f}% | winners' best +{np.mean(W):.2f}R vs kept {np.mean([p for m, p in mfe if p > 0]) / 3:+.2f}R")
print('  by proxy: ' + ' | '.join(f"{p} n{len([t for t in I0 if t['proxy'] == p])} PF {pf([t['pct'] for t in I0 if t['proxy'] == p and t['day'][:4] in TRY]):.2f}/{pf([t['pct'] for t in I0 if t['proxy'] == p and t['day'][:4] in TEY]):.2f}" for p in sorted({t['proxy'] for t in I0})))
print('\n  A. EXITS (all IBS-LONG trades re-simulated; R = 1% of the proxy)'); print(HEAD)
line('v5.2.75 (1R stop, out 15:55)')
for tag, kw in (('stop 0.75R', dict(stop=0.75)), ('stop 1.5R', dict(stop=1.5)), ('target 1R', dict(tgt=1.0)), ('target 1.5R', dict(tgt=1.5)), ('target 2R', dict(tgt=2.0)),
                ('break-even after +1R', dict(be=1.0)), ('break-even after +1.5R', dict(be=1.5)), ('trail 15-min 0.75R armed 0.5R (MIRROR rule)', dict(trail=(3, 0.5, 0.75))),
                ('trail 15-min 1R armed 1R', dict(trail=(3, 1.0, 1.0))), ('trail 30-min 1R armed 1R', dict(trail=(6, 1.0, 1.0))), ('out 12:00', dict(tex=30)), ('out 13:30', dict(tex=48)), ('out 15:00', dict(tex=66))):
    T = [ibs_sim(t, **kw) for t in I0]; line(f"{tag} ({tl(T)})", I=T)
FI = {'QQQ vs its 20-day %': lambda t: V.qtrend(t['day']), 'QQQ prior day %': lambda t: R.qprior(t['day']), 'QQQ gap %': lambda t: R.qgap(t['day']),
      'UVXY prior day %': lambda t: uvxy(t['day']), 'proxy prior-day range %': lambda t: R.prange(t), 'IBS value': lambda t: N2.ibsv(t['proxy'], t['day']),
      'proxy first bar %': lambda t: (ds.bars[t['proxy']][t['day']][0][3] / ds.bars[t['proxy']][t['day']][0][0] - 1) * 100,
      'proxy gap %': lambda t: (ds.bars[t['proxy']][t['day']][0][0] / prevc(t['proxy'], t['day']) - 1) * 100 if prevc(t['proxy'], t['day']) else None,
      'first-bar rel. volume': lambda t: t['rv'], 'weekday': lambda t: __import__('datetime').date.fromisoformat(t['day']).weekday()}
print('\n  B. ENTRY FILTERS (cut picked on train only)'); print(HEAD)
for nm, q, side, T in pick(I0, FI): line(f"keep {nm} {side} {q:.2f} ({tl(T)})", I=T)
worst = min(sorted({t['proxy'] for t in I0}), key=lambda p: pf([t['pct'] for t in I0 if t['proxy'] == p and t['day'][:4] in TRY]))
T = [t for t in I0 if t['proxy'] != worst]; line(f"drop the worst train proxy {worst} ({tl(T)})", I=T)


# ---------------- RELVAL ----------------
def rel(tm=0.5, sm=1.0, be=None, trail=None, confirm=0, end=None):
    end = end or END; out = []
    for p in R.RP:
        Lv = R.U.NEW[p][0] if p in R.U.NEW else 3
        for d in R.dm:
            b = ds.bars[p].get(d); q = ds.bars['QQQ'].get(d)
            if not b or not q or len(b) < 78 or len(q) < 78: continue
            i = R.IDX[d]; hist = [ds.bars[p][x][-1][3] / ds.bars[p][x][0][0] - ds.bars['QQQ'][x][-1][3] / ds.bars['QQQ'][x][0][0]
                                  for x in R.DAYS[max(0, i - 20):i] if x in ds.bars[p] and x in ds.bars['QQQ']]
            if len(hist) < 15: continue
            sd = st.pstdev(hist) or 1e-9
            for j in range(48, 72):
                rp = b[j][3] / b[0][0] - q[j][3] / q[0][0]
                if abs(rp) * 100 >= 1.0 and abs(rp) >= 2.5 * sd:
                    s = -1 if rp > 0 else 1; j0 = j
                    if confirm:
                        jj = j
                        while jj < min(j + confirm, 72):
                            jj += 1; r2 = b[jj][3] / b[0][0] - q[jj][3] / q[0][0]
                            if abs(r2) < abs(rp) - 0.1 * abs(rp): break
                        else: break
                        j = jj
                    k = j + 1; e = b[k][0]; gap = abs(rp) * e; stop = e - s * gap * sm; T = e + s * gap * tm; px = None; x = end - 1; best = 0.0; leave = False
                    for jj in range(k, end):
                        o, h, l, c, v = b[jj]; fav, adv = (h, l) if s > 0 else (l, h)
                        if leave: px = o; x = jj; break
                        if (adv - stop) * s <= 0: px = stop if (o - stop) * s >= 0 else o; x = jj; break
                        if (fav - T) * s >= 0: px = T if (o - T) * s <= 0 else o; x = jj; break
                        if be and (fav - e) * s / gap >= be: stop = e if (e - stop) * s > 0 else stop
                        if trail and jj % 3 == 0:
                            cr = (c - e) * s / gap; best = max(best, cr)
                            if best >= trail[0] and cr <= best - trail[1]: leave = True
                    if px is None: px = b[end][0]
                    out.append(dict(day=d, k=k, xbar=x, pct=(px - e) * s / e * Lv * 100 - NS.COST, lr=Lv * abs(rp) * sm * 100, rv=ds.rvol(p, d, k), sys=0, proxy=p,
                                    side=s, z=abs(rp) / sd, j=j0, qmove=(q[j0][3] / q[0][0] - 1) * 100, rpp=abs(rp) * 100)); break
    return out


def F(T): return R.size(T, 1.0)


R0 = rel()
print(f"\n==== RELVAL ({len(R0)} trades, {tl(R0)}) ====")
print('  by proxy: ' + ' | '.join(f"{p} n{len([t for t in R0 if t['proxy'] == p])} PF {pf([t['pct'] for t in R0 if t['proxy'] == p and t['day'][:4] in TRY]):.2f}/{pf([t['pct'] for t in R0 if t['proxy'] == p and t['day'][:4] in TEY]):.2f}" for p in R.RP))
for s, nm in ((1, 'long leg (sector lagging QQQ)'), (-1, 'inverse leg (sector leading QQQ)')): print(f"  {nm}: {tl([t for t in R0 if t['side'] == s])}")
print('\n  A. EXITS (gap = the signal gap; stop 1 gap, target 0.5 gap today)'); print(HEAD)
line('v5.2.75 (stop 1 gap, target 0.5 gap, out 15:55)', F0=F(R0))
for tag, kw in (('break-even after +0.25 gap', dict(be=0.25)), ('target 0.5 gap + trail 15-min 0.25 gap armed 0.25', dict(trail=(0.25, 0.25))),
                ('no target, trail 15-min 0.25 gap armed 0.25', dict(tm=9, trail=(0.25, 0.25))), ('no target, trail 15-min 0.5 gap armed 0.5', dict(tm=9, trail=(0.5, 0.5))),
                ('stop 0.75 gap, target 0.75 gap', dict(sm=0.75, tm=0.75)), ('stop 1.25 gap', dict(sm=1.25))):
    T = rel(**kw); line(f"{tag} ({tl(T)})", F0=F(T))
print('\n  B. CONFIRMATION ENTRY (wait until the gap shrinks 10% from the signal bar, within N bars; no confirmation = no trade)'); print(HEAD)
for n in (2, 4, 6): T = rel(confirm=n); line(f"confirm within {n} bars ({tl(T)})", F0=F(T))
FR = {'QQQ vs its 20-day %': lambda t: V.qtrend(t['day']), 'QQQ prior day %': lambda t: R.qprior(t['day']), 'UVXY prior day %': lambda t: uvxy(t['day']),
      'QQQ move today at signal %': lambda t: t['qmove'], 'signal size (sd)': lambda t: t['z'], 'gap %': lambda t: t['rpp'], 'signal bar': lambda t: t['j'],
      'side (+1 long leg)': lambda t: t['side'], 'proxy prior-day range %': lambda t: R.prange(t), 'rel. volume': lambda t: t['rv']}
print('\n  C. ENTRY FILTERS (cut picked on train only)'); print(HEAD)
for nm, q, side, T in pick(R0, FR): line(f"keep {nm} {side} {q:.2f} ({tl(T)})", F0=F(T))
worst = min(R.RP, key=lambda p: pf([t['pct'] for t in R0 if t['proxy'] == p and t['day'][:4] in TRY]))
T = [t for t in R0 if t['proxy'] != worst]; line(f"drop the worst train proxy {worst} ({tl(T)})", F0=F(T))
