#!/usr/bin/env python3
"""Exit deep dive, every system (governor 2026-12-01: "we need to at least quantify a take profit full or partial or a stop loss moved to green, make these
either variable based on repeated variables in the trade or at fixed levels. I want consistency more than insane results ... deep dive everything every
system"). Research only. Full live-rules book (dash_backtest universe, one shared account, costs in), base = v5.2.76. Each row changes ONE system's exit.
Steadiness metrics, per period (train 2022/2024/2026, test 2023/2025): ulcer index (root-mean-square drawdown, lower = steadier), share of positive months,
worst month. STEADIER = ulcer lower AND positive months not fewer in BOTH train and test, with return in each at least 85% of base. PASS = return better in
train (overall and 2 of 3 years) and test. Fixed levels are in R (1% of the proxy for the 9:35 family; the signal gap for RELVAL; the setup risk for
PULLBACK). Variable levels ('ATR') use R = half the proxy's 20-day average daily range, so the levels widen in wild markets and tighten in calm ones.
Within a bar the stop is checked before any target (conservative).
    python3 -I tools/backtest/v77_deep.py SCRATCH_OUT UNI_DIR > tools/backtest/results/v77_deep_2026-12-01.txt"""
import os, sys, io, contextlib, statistics as st
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
with contextlib.redirect_stdout(io.StringIO()):
    import v76_fix as F
R, C, V, X = F.R, F.C, F.V, F.X; DB, NS, ds, BA, TB = C.DB, C.NS, C.ds, C.BA, C.TB; dm = R.dm; END = NS.END
TRY, TEY = F.TRY, F.TEY; MON = np.array([d[:7] for d in dm]); YR = np.array([d[:4] for d in dm])
B = DB.OS.B if hasattr(DB, 'OS') else None


def pf(P):
    P = np.asarray(P); gl = -P[P < 0].sum(); return P[P > 0].sum() / gl if gl else 9.99


def adr(p, d):
    i = R.IDX[d]; xs = [x for x in R.DAYS[max(0, i - 20):i] if x in ds.bars[p]]
    v = [(max(z[1] for z in ds.bars[p][x]) - min(z[2] for z in ds.bars[p][x])) / ds.bars[p][x][-1][3] for x in xs]
    return st.mean(v) if len(v) >= 10 else 0.02


# ---------- 9:35 family ----------
def fam(t, side, stop=1.0, tp=None, half=None, rest='hold', lock=None, trail=None, atr=False):
    b = ds.bars[t['proxy']][t['day']]; e = b[1][0]; R_ = e * (adr(t['proxy'], t['day']) / 2 if atr else 0.01)
    sp = e - side * stop * R_; rem = 1.0; g = 0.0; best = 0.0; bestf = 0.0; leave = False; hd = False; xj = END - 1
    for j in range(1, END):
        o, h, l, c, v = b[j]; fav, adv = (h, l) if side > 0 else (l, h)
        if leave: g += rem * (o - e) * side; rem = 0; xj = j; break
        if (adv - sp) * side <= 0: g += rem * ((sp if (o - sp) * side >= 0 else o) - e) * side; rem = 0; xj = j; break
        if half and not hd and (fav - e) * side >= half * R_:
            T = e + side * half * R_; px = T if (o - T) * side <= 0 else o; g += 0.5 * (px - e) * side; rem = 0.5; hd = True
            if rest == 'be' and (e - sp) * side > 0: sp = e
        if tp and (fav - e) * side >= tp * R_:
            T = e + side * tp * R_; px = T if (o - T) * side <= 0 else o; g += rem * (px - e) * side; rem = 0; xj = j; break
        bestf = max(bestf, (fav - e) * side / R_)
        if lock and bestf >= lock[0]:
            nl = e + side * lock[1] * R_
            if (nl - sp) * side > 0: sp = nl
        if trail and j % trail[0] == 0:
            cr = (c - e) * side / R_; best = max(best, cr)
            if best >= trail[1] and cr <= best - trail[2]: leave = True
    if rem > 0: g += rem * (b[END][0] - e) * side
    return dict(t, k=1, xbar=xj, pct=3 * g / e * 100 - NS.COST, leg_risk=3.0)


