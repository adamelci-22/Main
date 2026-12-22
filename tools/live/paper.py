#!/usr/bin/env python3
"""Signal and model engine for the fade + pullback systems (RULEBOOK Part B, v5.0). No orders are ever placed by this tool;
with --live it prints the real-order instructions that RULEBOOK B5 carries out.

Usage at a checkpoint (after saving today's + the prior session's 5-minute bars with get_equity_historicals):
    python3 tools/live/paper.py --now 10:35 DUMP [DUMP ...]            # status: what the paper account holds / did today
    python3 tools/live/paper.py --live --now 10:35 DUMP [DUMP ...]     # live checkpoint: status + LIVE ACTIONS (RULEBOOK C1)
    python3 tools/live/paper.py --now 13:30 --close DUMP [DUMP ...]    # 13:30 close: append today's trades to archive/paper_trades.csv
    python3 tools/live/paper.py --build-rvol --day YYYY-MM-DD --now 09:00 DUMP   # 9:00: RVOL baseline (RULEBOOK C3)
Symbols needed in the dumps (two calls, max 10 symbols each; v5.2.14):
    QQQ SOXX IWM XLK XBI XLF TQQQ SQQQ SOXL SOXS
    TNA TZA TECL TECS LABU LABD FAS FAZ UVXY
Range: from the prior trading day's 9:30 ET to now, interval 5minute.

Everything is recomputed from the bars on every run (deterministic, no intraday state), exactly as tools/backtest computes it:
  FADE (tools/backtest/retest.py fade + fade_combo.py exit) and PULLBACK (tools/backtest/pb_final.py), one shared paper account.
Only COMPLETED 5-minute bars are used: at --now HH:MM the last bar used is the one that ended at HH:MM.
"""
import argparse, csv, glob, json, math, os, statistics as st, sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo('America/New_York')
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))
LOG = os.path.join(ROOT, 'archive', 'paper_trades.csv')
STATE = os.path.join(ROOT, 'archive', 'paper_state.json')

FADE_ROWS = {'QQQ': ('TQQQ', 'SQQQ', 3, 3), 'SOXX': ('SOXL', 'SOXS', 3, 3), 'IWM': ('TNA', 'TZA', 3, 3), 'XLK': ('TECL', 'TECS', 3, 3),
             'XBI': ('LABU', 'LABD', 3, 3), 'XLF': ('FAS', 'FAZ', 3, 3)}     # proxy: (bull leg, inverse leg, bull leverage, inverse leverage)
PB_LIST = ['SOXS', 'LABD', 'TECS', 'UVXY', 'NVDQ', 'NVD', 'MSFU', 'SSG', 'TECL']     # tie order for same-bar pullback triggers (v5.2.21: + NVDQ NVD MSFU SSG; v5.2.70: + TECL)
PB_LATE_FROM, PB_FIRST_K = '2026-12-01', 12   # v5.2.72 (governor 2026-11-30 "Do it"): PULLBACK entries from the 10:30 bar (k >= 12), not 10:10
PB_QQQ_FROM, PB_QQQ_MIN = '2026-12-02', -2.0   # v5.2.74 (governor 2026-12-01 "Skip pullback after qqq down 2%+"): no PULLBACK entry on a day after QQQ fell more than 2%
PB_QQQ_MAX, PB_QQQ_MAX_OLD, PB_MAX_FROM = 1.5, 1.0, '2026-12-03'   # v5.2.75 ("Ok go 1"): limit 1%; v5.2.82 (governor 2026-12-02 "Let's do 1.5% + push it"): no PULLBACK entry on a day after QQQ rose more than 1.5%, from Thu 2026-12-03
_PBQ = {}


def qqq_prior_ret(day):
    """QQQ's prior-session return in % (prior close / the close before it), from archive/ibs_daily.json (the 8:41 `ibs_trend.py signal` keeps it). None if missing."""
    if day in _PBQ: return _PBQ[day]
    try:
        q = json.load(open(os.path.join(ROOT, 'archive', 'ibs_daily.json'))).get('QQQ', {}); ds_ = sorted(d for d in q if d < day)
        import datetime as _dt
        d0 = _dt.date.fromisoformat(day) - _dt.timedelta(days=1)
        while d0.weekday() >= 5 or d0.isoformat() in NO_TRADE: d0 -= _dt.timedelta(days=1)
        fresh = len(ds_) >= 2 and ds_[-1] == d0.isoformat()   # v5.2.74: the newest row must be the prior trading day, else None (filter off, WARNING printed)
        r = (q[ds_[-1]][2] / q[ds_[-2]][2] - 1) * 100 if fresh else None
    except Exception: r = None
    _PBQ[day] = r; return r


PB_ADD_FROM = {'TECL': '2026-11-25'}   # v5.2.70 (governor 2026-11-24 "Do these"): TECL trades from this day; replays without a day leave it out
SELL_BY = 47            # bar index of the 13:25-13:30 bar; positions are sold at its close (13:30)
REAL_FREE = False       # --real-free: list LIVE signals even while the MODEL's own position is open (the governor closed the real one by hand; RULEBOOK A3/B4.2)
FLOOR_TARGET = True     # pullback take-profit = morning high rounded down to the cent; main() turns it off for days before FLOOR_FROM
FLOOR_FROM = '2026-10-19'   # RULEBOOK v5.1 effective date (2026-10-16's real LABD order was placed at the rounded-up 8.87)
LOCKOUT_LOSSES = 5      # 5 losing trades in a row -> no new entries until the governor clears it (RULEBOOK A1)
RISK = 0.03
FADE_COST = 0.06        # % round trip on the leg
PB_IN, PB_OUT = 0.0001, 0.0003
# RULEBOOK A1.10: no entries on early-close days or market holidays (NYSE). Extend each year from nyse.com/markets/hours-calendars.
NO_TRADE = {'2026-11-26': 'Thanksgiving (closed)', '2026-11-27': 'early close 13:00', '2026-12-24': 'early close 13:00', '2026-12-25': 'Christmas (closed)',
            # 2027 (NYSE hours-calendars page, checked 2026-10-24; the page shows only Fri 2027-11-26 as an early close, re-check it in December 2026)
            '2027-01-01': "New Year's Day (closed)", '2027-01-18': 'MLK Day (closed)', '2027-02-15': "Washington's Birthday (closed)", '2027-03-26': 'Good Friday (closed)',
            '2027-05-31': 'Memorial Day (closed)', '2027-06-18': 'Juneteenth observed (closed)', '2027-07-05': 'Independence Day observed (closed)',
            '2027-09-06': 'Labor Day (closed)', '2027-11-25': 'Thanksgiving (closed)', '2027-11-26': 'early close 13:00', '2027-12-24': 'Christmas observed (closed)'}
CALENDAR_THROUGH = '2027-12-31'
EXPECTED = ['QQQ', 'SOXX', 'IWM', 'XLK', 'XBI', 'XLF', 'TQQQ', 'SQQQ', 'SOXL', 'SOXS', 'TNA', 'TZA', 'TECL', 'TECS', 'LABU', 'LABD',
            'FAS', 'FAZ', 'UVXY', 'NVDQ', 'NVD', 'MSFU', 'SSG']      # the three C1.2 fetch groups (v5.2.21)
SKIP = set()            # --skip: proxies/legs barred from REAL entries today (RULEBOOK A1.9 earnings); the model is unchanged
# A1.9 earnings skip (v5.2.21): single-stock funds are barred from REAL entries on the session after their company reports (pm reports -> next day).
# Dates from get_earnings_results, checked 2026-10-28; refresh each quarter (C3 at 9:00 confirms). The model is unchanged.
EARNINGS_SKIP = {'2026-10-29': ['MSFU'],              # MSFT reports 2026-10-28 pm
                 '2026-11-18': ['NVD', 'NVDQ'],       # NVDA reports 2026-11-17 pm
                 '2027-01-28': ['MSFU'],              # MSFT 2027-01-27 pm (tentative)
                 '2027-02-25': ['NVD', 'NVDQ']}       # NVDA 2027-02-24 pm (tentative)


def t2k(hhmm):
    h, m = map(int, hhmm.split(':')); return (h * 60 + m - 570) // 5


def k2t(k):
    n = 570 + 5 * k; return f"{n // 60}:{n % 60:02d}"


