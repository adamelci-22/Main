#!/usr/bin/env python3
"""Rule gate (RULEBOOK D4.9, v5.2.79; governor 2026-12-01 "build all of them"): the tests every new strategy rule must pass before it
is proposed. Research only.
    python3 -I tools/backtest/rule_gate.py BASE.json CAND.json [NEIGHBOUR.json ...] [--cost 0.06] [--sims 5000]
Each JSON is a list of trades {"day": "YYYY-MM-DD", "acct_pct": account % of the trade} for the WHOLE book (one shared account),
BASE = the rules in force, CAND = the book with the new rule, NEIGHBOURs = the same rule at nearby settings (the plateau check).
Gates (all must pass; the script prints PASS or FAIL for each):
  G1 train/test     CAND beats BASE on the train years (2022, 2024, 2026) together and in 2 of 3, and on both test years (2023, 2025)
  G2 walk-forward   CAND beats BASE in at least 4 of the 5 calendar years, and in at least 60% of the half-years
  G3 double cost    G1 still holds after one more round-trip cost (--cost, default 0.06% of the position) on every trade
  G4 plateau        every NEIGHBOUR also beats BASE on the five-year total (none given = FAIL: a lone setting is not a rule)
  G5 Monte Carlo    reshuffle the trade order --sims times: CAND's 95th-percentile max drawdown is no worse than BASE's + 2 points
  G6 hold-out       live trades from 2026-12-02 (the hold-out, never used to pick a rule) are listed, not tested: no rule is
                    picked on them, and after 20 live trades per system they are the final check (drift.py, review_alert.py)"""
import json, sys
import numpy as np
TRY, TEY = ('2022', '2024', '2026'), ('2023', '2025'); HOLD = '2026-12-02'


def load(p): return [t for t in json.load(open(p)) if t['day'] < HOLD]


def yr(T, years=None, extra=0.0):
    out = {}
    for t in T:
        y = t['day'][:4]
        if years and y not in years: continue
        g = t['acct_pct'] - (extra if t['acct_pct'] != 0 else 0)
        out[y] = out.get(y, 1.0) * (1 + g / 100)
    return {y: (v - 1) * 100 for y, v in out.items()}


def comp(d, ys): return (np.prod([1 + d.get(y, 0) / 100 for y in ys]) - 1) * 100


def halves(T):
    out = {}
    for t in T:
        k = t['day'][:4] + ('H1' if t['day'][5:7] <= '06' else 'H2'); out[k] = out.get(k, 1.0) * (1 + t['acct_pct'] / 100)
    return out


def mdd(seq):
    e = np.cumprod(1 + np.asarray(seq) / 100); return float((1 - e / np.maximum.accumulate(e)).max() * 100)


def mc(T, sims, rng):
    x = np.array([t['acct_pct'] for t in T]); return float(np.percentile([mdd(rng.permutation(x)) for _ in range(sims)], 95))


def g1(B, C, extra=0.0):
    b, c = yr(B, extra=extra), yr(C, extra=extra)
    tr = comp(c, TRY) > comp(b, TRY) and sum(c.get(y, 0) > b.get(y, 0) for y in TRY) >= 2
    te = all(c.get(y, 0) > b.get(y, 0) for y in TEY)
    return tr and te, f"train {comp(c, TRY):+.0f}% vs {comp(b, TRY):+.0f}%, test {' '.join(f'{y} {c.get(y, 0):+.0f}% vs {b.get(y, 0):+.0f}%' for y in TEY)}"


if __name__ == '__main__':
    a = sys.argv[1:]; cost = float(a[a.index('--cost') + 1]) if '--cost' in a else 0.06; sims = int(a[a.index('--sims') + 1]) if '--sims' in a else 5000
    files = [x for i, x in enumerate(a) if not x.startswith('--') and (i == 0 or a[i - 1] not in ('--cost', '--sims'))]
    B, C, N = load(files[0]), load(files[1]), [load(f) for f in files[2:]]; rng = np.random.default_rng(7); res = []
    ok, d = g1(B, C); res.append(('G1 train/test', ok, d))
    b, c = yr(B), yr(C); ys = sorted(set(b) | set(c)); wins = sum(c.get(y, 0) > b.get(y, 0) for y in ys)
    hb, hc = halves(B), halves(C); hs = sorted(set(hb) | set(hc)); hw = sum(hc.get(h, 1) > hb.get(h, 1) for h in hs)
    res.append(('G2 walk-forward', wins >= len(ys) - 1 and hw >= 0.6 * len(hs), f"{wins}/{len(ys)} years, {hw}/{len(hs)} half-years"))
    ok, d = g1(B, C, extra=cost); res.append((f'G3 double cost (+{cost}%)', ok, d))
    tb = comp(b, ys); pl = [comp(yr(n), ys) for n in N]
    res.append(('G4 plateau', bool(N) and all(p > tb for p in pl), f"base {tb:+.0f}%, neighbours " + (', '.join(f'{p:+.0f}%' for p in pl) or 'none given')))
    mb, mcnd = mc(B, sims, rng), mc(C, sims, rng); res.append(('G5 Monte Carlo 95th-pct drawdown', mcnd <= mb + 2, f"cand {mcnd:.1f}% vs base {mb:.1f}%"))
    for name, ok, d in res: print(f"{'PASS' if ok else 'FAIL'}  {name}: {d}")
    print(f"G6 hold-out: trades from {HOLD} were excluded from every gate above; judge the rule on them after 20 live trades per system.")
    print('GATE PASSED' if all(r[1] for r in res) else 'GATE FAILED: do not propose this rule')
