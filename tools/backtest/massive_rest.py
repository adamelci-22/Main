#!/usr/bin/env python3
"""Massive (Polygon) REST -> 5-minute regular-hours bars in bt_5m.json.gz format (split-adjusted, UTC bar-start 'HH:MM').
    /usr/bin/python3 -I tools/backtest/massive_rest.py OUT.json.gz START END SYM [SYM ...]      # key from env MASSIVE_API_KEY (never printed)
Starter plan reaches back about 5 years; older requests return 403 NOT_AUTHORIZED. Data stay out of the repo."""
import collections, gzip, json, os, sys, time, urllib.error, urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
K = os.environ['MASSIVE_API_KEY']; ET = ZoneInfo('America/New_York')


def get(url):
    """429 = the plan's requests-per-minute limit (seen 2026-12-02): wait 20 s and retry, up to about 10 minutes. Other failures: 5 tries."""
    tries = 0; waits = 0
    while tries < 5 and waits < 30:
        try: return json.loads(urllib.request.urlopen(url + ('&' if '?' in url else '?') + 'apiKey=' + K, timeout=60).read())
        except urllib.error.HTTPError as e:
            if e.code == 429: waits += 1; time.sleep(20); continue
            return {'status': 'ERR', 'code': e.code}
        except Exception: time.sleep(2 ** tries); tries += 1
    return {'status': 'ERR', 'code': -2 if waits >= 30 else -1}


def bars(sym, a, b):
    """One request per half-year (a long single request is cut off by the proxy: seen 2026-12-01, 24 of 31 symbols failed)."""
    from datetime import date, timedelta
    out = collections.defaultdict(list); lo, hi = date.fromisoformat(a), date.fromisoformat(b)
    while lo <= hi:
        end = min(hi, (lo.replace(day=1) + timedelta(days=185)).replace(day=1) - timedelta(days=1))
        part, st = bars_one(sym, lo.isoformat(), end.isoformat())
        if st.get('status') != 'OK': return out, st
        for d, v in part.items(): out[d].extend(v)
        lo = end + timedelta(days=1)
    return out, {'status': 'OK'}


def bars_one(sym, a, b):
    out = collections.defaultdict(list); url = f"https://api.massive.com/v2/aggs/ticker/{sym}/range/5/minute/{a}/{b}?adjusted=true&sort=asc&limit=50000"
    while url:
        j = get(url)
        if j.get('status') not in ('OK', 'DELAYED'): return out, j
        for r in j.get('results', []):
            t = datetime.fromtimestamp(r['t'] / 1000, timezone.utc); e = t.astimezone(ET)
            if e.weekday() > 4 or not (570 <= e.hour * 60 + e.minute < 960): continue
            out[e.strftime('%Y-%m-%d')].append([t.strftime('%H:%M'), r['o'], r['h'], r['l'], r['c'], r['v']])
        url = j.get('next_url') if j.get('results') else None      # follow every page until one comes back empty (a page is cut short of the limit: stopping at it lost months, 2026-12-02)
    return out, {'status': 'OK'}


if __name__ == '__main__':
    out_path, a, b, *syms = sys.argv[1:]; res = {}
    for s in syms:
        d, st = bars(s, a, b)
        if st.get('status') != 'OK': print(f"{s}: {st}", flush=True); continue
        res[s] = dict(d); print(f"{s}: {len(d)} days, {sum(len(v) for v in d.values())} bars, {min(d) if d else '-'}..{max(d) if d else '-'}", flush=True)
        json.dump(res, gzip.open(out_path, 'wt'))      # after every symbol: a restart keeps what is done