# ------------------------------------------------------------------ data
def load(paths):
    raw = {}
    for f in paths:
        res = json.load(open(f))['data']['results']
        for r in res:
            if r.get('interval') != '5minute': continue
            for b in r['bars']:
                if b.get('interpolated') or not b['volume']: continue
                t = datetime.fromisoformat(b['begins_at'].replace('Z', '+00:00')).astimezone(ET)
                if not (570 <= t.hour * 60 + t.minute < 960): continue
                raw.setdefault(r['symbol'], {}).setdefault(t.date().isoformat(), {})[t.hour * 60 + t.minute] = (
                    float(b['open_price']), float(b['high_price']), float(b['low_price']), float(b['close_price']), b['volume'])
    return raw


def grid(day_bars, nbars):
    out, prev = [], None
    for k in range(nbars):
        b = day_bars.get(570 + 5 * k)
        if b: prev = b[3]; out.append(b)
        elif prev is not None: out.append((prev, prev, prev, prev, 0))
        else: out.append(None)
    first = next((b for b in out if b), None)
    if first is None: return None
    return [b if b else (first[0],) * 4 + (0,) for b in out]


def ema(vals, n):
    k = 2 / (n + 1); out = []; e = None
    for v in vals:
        e = v if e is None else e + k * (v - e); out.append(e)
    return out


def atr(b, j, n=14):
    trs = [max(b[i][1] - b[i][2], abs(b[i][1] - b[i - 1][3]), abs(b[i][2] - b[i - 1][3])) for i in range(max(1, j - n + 1), j + 1)]
    return st.mean(trs) if trs else 0.0


def mirror(b):
    p0 = b[0][0]
    return [(2 * p0 - o, 2 * p0 - l, 2 * p0 - h, 2 * p0 - c, v) for (o, h, l, c, v) in b], p0


# ------------------------------------------------------------------ FADE
def fade(b, K):
    """b = proxy bars (completed bars 0..K-1). Returns a trade dict (possibly still open) or None."""
    if K < 8: return None
    H, L = max(x[1] for x in b[:6]), min(x[2] for x in b[:6])
    for j in range(6, min(9, K)):
        cl = b[j][3]; bside = 1 if cl > H else -1 if cl < L else 0
        if not bside: continue
        bb, p0 = (b, None) if bside > 0 else mirror(b)
        to_m = (lambda x: x) if bside > 0 else (lambda x, p0=p0: 2 * p0 - x)
        E = to_m(H if bside > 0 else L)
        for i in range(j + 1, min(j + 13, 76)):
            if i >= K: return dict(status='watching', note=f'break {"up" if bside > 0 else "down"} at {k2t(j)}, waiting for a retest')
            o, h, l, cc, v = bb[i]
            if l <= E * (1 + RETEST_TOL / 100):
                if i - j < X_MINWAIT: return None                 # idea switch: a retest sooner than this many bars after the break is skipped
                if cc < E:
                    side = -bside
                    stop_real = to_m(max(bb[q][1] for q in range(j, i + 1)))
                    if FLOOR_ON:                                          # v5.2.45 (B2.4): stop at least FADE_STOP_FLOOR % from the entry
                        e_ref = b[i + 1][0] if i + 1 < K else b[i][3]     # live signal: the retest close (the price the order is judged at)
                        if (e_ref - stop_real) * side < e_ref * FADE_STOP_FLOOR / 100: stop_real = e_ref - side * e_ref * FADE_STOP_FLOOR / 100
                    if i + 1 >= K:
                        return dict(status='signal', side=side, k=i + 1, stop=stop_real,
                                    note=f'failed retest at {k2t(i)}: paper-buy the {"bull" if side > 0 else "inverse"} leg at the {k2t(i + 1)} open (this checkpoint)')
                    return fade_manage(b, K, i + 1, side, b[i + 1][0], stop_real)
                return None
        return None
    return None


def fade_manage(raw, K, k, side, e_real, stop_real, R=None, frac=None):
    R = TARGET_R if R is None else R; frac = TAKE_FRAC if frac is None else frac
    b, p0 = (raw, None) if side > 0 else mirror(raw)
    to_m = (lambda x: x) if side > 0 else (lambda x, p0=p0: 2 * p0 - x)
    entry, stop = to_m(e_real), to_m(stop_real)
    if entry <= stop or k >= SELL_BY: return None
    r = entry - stop; T = entry + R * r
    gross = 0.0; rem = 1.0; hit = False; hic = entry; events = []; bestc = 0.0
    end = min(SELL_BY, K - 1); closed = False; xbar = None; why = None; cut = False; adv = 0; chop = False; ptp = False
    for j in range(k, end + 1):
        o, h, l, c, v = b[j]
        if cut:                                               # v5.2.19 early cut: sell everything at this bar's open
            gross += rem * (o - entry); events.append((k2t(j), 'early cut (15 min, close <= -0.5R)', to_m(o), rem)); rem = 0
            closed = True; xbar = j; why = 'early cut'; break
        if l <= stop:
            px = min(stop, o); gross += rem * (px - entry); events.append((k2t(j), 'stop' if not hit else 'ratchet stop', to_m(px), rem)); rem = 0
            closed = True; xbar = j; why = 'stop' if not hit else 'ratchet stop'; break
        if X_CHOP and chop and not ptp and h >= entry + X_CHOP[1] * r:      # idea switch: a choppy trade sells half at the lower target
            px = max(entry + X_CHOP[1] * r, o); gross += 0.5 * (px - entry); rem -= 0.5; ptp = True; stop = max(stop, entry)
            events.append((k2t(j), f'chop: take 1/2 at {X_CHOP[1]:g}R', to_m(px), 0.5))
        if not hit and h >= T:
            px = max(T, o); gross += frac * (px - entry); rem -= frac; hit = True; stop = max(stop, entry)
            events.append((k2t(j), f'take profit {frac_txt()} at {R:g}R', to_m(px), frac))
        bestc = max(bestc, (c - entry) / r)
        if X_CHOP and j - k + 1 <= 6:
            adv += c < entry
            if j - k + 1 == 6 and adv >= X_CHOP[0]: chop = True
        if FROZEN_ON and bestc >= 1.0:                        # v5.2.18: frozen 1R trail on closes, capped at +0.75R
            ns = entry + min(0.75, bestc - 1.0) * r
            if ns > stop: stop = ns; events.append((k2t(j), 'frozen-trail stop raised', to_m(ns), rem))
        if LOCKCUT_ON and bestc >= LOCK_TRIG:                 # v5.2.19 (B): first 5-min close at +0.5R -> stop at least +0.15R
            ns = entry + LOCK_LVL * r
            if ns > stop: stop = ns; events.append((k2t(j), 'lock stop raised to +0.15R', to_m(ns), rem))
        if LOCKCUT_ON and j - k + 1 == CUT_BARS and (c - entry) / r <= CUT_R and j < SELL_BY:   # v5.2.19 (C): 15 min after entry, close <= -0.5R
            cut = True
        hic = max(hic, c)
        if hit and j < SELL_BY: stop = max(stop, hic - CHAND_ATR * atr(b, j))
    if not closed and K - 1 >= SELL_BY:
        px = b[SELL_BY][3]; gross += rem * (px - entry); events.append(('13:30', 'time exit', to_m(px), rem)); rem = 0
        closed = True; xbar = SELL_BY; why = 'time'
    # runner level the real account uses if ITS 1/3 take-profit filled before the model's (B5.4): breakeven, then the chandelier
    chand = max(entry, hic - CHAND_ATR * atr(b, end)) if end >= k else entry
    return dict(status='closed' if closed else 'open', cut_now=cut and not closed, side=side, k=k, xbar=xbar, why=why, entry=e_real, stop0=stop_real,
                stop_now=to_m(stop), chand_if_done=to_m(chand), target=to_m(T), gross=gross, rem=rem, events=events, risk_pct=r / e_real * 100)


