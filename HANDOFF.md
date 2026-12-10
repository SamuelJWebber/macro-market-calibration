# HANDOFF — macro-market-calibration

Rewritten 2026-12-09 on branch `claude/oil-experts-vs-futures-2026-12-09`. The repository was paused 2026-12-07
(fixes only); Sam reopened it on 2026-12-09 for the oil study below and nothing else.
**This repository is PUBLIC**: agents push branches here and never merge to `main` without Sam's yes.

## Open findings and parked branches (as of 2026-12-09)

- **Merged to `main` on 2026-12-09 with Sam's yes: `claude/oil-experts-vs-futures-2026-12-09`.** It added the oil
  study, the policy-response overlay, the 2026 Iran case study, the FOMC limit case, `docs/oil.html`, a README section
  and 11 tests. Before the merge: `python -m pytest` 52 passed. `python -m macro_cal.pipeline` rebuilds
  `docs/index.html`, `docs/summary.json`, `docs/oil.html` and `docs/oil_summary.json`.
- **Kalshi's Developer Agreement v1.1 was read on 2026-12-09** (kalshi.com/developer-agreement): API data may be stored
  only for one's own trading and not shared without written authorization. This repository holds no Kalshi prices, so
  nothing here changes; keep it that way.
- **The $210-220 analyst figure from The Argument (2026-12-03) is unsourced.** No published source gives it. Closest
  published: FGE $150-200 (2026-03-31) and about $250 (2026-04-27), Wood Mackenzie "approaching $200" (2026-05-20),
  Yglesias $150 against $100 (Slow Boring, 2026-03-24). The page says so.
- **"China rationed imports by administrative order" is only partly supported.** Imports fell about a third (EIA:
  12.0 to 8.1 million b/d), but Columbia CGEP and Foreign Policy say Beijing did not order the cut; independents got
  extra quotas. No 2026 import-quota cut was found.
- **No futures data after 2024-04-05.** EIA stopped publishing NYMEX settlements. Every futures comparison ends with
  the March 2024 outlook, 1 to 4 months ahead only, and the 2026 shock is not scored for futures. A free source
  whose terms allow storing Brent or longer-dated WTI contracts was not found; this needs Sam's decision (a licensed
  source, or leave it).
- **Evidence quality of the hand-compiled files.** `data/oil/policy_events.json`: 54 entries opened, 41 seen only
  in search-result text (`source_checked`). Three 2026 entries were re-opened by the coordinating session (DOE
  2026-03-11, IEA 2026-03-11, OPEC 2026-03-01) and matched. `data/fomc/surprise_evidence.json` leans on some
  low-authority outlets for 2025-26 probabilities; CME's terms pages timed out, so the "no republishing" reading rests
  on search-result text. EIA prices in the case file were re-derived from the downloaded EIA series and matched.
- **No live page.** GitHub Pages is not enabled (checked 2026-12-07); turning it on is Sam's call. `docs/oil.html`
  links to `../data/...`, which works in the repository and from a local copy but not under a Pages `docs/` root.
- No scheduled job exists here: `ci.yml` runs on push and PR to `main` and on dispatch only.

## Results on the branch (scored 2026-12-09, "seen on the data")

Method frozen first in `docs/SPEC-oil-experts-vs-futures.md` (commit `06274f7`, before any scoring; one amendment
note added after, no score changed).

- Data: 269 EIA Short-Term Energy Outlook workbooks (2004-08 to 2026-12, Table 2 WTI and Brent), EIA daily WTI and
  Brent spot, NYMEX contracts 1 to 4, New York Harbor diesel. `data/oil/sources.json` has URL, date, size, SHA-256.
- WTI, MSFE ratios (below 1 favours the first), Diebold-Mariano p with Newey-West variance:
  - Futures / EIA outlook: 0.821 (p 0.041, n 223) at 1 month; 0.838, 0.851 (p 0.090), 0.831 at 2, 3, 4 months.
  - Futures / no-change: 0.991, 0.967 (p 0.026), 0.961, 0.951 at 1 to 4 months. Small gain, as in Alquist-Kilian.
  - EIA outlook / no-change: 1.200 (p 0.031), 1.158, 1.127 at 1, 3, 6 months; 0.932 (p 0.41) at 12.
  - Brent outlook / no-change (from 2012-07): 1.07, 1.08, 1.17, 1.01; none significant.
- Overlay (H1: futures' edge over the outlook is larger when a policy response falls in the window): not supported.
  Log-loss test, one-sided p: 0.57 at 1 month (72 flagged, 151 not), 0.31 at 3 months (122, 105). By class, the
  smallest p is 0.11 (OPEC, 3 months). Weak test: endogeneity, overlap, outlook built from futures.
- 2026 from EIA daily data: Brent spot 71.32 on 02-27, peak 138.21 on 04-07, never above 150; New York Harbor
  diesel peak 225 a barrel-equivalent on 09-16, above 200 on 32 days; diesel margin over Brent 29 (2025 mean) to
  80-94 (July to November 2026). EIA's outlook never forecast a monthly Brent average above 124.
- FOMC: 0 of 15 scheduled decisions (2025-01-29 to 2026-10-28) went against an outcome priced at 80% or more;
  14 were priced at 80% or more and happened; one had no outcome at 80%. Not scored as probabilities, a count only.
- Unchanged: the 52-event benchmark (Brier 0.1445; FOMC 0.0646) is still illustrative and `fixture-proven`.

## Files added

- `scripts/fetch_oil_data.py` (manual; needs `xlrd`, `openpyxl`; one request a second; raw cache in
  `data/oil/raw/`, ignored, about 280 MB).
- `data/oil/`: `eia_daily_prices.csv`, `steo_crude_price_vintages.csv`, `sources.json`, `policy_events.json`,
  `iran_2026_case.json`. `data/fomc/surprise_evidence.json`.
- `src/macro_cal/oil.py` (scoring, standard library only), `src/macro_cal/render_oil.py`, `tests/test_oil.py`.
- `src/macro_cal/pipeline.py` now also writes `oil.html` and `oil_summary.json` beside the dashboard.

## Next steps (each waits on Sam)

1. Read `docs/oil.html`; say if anything on it should change.
2. Decide on a futures source for 2024-04 onward (and Brent, and 6 to 12 months), or accept the gap.
3. If the study continues: re-open the 41 `snippet` policy events; extend the FOMC count before 2025 from the
   Gurkaynak-Sack-Swanson or Bauer-Swanson data appendices; ask the podcast hosts where $210-220 came from.
4. Older, still parked: v0.3 steps (Core PCE, FRED workflow, rolling recalibration) wait on a sourced probability
   set or Sam's FRED key.

## Rules that bit before

- Commits must carry `70870645+SamuelJWebber@users.noreply.github.com` (`tests/test_no_leaks.py`). No local paths or
  personal emails in tracked text.
- Clone with `core.autocrlf=false`; run with `PYTHONPATH=src` unless installed. **Python's `write_text` and the
  editor tools write CRLF on Windows**: on 2026-12-09 three source files turned into whole-file diffs. Check
  `git ls-files --eol` before committing and pass `newline="\n"` when writing.
- Git Bash heredocs un-escape backslashes: a patch script written through one broke `pipeline.py` on 2026-12-09.
- EIA's archive table pads some release dates and not others and drops three `<tr>` tags in 2019; a regex that
  spans rows pairs a workbook with the wrong date. `parse_archive_page` reads one row at a time.
- End of session: `python -m pytest` green, `python -m macro_cal.pipeline` rebuild clean, HANDOFF rewritten.
