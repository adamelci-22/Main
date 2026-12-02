#!/usr/bin/env python3
"""Two-year book re-measure on the v5.2.80 rules (governor 2026-12-02 "Do this": the 2-year rebuild). Research only.
The 5-year tape cannot be rebuilt (the data plan reaches back about 2 years: tools/backtest/DATA.md), so this runs on 2024-12-02 .. 2026-10-30
(480 sessions, 5-minute bars). Book = the live universe on ONE shared account, costs in: RELVAL (long leg 100%, inverse leg 50%), PULLBACK (QQQ filter
-2%..+1%), IBS-LONG (1.75R proxy stop, skipped under first-bar relative volume 1.0), MIRROR (trail, +1R lock after +2R), DIP (all out at +2R), OVERNIGHT 50% of cash.
Three books: v5.2.77 sizing (no cap, no volume filter), v5.2.80 without the 3% risk cap, v5.2.80 with the 3% cap (IBS-LONG 57%, RELVAL min(base, 3% / leg stop)).
    python3 -I tools/backtest/v80_book2y.py SCRATCH_OUT UNI_DIR OUT_DIR > tools/backtest/results/v80_book2y_2026-12-02.txt
OUT_DIR gets bt2_*.json (curve, months, halves, systems, trades) for the scorecard and the drift baseline."""
import os, sys, io, json, contextlib
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
out_dir = sys.argv[3]; sys.argv = sys.argv[:3]
with contextlib.redirect_stdout(io.StringIO()):
    import v77_deep as D
F, R, C, X, DB, BA, TB = D.F, D.R, D.C, D.X, D.DB, D.BA, D.TB; dm = D.dm; N2 = DB.N2
os.makedirs(out_dir, exist_ok=True)
LG = [t for t in F.R0 if t['side'] > 0]; IV = [t for t in F.R0 if t['side'] < 0]
I_ALL = [F.ibs_sim(t, stop=1.75) for t in F.I0]
I_VOL = [t for t in I_ALL if t['rv'] >= 1.0]
MIR = [D.fam(t, -1, 1.0, trail=(3, 0.5, 0.75), lock=(2.0, 1.0)) for t in C.MF]
DIP = [D.fam(t, 1, 1.0, tp=2.0) for t in X.DR]
PB = F.PB75; OVN = DB.ovn
# sizing: acct() scales each trade by min(1, 3 / leg_risk). Uncapped = leg_risk tiny. Capped = real leg stop risk.
rel_nocap = F.F(LG) + R.size(IV, 0.5)
rel_cap = [dict(t, leg_risk=t['lr'] * 3 / 3.0) for t in LG] + [dict(t, pct=t['pct'] * 0.5, leg_risk=t['lr'] / 2) for t in IV]
ibs_cap = [dict(t, leg_risk=3.0 * 1.75) for t in I_VOL]


def book(F0, I):
    return dict(F0=F0, P0=PB, I=I, M=MIR, D=DIP, ovn=OVN)


BOOKS = {'v5.2.77 sizing, no cap, no volume filter': book(rel_nocap, I_ALL),
         'v5.2.80 rules, no 3% cap': book(rel_nocap, I_VOL),
         'v5.2.80 rules, 3% cap (live)': book(rel_cap, ibs_cap)}
YR = np.array([d[:4] for d in dm]); MON = np.array([d[:7] for d in dm]); HF = np.array([d[:4] + ('H1' if d[5:7] <= '06' else 'H2') for d in dm])
RES = {k: D.daily(**v) for k, v in BOOKS.items()}; KEY = dict(zip(RES, ['v77', 'nocap', 'cap']))   # short keys in the JSON files


def seg(r, mask):
    rr = r[mask]; e = np.cumprod(1 + rr); dd = 1 - e / np.maximum.accumulate(e); return (e[-1] - 1) * 100, float(dd.max() * 100)


def ulcer(r): e = np.cumprod(1 + r); dd = 1 - e / np.maximum.accumulate(e); return float(np.sqrt((dd ** 2).mean()) * 100)