# ------------------------------------------------------------------ PULLBACK
def pullback(b, prev, K):
    """b = leg bars (completed 0..K-1), prev = prior session's bars. Returns a trade dict or None."""
    ser = [x[3] for x in prev] + [x[3] for x in b[:K]]
    e9 = ema(ser, 9)[len(prev):]; e20 = ema(ser, 20)[len(prev):]
    bh = max(x[1] for x in b[:3])
    for j in range(8, min(41, K)):
        if not (e9[j] > e20[j] and b[j][3] > e9[j]): continue
        for n in (2, 3, 4, 5):
            ps = range(j - n, j)
            if ps[0] < 4: continue
            if not all(b[i][3] < b[i][0] or b[i][1] < b[i - 1][1] for i in ps): continue
            if b[j][3] <= b[j - 1][1]: continue
            low = min(b[i][2] for i in ps)
            if not (e20[j - 1] * 0.995 <= low <= e9[j - 1] * 1.001): continue
            pre = j - n
            if not any(b[i][3] > bh and b[i][4] > PB_VOL * st.mean(b[q][4] for q in range(max(0, i - 6), i)) for i in range(3, pre)): continue
            hod = max(b[i][1] for i in range(0, pre)); stop = low * (1 - PB_BUF / 100); lim = b[j][3]
            if FLOOR_TARGET: hod = math.floor(hod * 100 + 1e-9) / 100      # the real take-profit limit: morning high rounded DOWN to the cent (RULEBOOK B3.9)
            if j + 1 >= K:
                if hod <= lim or lim <= stop or (lim - stop) / lim * 100 < PB_MIN_STOP: continue
                if (hod - lim) < 0.75 * (lim - stop) or (hod - lim) / lim * 100 < 0.25 or hod - stop < 0.10: continue
                return dict(status='signal', k=j + 1, limit=lim, stop=stop, target=round(hod - X_PBTPOFF / 100, 2),
                            note=f'trigger at {k2t(j)}: limit buy {lim:.2f}, valid for the {k2t(j + 1)} bar only')
            if b[j + 1][2] > lim: continue
            entry = min(b[j + 1][0], lim); ref = lim if X_PBSIG else entry     # idea switch: judge the setup at the signal (limit) price, as the live order is
            if hod <= ref or ref <= stop or (ref - stop) / ref * 100 < PB_MIN_STOP: continue
            if (hod - ref) < 0.75 * (ref - stop) or (hod - ref) / ref * 100 < 0.25: continue
            if hod - stop < 0.10: continue
            return pb_manage(b, K, j + 1, entry, stop, round(hod - X_PBTPOFF / 100, 2), e20)     # idea switch: the sell limit a few cents below the high (the skip rules still use the high)
    return None


def pb_manage(b, K, k, entry, stop, T, e20=None):
    if k > SELL_BY: return None
    if RUNNER_ON and e20 is not None: return pb_manage_runner(b, K, k, entry, stop, T, e20)
    end = min(SELL_BY, K - 1); gross = 0.0; cost = PB_IN * entry; closed = False; xbar = None; why = None; ev = []
    for j in range(k, end + 1):
        o, h, l, c, v = b[j]
        if l <= stop:
            px = min(stop, o); gross = px - entry; cost += PB_OUT * px; closed = True; xbar = j; why = 'stop'; ev.append((k2t(j), 'stop', px)); break
        if h >= T:
            px = max(T, o); gross = px - entry; cost += PB_OUT * px; closed = True; xbar = j; why = 'target'; ev.append((k2t(j), 'take profit 100%', px)); break
    if not closed and K - 1 >= SELL_BY:
        px = b[SELL_BY][3]; gross = px - entry; cost += PB_OUT * px; closed = True; xbar = SELL_BY; why = 'time'; ev.append(('13:30', 'time exit', px))
    return dict(status='closed' if closed else 'open', k=k, xbar=xbar, why=why, entry=entry, stop0=stop, target=T,
                gross=gross - cost if closed else None, events=ev, risk_pct=(entry - stop) / entry * 100)


def pb_manage_runner(b, K, k, entry, stop, T, e20):
    """RULEBOOK v5.2.46 (B3.9, governor 2026-11-12 "push the pull back runner"): sell 1/3 at the morning high; the other 2/3 goes to
    breakeven and is sold at the next checkpoint after a 5-minute close below the leg's 20-EMA, or at the stop, or at 13:30.
    Same order of checks as tools/backtest/pb_exit_screen.manage(frac=1/3, run=('ema', 20))."""
    end = min(SELL_BY, K - 1); stop0 = stop; rem = 1.0; gross = 0.0; out_px = 0.0; hit = False; out = False
    closed = False; xbar = None; why = None; ev = []; R = entry - stop0; bestc = entry; give = False
    for j in range(k, end + 1):
        o, h, l, c, v = b[j]
        if out:
            gross += rem * (o - entry); out_px += rem * o
            ev.append((k2t(j), 'runner exit (gave back 40% of the gain after 3R)' if give else 'runner exit (close under the 20-EMA)', o, rem)); rem = 0
            closed = True; xbar = j; why = 'runner giveback' if give else 'runner ema'; break
        if l <= stop:
            px = min(stop, o); gross += rem * (px - entry); out_px += rem * px; ev.append((k2t(j), 'stop' if not hit else 'runner stop (breakeven)', px, rem)); rem = 0
            closed = True; xbar = j; why = 'stop' if not hit else 'runner be'; break
        if not hit and h >= T:
            px = max(T, o); q = 1 / 3; gross += q * (px - entry); out_px += q * px; rem -= q; hit = True; stop = max(stop, entry)
            ev.append((k2t(j), 'take profit 1/3 at the morning high', px, q))
        bestc = max(bestc, c)
        if hit and j < SELL_BY and c < e20[j]: out = True
        # v5.2.61 (governor 2026-11-17 "Add 3r give back rule just to increase peace of mind"): once the best 5-minute close is 3R or more above entry,
        # a close that gives back 40% of that open gain sells the runner at the next open (study.pb_fade_exit: +0.2 points a year, neutral)
        if GIVEBACK_ON and hit and j < SELL_BY and not out and R > 0 and (bestc - entry) / R >= GIVE_M and c < entry + (1 - GIVE_F) * (bestc - entry): out = True; give = True
    if not closed and K - 1 >= SELL_BY:
        px = b[SELL_BY][3]; gross += rem * (px - entry); out_px += rem * px; ev.append(('13:30', 'time exit', px, rem)); rem = 0
        closed = True; xbar = SELL_BY; why = 'time' if not hit else 'runner time'
    cost = PB_IN * entry + PB_OUT * out_px
    return dict(status='closed' if closed else 'open', k=k, xbar=xbar, why=why, entry=entry, stop0=stop0, target=T, stop_now=stop, hit=hit, rem=rem,
                runner_exit_now=out and not closed, giveback=give, best_close=bestc, give_level=(entry + (1 - GIVE_F) * (bestc - entry)) if R > 0 and (bestc - entry) / R >= GIVE_M else None,
                ema20=e20[end] if end >= k else None,
                gross=gross - cost if closed else None, events=ev, risk_pct=(entry - stop0) / entry * 100)


# ------------------------------------------------------------------ day simulation (one shared paper account)
PB_PROXY = {'SOXS': 'SOXX', 'TECS': 'XLK', 'TECL': 'XLK', 'NVD': 'NVDA', 'NVDQ': 'NVDQ', 'MSFU': 'MSFU', 'SSG': 'SSG'}     # proxy RVOL used only to break same-bar ties


def rvol(today, base, p, k):
    """Proxy RVOL at bar k: today's cumulative volume through bar k-1 / the 20-session average of the same (tie-break only)."""
    if not base or p not in base or p not in today or not base[p][k]: return 0.0
    return sum(b[4] for b in today[p][:k]) / base[p][k]


FADE_OFF_FROM = '2026-11-19'   # RULEBOOK v5.2.63 (governor 2026-11-19: "Yes cut it"): FADE removed from live trading; no FADE entries from this date
FADE_NO_FRIDAY_FROM = '2026-10-28'   # RULEBOOK v5.2.17 (A1.10): no FADE entries on Fridays from this date; PULLBACK still trades Fridays
FROZEN_FROM = '2026-10-28'   # RULEBOOK v5.2.18 (B2): before 2R the FADE stop is frozen at -1R until a 5-min close at +1R, then trails 1R behind the best close, capped at +0.75R
FROZEN_OFF_FROM = '2026-10-28'   # RULEBOOK v5.2.22: frozen trail REMOVED by the governor before it ever ran live (on only for days in [FROZEN_FROM, FROZEN_OFF_FROM), i.e. never)
FROZEN_ON = False            # set per day by simulate(); backtest replays (no day passed) keep the pre-v5.2.18 exits
LOCKCUT_FROM = '2026-10-28'  # RULEBOOK v5.2.19 (B2): a 5-min close at +0.5R puts the FADE stop at +0.15R; 15 min after entry a close at -0.5R or worse sells everything at the next checkpoint
LOCKCUT_ON = False           # set per day by simulate(); backtest replays (no day passed) keep the pre-v5.2.19 exits
LOCK_TRIG, LOCK_LVL, CUT_BARS, CUT_R = 0.5, 0.15, 3, -0.5
FLOOR_FROM = '2026-11-12'    # RULEBOOK v5.2.45 (B2.4): FADE stop at least FADE_STOP_FLOOR % of the proxy from the entry (governor 2026-11-12)
FADE_STOP_FLOOR = 0.5; FLOOR_ON = False   # FLOOR_ON set per day by simulate(); backtest replays (no day passed) keep the pre-v5.2.45 stop
RUNNER_FROM = '2026-11-12'   # RULEBOOK v5.2.46 (B3.9): PULLBACK 1/3 at the morning high, 2/3 runner (breakeven, 20-EMA close exit) (governor 2026-11-12)
RUNNER_ON = False            # set per day by simulate(); backtest replays (no day passed) keep the 100%-at-the-high exit
GIVEBACK_FROM, GIVE_M, GIVE_F = '2026-11-18', 3.0, 0.40   # RULEBOOK v5.2.61 (B3.9): runner also sold on a close that gives back 40% of the gain once 3R up
GIVEBACK_ON = False          # set per day by simulate()
RETEST_TOL, PB_VOL = 0.10, 1.5       # FADE retest tolerance in % (B2.3); PULLBACK breakout volume multiple (B3.2)
TARGET_R, TAKE_FRAC, CHAND_ATR = 2.0, 1 / 3, 2.0   # FADE take-profit R, share sold there (B2.5), chandelier ATR multiple (B5.4)
SIZE_CAP = 1.0                       # largest position as a share of total account value (a percentage, never dollars); 1.0 = the model's existing cap at 100% of equity
PB_BUF, PB_MIN_STOP = 0.05, 0.75     # PULLBACK stop buffer below the dip low, % (B3.7); minimum stop distance, % (B3.7)

