#!/usr/bin/env python3
"""IBS-TREND, the third live system (RULEBOOK B6, v5.2.48, governor "push IBS-TREND" 2026-11-13).

Rule: a FADE proxy (QQQ SOXX IWM XLK XBI XLF) closed yesterday ABOVE its 20-session average close AND in the bottom 10% of
yesterday's range (IBS = (close - low) / (high - low) < 0.10) -> buy its 3x LONG leg at 9:35, stop 1% of the proxy (3% on the leg),
sell at 15:55. MIRROR (v5.2.49, governor 2026-11-13): it closed AT OR BELOW that average AND in the top 5% of the range (IBS > 0.95)
-> buy its 3x INVERSE leg, same clock, stop 1% of the proxy above the entry.
DIP (v5.2.50, governor 2026-11-13): it closed ABOVE its 50-session average close with a 2-day RSI of closes below 10 -> the 3x LONG leg,
same clock and stop. One trade a day from the three signal kinds. Several signals: the highest first-5-minute relative volume.
While the position is open no FADE or PULLBACK entry is taken (one position at a time, B4.4): paper.py reads archive/ibs_state.json.

    python3 -I tools/live/ibs_trend.py signal [--day D] DUMP...             # 8:41 research: the 20-session baseline dump (C3)
    python3 -I tools/live/ibs_trend.py enter  [--day D] [--now HH:MM] DUMP...  # the 9:35 slot (the C1.2 group with the six proxies)
    python3 -I tools/live/ibs_trend.py manage [--day D] [--now HH:MM] DUMP...  # every slot while it is open, and the 15:55 exit slot
    python3 -I tools/live/ibs_trend.py ovn-signal [--day D] [--now 15:55] DUMP...   # B7: the 15:55 overnight check (every trading day)
    python3 -I tools/live/ibs_trend.py ovn-exit [--day D] [--now 09:35] DUMP...     # B7: the 9:35 slot after an overnight entry (run AFTER `enter`)
    python3 -I tools/live/ibs_trend.py skip [--day D] day|overnight REASON          # the real entry was NOT made: drop it from the record
    python3 -I tools/live/ibs_trend.py replay CACHE.json.gz [FROM] [TO]     # research check: the same code on a 5-minute cache

Files: archive/ibs_daily.json (daily high, low, close, first-bar volume per proxy), archive/ibs_state.json (today's signal and
position; read by paper.py), archive/ibs_trades.csv (the model record, on the proxy chart: 3 x the proxy move minus 0.06%).
Evidence: archive/systems_split_2026-11-13.md (train 2022/2024/2026, test 2023/2025)."""
import csv, gzip, json, os, statistics as st, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE)); sys.path.insert(0, HERE)
import paper as P, risk_cap
LEG = {p: r[0] for p, r in P.FADE_ROWS.items()}          # proxy -> 3x long leg
INV = {p: r[1] for p, r in P.FADE_ROWS.items()}          # proxy -> 3x inverse leg (the mirror, v5.2.49)
OVN_DROP = {'XBI': '2026-11-20', 'XLF': '2026-11-25'}   # v5.2.68 (governor 2026-11-20 "push OVERNIGHT: drop XBI"); v5.2.70 (governor 2026-11-24 "Do these"): XLF out
OVN_ADD = {'FXI': ('YINN', '2026-11-25')}             # v5.2.70: FXI joins the overnight leg (3x long leg YINN); its daily rows go in the store
OVN_LEG = dict(LEG, **{p: v[0] for p, v in OVN_ADD.items()})


def ovn_proxies(day): return [p for p in LEG if not (p in OVN_DROP and day >= OVN_DROP[p])] + [p for p, v in OVN_ADD.items() if day >= v[1]]
FAM_LEG = dict(LEG, SPY='SPXL'); FAM_INV = dict(INV, SPY='SPXS')    # v5.2.67 (governor 2026-11-20 "lets add spy"): SPY joins the 9:35 family only; the overnight leg keeps LEG
LO, HI, SMA, STOP_PCT, LEV, COST = 0.10, 0.95, 20, 1.0, 3, 0.06
MIRROR_TRAIL = dict(frm='2026-12-01', g=3, arm=0.5, trail=0.75)   # v5.2.71 (governor 2026-11-30 "let's do that"): MIRROR only. On 15-minute closes
# (bars 3, 6, 9 ... = the 9:50, 10:05, 10:20 ... closes) once the best close is 0.5R up, sell at the next bar's open when a 15-minute close is 0.75R
# under that best close. R = 1% of the proxy. Evidence: tools/backtest/results/lag_trail_all_2026-11-30.txt (+3.0 pts/yr, max DD 23.1% -> 19.8%, win 45% -> 52%).
V72_FROM = '2026-12-01'     # v5.2.72 (governor 2026-11-30 "Do it"): entry filters, B6.4a
MIRROR_QQQ_MAX = 0.16      # MIRROR: skip the signal when QQQ's first 5-minute bar (9:30-9:35) rose more than 0.16%
DIP_FLOOR = -3.42          # DIP: skip the signal when the prior close is more than 3.42% under the average of the 20 closes before it
IBS_LONG_STOP, V76_FROM = 1.75, '2026-12-02'   # v5.2.76 (governor 2026-12-01 "Do both"): IBS-LONG (kind 'long') proxy stop 1.75% (leg stop F x 0.9475); MIRROR and DIP keep 1%


def stop_pct(kind=None, day=None):
    return IBS_LONG_STOP if (kind == 'long' and day is not None and day >= V76_FROM) else STOP_PCT


