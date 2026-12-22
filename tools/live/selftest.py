#!/usr/bin/env python3
"""Pre-open self-test (RULEBOOK A2.7, v5.2.79; governor 2026-12-01 "build all of them"). Read-only: it sends no order and writes no state.
    python3 -I tools/live/selftest.py [--day YYYY-MM-DD]
Run at the 8:41 wake AFTER `ibs_trend.py signal` and `relval.py prep` (they refresh the daily stores it checks). It checks:
  1 every live tool imports;   2 the rulebook header version is the newest changelog entry;
  3 the rule gates in force today (stops, size caps, filters) match the rulebook versions;
  4 each exit path of the IBS-TREND model on synthetic bars (stop, IBS-LONG wide stop, DIP target, MIRROR lock, MIRROR trail, 15:55);
  5 data freshness: the newest daily row of every proxy is the prior trading day (IBS-TREND and RELVAL stores), today's RVOL baseline
    exists, and the PULLBACK QQQ filter has its input;
  6 what the state files say is open, so the broker can be checked against it (positions, resting stops and OCOs).
Prints PASS / FAIL per check and `SELFTEST OK` or `SELFTEST FAILED (n)`; exit code 1 on any failure. A failure blocks no trade by itself:
the 8:41 report puts it at the top and the governor is alerted (A4.6)."""
import datetime as dt, json, os, re, sys, traceback
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE)); sys.path.insert(0, HERE)
sys.argv = [sys.argv[0]] + sys.argv[1:]
args = sys.argv[1:]; day = args[args.index('--day') + 1] if '--day' in args else dt.date.today().isoformat()
fails = []


def ok(name, cond, detail=''):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f": {detail}" if detail else ''))
    if not cond: fails.append(name)


def jload(p, d):
    try: return json.load(open(os.path.join(ROOT, p)))
    except Exception: return d


print(f"SELFTEST {day}")
# 1 imports
mods = {}
for m in ('paper', 'ibs_trend', 'relval', 'risk_cap', 'pb_pos', 'review_alert', 'hwm', 'recover'):
    try:
        _argv = sys.argv; sys.argv = ['x']
        if m in ('review_alert', 'recover'):
            src = open(os.path.join(HERE, m + '.py')).read(); compile(src, m, 'exec'); mods[m] = True
        else: mods[m] = __import__(m)
        sys.argv = _argv; ok(f"import {m}", True)
    except Exception as e:
        sys.argv = _argv; ok(f"import {m}", False, f"{type(e).__name__}: {e}")
P, I, R = mods.get('paper'), mods.get('ibs_trend'), mods.get('relval')
# 2 rulebook version
try:
    rb = open(os.path.join(ROOT, 'RULEBOOK.md')).read()
    head = re.search(r"\*\*Policy version: (5\.\d+\.\d+)\*\*", rb).group(1)
    newest = max(re.findall(r"^\*\*v(5\.\d+\.\d+) — ", rb, re.M), key=lambda v: tuple(map(int, v.split('.'))))
    ok("rulebook header = newest changelog entry", head == newest, f"header {head}, newest entry {newest}")
except Exception as e: ok("rulebook version", False, str(e))
# 3 gates in force today
if I:
    ok("IBS-LONG stop", I.stop_pct('long', day) == (1.75 if day >= '2026-12-02' else 1.0), f"{I.stop_pct('long', day)}% of the proxy")
    ok("IBS-LONG volume filter", getattr(I, 'LONG_RV_MIN', None) == 1.0 and getattr(I, 'V80_FROM', '') == '2026-12-02', f"minimum relative volume {getattr(I, 'LONG_RV_MIN', None)}")
    ok("MIRROR and DIP stop 1%", I.stop_pct('mirror', day) == 1.0 and I.stop_pct('dip', day) == 1.0)
    if hasattr(I, 'size_frac'):
        ok("3% cap IBS-LONG size", abs(I.size_frac(I.stop_pct('long', day), day) - (3 / 5.25 if day >= '2026-12-02' else 1.0)) < 1e-9,
           f"{I.size_frac(I.stop_pct('long', day), day):.0%} of the account")
if R: ok("RELVAL 3% cap and inverse half size dated", getattr(R, 'CAP_FROM', '') == '2026-12-02' and R.INV_HALF_FROM == '2026-12-02' and R.RISK == 3.0)
C = mods.get('risk_cap')
if C and I and R:
    caps = {s: C.cap(s, day) for s in C.SYSTEMS}
    ok("risk caps (v5.2.84)", all(c == (1.5 if day >= '2026-12-22' and C.count(s, day) < 10 else 3.0) for s, c in caps.items()) and C.cap('PULLBACK', day) == 3.0, ', '.join(f"{s} {c:g}% ({C.count(s, day)}/10)" for s, c in caps.items()))
    ok("size at the cap: MIRROR", abs(I.size_frac(1.0, day, 'mirror') - min(1.0, caps['MIRROR'] / 3.0)) < 1e-9, f"{I.size_frac(1.0, day, 'mirror'):.0%} of the account")