# RULEBOOK D4 (draft): the five tunables the self-improvement loop may change. Defaults equal the constants above, so with no tunables.json
# (or with only the baseline version in it) every result is identical to v5.2.28. improve.py counterfactual runs set OVERRIDE.
TUNABLE_FILE = os.path.join(HERE, 'tunables.json')
TUNABLE_DEFAULTS = {'fade.retest_tol_pct': 0.10, 'fade.lock_trigger_r': 0.5, 'fade.lock_level_r': 0.15, 'fade.cut_r': -0.5, 'pb.vol_mult': 1.5,
                    'fade.target_r': 2.0, 'fade.take_frac': 1 / 3, 'fade.chandelier_atr': 2.0, 'pb.stop_buffer_pct': 0.05, 'pb.min_stop_pct': 0.75, 'risk.pct': 3.0, 'size.cap_pct': 100.0}
# idea switches (RULEBOOK D4, shadow candidates only; every default is neutral = the version in force). Structural ideas are never promoted by the loop (D3 rule change).
TUNABLE_DEFAULTS.update({'x.drop_fade': [], 'x.drop_pb': [], 'x.fade_last_bar': 99, 'x.pb_last_bar': 99, 'x.fade_min_wait': 1, 'x.chop': None, 'x.one_loss_day': False, 'x.add_fade': [], 'x.add_pb': [], 'x.fade_max_trend': None, 'x.pb_tp_cents_below': 0, 'x.pb_judge_at_signal': False, 'x.sys_loss_block': False})
X_DROP_FADE, X_DROP_PB, X_FADE_LAST, X_PB_LAST, X_MINWAIT, X_CHOP, X_ONELOSS = (), (), 99, 99, 1, None, False
X_SYSLOSS = False                       # v5.2.41 rule (tunables v4): a system that closed a losing trade today takes no further entry today (FADE and PULLBACK counted separately)
X_PBSIG = False                         # idea switch: PULLBACK skip rules judged at the limit price, not the repriced fill (False = off)
X_PBTPOFF = 0                           # idea switch: PULLBACK take-profit this many cents below the floored morning high (0 = off)
X_MAXTREND = None                       # idea switch: skip a FADE when the proxy already moved this many % from the prior close in the break direction (None = off)
X_ADD_FADE, X_ADD_PB = (), ()          # shadow-only additions: [[proxy, bull leg, bear leg, bull leverage, bear leverage], ...] and [leg, ...] (RULEBOOK D4 watchlist)
OVERRIDE = None


def frac_txt():
    return '1/3' if abs(TAKE_FRAC - 1 / 3) < 1e-9 else f'{TAKE_FRAC:.0%}'


def rest_txt():
    return '2/3' if abs(TAKE_FRAC - 1 / 3) < 1e-9 else f'{1 - TAKE_FRAC:.0%}'


def apply_tunables(day=None):
    """Set the tunable globals for `day`: OVERRIDE if set, else the last version in tunables.json whose effective_from <= day, else the defaults."""
    global RETEST_TOL, PB_VOL, LOCK_TRIG, LOCK_LVL, CUT_R, TARGET_R, TAKE_FRAC, CHAND_ATR, PB_BUF, PB_MIN_STOP, RISK, SIZE_CAP
    global X_DROP_FADE, X_DROP_PB, X_FADE_LAST, X_PB_LAST, X_MINWAIT, X_CHOP, X_ONELOSS, X_ADD_FADE, X_ADD_PB, X_MAXTREND, X_PBTPOFF, X_PBSIG, X_SYSLOSS
    v = dict(TUNABLE_DEFAULTS)
    if OVERRIDE is not None: v.update(OVERRIDE)
    elif day:
        try:
            vers = sorted(json.load(open(TUNABLE_FILE))['versions'], key=lambda x: x['effective_from'])
            for x in vers:
                if x['effective_from'] <= day: v.update(x['values'])
        except FileNotFoundError: pass
        except Exception as e: print(f"  WARNING: tunables.json unreadable ({e}); using the v5.2.28 defaults")
    RETEST_TOL, PB_VOL = v['fade.retest_tol_pct'], v['pb.vol_mult']
    LOCK_TRIG, LOCK_LVL, CUT_R = v['fade.lock_trigger_r'], v['fade.lock_level_r'], v['fade.cut_r']
    TARGET_R, TAKE_FRAC, CHAND_ATR = v['fade.target_r'], v['fade.take_frac'], v['fade.chandelier_atr']
    PB_BUF, PB_MIN_STOP, RISK = v['pb.stop_buffer_pct'], v['pb.min_stop_pct'], v['risk.pct'] / 100; SIZE_CAP = v['size.cap_pct'] / 100
    X_DROP_FADE, X_DROP_PB, X_FADE_LAST, X_PB_LAST = tuple(v['x.drop_fade']), tuple(v['x.drop_pb']), v['x.fade_last_bar'], v['x.pb_last_bar']
    X_MINWAIT, X_CHOP, X_ONELOSS = v['x.fade_min_wait'], v['x.chop'], bool(v['x.one_loss_day'])
    X_ADD_FADE, X_ADD_PB = tuple(tuple(r) for r in v['x.add_fade']), tuple(v['x.add_pb'])
    X_MAXTREND = v['x.fade_max_trend']; X_PBTPOFF = v['x.pb_tp_cents_below']; X_PBSIG = bool(v['x.pb_judge_at_signal']); X_SYSLOSS = bool(v['x.sys_loss_block'])
    return v


def fade_day_ok(day):
    if day and day >= FADE_OFF_FROM: return False          # v5.2.63: FADE cut
    return not (day and day >= FADE_NO_FRIDAY_FROM and datetime.strptime(day, '%Y-%m-%d').weekday() == 4)


IBS_STATE = os.path.join(ROOT, 'archive', 'ibs_state.json')      # written by tools/live/ibs_trend.py (RULEBOOK B6, v5.2.48)


def ibs_busy(day):
    """v5.2.48 (B6, B4.4), v5.2.51 (B6.6): 0 = no IBS-TREND trade today, 10**6 = an IBS-TREND trade was taken today. While it is
    open the account is busy; after a stop-out there is no further entry that day; a time exit is at 15:55, past every entry slot.
    So one IBS-TREND trade closes the day for FADE and PULLBACK. Backtest replays (no day) are unaffected."""
    if not day: return 0
    try: s = json.load(open(IBS_STATE)).get(day)
    except Exception: return 0
    if not s or s.get('status') not in ('open', 'closed'): return 0
    return 10 ** 6