V77_FROM = '2026-12-02'    # v5.2.77 (governor 2026-12-01): DIP takes all at +2R (proxy +2%, leg OCO limit F x 1.06); MIRROR: after a best of +2R the stop moves to +1R (leg F x 1.03)
DIP_TP_R, MIRROR_LOCK = 2.0, (2.0, 1.0)
LONG_RV_MIN, V80_FROM = 1.0, '2026-12-02'   # v5.2.80 (governor 2026-12-01 "Do this", freeze override for this one rule): IBS-LONG trades only when the 9:30 bar's volume is at least its 20-session average (relative volume >= 1.0)
RISK_CAP, V79_FROM = 3.0, '2026-12-02'   # v5.2.79 (governor 2026-12-01 "the 3% cap"): every IBS-TREND trade risks at most 3% of the account to its leg stop


def size_frac(sp, day, kind=None):
    """Share of the account to buy: 100% of cash before v5.2.79; from it min(1, 3% / leg stop %). IBS-LONG 1.75% proxy stop = 5.25% leg -> 57%."""
    # v5.2.84: with a kind given, the cap is risk_cap.cap(kind, day): 1.5% until the system has 10 live trades, then 3%
    return min(1.0, (risk_cap.cap(kind, day) if kind else RISK_CAP) / (LEV * sp)) if day >= V79_FROM else 1.0
DIP_RANGE_MIN = 0.93       # v5.2.73 (governor 2026-12-01): DIP: skip the signal when the prior day's range (high - low) / close was under 0.93%
DIP_RSI, DIP_SMA, DIP_FROM = 10, 50, '2026-11-16'            # v5.2.50: dip-buy in an uptrend (needs 50 closes in the daily store)
MIRROR_FROM = '2026-11-16'                               # the mirror trades from this day (replays before it: long side only unless --mirror)
OUT_BAR = 77                                            # the 15:55 bar: the position is sold at its open
DAILY = os.path.join(ROOT, 'archive', 'ibs_daily.json'); STATE = os.path.join(ROOT, 'archive', 'ibs_state.json'); LOG = os.path.join(ROOT, 'archive', 'ibs_trades.csv')
FIELDS = ['day', 'system', 'side', 'proxy', 'ticker', 'ibs', 'entry_time', 'entry_px_proxy', 'stop_proxy', 'exit_time', 'exit_px_proxy', 'exit_reason', 'pct_leg']


def jload(path, default):
    try: return json.load(open(path))
    except Exception: return default


def jsave(path, obj): json.dump(obj, open(path, 'w'), indent=1, sort_keys=True)


def day_row(bars):
    """bars: completed 5-minute bars of one full session -> [high, low, close, first-bar volume, volume through 15:55]."""
    return [max(x[1] for x in bars), min(x[2] for x in bars), bars[-1][3], bars[0][4], sum(x[4] for x in bars[:77])]


def rsi2(c):
    """2-period RSI of the closes c (the last 12 are used, as in the backtest)."""
    ag = al = 0.0
    for i in range(1, len(c)):
        ch = c[i] - c[i - 1]; g, lo = max(ch, 0), max(-ch, 0)
        if i <= 2: ag += g / 2; al += lo / 2
        else: ag = (ag + g) / 2; al = (al + lo) / 2
    return 100.0 if al == 0 else 100 - 100 / (1 + ag / al)


def prev_session(day):
    """The trading session before `day`: the previous weekday that is not in paper.py's NO_TRADE list."""
    import datetime as _d
    x = _d.date.fromisoformat(day) - _d.timedelta(days=1)
    while x.weekday() >= 5 or x.isoformat() in P.NO_TRADE: x -= _d.timedelta(days=1)
    return x.isoformat()


def persist(what):
    """Commit and push the IBS state files at once, so a container restart cannot lose an open position's record (v5.2.54)."""
    import subprocess
    if os.environ.get('IBS_NO_GIT') or not os.path.isdir(os.path.join(ROOT, '.git')): return
    try:
        fs = [f for f in (STATE, DAILY, LOG) if os.path.exists(f)]
        subprocess.run(['git', '-C', ROOT, 'add'] + fs, check=False, capture_output=True, timeout=30)
        if subprocess.run(['git', '-C', ROOT, 'commit', '-qm', f'IBS state: {what}'] + ['--'] + fs, capture_output=True, timeout=30).returncode == 0:
            r = subprocess.run(['git', '-C', ROOT, 'push', '-q'], capture_output=True, timeout=60)
            if r.returncode != 0:                                      # another commit (the waiter log) moved the branch: rebase and push once more
                subprocess.run(['git', '-C', ROOT, 'pull', '-q', '--rebase', '--autostash'], capture_output=True, timeout=60); r = subprocess.run(['git', '-C', ROOT, 'push', '-q'], capture_output=True, timeout=60)
            print(f"  (state saved and {'pushed' if r.returncode == 0 else 'committed; PUSH FAILED - push by hand'})")
    except Exception as e: print(f"  WARNING: state not committed ({e}); commit and push archive/ibs_state.json by hand")


