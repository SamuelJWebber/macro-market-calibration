# HANDOFF — macro-market-calibration

**Paused 2026-12-07: fixes only.** Sam asked for no new model-versus-market work; finished corrections are landed
or left ready, nothing new is started. Rewritten 2026-12-07 on branch `claude/work-orders-2026-11-29`.
**This repository is PUBLIC**: agents push branches here and never merge to `main` without Sam's yes.

## Open findings and parked branches (as of 2026-12-07)

- **Ready, not merged: `claude/work-orders-2026-11-29`** (0 behind `main`). Its commits over `main` (`269007f`):
  `3cc055b` flips the two FOMC and two UNRATE `value_check` entries to `checked` (sources cited), `882e3c8` and the
  2026-12-07 commits update README and this HANDOFF. **The merge is a fast-forward of `main` to the branch tip.**
  On the branch, 2026-12-07 (Windows, Python 3.12.10, pytest 9.2.0, `PYTHONPATH=src`): `python -m pytest`
  **41 passed**; `python -m macro_cal.pipeline` rebuilds `docs/index.html` and `docs/summary.json` byte-identically.
  `main` alone: 41 passed. Waits on Sam's yes.
- **`main`'s own HANDOFF.md is stale** until that merge: it still says `main` is v0.2.0 with wrong facts. That is
  false since `269007f` (2026-11-29), which put the correction on `main`.
- **No live page.** The README linked `https://samueljwebber.github.io/macro-market-calibration/`; it returned 404 on
  2026-12-07 (Pages not enabled, no copy in the site repository). The branch's README now points at
  `docs/index.html`. Turning Pages on is Sam's call (it publishes the dashboard).
- No scheduled job or live cohort exists here: `ci.yml` runs on push and PR to `main` and on dispatch only.

## Current state (2026-12-07)

- `main` at `269007f` (2026-11-29) carries the benchmark correction (WO-MARKET-CALIBRATION-2) and the
  "Illustrative probabilities" banner. Corrected scores, shown on `main` since 2026-11-29: Brier **0.1445**
  (REL 0.0312, RES 0.1131, UNC 0.2263), ECE 0.1362; FOMC 0.0646, CPI 0.1613, LABOR 0.2074 (two flips cancel),
  CREDIT_G19 0.1446; paired ΔBSS(1d−30d) +39.1% (30d 0.1989 → 1d 0.1103).
- The branch README adds a dated "Corrected 2026-11-29" note with those numbers, so a reader of the public page
  sees when they changed.

## What the 2026-11-29 correction changed

- Eight records in `data/fixtures/macro_events_benchmark.json`: FOMC-2026-03 (hold, 3.50-3.75%); FOMC-2026-09
  (+25 bp to 3.75-4.00%); release dates CPI-2025-09 (2025-10-24), CPI-2026-01 (2026-02-13), LABOR-2025-11
  (2025-12-16); G19-2026-05 2.92% (outcome 0 → 1); G19-2024-11 3.23%; LABOR-2026-09 4.2% (outcome 0 → 1);
  LABOR-2025-11 4.5% latest vintage (outcome 1 → 0).
- Fields `forecast_provenance`, per-event `forecast_source` and `value_check` (`checked` or `unverified`, with source
  and vintage); `validate_event_record()` enforces them. Evidence tiers untouched (all `fixture-proven`).

## What was and was not checked

- `checked`: G19-2026-05 and G19-2024-11 (ALFRED DRCCLACBS vintages), the three release dates (ALFRED release
  lists), and on the branch both FOMC records (statements of 2026-03-18 and 2026-09-16, public fed-language-watch
  archive) and both UNRATE records (latest vintage in the public credit-card-data snapshot; first prints not compared).
- Everything else stays `unverified`, including G19-2024-03 and G19-2026-02 (latest REVOLSL vintage disagrees).
- No Kalshi or Polymarket prices are fetched, stored or scored here (R-024/R-022's claim; atlas R2-7).

## Next steps (only if Sam lifts the pause)

1. Sam: fast-forward `main` to `claude/work-orders-2026-11-29`.
2. v0.3 steps (Core PCE, FRED workflow, rolling recalibration) all wait on a sourced probability set or Sam's FRED
   key; more hand-entered probabilities add nothing.

## Rules that bit before

- Commits must carry `70870645+SamuelJWebber@users.noreply.github.com` (`tests/test_no_leaks.py`); this clone's
  `user.email` is set to it. No local paths or personal emails in tracked text.
- Clone with `core.autocrlf=false` on Windows; run with `PYTHONPATH=src` unless the package is installed.
- End of session: `python -m pytest` green, `python -m macro_cal.pipeline` rebuild clean, HANDOFF rewritten.
