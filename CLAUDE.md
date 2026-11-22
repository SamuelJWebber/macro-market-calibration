# macro-market-calibration — working agreement for Claude Code & Codex sessions

Calibration, Murphy Brier decomposition, and provenance auditing for public U.S. macroeconomic catalysts (`FOMC`, `CPI`, `LABOR`, `CREDIT_G19`). Bridges `market-calibration-atlas` and `credit-card-data`.

## Start and end of every session
- **Start:** read `HANDOFF.md`, run `python -m pytest`, and report status before editing anything.
- **End:** all tests green (`python -m pytest`), rebuild `docs/index.html` and `docs/summary.json` via `python -m macro_cal.pipeline`, and **rewrite** `HANDOFF.md` concisely (<150 lines).

## Commands
```bash
python -m pytest                    # run all unit, pipeline, rendering, and leak-check tests
python -m macro_cal.pipeline        # validate fixtures and rebuild docs/index.html & docs/summary.json
```

## Non-negotiable repository rules
1. **Zero leaks (`tests/test_no_leaks.py`):**
   - No local Windows user-profile paths, AppData paths, OneDrive paths, Unix home directories, API tokens, or personal email addresses anywhere in tracked files or commit metadata.
   - All commits must carry a GitHub noreply address (`70870645+SamuelJWebber@users.noreply.github.com`).
2. **No raw third-party parquet redistribution:**
   - Never commit or redistribute `downloads/forward-kalshi-*.parquet` or unlicensed third-party order-book dumps (`market-calibration-atlas` R2-7).
3. **Originating publisher attribution (`credit-card-data` rule):**
   - Series redistributed by FRED (`CPILFESL`, `CPIAUCSL`, `UNRATE`, `PAYEMS`, `PCEPILFE`) must credit their originating publisher (`U.S. Bureau of Labor Statistics` or `U.S. Bureau of Economic Analysis`), never the Federal Reserve.
   - `validate_event_record()` in `src/macro_cal/pipeline.py` enforces this rule and fails loudly on misattribution.
4. **Evidence vocabulary:**
   - Every event record and scorecard must carry an explicit evidence tier from `("fixture-proven", "seen on the data", "seen live")`. Never collapse tiers or upgrade a fixture claim without live verification.
5. **Mathematical invariants (`src/macro_cal/metrics.py`):**
   - Murphy Brier decomposition must satisfy `reliability - resolution + uncertainty == brier` within `1e-12` for both exact discrete levels (`n_bins=None`) and binned partitions (`n_bins=10`).
   - Wilson 95% confidence intervals must remain strictly within `[0.0, 1.0]` for all `0 <= k <= n`.
6. **Self-contained rendering (`docs/index.html`):**
   - No external CDN scripts or stylesheets. Must render identically from `file://` and GitHub Pages.