def simulate(today, prev, K, equity, base=None, streak=0, day=None):
    """today/prev: {sym: [bars]}; base = {proxy: [avg cumulative volume through bar k]} for the RVOL tie-break.
    day (YYYY-MM-DD) switches off FADE on Fridays from FADE_NO_FRIDAY_FROM (v5.2.17); without it (backtest replays) FADE runs every day.
    streak = consecutive losing trades carried in from earlier days (lockout at LOCKOUT_LOSSES).
    Returns (taken, skipped, signals, equity_after); each taken trade carries the streak after it in c['streak']."""
    global FROZEN_ON, LOCKCUT_ON, FLOOR_ON, RUNNER_ON, GIVEBACK_ON
    apply_tunables(day)
    FROZEN_ON = bool(day and FROZEN_FROM <= day < FROZEN_OFF_FROM); LOCKCUT_ON = bool(day and day >= LOCKCUT_FROM); FLOOR_ON = bool(day and day >= FLOOR_FROM); RUNNER_ON = bool(day and day >= RUNNER_FROM); GIVEBACK_ON = bool(day and day >= GIVEBACK_FROM)
    cands, signals = [], []
    rows = dict(FADE_ROWS); rows.update({r[0]: tuple(r[1:5]) for r in X_ADD_FADE})        # idea switch: extra FADE proxies (shadow only)
    for p, (bull, bear, lev_bull, lev_bear) in rows.items():
        if p not in today or not fade_day_ok(day) or p in X_DROP_FADE: continue
        t = fade(today[p], K)
        if not t: continue
        if t.get('k') is not None and t['k'] > X_FADE_LAST: continue          # idea switch: no FADE entries after this bar
        if X_MAXTREND is not None and t.get('k') and p in prev and len(today[p]) >= t['k']:      # idea switch: do not fade a runaway (v5.2.38 study)
            if (today[p][t['k'] - 1][3] / prev[p][-1][3] - 1) * 100 * -t['side'] >= X_MAXTREND: continue
        if t['status'] in ('watching', 'signal'): signals.append(('FADE', p, t)); continue
        leg = bull if t['side'] > 0 else bear; lev = lev_bull if t['side'] > 0 else lev_bear
        t.update(system='FADE', proxy=p, ticker=leg, lev=lev, order=0, leg_entry=today[leg][t['k']][0] if leg in today else None)
        cands.append(t)
    pb_off = False
    if day and day >= PB_QQQ_FROM:                                             # v5.2.74 B3.8a: QQQ prior-day filter
        qr = qqq_prior_ret(day)
        if qr is None: print(f"WARNING: PULLBACK QQQ prior-day filter (v5.2.74) has no QQQ daily rows before {day} in archive/ibs_daily.json: run `ibs_trend.py signal` (C3) first")
        elif qr < PB_QQQ_MIN: pb_off = True; print(f"PULLBACK OFF TODAY (v5.2.74 B3.8a): QQQ prior day {qr:+.2f}% (below {PB_QQQ_MIN:+.1f}%)")
        elif qr > (PB_QQQ_MAX if day >= PB_MAX_FROM else PB_QQQ_MAX_OLD): pb_off = True; print(f"PULLBACK OFF TODAY (v5.2.82 B3.8a): QQQ prior day {qr:+.2f}% (above {(PB_QQQ_MAX if day >= PB_MAX_FROM else PB_QQQ_MAX_OLD):+.1f}%)")
    for i, leg in enumerate(list(PB_LIST) + [x for x in X_ADD_PB if x not in PB_LIST]):          # idea switch: extra PULLBACK funds (shadow only)
        if pb_off: break
        if leg not in today or leg not in prev or leg in X_DROP_PB: continue
        if leg in PB_ADD_FROM and (not day or day < PB_ADD_FROM[leg]): continue     # v5.2.70 start date
        t = pullback(today[leg], prev[leg], K)
        if not t: continue
        if t.get('k', 0) > X_PB_LAST: continue                                 # idea switch: no PULLBACK entries after this bar
        if day and day >= PB_LATE_FROM and t.get('k') is not None and t['k'] < PB_FIRST_K: continue    # v5.2.72: no PULLBACK entry before 10:30
        if t['status'] == 'signal': signals.append(('PB', leg, t)); continue
        t.update(system='PB', proxy='-', ticker=leg, lev=1, order=1 + i, leg_entry=t['entry'])
        cands.append(t)
    cands.sort(key=lambda c: (c['k'], -rvol(today, base, c['proxy'] if c['system'] == 'FADE' else PB_PROXY.get(c['ticker'], ''), c['k']), c['order']))
    taken, skipped, free, eq = [], [], ibs_busy(day), equity      # v5.2.48: an open IBS-TREND position keeps the account busy
    for c in cands:
        if X_ONELOSS and any(x['status'] == 'closed' and x['usd'] < 0 for x in taken):      # idea switch: one losing trade ends the day
            c['why_skipped'] = 'one loss ends the day'; skipped.append(c); continue
        if X_SYSLOSS and any(x['system'] == c['system'] and x['status'] == 'closed' and x['usd'] < 0 for x in taken):      # v5.2.41: no second entry from a system that lost today
            c['why_skipped'] = f"{c['system']} lost earlier today (v5.2.41)"; skipped.append(c); continue
        if streak >= LOCKOUT_LOSSES:
            c['why_skipped'] = 'LOCKOUT (5 losses in a row)'; skipped.append(c); continue
        if c['k'] < free:
            c['why_skipped'] = 'account busy'; skipped.append(c); continue
        if c['system'] == 'FADE':
            leg_risk = c['lev'] * c['risk_pct']
            pct = (c['lev'] * c['gross'] / c['entry'] * 100 - FADE_COST) if c['status'] == 'closed' else None
        else:
            leg_risk = c['risk_pct']; pct = c['gross'] / c['entry'] * 100 if c['status'] == 'closed' else None
        notional = min(eq * SIZE_CAP, eq * RISK / (leg_risk / 100))
        c.update(leg_risk=leg_risk, notional=notional, pct=pct, usd=notional * pct / 100 if pct is not None else None)
        if pct is not None:
            eq += c['usd']; streak = streak + 1 if c['usd'] < 0 else 0
        c['streak'] = streak
        taken.append(c)
        free = (c['xbar'] + 1) if c['status'] == 'closed' else 10 ** 6
    # a signal is only actionable if the account would be free for it
    signals = [s for s in signals if streak < LOCKOUT_LOSSES and (REAL_FREE or s[2].get('k', K) >= free)]
    if X_SYSLOSS: signals = [s for s in signals if not any(x['system'] == s[0] and x['status'] == 'closed' and x['usd'] < 0 for x in taken)]
    return taken, skipped, signals, eq


def to_leg(leg_now, proxy_now, proxy_level, side, lev):
    """Convert a proxy price level to the leveraged leg's price. side = +1 if the leg rises with the proxy, -1 if it rises when the proxy falls.
    The leg moves about lev x the proxy's percentage move in the leg's favourable direction."""
    move = side * (proxy_level / proxy_now - 1)        # proxy move to the level, in the leg's favourable direction
    return leg_now * (1 + lev * move)


