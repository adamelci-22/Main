#!/usr/bin/env python3
"""XBI in the 9:35 family when the spread rule A1.7 (0.30%) blocks its leg (governor 2026-12-22 "Do all 7", item 5). Research only.
    python3 -I tools/backtest/xbi_blocked.py SCRATCH_OUT UNI_DIR > tools/backtest/results/xbi_blocked_2026-12-22.txt
The day's pick is the highest first-bar relative volume in the whole 9:35 family, as ibs_trend.cmd_enter does. Three books:
  A tape as published: every XBI pick trades;   B blocked: an XBI pick is lost and nothing replaces it (what A1.7 does today);
  C XBI removed from the 9:35 list: the next best signal trades instead. B is also run with LABU only, and with a random half of the XBI picks blocked.
Sizes: v5.2.79 (3% cap) and v5.2.84 (1.5% cap on MIRROR, DIP, IBS-LONG, RELVAL)."""
import contextlib, io, os, random, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
with contextlib.redirect_stdout(io.StringIO()):
    import v77_deep as D
F, R, C, X, DB = D.F, D.R, D.C, D.X, D.DB; dm = D.dm
LG = [t for t in F.R0 if t['side'] > 0]; IV = [t for t in F.R0 if t['side'] < 0]
fam = [dict(D.F.ibs_sim(t, stop=1.75), fam='I') for t in F.I0 if t['rv'] >= 1.0] + [dict(D.fam(t, -1, 1.0, trail=(3, 0.5, 0.75), lock=(2.0, 1.0)), fam='M') for t in C.MF] + [dict(D.fam(t, 1, 1.0, tp=2.0), fam='D') for t in X.DR]
RISK = {'I': 5.25, 'M': 3.0, 'D': 3.0}


def pick(T):
    best = {}
    for t in T:
        if t['day'] not in best or t['rv'] > best[t['day']]['rv']: best[t['day']] = t
    return list(best.values())


def book(P, cap):
    k = 3.0 / cap      # acct() scales a trade by min(1, 3 / leg_risk)
    Z = [dict(t, leg_risk=RISK[t['fam']] * k) for t in P]; g = lambda f: [t for t in Z if t['fam'] == f]
    rel = [dict(t, leg_risk=t['lr'] * k) for t in LG]
    for t in IV: s = min(0.5, cap / t['lr']); rel.append(dict(t, pct=t['pct'] * s, leg_risk=1e-6))
    r = D.daily(rel, F.PB75, g('I'), g('M'), g('D'), DB.ovn); e = np.cumprod(1 + r); dd = (1 - e / np.maximum.accumulate(e)).max() * 100
    return (e[-1] - 1) * 100, dd, r


def fam_stats(P, cap):
    a = np.array([t['pct'] * min(1, cap / RISK[t['fam']]) for t in P]); return len(a), a.sum(), a.mean(), 100 * (a > 0).mean(), a[a > 0].sum() / -a[a < 0].sum()


A = pick(fam); xb = [t for t in A if t['proxy'] == 'XBI']; B = [t for t in A if t['proxy'] != 'XBI']; Cc = pick([t for t in fam if t['proxy'] != 'XBI']); L = [t for t in A if not (t['proxy'] == 'XBI' and t['fam'] != 'M')]
rep = [t for t in Cc if t['day'] in {x['day'] for x in xb}]
print(__doc__.split('\n')[0]); print(f"sessions {len(dm)}: {dm[0]} .. {dm[-1]}; family picks {len(A)}, XBI {len(xb)} ({', '.join(f'{n} {sum(t['fam'] == f for t in xb)}' for f, n in (('I', 'IBS-LONG'), ('M', 'MIRROR'), ('D', 'DIP')))}); days with a replacement {len(rep)}")
for cap in (3.0, 1.5):
    print(f"\ncap {cap:g}%")
    for n, P in (('A every XBI pick trades', A), ('B XBI picks blocked, no replacement', B), ('B2 LABU blocked only (LABD trades)', L), ('C XBI off the list, next signal trades', Cc)):
        t, dd, r = book(P, cap); s = fam_stats(P, cap); h = len(r) // 2; g = lambda q: (np.prod(1 + q) - 1) * 100
        print(f"  {n:<40} book {t:+6.0f}%  max DD {dd:4.1f}%  halves {g(r[:h]):+.0f}% / {g(r[h:]):+.0f}% | family {s[0]} trades, sum {s[1]:+.1f}, avg {s[2]:+.2f}% of account, win {s[3]:.0f}%, PF {s[4]:.2f}")
    v = []
    for sd in range(200):
        q = random.Random(sd); v.append(book([t for t in A if t['proxy'] != 'XBI' or q.random() < 0.5], cap)[0])
    print(f"  random half of the XBI picks blocked (200 draws)  median book {np.median(v):+.0f}%, 5th to 95th {np.percentile(v, 5):+.0f}% to {np.percentile(v, 95):+.0f}%")
    for n, P in (('XBI picks alone', xb), ('replacements alone', rep)):
        if P: s = fam_stats(P, cap); print(f"  {n:<40} {s[0]} trades, sum {s[1]:+.1f}, avg {s[2]:+.2f}% of account, win {s[3]:.0f}%, PF {s[4]:.2f}")
a = np.array([t['pct'] * min(1, 1.5 / RISK[t['fam']]) for t in xb]); rg = np.random.default_rng(1); m = rg.choice(a, (10000, len(a))).mean(1); print(f"\nXBI picks at the 1.5% cap: mean {a.mean():+.2f}% of the account, bootstrap 90% range {np.percentile(m, 5):+.2f} to {np.percentile(m, 95):+.2f}, chance the mean is at or below zero {100 * (m <= 0).mean():.0f}%")
