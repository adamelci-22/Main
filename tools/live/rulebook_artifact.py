#!/usr/bin/env python3
"""Build the Rulebook artifact page (governor request 2026-10-28): RULEBOOK.md plus the live and backtest code, as one self-contained HTML page.
    python3 tools/live/rulebook_artifact.py OUT.html
Then publish OUT.html with the Artifact tool to https://claude.ai/artifact/ (URL recorded in RULEBOOK D3), same file path, no icon.
Rerun and republish after ANY change to RULEBOOK.md or the listed code files (RULEBOOK D3, item 5).
Reporting only: it changes no order, rule or state."""
import json, os, re, subprocess, sys
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
FILES = [('Live engine', 'tools/live/paper.py'), ('IBS-TREND (B6)', 'tools/live/ibs_trend.py'), ('RELVAL (B8)', 'tools/live/relval.py'), ('Health tracker', 'tools/live/health.py'), ('Drawdown stop', 'tools/live/hwm.py'), ('Risk cap (B4.1)', 'tools/live/risk_cap.py'), ('PULLBACK position record (B5.6)', 'tools/live/pb_pos.py'),
         ('Self-improvement loop', 'tools/live/improve.py'), ('Improvement loop, all systems (D4.2)', 'tools/live/improve_all.py'), ('Tunables (versions)', 'tools/live/tunables.json'), ('Candidate ideas', 'tools/live/ideas.json'), ('Research ledger', 'tools/live/research_ledger.json'), ('Watchlist', 'tools/live/watchlist.json'), ('Slot waiter', 'tools/live/slot_clock.sh'), ('FADE status', 'tools/live/fade_status.py'), ('PULLBACK status', 'tools/live/pb_status.py'),
         ('Time zone helper', 'tools/live/et2utc.sh'), ('Dashboard data', 'tools/live/dash_data.py'), ('Skipped FADE trades', 'tools/live/fade_skips.py'), ('Waiter report', 'tools/live/slot_report.py'),
         ('Waiter lag', 'tools/live/slot_lag.py'), ('Rulebook page builder', 'tools/live/rulebook_artifact.py'),
         ('Dataset extender', 'tools/backtest/extend_live.py'), ('Backtest: final system', 'tools/backtest/final_system.py'), ('Backtest: FADE simulator', 'tools/backtest/fade_diag.py'),
         ('Backtest: PULLBACK', 'tools/backtest/pb_final.py')]
rb = open(os.path.join(ROOT, 'RULEBOOK.md')).read()
ver = re.search(r'Policy version: ([0-9.]+)\*\*', rb).group(1)
git = lambda *a: subprocess.run(['git', '-C', ROOT, *a], capture_output=True, text=True).stdout.strip()
commit, cdate = git('rev-parse', '--short', 'HEAD'), git('log', '-1', '--format=%cd', '--date=format:%Y-%m-%d %H:%M')
files = [dict(label=l, path=p, text=open(os.path.join(ROOT, p)).read()) for l, p in FILES if os.path.exists(os.path.join(ROOT, p))]
data = json.dumps(dict(version=ver, commit=commit, committed=cdate, rulebook=rb, files=files)).replace('</', '<\\/')
page = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'rulebook_template.html')).read().replace('/*@@DATA@@*/null', data)
open(sys.argv[1], 'w').write(page)
print(f"rulebook v{ver} @ {commit}: {len(rb):,} chars + {len(files)} code files -> {sys.argv[1]} ({len(page):,} bytes)")