# ---------- RELVAL ----------
def rel(tm=0.5, sm=1.0, half=None, rest='hold', lock=None):
    out = []
    for p in R.RP:
        Lv = R.U.NEW[p][0] if p in R.U.NEW else 3
        for d in dm:
            b = ds.bars[p].get(d); q = ds.bars['QQQ'].get(d)
            if not b or not q or len(b) < 78 or len(q) < 78: continue
            i = R.IDX[d]; hist = [ds.bars[p][x][-1][3] / ds.bars[p][x][0][0] - ds.bars['QQQ'][x][-1][3] / ds.bars['QQQ'][x][0][0]
                                  for x in R.DAYS[max(0, i - 20):i] if x in ds.bars[p] and x in ds.bars['QQQ']]
            if len(hist) < 15: continue
            sd = st.pstdev(hist) or 1e-9
            for j in range(48, 72):
                rp = b[j][3] / b[0][0] - q[j][3] / q[0][0]
                if abs(rp) * 100 >= 1.0 and abs(rp) >= 2.5 * sd:
                    s = -1 if rp > 0 else 1; k = j + 1; e = b[k][0]; gap = abs(rp) * e; sp = e - s * gap * sm; rem = 1.0; g = 0.0; hd = False; bestf = 0.0; x = END - 1
                    for jj in range(k, END):
                        o, h, l, c, v = b[jj]; fav, adv = (h, l) if s > 0 else (l, h)
                        if (adv - sp) * s <= 0: g += rem * ((sp if (o - sp) * s >= 0 else o) - e) * s; rem = 0; x = jj; break
                        if half and not hd and (fav - e) * s >= half * gap:
                            T = e + s * half * gap; px = T if (o - T) * s <= 0 else o; g += 0.5 * (px - e) * s; rem = 0.5; hd = True
                            if rest == 'be' and (e - sp) * s > 0: sp = e
                        if tm and (fav - e) * s >= tm * gap:
                            T = e + s * tm * gap; px = T if (o - T) * s <= 0 else o; g += rem * (px - e) * s; rem = 0; x = jj; break
                        bestf = max(bestf, (fav - e) * s / gap)
                        if lock and bestf >= lock[0]:
                            nl = e + s * lock[1] * gap
                            if (nl - sp) * s > 0: sp = nl
                    if rem > 0: g += rem * (b[END][0] - e) * s
                    out.append(dict(day=d, k=k, xbar=x, pct=g / e * Lv * 100 - NS.COST, leg_risk=1e-6, rv=ds.rvol(p, d, k), sys=0, proxy=p, side=s)); break
    return out


def relF(T): return [dict(t, pct=t['pct'] * (1.0 if t['side'] > 0 else 0.5)) for t in T]


# ---------- PULLBACK ----------
PSM = None
try:
    PSM = DB.B.PS
except Exception:
    import pb_exit_screen as PSM
RUN = dict(DB.B.BC.RUN) if hasattr(DB, 'B') else dict(frac=1 / 3, run=('ema', 20))
PE = []
for lg in ['SOXS', 'LABD', 'TECS', 'UVXY', 'TECL']:
    for t in TB.pb_entries(DB.dsu, dm, [lg], dict(DB.B.EP.LIVE)):
        if t['k'] >= 12 and -2.0 <= R.qprior(t['day']) <= 1.0: PE.append(t)


def pbx(cfg, smult=1.0):
    out = []
    for t in PE:
        u = t if smult == 1.0 else dict(t, stop=t['entry'] - smult * (t['entry'] - t['stop']))
        m = PSM.manage(u, cfg); out.append(dict(day=t['day'], k=m['k'], xbar=m['xbar'], pct=m['pct'], leg_risk=m['leg_risk'], rv=t['rv'], sys=1))
    return out


# ---------- OVERNIGHT ----------
def ovn_at(ex):
    out = np.zeros(len(dm)); n = 0
    for i, d in enumerate(dm[:-1]):
        best = None
        for p in ('QQQ', 'SOXX', 'IWM', 'XLK', 'FXI'):
            b = ds.bars[p].get(d); nb = ds.bars[p].get(dm[i + 1]); h = DB.N2.hist(p, d, 49)
            if not b or not nb or len(b) < 78 or len(nb) < 78 or h is None: continue
            c = b[77][0]; H = max(x[1] for x in b[:77]); L = min(x[2] for x in b[:77])
            if H <= L or not (c > st.mean(h[2][-19:] + [c]) and (c - L) / (H - L) < 0.10): continue
            rv = ds.rvol(p, d, 77); px = nb[ex][0] if isinstance(ex, int) else ex(nb, c)
            if best is None or rv > best[0]: best = (rv, 3 * (px / c - 1) * 100 - NS.COST)
        if best: out[i + 1] = best[1] / 100; n += 1
    return out, n


