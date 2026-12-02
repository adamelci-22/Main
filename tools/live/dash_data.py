#!/usr/bin/env python3
"""Build the scorecard dashboard's live data from archive/live_trades.csv (governor request 2026-10-28).
    python3 tools/live/dash_data.py OUT_DIR [YYYY-MM-DD]      # writes live_trades.json, live_days.json, health.json, periods_live.json and fade_skips.json into OUT_DIR
Every real trade since 2026-10-16 as a row (n, day, system, ticker, acct_pct, pos_pct, model_pct, reached_2R) plus the number of trading days elapsed.
Reporting only: it changes no order, rule or state."""
import csv, json, os, sys
from datetime import datetime
from zoneinfo import ZoneInfo
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import health

out = sys.argv[1]; os.makedirs(out, exist_ok=True)
day = sys.argv[2] if len(sys.argv) > 2 else datetime.now(ZoneInfo('America/New_York')).strftime('%Y-%m-%d')
rows = [r for r in csv.DictReader(open(health.TRADES)) if r['date'] <= day]
rows.sort(key=lambda r: (r['date'], r['exit_time']))
trades = []
for i, r in enumerate(rows, 1):
    r2 = r.get('reached_2R', '').strip().lower()
    trades.append(dict(n=i, day=r['date'], system=r['system'], ticker=r['ticker'], acct_pct=float(r['acct_pct']), pos_pct=float(r['pnl_pct_position']),
                       model_pct=float(r['model_pct']) if r.get('model_pct', '').strip() else None, pnl_usd=float(r['pnl_usd']),
                       reached_2R=(True if r2 == 'yes' else False if r2 == 'no' else None)))
days = health.trading_days(health.LIVE_START, day)
# one row per live trading day: the account % made that day by each system (0 on days without a trade)
daily = []
for i, d in enumerate(days, 1):
    row = dict(d=i, day=d, combined=0.0, fade=0.0, relval=0.0, pullback=0.0, ibs_long=0.0, mirror=0.0, dip=0.0, overnight=0.0)
    for t in trades:
        if t['day'] == d:
            row['combined'] = round(row['combined'] + t['acct_pct'], 4)
            k = {'FADE': 'fade', 'RELVAL': 'relval', 'IBS-LONG': 'ibs_long', 'MIRROR': 'mirror', 'DIP': 'dip', 'OVERNIGHT': 'overnight'}.get(t['system'].upper(), 'pullback'); row[k] = round(row.get(k, 0.0) + t['acct_pct'], 4)      # v5.2.48: IBS-TREND has its own column
    daily.append(row)
# health.json: the latest tracker row (archive/health_log.csv, written by health.py) as one line per measure, for the dashboard's health cards
def tone(st):
    st = (st or '').strip()
    if 'too few' in st or st == 'too early': return 'early'
    if st.startswith('HEALTHY'): return 'ok'
    if st.startswith('WARNING') or st.startswith('WATCH') or st.startswith('CHECK'): return 'warn'
    if st.startswith('ACT'): return 'bad'
    return 'na'
