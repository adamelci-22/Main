#!/usr/bin/env python3
"""Restart recovery (RULEBOOK A2.6, v5.2.79; governor 2026-12-01 "build all of them"). Read-only: it starts nothing and sends no order.
    python3 -I tools/live/recover.py [--now HH:MM] [--day YYYY-MM-DD] [--hook]
Prints: the time, the container uptime (a restart is under 10 minutes), the slot waiters running, the waiters the rules need now
(within the 2-hour waiter cap), which of them are MISSING, the positions the state files say are open, and the checks to run.
--hook is the SessionStart-hook mode: short, and silent on weekends, NO_TRADE days and outside 8:00-16:10 ET.
Needed waiters (A2, B6.6, B7.1, B8.7, D1):
  before 9:30            9:30; plus 9:35 on an IBS-TREND signal day or with an overnight position open
  9:30-11:25             every 5-minute slot 10:00 ... 11:25 (batch 1)
  11:25-13:25            every 5-minute slot 11:30 ... 13:25 (batch 2)
  13:30-15:30            every 5-minute RELVAL slot 13:35 ... 15:30 (only 15:55 if RELVAL cannot trade today)
  all day                15:55; with an open IBS-TREND trade 14:00 14:30 15:00 15:30; with an open MIRROR trade every 5-minute slot to 15:50"""
import datetime as dt, json, os, subprocess, sys
from zoneinfo import ZoneInfo
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE)); sys.path.insert(0, HERE)
ET = ZoneInfo('America/New_York'); CAP_MIN = 120
args = sys.argv[1:]; opt = {}
while args:
    if args[0] == '--hook': opt['hook'] = True; args = args[1:]
    else: opt[args[0][2:]] = args[1]; args = args[2:]
now = dt.datetime.now(ET)
if 'now' in opt: h, m = map(int, opt['now'].split(':')); now = now.replace(hour=h, minute=m, second=0)
day = opt.get('day') or now.date().isoformat()


def jload(p, d):
    try: return json.load(open(p))
    except Exception: return d


def no_trade():
    try:
        import paper as P
        return P.NO_TRADE.get(day)
    except Exception: return None


def mins(t): return int(t[:2]) * 60 + int(t[3:])


def slots(a, z, step=5): return [f"{x // 60:02d}:{x % 60:02d}" for x in range(mins(a), mins(z) + 1, step)]


nt = no_trade(); wk = dt.date.fromisoformat(day).weekday() >= 5
nowm = now.hour * 60 + now.minute
if opt.get('hook') and (wk or nt or not (8 * 60 <= nowm <= 16 * 60 + 10)): sys.exit(0)
try: up = float(open('/proc/uptime').read().split()[0]) / 60
except Exception: up = None
try: ps = subprocess.run(['pgrep', '-af', 'slot_clock.sh'], capture_output=True, text=True).stdout.split('\n')
except Exception: ps = []
running = sorted({l.split()[-1] for l in ps if l.strip() and 'bash -c' not in l and l.split()[-1][:2].isdigit()})
ibs = jload(os.path.join(ROOT, 'archive', 'ibs_state.json'), {}); rel = jload(os.path.join(ROOT, 'archive', 'relval_state.json'), {})
t = ibs.get(day, {}); r = rel.get(day, {})
ovn_open = [(d, v) for d, v in ibs.get('overnight', {}).items() if v.get('status') == 'open']
ibs_open = t.get('status') == 'open'; mirror_open = ibs_open and t.get('side', 1) < 0
ibs_signal = t.get('status') == 'signal'
rel_open = r.get('status') == 'open'
rel_blocked = t.get('status') == 'closed' and t.get('why') in ('stop', 'lock', 'target', 'trail')
print(f"RECOVER {day} {now:%H:%M} ET | uptime {up:.0f} min" + (" -> CONTAINER RESTARTED (under 10 min)" if up is not None and up < 10 else '') if up is not None else f"RECOVER {day} {now:%H:%M} ET")
try:
    _rs = float(json.load(open(os.path.join(ROOT, 'archive', 'reserve.json'))).get('reserve', 0) or 0)
except Exception: _rs = 0.0
if _rs: print(f"  RESERVE ${_rs:,.2f} (A1.14): size, check the drawdown and the daily loss on broker value MINUS ${_rs:,.2f}; effective buying power = broker buying power - ${_rs:,.2f}. `python3 -I tools/live/reserve.py eff <total> <buying power>`.")
if wk or nt:
    print(f"  {'weekend' if wk else 'NO_TRADE day: ' + nt}: no waiters needed."); sys.exit(0)
need = []
if nowm < mins('09:30'):
    need += ['09:30'] + (['09:35'] if (ibs_signal or ovn_open) else [])
if nowm < mins('11:25'): need += slots('10:00', '11:25')
if nowm >= mins('09:30'): need += slots('11:30', '13:25')
need += ['15:55'] if rel_blocked else slots('13:35', '15:30') + ['15:55']
if ibs_open: need += ['14:00', '14:30', '15:00', '15:30']
if mirror_open: need += slots('09:40', '15:50')
need = sorted({s for s in need if mins(s) > nowm})
due = [s for s in need if mins(s) - nowm <= CAP_MIN]; later = [s for s in need if mins(s) - nowm > CAP_MIN]
miss = [s for s in due if s not in running]
print(f"  waiters running: {' '.join(running) or 'none'}")
print(f"  MISSING (start each: Bash run_in_background `bash tools/live/slot_clock.sh HH:MM`, timeout 7200000): {' '.join(miss) or 'none'}")
if later: print(f"  later (beyond the 2-hour cap, a watchdog starts them): {later[0]} ... {later[-1]} ({len(later)})")
pos = []
if ibs_open: pos.append(f"IBS-TREND {t.get('kind')} {t.get('ticker')} (needs its resting stop or OCO, B5.5)")
if rel_open: pos.append(f"RELVAL {r.get('ticker')} {r.get('shares')} sh (needs its OCO)")
for d, v in ovn_open: pos.append(f"OVERNIGHT {v.get('ticker')} from {d} (needs its GTC stop at fill x 0.90)")
try:
    import pb_pos
    for d, v in pb_pos.open_entries(): pos.append(pb_pos.text(v) + ('' if d == day else f' [record from {d}: STALE]'))
except Exception as e: pos.append(f'PULLBACK record unreadable ({e}): check the broker')
print(f"  state files say open: {'; '.join(pos) or 'nothing (expect a flat account, no orders)'}")
if up is not None and up < 10 or miss:
    print("  CHECK NOW: get_equity_positions, get_equity_orders (symbol + created_at_gte), get_advanced_orders; the account must match the line above."
          " Then run the last completed slot (slot_run.sh / relval.py signal / ibs_trend.py manage). Log the restart in RULEBOOK E6.")
