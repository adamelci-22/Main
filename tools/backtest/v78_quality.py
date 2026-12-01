#!/usr/bin/env python3
"""Fewer, better trades (governor 2026-12-01: "my main concern is to get over 60% per year or as high as we can go but with steadier consistent results;
I'd rather have a couple really good trades than a large mixed bag ... are you sure long doesn't benefit"). Research only. Full live-rules book, base
v5.2.77 (DIP all out at +2R, MIRROR +1R lock after +2R), costs in. For each line: geometric average year, worst year, positive months, worst month,
ulcer index, max drawdown, trades a year. Part A removes whole systems (what each one adds). Part B keeps only stronger IBS-LONG signals (rules fixed in
advance, not fitted). Part C keeps the best 2/3 of each system by its own signal strength (cut from the train years only).
    python3 -I tools/backtest/v78_quality.py SCRATCH_OUT UNI_DIR > tools/backtest/results/v78_quality_2026-12-01.txt"""
import os, sys, io, contextlib
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
with contextlib.redirect_stdout(io.StringIO()):
    import v77_deep as D
F, R, V, C, X, DB = D.F, D.R, D.V, D.C, D.X, D.DB; ds = D.ds; N2 = DB.N2; fam = D.fam
B77 = dict(D.BASE, D=[fam(t, 1, 1.0, tp=2.0) for t in X.DR], M=[fam(t, -1, 1.0, trail=(3, 0.5, 0.75), lock=(2.0, 1.0)) for t in C.MF])
ALL = np.ones(len(D.dm), bool); NY = len(D.dm) / 252


def line(tag, **kw):
    a = dict(B77); a.update(kw); r = D.daily(**a); y = np.array(R.SB.yret(r)); tot, ul, pm, wm, mdd = D.stats(r, ALL)
    tr, te = D.stats(r, D.TRM), D.stats(r, D.TEM); geo = (np.prod(1 + y / 100) ** (1 / len(y)) - 1) * 100
    n = sum(len(a[k]) for k in ('F0', 'P0', 'I', 'M', 'D')) + int((a['ovn'] != 0).sum())
    print(f"  {tag:<52}| {geo:>+6.0f}% | {y.min():>+6.0f}% | {pm:3.0f}% ({tr[2]:3.0f}/{te[2]:3.0f}) | {wm:+6.1f}% | {ul:4.1f} | {mdd:5.1f}% | {n / NY:5.0f} | {' '.join(f'{x:+5.0f}' for x in y)}")


HEAD = f"  {'book':<52}| avg yr  | worst yr | +months (tr/te) | worst mo | ulcer | maxDD | tr/yr | years 22 23 24 25 26"
Z = np.zeros(len(D.dm))
print(__doc__.split('\n')[0]); print(HEAD)
line('v5.2.77 book (all six systems)')
print('\nA. WHAT EACH SYSTEM ADDS (remove one)')
line('without IBS-LONG', I=[]); line('without MIRROR', M=[]); line('without DIP', D=[]); line('without RELVAL', F0=[]); line('without PULLBACK', P0=[]); line('without OVERNIGHT', ovn=Z)
LG = [t for t in F.R0 if t['side'] > 0]
line('RELVAL long leg only', F0=F.F(LG))
line('core: IBS-LONG MIRROR DIP OVERNIGHT', F0=[], P0=[])
line('core + RELVAL long leg', F0=F.F(LG), P0=[])
line('MIRROR DIP OVERNIGHT only', F0=[], P0=[], I=[])
print('\nB. IBS-LONG STRONGER SIGNALS ONLY (fixed rules)')
I = B77['I']
for tag, fn in (('IBS under 0.05 (live: under 0.10)', lambda t: (N2.ibsv(t['proxy'], t['day']) or 1) < 0.05),
                ('QQQ above its 20-day average', lambda t: V.qtrend(t['day']) > 0),
                ('first 5-minute bar green', lambda t: ds.bars[t['proxy']][t['day']][0][3] >= ds.bars[t['proxy']][t['day']][0][0]),
                ('first-bar relative volume >= 1', lambda t: t['rv'] >= 1.0),
                ('proxy gap down at the open', lambda t: ds.bars[t['proxy']][t['day']][0][0] < (D.F.prevc(t['proxy'], t['day']) or 0))):
    T = [t for t in I if fn(t)]; P = [t['pct'] for t in T]
    line(f"IBS-LONG {tag} ({len(T)}/{len(I)}, PF {D.pf([t['pct'] for t in T if t['day'][:4] in D.TRY]):.2f}/{D.pf([t['pct'] for t in T if t['day'][:4] in D.TEY]):.2f})", I=T)
print('\nC. BEST 2/3 OF EACH SYSTEM BY ITS OWN SIGNAL STRENGTH (cut set on train years)')


def top(T, key, hi=True):
    tv = [key(t) for t in T if t['day'][:4] in D.TRY and key(t) is not None]
    if len(tv) < 20: return T
    q = np.quantile(tv, 1 / 3 if hi else 2 / 3)
    return [t for t in T if key(t) is None or (key(t) >= q if hi else key(t) <= q)]


Itop = top(I, lambda t: N2.ibsv(t['proxy'], t['day']), hi=False); Ptop = top(B77['P0'], lambda t: t['rv']); Ftop = top(B77['F0'], lambda t: t['rv'])
Mtop = top(B77['M'], lambda t: t['rv']); Dtop = top(B77['D'], lambda t: t['rv'])
line(f"IBS-LONG lowest 2/3 IBS ({len(Itop)})", I=Itop); line(f"PULLBACK top 2/3 rel. volume ({len(Ptop)})", P0=Ptop); line(f"RELVAL top 2/3 rel. volume ({len(Ftop)})", F0=Ftop)
line(f"MIRROR top 2/3 rel. volume ({len(Mtop)})", M=Mtop); line(f"DIP top 2/3 rel. volume ({len(Dtop)})", D=Dtop)
line('all five cut to their best 2/3', I=Itop, P0=Ptop, F0=Ftop, M=Mtop, D=Dtop)