# ---------- the book ----------
LG = [t for t in F.R0 if t['side'] > 0]; IV = [t for t in F.R0 if t['side'] < 0]
BASE = dict(F0=F.F(LG) + R.size(IV, 0.5), P0=F.PB75, I=[F.ibs_sim(t, stop=1.75) for t in F.I0], M=C.MF, D=X.DR, ovn=DB.ovn)


def daily(F0, P0, I, M, D, ovn):
    return (1 + BA.acct(dm, TB.byday(F0 + P0 + I + M + D), after_stop=False)[0]) * (1 + 0.5 * ovn) - 1


def stats(r, mask):
    rr = r[mask]; e = np.cumprod(1 + rr); dd = 1 - e / np.maximum.accumulate(e); ulcer = float(np.sqrt((dd ** 2).mean()) * 100)
    ms = {}
    for m_, x in zip(MON[mask], rr): ms[m_] = ms.get(m_, 1.0) * (1 + x)
    mv = np.array(list(ms.values())) - 1
    return (e[-1] - 1) * 100, ulcer, 100 * (mv > 0).mean(), mv.min() * 100, float(dd.max() * 100)


TRM = np.isin(YR, TRY); TEM = np.isin(YR, TEY)
r0 = daily(**BASE); s0 = (stats(r0, TRM), stats(r0, TEM), stats(r0, np.ones(len(dm), bool)))
yb = np.array(R.SB.yret(r0))


def line(tag, T=None, **kw):
    a = dict(BASE); a.update(kw); r = daily(**a); tr, te, al = stats(r, TRM), stats(r, TEM), stats(r, np.ones(len(dm), bool)); y = np.array(R.SB.yret(r))
    steadier = all(x[1] < b_[1] and x[2] >= b_[2] and x[0] >= 0.85 * b_[0] for x, b_ in ((tr, s0[0]), (te, s0[1])))
    q = tr[0] > s0[0][0] and (y[[0, 2, 4]] > yb[[0, 2, 4]]).sum() >= 2
    v = ('STEADIER ' if steadier else '') + ('PASS' if q and te[0] > s0[1][0] else 'qual' if q else '')
    tt = '' if T is None else f"win {100 * np.mean([t['pct'] > 0 for t in T]):3.0f}% PF {pf([t['pct'] for t in T if t['day'][:4] in TRY]):4.2f}/{pf([t['pct'] for t in T if t['day'][:4] in TEY]):4.2f}"
    print(f"  {tag:<44}{tt:<24}| {tr[0]:>+7.0f}% {te[0]:>+6.0f}% | {tr[1]:4.1f} {te[1]:4.1f} | {tr[2]:3.0f}% {te[2]:3.0f}% | {al[3]:+6.1f}% | {al[4]:4.1f}% | {v}")


HEAD = f"  {'exit':<44}{'trades: win, PF train/test':<24}| {'train':>8} {'test':>7} | ulcer tr/te | +months tr/te | worst mo | maxDD | verdict vs v5.2.76"
print(__doc__.split('\n')[0]); print(HEAD); line('v5.2.76 book (base)')


def family(name, base_list, side, s0_, trail0=None, base_key='I'):
    print(f"\n==== {name} ({len(base_list)} trades) ====")
    chk = [fam(t, side, s0_, trail=trail0) for t in base_list]
    print(f"  simulator check: live list mean {np.mean([t['pct'] for t in BASE[base_key]]):+.3f}%, re-sim mean {np.mean([t['pct'] for t in chk]):+.3f}%"); print(HEAD)
    line(f"live re-sim (stop {s0_:g}R" + (", trail" if trail0 else "") + ")", chk, **{base_key: chk})
    V_ = [('STOP WIDTH', None)] + [(f"stop {s:g}R", dict(stop=s)) for s in (0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5) if s != s0_]
    V_ += [('FULL TAKE-PROFIT', None)] + [(f"take all at +{x:g}R", dict(tp=x)) for x in (1.0, 1.5, 2.0, 3.0)]
    V_ += [('PARTIAL: half at +xR, rest to the normal exit / stop to entry', None)] + [(f"half at +{x:g}R, rest {r_}", dict(half=x, rest=r_)) for x in (0.75, 1.0, 1.5, 2.0) for r_ in ('hold', 'be')]
    V_ += [('STOP MOVED TO GREEN (after +a R best, stop to entry + b R)', None)] + [(f"after +{a:g}R stop to {'entry' if b_ == 0 else f'+{b_:g}R'}", dict(lock=(a, b_))) for a, b_ in ((0.5, 0), (1.0, 0), (1.0, 0.25), (1.5, 0.5), (2.0, 1.0))]
    V_ += [('VARIABLE (R = half the 20-day average range)', None)] + [(f"ATR stop {s:g}", dict(stop=s, atr=True)) for s in (1.0, 1.5, 2.0)]
    V_ += [(f"ATR stop {s0_:g}, half at +1, rest be", dict(stop=s0_, half=1.0, rest='be', atr=True)), (f"ATR stop {s0_:g}, after +1 stop to entry", dict(stop=s0_, lock=(1.0, 0), atr=True))]
    for tag, kw in V_:
        if kw is None: print(f"  -- {tag}"); continue
        kw = dict(dict(stop=s0_, trail=trail0), **kw); T = [fam(t, side, **kw) for t in base_list]; line(tag, T, **{base_key: T})