if P: ok("PULLBACK QQQ filter bounds", (P.PB_QQQ_MIN, P.PB_QQQ_MAX if day >= P.PB_MAX_FROM else P.PB_QQQ_MAX_OLD) == (-2.0, 1.5 if day >= '2026-12-03' else 1.0) and P.PB_FIRST_K == 12)
# 4 exit paths on synthetic bars (100 = entry at the 9:35 open)
if I:
    def bars(path):
        b = [[100, 100.2, 99.8, 100, 1000]] + [[100, 100.1, 99.9, 100, 1000]]
        for o, h, l, c in path: b.append([o, h, l, c, 1000])
        while len(b) < 79: b.append([b[-1][3], b[-1][3] + 0.05, b[-1][3] - 0.05, b[-1][3], 1000])
        return b
    try:
        m = I.model(bars([(100, 100.1, 98.9, 99)]), 78, 1, day, 'dip'); ok("DIP 1% stop", m['why'] == 'stop' and abs(m['stop'] - 99.0) < 1e-6)
        m = I.model(bars([(100, 100.1, 98.9, 99.2)]), 78, 1, day, 'long')
        ok("IBS-LONG wide stop survives a 1.1% dip", m['why'] != 'stop' or day < '2026-12-02', f"why={m['why']}")
        m = I.model(bars([(100, 100.1, 98.2, 98.4)]), 78, 1, day, 'long'); ok("IBS-LONG 1.75% stop", m['why'] == 'stop')
        m = I.model(bars([(100, 102.3, 99.9, 102)]), 78, 1, day, 'dip')
        ok("DIP +2R target", (m['why'] == 'target') == (day >= '2026-12-02'), f"why={m['why']}")
        m = I.model(bars([(100, 100.1, 97.9, 98.2), (98.2, 99.2, 98.0, 99.0)]), 78, -1, day, 'mirror')
        ok("MIRROR +1R lock after +2R", (m['why'] == 'lock') == (day >= '2026-12-02') or m['why'] == 'trail', f"why={m['why']}")
        m = I.model(bars([(100, 100.1, 99.9, 100)]), 78, 1, day, 'dip'); ok("15:55 time exit", m['why'] == 'time')
    except Exception: ok("exit-path tests ran", False, traceback.format_exc().splitlines()[-1])
# 5 data freshness
if P:
    d0 = dt.date.fromisoformat(day) - dt.timedelta(days=1)
    while d0.weekday() >= 5 or d0.isoformat() in P.NO_TRADE: d0 -= dt.timedelta(days=1)
    prior = d0.isoformat()
    for f, names in (('archive/ibs_daily.json', ['QQQ', 'SOXX', 'IWM', 'XLK', 'XBI', 'XLF', 'SPY', 'FXI']),
                     ('archive/relval_daily.json', ['QQQ', 'SOXX', 'IWM', 'XLK', 'DIA', 'XLF', 'XLE'])):
        st_ = jload(f, {}); stale = [p for p in names if p in st_ and max(st_[p]) != prior] + [p for p in names if p not in st_]
        ok(f"{f.split('/')[-1]} newest row = prior session {prior}", not stale, 'stale: ' + ', '.join(f"{p} {max(st_[p]) if p in st_ else 'missing'}" for p in stale) if stale else '')
    ok("RVOL baseline for today", os.path.exists(os.path.join(ROOT, 'archive', f'paper_rvol_{day}.json')))
    if day >= P.PB_QQQ_FROM:
        q = P.qqq_prior_ret(day); ok("PULLBACK QQQ filter input", q is not None,
                                     f"QQQ prior day {q:+.2f}% -> PULLBACK {'OFF' if q < P.PB_QQQ_MIN or q > (P.PB_QQQ_MAX if day >= P.PB_MAX_FROM else P.PB_QQQ_MAX_OLD) else 'on'} today" if q is not None else "missing: rerun ibs_trend.py signal")
# 5b the shadow-improvement replay must equal the live code (improve_all.py, A4.9)
try:
    import io, contextlib
    _a = sys.argv; sys.argv = ['x']
    import improve_all as IA
    sys.argv = _a; _b = io.StringIO()
    with contextlib.redirect_stdout(_b): bad_ = IA.cmd_check([])
    ok("improve_all replay = live code", bad_ == 0, _b.getvalue().strip().splitlines()[-1][:120])
except Exception as e: ok("improve_all replay = live code", False, f"{type(e).__name__}: {e}")
# 6 what must exist at the broker
ibs = jload('archive/ibs_state.json', {}); rel = jload('archive/relval_state.json', {})
exp = []
for d, v in ibs.get('overnight', {}).items():
    if v.get('status') == 'open': exp.append(f"{v.get('ticker')} (overnight from {d}) + GTC stop-market at fill x 0.90")
for d, v in ibs.items():
    if d[:2] == '20' and v.get('status') == 'open' and d < day: exp.append(f"STALE IBS-TREND day trade {v.get('ticker')} from {d} still 'open' in the state file")
for d, v in rel.items():
    if v.get('status') == 'open' and d < day: exp.append(f"STALE RELVAL {v.get('ticker')} from {d} still 'open' in the state file")
if mods.get('pb_pos'):
    for d, v in mods['pb_pos'].open_entries(): exp.append(('' if d == day else f'STALE record from {d}: ') + mods['pb_pos'].text(v))
ok("no stale open day trades in the state files", not any(x.startswith('STALE') for x in exp))
print(f"  BROKER MUST SHOW: {'; '.join(exp) if exp else 'a flat account with no open orders'} (check get_equity_positions, get_equity_orders by symbol + created_at_gte, get_advanced_orders)")
print(f"SELFTEST {'OK' if not fails else f'FAILED ({len(fails)}): ' + ', '.join(fails)}")
sys.exit(1 if fails else 0)