def months(r):
    m = {}
    for k, x in zip(MON, r): m[k] = m.get(k, 1.0) * (1 + x)
    return {k: (v - 1) * 100 for k, v in m.items()}


print(__doc__.split('\n')[0]); print(f"sessions {len(dm)}: {dm[0]} .. {dm[-1]}")
for k, r in RES.items():
    mv = np.array(list(months(r).values())); tot, mdd = seg(r, np.ones(len(r), bool)); yrs = (len(r) / 252)
    print(f"\n{k}\n  total {tot:+.0f}% over {yrs:.2f} years, annualised {((1 + tot / 100) ** (1 / yrs) - 1) * 100:+.0f}%, max drawdown {mdd:.1f}%, ulcer {ulcer(r):.1f}, positive months {100 * (mv > 0).mean():.0f}% ({len(mv)}), worst month {mv.min():+.1f}%, best month {mv.max():+.1f}%")
    print('  half-years: ' + ', '.join(f"{h} {seg(r, HF == h)[0]:+.0f}% (DD {seg(r, HF == h)[1]:.1f}%)" for h in sorted(set(HF))))
live = RES['v5.2.80 rules, 3% cap (live)']; nc = RES['v5.2.80 rules, no 3% cap']
print(f"\nCost of the 3% cap on this tape: total {seg(nc, np.ones(len(nc), bool))[0]:+.0f}% -> {seg(live, np.ones(len(live), bool))[0]:+.0f}%, max drawdown {seg(nc, np.ones(len(nc), bool))[1]:.1f}% -> {seg(live, np.ones(len(live), bool))[1]:.1f}%")
# per-system alone (live sizing) and trade stats
SYS = [('RELVAL', rel_cap), ('PULLBACK', PB), ('IBS-LONG', ibs_cap), ('MIRROR', MIR), ('DIP', DIP)]
print('\nSystems on the live rules (leg %, costs in):')
trades = []
for name, T in SYS:
    p = np.array([t['pct'] for t in T]); a = BA.acct(dm, TB.byday(T), after_stop=False)[0]
    print(f"  {name:<9} {len(p):>4} trades, win {100 * (p > 0).mean():3.0f}%, avg {p.mean():+.2f}%, PF {D.pf(p):.2f}, alone on the account {(np.prod(1 + a) - 1) * 100:+.0f}%")
    trades += [dict(system=name, day=t['day'], pos_pct=round(float(t['pct']), 4)) for t in T]
po = OVN[OVN != 0] * 100
print(f"  {'OVERNIGHT':<9} {len(po):>4} trades, win {100 * (po > 0).mean():3.0f}%, avg {po.mean():+.2f}%, PF {D.pf(po):.2f}")
trades += [dict(system='OVERNIGHT', day=d, pos_pct=round(float(x * 100), 4)) for d, x in zip(dm, OVN) if x != 0]
# files for the scorecard
curve = []
eq = {k: 1.0 for k in RES}
for i, d in enumerate(dm):
    row = {'day': d}
    for k, r in RES.items(): eq[k] *= 1 + r[i]; row[KEY[k]] = round((eq[k] - 1) * 100, 3)
    curve.append(row)
json.dump(curve, open(os.path.join(out_dir, 'bt2_curve.json'), 'w'))
json.dump([dict(month=m, **{KEY[k]: round(months(r)[m], 2) for k, r in RES.items()}) for m in sorted(set(MON))], open(os.path.join(out_dir, 'bt2_months.json'), 'w'))
json.dump([dict(period=h, **{KEY[k]: round(seg(r, HF == h)[0], 1) for k, r in RES.items()}, **{KEY[k] + '_dd': round(seg(r, HF == h)[1], 1) for k, r in RES.items()}) for h in sorted(set(HF))], open(os.path.join(out_dir, 'bt2_halves.json'), 'w'))
json.dump(trades, open(os.path.join(out_dir, 'bt2_trades.json'), 'w'))
print(f"\nfiles -> {out_dir}: bt2_curve.json bt2_months.json bt2_halves.json bt2_trades.json")
