#!/usr/bin/env python3
"""Real PULLBACK order and position record (RULEBOOK B5.6, v5.2.84; governor 2026-12-22 "Do all 7", item 2). It sends no order: it prints the exact ones.
    python3 -I tools/live/pb_pos.py order TICKER SHARES LIMIT STOP TARGET ORDER_ID    right after the entry limit order is sent
    python3 -I tools/live/pb_pos.py filled FILL SHARES                                the moment it fills: prints the two GTC protective orders to place NOW
    python3 -I tools/live/pb_pos.py protected STOP_ORDER_ID OCO_ID                    both verified resting: records the seconds since the fill was seen
    python3 -I tools/live/pb_pos.py runner STOP_ORDER_ID                              the 1/3 filled and the 2/3 stop is at breakeven
    python3 -I tools/live/pb_pos.py closed REASON | cancelled REASON                  flat again, or the entry did not fill
    python3 -I tools/live/pb_pos.py status
State: archive/pb_state.json, one entry per day. recover.py and selftest.py read it, so a restart sees a PULLBACK order or position."""
import datetime as dt, json, os, subprocess, sys
from zoneinfo import ZoneInfo
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STATE = os.environ.get('PB_STATE') or os.path.join(ROOT, 'archive', 'pb_state.json'); LIVE = ('order', 'filled', 'protected', 'runner')


def load():
    try: return json.load(open(STATE))
    except Exception: return {}


def text(v):
    t = v['ticker']; w = {'order': f"entry limit order {v.get('order_id')} for {v['shares']} sh at {v['limit']}: check the fill now",
        'filled': f"{v['shares']} sh, PROTECTION NOT CONFIRMED: place it now (stop {v['stop']}, target {v['target']}, B5.5)",
        'protected': f"{v['shares']} sh at {v.get('fill')} (needs an OCO on {v['shares'] // 3} and a GTC stop on {v['shares'] - v['shares'] // 3} at {v['stop']})",
        'runner': f"runner {v['shares'] - v['shares'] // 3} sh (needs a GTC stop at breakeven {v.get('fill')})"}[v['status']]
    return f"PULLBACK {t}: {w}"


def open_entries(s=None): return [(d, v) for d, v in sorted((load() if s is None else s).items()) if v.get('status') in LIVE]


def main(a):
    now = dt.datetime.now(ZoneInfo('America/New_York')); day = now.date().isoformat(); s = load(); c = a[0] if a else 'status'
    if c == 'status':
        for d, v in open_entries(s): print(f"  {d} {text(v)}")
        if not open_entries(s): print("  no PULLBACK order or position recorded")
        return 0
    if c == 'order':
        s[day] = dict(status='order', ticker=a[1].upper(), shares=int(a[2]), limit=float(a[3]), stop=float(a[4]), target=float(a[5]), order_id=a[6], sent=now.isoformat(timespec='seconds'))
    else:
        live = open_entries(s)
        if not live: print("  ERROR: no open PULLBACK record"); return 1
        d, v = live[-1]
        if c == 'filled':
            v.update(status='filled', fill=float(a[1]), shares=int(a[2]), fill_seen=now.isoformat(timespec='seconds'))
        elif c == 'protected':
            v.update(status='protected', stop_id=a[1], oco_id=a[2] if len(a) > 2 else None); v['protect_sec'] = round((now - dt.datetime.fromisoformat(v['fill_seen'])).total_seconds())
        elif c == 'runner': v.update(status='runner', stop_id=a[1])
        elif c in ('closed', 'cancelled'): v.update(status=c, why=' '.join(a[1:]))
        else: print(__doc__); return 1
    json.dump(s, open(STATE, 'w'), indent=1, sort_keys=True)
    if c == 'filled':
        n = v['shares']; k = n // 3; t = v['ticker']; print("  PLACE NOW, both in one step, both time_in_force=gtc, market_hours=regular_hours (target: resting within 15 s of the fill):")
        if k: print(f"    1. place_equity_order {t} sell stop_market quantity={n - k} stop_price={v['stop']} gtc\n    2. place_advanced_order {t} sell quantity={k} take_profit_limit_price={v['target']} stop_loss_stop_price={v['stop']} gtc")
        else: print(f"    1. place_advanced_order {t} sell quantity={n} take_profit_limit_price={v['target']} stop_loss_stop_price={v['stop']} gtc (under 3 shares: one OCO, no runner)")
    elif c == 'protected': print(f"  protected {v['protect_sec']} s after the fill was seen" + (' - OVER 15 s: report it' if v['protect_sec'] > 15 else ''))
    else: print(f"  recorded: {c}")
    sys.stdout.flush()
    if not os.environ.get('PB_STATE'):      # the local commit is instant; the next slot run pushes it, so no push delays the stops
        for cmd in (['add', STATE], ['commit', '-qm', f'PULLBACK state: {c}', '--', STATE]): subprocess.run(['git', '-C', ROOT] + cmd, capture_output=True, timeout=30)
    return 0


if __name__ == '__main__': sys.exit(main(sys.argv[1:]))
