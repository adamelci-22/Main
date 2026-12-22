#!/usr/bin/env python3
"""Self-improvement loop for EVERY system (RULEBOOK D4.2, v5.2.81; governor 2026-12-02: 15 live trades, one tweak paper-tested for 5 trades, request the push if better, reset, repeat).

For each system the loop counts real live trades since the cycle start (`since`, reset to 2026-12-02 for all six). While it counts, every candidate setting of
that system runs in SHADOW beside the live rule on each complete session (no orders): the candidate and the live rule replay the same day from the same signals and
bars, and the paired difference (candidate minus live, % of the account) is recorded. At 15 live trades the loop prints a REVIEW PACKET: the live numbers, the
shadow table, and a verdict per candidate. It changes nothing: a candidate goes live only by the governor's written instruction (and D3.6, the change freeze).
PULLBACK keeps its own champion/challenger machinery (improve.py, D4.1) and is counted here too, so all six counters read the same way.

    improve_all.py tick                 13:30 close, AFTER extend_live.py: shadow-run every complete session not yet recorded, print counters, alerts and any REVIEW PACKET
    improve_all.py status               counters and the shadow table (no recording)
    improve_all.py check                fidelity: each shadow replay with the live settings must equal the live code (ibs_trend.model, relval.model_exit) on every stored session
    improve_all.py counters [OUT.json]  write the counters for the scorecard artifact (default archive/improve/counters.json)
    improve_all.py trial SYSTEM CAND "why"        after 15 trades: paper-test ONE candidate for 5 live trades (no orders); BETTER at 5 = PUSH REQUEST
    improve_all.py reset SYSTEM|all --note "..."    GOVERNOR: close the review and restart the count at the next trading day
Files: archive/improve/all_cycle.json (cycle start per system), shadow_all.csv (the paired daily results), all_ledger.jsonl (events), counters.json.
Data: tools/backtest/data/live_5m.json.gz (extend_live.py adds each complete session; the 13:30 fetch must include groups 4 and 5), archive/ibs_daily.json,
archive/relval_daily.json (the daily stores the live signals use). A session is evaluated the day after it, once the file holds all of it."""
import csv, datetime as dt, gzip, json, os, random, statistics as st, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE)); sys.path.insert(0, HERE)
IDIR = os.environ.get('IMPROVE_ALL_DIR') or os.path.join(ROOT, 'archive', 'improve')
CYC, SHADOW, LEDGER, COUNT = (os.path.join(IDIR, n) for n in ('all_cycle.json', 'shadow_all.csv', 'all_ledger.jsonl', 'counters.json'))
DATA = os.path.join(ROOT, 'tools', 'backtest', 'data', 'live_5m.json.gz'); TRADES = os.path.join(ROOT, 'archive', 'live_trades.csv')
TARGET, TRIAL, RESET = 15, 5, '2026-12-02'   # governor 2026-12-02: 15 live trades, then one tweak is paper-tested for 5 trades, then the change is requested or dropped, and the count restarts
SYSTEMS = ['PULLBACK', 'RELVAL', 'IBS-LONG', 'MIRROR', 'DIP', 'OVERNIGHT']; SHADOWED = ['RELVAL', 'IBS-LONG', 'MIRROR', 'DIP', 'OVERNIGHT']
DIFF_PCT = 0.20            # a candidate is BETTER when the paired total beats the live rule by at least 0.20% of the account (D4.4) and its 5th-percentile bootstrap total is above 0
HDR = ['day', 'system', 'cand', 'live_trade', 'cand_trade', 'live_pct', 'cand_pct', 'live_pick', 'cand_pick', 'differs']
import paper as P, ibs_trend as I, relval as R, risk_cap

