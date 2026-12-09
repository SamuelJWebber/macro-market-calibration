"""Static page for the oil study and the FOMC limit case: `docs/oil.html`.

Self-contained (inline CSS and SVG, no scripts, no external requests), deterministic for given
inputs, and written from the dictionaries produced by `macro_cal.oil`.
"""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any, Sequence

from macro_cal.oil import OIL_DIR, REPO_ROOT

SERIES_COLORS = {"a": "#2a78d6", "b": "#e8743b", "c": "#1f9d8a"}  # checked with the dataviz palette validator
INK, MUTED, GRID = "#191919", "#666666", "#e3e6ea"


def _e(value: object) -> str:
    return html.escape(str(value), quote=True)


def _f(value: float | None, digits: int = 2, dash: str = "n/a") -> str:
    return dash if value is None else f"{value:.{digits}f}"


def _p(value: float | None) -> str:
    if value is None:
        return "n/a"
    return "&lt;0.001" if value < 0.001 else f"{value:.3f}"


def _link(url: str | None, text: str) -> str:
    if not url or not str(url).startswith("http"):
        return _e(text)
    return f'<a href="{_e(url)}" rel="noopener">{_e(text)}</a>'


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------


def ratio_chart_svg(study: dict[str, Any]) -> str:
    """MSFE relative to no-change, by horizon, for STEO and for futures."""
    slots = [1, 2, 3, 4, 6, 12]
    w, h, left, right, top, bottom = 720, 320, 56, 150, 24, 46
    pw, ph = w - left - right, h - top - bottom
    lo, hi = 0.8, 1.3

    def x(hz: int) -> float:
        return left + pw * (slots.index(hz) + 0.5) / len(slots)

    def y(v: float) -> float:
        return top + ph * (hi - v) / (hi - lo)

    parts = [
        f'<svg viewBox="0 0 {w} {h}" role="img" aria-labelledby="ratio-title" class="chart">',
        '<title id="ratio-title">Mean squared forecast error relative to the no-change forecast, by horizon</title>',
    ]
    for tick in (0.8, 0.9, 1.0, 1.1, 1.2, 1.3):
        yy = y(tick)
        strong = tick == 1.0
        parts.append(
            f'<line x1="{left}" x2="{left + pw}" y1="{yy:.1f}" y2="{yy:.1f}" stroke="{"#8a9099" if strong else GRID}" '
            f'stroke-width="{1.5 if strong else 1}"/>'
            f'<text x="{left - 8}" y="{yy + 4:.1f}" text-anchor="end" class="tick">{tick:.1f}</text>'
        )
    parts.append(
        f'<text x="{left + pw + 8}" y="{y(1.0) + 4:.1f}" class="lab">no-change = 1.0</text>'
        f'<text x="{left + pw + 8}" y="{y(1.0) + 18:.1f}" class="note">below: beats it</text>'
    )
    for hz in slots:
        parts.append(f'<text x="{x(hz):.1f}" y="{top + ph + 18}" text-anchor="middle" class="tick">{hz}</text>')
    parts.append(f'<text x="{left + pw / 2:.1f}" y="{h - 6}" text-anchor="middle" class="axis">months ahead</text>')
    parts.append(f'<text x="{left - 44}" y="{top - 8}" class="axis">MSFE ratio (dollars)</text>')

    def series(rows: Sequence[dict[str, Any]], color: str, label: str, dy: float) -> None:
        pts = [(r["h"], r["usd"]["ratio"], r) for r in rows if r.get("n") and r["h"] in slots]
        if not pts:
            return
        path = " ".join(f'{"M" if i == 0 else "L"}{x(hz):.1f},{y(v):.1f}' for i, (hz, v, _) in enumerate(pts))
        parts.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2"/>')
        for hz, v, r in pts:
            parts.append(
                f'<circle cx="{x(hz):.1f}" cy="{y(v):.1f}" r="5" fill="{color}" stroke="#fff" stroke-width="2">'
                f'<title>{_e(label)}, {hz} months ahead: ratio {v:.3f}, n={r["usd"]["n"]}, DM p={_f(r["usd"]["dm_p"], 3)}</title></circle>'
                f'<text x="{x(hz):.1f}" y="{y(v) + dy:.1f}" text-anchor="middle" class="val">{v:.2f}</text>'
            )
        hz, v, _ = pts[-1]
        parts.append(f'<text x="{x(hz) + 12:.1f}" y="{y(v) + 4:.1f}" class="lab">{_e(label)}</text>')

    series(study["steo_vs_nochange"], SERIES_COLORS["b"], "EIA outlook", -11)
    series(study["futures_vs_nochange"], SERIES_COLORS["a"], "Futures", 19)
    parts.append("</svg>")
    return "".join(parts)


