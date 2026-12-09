# Macro Market Calibration

[![CI & Calibration Suite](https://github.com/SamuelJWebber/macro-market-calibration/actions/workflows/ci.yml/badge.svg)](https://github.com/SamuelJWebber/macro-market-calibration/actions/workflows/ci.yml)

> **The forecast probabilities in this repository are illustrative.** They were entered by hand: no event names a venue, contract or timestamp, and none is a Kalshi, Polymarket or other market price. The scores below show the calibration method, not market or forecaster performance. Each event's `value_check` field records whether its realized value was checked against a public release (`checked`) or not yet (`unverified`).

> **Corrected 2026-11-29.** Eight records had wrong facts (two FOMC decisions, three release dates, two G.19 rates, two UNRATE values; three outcomes flipped). With them corrected the 52-event 7-day Brier is **0.1445** (REL 0.0312, RES 0.1131, UNC 0.2263), ECE 0.1362, paired ΔBSS(1d−30d) +39.1%. The FOMC and UNRATE values were checked against public sources on 2026-11-29 (`value_check`).

A pure-Python 3.12 calibration, multi-horizon decay, and provenance toolkit plus self-contained static dashboard (`docs/index.html`) that evaluates probability forecasts across public U.S. macroeconomic catalysts: **FOMC rate decisions**, **BLS Core CPI surprises**, **BLS Employment Situation (U-3 unemployment & nonfarm payrolls)**, and **Federal Reserve G.19 revolving consumer credit & commercial bank card performance**.

Dashboard: [`docs/index.html`](docs/index.html), self-contained (download and open it, or run `python -m macro_cal.pipeline`). GitHub Pages is not enabled for this repository (checked 2026-12-07), so the earlier `samueljwebber.github.io/macro-market-calibration/` link returned 404.

## How It Bridges `market-calibration-atlas` and `credit-card-data`

1. **Exact Murphy (1973) & Stephenson (2008) Brier Score Decomposition & Multi-Horizon Decay (`src/macro_cal/metrics.py`)**:
   - Partitions the Brier score ($\text{BS} = \frac{1}{N} \sum_{i=1}^N (p_i - y_i)^2$) into **Reliability** ($\text{REL}$, calibration penalty), **Resolution** ($\text{RES}$, forecast discrimination above the base rate), and **Uncertainty** ($\text{UNC} = \bar{y}(1 - \bar{y})$):
     $$\text{Brier} = \text{Reliability} - \text{Resolution} + \text{Uncertainty}$$
   - Guarantees the algebraic identity `Reliability - Resolution + Uncertainty == Brier` within $10^{-12}$ across both discrete probability levels (`n_bins=None`) and uniform bin partitions (`n_bins=10`).
   - Evaluates **paired multi-horizon forecasts (`30d` vs `7d` vs `1d` pre-release)** on identical outcomes — proving constant climatological uncertainty ($\text{UNC}$) across horizons, exact paired skill improvement ($\text{BSS}_{1\text{d}} - \text{BSS}_{30\text{d}} = (\text{BS}_{30\text{d}} - \text{BS}_{1\text{d}})/\text{UNC}$), event-level win rates, and paired Student-$t$ statistics.
   - Computes two-sided 95% **Wilson score confidence intervals**, **Expected Calibration Error (ECE)**, **Binary Log-Loss**, and half-year **Calibration Drift** across macro catalyst families.
2. **Strict Publisher Attribution, Provenance Tiers & Optional Key-Aware FRED Verification (`src/macro_cal/pipeline.py`, `src/macro_cal/fred.py`)**:
   - Follows the `credit-card-data` publisher rule: series redistributed by FRED (such as Bureau of Labor Statistics `CPILFESL`, `CPIAUCSL`, `UNRATE`, `PAYEMS` and Bureau of Economic Analysis `PCEPILFE`) are credited directly to their originating statistical agencies, never to the Federal Reserve.
   - Follows the `market-calibration-atlas` R2-7 rule: **no raw Kalshi parquet price files (`downloads/forward-kalshi-*.parquet`) or unlicensed third-party order-book dumps are stored or redistributed**.
   - Every event record and scorecard carries an explicit evidence-tier badge (`fixture-proven`, `seen on the data`, or `seen live`).
   - Includes an optional key-aware `macro-cal fetch-fred` CLI subcommand (`FRED_API_KEY` env var) to verify `DFEDTARU`, `CPILFESL`, `UNRATE`, and `REVOLSL` release values with `--dry-run` support, credential redaction, and strictly offline mocked tests.
3. **Self-Contained Static SVG Dashboard (`src/macro_cal/render.py` -> `docs/index.html`)**:
   - Inline SVG Reliability Diagram with 45-degree perfect-calibration diagonal, Wilson 95% CI error bars, and $\sqrt{n}$-scaled sample-size markers.
   - Inline SVG Murphy Brier Score Decomposition comparison across `FOMC`, `CPI`, `LABOR`, and `CREDIT_G19`.
   - Inline SVG **Multi-Horizon Brier Decay Curve (`30d → 7d → 1d`)** and **Paired Skill Improvement (`BSS_1d − BSS_30d`)** charts with exact Murphy decomposition tables.
   - Upcoming Macro Catalyst Calendar (`FOMC`, `CPI`, `Jobs`, `BEA PIO`, `Fed G.19`) and interactive 52-event audit registry.

## Quickstart

```bash
python -m pytest -v
python -m macro_cal.pipeline

# Offline dry-run check of key-aware FRED release verification (no HTTP calls)
python -m macro_cal.pipeline fetch-fred --dry-run
```

To install as a package or run live FRED verification with your own API key:

```bash
python -m pip install -e ".[dev]"
macro-cal --fixture data/fixtures/macro_events_benchmark.json --output docs/index.html

# Optional live verification (requires FRED_API_KEY in environment; never run in CI/pytest)
FRED_API_KEY="your-key-here" macro-cal fetch-fred --json
```

## Benchmark Summary (v0.2 · 52 Fixture-Proven Benchmark Events, 7-Day Primary Horizon, illustrative probabilities)

| Catalyst Family | Originating Publisher | FRED Series | Events ($N$) | Brier ($\text{BS}$) | Reliability ($\text{REL}$) | Resolution ($\text{RES}$) | Uncertainty ($\text{UNC}$) | Skill ($\text{BSS}$) | ECE | Provenance |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| **FOMC Rate Decisions** | Board of Governors of the Federal Reserve System | `DFEDTARU`, `DFEDTARL`, `EFFR` | 13 | 0.0646 | 0.0262 | 0.1982 | 0.2367 | +72.7% | 0.1469 | `fixture-proven` |
| **Core CPI Surprises** | U.S. Bureau of Labor Statistics (BLS) | `CPILFESL`, `CPIAUCSL` | 13 | 0.1613 | 0.0843 | 0.1361 | 0.2130 | +24.3% | 0.2600 | `fixture-proven` |
| **Labor (U-3 / NFP)** | U.S. Bureau of Labor Statistics (BLS) | `UNRATE`, `PAYEMS` | 13 | 0.2074 | 0.0215 | 0.0508 | 0.2367 | +12.4% | 0.1092 | `fixture-proven` |
| **Consumer Credit (G.19)** | Board of Governors of the Federal Reserve System | `REVOLSL`, `CORCCACBS`, `DRCCLACBS` | 13 | 0.1446 | 0.0549 | 0.1233 | 0.2130 | +32.1% | 0.1854 | `fixture-proven` |
| **Portfolio Rollup (ALL)** | Federal Reserve Board & U.S. BLS | All 4 families | **52** | **0.1445** | **0.0312** | **0.1131** | **0.2263** | **+36.2%** | **0.1362** | `fixture-proven` |

## Multi-Horizon Paired Comparison (v0.2 · `30d` vs `7d` vs `1d` Pre-Release)

| Catalyst Family | Events ($N$) | 30d Brier ($\text{BSS}$) | 7d Brier ($\text{BSS}$) | 1d Brier ($\text{BSS}$) | $\Delta\text{BS}$ ($1\text{d}-30\text{d}$) | Paired Skill Gain ($\text{BSS}_{1\text{d}}-\text{BSS}_{30\text{d}}$) | 1d Win Rate ($t$) | Provenance |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| **FOMC Rate Decisions** | 13 | 0.1369 (+42.1%) | 0.0646 (+72.7%) | 0.0358 (+84.9%) | -0.1012 | +42.7% | 92% (+3.39) | `fixture-proven` |
| **Core CPI Surprises** | 13 | 0.2243 (-5.3%) | 0.1613 (+24.3%) | 0.1240 (+41.8%) | -0.1002 | +47.0% | 92% (+3.78) | `fixture-proven` |
| **Labor (U-3 / NFP)** | 13 | 0.2345 (+0.9%) | 0.2074 (+12.4%) | 0.1757 (+25.8%) | -0.0588 | +24.8% | 85% (+1.82) | `fixture-proven` |
| **Consumer Credit (G.19)** | 13 | 0.1999 (+6.2%) | 0.1446 (+32.1%) | 0.1058 (+50.3%) | -0.0941 | +44.2% | 100% (+7.85) | `fixture-proven` |
| **Portfolio Rollup (ALL)** | **52** | **0.1989 (+12.1%)** | **0.1445 (+36.2%)** | **0.1103 (+51.3%)** | **-0.0886** | **+39.1%** | **92% (+7.14)** | `fixture-proven` |

## Oil: experts against futures, and the self-fulfilling problem (scored 2026-12-09)

Page: [`docs/oil.html`](docs/oil.html). Method, frozen before scoring: [`docs/SPEC-oil-experts-vs-futures.md`](docs/SPEC-oil-experts-vs-futures.md). Unlike the benchmark above, these scores use real data and are `seen on the data`.

If a policy maker only ever does what a market prices, the market is always right and has forecast nothing. A fair test of "markets beat experts" needs outcomes the price cannot move. Oil is part-way there: reserve releases, OPEC targets and import controls are set by people who watch the futures price.

**What was scored.** 269 monthly EIA Short-Term Energy Outlook vintages (August 2004 to December 2026) against NYMEX WTI futures (EIA contracts 1 to 4) and a no-change forecast, on the monthly average WTI spot price. This is the comparison of Alquist and Kilian (2010, *Journal of Applied Econometrics* 25(4)) with an expert forecast added. EIA stopped publishing futures settlements on 2024-04-05, so comparisons with futures end with the March 2024 outlook and cover 1 to 4 months only.

| Months ahead | Futures / EIA outlook (MSFE ratio, p) | Futures / no-change | EIA outlook / no-change |
| ---: | --- | --- | --- |
| 1 | 0.821 (p=0.041, n=223) | 0.991 (p=0.074) | 1.200 (p=0.031, n=267) |
| 3 | 0.851 (p=0.090, n=227) | 0.961 (p=0.072) | 1.158 (p=0.107, n=265) |
| 6 | no futures data | no futures data | 1.127 (p=0.186, n=262) |
| 12 | no futures data | no futures data | 0.932 (p=0.407, n=256) |

Below 1 favours the first forecaster. p is a two-sided Diebold-Mariano test with a Newey-West variance. Futures beat the EIA outlook by about a sixth of squared error and beat no-change by 1% to 5%; the outlook is worse than no-change up to six months.

**The reflexivity test.** 91 dated, sourced policy responses, 2003 to 2026 (23 reserve releases, 62 OPEC or OPEC+ target changes, 6 China import-quota changes; [`data/oil/policy_events.json`](data/oil/policy_events.json)). Hypothesis, stated before scoring: the futures' edge over the outlook is larger for forecasts whose window contains a response. **Not supported**: one-sided p = 0.57 at one month (72 windows with a response, 151 without) and 0.31 at three months (122 and 105). This is a weak test. Responses come when prices are moving, the outlook is itself built from futures, windows overlap, and the sample stops before 2026. A null does not show the channel is absent.

**2026 Iran shock.** The $210-220 "price needed to balance the market" quoted on The Argument (2026-12-03) could not be found in any published source. The closest are FGE's $150-200 and about $250, Wood Mackenzie's "approaching $200" scenario, and Matthew Yglesias's $150 against $100 trading (Slow Boring, 2026-03-24). In EIA daily data Brent spot peaked at $138.21 on 2026-04-07 and never closed above $150, while New York Harbor diesel peaked at $225 a barrel-equivalent and was above $200 on 32 days. China's crude imports fell by about a third, but the sources found say Beijing did not order the cut. Timeline and sources: [`data/oil/iran_2026_case.json`](data/oil/iran_2026_case.json). Futures are not scored for 2026: no settlements are stored after April 2024.

**FOMC as the limit case.** Across the 15 scheduled decisions from 2025-01-29 to 2026-10-28, none went against an outcome priced at 80% or more a day or two before; 14 were priced at 80% or more and happened ([`data/fomc/surprise_evidence.json`](data/fomc/surprise_evidence.json), one news-reported figure per meeting). The Committee guides the price before it decides, so this repository's FOMC Brier score (0.0646, illustrative probabilities) is not evidence of foresight. No Kalshi, Polymarket or CME FedWatch series is stored.

To refresh the EIA extracts (needs `xlrd` and `openpyxl`; about 280 MB of raw workbooks, cached outside git): `python scripts/fetch_oil_data.py`.

## Notices

This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis. ([FRED® API Terms of Use](https://fred.stlouisfed.org/docs/api/terms_of_use.html))

Bureau of Labor Statistics (CPI, Employment Situation) and Bureau of Economic Analysis (Personal Income and Outlays) series are public-domain U.S. federal statistical releases credited to their originating agencies. No raw third-party prediction-market parquet files (`downloads/forward-kalshi-*.parquet`) are redistributed in this repository.

## License

Code: MIT. Public macroeconomic release metadata: as published by the respective U.S. federal statistical agencies and subject to the notices above.