log = [r for r in csv.DictReader(open(health.LOG)) if r['date'] <= day]
hrows = []
if log:
    L = log[-1]
    def pct(v, d=2, sign=False):
        try: return format(float(v), ('+' if sign else '') + f'.{d}f') + '%'
        except ValueError: return 'n/a'
    def freq(got, exp):
        try: return f"{got} of {float(exp):.1f} expected ({100 * float(got) / float(exp):.0f}%)"
        except (ValueError, ZeroDivisionError): return 'n/a'
    def add(system, i, measure, value, rule, st): hrows.append(dict(id=f'{system}_{i}', system=system, order=i, measure=measure, value=value, rule=rule, tone=tone(st), status=st))
    W = health.WINDOW
    add('FADE', 0, 'Verdict', L['verdict'], '', L['verdict'])
    add('FADE', 1, f'Profit factor, last {W}', L['fade_pf'], f"five-year average {health.BASE['FADE']['pf']:.2f}; healthy above {health.BASE['FADE']['p25']['pf']:.2f}, act below {health.BASE['FADE']['p5']['pf']:.2f}", L['pf_status'])
    add('FADE', 2, f'Reached +2R, last {W}', (L['pct_reach_2R'] + '%') if L['pct_reach_2R'] else 'n/a', 'healthy above 40%, act below 30%', L['reach_2R_status'])
    add('FADE', 3, 'Execution gap', pct(L['fade_exec_gap_pct'], 2, True) if L['fade_exec_gap_pct'] else 'n/a', 'healthy above -0.10%, act below -0.25%', L['fade_exec_status'])
    add('FADE', 4, 'Trade pace, last 30 days', freq(L['fade_trades_30d'], L['fade_expected_30d']), 'healthy at 60% or more of backtest pace', L['fade_freq_status'])
    add('FADE', 5, 'Drawdown from high', pct(L['drawdown_pct'], 1), 'healthy below 7%, act at 10%', L['dd_status'])
    add('PULLBACK', 0, 'Verdict', L['pb_verdict'], '', L['pb_verdict'])
    add('PULLBACK', 1, f'Profit factor, last {W}', L['pb_pf'], f"five-year average {health.BASE['PULLBACK']['pf']:.2f}; healthy above {health.BASE['PULLBACK']['p25']['pf']:.2f}, act below {health.BASE['PULLBACK']['p5']['pf']:.2f}", L['pb_pf_status'])
    add('PULLBACK', 2, f'Win rate, last {W}', (L['pb_win_pct'] + '%') if L['pb_win_pct'] else 'n/a', f"five-year average {health.BASE['PULLBACK']['win']:.0f}%; healthy above {health.BASE['PULLBACK']['p25']['win']:.0f}%, act below {health.BASE['PULLBACK']['p5']['win']:.0f}%", L['pb_win_status'])
    add('PULLBACK', 3, 'Average trade (of position)', (L['pb_avg_pct'] + '%') if L['pb_avg_pct'] else 'n/a', f"five-year average {health.BASE['PULLBACK']['avg']:+.2f}%; healthy above {health.BASE['PULLBACK']['p25']['avg']:+.2f}%, act below {health.BASE['PULLBACK']['p5']['avg']:+.2f}%", L['pb_avg_status'])
    add('PULLBACK', 4, 'Execution gap', pct(L['pb_exec_gap_pct'].rstrip('%'), 2, True) if L['pb_exec_gap_pct'] else 'n/a', 'healthy above -0.10%, act below -0.25%', L['pb_exec_status'])
    add('PULLBACK', 5, 'Trade pace, last 30 days', freq(L['pb_trades_30d'], L['pb_expected_30d']), 'healthy at 60% or more of backtest pace', L['pb_freq_status'])
    for sname, k in (('FADE', 'fade_trades'), ('PULLBACK', 'pb_trades')):
        for r in hrows:
            if r['system'] == sname: r['trades'] = int(L[k]); r['window'] = W; r['day'] = L['date']