# ------------------------------------------------------------------ the live settings (read from the live code, so they cannot drift) and the candidates
LIVE = dict(stop_long=I.IBS_LONG_STOP, stop_mirror=I.STOP_PCT, stop_dip=I.STOP_PCT, long_tp=None, dip_tp=I.DIP_TP_R, mir_lock=I.MIRROR_LOCK,
            mir_trail=(I.MIRROR_TRAIL['g'], I.MIRROR_TRAIL['arm'], I.MIRROR_TRAIL['trail']), long_rv_min=getattr(I, 'LONG_RV_MIN', 0.0), long_ibs_max=None,
            mir_qqq_max=I.MIRROR_QQQ_MAX, dip_floor=I.DIP_FLOOR, dip_range_min=I.DIP_RANGE_MIN, tg=R.TG, sm=R.SM, ksd=R.KSD, inv_base=0.5, ovn_exit=1, ovn_ibs=I.LO)
CANDS = {
    'IBS-LONG': [('stop 1.5%', dict(stop_long=1.5)), ('stop 2.0%', dict(stop_long=2.0)), ('take all at +2R', dict(long_tp=2.0)), ('take all at +3R', dict(long_tp=3.0)),
                 ('volume floor 0.75', dict(long_rv_min=0.75)), ('volume floor 1.5', dict(long_rv_min=1.5)), ('IBS under 0.05', dict(long_ibs_max=0.05))],
    'MIRROR': [('lock after +1.5R', dict(mir_lock=(1.5, 1.0))), ('lock after +2.5R', dict(mir_lock=(2.5, 1.0))), ('trail 0.5R', dict(mir_trail=(3, 0.5, 0.5))), ('trail 1.0R', dict(mir_trail=(3, 0.5, 1.0))),
               ('QQQ first bar under 0.10%', dict(mir_qqq_max=0.10)), ('QQQ first bar under 0.25%', dict(mir_qqq_max=0.25)), ('stop 0.75%', dict(stop_mirror=0.75)), ('stop 1.25%', dict(stop_mirror=1.25))],
    'DIP': [('take all at +1.5R', dict(dip_tp=1.5)), ('take all at +3R', dict(dip_tp=3.0)), ('stop 0.75%', dict(stop_dip=0.75)), ('stop 1.25%', dict(stop_dip=1.25)),
            ('floor -3.0%', dict(dip_floor=-3.0)), ('floor -4.0%', dict(dip_floor=-4.0)), ('range under 0.8%', dict(dip_range_min=0.8)), ('range under 1.1%', dict(dip_range_min=1.1))],
    'RELVAL': [('target 0.4 gap', dict(tg=0.4)), ('target 0.6 gap', dict(tg=0.6)), ('stop 0.75 gap', dict(sm=0.75)), ('stop 1.25 gap', dict(sm=1.25)), ('trigger 2.0 sd', dict(ksd=2.0)),
               ('trigger 3.0 sd', dict(ksd=3.0)), ('inverse leg 25%', dict(inv_base=0.25)), ('inverse leg 75%', dict(inv_base=0.75)), ('inverse leg 100%', dict(inv_base=1.0))],
    'OVERNIGHT': [('sell at 9:30', dict(ovn_exit=0)), ('sell at 9:45', dict(ovn_exit=3)), ('sell at 10:00', dict(ovn_exit=6)), ('IBS under 0.05', dict(ovn_ibs=0.05)), ('IBS under 0.15', dict(ovn_ibs=0.15))],
}


# ------------------------------------------------------------------ data
def jload(p, d):
    try: return json.load(open(p))
    except Exception: return d


def load_5m():
    try: return json.load(gzip.open(DATA, 'rt'))
    except Exception: return {}


def bars(d5, sym, day, n=78):
    r = d5.get(sym, {}).get(day)
    return [tuple(x[1:]) for x in r[:n]] if r and len(r) >= n else None


def complete_days(d5): return sorted(d for d, r in d5.get('QQQ', {}).items() if len(r) >= 78)


