# HANDOFF — macro-market-calibration

Last updated: 2026-11-29 (branch `claude/work-orders-2026-11-29`, not on `main`)

## Current state
- `main` is still v0.2.0 (`de31f32`): the public page there shows hand-entered probabilities as calibration results and carries wrong facts.
- The branch holds the correction (WO-MARKET-CALIBRATION-2). **Merging it changes the public page and needs Sam's yes** (asked once in the work-order session; no answer recorded yet).
- Tests: `python -m pytest` → 41 passed (34 before plus 7 in `tests/test_fixture_provenance.py`). `python -m macro_cal.pipeline` rebuilds `docs/` byte-identically (`git diff --exit-code docs/index.html docs/summary.json` clean). Run with `PYTHONPATH=src` unless the package is installed.
- Scores with the corrections: Brier 0.1445 (REL 0.0312, RES 0.1131, UNC 0.2263), ECE 0.1362; FOMC 0.0646, CPI 0.1613, LABOR 0.2074 (two flips cancel), CREDIT_G19 0.1446; paired ΔBSS(1d−30d) +39.1% (30d 0.1989 → 1d 0.1103). These match the work order's expected numbers.

## What changed on the branch
- Eight records corrected in `data/fixtures/macro_events_benchmark.json`:
  - FOMC-2026-03: title now a hold; value "3.75% upper bound (hold, 3.50-3.75%)".
  - FOMC-2026-09: value "4.00% upper bound (+25 bps hike to 3.75-4.00%)".
  - CPI-2025-09 release 2025-10-24; CPI-2026-01 release 2026-02-13; LABOR-2025-11 release 2025-12-16.
  - G19-2026-05: 2.92%, outcome 0 → 1. G19-2024-11: 3.23%.
  - LABOR-2026-09: 4.2%, outcome 0 → 1. LABOR-2025-11: 4.5% (latest vintage), outcome 1 → 0.
- New dataset field `forecast_provenance`; new per-event `forecast_source` ("illustrative: hand-entered; no venue, contract or timestamp") and `value_check` (`checked` or `unverified`, with source and vintage). Release-date corrections also carry `release_date_check`.
- `validate_event_record()` requires a non-empty `forecast_source` and a valid `value_check` (a `checked` one must cite source and vintage).
- `render.py`: amber "Illustrative probabilities" banner under the page title, from `forecast_provenance`. `pipeline.py` notices reworded to say what was checked. README opens with the illustrative note; both tables regenerated.
- Evidence tiers untouched (all `fixture-proven`). No Kalshi or Polymarket prices fetched or scored (that is R-024/R-022's claim).

## What was and was not checked (be precise)
- **Checked in this session** against stored ALFRED data: G19-2026-05 (DRCCLACBS vintage 2026-05-19, 2026-Q1 = 2.92), G19-2024-11 (vintage 2024-11-20, 2024-Q3 = 3.23), and the three release dates (ALFRED CPI and Employment Situation release lists, created 2026-11-09). The atlas copies were read, but the fixture cites only the public ALFRED series.
- **Applied but not re-read here, so marked `unverified`:** the two FOMC records (Fed statements) and the two UNRATE records (FRED UNRATE as of 2026-11-21). `add_repo` for `fed-language-watch` and `credit-card-data` was denied in this session, so their numbers come from the work order's evaluation. Re-check them when the sources are reachable, then flip status to `checked`.
- All other values (including G19-2024-03 and G19-2026-02, where the latest REVOLSL vintage disagrees but G.19 revisions can be large) stay `unverified`.

## Next steps
1. Sam's call: put the branch on `main` (public page changes), or keep it on the branch.
2. Re-read the Fed statements for 2026-03 and 2026-09 and UNRATE for 2025-11 and 2026-09; mark `checked`.
3. v0.3 step 2 (Core PCE, `PCEPILFE`) waits for a sourced probability set (R-024's output via the registry); more hand-entered probabilities would add nothing.
4. v0.3 step 1 (FRED workflow) needs Sam's FRED key and a per-vintage, per-event comparison; `fetch-fred` reads only each series' latest point.
5. v0.3 step 3 (rolling recalibration) waits for a sourced set; on 52 illustrative points it shows code, not evidence.

## Notes
- CI (`ci.yml`) runs pytest and a deterministic rebuild; its run status was not visible from the cloud session.
- Commits carry the GitHub noreply address; `tests/test_no_leaks.py` passes.