def check(store, day, strict=False):
    """Signals for `day` from the daily store. Returns {proxy: dict(ok, side, above, ibs, close, sma, n)}; side +1 long leg, -1 inverse leg."""
    out = {}
    for p in FAM_LEG:
        allp = sorted(d for d in store.get(p, {}) if d < day); prior = allp[-SMA:]
        if len(prior) < SMA: out[p] = dict(ok=False, n=len(prior)); continue
        if strict and prior[-1] != prev_session(day): out[p] = dict(ok=False, n=len(prior), stale=prior[-1]); continue      # the last session is missing: no signal from old data
        c = [store[p][d][2] for d in prior]; h, l, cl = store[p][prior[-1]][:3]
        ibs = (cl - l) / (h - l) if h > l else 0.5; sma = st.mean(c)
        side = 1 if (cl > sma and ibs < LO) else -1 if (cl <= sma and ibs > HI and day >= MIRROR_FROM) else 0
        kind = 'long' if side > 0 else 'mirror' if side < 0 else None; rsi = None; n50 = len(allp)
        if n50 >= DIP_SMA:
            c50 = [store[p][d][2] for d in allp[-DIP_SMA:]]; rsi = rsi2(c50[-12:])
            if side <= 0 and day >= DIP_FROM and c50[-1] > st.mean(c50) and rsi < DIP_RSI: side = 1; kind = 'dip'      # a dip signal outranks a mirror signal on the same proxy (as in the backtest)
        out[p] = dict(ok=side != 0, side=side, kind=kind, rsi=rsi, n50=n50, above=cl > sma, ibs=ibs, close=cl, sma=sma, n=len(prior), last=prior[-1], v0=st.mean(store[p][d][3] for d in prior))
    return out


def model(b, K, side=1, day=None, kind=None):
    """b: today's proxy bars (completed bars 0..K-1). Entry at the 9:35 open; side +1 = long leg, -1 = inverse leg (the proxy stop is above).
    MIRROR (side -1) from MIRROR_TRAIL['frm']: the 15-minute trail (v5.2.71). Returns dict(status, side, entry, stop, xbar, px, why, best)."""
    sp = stop_pct(kind, day); e = b[1][0]; stop = e * (1 - side * sp / 100); r = e * STOP_PCT / 100     # R stays 1% of the proxy (MIRROR trail units)
    tr = MIRROR_TRAIL if (side < 0 and day is not None and day >= MIRROR_TRAIL['frm']) else None; best = 0.0; leave = None
    v77 = day is not None and day >= V77_FROM; tp = e * (1 + DIP_TP_R / 100) if (v77 and kind == 'dip' and side > 0) else None
    lk = MIRROR_LOCK if (v77 and side < 0) else None; bestf = 0.0; locked = False
    for j in range(1, min(K, OUT_BAR)):
        o, h, l = b[j][0], b[j][1], b[j][2]
        if leave is not None:
            return dict(status='closed', side=side, entry=e, stop=stop, xbar=j, px=o, why='trail', best=best, locked=locked)
        if (l <= stop) if side > 0 else (h >= stop):
            return dict(status='closed', side=side, entry=e, stop=stop, xbar=j, px=min(stop, o) if side > 0 else max(stop, o), why='lock' if locked else 'stop', best=best, locked=locked)
        if tp and h >= tp:
            return dict(status='closed', side=side, entry=e, stop=stop, xbar=j, px=max(tp, o), why='target', best=best)
        if lk:
            bestf = max(bestf, ((h if side > 0 else l) - e) * side / r)
            if bestf >= lk[0] and not locked: stop = e + side * lk[1] * r; locked = True
        if tr and j % tr['g'] == 0:
            cr = (b[j][3] - e) * side / r; best = max(best, cr)
            if best >= tr['arm'] and cr <= best - tr['trail']: leave = j
    if leave is not None:     # the trail fired on the last completed bar: sell now (the next bar's open is the model price)
        return dict(status='closed', side=side, entry=e, stop=stop, xbar=leave + 1, px=b[leave][3], why='trail', best=best)
    if K >= OUT_BAR:
        return dict(status='closed', side=side, entry=e, stop=stop, xbar=OUT_BAR - 1, px=b[OUT_BAR][0] if K > OUT_BAR else b[OUT_BAR - 1][3], why='time')
    return dict(status='open', side=side, entry=e, stop=stop, xbar=None, px=b[K - 1][3], why=None, best=best, locked=locked)


def pct_leg(m): return LEV * m.get('side', 1) * (m['px'] / m['entry'] - 1) * 100 - COST


def leg_of(p, side): return FAM_LEG[p] if side > 0 else FAM_INV[p]


def args_days(argv):
    opts = {}
    while argv and argv[0].startswith('--'): opts[argv[0][2:]] = argv[1]; argv = argv[2:]
    raw = P.load(argv); days = sorted({d for s in raw.values() for d in s})
    return opts, raw, days


def update_store(raw, upto):
    """Add every full session before `upto` found in the dumps to the daily store."""
    store = jload(DAILY, {}); n = 0
    for p in list(FAM_LEG) + list(OVN_ADD):
        for d, bars in raw.get(p, {}).items():
            if d >= upto or len(bars) < 70: continue
            g = P.grid(bars, 78)
            if g:
                n += d not in store.setdefault(p, {}); store[p][d] = day_row(g)        # broker bars overwrite seeded rows
    jsave(DAILY, store); return store, n


def blocked(day):
    why = P.NO_TRADE.get(day)
    if jload(os.path.join(ROOT, 'archive', 'hwm.json'), {}).get('halted'): why = 'drawdown stop (A1.13)'
    return why