# ------------------------------------------------------------------ IBS-TREND family replay (signals, filters, ranking and exits as ibs_trend.cmd_enter and model do)
def sim_ibs(b, side, kind, prm):
    """The model() loop of ibs_trend.py with the settings in prm, over a full session (K = 78). Returns (entry, exit price, reason)."""
    sp = prm['stop_' + kind]; e = b[1][0]; stop = e * (1 - side * sp / 100); r = e * I.STOP_PCT / 100
    tr = prm['mir_trail'] if side < 0 else None; best = 0.0; leave = None
    tp = e * (1 + prm['dip_tp'] / 100) if (kind == 'dip' and side > 0 and prm['dip_tp']) else e * (1 + prm['long_tp'] / 100) if (kind == 'long' and side > 0 and prm['long_tp']) else None
    lk = prm['mir_lock'] if (side < 0 and prm['mir_lock']) else None; bestf = 0.0; locked = False
    for j in range(1, I.OUT_BAR):
        o, h, l = b[j][0], b[j][1], b[j][2]
        if leave is not None: return e, o, 'trail'
        if (l <= stop) if side > 0 else (h >= stop): return e, (min(stop, o) if side > 0 else max(stop, o)), 'lock' if locked else 'stop'
        if tp and h >= tp: return e, max(tp, o), 'target'
        if lk:
            bestf = max(bestf, ((h if side > 0 else l) - e) * side / r)
            if bestf >= lk[0] and not locked: stop = e + side * lk[1] * r; locked = True
        if tr and j % tr[0] == 0:
            cr = (b[j][3] - e) * side / r; best = max(best, cr)
            if best >= tr[1] and cr <= best - tr[2]: leave = j
    if leave is not None: return e, b[leave][3], 'trail'
    return e, b[I.OUT_BAR][0], 'time'


def ibs_day(store, d5, day, prm):
    sig = I.check(store, day); best = None
    for p, s in sig.items():
        if not s.get('ok'): continue
        b = bars(d5, p, day)
        if not b: continue
        kind = s['kind']; rv = b[0][4] / s['v0'] if s['v0'] else 0.0
        if kind == 'mirror':
            q = bars(d5, 'QQQ', day)
            if not q or (q[0][3] / q[0][0] - 1) * 100 > prm['mir_qqq_max']: continue
        elif kind == 'dip':
            pr = sorted(d for d in store.get(p, {}) if d < day)
            if len(pr) >= 21:
                pc = store[p][pr[-1]][2]; avg = st.mean(store[p][d][2] for d in pr[-21:-1])
                if (pc / avg - 1) * 100 < prm['dip_floor']: continue
            if pr:
                h, l, c = store[p][pr[-1]][:3]
                if (h - l) / c * 100 < prm['dip_range_min']: continue
        else:
            if rv < prm['long_rv_min']: continue
            if prm['long_ibs_max'] is not None and s['ibs'] >= prm['long_ibs_max']: continue
        if best is None or rv > best[1]: best = (p, rv, s, b)
    if not best: return None
    p, rv, s, b = best; kind, side = s['kind'], s['side']; e, px, why = sim_ibs(b, side, kind, prm)
    leg = I.LEV * side * (px / e - 1) * 100 - I.COST; frac = min(1.0, risk_cap.cap(kind, day) / (I.LEV * prm['stop_' + kind]))
    return dict(kind=kind, pick=f"{p}:{kind}", leg=leg, pct=frac * leg, why=why)


# ------------------------------------------------------------------ RELVAL replay (relval.first_trigger, model_exit and the B8.5 size)
def rel_trigger(pb, qb, sd, ksd):
    if sd is None: return None
    for j in range(R.A, R.Z):
        rp = pb[j][3] / pb[0][0] - qb[j][3] / qb[0][0]
        if abs(rp) * 100 >= R.XM and abs(rp) >= ksd * sd: return j, rp
    return None


def sim_rel(pb, k, rp, tg, sm):
    s = -1 if rp > 0 else 1; e = pb[k][0]; gap = abs(rp) * e; stop = e - s * sm * gap; T = e + s * tg * gap
    for j in range(k, R.OUT_BAR + 1):
        o, h, l, c, v = pb[j]
        if j == R.OUT_BAR: return e, o, 'time 15:55'
        fav, adv = (h, l) if s > 0 else (l, h)
        if (adv - stop) * s <= 0: return e, (stop if (o - stop) * s >= 0 else o), 'stop'
        if (fav - T) * s >= 0: return e, (T if (o - T) * s <= 0 else o), 'target'
    return e, pb[-1][3], 'time'


