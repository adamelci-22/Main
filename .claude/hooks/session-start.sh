#!/bin/bash
# SessionStart hook (RULEBOOK A2.6, v5.2.79): after a container restart, print what the live session must restore.
# Read-only and fast: it runs tools/live/recover.py, which starts nothing and sends no order. Silent on weekends,
# NO_TRADE days and outside 8:00-16:10 ET.
set -uo pipefail
# Proof of life: one line per run, outside the repository (a restart clears it, so a line here means the hook ran in THIS container).
echo "$(date -u +%FT%TZ) source=${CLAUDE_HOOK_SOURCE:-?} remote=${CLAUDE_CODE_REMOTE:-} dir=${CLAUDE_PROJECT_DIR:-}" >> /tmp/session-start-hook.log 2>/dev/null || true
if [ "${CLAUDE_CODE_REMOTE:-}" != "true" ]; then exit 0; fi
cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0
out=$(timeout 20 python3 -I tools/live/recover.py --hook 2>&1) || true
if [ -n "$out" ]; then
  echo "LIVE TRADING SESSION STARTED OR RESUMED. Act on this before anything else (RULEBOOK A2.6):"
  echo "$out"
fi
exit 0