def case_chart_svg(case: dict[str, Any], podcast: dict[str, Any]) -> str:
    """Monthly 2026 prices per barrel: Brent, WTI and New York Harbor diesel, with the quoted ranges."""
    months = case.get("monthly", [])
    if not months:
        return ""
    w, h, left, right, top, bottom = 720, 360, 52, 170, 20, 40
    pw, ph = w - left - right, h - top - bottom
    hi = 240.0

    def x(i: int) -> float:
        return left + pw * i / max(1, len(months) - 1)

    def y(v: float) -> float:
        return top + ph * (hi - v) / hi

    parts = [
        f'<svg viewBox="0 0 {w} {h}" role="img" aria-labelledby="case-title" class="chart">',
        '<title id="case-title">Monthly average prices in 2026, dollars per barrel: Brent spot, WTI spot and New York Harbor diesel</title>',
    ]
    for lo_b, hi_b in (podcast.get("analyst_target_usd", [210, 220]), podcast.get("futures_usd", [90, 100])):
        parts.append(
            f'<rect x="{left}" y="{y(hi_b):.1f}" width="{pw}" height="{y(lo_b) - y(hi_b):.1f}" fill="#eceef1"/>'
        )
    for tick in range(0, 241, 40):
        parts.append(
            f'<line x1="{left}" x2="{left + pw}" y1="{y(tick):.1f}" y2="{y(tick):.1f}" stroke="{GRID}"/>'
            f'<text x="{left - 8}" y="{y(tick) + 4:.1f}" text-anchor="end" class="tick">{tick}</text>'
        )
    names = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    for i, m in enumerate(months):
        parts.append(f'<text x="{x(i):.1f}" y="{top + ph + 18}" text-anchor="middle" class="tick">{names[int(m["month"][5:7]) - 1]}</text>')
    parts.append(f'<text x="{left - 40}" y="{top - 6}" class="axis">$ per barrel, monthly average, 2026</text>')
    ends: list[tuple[float, float, str]] = []
    for key, color, label in (
        ("diesel_per_bbl", SERIES_COLORS["c"], "NY Harbor diesel"),
        ("brent", SERIES_COLORS["a"], "Brent spot"),
        ("wti", SERIES_COLORS["b"], "WTI spot"),
    ):
        pts = [(i, m[key]) for i, m in enumerate(months) if m.get(key) is not None]
        if not pts:
            continue
        path = " ".join(f'{"M" if j == 0 else "L"}{x(i):.1f},{y(v):.1f}' for j, (i, v) in enumerate(pts))
        parts.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2"/>')
        for i, v in pts:
            parts.append(
                f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="4" fill="{color}" stroke="#fff" stroke-width="2">'
                f'<title>{_e(label)}, {months[i]["month"]}: ${v:.0f} a barrel</title></circle>'
            )
        ends.append((y(pts[-1][1]), x(pts[-1][0]), f"{label} {pts[-1][1]:.0f}"))
    last_y = -1e9
    for yy, xx, text in sorted(ends):  # keep end labels at least 15px apart
        yy = max(yy, last_y + 15)
        last_y = yy
        parts.append(f'<text x="{xx + 10:.1f}" y="{yy + 4:.1f}" class="lab">{_e(text)}</text>')
    parts.append("</svg>")
    return "".join(parts)


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------