def rel_day(store, d5, day, prm):
    tb = {p: bars(d5, p, day) for p in R.proxies(day)}; qb = bars(d5, R.REF, day)
    if not qb: return None
    base = jload(os.path.join(ROOT, 'archive', f'paper_rvol_{day}.json'), {}).get('base'); trig = []
    for p in R.proxies(day):
        pb = tb.get(p)
        if not pb: continue
        sd = R.sd_today(store, p, day)[0]; ft = rel_trigger(pb, qb, sd, prm['ksd'])
        if ft: trig.append((ft[0], p, ft[1], pb))
    if not trig: return None
    j0 = min(x[0] for x in trig); same = [x for x in trig if x[0] == j0]
    j, p, rp, pb = max(same, key=lambda x: P.rvol(tb, base, x[1], x[0] + 1))
    e, px, why = sim_rel(pb, j + 1, rp, prm['tg'], prm['sm']); s = -1 if rp > 0 else 1; L = R.lev(p)
    leg = L * s * (px / e - 1) * 100 - R.COST; lr = L * abs(rp) * 100 * prm['sm']
    frac = min(prm['inv_base'] if s < 0 else 1.0, risk_cap.cap('RELVAL', day) / lr)
    return dict(pick=f"{p}:{'inv' if s < 0 else 'long'}", leg=leg, pct=frac * leg, why=why)


# ------------------------------------------------------------------ OVERNIGHT replay (ibs_trend.ovn_pick at 15:55, sold at the chosen open of the next session)
def next_session(day):
    x = dt.date.fromisoformat(day) + dt.timedelta(days=1)
    while x.weekday() >= 5: x += dt.timedelta(days=1)
    return x.isoformat()


def ovn_day(store, d5, day, prm):
    nxt = next_session(day)
    if nxt in P.NO_TRADE: return None
    rows = I.ovn_pick(store, {p: bars(d5, p, day, 77) for p in I.ovn_proxies(day) if bars(d5, p, day, 77)}, day)
    ok = [r for r in rows if r['up'] and r['ibs'] < prm['ovn_ibs']]
    if not ok: return None
    r = max(ok, key=lambda x: x['rv']); nb = bars(d5, r['p'], nxt)
    if not nb: return 'wait'
    px = nb[prm['ovn_exit']][0]; leg = I.LEV * (px / r['c'] - 1) * 100 - I.COST
    return dict(pick=f"{r['p']}", leg=leg, pct=I.OVN_SIZE * leg, why='open')


def run(system, store, d5, day, prm):
    return {'IBS-LONG': ibs_day, 'MIRROR': ibs_day, 'DIP': ibs_day, 'RELVAL': rel_day, 'OVERNIGHT': ovn_day}[system](store, d5, day, prm)


def merged(c): return {**LIVE, **c}


# ------------------------------------------------------------------ cycle, counters and shadow records
def cycle():
    c = jload(CYC, {})
    for s in SYSTEMS: c.setdefault(s, dict(since=RESET, cycle=1))
    return c


def save_cycle(c): os.makedirs(IDIR, exist_ok=True); json.dump(c, open(CYC, 'w'), indent=1, sort_keys=True); open(CYC, 'a').write('\n')


def ledger(event, **kw):
    os.makedirs(IDIR, exist_ok=True)
    with open(LEDGER, 'a') as f: f.write(json.dumps(dict(ts=dt.datetime.now(P.ET).isoformat(timespec='seconds'), event=event, **kw)) + '\n')


def shadow_rows():
    return list(csv.DictReader(open(SHADOW))) if os.path.exists(SHADOW) else []


def real_trades(system, since):
    out = []
    try:
        for r in csv.DictReader(open(TRADES)):
            if r['system'].strip().upper() == system and r['date'] >= since:
                try: out.append(dict(day=r['date'], pct=float(r['acct_pct'])))
                except Exception: pass
    except FileNotFoundError: pass
    return out


def pf(x):
    gl = -sum(v for v in x if v < 0); return (sum(v for v in x if v > 0) / gl) if gl else None