def cmd_signal(argv):
    opts, raw, days = args_days(argv); day = opts.get('day') or __import__('datetime').datetime.now(P.ET).date().isoformat()
    store, n = update_store(raw, day); sig = check(store, day, strict=True)
    print(f"IBS-TREND signal check for {day} (B6): LONG = above the {SMA}-session average close and prior-day IBS below {LO:.2f}; MIRROR = at or below it and IBS above {HI:.2f}. Daily store +{n} rows.")
    for p, s in sig.items():
        if s['n'] < SMA: print(f"  {p:<5} only {s['n']} prior sessions in the store, need {SMA}: fetch the 20-session baseline (C3) and rerun"); continue
        if s.get('stale'): print(f"  {p:<5} STALE: the store ends {s['stale']} but the last session was {prev_session(day)}. No signal from old data: fetch the 20-session baseline (C3) and rerun"); continue
        print(f"  {p:<5} {s['last']} close {s['close']:.2f} vs average {s['sma']:.2f} ({'above' if s['above'] else 'below'}), IBS {s['ibs']:.2f} RSI2 {('%.0f' % s['rsi']) if s['rsi'] is not None else 'n/a (' + str(s['n50']) + ' closes)'} -> {'SIGNAL ' + s['kind'] + ' -> ' + leg_of(p, s['side']) if s['ok'] else 'no'}")
    ok = [p for p, s in sig.items() if s['ok']]; state = jload(STATE, {})
    if state.get(day, {}).get('status') in ('open', 'closed', 'skipped'):
        print(f"  The record for {day} is already {state[day]['status']} ({state[day].get('proxy')} -> {state[day].get('ticker')}): NOT overwritten. Signals recomputed above are for information only."); return
    state[day] = dict(signals={p: dict(ibs=round(sig[p]['ibs'], 4), v0=sig[p]['v0'], side=sig[p]['side'], kind=sig[p]['kind']) for p in ok}, status='signal' if ok else 'none')
    jsave(STATE, state); persist('signal ' + day); why = blocked(day)
    if any(s.get('stale') or s['n'] < SMA for s in sig.values()): print("  WARNING: the check is INCOMPLETE for the proxies marked above. Do not report 'no signal' until it is rerun on fresh data.")
    if not ok: print("  NO IBS-TREND SIGNAL today. FADE and PULLBACK run as usual.")
    elif why: print(f"  IBS-TREND SIGNAL ({', '.join(ok)}) NOT TRADED: {why}.")
    else:
        print(f"  IBS-TREND SIGNAL TODAY: {', '.join(ok)}. Start a 9:35 waiter. If the USDG rule is ON (it is OFF since 2026-11-14), sell all USDG at 9:31. At 9:35 fetch C1.2 groups 1 and 2 (the proxies and every leg) and run "
              f"`python3 -I tools/live/ibs_trend.py enter --now 09:35 <dump>`. Start the afternoon waiters (B6.6).")


