# Macro Market Calibration

[![CI & Calibration Suite](https://github.com/SamuelJWebber/macro-market-calibration/actions/workflows/ci.yml/badge.svg)](https://github.com/SamuelJWebber/macro-market-calibration/actions/workflows/ci.yml)

A pure-Python 3.12 calibration and provenance toolkit plus self-contained static dashboard (`docs/index.html`) that evaluates probability forecasts across public U.S. macroeconomic catalysts: **FOMC rate decisions**, **BLS Core CPI surprises**, **BLS Employment Situation (U-3 unemployment & nonfarm payrolls)**, and **Federal Reserve G.19 revolving consumer credit & commercial bank card performance**.

Live page: https://samueljwebber.github.io/macro-market-calibration/

## How It Bridges `market-calibration-atlas` and `credit-card-data`

1. **Exact Murphy (1973) & Stephenson (2008) Brier Score Decomposition (`src/macro_cal/metrics.py`)**:
   - Partitions the Brier score ($\text{BS} = \frac{1}{N} \sum_{i=1}^N (p_i - y_i)^2$) into **Reliability** ($\text{REL}$, calibration penalty), **Resolution** ($\text{RES}$, forecast discrimination above the base rate), and **Uncertainty** ($\text{UNC} = \bar{y}(1 - \bar{y})$):
     $$\text{Brier} = \text{Reliability} - \text{Resolution} + \text{Uncertainty}$$
   - Guarantees the algebraic identity `Reliability - Resolution + Uncertainty == Brier` within $10^{-12}$ across both discrete probability levels (`n_bins=None`) and uniform bin partitions (`n_bins=10`).
   - Computes two-sided 95% **Wilson score confidence intervals**, **Expected Calibration Error (ECE)**, **Binary Log-Loss**, and half-year **Calibration Drift** across macro catalyst families.
2. **Strict Publisher Attribution & Provenance Tiers (`src/macro_cal/pipeline.py`)**:
   - Follows the `credit-card-data` publisher rule: series redistributed by FRED (such as Bureau of Labor Statistics `CPILFESL`, `CPIAUCSL`, `UNRATE`, `PAYEMS` and Bureau of Economic Analysis `PCEPILFE`) are credited directly to their originating statistical agencies, never to the Federal Reserve.
   - Follows the `market-calibration-atlas` R2-7 rule: **no raw Kalshi parquet price files (`downloads/forward-kalshi-*.parquet`) or unlicensed third-party order-book dumps are stored or redistributed**.
   - Every event record and scorecard carries an explicit evidence-tier badge (`fixture-proven`, `seen on the data`, or `seen live`).
3. **Self-Contained Static SVG Dashboard (`src/macro_cal/render.py` -> `docs/index.html`)**:
   - Inline SVG Reliability Diagram with 45-degree perfect-calibration diagonal, Wilson 95% CI error bars, and $\sqrt{n}$-scaled sample-size markers.
   - Inline SVG Murphy Brier Score Decomposition comparison across `FOMC`, `CPI`, `LABOR`, and `CREDIT_G19`.
   - Upcoming Macro Catalyst Calendar (`FOMC`, `CPI`, `Jobs`, `BEA PIO`, `Fed G.19`) and interactive 52-event audit registry.

## Quickstart

```bash
python -m pytest
python -m macro_cal.pipeline
```

To install as a package or use `uv`:

```bash
python -m pip install -e ".[dev]"
macro-cal --fixture data/fixtures/macro_events_benchmark.json --output docs/index.html
```

## Benchmark Summary (v0.1 · 52 Fixture-Proven Benchmark Events)

| Catalyst Family | Originating Publisher | FRED Series | Events ($N$) | Brier ($\text{BS}$) | Reliability ($\text{REL}$) | Resolution ($\text{RES}$) | Uncertainty ($\text{UNC}$) | Skill ($\text{BSS}$) | ECE | Provenance |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| **FOMC Rate Decisions** | Board of Governors of the Federal Reserve System | `DFEDTARU`, `DFEDTARL`, `EFFR` | 13 | 0.0646 | 0.0262 | 0.1982 | 0.2367 | +72.7% | 0.1469 | `fixture-proven` |
| **Core CPI Surprises** | U.S. Bureau of Labor Statistics (BLS) | `CPILFESL`, `CPIAUCSL` | 13 | 0.1613 | 0.0843 | 0.1361 | 0.2130 | +24.3% | 0.2600 | `fixture-proven` |
| **Labor (U-3 / NFP)** | U.S. Bureau of Labor Statistics (BLS) | `UNRATE`, `PAYEMS` | 13 | 0.2074 | 0.0215 | 0.0508 | 0.2367 | +12.4% | 0.1092 | `fixture-proven` |
| **Consumer Credit (G.19)** | Board of Governors of the Federal Reserve System | `REVOLSL`, `CORCCACBS`, `DRCCLACBS` | 13 | 0.1369 | 0.0472 | 0.1469 | 0.2367 | +42.1% | 0.1931 | `fixture-proven` |
| **Portfolio Rollup (ALL)** | Federal Reserve Board & U.S. BLS | All 4 families | **52** | **0.1426** | **0.0165** | **0.1058** | **0.2319** | **+38.5%** | **0.1169** | `fixture-proven` |

## Notices

This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis. ([FRED® API Terms of Use](https://fred.stlouisfed.org/docs/api/terms_of_use.html))

Bureau of Labor Statistics (CPI, Employment Situation) and Bureau of Economic Analysis (Personal Income and Outlays) series are public-domain U.S. federal statistical releases credited to their originating agencies. No raw third-party prediction-market parquet files (`downloads/forward-kalshi-*.parquet`) are redistributed in this repository.

## License

Code: MIT. Public macroeconomic release metadata: as published by the respective U.S. federal statistical agencies and subject to the notices above.