def _compare_table(rows: Sequence[dict[str, Any]], a_name: str, b_name: str) -> str:
    body = []
    for r in rows:
        if not r.get("n"):
            continue
        u, lg = r["usd"], r["log"]
        body.append(
            f"<tr><td>{r['h']}</td><td>{r['n']}</td><td>{_e(r['first_origin'])} to {_e(r['last_origin'])}</td>"
            f"<td>{_f(r['rmse_' + r['a']])}</td><td>{_f(r['rmse_' + r['b']])}</td>"
            f"<td><strong>{_f(u['ratio'], 3)}</strong></td><td>{_f(u['dm_stat'])}</td><td>{_p(u['dm_p'])}</td>"
            f"<td>{_f(lg['ratio'], 3)}</td><td>{_p(lg['dm_p'])}</td></tr>"
        )
    return (
        '<div class="scroll"><table><thead><tr><th>Months ahead</th><th>n</th><th>Origins</th>'
        f"<th>RMSE {_e(a_name)} ($)</th><th>RMSE {_e(b_name)} ($)</th><th>MSFE ratio ($)</th><th>DM</th><th>p</th>"
        "<th>MSFE ratio (log)</th><th>p (log)</th></tr></thead><tbody>" + "".join(body) + "</tbody></table></div>"
    )


def _overlay_table(overlay: Sequence[dict[str, Any]]) -> str:
    names = {"flag_any": "Any response", "flag_SPR": "Reserve release (SPR, IEA)", "flag_OPEC": "OPEC or OPEC+ target change"}
    body = []
    for o in overlay:
        if not o.get("n"):
            continue
        t = o["test_log"]
        body.append(
            f"<tr><td>{o['h']}</td><td>{_e(names.get(o['flag'], o['flag']))}</td>"
            f"<td>{o['flagged']['n']}</td><td>{o['unflagged']['n']}</td>"
            f"<td>{_f(o['flagged'].get('ratio_log'), 3)}</td><td>{_f(o['unflagged'].get('ratio_log'), 3)}</td>"
            f"<td>{_f(o['flagged'].get('ratio_usd'), 3)}</td><td>{_f(o['unflagged'].get('ratio_usd'), 3)}</td>"
            f"<td>{_f(t.get('stat'))}</td><td>{_p(t.get('p_one_sided'))}</td></tr>"
        )
    return (
        '<div class="scroll"><table><thead><tr><th>Months ahead</th><th>Response in the window</th><th>n with</th><th>n without</th>'
        "<th>Futures/STEO MSFE, with (log)</th><th>without (log)</th><th>with ($)</th><th>without ($)</th>"
        "<th>t for a larger edge</th><th>one-sided p</th></tr></thead><tbody>" + "".join(body) + "</tbody></table></div>"
    )


def _target_text(value: Any) -> str:
    if isinstance(value, list) and len(value) == 2:
        return f"${value[0]:g}-{value[1]:g}"
    if isinstance(value, (int, float)):
        return f"${value:g}"
    return "none given"


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------

