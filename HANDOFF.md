# HANDOFF — macro-market-calibration

Last updated: 2026-11-22

## Current state (what is true right now)
- **v0.1.0 baseline shipped and verified**:
  - `src/macro_cal/metrics.py`: pure-stdlib Python 3.12 implementation of `brier_score`, `murphy_decomposition` (exact Murphy 1973 + Stephenson 2008 within-bin identity `reliability - resolution + uncertainty == brier` to within `1e-12`), `log_loss`, `wilson_ci` (two-sided 95% Wilson score interval), `reliability_bins`, `expected_calibration_error` (ECE), and `calibration_drift` across half-year windows and catalyst families.
  - `src/macro_cal/pipeline.py`: validates macro event records against required schema, enforces BLS originating-publisher attribution on CPI/Labor series, blocks raw Kalshi parquet redistribution (`forward-kalshi-*.parquet`), computes per-catalyst scorecards (`FOMC`, `CPI`, `LABOR`, `CREDIT_G19`), and generates the upcoming macro release calendar (`FOMC`, `CPI`, `Jobs`, `BEA PIO`, `Fed G.19`).
  - `src/macro_cal/render.py`: renders self-contained `docs/index.html` and `docs/summary.json` with inline SVG Reliability Diagram (45-degree diagonal, Wilson 95% CI error bars, sample-size markers), inline SVG Murphy Brier Decomposition bar chart, catalyst comparison table, half-year drift table, upcoming calendar, filterable 52-event audit registry, and explicit FRED® API / provenance notices.
  - `data/fixtures/macro_events_benchmark.json`: 52 `fixture-proven` macro catalyst events (13 `FOMC`, 13 `CPI`, 13 `LABOR`, 13 `CREDIT_G19`) spanning `2024-H1` through `2026-H2`.
- **Verification**:
  - `python -m pytest` passes 100% green across `tests/test_metrics.py`, `tests/test_pipeline_and_render.py`, and `tests/test_no_leaks.py`.

## Evidence tiers
- **fixture-proven**: All 52 benchmark events in `data/fixtures/macro_events_benchmark.json`, all mathematical identities in `tests/test_metrics.py`, pipeline validation rules, and HTML/SVG outputs in `docs/index.html`.
- **seen on the data / seen live**: Optional live FRED API fetcher is intentionally omitted from default test runs so CI stays 100% deterministic and offline.

## Next steps
1. Add an optional key-aware `macro-cal fetch-fred` CLI subcommand that verifies `DFEDTARU`, `CPILFESL`, `UNRATE`, and `REVOLSL` release values against FRED when `FRED_API_KEY` is provided in the environment.
2. Add multi-horizon paired Brier comparisons (30-day vs 7-day vs 1-day pre-release) for FOMC and G.19 releases.