def live_stats(rows):
    x = [r['pct'] for r in rows]
    if not x: return dict(n=0)
    return dict(n=len(x), win=100 * sum(v > 0 for v in x) / len(x), pf=pf(x), avg=st.mean(x), worst=min(x), total=sum(x))


def boot_lb(deltas, n=2000, seed=11):
    """5th percentile of the paired total over resamples of the cycle's days (zeros included)."""
    if not deltas: return 0.0
    rng = random.Random(seed); tot = sorted(sum(rng.choice(deltas) for _ in deltas) for _ in range(n)); return tot[int(0.05 * n)]


def candidate_table(system, since):
    rows = [r for r in shadow_rows() if r['system'] == system and r['day'] >= since]; out = []
    for name, _ in CANDS.get(system, []):
        rs = sorted((r for r in rows if r['cand'] == name), key=lambda r: r['day']); d = [float(r['cand_pct']) - float(r['live_pct']) for r in rs]
        tot = sum(d); lb = boot_lb(d); nd = sum(1 for r in rs if r['differs'] == '1')
        verdict = 'BETTER' if tot >= DIFF_PCT and lb > 0 else 'WORSE' if tot <= -DIFF_PCT else 'no difference'
        out.append(dict(cand=name, days=len(rs), differed=nd, delta=round(tot, 3), lb=round(lb, 3), verdict=verdict))
    return sorted(out, key=lambda x: -x['delta'])


def cand_since(s):
    c = cycle()[s]; return c.get('trial_since') if c.get('phase') in ('trial', 'decided') else c['since']


def counters():
    c = cycle(); out = []; pbc = jload(os.path.join(ROOT, 'archive', 'improve', 'cycle.json'), {}).get('pb', {})
    for s in SYSTEMS:
        since = c[s]['since']; lt = live_stats(real_trades(s, since)); n = lt['n']; ph = c[s].get('phase', 'count'); tgt = TARGET; state = 'REVIEW DUE' if n >= TARGET else 'counting'
        if s != 'PULLBACK' and ph in ('trial', 'decided'):
            n = len(real_trades(s, c[s]['trial_since'])); tgt = TRIAL
            state = f"paper trial {c[s]['cand']}" if ph == 'trial' else ('PUSH REQUEST ' + c[s]['cand'] if c[s].get('result') == 'BETTER' else 'trial done, keep live rule')
        row = dict(system=s, n=min(n, tgt) if ph != 'count' else n, target=tgt, pct=min(100, round(100 * n / tgt)), since=since, cycle=c[s].get('cycle', 1), state=state,
                   live_win=round(lt.get('win', 0), 1) if n else None, live_pf=round(lt['pf'], 2) if n and lt.get('pf') else None, live_avg=round(lt.get('avg', 0), 3) if n else None)
        if s == 'PULLBACK': row.update(shadow_days=None, best=None, best_delta=None, verdict=None, note=f"D4 loop (improve.py): {pbc.get('state', '?')}")
        else:
            t = candidate_table(s, cand_since(s)); row['shadow_days'] = t[0]['days'] if t else 0
            row.update(best=t[0]['cand'] if t and t[0]['days'] else None, best_delta=t[0]['delta'] if t and t[0]['days'] else None, verdict=t[0]['verdict'] if t and t[0]['days'] else None, note='shadow candidates beside the live rule')
        out.append(row)
    return dict(generated=dt.datetime.now(P.ET).isoformat(timespec='minutes'), target=TARGET, systems=out)