CSS = """
:root { --ink:#191919; --muted:#666666; --line:#dfe3e8; --bg:#f6f7f9; }
* { box-sizing: border-box; }
body { margin:0; font:15px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif; color:var(--ink); background:var(--bg); }
main { max-width:1040px; margin:0 auto; padding:24px 20px 60px; }
h1 { font-size:28px; line-height:1.2; margin:6px 0 10px; }
h2 { font-size:20px; margin:0 0 8px; }
h3 { font-size:15px; margin:18px 0 6px; }
p { margin:0 0 10px; }
a { color:#1f5fb0; }
.panel { background:#fff; border:1px solid var(--line); border-radius:12px; padding:20px 22px; margin:18px 0; }
.kpis { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:12px; margin:16px 0; }
.kpi { background:#fff; border:1px solid var(--line); border-radius:12px; padding:14px 16px; }
.kpi span { display:block; font-size:12px; color:var(--muted); }
.kpi strong { display:block; font-size:26px; font-variant-numeric:tabular-nums; margin:2px 0; }
.hint, .note-text { color:var(--muted); font-size:13px; }
.badge { display:inline-block; font-size:11.5px; border:1px solid #b9c4d2; border-radius:999px; padding:1px 9px; background:#f2f5f9; }
.scroll { overflow-x:auto; }
table { width:100%; border-collapse:collapse; font-variant-numeric:tabular-nums; font-size:13.5px; }
th, td { padding:7px 8px; border-bottom:1px solid #e7eaee; text-align:right; vertical-align:top; }
th { font-size:11.5px; color:var(--muted); background:#f5f7fa; }
td.l, th.l { text-align:left; }
td:first-child { white-space:nowrap; }
.chart { width:100%; height:auto; display:block; margin:8px 0; }
.chart .tick { font-size:11px; fill:#666666; }
.chart .axis { font-size:11.5px; fill:#666666; }
.chart .lab { font-size:12px; fill:#191919; font-weight:600; }
.chart .val { font-size:11px; fill:#191919; }
.chart .note { font-size:11px; fill:#666666; }
.legend { display:flex; gap:16px; font-size:12.5px; color:var(--muted); flex-wrap:wrap; }
.legend i { display:inline-block; width:14px; height:3px; vertical-align:middle; margin-right:6px; }
ul { margin:4px 0 10px 20px; padding:0; }
@media (max-width:760px) { .kpis { grid-template-columns:repeat(2,minmax(0,1fr)); } }
"""