# v5.2.54: health cards for the new systems (RULEBOOK B6.11, B7.10): review at 20 and 30 live trades, profit factor under 1.0 is a warning at 20 and goes to the governor at 30
for sname in ('IBS-LONG', 'MIRROR', 'DIP', 'OVERNIGHT', 'RELVAL'):
    # v5.2.60: judged against the five-year backtest (tools/live/health_baseline.json): HEALTHY at or above the 25th percentile of its 30-trade windows, WATCH down to the 5th, ACT below it
    B5 = health.BASE[sname]; xs = [t for t in trades if t['system'].upper() == sname][-30:]; n = len(xs); acct = [t['acct_pct'] for t in xs]; pos = [t.get('pos_pct', t['acct_pct']) for t in xs]
    gw = sum(a for a in acct if a > 0); gl = -sum(a for a in acct if a <= 0); pf = (gw / gl) if gl else None
    wins = sum(a > 0 for a in acct); gaps = [t['acct_pct'] - t['model_pct'] for t in xs if t.get('model_pct') is not None]
    band = lambda v, m: 'HEALTHY' if v is None or v >= B5['p25'][m] else 'WATCH' if v >= B5['p5'][m] else 'ACT'
    wr = (100 * wins / n) if n else None; av = (sum(pos) / n) if n else None
    verdict = 'TOO EARLY' if n < 20 else ('ACT' if (pf is not None and band(pf, 'pf') == 'ACT' and n >= 30) else 'WATCH' if (pf is not None and band(pf, 'pf') != 'HEALTHY') else 'HEALTHY')
    early = 'too early' if n < 20 else None
    def hr(i, measure, value, rule, st): hrows.append(dict(id=f'{sname}_{i}', system=sname, order=i, measure=measure, value=value, rule=rule, tone=tone(st), status=st, trades=n, window=30, day=day))
    hr(0, 'Verdict', verdict, '', verdict)
    hr(1, 'Profit factor, last 30', ('%.2f' % pf) if pf is not None else 'n/a', f"five-year average {B5['pf']:.2f}; healthy above {B5['p25']['pf']:.2f}, act below {B5['p5']['pf']:.2f}", early or band(pf, 'pf'))
    hr(2, 'Win rate, last 30', f'{wr:.0f}%' if n else 'n/a', f"five-year average {B5['win']:.0f}%; healthy above {B5['p25']['win']:.0f}%, act below {B5['p5']['win']:.0f}%", early or band(wr, 'win'))
    hr(3, 'Average trade (of position)', f'{av:+.2f}%' if n else 'n/a', f"five-year average {B5['avg']:+.2f}%; healthy above {B5['p25']['avg']:+.2f}%, act below {B5['p5']['avg']:+.2f}%", early or band(av, 'avg'))
    hr(4, 'Execution gap', f'{sum(gaps) / len(gaps):+.2f}%' if gaps else 'n/a', 'healthy above -0.10%, act below -0.25%', early or ('HEALTHY' if not gaps or sum(gaps) / len(gaps) > -0.10 else 'WATCH' if sum(gaps) / len(gaps) > -0.25 else 'ACT'))
    hr(5, 'Worst trade (of account)', f'{min(acct):+.2f}%' if n else 'n/a', 'stop costs about 3%', early or ('HEALTHY' if min(acct) > -4 else 'WATCH'))
# fade_skips.json: FADE trades the runaway skip passed on (v5.2.39): live days from archive/fade_skips.csv, the backtest reference beside them
skips = []
for src, f in (('live', os.path.join(health.ROOT, 'archive', 'fade_skips.csv')), ('backtest', os.path.join(health.ROOT, 'tools', 'backtest', 'results', 'fade_skips_backtest.csv'))):
    if not os.path.exists(f): continue
    for r in csv.DictReader(open(f)):
        if src == 'live' and r['day'] > day: continue
        skips.append(dict(n=len(skips) + 1, source=src, day=r['day'], proxy=r['proxy'], ticker=r['ticker'], entry_time=r['entry_time'], trend_pct=float(r['trend_pct']),
                          acct_pct=float(r['skipped_acct_pct']), reached_2R=r['skipped_reached_2R'] == 'yes', exit_reason=r['exit_reason'], note=r.get('note', '')))
# improve.json / improve_cands.json: the self-improvement counters (improve_all.py, v5.2.80): one row per system, and the shadow candidates of the current cycle
import improve_all as IA
cnt = IA.counters(); json.dump(cnt['systems'], open(os.path.join(out, 'improve.json'), 'w'))
cands = [dict(system=s, **r) for s in IA.SHADOWED for r in IA.candidate_table(s, IA.cycle()[s]['since'])]; json.dump(cands, open(os.path.join(out, 'improve_cands.json'), 'w'))
json.dump(skips, open(os.path.join(out, 'fade_skips.json'), 'w'))
json.dump(hrows, open(os.path.join(out, 'health.json'), 'w'))
json.dump(daily, open(os.path.join(out, 'live_days.json'), 'w'))
json.dump(trades, open(os.path.join(out, 'live_trades.json'), 'w'))
json.dump([dict(source='live', days=len(days), start=health.LIVE_START, end=day)], open(os.path.join(out, 'periods_live.json'), 'w'))
print(f"{len(trades)} live trades, {len(days)} trading days {health.LIVE_START}..{day} -> {out}")
