"""Risk cap per trade, % of the account to the leg stop (RULEBOOK B4.1, v5.2.84).
Governor 2026-12-22, "Do all 7", item 3 (a named written override of the change freeze D3.6): "Cut risk on MIRROR, DIP, IBS-LONG and RELVAL from 3% to 1.5%
until each has 10 live trades." Each system is counted alone, over all its live trades in archive/live_trades.csv before the day; at 10 it returns to 3% by itself.
PULLBACK (3%, buying power decides) and OVERNIGHT (50% of cash) are not touched. Days before REDUCED_FROM keep 3%, so replays do not change.
    python3 -I tools/live/risk_cap.py      prints today's caps"""
import csv, os
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TRADES = os.path.join(ROOT, 'archive', 'live_trades.csv')
FULL, REDUCED, MIN_TRADES, REDUCED_FROM = 3.0, 1.5, 10, '2026-12-22'
SYSTEMS = ('IBS-LONG', 'MIRROR', 'DIP', 'RELVAL'); KIND = {'long': 'IBS-LONG', 'mirror': 'MIRROR', 'dip': 'DIP'}


def count(system, day):
    """Live trades of the system before `day`. An unreadable file counts as 0: the smaller size."""
    try: return sum(r['system'].strip().upper() == system and r['date'] < day for r in csv.DictReader(open(TRADES)))
    except Exception: return 0


def cap(system, day):
    system = KIND.get(system, system)
    if system not in SYSTEMS or day < REDUCED_FROM: return FULL
    return REDUCED if count(system, day) < MIN_TRADES else FULL


def note(system, day):
    system = KIND.get(system, system); c = cap(system, day)
    return f"v5.2.84 risk cap {c:g}%" + (f", {count(system, day)} of {MIN_TRADES} live trades" if c == REDUCED else '')


if __name__ == '__main__':
    import datetime as dt
    from zoneinfo import ZoneInfo
    d = dt.datetime.now(ZoneInfo('America/New_York')).date().isoformat()
    for s in SYSTEMS: print(f"  {s:<9} {note(s, d)}")