family('IBS-LONG (live: 1.75R stop, out 15:55)', F.I0, 1, 1.75, None, 'I')
family('MIRROR (live: 1R stop, 15-min trail 0.75R armed 0.5R)', C.MF, -1, 1.0, (3, 0.5, 0.75), 'M')
family('DIP (live: 1R stop, out 15:55)', X.DR, 1, 1.0, None, 'D')

print(f"\n==== RELVAL ({len(F.R0)} trades; live: stop 1 gap, take all at +0.5 gap, out 15:55; inverse leg 50%) ===="); print(HEAD)
for tag, kw in (('live re-sim', {}), ('stop 0.75 gap', dict(sm=0.75)), ('stop 1.25 gap', dict(sm=1.25)), ('stop 1.5 gap', dict(sm=1.5)),
                ('take all at +0.25 gap', dict(tm=0.25)), ('take all at +0.75 gap', dict(tm=0.75)), ('take all at +1 gap', dict(tm=1.0)), ('no target (stop / 15:55)', dict(tm=None)),
                ('half at +0.25, rest to +0.5', dict(half=0.25)), ('half at +0.25, rest to +0.5, stop to entry', dict(half=0.25, rest='be')),
                ('half at +0.25, rest to +1, stop to entry', dict(half=0.25, tm=1.0, rest='be')), ('half at +0.5, rest to 15:55, stop to entry', dict(half=0.5, tm=None, rest='be')),
                ('after +0.25 stop to entry', dict(lock=(0.25, 0))), ('after +0.35 stop to +0.1', dict(lock=(0.35, 0.1)))):
    T = rel(**kw); line(tag, T, F0=relF(T))

print(f"\n==== PULLBACK ({len(PE)} entries; live: 1/3 at the morning high, stop to entry, runner out on a close under the 20-EMA, 13:30) ===="); print(HEAD)
for tag, cfg, sm in (('live re-sim', RUN, 1.0), ('stop 0.75x setup', RUN, 0.75), ('stop 1.25x setup', RUN, 1.25), ('stop 1.5x setup', RUN, 1.5),
                     ('half at the morning high', dict(RUN, frac=0.5), 1.0), ('2/3 at the morning high', dict(RUN, frac=2 / 3), 1.0), ('all at the morning high', dict(RUN, frac=1.0), 1.0),
                     ('take all at +1R', dict(tgt=1.0, frac=1.0), 1.0), ('take all at +1.5R', dict(tgt=1.5, frac=1.0), 1.0), ('take all at +2R', dict(tgt=2.0, frac=1.0), 1.0),
                     ('1/3 at high, runner on 9-EMA', dict(RUN, run=('ema', 9)), 1.0), ('live + stop to entry after +0.5R close', dict(RUN, be=0.5), 1.0),
                     ('live + after +1R close stop to +0.25R', dict(RUN, lock=(1.0, 0.25)), 1.0), ('half at +1R, rest 20-EMA', dict(tgt=1.0, frac=0.5, run=('ema', 20)), 1.0)):
    T = pbx(cfg, sm); line(tag, T, P0=T)

print('\n==== OVERNIGHT (live: bought 15:55, sold at the next 9:35 open) ===='); print(HEAD)
for tag, ex in (('sell at the 9:30 open', 0), ('sell at the 9:35 open (live re-sim)', 1), ('sell at the 9:45 open', 3), ('sell at the 10:00 open', 6),
                ('9:30 open if up, else 9:35', lambda nb, c: nb[0][0] if nb[0][0] > c else nb[1][0]), ('9:35 open if up, else 10:00', lambda nb, c: nb[1][0] if nb[1][0] > c else nb[6][0])):
    o, n = ovn_at(ex); line(f"{tag} ({n} nights)", ovn=o)