def live_actions(today, taken, signals, K, base=None, day=None):
    """Print the real-order instructions for this checkpoint (RULEBOOK B5). Prices are estimates from the last completed bar;
    recompute stop/target from the actual fill with the same formula."""
    print("  LIVE ACTIONS (only if the real account matches; A1 safety checks first):")
    any_ = False
    live = [s for s in signals if s[2]['status'] == 'signal']
    # B4.4: one position at a time -> rank simultaneous entries exactly like the model (earliest, higher proxy RVOL, FADE before PULLBACK, list order)
    def key(s):
        sysn, sym, t = s
        prox = sym if sysn == 'FADE' else PB_PROXY.get(sym, '')
        return (t['k'], -rvol(today, base, prox, t['k']), 0 if sysn == 'FADE' else 1 + PB_LIST.index(sym))
    live.sort(key=key)
    blocked = NO_TRADE.get(day) if day else None
    try: halted = json.load(open(os.path.join(ROOT, 'archive', 'hwm.json'))).get('halted')
    except Exception: halted = None
    if halted:      # RULEBOOK A1.13: 15% drawdown stop from the all-time high; only the governor clears it (tools/live/hwm.py clear)
        print("    DRAWDOWN STOP ACTIVE (A1.13): no real entries. Cancel open orders and sell any position now. The model keeps running for the record.")
        blocked = blocked or 'drawdown stop (A1.13)'
    elif halted is None:
        print("    WARNING: archive/hwm.json missing or unreadable - run `python3 tools/live/hwm.py check <total value>` before any entry (A1.13).")
    if blocked and not halted:
        print(f"    NO ENTRIES TODAY (A1.10): {day} is {blocked}. Manage any open position only.")
    elif blocked:
        pass
    elif day and day > CALENDAR_THROUGH:
        print(f"    WARNING: paper.py's holiday/early-close calendar ends {CALENDAR_THROUGH}: check the NYSE calendar by hand (A1.10) and extend NO_TRADE.")
    first = True
    for sysn, sym, t in live:
        any_ = True
        legs = (FADE_ROWS[sym][0] if t['side'] > 0 else FADE_ROWS[sym][1]) if sysn == 'FADE' else sym
        if blocked:
            print(f"    (signal {sysn} {sym} -> {legs} not entered: {'A1.13 drawdown stop' if halted else 'A1.10 no-trade day'})"); continue
        if sym in SKIP or legs in SKIP:
            print(f"    SKIP {sysn} {sym} -> {legs}: barred today by --skip / earnings (A1.9). Log it as skipped."); continue
        if not first:
            print(f"    SKIP {sysn} {sym} -> {legs}: lost the same-bar tie (B4.4) to the entry above - one position at a time."); continue
        first = False
        if sysn == 'FADE':
            bull, bear, lb, lbe = FADE_ROWS[sym]; side = t['side']; leg = bull if side > 0 else bear; lev = lb if side > 0 else lbe
            pnow = today[sym][K - 1][3]; r = abs(pnow - t['stop']) / pnow
            if leg not in today:
                print(f"    ENTER FADE blocked: {leg} has no bars in the dump (fetch list C1.2) - refetch and rerun before acting (A1.6 fresh data). "
                      f"Proxy {sym} {pnow:.2f}, proxy stop {t['stop']:.2f}, R {r*100:.2f}% proxy = {lev*r*100:.2f}% on {leg}."); continue
            lnow = today[leg][K - 1][3]
            ls = to_leg(lnow, pnow, t['stop'], side, lev)
            lt = lnow * (1 + lev * TARGET_R * r)
            print(f"    ENTER FADE: buy {leg} now (marketable limit). Proxy {sym} {pnow:.2f}, proxy stop {t['stop']:.2f} (R {r*100:.2f}% proxy = {lev*r*100:.2f}% on {leg}).")
            print(f"      size (B4.1): {RISK*100:g}% of the account at risk; position value at most {SIZE_CAP*100:g}% of total account value (extra B4.1 term, binds only below 100%); take-profit share {frac_txt()} of the shares (floor), the rest {rest_txt()} on the stop-market.")
            print(f"      est. at {leg} {lnow:.2f}: stop {ls:.2f}, {TARGET_R:g}R target {lt:.2f}. From the fill F: stop = F x (1 - {lev*r:.5f}), target = F x (1 + {TARGET_R*lev*r:.5f}).")
        else:
            print(f"    ENTER PULLBACK: limit buy {sym} at {t['limit']:.2f}, valid for the next bar only. Stop {t['stop']:.2f}, target {t['target']:.2f} " + ("(after the fill: OCO on 1/3 = take-profit at the target + stop, and a stop-market on the other 2/3 at the stop; B5.6 v5.2.46)." if RUNNER_ON else "(one OCO for 100% after the fill)."))
    for c in taken:
        if c['status'] != 'open': continue
        if REAL_FREE:
            print(f"    (model position {c['system']} {c['ticker']} is open in the model only; the real account is flat - ignored under --real-free)"); continue
        any_ = True
        print(f"    [model holds {c['system']} {c['ticker']} since {k2t(c['k'])}. If the REAL account does NOT hold it (entry skipped/blocked), do nothing: "
              f"it is a ghost position and no new entries come until the model exits (A3). Use --real-free ONLY if the governor closed it by hand.]")
        if c['system'] == 'FADE':
            bull, bear, lb, lbe = FADE_ROWS[c['proxy']]; leg = c['ticker']; side = c['side']; lev = lb if side > 0 else lbe
            pnow = today[c['proxy']][K - 1][3]; lnow = today[leg][K - 1][3] if leg in today else None
            hit = any('take profit' in e[1] for e in c['events'])
            if lnow is None:
                print(f"    MANAGE FADE {leg}: no {leg} bars in the dump - refetch; until then leave the resting orders alone and manage from the broker state (A4.5). "
                      f"Model: {frac_txt()} take-profit {'DONE' if hit else 'not yet'}, runner stop on the proxy {c['stop_now']:.2f}")
            elif c.get('cut_now'):
                print(f"    MANAGE FADE {leg}: EARLY CUT (v5.2.19, B2.5/B5.3): 15 min after entry the proxy closed at {CUT_R:g}R or worse. SELL ALL {leg} NOW: "
                      f"cancel the OCO and the {rest_txt()} stop -> verify cancelled -> sell every share (marketable limit) -> verify flat (B5.7 steps 1-3). "
                      f"If the real {frac_txt()} already filled, sell the rest the same way.")
            elif not hit and (FROZEN_ON or LOCKCUT_ON) and abs(c['stop_now'] - c['stop0']) > 1e-9:
                lock = side * (c['stop_now'] - c['entry']) / (side * (c['entry'] - c['stop0']))
                print(f"    MANAGE FADE {leg}: STOP RAISE (+0.15R lock v5.2.19, B5.3): model stop raised to {lock:+.2f}R (proxy {c['stop_now']:.2f}). "
                      f"Real stop on ALL shares = F x (1 {'+' if lock >= 0 else '-'} {abs(lock):.2f} x {lev:g} x {c['risk_pct']:.3f}%) = about {leg} {to_leg(lnow, pnow, c['stop_now'], side, lev):.2f} "
                      f"(round down to the cent). Raise only, and only if >= 0.10% above the resting stop: cancel the OCO -> verify -> re-place the OCO "
                      f"(same take-profit, new stop) -> verify; cancel the {rest_txt()} stop -> verify -> place it at the new stop -> verify. "
                      f"If the new stop is at or above the bid, sell everything (marketable limit). If the REAL {frac_txt()} already filled: runner stop = the higher of this level, "
                      f"breakeven and the chandelier {leg} {to_leg(lnow, pnow, c['chand_if_done'], side, lev):.2f} (B5.4)")
            elif not hit:
                print(f"    MANAGE FADE {leg}: {frac_txt()} take-profit not yet in the model - keep the entry stop and OCO exactly as placed (B5.3). "
                      f"If the REAL {frac_txt()} already filled: runner stop = breakeven (the fill), raised to the chandelier {leg} "
                      f"{to_leg(lnow, pnow, c['chand_if_done'], side, lev):.2f} if that is higher (B5.4)")
            else:
                print(f"    MANAGE FADE {leg}: {frac_txt()} take-profit DONE in the model; runner stop on the proxy {c['stop_now']:.2f} -> {leg} "
                      f"{to_leg(lnow, pnow, c['stop_now'], side, lev):.2f}. Never below breakeven (the fill); raise only, and only if >= 0.10% higher (B5.4)")
        else:
            if not RUNNER_ON or 'hit' not in c:
                print(f"    MANAGE PULLBACK {c['ticker']}: OCO resting (target {c['target']:.2f} / stop {c['stop0']:.2f}); nothing to change")
            elif not c['hit']:
                print(f"    MANAGE PULLBACK {c['ticker']}: 1/3 take-profit not yet in the model - keep the 1/3 OCO (target {c['target']:.2f} / stop {c['stop0']:.2f}) and the 2/3 stop {c['stop0']:.2f} as placed. "
                      f"If the REAL 1/3 already filled: move the 2/3 stop to breakeven (the entry fill) now, cancel -> verify -> place -> verify (B5.6 v5.2.46), and run full slots from now on (C2)")
            elif c.get('runner_exit_now') and c.get('giveback'):
                print(f"    MANAGE PULLBACK {c['ticker']}: RUNNER EXIT - GIVEBACK (B3.9 v5.2.61): the trade reached 3R and the last close gave back 40% of the best gain (best close {c['best_close']:.2f}, "
                      f"line {c['give_level']:.2f}). SELL THE 2/3 RUNNER NOW: cancel its stop -> verify cancelled -> sell every remaining share (marketable limit) -> verify flat")
            elif c.get('runner_exit_now'):
                print(f"    MANAGE PULLBACK {c['ticker']}: RUNNER EXIT (B5.6 v5.2.46): the last 5-minute close is below the 20-EMA ({c['ema20']:.2f}). SELL THE 2/3 RUNNER NOW: "
                      f"cancel its stop -> verify cancelled -> sell every remaining share (marketable limit) -> verify flat")
            else:
                print(f"    MANAGE PULLBACK {c['ticker']}: 1/3 take-profit DONE in the model; runner stop = breakeven {c['stop_now']:.2f} (the real entry fill if different). "
                      f"20-EMA now {c['ema20']:.2f}: hold while the 5-minute close is at or above it; a close below it prints RUNNER EXIT. Full slot every 5 minutes (C2)"
                      + (f" Giveback line (3R reached, v5.2.61): a close under {c['give_level']:.2f} also prints RUNNER EXIT." if c.get('give_level') and GIVEBACK_ON else ""))
    if not any_: print("    none")


PB_LAST_TRIGGER = 40           # paper.pullback: trigger bar index j < 41 (12:50 bar)