# ------------------------------------------------------------------ commands
def evaluate(d5):
    store_i, store_r = jload(I.DAILY, {}), jload(R.DAILY, {}); c = cycle(); have = {(r['day'], r['system'], r['cand']) for r in shadow_rows()}; new = []
    days = complete_days(d5)
    for s in SHADOWED:
        store = store_r if s == 'RELVAL' else store_i
        for day in days:
            if day < c[s]['since']: continue
            try: lv = run(s, store, d5, day, LIVE)
            except Exception as e: print(f"  {s} {day}: live replay failed ({e!r}); skipped"); continue
            if lv == 'wait': continue
            for name, ch in CANDS[s]:
                if (day, s, name) in have: continue
                try: cv = run(s, store, d5, day, merged(ch))
                except Exception as e: print(f"  {s} {day} {name}: replay failed ({e!r}); skipped"); continue
                if cv == 'wait': continue
                lp, cp = (lv['pct'] if lv else 0.0), (cv['pct'] if cv else 0.0)
                new.append([day, s, name, int(bool(lv)), int(bool(cv)), round(lp, 4), round(cp, 4), lv['pick'] if lv else '', cv['pick'] if cv else '',
                            int((lv or {}).get('pick') != (cv or {}).get('pick') or abs(lp - cp) > 1e-9)])
    if new:
        fresh = not os.path.exists(SHADOW); os.makedirs(IDIR, exist_ok=True)
        with open(SHADOW, 'a', newline='') as f:
            w = csv.writer(f, lineterminator='\n')
            if fresh: w.writerow(HDR)
            w.writerows(new)
    return new


def replay_vs_real(d5):
    """Information: the live-rule replay against what the live code recorded for the same session (ibs_state and relval_state)."""
    store_i, store_r = jload(I.DAILY, {}), jload(R.DAILY, {}); ist = jload(I.STATE, {}); rst = jload(R.STATE, {}); lines = []
    for day in complete_days(d5)[-3:]:
        if day < RESET: continue
        t = ist.get(day, {})
        if t.get('status') in ('open', 'closed'):
            lv = ibs_day(store_i, d5, day, LIVE)
            same = bool(lv) and lv['pick'].split(':')[0] == t.get('proxy')
            lines.append(f"  replay check {day}: IBS-TREND real {t.get('kind')} {t.get('proxy')} -> replay {lv['pick'] if lv else 'no trade'} {'OK' if same else 'MISMATCH'}")
        r = rst.get(day, {})
        if r.get('status') in ('open', 'closed'):
            lv = rel_day(store_r, d5, day, LIVE)
            same = bool(lv) and lv['pick'].split(':')[0] == r.get('proxy')
            lines.append(f"  replay check {day}: RELVAL real {r.get('proxy')} -> replay {lv['pick'] if lv else 'no trade'} {'OK' if same else 'MISMATCH'}")
    return lines


def packet(system, since):
    lt = live_stats(real_trades(system, since)); out = [f"REVIEW PACKET ({system}, {lt['n']} live trades since {since})"]
    out.append(f"  live: win {lt['win']:.0f}%, profit factor {lt['pf'] if lt['pf'] is None else round(lt['pf'], 2)}, average {lt['avg']:+.2f}% of the account, worst {lt['worst']:+.2f}%, total {lt['total']:+.2f}%")
    if system in CANDS:
        out.append("  shadow candidates beside the live rule (paired, % of the account, over the cycle's sessions):")
        for r in candidate_table(system, since):
            out.append(f"    {r['cand']:<26} {r['verdict']:<13} total {r['delta']:+.2f}%  5th pct {r['lb']:+.2f}%  differed on {r['differed']} of {r['days']} sessions")
    else: out.append("  PULLBACK candidates: `improve.py status` and `improve.py review pb` (D4.1)")
    out.append(f"  Decide: keep, or change one setting (a BETTER candidate is a PUSH REQUEST: governor's written instruction, then the change freeze D3.6). `improve_all.py reset {system} --note \"...\"` starts the next {TARGET}; or `improve_all.py trial {system} CAND \"why\"` paper-tests ONE candidate for {TRIAL} live trades first (D4.2).")
    return out


