# Backtest data: where it lives and how to rebuild it (RULEBOOK A2.6, v5.2.79)

The 5-year research tapes are NOT in the repository (size, and the vendor's terms). They live in the session scratchpad and are
lost whenever the container restarts (first seen 2026-12-01 13:29 ET). Rebuild them before any book-level research.

| file (scratchpad) | read by | contents |
|---|---|---|
| `uni/M5U.json.gz` | `dash_backtest.py`, `universe*.py`, `v72_confirm.py` and every `v7x_*` study | 5-minute regular-hours bars, 2021-11-01 .. 2026-10-30 |
| `m5/M5.json.gz` | `adaptive_exit.py` (`AE.M5`), `pb_exit_screen.py`, `tune_book.py`, the `giveback_*` chain | the same bars; a subset is enough |

One superset tape serves both paths: the loader (`fade_diag.DS(path, symbols)`) reads only the symbols it is asked for.

## Status 2026-12-01: the 5-year rebuild is BLOCKED by the data plan

The rebuild run of 2026-12-01 20:07 ET failed: 24 of 31 symbols errored, and the 7 that returned data start at 2024-12-02. A direct request for 2021-11-01 5-minute bars through the Massive connector answered NOT_ENTITLED ("not included in the current Massive plan", plans: https://massive.com/pricing). The current plan reaches back about 2 years, not 5. Until the plan covers 2021-11 onward, or a saved copy of the old tape turns up, book-level studies on 2022-2026 cannot be rerun; studies on 2024-12 .. today can.

## Status 2026-12-02: 2-year tape rebuilt

31 symbols, 2024-12-02 .. 2026-10-30, 480 sessions (the first 25 are warm-up for the 20-day averages, so book results start 2025-01-03). `massive_rest.py` follows every `next_url` and waits out 429s (about 1 symbol a minute, 35 minutes in all). Whole-book study on it: `v80_book2y.py` (`results/v80_book2y_2026-12-02.txt`). `drift_baseline.json` stays on the 5-year trade list: the 2-year list has 27 MIRROR trades, too few for windows. Command: `python3 -I tools/backtest/massive_rest.py $SP/tape/M5U.json.gz 2024-12-02 2026-10-30 <same symbols>`.

## Rebuild (about 30-60 minutes, needs the `MASSIVE_API_KEY` environment variable, never printed)

```
SP=<scratchpad>; mkdir -p $SP/tape $SP/uni $SP/m5
python3 -I tools/backtest/massive_rest.py $SP/tape/M5U.json.gz 2021-11-01 2026-10-30 \
  QQQ SOXX IWM XLK XBI XLF TQQQ SQQQ SOXL SOXS TNA TZA TECL TECS LABU LABD FAS FAZ UVXY \
  SPY DIA TLT EEM FXI XLRE XLE GDX XOP KRE XLV XLU
cp $SP/tape/M5U.json.gz $SP/uni/M5U.json.gz; cp $SP/tape/M5U.json.gz $SP/m5/M5.json.gz
```

Keep the end date at 2026-10-30 so results stay comparable with the committed `results/*.txt` files. Live sessions after that date
are in `data/live_5m.json.gz` (the 13:30 close extends it) and are the hold-out (D3.7): never used to pick a rule.

## Check after a rebuild

`python3 -I tools/backtest/v72_confirm.py $SP/v72out $SP/uni` must reproduce its committed result
(`results/v72_confirm_2026-11-30.txt`: v5.2.71 live-rules book +6,586% 5-yr). A different number means the vendor's data changed:
report it before trusting any new study.

## Durable copy

After a rebuild the tape is uploaded, in pieces under 15 MB, to the private artifact listed in `tools/backtest/tape_store.json`
(when present), so the next restart restores it with `Artifact read` instead of a 30-60 minute download.