def cmd_enter(argv):
    opts, raw, days = args_days(argv); day = opts.get('day') or days[-1]; K = P.t2k(opts['now']) if 'now' in opts else None
    state = jload(STATE, {}); s = state.get(day)
    if not s or not s.get('signals'): print(f"IBS-TREND: no signal recorded for {day} (run `signal` in the morning research). No entry."); return
    if s.get('status') in ('open', 'closed', 'skipped'): print(f"IBS-TREND: today's trade is already {s['status']} ({s.get('proxy')} -> {s.get('ticker')}). No second entry."); return
    why = blocked(day)
    if why: print(f"IBS-TREND: signal not traded today: {why}."); s['status'] = 'skipped'; jsave(STATE, state); return
    best = None; store = jload(DAILY, {}) if day >= V72_FROM else {}
    q0 = P.grid(raw.get('QQQ', {}).get(day, {}), 1) if day >= V72_FROM else None
    for p, g in s['signals'].items():
        if day >= V72_FROM and g.get('kind') == 'mirror':
            if not q0: print(f"  {p}: MIRROR filter needs QQQ's 9:30 bar - refetch group 1 before acting (A1.6)"); continue
            qm = (q0[0][3] / q0[0][0] - 1) * 100
            if qm > MIRROR_QQQ_MAX: print(f"  {p}: MIRROR signal skipped (v5.2.72 B6.4a): QQQ rose {qm:+.2f}% in its first 5 minutes (limit {MIRROR_QQQ_MAX:+.2f}%)"); continue
        if day >= V72_FROM and g.get('kind') == 'dip':
            pr = sorted(d for d in store.get(p, {}) if d < day)
            if len(pr) >= 21:
                pc = store[p][pr[-1]][2]; avg = st.mean(store[p][d][2] for d in pr[-21:-1]); dv = (pc / avg - 1) * 100
                if dv < DIP_FLOOR: print(f"  {p}: DIP signal skipped (v5.2.72 B6.4a): prior close {dv:+.2f}% vs its 20-day average (floor {DIP_FLOOR:+.2f}%)"); continue
            if pr:
                h, l, c = store[p][pr[-1]][:3]; rg = (h - l) / c * 100
                if rg < DIP_RANGE_MIN: print(f"  {p}: DIP signal skipped (v5.2.73 B6.4a): prior day ({pr[-1]}) range {rg:.2f}% (minimum {DIP_RANGE_MIN:.2f}%)"); continue
            else: print(f"  {p}: DIP range filter has no prior daily row - run `signal` first (C3)")
        b = P.grid(raw.get(p, {}).get(day, {}), 2)
        if not b: print(f"  {p}: no 9:30 bar in the dump - refetch the proxies before acting (A1.6)"); continue
        k = K if K is not None else (max(raw[p][day]) - 570) // 5 + 1
        if k != 1: print(f"IBS-TREND: the entry slot is 9:35 only (bars completed {k}). Signal skipped today."); s['status'] = 'skipped'; jsave(STATE, state); return
        rv = b[0][4] / g['v0'] if g['v0'] else 0.0
        if day >= V80_FROM and g.get('kind') == 'long' and rv < LONG_RV_MIN:
            print(f"  {p:<5} IBS-LONG signal skipped (v5.2.80 B6.4a): first-bar relative volume {rv:.2f} (minimum {LONG_RV_MIN:.2f})"); continue
        print(f"  {p:<5} IBS {g['ibs']:.2f}, first-bar relative volume {rv:.2f}, 9:30 bar close {b[0][3]:.2f}")
        if best is None or rv > best[1]: best = (p, rv, b[0][3], g.get('side', 1))
    if not best:
        if day >= V72_FROM: s['status'] = 'skipped'; s['why'] = 'v5.2.72 entry filter'; jsave(STATE, state); persist('filtered ' + day); print("  LIVE ACTIONS: none (every signal filtered, B6.4a). No IBS-TREND trade today.")
        return
    p, rv, ref, side = best; leg = leg_of(p, side); lb = P.grid(raw.get(leg, {}).get(day, {}), 1); SP = stop_pct(s['signals'][p].get('kind'), day); LS = 1 - LEV * SP / 100
    s.update(status='open', proxy=p, ticker=leg, side=side, kind=s['signals'][p].get('kind'), k=1, xbar=None, ref=ref); jsave(STATE, state); persist('entry ' + day)
    print(f"  LIVE ACTIONS (only if the real account is flat; A1 safety checks first):")
    print(f"    ENTER IBS-TREND: buy {leg} now (marketable limit, B5.2 steps). {'Long' if side > 0 else 'MIRROR (inverse leg)'}: proxy {p} {ref:.2f}, proxy stop about {ref * (1 - side * SP / 100):.2f} ({SP:g}% of the proxy {'below' if side > 0 else 'above'} = {LEV * SP:g}% on {leg}).")
    kd = s['kind'] or ('long' if side > 0 else 'mirror'); fr = size_frac(SP, day, kd)
    if day >= V79_FROM: print(f"      size ({risk_cap.note(kd, day)}): {fr:.0%} of the account, shares = floor(min(buying power, {fr:.4f} x total value) / ask): the {LEV * SP:g}% leg stop then risks at most {risk_cap.cap(kd, day):g}% of the account. Whole shares, floor.")
    else: print(f"      size: 100% of cash (the cap); risk to the stop {LEV * SP:g}% of the position" + (" (v5.2.76 IBS-LONG 1.75% proxy stop)" if SP != STOP_PCT else " (B4.1: 3% risk)") + ". Whole shares, floor.")
    print(f"      after the fill F: one stop-market for ALL shares at F x {LS:.4f}, rounded down to the cent" + (f" (est. at {leg} {lb[0][3]:.2f}: stop {lb[0][3] * LS:.2f})" if lb else '') + ". No take-profit order.")
    if day >= V77_FROM and s['signals'][p].get('kind') == 'dip':
        print(f"      v5.2.77 DIP: place ONE OCO instead of the plain stop (GTC): stop F x {LS:.4f} (rounded down) and take-profit limit F x {1 + LEV * DIP_TP_R / 100:.2f} (proxy +{DIP_TP_R:g}% = +{LEV * DIP_TP_R:g}% on {leg}, rounded to the cent). Cancel it at 15:55.")
    if day >= V77_FROM and side < 0:
        print(f"      v5.2.77 MIRROR lock: once the proxy is {MIRROR_LOCK[0]:g}R in the trade's favour, `manage` prints MIRROR LOCK: move the stop to F x {1 + LEV * MIRROR_LOCK[1] / 100:.2f}.")
    print(f"      exit: sell everything at the 15:55 slot (B6.5). No FADE or PULLBACK entry while it is open (B4.4).")