def cmd_tick(a):
    d5 = load_5m()
    if not d5: print("  improve_all: no live_5m.json.gz data: shadow candidates not recorded today"); new = []
    else: new = evaluate(d5)
    print(f"  shadow candidates (all systems but PULLBACK): {len(new)} new paired result(s) recorded (no orders)")
    for x in (replay_vs_real(d5) if d5 else []): print(x)
    top = []; c = cycle(); cnt = counters(); json.dump(cnt, open(COUNT, 'w'), indent=1); open(COUNT, 'a').write('\n')
    print(f"  SELF-IMPROVEMENT COUNTERS (live trades since the cycle start, target {TARGET}, paper trial {TRIAL}): " + ' | '.join(f"{r['system']} {r['n']}/{r['target']}" for r in cnt['systems']))
    for r in cnt['systems']:
        s = r['system']; ph = c[s].get('phase', 'count')
        if s != 'PULLBACK' and ph == 'trial':
            if r['n'] >= TRIAL:
                row = next((x for x in candidate_table(s, c[s]['trial_since']) if x['cand'] == c[s]['cand']), None)
                c[s].update(phase='decided', result=row['verdict'] if row else 'no difference', trial_delta=row['delta'] if row else 0.0, trial_lb=row['lb'] if row else 0.0)
                ledger('trial_done', system=s, cand=c[s]['cand'], result=c[s]['result'], delta=c[s]['trial_delta'], lb=c[s]['trial_lb'])
                ph = 'decided'
            else: print(f"  {s}: paper trial {c[s]['cand']} {r['n']} of {TRIAL} live trades since {c[s]['trial_since']}"); continue
        if s != 'PULLBACK' and ph == 'decided':
            if c[s]['result'] == 'BETTER': top.append(f"PUSH REQUEST ({s}): paper trial {c[s]['cand']} beat the live rule over {TRIAL} live trades, paired total {c[s]['trial_delta']:+.2f}% of the account, 5th pct {c[s]['trial_lb']:+.2f}%. Waits for the governor's written go (then D3.6), then `improve_all.py reset {s} --note ...`")
            else: top.append(f"TRIAL DONE ({s}): {c[s]['cand']} {c[s]['result']} (total {c[s]['trial_delta']:+.2f}%, 5th pct {c[s]['trial_lb']:+.2f}%). Keep the live rule: `improve_all.py reset {s} --note \"trial kept live\"` starts the next {TARGET}.")
            continue
        if r['n'] >= TARGET:
            first = not c[s].get('alerted')
            if first: c[s]['alerted'] = dt.datetime.now(P.ET).isoformat(timespec='minutes'); ledger('review_due', system=s, n=r['n'], since=r['since'])
            top.append(f"IMPROVE REVIEW DUE ({s}): {r['n']} live trades since {r['since']}" + ('' if first else ' (waiting for the governor)'))
            for x in packet(s, r['since']): top.append(x)
        elif s in SHADOWED and r['shadow_days']:
            print(f"  {s}: {r['n']} of {TARGET} live trades; {r['shadow_days']} sessions shadowed; best candidate {r['best']} {r['best_delta']:+.2f}% ({r['verdict']})")
    save_cycle(c)
    for x in top: print(x)


def cmd_trial(a):
    if len(a) < 3: sys.exit('usage: improve_all.py trial SYSTEM CANDIDATE "why"')
    s, name, why = a[0].upper(), a[1], a[2]; c = cycle()
    if s not in SHADOWED: sys.exit(f"{s}: trials for PULLBACK run through improve.py; others {', '.join(SHADOWED)}")
    if name not in [n for n, _ in CANDS[s]]: sys.exit(f"unknown candidate {name}; choose from {', '.join(n for n, _ in CANDS[s])}")
    if c[s].get('phase', 'count') != 'count' or len(real_trades(s, c[s]['since'])) < TARGET: sys.exit(f"{s}: a trial starts only after {TARGET} live trades in the count phase")
    x = dt.datetime.now(P.ET).date() + dt.timedelta(days=1)
    while x.weekday() >= 5 or x.isoformat() in P.NO_TRADE: x += dt.timedelta(days=1)
    c[s].update(phase='trial', cand=name, trial_since=x.isoformat(), why=why); c[s].pop('alerted', None); save_cycle(c); ledger('trial_start', system=s, cand=name, since=x.isoformat(), why=why)
    print(f"paper trial {s} {name} from {x.isoformat()} for {TRIAL} live trades. No orders. ({why})")