def pb_dip_bar(t, i):
    return t[i][3] < t[i][0] or t[i][1] < t[i - 1][1]


def pb_stage(t, p, K, e9, e20, bh, bo, slack=0.0):
    """Where the setup stands for a trigger on the NEXT bar (index K). Returns (text, armed)."""
    if K > PB_LAST_TRIGGER: return 'past the trigger window (last trigger bar 12:50)', False
    if not bo: return 'no volume breakout yet', False
    if K < 8: return 'too early', False        # pullback() starts at trigger bar 8, so the stage for the next bar is meaningful from K = 8
    run = 0
    for i in range(K - 1, 3, -1):
        if pb_dip_bar(t, i): run += 1
        else: break
    trend = e9[K - 1] > e20[K - 1] and t[K - 1][3] > e9[K - 1]
    if run < 2:
        return f'dip {run} bar{"s" if run != 1 else ""} (needs 2 to 5 red or lower-high bars)' + ('' if trend else ', trend off'), False
    notes = []
    for n in (2, 3, 4, 5):
        if n > run or K - n < 4: continue
        low = min(t[i][2] for i in range(K - n, K)); lo_b, hi_b = e20[K - 1] * 0.995, e9[K - 1] * 1.001
        if not (lo_b <= low <= hi_b):
            notes.append(f'{n}-bar dip low {low:.2f} outside EMA band {lo_b:.2f} to {hi_b:.2f}'); continue
        pre = K - n
        if not any(i in bo for i in range(3, pre)): notes.append(f'{n}-bar dip starts before the breakout'); continue
        hod = max(t[i][1] for i in range(0, pre))
        if FLOOR_TARGET: hod = math.floor(hod * 100 + 1e-9) / 100
        stop = low * (1 - PB_BUF / 100)
        # The trigger bar must close above the last high (paper.pullback: b[j][3] > b[j-1][1]). The skip rules (B3.7, B3.8) then pull in opposite
        # directions on that close (the limit): the stop distance needs it high enough, the reward needs it low enough. So give the window of closes that pass.
        lo = max(t[K - 1][1] + 0.01, stop / (1 - PB_MIN_STOP / 100))
        hi = min((hod + 0.75 * stop) / 1.75, hod / 1.0025, hod - 0.01)
        if hod - stop < 0.10 or lo > hi + slack:
            if t[K - 1][1] + 0.01 > hi: why = f'trigger close would have to exceed {t[K - 1][1]:.2f} but the reward rules cap it at {hi:.2f} (morning high {hod:.2f})'
            else: why = f'stop distance needs a close of at least {lo:.2f} but the reward rules cap it at {hi:.2f} (morning high {hod:.2f}, stop {stop:.2f})'
            notes.append(f'{n}-bar dip blocked by skip rules: {why}'); continue
        return (f'ARMED ({n}-bar dip): a bar closing above {t[K - 1][1]:.2f} triggers, and it passes the skip rules only if it closes between {lo:.2f} and {hi:.2f}. '
                f'stop {stop:.2f}, target {hod:.2f}' + ('' if trend else ' (trend off now)')), True
    return 'dip in progress (' + str(run) + ' bars), not armed: ' + '; '.join(notes) if notes else f'dip {run} bars, not armed', False


def usdg_trigger(today, prev, K, taken, signals, day, streak=0):
    """RULEBOOK B4.8 (v5.2.42): is a real entry predicted at the next checkpoint (about 5 minutes ahead)?
    Returns (trigger_active, text). Trigger = a FADE proxy with a confirmed break and its retest window still open (fade() status 'watching'),
    or a PULLBACK leg that pb_stage() calls ARMED, or a live signal already printed. A superset of the entries the model can take at the next
    checkpoint (a FADE signal at K needs 'watching' at K-1; a PULLBACK signal at K needs ARMED at K-1; tested in tools/backtest/usdg_trigger_backtest.py)."""
    try: halted = json.load(open(os.path.join(ROOT, 'archive', 'hwm.json'))).get('halted')
    except Exception: halted = None
    why = NO_TRADE.get(day) if day else None
    if halted: why = 'drawdown stop (A1.13)'
    if streak >= LOCKOUT_LOSSES: why = f'{LOCKOUT_LOSSES}-loss lockout (A1.1)'
    late = K >= PB_LAST_TRIGGER + 1           # the 12:55 slot is the last entry slot: nothing can be predicted beyond it, only a signal printed now counts
    if why: return False, f"no entry is possible for the rest of today ({why}): hold or buy USDG"
    if ibs_busy(day) >= 10 ** 6: return False, "an IBS-TREND trade was taken today (B6.6): no FADE or PULLBACK entry today. After the real exit buy USDG"
    if any(c['status'] == 'open' for c in taken): return False, "the model holds a position: no entry is predicted. After the real exit buy USDG unless a trigger shows"
    lost = {c['system'] for c in taken if c['status'] == 'closed' and c['usd'] < 0} if X_SYSLOSS else set()
    hits = []
    for sysn, sym, tt in signals:
        if sysn in lost: continue
        if tt['status'] == 'signal': hits.append(f"{sysn} {sym} SIGNAL now")
        elif tt['status'] == 'watching' and not late: hits.append(f"{sysn} {sym} {tt['note']}")
    if K == 7 and 'FADE' not in lost and fade_day_ok(day):       # fade() needs 8 bars; a break on the 10:00 bar can retest on the 10:05 bar, so the 10:05 slot is the only warning for a 10:10 entry
        for p in FADE_ROWS:
            if p not in today or p in X_DROP_FADE or any(s[0] == 'FADE' and s[1] == p for s in signals): continue
            b = today[p]; H, L = max(x[1] for x in b[:6]), min(x[2] for x in b[:6])
            if b[6][3] > H or b[6][3] < L: hits.append(f"FADE {p} break {'up' if b[6][3] > H else 'down'} at 10:00, waiting for a retest")
    if 'PB' not in lost and not late:
        for leg in PB_LIST:
            if leg in PB_ADD_FROM and (not day or day < PB_ADD_FROM[leg]): continue
            if leg not in today or leg not in prev or any(s[0] == 'PB' and s[1] == leg for s in signals): continue
            tl = today[leg][:K]; pl = prev[leg]
            ser = [x[3] for x in pl] + [x[3] for x in tl]; e9 = ema(ser, 9)[len(pl):]; e20 = ema(ser, 20)[len(pl):]
            bh = max(x[1] for x in tl[:3]); bo = [i for i in range(3, K) if tl[i][3] > bh and tl[i][4] > PB_VOL * st.mean(tl[q][4] for q in range(max(0, i - 6), i))]
            txt, armed = pb_stage(tl, pl, K, e9, e20, bh, set(bo), 0.02)      # 2 cents of slack: the window can close by a cent of rounding
            if armed: hits.append(f"PB {leg} {txt.split(':')[0]}")
    if late and not hits: return False, "12:55 or later: no entry is predicted for the next slot (entries end at 12:55): hold or buy USDG"
    if hits: return True, "SELL ALL USDG NOW (before the next checkpoint). Trigger: " + " | ".join(hits)
    return False, "no entry is predicted for the next checkpoint: hold or buy USDG"


def px(v, nd=2):
    """Format a leg price; None means the leg's bars were missing from the dump (the model's P&L is unaffected: it uses the proxy)."""
    return f"{v:.{nd}f}" if v is not None else 'n/a (leg bars missing)'