def cmd_manage(argv):
    opts, raw, days = args_days(argv); day = opts.get('day') or days[-1]
    state = jload(STATE, {}); s = state.get(day)
    if not s or s.get('status') not in ('open', 'closed'): print(f"IBS-TREND: no position today ({s.get('status') if s else 'no signal'})."); return
    p, leg = s['proxy'], s['ticker']; bars = raw.get(p, {}).get(day)
    if not bars: print(f"IBS-TREND: no {p} bars for {day} in the dump - refetch; the resting stop protects the position (A4.5)."); return
    K = P.t2k(opts['now']) if 'now' in opts else (max(bars) - 570) // 5 + 1
    if K < 2: print(f"IBS-TREND {leg}: entered at 9:35, first management at 9:40."); return
    b = P.grid(bars, min(K, 78)); m = model(b, min(K, 78), s.get('side', 1), day, s.get('kind')); lnow = None; LS = 1 - LEV * stop_pct(s.get('kind'), day) / 100
    if leg in raw and day in raw[leg]: lg = P.grid(raw[leg][day], min(K, 78)); lnow = lg[-1][3] if lg else None
    if m['status'] == 'open' and m.get('locked'):
        print(f"  MIRROR LOCK (v5.2.77 B6.5b): the proxy reached +{MIRROR_LOCK[0]:g}R. If not done yet: cancel the resting stop and place ONE stop-market for ALL {leg} shares at F x {1 + LEV * MIRROR_LOCK[1] / 100:.2f} (rounded down to the cent), verify it rests.")
    if m['status'] == 'open':
        print(f"  HOLD IBS-TREND {leg} (proxy {p} entry {m['entry']:.2f}, model stop {m['stop']:.2f}, now {m['px']:.2f}, {pct_leg(m) + COST:+.2f}% on the leg)"
              + (f", {leg} {lnow:.2f}" if lnow else '') + f". Stop-market rests at F x {LS:.4f}. Sell at the 15:55 slot. No new entries."
              + (f" MIRROR trail (B6.5a): best 15-minute close {m['best']:.2f}R" + (f", exit on a 15-minute close at or under {m['best'] - MIRROR_TRAIL['trail']:+.2f}R" if m['best'] >= MIRROR_TRAIL['arm'] else f", arms at {MIRROR_TRAIL['arm']:g}R")
                 if s.get('side', 1) < 0 and day >= MIRROR_TRAIL['frm'] else ''))
        return
    first = s.get('status') == 'open'
    if first:
        s.update(status='closed', xbar=m['xbar'], why=m['why']); jsave(STATE, state)
        new = not os.path.exists(LOG)
        with open(LOG, 'a', newline='') as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            if new: w.writeheader()
            w.writerow(dict(day=day, system='IBS', side=s.get('kind') or ('long' if s.get('side', 1) > 0 else 'mirror'), proxy=p, ticker=leg, ibs=s['signals'][p]['ibs'], entry_time='9:35', entry_px_proxy=f"{m['entry']:.4f}", stop_proxy=f"{m['stop']:.4f}",
                            exit_time=P.k2t(m['xbar'] + (1 if m['why'] == 'time' else 0)), exit_px_proxy=f"{m['px']:.4f}", exit_reason=m['why'], pct_leg=f"{pct_leg(m):.3f}"))
    if m['why'] == 'target':
        print(f"  DIP TARGET (v5.2.77 B6.5b): proxy {p} reached +{DIP_TP_R:g}% ({m['px']:.2f}). The OCO take-profit should have filled: verify flat (get_equity_orders); if shares remain, sell all now (marketable limit). Model {pct_leg(m):+.2f}% on the leg. No new entry today.")
    elif m['why'] == 'lock':
        print(f"  MIRROR LOCK STOP (v5.2.77): proxy {p} came back to the +{MIRROR_LOCK[1]:g}R stop ({m['stop']:.2f}). Verify the F x {1 + LEV * MIRROR_LOCK[1] / 100:.2f} stop filled; if shares remain, sell all now. Model {pct_leg(m):+.2f}% on the leg. No new entry today.")
    elif m['why'] == 'trail':
        tr = MIRROR_TRAIL
        print(f"  MIRROR TRAIL EXIT (v5.2.71, B6.5a): the {P.k2t(m['xbar'] - 1)} 15-minute close is {tr['trail']:g}R under the best close ({m['best']:.2f}R up). Cancel the resting stop, "
              f"sell ALL {leg} now (marketable limit), verify flat, log. Model {pct_leg(m):+.2f}% on the leg. No new entry today (B6.6).")
    elif m['why'] == 'time':
        print(f"  IBS EXIT (15:55, B6.5): cancel the resting stop, sell ALL {leg} now (marketable limit), verify flat, then buy USDG only if the rule is ON (B4.8). Model {pct_leg(m):+.2f}% on the leg.")
    else:
        print(f"  IBS-TREND model STOPPED at {P.k2t(m['xbar'])} (proxy {p} touched {m['stop']:.2f}); model {pct_leg(m):+.2f}% on the leg. Check the real stop filled (get_equity_orders). "
              f"If the real position is still open, leave the resting stop and sell at 15:55. No new entry today (B6.6): once flat (buy USDG only if the rule is ON) the remaining slots are one-line checks.")
    if first: print(f"  logged the model trade to archive/ibs_trades.csv"); persist('exit ' + day)


def cmd_replay(argv):
    global MIRROR_FROM, DIP_FROM
    if '--overnight' in argv:
        argv = [x for x in argv if x != '--overnight']; return replay_overnight(json.load(gzip.open(argv[0], 'rt')), argv[1] if len(argv) > 1 else '0000', argv[2] if len(argv) > 2 else '9999')
    if '--dip' in argv: argv = [x for x in argv if x != '--dip']; DIP_FROM = '0000'
    if '--mirror' in argv: argv = [x for x in argv if x != '--mirror']; MIRROR_FROM = '0000'
    raw = json.load(gzip.open(argv[0], 'rt')); a = argv[1] if len(argv) > 1 else '0000'; z = argv[2] if len(argv) > 2 else '9999'
    days = sorted(d for d in raw['QQQ'] if len(raw['QQQ'][d]) >= 78); store = {p: {} for p in LEG}; by = {}; n = 0

    def bars(p, d):
        r = raw[p].get(d)
        if not r or len(r) < 78: return None
        return [tuple(x[1:]) for x in r[:78]]
    for d in days:
        sig = check(store, d); best = None
        if a <= d <= z:
            for p, s in sig.items():
                b = bars(p, d)
                if s['ok'] and b:
                    rv = b[0][4] / s['v0'] if s['v0'] else 0.0
                    if best is None or rv > best[1]: best = (p, rv, b, s['side'])
            if best:
                m = model(best[2], 78, best[3], d); g = pct_leg(m); by[d[:4]] = by.get(d[:4], 1.0) * (1 + min(1.0, 3.0 / (LEV * STOP_PCT)) * g / 100); n += 1
        for p in LEG:
            b = bars(p, d)
            if b: store[p][d] = day_row(b)
    print(f"IBS-TREND replay {a}..{z}: {n} trades (one a day). Year returns, full cash: " + ', '.join(f"{y} {(v - 1) * 100:+.1f}%" for y, v in sorted(by.items())))


# ------------------------------------------------------------------ B7: the overnight leg (v5.2.52, governor 2026-11-14)
OVN_SIZE, OVN_STOP, OVN_FROM = 0.5, 0.90, '2026-11-16'      # share of cash; disaster stop as a share of the fill; first entry day