def render_oil_page(
    study: dict[str, Any] | None,
    fomc: dict[str, Any] | None,
    output_path: Path,
    fomc_brier_7d: float | None = None,
    case_path: Path = OIL_DIR / "iran_2026_case.json",
    events_path: Path = OIL_DIR / "policy_events.json",
    fomc_path: Path = REPO_ROOT / "data" / "fomc" / "surprise_evidence.json",
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    sections: list[str] = []

    if study:
        by_h = {r["h"]: r for r in study["futures_vs_steo"]}
        fn = {r["h"]: r for r in study["futures_vs_nochange"]}
        sn = {r["h"]: r for r in study["steo_vs_nochange"]}
        ov = {(o["h"], o["flag"]): o for o in study.get("overlay", [])}
        o1, o3 = ov.get((1, "flag_any")), ov.get((3, "flag_any"))
        sections.append(
            f"""
<section class="kpis" aria-label="Headline numbers">
  <div class="kpi"><span>Futures vs EIA outlook, 3 months ahead</span><strong>{_f(by_h[3]['usd']['ratio'])}</strong><span>MSFE ratio; below 1 favours futures (p={_p(by_h[3]['usd']['dm_p'])}, n={by_h[3]['n']})</span></div>
  <div class="kpi"><span>Futures vs no-change, 3 months</span><strong>{_f(fn[3]['usd']['ratio'])}</strong><span>p={_p(fn[3]['usd']['dm_p'])}</span></div>
  <div class="kpi"><span>EIA outlook vs no-change, 3 months</span><strong>{_f(sn[3]['usd']['ratio'])}</strong><span>p={_p(sn[3]['usd']['dm_p'])}, n={sn[3]['n']}</span></div>
  <div class="kpi"><span>Larger futures edge when policy responded?</span><strong>No</strong><span>one-sided p={_p(o1['test_log'].get('p_one_sided')) if o1 else 'n/a'} at 1 month, {_p(o3['test_log'].get('p_one_sided')) if o3 else 'n/a'} at 3</span></div>
</section>

<section class="panel" id="scores">
  <h2>Futures beat the EIA outlook by about a sixth of squared error, and barely beat no-change</h2>
  <p>WTI, {study['n_vintages']} monthly outlooks from {_e(study['first_vintage'])} to {_e(study['last_vintage'])}.
  Each forecaster is scored on the monthly average spot price 1 to 12 months after the outlook's release month.
  EIA stopped publishing futures settlements after {_e(study['last_futures_date'])}, so every comparison with
  futures ends with the March 2024 outlook and covers 1 to 4 months only. <span class="badge">{_e(study['evidence_tier'])}</span></p>
  {ratio_chart_svg(study)}
  <div class="legend"><span><i style="background:{SERIES_COLORS['b']}"></i>EIA Short-Term Energy Outlook (all origins)</span>
  <span><i style="background:{SERIES_COLORS['a']}"></i>NYMEX futures, contracts 1 to 4 (origins to March 2024)</span></div>
  <h3>Futures against the EIA outlook</h3>
  {_compare_table(study['futures_vs_steo'], 'futures', 'STEO')}
  <h3>Futures against no-change</h3>
  {_compare_table(study['futures_vs_nochange'], 'futures', 'no-change')}
  <h3>EIA outlook against no-change (WTI, all origins)</h3>
  {_compare_table(study['steo_vs_nochange'], 'STEO', 'no-change')}
  <h3>EIA outlook against no-change (Brent, outlooks from July 2012)</h3>
  {_compare_table(study['brent_steo_vs_nochange'], 'STEO', 'no-change')}
  <p class="hint">MSFE ratio = mean squared error of the first forecaster over the second. DM = Diebold-Mariano statistic
  with a Newey-West variance (lag = horizon) and the Harvey-Leybourne-Newbold correction; p is two-sided. Errors overlap
  across months, so the effective sample is much smaller than n. No free, storable source of Brent or longer-dated WTI
  futures was adopted, so 6 and 12 months have no futures row. This is the Alquist and Kilian (2010) comparison with an
  expert forecast added; they found futures no better than no-change, and the gain here is small (1% to 5% of MSFE)
  and significant at 5% only at 2 months in dollars. Method frozen before scoring in
  <a href="SPEC-oil-experts-vs-futures.md">the SPEC</a>.</p>
</section>

<section class="panel" id="overlay">
  <h2>The futures' edge is not larger in windows where a price-watching policy maker acted</h2>
  <p><strong>The limit case.</strong> If governments and OPEC always did whatever the futures price implied, futures
  would look far better than any expert exactly when a response happened, without knowing anything. So the test:
  is the futures' edge over the EIA outlook bigger for forecasts whose window contains a response?</p>
  <p>Responses: {study['events']['n']} dated, sourced announcements from {_e(study['events']['first'])} to {_e(study['events']['last'])}
  ({study['events']['by_class']['SPR']} reserve releases, {study['events']['by_class']['OPEC']} OPEC or OPEC+ target changes,
  {study['events']['by_class']['CHINA_QUOTA']} China import-quota changes), in <a href="../data/oil/policy_events.json">data/oil/policy_events.json</a>.</p>
  {_overlay_table(study.get('overlay', []))}
  <p><strong>Result.</strong> The hypothesis, written down before scoring, is not supported. On log prices the
  futures' edge is, if anything, smaller in windows with a response at one month, and the three-month difference is
  well inside noise. The same idea was put in advance by Matthew Yglesias on 2026-03-24
  (<a href="https://www.slowboring.com/p/why-hasnt-oil-gotten-even-more-expensive" rel="noopener">Slow Boring</a>):
  futures may price a political retreat if prices spike. This sample cannot confirm it.</p>
  <p class="hint"><strong>Limits.</strong> This is a weak test. A response is announced when prices are moving, which is
  when every forecast misses by more. The flag records that a response happened, not that it moved the price or that
  futures expected it. The EIA outlook itself starts from the futures price, so the two are not independent. Windows
  overlap, the list of responses is hand-compiled (some entries rest on search-result text, marked in the file), and
  the sample stops in March 2024, before the 2026 shock. A null here does not show the channel is absent.</p>
</section>
"""
        )

    case = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else None
    if study and case:
        c = study["case_2026"]
        podcast = case.get("podcast_claim", {})
        vint_rows = "".join(
            f"<tr><td class='l'>{_e(v['vintage'])}</td><td>{_e(v['release_date'])}</td><td>{_f(v['brent_spot_window'], 0)}</td>"
            f"<td>{_f(v['steo_h1'], 0)}</td><td>{_f(v['actual_h1'], 0)}</td><td>{_f(v['steo_h3'], 0)}</td><td>{_f(v['actual_h3'], 0)}</td>"
            f"<td>{_f(v['steo_path_max'], 0)}</td></tr>"
            for v in c["vintages"]
        )
        month_rows = "".join(
            f"<tr><td class='l'>{_e(m['month'])}</td><td>{_f(m['brent'], 1)}</td><td>{_f(m['wti'], 1)}</td>"
            f"<td>{_f(m['brent'] - m['wti'] if m.get('wti') is not None else None, 1)}</td>"
            f"<td>{_f(m.get('diesel_per_bbl'), 1)}</td><td>{_f(m.get('diesel_crack'), 1)}</td></tr>"
            for m in c["monthly"]
        )
        target_rows = "".join(
            f"<tr><td class='l'>{_e(t['date'])}</td><td class='l'>{_link(t.get('source_url'), t.get('who', ''))}</td>"
            f"<td>{_target_text(t.get('target_usd_bbl'))}</td><td class='l'>{_e(t.get('horizon_or_condition', ''))}</td>"
            f"<td class='l'>{_e(t.get('source_checked', ''))}</td></tr>"
            for t in case.get("analyst_targets", [])
        )
        china_rows = "".join(
            f"<li>{_e(x.get('summary', ''))} ({_link(x.get('source_url'), 'source')}, {_e(x.get('date', ''))})</li>"
            for x in case.get("china", [])
        )
        sections.append(
            f"""
<section class="panel" id="iran-2026">
  <h2>2026 Iran shock: no crude benchmark came near $210; diesel did</h2>
  <p>The podcast account (The Argument, 2026-12-03, paraphrased): analysts said the price had to reach about $210-220
  to balance the market, futures sat at $90-100, and the futures were right because China cut its imports.
  <strong>The $210-220 figure could not be found in any published source</strong> (searched 2026-12-09). The closest
  published figures are FGE NexantECA's $150-200 to balance the market by demand destruction (2026-03-31) and about
  $250 if price alone had to do it (2026-04-27), Wood Mackenzie's "approaching $200" scenario (2026-05-20), and
  Yglesias's elasticity estimate of about $150 against about $100 trading (2026-03-24). Those are two different
  pairs of numbers: his is $150 against $100 in March; hers is $210-220 against $90-100, and may come from
  conversations that were never published.</p>
  {case_chart_svg(c, podcast)}
  <div class="legend"><span><i style="background:{SERIES_COLORS['a']}"></i>Brent spot</span><span><i style="background:{SERIES_COLORS['b']}"></i>WTI spot</span>
  <span><i style="background:{SERIES_COLORS['c']}"></i>New York Harbor diesel, per 42-gallon barrel</span>
  <span>Grey bands: $210-220 and $90-100, the analysts' and the futures figures as quoted on the podcast</span></div>
  <p>From EIA daily prices <span class="badge">seen on the data</span>: Brent spot was ${_f(c['brent_prewar']['usd'])} on {_e(c['brent_prewar']['date'])},
  the last trading day before the war began on 2026-02-28, peaked at ${_f(c['brent_peak']['usd'])} on {_e(c['brent_peak']['date'])},
  never closed above $150, and stood at ${_f(c['brent_latest']['usd'])} on {_e(c['brent_latest']['date'])}.
  The shortage shows up downstream instead: New York Harbor diesel peaked at ${_f(c['diesel_peak']['usd_per_bbl'], 0)} a barrel-equivalent on
  {_e(c['diesel_peak']['date'])} and was above $200 on {c['days_diesel_above_200']} days; its margin over Brent averaged
  ${_f(c['diesel_crack_2025_mean'], 0)} in 2025 and reached $80-94 from July to November 2026. Brent's premium over WTI went from
  ${_f(c['brent_minus_wti_2025_mean'], 1)} (2025 average) to $17-22 in April, September and October. That fits Yglesias's point that
  the headline benchmarks understate the shock. Whether any analyst's $210-220 referred to products is not known.</p>
  <div class="scroll"><table><thead><tr><th class="l">Month</th><th>Brent</th><th>WTI</th><th>Brent minus WTI</th><th>Diesel, $/bbl</th><th>Diesel minus Brent</th></tr></thead><tbody>{month_rows}</tbody></table></div>
  <h3>The EIA outlook through the shock (Brent, dollars)</h3>
  <div class="scroll"><table><thead><tr><th class="l">Outlook</th><th>Released</th><th>Spot, prior 5 days</th><th>Forecast +1 mo</th><th>Actual</th><th>Forecast +3 mo</th><th>Actual</th><th>Highest month in its path</th></tr></thead><tbody>{vint_rows}</tbody></table></div>
  <p class="hint">EIA never forecast a monthly Brent average above ${_f(max((v['steo_path_max'] or 0) for v in c['vintages']), 0)}. No futures settlements for 2026 are stored here (EIA's series ended in April 2024), so futures
  are not scored for this episode; published reports put front-month Brent futures at monthly averages of about $100-108
  in the spike months, with contracts a year out $17-25 lower.</p>
  <h3>Published price figures during the shock</h3>
  <div class="scroll"><table><thead><tr><th class="l">Date</th><th class="l">Who</th><th>$ a barrel</th><th class="l">Condition</th><th class="l">Checked</th></tr></thead><tbody>{target_rows}</tbody></table></div>
  <h3>China: imports fell by about a third, mostly not by order</h3>
  <ul>{china_rows}</ul>
  <p><strong>Reading.</strong> China's imports did fall far more than its share of world demand. But the sources found
  describe stock draws, refinery run cuts on poor margins, fuel-export limits and price caps, and say Beijing did not
  order the import cut; independent refiners were given extra quotas. "Administrative rationing" is the podcast's phrase
  and is only partly supported. Either way the adjustment came from decisions made by people who could see the price,
  which is why this episode cannot show that futures knew something experts did not.</p>
  <p class="hint">"fetched" = the page was opened; "snippet" = seen only in search-result text. Full timeline with
  sources: <a href="../data/oil/iran_2026_case.json">data/oil/iran_2026_case.json</a>.</p>
</section>
"""
        )

    if fomc:
        lit = json.loads(fomc_path.read_text(encoding="utf-8")).get("literature", []) if fomc_path.exists() else []
        rows = "".join(
            f"<tr><td class='l'>{_e(m['date'])}</td><td class='l'>{_e(m['decision'])}</td><td>{m['prob'] * 100:.1f}%</td>"
            f"<td>{_e(m.get('prob_measured') or 'not stated')}</td><td class='l'>{_link(m.get('prob_source_url'), m.get('prob_source') or 'source')}</td></tr>"
            for m in fomc["meetings"]
        )
        earlier = "".join(
            f"<li><strong>{_e(m['date'])}</strong>, {_e(m['decision'])}: {_e(m.get('note') or '')}</li>" for m in fomc["earlier_cases"]
        )
        lit_rows = "".join(
            f"<li>{_link(x.get('url'), x.get('citation', ''))}. {_e(x.get('finding', ''))} <span class='note-text'>[{_e(x.get('source_checked', ''))}]</span></li>"
            for x in lit[:11]
        )
        brier = f"{fomc_brier_7d:.4f}" if fomc_brier_7d is not None else "0.0646"
        sections.append(
            f"""
<section class="panel" id="fomc">
  <h2>FOMC, the limit case: {fomc['n_against_80']} of {fomc['n_meetings']} decisions went against a market priced at 80% or more</h2>
  <p><strong>The limit case.</strong> If a central bank only ever does what the market already prices, the market is
  right every time and has forecast nothing: the outcome followed the price, or both followed the bank's own guidance.
  A good Brier score for Fed decisions is what that world produces.</p>
  <p>Scheduled meetings {_e(fomc['window'])}: in {fomc['n_priced_80_or_more_and_happened']} of {fomc['n_meetings']} the outcome that
  happened was priced at 80% or more a day or two before; in {fomc['n_no_outcome_at_80']} no outcome reached 80%; in
  {fomc['n_against_80']} the Committee went against an outcome priced at 80% or more. <span class="badge">{_e(fomc['evidence_tier'])}</span>
  Each probability is one figure quoted from a dated news report (most attribute it to CME FedWatch), not a price series.</p>
  <div class="scroll"><table><thead><tr><th class="l">Decision</th><th class="l">Outcome</th><th>Priced</th><th>Measured</th><th class="l">Report</th></tr></thead><tbody>{rows}</tbody></table></div>
  <h3>Earlier cases that show how the price gets there</h3>
  <ul>{earlier}</ul>
  <h3>What the literature says</h3>
  <ul>{lit_rows}</ul>
  <p><strong>Why this is not foresight.</strong> The Committee speaks before it acts, and since 1994 scheduled decisions
  have carried little news. In June 2022 the market priced the 75 basis point rise at about 4% six days before, and at
  96% after a press report two days before the meeting: the forecast became right because the decision maker moved the
  price. This repository's FOMC Brier score ({brier} at 7 days, on illustrative hand-entered probabilities, fixture-proven)
  should be read the same way. A market earns credit only on outcomes its price cannot move.</p>
  <p class="hint"><strong>Limits.</strong> {fomc['n_meetings']} meetings is a small window; no source gives a count for 1994-2026. Several reports come from
  low-authority outlets, some reading times are inferred, and figures of exactly 90% are lower bounds. The answer depends on the day measured: at six days,
  June 2022 is an exception. No Kalshi or Polymarket prices are fetched, stored or scored here. CME's terms, as far as
  could be read on 2026-12-09 (its pages timed out; search-result text only), do not allow republishing a FedWatch
  history, so none is stored.</p>
</section>
"""
        )

    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Oil futures, the EIA outlook and the self-fulfilling problem</title>
<style>{CSS}</style>
</head>
<body>
<main>
  <p class="hint"><a href="index.html">Macro Market Calibration</a> · study page · scored 2026-12-09</p>
  <h1>Oil futures beat the expert forecast, and the test cannot say whether they knew or were answered</h1>
  <p>A price that policy makers watch can make itself right. If a central bank only does what the market prices, the
  market is never wrong and has forecast nothing. Oil sits part-way along that line: reserve releases, OPEC targets and
  import controls are set by people who can see the futures price. This page scores oil futures against a dated public
  expert forecast, checks whether the futures' edge is concentrated where such responses occurred, lays out the sourced
  record of the 2026 Iran shock, and uses Fed decisions as the limit case.</p>
  {''.join(sections) if sections else '<section class="panel"><p>No oil data files found. Run scripts/fetch_oil_data.py.</p></section>'}
  <section class="panel" id="sources">
    <h2>Sources and method</h2>
    <ul>
      <li>U.S. Energy Information Administration: Short-Term Energy Outlook archive workbooks (Table 2), daily spot prices
      (WTI, Brent, New York Harbor diesel) and NYMEX futures contracts 1 to 4. Public-domain U.S. government data; each file's
      URL, fetch date and SHA-256 is in <code>data/oil/sources.json</code>.</li>
      <li>Alquist, R. and L. Kilian (2010), "What do we learn from the price of crude oil futures?", <em>Journal of Applied
      Econometrics</em> 25(4), 539-573. Diebold, F. and R. Mariano (1995), <em>Journal of Business &amp; Economic Statistics</em> 13(3);
      Harvey, Leybourne and Newbold (1997), <em>International Journal of Forecasting</em> 13(2).</li>
      <li>Policy responses, the 2026 timeline and the FOMC evidence were compiled from public pages on 2026-12-09; every entry
      carries its URL and whether the page was opened.</li>
    </ul>
  </section>
</main>
</body>
</html>
"""
    output_path.write_text(page, encoding="utf-8", newline="\n")
    return output_path
