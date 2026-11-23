# HANDOFF — macro-market-calibration

Last updated: 2026-11-23

## Current state (what is true right now)
- **v0.2.0 shipped and verified locally**:
  - `data/fixtures/macro_events_benchmark.json`: all 52 `fixture-proven` macro catalyst events (13 `FOMC`, 13 `CPI`, 13 `LABOR`, 13 `CREDIT_G19`) now carry paired `horizon_forecasts` (`30d`, `7d`, `1d`) with `horizon_forecasts["7d"] == forecast_prob` identically preserved across all v0.1 7-day metrics.
  - `src/macro_cal/metrics.py`: added `HorizonScorecard`, `PairedHorizonComparison`, and `paired_horizon_comparison()` computing paired `30d` vs `7d` vs `1d` Murphy Brier decompositions, exact constant-uncertainty paired skill improvement (`BSS_1d - BSS_30d == (BS_30d - BS_1d) / UNC` within `1e-12`), Murphy `ΔREL / ΔRES`, event-level win rates, and paired Student-t statistics. Portfolio rollup improves from `30d BS=0.1989 (+14.2% BSS)` -> `7d BS=0.1426 (+38.5% BSS)` -> `1d BS=0.1049 (+54.7% BSS)` (`ΔBSS = +40.5%`, `48/52` events improved, `t = +7.14`).
  - `src/macro_cal/fred.py` & `src/macro_cal/pipeline.py`: added optional key-aware `macro-cal fetch-fred` CLI subcommand reading `FRED_API_KEY` from the environment to verify `DFEDTARU`, `CPILFESL`, `UNRATE`, and `REVOLSL` with `--dry-run`, credential redaction (`api_key=REDACTED`), originating-agency attribution (BLS for CPI/Labor, Fed Board for FOMC/G.19), missing `"."` handling, and fail-closed validation. Default `python -m macro_cal.pipeline` / `macro-cal` build invocation remains 100% backward-compatible.
  - `src/macro_cal/render.py`, `docs/index.html`, `docs/summary.json`: added `#horizon-section` featuring inline SVG **Multi-Horizon Brier Decay Curve (`30d → 7d → 1d`)**, inline SVG **Paired Skill Improvement (`BSS_1d − BSS_30d`)** chart, Paired Multi-Horizon comparison table, Portfolio Murphy-by-Horizon decomposition table, and `30d → 7d → 1d` event audit paths (zero external CDN, deterministic LF output).
  - `tests/`: expanded `test_metrics.py`, `test_pipeline_and_render.py` (incl. README benchmark + multi-horizon regression checks), `test_no_leaks.py`, and added `tests/test_fred.py` (strictly offline with `urllib.request.urlopen` monkeypatched to fail immediately on any network call).

## Evidence tiers
- **fixture-proven**: All 52 benchmark events (`30d`/`7d`/`1d` horizons), Murphy & paired horizon mathematical identities, `--dry-run` FRED request verification, pipeline validation rules, and rendered `docs/index.html` / `docs/summary.json`.
- **seen on the data / seen live**: `macro-cal fetch-fred` upgrades verified series to `seen on the data` only when executed live against FRED with a configured `FRED_API_KEY` (intentionally excluded from default CI/pytest so tests stay 100% deterministic and offline).

## Next steps (v0.3)
1. Configure an optional manual `workflow_dispatch` GitHub Action with `FRED_API_KEY` repository secret to run `macro-cal fetch-fred --json` against live FRED endpoints and archive a `seen on the data` verification snapshot.
2. Expand benchmark coverage to BEA Core PCE (`PCEPILFE`) releases once the upcoming `CAL-BEA-PIO-2026-11` / `2026-12` prints settle, crediting the U.S. Bureau of Economic Analysis directly.
3. Add rolling out-of-sample Platt / isotonic recalibration diagnostics alongside raw market reliability curves.