def ovn_pick(store, bars_by_proxy, day, strict=False):
    """15:55 check. bars_by_proxy: {proxy: today's completed bars through 15:55}. LONG signal only: the 15:55 price above the average of
    the last 20 closes (19 stored + now) and in the bottom 10% of today's range. Returns one row per proxy; `ok` marks a signal."""
    out = []
    for p in ovn_proxies(day):
        b = bars_by_proxy.get(p); prior = sorted(d for d in store.get(p, {}) if d < day)
        if not b or len(prior) < SMA or (strict and prior[-1] != prev_session(day)): continue
        c = b[-1][3]; H = max(x[1] for x in b); L = min(x[2] for x in b)
        if H <= L: continue
        c20 = [store[p][d][2] for d in prior[-(SMA - 1):]] + [c]; vv = [store[p][d][4] for d in prior[-20:] if len(store[p][d]) > 4]
        out.append(dict(p=p, c=c, ibs=(c - L) / (H - L), sma=st.mean(c20), up=c > st.mean(c20), rv=(sum(x[4] for x in b) / st.mean(vv)) if vv else 0.0))
        out[-1]['ok'] = out[-1]['up'] and out[-1]['ibs'] < LO
    return out


def cmd_ovn_signal(argv):
    opts, raw, days = args_days(argv); day = opts.get('day') or days[-1]
    K = P.t2k(opts['now']) if 'now' in opts else max((max(raw[p][day]) - 570) // 5 + 1 for p in LEG if day in raw.get(p, {}))
    if not 76 <= K <= 78: print(f"OVERNIGHT (B7): the check runs at the 15:55 slot only (bars completed {K}). No entry."); return
    K = min(K, 77); store, _ = update_store(raw, day); state = jload(STATE, {}); ovn = state.setdefault('overnight', {})
    if any(v.get('status') == 'open' for v in ovn.values()): print("OVERNIGHT (B7): a position from an earlier day is still open. No second entry."); return
    why = blocked(day) or ('before the start date' if day < OVN_FROM else None)
    nxt = __import__('datetime').date.fromisoformat(day) + __import__('datetime').timedelta(days=1)
    while nxt.weekday() >= 5: nxt += __import__('datetime').timedelta(days=1)
    if not why and nxt.isoformat() in P.NO_TRADE: why = f"the next session {nxt.isoformat()} is {P.NO_TRADE[nxt.isoformat()]}: no trading, so no overnight hold (B7.4)"
    rows = ovn_pick(store, {p: P.grid(raw[p][day], K) for p in ovn_proxies(day) if day in raw.get(p, {})}, day, strict=True)
    nexp = len(ovn_proxies(day))
    if len(rows) < nexp: print(f"  WARNING: only {len(rows)} of {nexp} proxies could be checked (missing bars, or the daily store does not end at {prev_session(day)}). Refetch groups 1, 2 and 5 (FXI); if the store is stale run `signal` on the 20-session baseline first.")
    print(f"OVERNIGHT check for {day} at 15:55 (B7): the 15:55 price above the {SMA}-close average and in the bottom {LO:.0%} of today's range.")
    for r in rows: print(f"  {r['p']:<5} {r['c']:.2f} vs average {r['sma']:.2f} ({'above' if r['up'] else 'below'}), position in range {r['ibs']:.2f}, relative volume {r['rv']:.2f} -> {'SIGNAL' if r['ok'] else 'no'}")
    ok = [r for r in rows if r['ok']]
    if not ok: print("  NO OVERNIGHT ENTRY tonight."); return
    if why: print(f"  OVERNIGHT SIGNAL NOT TRADED: {why}."); return
    r = max(ok, key=lambda x: x['rv']); leg = OVN_LEG[r['p']]; ovn[day] = dict(proxy=r['p'], ticker=leg, ref=r['c'], status='open'); jsave(STATE, state); persist('overnight entry ' + day)
    print("  LIVE ACTIONS (only if the real account is flat; A1 safety checks first):")
    print(f"    ENTER OVERNIGHT: buy {leg} now (marketable limit, B5.2 steps) with {OVN_SIZE:.0%} of cash: shares = floor({OVN_SIZE} x buying power / ask). If the USDG rule is ON, sell USDG for that amount first (B4.8 peg guard).")
    print(f"      after the fill F: one GTC stop-market for all shares at F x {OVN_STOP:.2f}, rounded down to the cent (a disaster stop: it only works in regular hours).")
    print(f"      exit: sell everything at the next session's 9:35 slot (B7.5). Proxy {r['p']} {r['c']:.2f}.")


def cmd_ovn_exit(argv):
    opts, raw, days = args_days(argv); day = opts.get('day') or days[-1]; state = jload(STATE, {}); ovn = state.get('overnight', {})
    held = sorted(d for d, v in ovn.items() if v.get('status') == 'open' and d < day)
    if not held: print("OVERNIGHT (B7): no overnight position to exit."); return
    e = ovn[held[-1]]; p, leg = e['proxy'], e['ticker']; bars = raw.get(p, {}).get(day)
    if not bars: print(f"OVERNIGHT (B7): no {p} bars for {day} in the dump. Sell ALL {leg} now anyway (B7.5): the exit does not wait for data."); return
    K = P.t2k(opts['now']) if 'now' in opts else (max(bars) - 570) // 5 + 1; b = P.grid(bars, max(K, 1)); px = b[1][0] if len(b) > 1 else b[0][3]
    pct = LEV * (px / e['ref'] - 1) * 100 - COST; e.update(status='closed', exit_day=day, pct=round(pct, 3)); jsave(STATE, state)
    new = not os.path.exists(LOG)
    with open(LOG, 'a', newline='') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new: w.writeheader()
        w.writerow(dict(day=day, system='OVN', side='overnight', proxy=p, ticker=leg, ibs='', entry_time=f"{held[-1]} 15:55", entry_px_proxy=f"{e['ref']:.4f}", stop_proxy='',
                        exit_time='9:35', exit_px_proxy=f"{px:.4f}", exit_reason='time', pct_leg=f"{pct:.3f}"))
    t = state.get(day, {})
    if t.get('status') == 'open' and t.get('ticker') == leg:
        print(f"  OVERNIGHT KEEP (B7.5): today's IBS-TREND entry is the same leg {leg}. Keep the shares, cancel the overnight stop, buy up to the full B6 size, and place ONE stop-market for all shares at (the 9:35 fill) x {1 - LEV * stop_pct(t.get('kind'), day) / 100:.4f}. Model overnight leg {pct:+.2f}%.")
    else:
        print(f"  OVERNIGHT EXIT (9:35, B7.5): cancel the resting stop, sell ALL {leg} now (marketable limit), verify flat. Then act on any IBS-TREND entry (buy USDG only if the rule is ON, B4.8). Model overnight leg {pct:+.2f}%.")
    print("  logged the model trade to archive/ibs_trades.csv"); persist('overnight exit ' + day)


def cmd_skip(argv):
    """skip [--day D] day|overnight REASON: the real entry was not made (A1 block, late, order failed). The model record drops it too."""
    opts = {}
    while argv and argv[0].startswith('--'): opts[argv[0][2:]] = argv[1]; argv = argv[2:]
    day = opts.get('day') or __import__('datetime').datetime.now(P.ET).date().isoformat(); which = argv[0] if argv else 'day'; why = ' '.join(argv[1:]) or 'not entered'
    state = jload(STATE, {}); e = state.get('overnight', {}).get(day) if which == 'overnight' else state.get(day)
    if not e or e.get('status') != 'open': print(f"IBS-TREND skip: no open {which} entry for {day}."); return
    e.update(status='skipped', why=why); jsave(STATE, state); persist(f'skip {which} {day}'); print(f"  {which} entry {day} marked skipped ({why}). FADE and PULLBACK are free again today." if which != 'overnight' else f"  overnight entry {day} marked skipped ({why}).")


def cmd_status(argv):
    """status [--day D]: today's signal record, the day trade, any overnight position and the last 5 model trades. Read-only."""
    opts = {}
    while argv and argv[0].startswith('--'): opts[argv[0][2:]] = argv[1]; argv = argv[2:]
    day = opts.get('day') or __import__('datetime').datetime.now(P.ET).date().isoformat(); state = jload(STATE, {}); t = state.get(day)
    print(f"IBS status for {day}: " + ('no record (run `signal`)' if not t else f"{t.get('status')}" + (f" | signals {', '.join(t.get('signals', {})) or 'none'}" if t.get('signals') is not None else '') + (f" | {t.get('proxy')} -> {t.get('ticker')} ({t.get('kind')})" if t.get('proxy') else '')))
    for d, v in sorted(state.get('overnight', {}).items())[-3:]: print(f"  overnight {d}: {v.get('status')} {v.get('ticker', '')} ref {v.get('ref', '')}" + (f" exit {v.get('exit_day')} {v.get('pct')}%" if v.get('exit_day') else ''))
    if os.path.exists(LOG):
        rs = list(csv.DictReader(open(LOG)))[-5:]; print(f"  model trades logged: {len(list(csv.DictReader(open(LOG))))}; last: " + '; '.join(f"{r['day']} {r['system']}/{r['side']} {r['ticker']} {float(r['pct_leg']):+.2f}%" for r in rs))


def replay_overnight(raw, a, z):
    days = sorted(d for d in raw['QQQ'] if len(raw['QQQ'][d]) >= 78); store = {p: {} for p in LEG}; by = {}; n = 0; prev = None

    def bars(p, d):
        r = raw[p].get(d)
        return [tuple(x[1:]) for x in r[:78]] if r and len(r) >= 78 else None
    for d in days:
        if prev and a <= d <= z:                                    # sell last night's position at today's 9:35 open
            p, ref = prev; b = bars(p, d)
            if b: g = LEV * (b[1][0] / ref - 1) * 100 - COST; by[d[:4]] = by.get(d[:4], 1.0) * (1 + g / 100); n += 1
        prev = None
        ok = [r for r in ovn_pick(store, {p: (bars(p, d) or [])[:77] for p in LEG}, d) if r['ok']]
        if ok: r = max(ok, key=lambda x: x['rv']); prev = (r['p'], r['c'])
        for p in LEG:
            b = bars(p, d)
            if b: store[p][d] = day_row(b)
    print(f"OVERNIGHT replay {a}..{z}: {n} nights. Year returns at FULL size (live size is {OVN_SIZE:.0%}): " + ', '.join(f"{y} {(v - 1) * 100:+.1f}%" for y, v in sorted(by.items())))


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    {'signal': cmd_signal, 'enter': cmd_enter, 'manage': cmd_manage, 'replay': cmd_replay, 'ovn-signal': cmd_ovn_signal, 'ovn-exit': cmd_ovn_exit, 'skip': cmd_skip, 'status': cmd_status}.get(cmd, lambda a: print(__doc__))(sys.argv[2:])
