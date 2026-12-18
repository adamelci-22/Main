#!/usr/bin/env python3
"""RULEBOOK A1.14 withdrawal reserve (v5.2.83). Money the governor is withdrawing but that has not yet left the broker account.
Every control (sizing B4.1, daily loss limit A1.2, floor A1.4, drawdown stop A1.13, health) runs on EFFECTIVE values = broker value minus the reserve.
State: archive/reserve.json {"reserve": dollars}
    python3 tools/live/reserve.py show
    python3 tools/live/reserve.py eff TOTAL_VALUE BUYING_POWER   # prints effective total value and effective buying power (use these in every rule)
    python3 tools/live/reserve.py set AMOUNT                    # governor only: new reserve (also runs hwm.py deposit for the change)
    python3 tools/live/reserve.py release                       # after the transfer left the account: reserve back to 0 (the high was already lowered by `set`/the first deposit, so no second hwm change)
    python3 tools/live/reserve.py cancel                        # governor only: the withdrawal is off; reserve back to 0 and the high restored (hwm.py deposit +reserve)"""
import json, os, subprocess, sys
from datetime import datetime
from zoneinfo import ZoneInfo
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
F = os.path.join(ROOT, 'archive', 'reserve.json')


def load():
    try: return json.load(open(F))
    except Exception: return {'reserve': 0.0, 'events': []}


def save(s): json.dump(s, open(F, 'w'), indent=1); open(F, 'a').write('\n')


def reserve(): return float(load().get('reserve', 0.0) or 0.0)


def now(): return datetime.now(ZoneInfo('America/New_York')).strftime('%Y-%m-%d %H:%M ET')


def hwm(*a): return subprocess.call([sys.executable, '-I', os.path.join(ROOT, 'tools', 'live', 'hwm.py'), *a])


if __name__ == '__main__':
    c = sys.argv[1] if len(sys.argv) > 1 else 'show'; s = load(); r = float(s.get('reserve', 0) or 0)
    if c == 'eff':
        v, b = float(sys.argv[2]), float(sys.argv[3])
        print(f"reserve ${r:,.2f}: effective total value ${v - r:,.2f}, effective buying power ${max(0.0, b - r):,.2f}")
    elif c == 'set':
        a = float(sys.argv[2]); d = a - r; s['reserve'] = a; s.setdefault('events', []).append(f"{now()} reserve set to ${a:,.2f}"); save(s)
        if d: hwm('deposit', f"{-d:.2f}")
        print(f"reserve ${a:,.2f}")
    elif c == 'release':
        s['reserve'] = 0.0; s.setdefault('events', []).append(f"{now()} released ${r:,.2f}: the transfer left the account"); save(s); print(f"reserve released (was ${r:,.2f}); broker value is now the effective value")
    elif c == 'cancel':
        s['reserve'] = 0.0; s.setdefault('events', []).append(f"{now()} cancelled ${r:,.2f}: withdrawal off"); save(s)
        if r: hwm('deposit', f"{r:.2f}")
        print(f"reserve cancelled (was ${r:,.2f}); high restored")
    else:
        print(f"reserve ${r:,.2f}" + (f": every control runs on broker value minus ${r:,.2f} (A1.14)" if r else ": none"))
