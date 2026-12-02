#!/usr/bin/env python3
"""Live-vs-backtest drift monitor (RULEBOOK A4.8, v5.2.79; governor 2026-12-01 "build all of them"). Reporting only.
    python3 -I tools/live/drift.py                      compare the live trades with the backtest baseline
    python3 -I tools/live/drift.py --build BT_TRADES    rebuild tools/live/drift_baseline.json from a bt_trades.json (scorecard dataset)
For each system, the baseline holds the distribution of the average trade and the profit factor over every run of W consecutive
backtest trades (W = 5 ... 20), as leg % (position %, costs in). The live check takes each system's last W live trades (W = up to 20,
at least 5) from archive/live_trades.csv (pnl_pct_position) and ranks them against that distribution.
DRIFT ALERT when the live average trade or profit factor is below the 10th percentile of the backtest windows: a run that bad
happened in fewer than 1 backtest window in 10. One alert is a warning, not a verdict: the 20-trade reviews decide (D4).
Caveat: the baseline is the v5.2.70-era backtest (the scorecard's trade list); later rule changes (v5.2.71-79) are not in it."""
import csv, json, os, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))
BASE = os.path.join(HERE, 'drift_baseline.json'); CSV = os.path.join(ROOT, 'archive', 'live_trades.csv')
SYSTEMS = ['PULLBACK', 'RELVAL', 'IBS-LONG', 'MIRROR', 'DIP', 'OVERNIGHT']; WMIN, WMAX = 5, 20


def pf(x):
    x = np.asarray(x, float); gl = -x[x < 0].sum(); return float(x[x > 0].sum() / gl) if gl > 0 else 99.0


if len(sys.argv) > 2 and sys.argv[1] == '--build':
    rows = json.load(open(sys.argv[2])); out = {'source': os.path.basename(sys.argv[2]), 'note': 'v5.2.70-era backtest trades, leg % (pos_pct), costs in', 'systems': {}}
    for s in SYSTEMS:
        p = np.array([r['pos_pct'] for r in rows if r['system'] == s], float)
        if len(p) < 40: continue
        d = {'n': int(len(p)), 'mean': round(float(p.mean()), 4), 'pf': round(pf(p), 3), 'win': round(float((p > 0).mean() * 100), 1), 'w': {}}
        for w in range(WMIN, WMAX + 1):
            mu = np.array([p[i:i + w].mean() for i in range(len(p) - w + 1)]); f = np.array([pf(p[i:i + w]) for i in range(len(p) - w + 1)])
            d['w'][str(w)] = {'mean_p10': round(float(np.percentile(mu, 10)), 4), 'mean_p50': round(float(np.percentile(mu, 50)), 4),
                              'pf_p10': round(float(np.percentile(f, 10)), 3), 'pf_p50': round(float(np.percentile(f, 50)), 3)}
        out['systems'][s] = d
    json.dump(out, open(BASE, 'w'), indent=1); print(f"baseline written: {', '.join(f'{s} n={v['n']}' for s, v in out['systems'].items())}"); sys.exit(0)

base = json.load(open(BASE))['systems']
rows = [r for r in csv.DictReader(open(CSV))] if os.path.exists(CSV) else []
alerts = []
print("DRIFT CHECK (live last W trades vs the backtest's W-trade windows; alert below the 10th percentile)")
for s in SYSTEMS:
    x = []
    for r in rows:
        if r.get('system', '').strip().upper() != s: continue
        try: x.append(float(r['pnl_pct_position']))
        except Exception: pass
    b = base.get(s)
    if not b: print(f"  {s:<9} no baseline"); continue
    if len(x) < WMIN: print(f"  {s:<9} {len(x)} live trade(s): needs {WMIN} for a check (backtest: avg {b['mean']:+.2f}%, PF {b['pf']:.2f}, win {b['win']:.0f}%)"); continue
    w = min(len(x), WMAX); y = np.array(x[-w:]); q = b['w'][str(w)]; m, f = float(y.mean()), pf(y)
    bad = [k for k, v in (('average trade', m < q['mean_p10']), ('profit factor', f < q['pf_p10'])) if v]
    tag = 'DRIFT ALERT: ' + ' and '.join(bad) + ' below the backtest 10th percentile' if bad else 'ok'
    print(f"  {s:<9} last {w}: avg {m:+.2f}% (bt median {q['mean_p50']:+.2f}%, p10 {q['mean_p10']:+.2f}%), PF {f:.2f} (bt median {q['pf_p50']:.2f}, p10 {q['pf_p10']:.2f}) -> {tag}")
    if bad: alerts.append(s)
print(f"DRIFT ALERTS: {', '.join(alerts)}" if alerts else "DRIFT: no alert")
