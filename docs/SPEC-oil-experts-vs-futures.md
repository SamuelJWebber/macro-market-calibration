# SPEC: oil price forecasts, EIA's outlook against the futures strip

Frozen 2026-12-09, before any forecast was scored. Changes after this commit are listed under "Amendments" at the
bottom with a date and a reason; the method above that line is not edited.

## The question

A deep futures market is often said to beat subject experts. For crude oil the claim has a standard test:
Alquist and Kilian (2010), "What do we learn from the price of crude oil futures?", *Journal of Applied
Econometrics* 25(4), 539-573, compared the futures price with a no-change forecast and found that futures did
not beat no-change. This study repeats that comparison with a dated public expert forecast added, and then asks
a second question the first cannot answer: is the futures' edge over the expert larger when a policy maker who
watches the price acted during the forecast window? If so, part of "the market was right" is "the policy maker
answered the price".

## Forecasters

| Name | What it is | Source |
| --- | --- | --- |
| STEO | The monthly West Texas Intermediate (WTI) spot average for each future month in Table 2 (series `WTIPUUS`) of the EIA Short-Term Energy Outlook, one vintage per month | Archived workbooks, `https://www.eia.gov/outlooks/steo/outlook.php`, August 2004 on |
| Futures | NYMEX light sweet crude contracts 1 to 4, daily settlement | EIA series `RCLC1` to `RCLC4` (EIA stopped updating them after 2024-04-05) |
| No-change | The WTI spot price at the forecast date | EIA series `RWTC`, daily |

The outcome is the monthly average of the daily WTI spot price (`RWTC`), for every calendar month that is complete
in the download. Brent (`BREPUUS` in the outlook, `RBRTE` spot) is scored for STEO against no-change only: EIA
publishes no Brent futures, and no free source of dated Brent or longer-dated WTI contracts with terms that allow
storing them here was adopted. The futures comparison is therefore limited to 1 to 4 months ahead.

## Timing

- **Origin.** One per STEO vintage. The release date is the one on EIA's archive page.
- **Snapshot window.** The five most recent days with a WTI spot price strictly before the release date. The
  futures forecast is the mean settlement over the window; the no-change forecast is the mean spot over the
  window. EIA describes its own price forecast as starting from a five-day futures average ending a few days
  before release, so the three forecasters see about the same information; STEO may be a few days older.
- **Horizon.** `h` = months from the release month `t` to the target month `t+h`. Scored: 1, 3, 6, 12 for STEO
  against no-change; 1, 2, 3, 4 for anything involving futures.
- **Contract mapping.** A contract for delivery in month `m` stops trading around the 20th of month `m-1`, so on
  any day up to the 17th of month `t`, contract `k` delivers in month `t+k`. Futures forecast for `t+h` =
  contract `h`. An origin whose window ends after the 17th, or whose window lacks any of the five settlements for
  the contract, is left out of the futures comparisons and counted.
- **Pairing.** Each comparison uses only origins where both forecasts and the outcome exist.

## Scores

- Error = forecast minus outcome. Reported per forecaster and horizon: n, bias, RMSE.
- **MSFE ratio** of A to B (below 1: A better). Primary loss: squared error in dollars per barrel, as in
  Alquist and Kilian. Robustness: squared error of the log price (a forecast or outcome at or below zero is
  dropped from the log scores and counted).
- **Diebold-Mariano test** on the loss differential `d = L_B - L_A`, long-run variance by Newey-West with a
  Bartlett kernel and truncation lag `h` (errors overlap for `h` months), the Harvey-Leybourne-Newbold
  small-sample factor, two-sided p-value from Student's t with `n-1` degrees of freedom. If the estimated
  variance is not positive the test is reported as not available.
- Pairs: Futures vs No-change, STEO vs No-change, Futures vs STEO.
- Sub-periods reported without a test: origins to 2014-12, and from 2015-01.

## The policy-response overlay

- **Events** (`data/oil/policy_events.json`): announcement dates of (a) US Strategic Petroleum Reserve emergency
  sales and exchanges and IEA coordinated stock releases, (b) OPEC and OPEC+ changes to the production target,
  (c) documented changes to China's crude import quotas. Each has a source. Several events on one day in one
  class count once. An event dated only to a month covers that whole month.
- **Flag.** A forecast (origin, `h`) is flagged when at least one event falls after the last snapshot day and on
  or before the last day of the target month.
- **Hypothesis H1 (stated before scoring).** The futures' edge over STEO, `d = e_STEO^2 - e_Futures^2` on log
  prices, is larger for flagged forecasts than for unflagged ones.
- **Test.** OLS of `d` on a constant and the flag, HAC (Bartlett, lag `h`) standard error, one-sided p-value for
  a positive coefficient, at `h` = 1 and 3. Also shown: the MSFE ratio Futures/STEO within each group, the same
  in dollars, and the split by class (SPR, OPEC). A group with fewer than 12 forecasts gets no test.
- **Limits, known in advance.**
  1. Endogeneity. A response is announced when the price has moved a lot, and that is when every forecast misses
     by more. A larger gap in flagged windows can come from volatility alone. Log errors reduce this, they do not
     remove it.
  2. The flag marks that a response happened, not that it changed the price, and not that the futures expected it.
  3. STEO is itself built from the futures price, so the two are not independent forecasters.
  4. At three months most windows contain an OPEC decision, so the unflagged group is small; windows overlap, so
     the effective sample is far below the count.
  5. The futures series ends in April 2024, so the 2026 Iran shock is outside the scored sample. It is a case
     study with sourced numbers only.
  6. One hypothesis, tested at two horizons and split two ways: a single p-value below 0.05 is weak evidence.

## Evidence wording

Results computed here from the cached EIA files are "seen on the data". Nothing here is "seen live". The existing
52-event benchmark stays "fixture-proven" and its probabilities stay illustrative.

## Reproduce

`python scripts/fetch_oil_data.py` downloads the EIA files (one request a second, identified User-Agent), keeps
the raw workbooks in `data/oil/raw/` (not committed: about 270 MB), and writes the tidy CSVs and
`data/oil/sources.json` (URL, fetch date, size and SHA-256 of every file). `python -m macro_cal.pipeline` scores
from the CSVs with the standard library only.

## Amendments

- 2026-12-09, after scoring, no change to any score. (a) The sentence under "Snapshot window" saying EIA starts
  its price forecast from a five-day futures average was written from memory and was not checked against an EIA
  document; read it as an assumption. What is certain is only that the window ends before the release date.
  (b) One more EIA daily series, New York Harbor ultra-low-sulfur diesel, was added for the 2026 case study. It is
  described, not scored. (c) The archive holds 269 workbooks; the raw cache is about 280 MB.