def cmd_status(a):
    cnt = counters(); print(f"SELF-IMPROVEMENT COUNTERS (target {TARGET}, paper trial {TRIAL}): " + ' | '.join(f"{r['system']} {r['n']}/{r['target']} {r['state']}" for r in cnt['systems']))
    for s in SHADOWED:
        since = cand_since(s); t = candidate_table(s, since)
        print(f"{s}: {t[0]['days'] if t else 0} sessions shadowed since {since}")
        for r in t: print(f"    {r['cand']:<26} {r['verdict']:<13} total {r['delta']:+.2f}%  5th pct {r['lb']:+.2f}%  differed {r['differed']}/{r['days']}")


def cmd_counters(a):
    out = a[0] if a else COUNT; os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True); cnt = counters(); json.dump(cnt, open(out, 'w'), indent=1); open(out, 'a').write('\n'); print(f"counters -> {out}")


def cmd_reset(a):
    if not a: sys.exit("usage: improve_all.py reset SYSTEM|all --note \"...\"")
    who = a[0]; note = a[a.index('--note') + 1] if '--note' in a else ''
    if not note: sys.exit("a reset needs the governor's words: --note \"...\"")
    c = cycle()
    x = dt.datetime.now(P.ET).date() + dt.timedelta(days=1)
    while x.weekday() >= 5 or x.isoformat() in P.NO_TRADE: x += dt.timedelta(days=1)
    for s in (SYSTEMS if who == 'all' else [who.upper()]):
        if s not in SYSTEMS: sys.exit(f"unknown system {s}")
        c[s] = dict(since=x.isoformat(), cycle=c[s].get('cycle', 1) + 1); ledger('reset', system=s, since=x.isoformat(), note=note)
    save_cycle(c); print(f"reset {who}: the count restarts at {x.isoformat()} ({note})")


def cmd_check(a):
    """Each shadow replay with the live settings against the live code, over every stored session."""
    d5 = load_5m(); store_i, store_r = jload(I.DAILY, {}), jload(R.DAILY, {}); bad = 0; n = 0; day0 = '2026-12-02'
    for day in complete_days(d5):
        for p in I.FAM_LEG if hasattr(I, 'FAM_LEG') else []:
            b = bars(d5, p, day)
            if not b: continue
            for side, kind in ((1, 'long'), (1, 'dip'), (-1, 'mirror')):
                m = I.model(b, 78, side, day0, kind); e, px, why = sim_ibs(b, side, kind, LIVE); n += 1
                if abs(m['px'] - px) > 1e-9 or m['why'] != why: bad += 1; print(f"  MISMATCH IBS {day} {p} {kind}: model {m['px']:.4f} {m['why']} vs shadow {px:.4f} {why}")
        qb = bars(d5, R.REF, day)
        for p in R.PROXIES:
            pb = bars(d5, p, day)
            if not pb or not qb: continue
            sd = R.sd_today(store_r, p, day)[0]; ft = R.first_trigger(pb, qb, sd, R.Z - 1); ft2 = rel_trigger(pb, qb, sd, LIVE['ksd'])
            if (ft is None) != (ft2 is None) or (ft and abs(ft[1] - ft2[1]) > 1e-12): bad += 1; print(f"  MISMATCH RELVAL trigger {day} {p}")
            if ft:
                j, rp = ft; m = R.model_exit(pb, j + 1, rp, R.OUT_BAR); e, px, why = sim_rel(pb, j + 1, rp, LIVE['tg'], LIVE['sm']); n += 1
                if m[1] != px or m[2] != why: bad += 1; print(f"  MISMATCH RELVAL exit {day} {p}")
    print(f"improve_all check: {n} replays compared with the live code, {bad} mismatches" + (" (sessions in live_5m: %d)" % len(complete_days(d5))))
    return bad


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    r = {'tick': cmd_tick, 'status': cmd_status, 'counters': cmd_counters, 'reset': cmd_reset, 'trial': cmd_trial, 'check': cmd_check}.get(cmd, lambda a: print(__doc__))(sys.argv[2:])
    sys.exit(1 if (cmd == 'check' and r) else 0)