def state():
    if os.path.exists(STATE): return json.load(open(STATE))
    return {'equity': 2500.0, 'start': None, 'days_logged': [], 'loss_streak': 0}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('dumps', nargs='+'); ap.add_argument('--now', required=True, help='ET time of the checkpoint, HH:MM')
    ap.add_argument('--day', help='ET date (default: latest date in the dumps)'); ap.add_argument('--close', action='store_true')
    ap.add_argument('--real', type=float, help='with --close: the real account total value; the paper account restarts from it for the next day (v5.2.84)')
    ap.add_argument('--real-free', action='store_true', help='the real account is flat although the model still holds a position (governor closed it by hand): list new signals anyway; the broker check (A1.5) still guards entries')
    ap.add_argument('--live', action='store_true', help='also print the real-order instructions for this checkpoint (RULEBOOK B5)')
    ap.add_argument('--skip', default='', help='comma list of proxies/legs barred from real entries today (A1.9 earnings), e.g. --skip XBI')
    ap.add_argument('--build-rvol', action='store_true', help='9:00: build the 20-session RVOL baseline for --day from the dumps (5-min bars of the 6 FADE proxies, prior 20 sessions)')
    a = ap.parse_args()
    raw = load([f for g in a.dumps for f in glob.glob(g)])
    days = sorted({d for s in raw.values() for d in s})
    if not days: sys.exit('no 5-minute bars found in the dumps (expected get_equity_historicals output, interval 5minute, bounds regular)')
    day = a.day or days[-1]
    if a.build_rvol:
        prior = [d for d in days if d < day][-20:]
        base = {p: [st.mean(sum(b[4] for b in g[:k]) for d in prior for g in [grid(raw[p][d], 78)] if g) for k in range(79)]
                for p in list(FADE_ROWS) if p in raw and all(d in raw[p] for d in prior)}
        out = os.path.join(ROOT, 'archive', f'paper_rvol_{day}.json'); json.dump({'day': day, 'sessions': prior, 'base': base}, open(out, 'w'))
        print(f"RVOL baseline for {day} from {len(prior)} sessions ({prior[0]}..{prior[-1]}), proxies {sorted(base)} -> {out}"); return
    prevday = max(d for d in days if d < day)
    K = min(78, t2k(a.now))
    # Guard: never use a bar Robinhood hasn't published yet. If the most recent bar is missing for most proxies,
    # step back one bar (at most two) and say so; the next checkpoint will pick it up.
    def published(k):
        have = sum(1 for p in FADE_ROWS if p in raw and day in raw[p] and (570 + 5 * (k - 1)) in raw[p][day])
        return have >= max(1, len(FADE_ROWS) - 1)
    K0 = K
    while K > 1 and K0 - K < 2 and not published(K): K -= 1
    if K != K0:
        print(f"  NOTE: the bar ending {k2t(K0)} is not published yet - using bars through {k2t(K)}")
        if a.close: sys.exit('13:30 bar not published yet: wait a minute and run --close again')
    today = {s: g for s in raw if day in raw[s] for g in [grid(raw[s][day], K)] if g}
    prev = {s: g for s in raw if prevday in raw[s] for g in [grid(raw[s][prevday], 78)] if g}
    S = state(); eq0 = S['equity']
    global FLOOR_TARGET, REAL_FREE, SKIP
    REAL_FREE = a.real_free
    SKIP = {x.strip().upper() for x in a.skip.split(',') if x.strip()}
    if EARNINGS_SKIP.get(day):
        SKIP |= set(EARNINGS_SKIP[day]); print(f"  EARNINGS SKIP (A1.9): no real entries today in {' '.join(EARNINGS_SKIP[day])} (company reported since the prior close)")
    missing = [s for s in EXPECTED if s not in today]
    if missing:
        print(f"  WARNING: no {day} bars for {' '.join(missing)} - fetch all three C1.2 groups"
              + ". A missing leg blocks its entry.")
    stale = [s for s in EXPECTED if s in today and today[s][K - 1][4] == 0 and s in ('TECS', 'FAZ', 'LABU', 'LABD', 'UVXY', 'SOXS')]
    if stale: print(f"  note: no trade printed in the last bar for {' '.join(stale)} (filled flat, as the backtest does) - confirm with a quote before any order on them")
    if REAL_FREE: print("  --real-free is ON: use it ONLY when the governor closed the real position by hand (A3); a skipped/blocked entry keeps the ghost position.")
    FLOOR_TARGET = day >= FLOOR_FROM
    bf = os.path.join(ROOT, 'archive', f'paper_rvol_{day}.json')
    base = json.load(open(bf))['base'] if os.path.exists(bf) else None
    if not base: print("  (no RVOL baseline for today - same-bar ties fall back to list order; run --build-rvol at 9:00)")
    streak0 = S.get('loss_streak', 0)
    if streak0 >= LOCKOUT_LOSSES: print(f"  LOCKOUT: {streak0} losing trades in a row - no new paper entries until the governor clears it")
    if day and day >= FADE_OFF_FROM: print("  FADE OFF (RULEBOOK v5.2.63): FADE is cut; PULLBACK and IBS-TREND only")
    elif not fade_day_ok(day): print("  FRIDAY: no FADE entries today (RULEBOOK v5.2.17, A1.10); PULLBACK only")
    taken, skipped, signals, eq = simulate(today, prev, K, eq0, base, streak0, day)
    print(f"PAPER {day} at {a.now} ET (bars through {k2t(K)}), paper equity at open ${eq0:,.2f}")
    if not taken and not signals: print("  no paper trades or live signals")
    for c in taken:
        head = f"  {c['system']:<4} {c['ticker']:<5}" + (f" (fade of {c['proxy']})" if c['system'] == 'FADE' else '') + \
               f" entered {k2t(c['k'])} @ {px(c['leg_entry'])}" + (f" [proxy {c['entry']:.2f}]" if c['system'] == 'FADE' else '') + \
               f", stop {c['stop0']:.2f}{' (proxy)' if c['system'] == 'FADE' else ''}, target {c['target']:.2f}, notional ${c['notional']:,.0f}"
        print(head)
        for e in c['events']: print(f"       {e[0]} {e[1]} at {e[2]:.2f}" + (f" ({e[3]:.0%})" if len(e) > 3 else ''))
        if c['status'] == 'open':
            print(f"       OPEN: " + (f"current stop {c['stop_now']:.2f} (proxy), remaining {c['rem']:.0%}" if c['system'] == 'FADE' else 'OCO resting (target / stop)'))
        else:
            print(f"       CLOSED {c['why']}: {c['pct']:+.2f}% on {c['ticker']} = ${c['usd']:+.2f}")
    for s in skipped: print(f"  skipped ({s.get('why_skipped', 'account busy')}): {s['system']} {s['ticker']} at {k2t(s['k'])}")
    for sysn, sym, t in signals: print(f"  SIGNAL {sysn} {sym}: {t['note']}")
    if a.live: live_actions(today, taken, signals, K, base, day)
    open_ = [] if REAL_FREE else [c for c in taken if c['status'] == 'open']
    cadence = '5 min (fade open: ratchet the stop)' if any(c['system'] == 'FADE' for c in open_) else \
              ('5 min (light check: pullback OCO resting; :00 and :30 full, v5.2.43)' if open_ else ('5 min (flat, scanning)' if K < 41 and streak0 < LOCKOUT_LOSSES else 'none needed until 13:30'))
    st_now = taken[-1]['streak'] if taken and taken[-1].get('pct') is not None else (taken[-2]['streak'] if len(taken) > 1 else streak0)
    usdg_txt = usdg_trigger(today, prev, K, taken if not REAL_FREE else [c for c in taken if c['status'] != 'open'], signals, day, st_now)[1] if a.live else None
    print(f"  entries today {len(taken)}; losing streak {st_now}/{LOCKOUT_LOSSES}; next check-in: {cadence}; paper equity now ${eq:,.2f}")
    if usdg_txt:
        try: us = json.load(open(os.path.join(ROOT, 'archive', 'usdg_state.json')))
        except Exception: us = {}
        mode = 'KILLED (stay in cash, tell the governor)' if us.get('killed') else ('ON' if us.get('enabled') else 'OFF: ignore this line')
        print(f"  USDG (B4.8, rule {mode}): {usdg_txt}")
    if a.close:
        if K - 1 < SELL_BY: sys.exit('--close needs --now 13:30 or later')
        if day in S['days_logged']: print('  already logged'); return
        new = not os.path.exists(LOG)
        with open(LOG, 'a', newline='') as f:
            w = csv.writer(f)
            if new: w.writerow(['day', 'system', 'proxy', 'ticker', 'entry_time', 'entry_px_leg', 'stop', 'target', 'exit_time', 'exit_reason',
                                'pct_leg', 'notional_usd', 'pnl_usd', 'equity_after'])
            e = eq0
            for c in taken:
                e += c['usd']
                w.writerow([day, c['system'], c['proxy'], c['ticker'], k2t(c['k']), px(c['leg_entry'], 4), f"{c['stop0']:.4f}", f"{c['target']:.4f}",
                            k2t(c['xbar']), c['why'], f"{c['pct']:.3f}", f"{c['notional']:.2f}", f"{c['usd']:.2f}", f"{e:.2f}"])
        S['equity'] = round(a.real if a.real else eq, 2); S['days_logged'].append(day); S['start'] = S['start'] or day
        S['loss_streak'] = taken[-1]['streak'] if taken else streak0
        json.dump(S, open(STATE, 'w'), indent=1)
        print(f"  logged {len(taken)} trade(s) to archive/paper_trades.csv; paper equity ${eq:,.2f}" + (f", next day starts from the real ${a.real:,.2f}" if a.real else ' (WARNING: no --real VALUE, the paper account drifts from the real one)'))


if __name__ == '__main__':
    main()
