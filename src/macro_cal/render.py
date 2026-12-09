"""Publication-grade static HTML dashboard renderer for Macro Market Calibration.

Generates a self-contained `docs/index.html` (zero external CDN requests, renders identically
from `file://` and GitHub Pages) featuring:
1. Inline SVG Reliability Diagram with 45-degree perfect-calibration diagonal, Wilson 95% CI
   error bars, and sample-size markers.
2. Inline SVG Murphy Brier Decomposition chart across FOMC, CPI, Labor, and Fed G.19 Credit.
3. Brier Score Decomposition & Catalyst Family Comparison table with provenance badges.
4. Calibration Drift by Half-Year Window & Catalyst Family table.
5. Upcoming Macro Catalyst Calendar (FOMC, CPI, Jobs, BEA PIO, Fed G.19).
6. Interactive filterable 52-event Macro Catalyst Audit Registry & explicit FRED/provenance notices.
"""

from __future__ import annotations

import html
from pathlib import Path
from typing import Sequence

from macro_cal import __version__
from macro_cal.metrics import PairedHorizonComparison, ReliabilityBin
from macro_cal.pipeline import (
    CATALYST_METADATA,
    DEFAULT_OUTPUT_HTML,
    CalibrationReport,
    CatalystScorecard,
)

HORIZON_FAMILY_STYLES: dict[str, tuple[str, str, str]] = {
    # family -> (short_label, color, stroke_dasharray)
    "FOMC": ("FOMC", "#265dba", ""),
    "CPI": ("Core CPI", "#d97706", "5,3"),
    "LABOR": ("Labor", "#9b2c2c", "2,3"),
    "CREDIT_G19": ("Fed G.19", "#076f62", "7,3"),
    "ALL": ("Portfolio (ALL)", "#162946", ""),
}


def _esc(val: object) -> str:
    return html.escape(str(val), quote=True)


def _badge_html(tier: str) -> str:
    css_map = {
        "fixture-proven": "badge-fixture",
        "seen on the data": "badge-data",
        "seen live": "badge-live",
    }
    cls = css_map.get(tier, "badge-fixture")
    return f'<span class="prov-badge {cls}">{_esc(tier)}</span>'


def render_reliability_svg(bins: Sequence[ReliabilityBin], title: str = "Reliability Diagram (10-Bin Partition)") -> str:
    """Render an inline SVG reliability diagram with 45° diagonal, Wilson 95% CIs, and sample-size markers."""
    width = 560
    height = 430
    pad_l = 64
    pad_r = 28
    pad_t = 34
    pad_b = 76
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b

    def x_px(p: float) -> float:
        return pad_l + max(0.0, min(1.0, p)) * plot_w

    def y_px(y: float) -> float:
        return pad_t + (1.0 - max(0.0, min(1.0, y))) * plot_h

    lines: list[str] = [
        f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{_esc(title)}" class="cal-svg">',
        f'  <title>{_esc(title)}</title>',
        '  <desc>Predicted probability versus realized frequency with 45-degree perfect calibration diagonal, Wilson 95% confidence interval error bars, and sample size markers.</desc>',
        f'  <rect x="{pad_l}" y="{pad_t}" width="{plot_w}" height="{plot_h}" fill="#fbfcfe" stroke="#dce3e8" stroke-width="1"/>',
    ]

    # Grid lines and axis ticks at 0.0, 0.2, 0.4, 0.6, 0.8, 1.0
    for step in range(0, 11, 2):
        val = step / 10.0
        xp = x_px(val)
        yp = y_px(val)
        pct_label = f"{int(round(val * 100))}%"
        lines.append(
            f'  <line x1="{xp:.1f}" y1="{pad_t}" x2="{xp:.1f}" y2="{pad_t + plot_h}" stroke="#e9eef3" stroke-width="1"/>'
        )
        lines.append(
            f'  <line x1="{pad_l}" y1="{yp:.1f}" x2="{pad_l + plot_w}" y2="{yp:.1f}" stroke="#e9eef3" stroke-width="1"/>'
        )
        lines.append(
            f'  <text x="{xp:.1f}" y="{pad_t + plot_h + 18}" text-anchor="middle" class="svg-tick">{pct_label}</text>'
        )
        lines.append(
            f'  <text x="{pad_l - 10}" y="{yp + 4:.1f}" text-anchor="end" class="svg-tick">{pct_label}</text>'
        )

    # 45-degree perfect calibration diagonal
    x0, y0 = x_px(0.0), y_px(0.0)
    x1, y1 = x_px(1.0), y_px(1.0)
    lines.append(
        f'  <line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" '
        'stroke="#6b7d93" stroke-width="1.75" stroke-dasharray="6,5" class="perfect-diagonal"/>'
    )
    lines.append(
        f'  <text x="{x_px(0.74):.1f}" y="{y_px(0.81):.1f}" class="svg-annot">45° Perfect calibration (y = x)</text>'
    )

    populated = [b for b in bins if b.count > 0]

    # Connect populated bin centers with a subtle polyline
    if len(populated) >= 2:
        pts = " ".join(f"{x_px(b.mean_predicted):.1f},{y_px(b.realized_frequency):.1f}" for b in populated)
        lines.append(
            f'  <polyline points="{pts}" fill="none" stroke="#265dba" stroke-width="2" stroke-opacity="0.55"/>'
        )

    # Wilson 95% CI error bars and sample-size scaled markers
    for b in populated:
        cx = x_px(b.mean_predicted)
        cy = y_px(b.realized_frequency)
        y_low = y_px(b.wilson_lower)
        y_high = y_px(b.wilson_upper)
        radius = min(11.0, max(4.5, 3.0 + 1.35 * (b.count ** 0.5)))

        # Residual vertical connector to diagonal
        y_diag = y_px(b.mean_predicted)
        lines.append(
            f'  <line x1="{cx:.1f}" y1="{cy:.1f}" x2="{cx:.1f}" y2="{y_diag:.1f}" '
            'stroke="#d97706" stroke-width="1.2" stroke-dasharray="2,2" stroke-opacity="0.7"/>'
        )

        # Wilson CI bar + caps
        lines.append(
            f'  <g class="wilson-ci-bar" data-bin="{b.bin_index}" data-count="{b.count}">'
            f'<line x1="{cx:.1f}" y1="{y_high:.1f}" x2="{cx:.1f}" y2="{y_low:.1f}" stroke="#162946" stroke-width="1.75" stroke-opacity="0.78"/>'
            f'<line x1="{cx - 4.5:.1f}" y1="{y_high:.1f}" x2="{cx + 4.5:.1f}" y2="{y_high:.1f}" stroke="#162946" stroke-width="1.75"/>'
            f'<line x1="{cx - 4.5:.1f}" y1="{y_low:.1f}" x2="{cx + 4.5:.1f}" y2="{y_low:.1f}" stroke="#162946" stroke-width="1.75"/>'
            f'</g>'
        )

        # Sample-size marker + count callout
        label_y = cy - radius - 6.0 if cy > pad_t + 22 else cy + radius + 13.0
        lines.append(
            f'  <circle cx="{cx:.1f}" cy="{cy:.1f}" r="{radius:.1f}" fill="#265dba" stroke="#ffffff" stroke-width="1.75" '
            f'class="sample-marker" data-predicted="{b.mean_predicted:.3f}" data-realized="{b.realized_frequency:.3f}" '
            f'data-wilson="[{b.wilson_lower:.3f}, {b.wilson_upper:.3f}]" data-n="{b.count}">'
            f'<title>Bin [{b.lower_bound:.1f}, {b.upper_bound:.1f}]: n={b.count}, pred={b.mean_predicted:.1%}, '
            f'realized={b.realized_frequency:.1%}, Wilson 95% CI=[{b.wilson_lower:.1%}, {b.wilson_upper:.1%}]</title>'
            f'</circle>'
        )
        lines.append(
            f'  <text x="{cx:.1f}" y="{label_y:.1f}" text-anchor="middle" class="svg-sample-tag">n={b.count}</text>'
        )

    # Axis titles & legend
    lines.append(
        f'  <text x="{pad_l + plot_w / 2:.1f}" y="{height - 34}" text-anchor="middle" class="svg-axis-title">'
        'Predicted Probability (7-Day Pre-Release Consensus / Market Midpoint)</text>'
    )
    lines.append(
        f'  <text x="18" y="{pad_t + plot_h / 2:.1f}" text-anchor="middle" transform="rotate(-90 18 {pad_t + plot_h / 2:.1f})" '
        'class="svg-axis-title">Realized Outcome Frequency (Official Release)</text>'
    )
    lines.append(
        f'  <text x="{pad_l}" y="{height - 12}" class="svg-legend-note">'
        '● Circle area scaled by sample size (n)   |   Vertical bars: Wilson 95% confidence interval   |   Amber dotted: calibration gap |p̄ − ȳ|'
        '</text>'
    )
    lines.append("</svg>")
    return "\n".join(lines)


def render_decomposition_svg(scorecards: Sequence[CatalystScorecard]) -> str:
    """Render an inline SVG horizontal comparison of Murphy Brier components by catalyst family."""
    width = 560
    height = 430
    pad_l = 148
    pad_r = 34
    pad_t = 38
    pad_b = 68
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b

    max_val = 0.30

    def x_px(v: float) -> float:
        return pad_l + min(1.0, max(0.0, v / max_val)) * plot_w

    lines: list[str] = [
        f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="Murphy Brier Score Decomposition by Catalyst Family" class="cal-svg">',
        "  <title>Murphy Brier Score Decomposition by Catalyst Family</title>",
        "  <desc>Grouped horizontal bars comparing Brier Score, Reliability penalty, Resolution reward, and Uncertainty across FOMC, CPI, Labor, and Fed G.19 Consumer Credit.</desc>",
        f'  <rect x="{pad_l}" y="{pad_t}" width="{plot_w}" height="{plot_h}" fill="#fbfcfe" stroke="#dce3e8" stroke-width="1"/>',
    ]

    for step in range(0, 7):
        val = step * 0.05
        xp = x_px(val)
        lines.append(
            f'  <line x1="{xp:.1f}" y1="{pad_t}" x2="{xp:.1f}" y2="{pad_t + plot_h}" stroke="#e9eef3" stroke-width="1"/>'
        )
        lines.append(
            f'  <text x="{xp:.1f}" y="{pad_t + plot_h + 18}" text-anchor="middle" class="svg-tick">{val:.2f}</text>'
        )

    n_fams = max(1, len(scorecards))
    band_h = plot_h / n_fams
    bar_h = 13.0

    series_meta = [
        ("brier", "Net Brier (BS)", "#265dba"),
        ("reliability", "Reliability (REL ↓)", "#d97706"),
        ("resolution", "Resolution (RES ↑)", "#076f62"),
        ("uncertainty", "Uncertainty (UNC)", "#7c8ea6"),
    ]

    for idx, sc in enumerate(scorecards):
        top_y = pad_t + idx * band_h
        center_y = top_y + band_h / 2.0
        lines.append(
            f'  <text x="{pad_l - 12}" y="{center_y - 4:.1f}" text-anchor="end" class="svg-cat-label">{_esc(sc.catalyst_family)}</text>'
        )
        lines.append(
            f'  <text x="{pad_l - 12}" y="{center_y + 11:.1f}" text-anchor="end" class="svg-tick">n={sc.n_events} · BSS={sc.brier_skill_score:+.1%}</text>'
        )
        if idx > 0:
            lines.append(
                f'  <line x1="{pad_l}" y1="{top_y:.1f}" x2="{pad_l + plot_w}" y2="{top_y:.1f}" stroke="#e4e9ef" stroke-width="1"/>'
            )

        start_y = top_y + (band_h - 4 * bar_h - 9.0) / 2.0
        for s_idx, (field, label, color) in enumerate(series_meta):
            val = float(getattr(sc, field))
            y_bar = start_y + s_idx * (bar_h + 3.0)
            w_bar = max(2.0, x_px(val) - pad_l)
            lines.append(
                f'  <rect x="{pad_l}" y="{y_bar:.1f}" width="{w_bar:.1f}" height="{bar_h:.1f}" fill="{color}" rx="2">'
                f"<title>{_esc(sc.display_name)} — {label}: {val:.4f}</title></rect>"
            )
            lines.append(
                f'  <text x="{pad_l + w_bar + 5:.1f}" y="{y_bar + 10:.1f}" class="svg-sample-tag">{val:.3f}</text>'
            )

    # Legend at foot
    leg_x = pad_l
    for _, label, color in series_meta:
        lines.append(
            f'  <rect x="{leg_x}" y="{height - 24}" width="10" height="10" fill="{color}" rx="2"/>'
        )
        lines.append(
            f'  <text x="{leg_x + 14}" y="{height - 15}" class="svg-legend-note">{_esc(label)}</text>'
        )
        leg_x += 98

    lines.append(
        f'  <text x="{pad_l + plot_w / 2:.1f}" y="{height - 36}" text-anchor="middle" class="svg-axis-title">'
        "Murphy (1973) Identity: Brier (BS) = Reliability (REL) − Resolution (RES) + Uncertainty (UNC)</text>"
    )
    lines.append("</svg>")
    return "\n".join(lines)


def render_horizon_decay_svg(comparisons: Sequence[PairedHorizonComparison]) -> str:
    """Render an inline SVG horizon-decay curve comparing 30d -> 7d -> 1d Brier Scores."""
    width = 580
    height = 390
    pad_l = 58
    pad_r = 148
    pad_t = 34
    pad_b = 70
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b

    all_briers = [
        h.brier for comp in comparisons for h in comp.horizons
    ]
    raw_max = max(all_briers) if all_briers else 0.25
    max_y = max(0.25, ((int(raw_max * 100) // 5) + 1) * 0.05)

    xs = [pad_l + plot_w * 0.08, pad_l + plot_w * 0.50, pad_l + plot_w * 0.92]
    horizon_labels = [("30d", "T−30d (1 Month)"), ("7d", "T−7d (1 Week)"), ("1d", "T−1d (Pre-Release)")]

    def y_px(val: float) -> float:
        return pad_t + (1.0 - max(0.0, min(1.0, val / max_y))) * plot_h

    lines: list[str] = [
        f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="Multi-Horizon Brier Score Decay Curve (30d vs 7d vs 1d)" class="cal-svg horizon-decay-svg">',
        "  <title>Multi-Horizon Brier Score Decay Curve (30d vs 7d vs 1d)</title>",
        "  <desc>Paired Brier score decay from 30 days to 7 days to 1 day before release across FOMC, Core CPI, Labor, Fed G.19 Consumer Credit, and the Portfolio Rollup.</desc>",
        f'  <rect x="{pad_l}" y="{pad_t}" width="{plot_w}" height="{plot_h}" fill="#fbfcfe" stroke="#dce3e8" stroke-width="1"/>',
    ]

    # Horizontal gridlines
    n_steps = int(round(max_y / 0.05))
    for i in range(n_steps + 1):
        val = i * 0.05
        yp = y_px(val)
        lines.append(
            f'  <line x1="{pad_l}" y1="{yp:.1f}" x2="{pad_l + plot_w}" y2="{yp:.1f}" stroke="#e9eef3" stroke-width="1"/>'
        )
        lines.append(
            f'  <text x="{pad_l - 8}" y="{yp + 4:.1f}" text-anchor="end" class="svg-tick">{val:.2f}</text>'
        )

    # Vertical horizon guides
    for x_pos, (_, h_lbl) in zip(xs, horizon_labels):
        lines.append(
            f'  <line x1="{x_pos:.1f}" y1="{pad_t}" x2="{x_pos:.1f}" y2="{pad_t + plot_h}" stroke="#e4e9ef" stroke-width="1" stroke-dasharray="3,3"/>'
        )
        lines.append(
            f'  <text x="{x_pos:.1f}" y="{pad_t + plot_h + 18}" text-anchor="middle" class="svg-tick">{_esc(h_lbl)}</text>'
        )

    # Draw family curves and collect right-edge labels for collision-free placement
    right_labels: list[tuple[float, str, str, bool]] = []
    for comp in comparisons:
        short_lbl, color, dash = HORIZON_FAMILY_STYLES.get(
            comp.catalyst_family, (comp.catalyst_family, "#265dba", "")
        )
        is_all = comp.catalyst_family == "ALL"
        stroke_w = "3.2" if is_all else "2.2"
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
        pts = [
            (xs[0], y_px(comp.brier_30d), "30d", comp.brier_30d, comp.bss_30d),
            (xs[1], y_px(comp.brier_7d), "7d", comp.brier_7d, comp.bss_7d),
            (xs[2], y_px(comp.brier_1d), "1d", comp.brier_1d, comp.bss_1d),
        ]
        pt_str = " ".join(f"{px:.1f},{py:.1f}" for px, py, _, _, _ in pts)
        lines.append(
            f'  <polyline points="{pt_str}" fill="none" stroke="{color}" stroke-width="{stroke_w}"{dash_attr} class="horizon-line" data-family="{_esc(comp.catalyst_family)}"/>'
        )
        for px, py, h_tag, bs_val, bss_val in pts:
            r = 5.0 if is_all else 4.0
            lines.append(
                f'  <circle cx="{px:.1f}" cy="{py:.1f}" r="{r:.1f}" fill="{color}" stroke="#ffffff" stroke-width="1.5" '
                f'class="horizon-point" data-family="{_esc(comp.catalyst_family)}" data-horizon="{h_tag}">'
                f'<title>{_esc(short_lbl)} ({h_tag}): BS={bs_val:.4f}, BSS={bss_val:+.1%}, n={comp.n_events}</title></circle>'
            )
        right_labels.append(
            (pts[-1][1], f"{short_lbl} {comp.brier_1d:.3f} ({comp.bss_gain_30d_to_1d:+.0%})", color, is_all)
        )

    # Spread right-hand labels to prevent vertical overlap
    right_labels.sort(key=lambda item: item[0])
    placed: list[tuple[float, str, str, bool]] = []
    min_gap = 15.0
    for y_val, txt, color, is_all in right_labels:
        if placed and y_val - placed[-1][0] < min_gap:
            y_val = placed[-1][0] + min_gap
        y_val = min(y_val, pad_t + plot_h + 2.0)
        placed.append((y_val, txt, color, is_all))

    for y_val, txt, color, is_all in placed:
        weight = "700" if is_all else "600"
        lines.append(
            f'  <text x="{xs[-1] + 10:.1f}" y="{y_val + 4:.1f}" class="svg-sample-tag" '
            f'style="fill:{color};font-weight:{weight}">{_esc(txt)}</text>'
        )

    lines.append(
        f'  <text x="{pad_l + plot_w / 2:.1f}" y="{height - 32}" text-anchor="middle" class="svg-axis-title">'
        "Pre-Release Forecast Horizon (Lower Brier Score ↓ = More Accurate Probability)</text>"
    )
    lines.append(
        f'  <text x="16" y="{pad_t + plot_h / 2:.1f}" text-anchor="middle" '
        f'transform="rotate(-90 16 {pad_t + plot_h / 2:.1f})" class="svg-axis-title">Brier Score (BS ↓)</text>'
    )
    lines.append(
        f'  <text x="{pad_l}" y="{height - 10}" class="svg-legend-note">'
        "Right labels show T−1d Brier Score and paired skill gain (BSS_1d − BSS_30d) on identical release outcomes."
        "</text>"
    )
    lines.append("</svg>")
    return "\n".join(lines)


def render_horizon_skill_svg(comparisons: Sequence[PairedHorizonComparison]) -> str:
    """Render an inline SVG comparing 30d, 7d, and 1d Brier Skill Score (BSS) & paired skill gain."""
    width = 560
    height = 390
    pad_l = 128
    pad_r = 78
    pad_t = 34
    pad_b = 70
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b

    all_bss = [h.brier_skill_score for c in comparisons for h in c.horizons]
    min_x = min(-0.10, min(all_bss) - 0.05) if all_bss else -0.10
    max_x = max(0.95, max(all_bss) + 0.08) if all_bss else 1.0
    span_x = (max_x - min_x) or 1.0

    def x_px(val: float) -> float:
        return pad_l + ((val - min_x) / span_x) * plot_w

    zero_x = x_px(0.0)
    lines: list[str] = [
        f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="Paired Brier Skill Score Improvement across 30d, 7d, and 1d Horizons" class="cal-svg horizon-skill-svg">',
        "  <title>Paired Brier Skill Score (BSS) across 30d, 7d, and 1d Horizons</title>",
        "  <desc>Horizontal grouped bars comparing Brier Skill Score at 30 days, 7 days, and 1 day pre-release, with paired skill improvement BSS_1d minus BSS_30d.</desc>",
        f'  <rect x="{pad_l}" y="{pad_t}" width="{plot_w}" height="{plot_h}" fill="#fbfcfe" stroke="#dce3e8" stroke-width="1"/>',
    ]

    for pct_tick in (-10, 0, 20, 40, 60, 80, 100):
        v = pct_tick / 100.0
        if v < min_x - 1e-6 or v > max_x + 1e-6:
            continue
        xp = x_px(v)
        stroke = "#6b7d93" if pct_tick == 0 else "#e9eef3"
        sw = "1.4" if pct_tick == 0 else "1"
        lines.append(f'  <line x1="{xp:.1f}" y1="{pad_t}" x2="{xp:.1f}" y2="{pad_t + plot_h}" stroke="{stroke}" stroke-width="{sw}"/>')
        tick_lbl = "0%" if pct_tick == 0 else f"{pct_tick:+d}%"
        lines.append(f'  <text x="{xp:.1f}" y="{pad_t + plot_h + 18}" text-anchor="middle" class="svg-tick">{tick_lbl}</text>')

    n_rows = max(1, len(comparisons))
    band_h = plot_h / n_rows
    bar_h = 11.5
    h_series = [
        ("bss_30d", "30d BSS", "#9fb3c8"),
        ("bss_7d", "7d BSS", "#265dba"),
        ("bss_1d", "1d BSS", "#076f62"),
    ]

    for idx, comp in enumerate(comparisons):
        top_y = pad_t + idx * band_h
        center_y = top_y + band_h / 2.0
        short_lbl = HORIZON_FAMILY_STYLES.get(comp.catalyst_family, (comp.catalyst_family, "", ""))[0]
        lines.append(
            f'  <text x="{pad_l - 10}" y="{center_y - 3:.1f}" text-anchor="end" class="svg-cat-label">{_esc(short_lbl)}</text>'
        )
        lines.append(
            f'  <text x="{pad_l - 10}" y="{center_y + 11:.1f}" text-anchor="end" class="svg-tick">ΔBSS {comp.bss_gain_30d_to_1d:+.1%}</text>'
        )
        if idx > 0:
            lines.append(
                f'  <line x1="{pad_l}" y1="{top_y:.1f}" x2="{pad_l + plot_w}" y2="{top_y:.1f}" stroke="#e4e9ef" stroke-width="1"/>'
            )

        start_y = top_y + (band_h - 3 * bar_h - 6.0) / 2.0
        for s_idx, (field_name, h_lbl, color) in enumerate(h_series):
            val = float(getattr(comp, field_name))
            y_bar = start_y + s_idx * (bar_h + 3.0)
            x_val = x_px(val)
            bx = min(zero_x, x_val)
            bw = max(2.0, abs(x_val - zero_x))
            lines.append(
                f'  <rect x="{bx:.1f}" y="{y_bar:.1f}" width="{bw:.1f}" height="{bar_h:.1f}" fill="{color}" rx="2">'
                f'<title>{_esc(short_lbl)} — {h_lbl}: {val:+.1%}</title></rect>'
            )
            if s_idx == 2:
                lines.append(
                    f'  <text x="{max(zero_x, x_val) + 6:.1f}" y="{y_bar + 9.5:.1f}" class="svg-sample-tag">{val:+.1%}</text>'
                )

    leg_x = pad_l
    for _, h_lbl, color in h_series:
        lines.append(f'  <rect x="{leg_x}" y="{height - 22}" width="10" height="10" fill="{color}" rx="2"/>')
        lines.append(f'  <text x="{leg_x + 14}" y="{height - 13}" class="svg-legend-note">{_esc(h_lbl)}</text>')
        leg_x += 92

    lines.append(
        f'  <text x="{pad_l + plot_w / 2:.1f}" y="{height - 34}" text-anchor="middle" class="svg-axis-title">'
        "Brier Skill Score BSS = (RES − REL) / UNC (Higher ↑ = Greater Skill Over Base Rate)</text>"
    )
    lines.append("</svg>")
    return "\n".join(lines)


def _render_horizon_section(report: CalibrationReport) -> str:
    """Render the dedicated Multi-Horizon Paired Brier & Murphy Comparison section."""
    if not report.horizon_comparisons:
        return ""

    decay_svg = render_horizon_decay_svg(report.horizon_comparisons)
    skill_svg = render_horizon_skill_svg(report.horizon_comparisons)

    rows_html: list[str] = []
    for comp in report.horizon_comparisons:
        is_all = comp.catalyst_family == "ALL"
        meta = CATALYST_METADATA.get(comp.catalyst_family)
        label = "All Macro Catalysts (Portfolio Rollup)" if is_all else (meta["display_name"] if meta else comp.catalyst_family)
        row_cls = ' class="total-row"' if is_all else ""
        t_txt = f"t={comp.paired_t_stat_1d_vs_30d:+.2f}" if comp.paired_t_stat_1d_vs_30d is not None else "n/a"
        rows_html.append(
            f'<tr{row_cls} data-horizon-family="{_esc(comp.catalyst_family)}">'
            f"<td><strong>{_esc(label)}</strong><br><small class=\"dim\">{_esc(comp.catalyst_family)}</small></td>"
            f"<td>{comp.n_events}</td>"
            f"<td>{comp.brier_30d:.4f}<br><small class=\"dim\">BSS {comp.bss_30d:+.1%}</small></td>"
            f"<td>{comp.brier_7d:.4f}<br><small class=\"dim\">BSS {comp.bss_7d:+.1%}</small></td>"
            f"<td class=\"rates\">{comp.brier_1d:.4f}<br><small class=\"dim\">BSS {comp.bss_1d:+.1%}</small></td>"
            f"<td class=\"diff\">{-comp.brier_reduction_30d_to_1d:+.4f}</td>"
            f"<td class=\"rates\" style=\"color:#076f62\">{comp.bss_gain_30d_to_1d:+.1%}</td>"
            f"<td>{comp.rel_change_30d_to_1d:+.4f} / {comp.res_change_30d_to_1d:+.4f}</td>"
            f"<td>{comp.paired_win_rate_1d_vs_30d:.0%} ({comp.paired_improved_count}/{comp.n_events})<br><small class=\"dim\">{t_txt}</small></td>"
            f"<td>{_badge_html(report.default_evidence_tier)}</td>"
            f"</tr>"
        )

    # Portfolio Murphy decomposition by horizon (proves constant UNC across paired events)
    all_comp = next((c for c in report.horizon_comparisons if c.catalyst_family == "ALL"), None)
    murphy_h_rows: list[str] = []
    if all_comp is not None:
        for hc in all_comp.horizons:
            murphy_h_rows.append(
                f"<tr>"
                f"<td><strong>T−{hc.horizon_days}d ({_esc(hc.horizon_label)})</strong></td>"
                f"<td>{hc.n_events}</td>"
                f"<td class=\"rates\">{hc.brier:.4f}</td>"
                f"<td>{hc.reliability:.4f}</td>"
                f"<td>{hc.resolution:.4f}</td>"
                f"<td>{hc.uncertainty:.4f}</td>"
                f"<td><strong>{hc.brier_skill_score:+.1%}</strong></td>"
                f"<td>{hc.log_loss:.4f}</td>"
                f"<td>{hc.ece:.4f}</td>"
                f"</tr>"
            )

    unc_heading = (
        f" (Constant UNC = {all_comp.horizons[0].uncertainty:.4f})"
        if (all_comp is not None and all_comp.horizons)
        else ""
    )

    return f"""
    <section id="horizon-section" aria-labelledby="horizon-heading">
      <div class="charts">
        <div class="panel">
          <div class="sectionhead">
            <h2 id="horizon-heading">Multi-Horizon Brier Decay (30d → 7d → 1d)</h2>
            {_badge_html(report.default_evidence_tier)}
          </div>
          <p class="hint">
            Paired pre-release Brier score decay across identical official release outcomes as macro information arrives from T−30d to T−1d.
          </p>
          {decay_svg}
        </div>
        <div class="panel">
          <div class="sectionhead">
            <h2>Paired Skill Improvement (BSS_1d − BSS_30d)</h2>
            {_badge_html(report.default_evidence_tier)}
          </div>
          <p class="hint">
            Because paired horizons share identical climatological uncertainty (UNC), skill gain equals <code>(BS_30d − BS_1d) / UNC</code>.
          </p>
          {skill_svg}
        </div>
      </div>

      <div class="panel">
        <div class="sectionhead">
          <div>
            <h2>Paired Multi-Horizon Brier &amp; Murphy Decomposition Comparison</h2>
            <p class="hint">
              Exact paired 30d vs. 7d vs. 1d forecasts across all {report.n_events} benchmark events: Brier reduction, paired skill gain (<code>BSS_1d − BSS_30d</code>), Murphy <code>ΔREL / ΔRES</code>, and event-level 1d win rate with paired Student-t statistic.
            </p>
          </div>
          {_badge_html(report.default_evidence_tier)}
        </div>
        <div class="scroll">
          <table id="horizon-comparison-table">
            <thead>
              <tr>
                <th>Catalyst Family</th>
                <th>Events (N)</th>
                <th>30d BS / BSS</th>
                <th>7d BS / BSS</th>
                <th>1d BS / BSS</th>
                <th>Δ Brier (1d − 30d)</th>
                <th>Skill Gain (BSS_1d − BSS_30d)</th>
                <th>ΔREL / ΔRES (30d→1d)</th>
                <th>1d Win Rate (Paired t)</th>
                <th>Provenance</th>
              </tr>
            </thead>
            <tbody>
              {"".join(rows_html)}
            </tbody>
          </table>
        </div>
        <h3 style="margin-top:16px">Portfolio Murphy Decomposition by Pre-Release Horizon{unc_heading}</h3>
        <div class="scroll">
          <table id="horizon-murphy-table">
            <thead>
              <tr>
                <th>Horizon</th>
                <th>Events (N)</th>
                <th>Brier (BS ↓)</th>
                <th>Reliability (REL ↓)</th>
                <th>Resolution (RES ↑)</th>
                <th>Uncertainty (UNC)</th>
                <th>Skill (BSS ↑)</th>
                <th>Log-Loss ↓</th>
                <th>10-Bin ECE ↓</th>
              </tr>
            </thead>
            <tbody>
              {"".join(murphy_h_rows)}
            </tbody>
          </table>
        </div>
      </div>
    </section>
"""


def render_dashboard(report: CalibrationReport, output_path: Path = DEFAULT_OUTPUT_HTML) -> Path:
    """Render the complete self-contained HTML dashboard to `docs/index.html`."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    od = report.overall_decomposition
    identity_residual = abs((od.reliability - od.resolution + od.uncertainty) - od.brier)

    rel_svg = render_reliability_svg(report.reliability_bins)
    decomp_svg = render_decomposition_svg(report.catalyst_scorecards)
    horizon_section_html = _render_horizon_section(report)

    # Catalyst scorecard rows
    scorecard_rows_html: list[str] = []
    for sc in report.catalyst_scorecards:
        tier_badges = " ".join(
            f"{_badge_html(t)} <small>({cnt})</small>" for t, cnt in sorted(sc.evidence_tier_counts.items())
        )
        scorecard_rows_html.append(
            f"<tr data-family=\"{_esc(sc.catalyst_family)}\">"
            f"<td><strong>{_esc(sc.display_name)}</strong><br><small class=\"dim\">{_esc(sc.catalyst_family)}</small></td>"
            f"<td>{_esc(sc.publisher)}<br><code class=\"series-code\">{_esc(sc.fred_series)}</code></td>"
            f"<td>{sc.n_events}</td>"
            f"<td>{sc.mean_predicted:.1%}</td>"
            f"<td>{sc.realized_frequency:.1%}</td>"
            f"<td class=\"diff\">{sc.signed_bias:+.1%}</td>"
            f"<td class=\"rates\">{sc.brier:.4f}</td>"
            f"<td>{sc.reliability:.4f}</td>"
            f"<td>{sc.resolution:.4f}</td>"
            f"<td>{sc.uncertainty:.4f}</td>"
            f"<td>{sc.brier_skill_score:+.1%}</td>"
            f"<td>{sc.log_loss:.4f}</td>"
            f"<td>{sc.ece:.4f}</td>"
            f"<td>{tier_badges}</td>"
            f"</tr>"
        )

    # Overall summary row in scorecard table
    scorecard_rows_html.append(
        f"<tr class=\"total-row\" data-family=\"ALL\">"
        f"<td><strong>All Macro Catalysts (Portfolio Rollup)</strong><br><small class=\"dim\">ALL (4 families)</small></td>"
        f"<td>Federal Reserve Board &amp; U.S. Bureau of Labor Statistics<br><code class=\"series-code\">DFEDTARU, CPILFESL, UNRATE, REVOLSL</code></td>"
        f"<td><strong>{report.n_events}</strong></td>"
        f"<td><strong>{report.overall_mean_predicted:.1%}</strong></td>"
        f"<td><strong>{report.overall_realized_frequency:.1%}</strong></td>"
        f"<td class=\"diff\"><strong>{report.overall_mean_predicted - report.overall_realized_frequency:+.1%}</strong></td>"
        f"<td class=\"rates\"><strong>{od.brier:.4f}</strong></td>"
        f"<td><strong>{od.reliability:.4f}</strong></td>"
        f"<td><strong>{od.resolution:.4f}</strong></td>"
        f"<td><strong>{od.uncertainty:.4f}</strong></td>"
        f"<td><strong>{od.brier_skill_score:+.1%}</strong></td>"
        f"<td><strong>{report.overall_log_loss:.4f}</strong></td>"
        f"<td><strong>{report.overall_ece:.4f}</strong></td>"
        f"<td>{_badge_html(report.default_evidence_tier)} <small>({report.n_events})</small></td>"
        f"</tr>"
    )

    # Reliability bins table rows
    bin_rows_html: list[str] = []
    for b in report.reliability_bins:
        if b.count == 0:
            continue
        bin_rows_html.append(
            f"<tr>"
            f"<td><code>[{b.lower_bound:.1f}, {b.upper_bound:.1f}]</code></td>"
            f"<td>{b.count}</td>"
            f"<td>{b.positives}</td>"
            f"<td>{b.mean_predicted:.1%}</td>"
            f"<td>{b.realized_frequency:.1%}</td>"
            f"<td>[{b.wilson_lower:.1%}, {b.wilson_upper:.1%}]</td>"
            f"<td>{b.abs_calibration_gap:.1%}</td>"
            f"</tr>"
        )

    # Calibration drift rows (show ALL rollup + per-family rows)
    drift_rows_html: list[str] = []
    for dr in report.drift_rows:
        delta_str = f"{dr.brier_delta_vs_prior:+.4f}" if dr.brier_delta_vs_prior is not None else "—"
        row_cls = ' class="rollup-drift-row"' if dr.catalyst_family == "ALL" else ""
        drift_rows_html.append(
            f"<tr{row_cls} data-drift-family=\"{_esc(dr.catalyst_family)}\">"
            f"<td><strong>{_esc(dr.window_label)}</strong></td>"
            f"<td><code>{_esc(dr.catalyst_family)}</code></td>"
            f"<td>{dr.n_events}</td>"
            f"<td>{dr.mean_predicted:.1%}</td>"
            f"<td>{dr.realized_frequency:.1%}</td>"
            f"<td>{dr.signed_bias:+.1%}</td>"
            f"<td class=\"rates\">{dr.brier:.4f}</td>"
            f"<td>{dr.reliability:.4f}</td>"
            f"<td>{dr.resolution:.4f}</td>"
            f"<td>{dr.ece:.4f}</td>"
            f"<td>{delta_str}</td>"
            f"</tr>"
        )

    # Upcoming macro catalyst calendar rows
    calendar_rows_html: list[str] = []
    for cal in report.upcoming_calendar:
        countdown = f"T−{cal.days_until_release}d" if cal.days_until_release >= 0 else f"T+{abs(cal.days_until_release)}d"
        calendar_rows_html.append(
            f"<tr>"
            f"<td><strong>{_esc(cal.scheduled_date)}</strong><br><small class=\"dim\">{_esc(cal.scheduled_time_et)} ({countdown})</small></td>"
            f"<td><span class=\"cat-pill\">{_esc(cal.catalyst_type)}</span></td>"
            f"<td><strong>{_esc(cal.release_name)}</strong><br><small class=\"dim\">Ref period: {_esc(cal.reference_period)}</small></td>"
            f"<td>{_esc(cal.publisher)}<br><code class=\"series-code\">{_esc(cal.fred_series)}</code></td>"
            f"<td>{_esc(cal.consensus_focus)}</td>"
            f"<td>{_badge_html(cal.evidence_tier)}</td>"
            f"</tr>"
        )

    # Event registry rows
    event_rows_html: list[str] = []
    for ev in sorted(report.events, key=lambda x: x.release_date, reverse=True):
        outcome_badge = (
            '<span class="outcome-yes">YES (1)</span>'
            if ev.realized_outcome == 1
            else '<span class="outcome-no">NO (0)</span>'
        )
        horizon_sub = ""
        if ev.horizon_forecasts is not None:
            horizon_sub = (
                f'<br><small class="dim">30d {ev.horizon_forecasts["30d"]:.0%} → '
                f'7d {ev.horizon_forecasts["7d"]:.0%} → 1d {ev.horizon_forecasts["1d"]:.0%}</small>'
            )
        event_rows_html.append(
            f"<tr class=\"event-row\" data-family=\"{_esc(ev.catalyst_family)}\" data-window=\"{_esc(ev.window_label)}\">"
            f"<td><code>{_esc(ev.event_id)}</code></td>"
            f"<td><span class=\"cat-pill\">{_esc(ev.catalyst_family)}</span></td>"
            f"<td><strong>{_esc(ev.title)}</strong><br><small class=\"dim\">Rule: <code>{_esc(ev.threshold_rule)}</code> · Horizon: {ev.horizon_days}d</small></td>"
            f"<td>{_esc(ev.release_date)}<br><small class=\"dim\">{_esc(ev.window_label)}</small></td>"
            f"<td>{ev.forecast_prob:.1%}{horizon_sub}</td>"
            f"<td>{outcome_badge}<br><small class=\"dim\">{_esc(ev.realized_value)}</small></td>"
            f"<td class=\"rates\">{ev.brier_contribution:.4f}</td>"
            f"<td>{_esc(ev.publisher)}<br><small class=\"dim\">{_esc(ev.source_release)} (<code>{_esc(ev.fred_series_id)}</code>)</small></td>"
            f"<td>{_badge_html(ev.evidence_tier)}</td>"
            f"</tr>"
        )

    # Notices section
    notices_html = "\n".join(
        f'<article class="notice-card"><h3>{_esc(n["title"])}</h3>'
        f'<p>{_esc(n["text"])}</p>'
        f'<p class="notice-link"><a href="{_esc(n["url"])}" target="_blank" rel="noopener noreferrer">{_esc(n["url"])} ↗</a></p></article>'
        for n in report.notices
    )

    page_html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="author" content="Samuel Webber">
  <meta name="description" content="Macro Market Calibration: Murphy Brier score decomposition, Wilson 95% reliability intervals, and provenance auditing across FOMC, Core CPI, Labor, and Fed G.19 consumer credit catalysts.">
  <title>Macro Market Calibration · FOMC, CPI, Labor &amp; Fed G.19 Scorecards</title>
  <style>
    :root {{
      --ink: #162946;
      --muted: #53657d;
      --line: #dce3e8;
      --blue: #265dba;
      --teal: #076f62;
      --amber: #b45309;
      --pale: #eef4fc;
      --white: #ffffff;
      --base: #f5f7fa;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      color: var(--ink);
      background: var(--base);
      font-family: ui-sans-serif, -apple-system, BlinkMacSystemFont, "Segoe UI", Arial, sans-serif;
      font-size: 14px;
      line-height: 1.5;
    }}
    header {{
      background: var(--white);
      border-bottom: 1px solid var(--line);
    }}
    .head, main {{
      max-width: 1240px;
      margin: 0 auto;
      padding: 0 32px;
    }}
    .head {{
      min-height: 68px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 12px;
    }}
    .brand {{
      display: flex;
      align-items: center;
      gap: 11px;
      color: #192e50;
      text-decoration: none;
      font-weight: 730;
      letter-spacing: -0.45px;
      font-size: 18px;
    }}
    .page-nav {{
      display: flex;
      gap: 18px;
      flex-wrap: wrap;
    }}
    .page-nav a {{
      color: var(--muted);
      text-decoration: none;
      font-weight: 600;
      font-size: 13px;
      padding: 4px 2px;
    }}
    .page-nav a:hover {{
      color: var(--blue);
      text-decoration: underline;
    }}
    .intro {{
      padding: 36px 0 20px;
    }}
    .eyebrow {{
      font-size: 11px;
      font-weight: 750;
      letter-spacing: 1.4px;
      color: var(--teal);
      text-transform: uppercase;
      display: flex;
      align-items: center;
      gap: 8px;
      margin: 0;
    }}
    .dot {{
      height: 7px;
      width: 7px;
      display: inline-block;
      background: #258574;
      border-radius: 99px;
    }}
    h1 {{
      font-family: Georgia, "Times New Roman", serif;
      font-weight: 500;
      font-size: clamp(32px, 4.2vw, 52px);
      line-height: 1.1;
      letter-spacing: -1.6px;
      margin: 10px 0 10px;
    }}
    h2 {{
      font-size: 22px;
      font-weight: 650;
      letter-spacing: -0.6px;
      margin: 0 0 6px;
    }}
    h3 {{
      font-size: 16px;
      font-weight: 650;
      margin: 0 0 6px;
    }}
    .lede {{
      color: var(--muted);
      font-size: 16px;
      max-width: 78ch;
      margin: 0 0 12px;
    }}
    .meta-strip {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px 18px;
      font-size: 12.5px;
      color: var(--muted);
      align-items: center;
    }}
    .illustrative-banner {{
      background: #fff6e0;
      border: 1px solid #e5c97a;
      border-radius: 10px;
      padding: 12px 16px;
      margin: 0 0 14px;
      font-size: 14px;
      color: #5a4308;
    }}
    .reading-note {{
      background: #eef4fc;
      border: 1px solid #c8d7e9;
      border-radius: 10px;
      padding: 13px 16px;
      margin: 12px 0 18px;
      font-size: 13.5px;
      color: #213a5c;
    }}
    .kpis {{
      display: grid;
      grid-template-columns: repeat(5, minmax(0, 1fr));
      border: 1px solid var(--line);
      background: var(--white);
      border-radius: 12px;
      margin: 18px 0;
      overflow: hidden;
    }}
    .kpi {{
      padding: 16px 20px;
      border-left: 1px solid var(--line);
    }}
    .kpi:first-child {{ border-left: 0; }}
    .kpi label {{
      font-size: 11.5px;
      font-weight: 650;
      color: var(--muted);
      display: block;
    }}
    .kpi strong {{
      display: block;
      font-variant-numeric: tabular-nums;
      font-size: 28px;
      line-height: 1.25;
      letter-spacing: -1.1px;
      font-weight: 650;
      margin: 2px 0;
    }}
    .kpi small {{
      font-size: 11.5px;
      color: var(--muted);
    }}
    .charts {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 18px;
      margin: 18px 0;
    }}
    .panel {{
      border: 1px solid var(--line);
      background: var(--white);
      border-radius: 12px;
      padding: 20px 22px;
      margin: 18px 0;
    }}
    .charts .panel {{ margin: 0; }}
    .sectionhead {{
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
      margin-bottom: 10px;
    }}
    .hint {{
      color: var(--muted);
      font-size: 13px;
      margin: 0 0 12px;
    }}
    .cal-svg {{
      width: 100%;
      height: auto;
      display: block;
    }}
    .svg-tick {{ font-size: 11px; fill: #53657d; font-variant-numeric: tabular-nums; }}
    .svg-axis-title {{ font-size: 11.5px; font-weight: 650; fill: #2c4362; }}
    .svg-annot {{ font-size: 11px; fill: #4e6680; font-style: italic; }}
    .svg-sample-tag {{ font-size: 10.5px; font-weight: 650; fill: #162946; font-variant-numeric: tabular-nums; }}
    .svg-cat-label {{ font-size: 12px; font-weight: 700; fill: #162946; }}
    .svg-legend-note {{ font-size: 10.5px; fill: #53657d; }}
    .scroll {{ overflow-x: auto; }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-variant-numeric: tabular-nums;
    }}
    th, td {{
      padding: 10px 9px;
      text-align: right;
      border-bottom: 1px solid #e4e9ef;
      vertical-align: top;
    }}
    th {{
      font-size: 11px;
      color: var(--muted);
      font-weight: 700;
      background: #f5f7fa;
      text-transform: uppercase;
      letter-spacing: 0.3px;
      white-space: nowrap;
    }}
    th:first-child, td:first-child,
    th:nth-child(2), td:nth-child(2),
    th:nth-child(3), td:nth-child(3) {{
      text-align: left;
    }}
    tbody tr:hover {{ background: #f8fafd; }}
    .total-row td {{
      background: #f2f6fc;
      border-top: 2px solid #c8d7e9;
    }}
    .rollup-drift-row td {{
      background: #f8fbff;
      font-weight: 600;
    }}
    .rates {{ font-weight: 650; color: var(--ink); }}
    .diff {{ color: #2b4c7e; }}
    .dim {{ color: #64758b; }}
    .series-code {{
      font-size: 11.5px;
      background: #f0f4f8;
      padding: 2px 5px;
      border-radius: 4px;
      color: #1e3a5f;
    }}
    .prov-badge {{
      display: inline-block;
      font-size: 11px;
      font-weight: 650;
      padding: 2px 8px;
      border-radius: 99px;
      white-space: nowrap;
    }}
    .badge-fixture {{
      background: #e6f4ea;
      color: #0d652d;
      border: 1px solid #b7e1cd;
    }}
    .badge-data {{
      background: #e8f0fe;
      color: #1a73e8;
      border: 1px solid #c6dafc;
    }}
    .badge-live {{
      background: #fef7e0;
      color: #b06000;
      border: 1px solid #fde293;
    }}
    .cat-pill {{
      display: inline-block;
      font-size: 11px;
      font-weight: 700;
      padding: 2px 7px;
      border-radius: 5px;
      background: #eef4fc;
      color: #265dba;
      border: 1px solid #c8d7e9;
    }}
    .outcome-yes {{
      color: #076f62;
      font-weight: 700;
      font-size: 12px;
    }}
    .outcome-no {{
      color: #64758b;
      font-weight: 650;
      font-size: 12px;
    }}
    .controls {{
      display: flex;
      gap: 14px;
      flex-wrap: wrap;
      align-items: center;
      margin-bottom: 12px;
      padding: 10px 14px;
      background: #f8fafd;
      border: 1px solid var(--line);
      border-radius: 8px;
    }}
    .controls label {{
      font-size: 12px;
      font-weight: 650;
      color: #3f536f;
      display: flex;
      align-items: center;
      gap: 7px;
    }}
    .controls select {{
      padding: 5px 9px;
      border: 1px solid #c6d1df;
      border-radius: 6px;
      background: var(--white);
      color: var(--ink);
      font-size: 13px;
    }}
    .notice-grid {{
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 16px;
      margin-top: 12px;
    }}
    .notice-card {{
      border: 1px solid var(--line);
      border-radius: 9px;
      padding: 14px 16px;
      background: #fbfcfe;
    }}
    .notice-card p {{
      margin: 6px 0 0;
      color: var(--muted);
      font-size: 13px;
    }}
    .notice-link a {{
      color: var(--blue);
      font-size: 12px;
      text-decoration: underline;
    }}
    footer {{
      border-top: 1px solid var(--line);
      margin-top: 32px;
      padding: 20px 0 36px;
      font-size: 12.5px;
      color: var(--muted);
      display: flex;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 12px;
    }}
    footer a {{ color: var(--blue); }}
    @media (max-width: 920px) {{
      .charts, .notice-grid {{ grid-template-columns: 1fr; }}
      .kpis {{ grid-template-columns: repeat(2, 1fr); }}
      .head, main {{ padding: 0 16px; }}
    }}
  </style>
</head>
<body>
  <header>
    <div class="head">
      <a class="brand" href="index.html">
        <svg width="30" height="30" viewBox="0 0 40 40" aria-hidden="true">
          <rect width="40" height="40" fill="#1d3d74" rx="8"/>
          <line x1="8" y1="32" x2="32" y2="8" stroke="#8ab4f8" stroke-width="2" stroke-dasharray="3,3"/>
          <path d="M8 29 L16 21 L24 23 L32 10" stroke="#a9e6c9" stroke-width="3.2" fill="none"/>
        </svg>
        <span>Macro Market Calibration</span>
      </a>
      <nav class="page-nav" aria-label="Page sections">
        <a href="#reliability-section">Reliability &amp; Murphy Decomposition</a>
        <a href="#horizon-section">Multi-Horizon Decay</a>
        <a href="#scorecard-section">Catalyst Scorecards</a>
        <a href="#drift-section">Calibration Drift</a>
        <a href="#calendar-section">Upcoming Macro Calendar</a>
        <a href="#registry-section">52-Event Audit Registry</a>
        <a href="#notices-section">FRED &amp; Provenance Notices</a>
        <a href="oil.html">Oil: Experts vs Futures</a>
      </nav>
    </div>
  </header>

  <main>
    <section class="intro">
      <p class="eyebrow"><span class="dot"></span> PUBLIC MACRO CATALYST CALIBRATION · BRIDGING MARKET-CALIBRATION-ATLAS &amp; CREDIT-CARD-DATA</p>
      <h1>How well do macro probabilities calibrate against official releases?</h1>
      <div class="illustrative-banner" role="note">
        <strong>Illustrative probabilities.</strong> {_esc(report.forecast_provenance)}
      </div>
      <p class="lede">
        Exact Murphy (1973) Brier score decomposition, Expected Calibration Error (ECE), and Wilson 95% reliability intervals
        across four public macroeconomic catalyst families: <strong>FOMC Rate Decisions</strong>, <strong>BLS Core CPI Surprises</strong>,
        <strong>BLS Labor / Unemployment Ticks</strong>, and <strong>Federal Reserve G.19 Revolving Consumer Credit &amp; Bank Card Performance</strong>.
      </p>
      <div class="meta-strip">
        <span>Dataset: <strong>{_esc(report.dataset_name)}</strong></span>
        <span>As of: <strong>{_esc(report.as_of_date)}</strong></span>
        <span>Evaluated Catalysts: <strong>{report.n_events} binary threshold events</strong></span>
        <span>Default Provenance Tier: {_badge_html(report.default_evidence_tier)}</span>
        <span><a href="summary.json" download>Download summary.json ↓</a></span>
      </div>
      <div class="reading-note">
        <strong>Provenance &amp; Data Hygiene Contract:</strong> Outcomes are meant to match official federal releases
        (Federal Reserve Board H.15/FOMC &amp; G.19, U.S. Bureau of Labor Statistics CPI &amp; Employment Situation);
        each event&rsquo;s <code>value_check</code> says whether its value was checked or is still unverified.
        Series redistributed by FRED credit their originating agency directly. In compliance with <code>market-calibration-atlas</code> R2-7,
        no raw Kalshi parquet price files (<code>downloads/forward-kalshi-*.parquet</code>) or unlicensed third-party feeds are redistributed.
      </div>
    </section>

    <section class="kpis" aria-label="Portfolio calibration headline metrics">
      <div class="kpi">
        <label>Portfolio Brier Score (BS)</label>
        <strong>{od.brier:.4f}</strong>
        <small>Exact Murphy identity error: {identity_residual:.1e}</small>
      </div>
      <div class="kpi">
        <label>Reliability Penalty (REL ↓)</label>
        <strong>{od.reliability:.4f}</strong>
        <small>Calibration error component (lower is better)</small>
      </div>
      <div class="kpi">
        <label>Resolution Reward (RES ↑)</label>
        <strong>{od.resolution:.4f}</strong>
        <small>Forecast discrimination above base rate ({od.base_rate:.1%})</small>
      </div>
      <div class="kpi">
        <label>Brier Skill Score (BSS)</label>
        <strong>{od.brier_skill_score:+.1%}</strong>
        <small>(RES − REL) / UNC · Uncertainty = {od.uncertainty:.4f}</small>
      </div>
      <div class="kpi">
        <label>Expected Calibration Error &amp; Log-Loss</label>
        <strong>{report.overall_ece:.4f}</strong>
        <small>10-bin ECE · Binary Log-Loss = {report.overall_log_loss:.4f}</small>
      </div>
    </section>

    <section id="reliability-section" class="charts" aria-label="Calibration charts">
      <div class="panel">
        <div class="sectionhead">
          <h2>Reliability Diagram &amp; Wilson 95% CIs</h2>
          {_badge_html(report.default_evidence_tier)}
        </div>
        <p class="hint">
          Predicted probability (7-day horizon) vs. realized release frequency across 10 uniform bins.
          Vertical intervals denote two-sided 95% Wilson score confidence bounds; marker radius scales with √n.
        </p>
        {rel_svg}
      </div>

      <div class="panel">
        <div class="sectionhead">
          <h2>Murphy Brier Decomposition by Catalyst</h2>
          {_badge_html(report.default_evidence_tier)}
        </div>
        <p class="hint">
          Partition of Brier Score into Reliability penalty (REL), Resolution discrimination (RES), and Climatological Uncertainty (UNC):
          <code>BS = REL − RES + UNC</code>.
        </p>
        {decomp_svg}
      </div>
    </section>

    {horizon_section_html}

    <section id="scorecard-section" class="panel" aria-labelledby="scorecard-heading">
      <div class="sectionhead">
        <div>
          <h2 id="scorecard-heading">Brier Score Decomposition &amp; Catalyst Family Comparison</h2>
          <p class="hint">
            Side-by-side comparison across FOMC rate decisions, BLS Core CPI releases, BLS Employment Situation (U-3 &amp; NFP),
            and Federal Reserve G.19 consumer credit / commercial bank card stress releases.
          </p>
        </div>
        {_badge_html(report.default_evidence_tier)}
      </div>
      <div class="scroll">
        <table id="catalyst-scorecard-table">
          <thead>
            <tr>
              <th>Catalyst Family</th>
              <th>Originating Publisher &amp; FRED Series</th>
              <th>Events (N)</th>
              <th>Mean Pred (p̄)</th>
              <th>Realized (ȳ)</th>
              <th>Signed Bias</th>
              <th>Brier (BS)</th>
              <th>Reliability (REL)</th>
              <th>Resolution (RES)</th>
              <th>Uncertainty (UNC)</th>
              <th>Skill (BSS)</th>
              <th>Log-Loss</th>
              <th>ECE</th>
              <th>Provenance</th>
            </tr>
          </thead>
          <tbody>
            {"".join(scorecard_rows_html)}
          </tbody>
        </table>
      </div>
    </section>

    <section class="panel" aria-labelledby="bins-heading">
      <div class="sectionhead">
        <div>
          <h2 id="bins-heading">Reliability Bin Aggregation &amp; Wilson 95% Confidence Intervals</h2>
          <p class="hint">Exact bin statistics underlying the SVG Reliability Diagram above.</p>
        </div>
      </div>
      <div class="scroll">
        <table id="reliability-bin-table">
          <thead>
            <tr>
              <th>Probability Bin</th>
              <th>Count (n)</th>
              <th>Realized Yes (k)</th>
              <th>Mean Forecast (p̄)</th>
              <th>Realized Freq (ȳ)</th>
              <th>Wilson 95% CI</th>
              <th>Abs Gap |p̄ − ȳ|</th>
            </tr>
          </thead>
          <tbody>
            {"".join(bin_rows_html)}
          </tbody>
        </table>
      </div>
    </section>

    <section id="drift-section" class="panel" aria-labelledby="drift-heading">
      <div class="sectionhead">
        <div>
          <h2 id="drift-heading">Calibration Drift by Half-Year Window &amp; Catalyst Family</h2>
          <p class="hint">
            Tracks regime shifts in Brier score, signed over/under-prediction bias (p̄ − ȳ), and Expected Calibration Error across half-year windows from 2024-H1 through 2026-H2.
          </p>
        </div>
      </div>
      <div class="controls">
        <label for="drift-family-filter">Filter catalyst family:
          <select id="drift-family-filter">
            <option value="ALL_ROWS">All families + Portfolio Rollup</option>
            <option value="ALL">Portfolio Rollup (ALL) only</option>
            <option value="FOMC">FOMC Rate Decisions</option>
            <option value="CPI">Core CPI Surprises</option>
            <option value="LABOR">Labor Market (U-3 / NFP)</option>
            <option value="CREDIT_G19">Consumer Credit (Fed G.19)</option>
          </select>
        </label>
      </div>
      <div class="scroll">
        <table id="calibration-drift-table">
          <thead>
            <tr>
              <th>Time Window</th>
              <th>Catalyst Family</th>
              <th>Events (N)</th>
              <th>Mean Pred (p̄)</th>
              <th>Realized (ȳ)</th>
              <th>Signed Bias (p̄ − ȳ)</th>
              <th>Brier (BS)</th>
              <th>Reliability</th>
              <th>Resolution</th>
              <th>ECE</th>
              <th>Δ Brier vs Prior</th>
            </tr>
          </thead>
          <tbody>
            {"".join(drift_rows_html)}
          </tbody>
        </table>
      </div>
    </section>

    <section id="calendar-section" class="panel" aria-labelledby="calendar-heading">
      <div class="sectionhead">
        <div>
          <h2 id="calendar-heading">Upcoming Macro Catalyst Calendar (FOMC, CPI, Jobs, BEA PIO, Fed G.19)</h2>
          <p class="hint">
            Scheduled federal statistical releases tracked for forward calibration grading, with originating agency attribution and FRED series crosswalks.
          </p>
        </div>
        {_badge_html("fixture-proven")}
      </div>
      <div class="scroll">
        <table id="upcoming-calendar-table">
          <thead>
            <tr>
              <th>Scheduled Release (ET)</th>
              <th>Stream</th>
              <th>Release Name &amp; Reference Period</th>
              <th>Originating Publisher &amp; FRED Series</th>
              <th>Calibration Threshold / Consensus Focus</th>
              <th>Provenance</th>
            </tr>
          </thead>
          <tbody>
            {"".join(calendar_rows_html)}
          </tbody>
        </table>
      </div>
    </section>

    <section id="registry-section" class="panel" aria-labelledby="registry-heading">
      <div class="sectionhead">
        <div>
          <h2 id="registry-heading">Benchmark Macro Catalyst Event Registry ({report.n_events} Fixture-Proven Releases)</h2>
          <p class="hint">
            Every benchmark record lists its exact binary threshold rule, 7-day pre-release probability, official printed outcome, squared Brier contribution, and originating agency.
          </p>
        </div>
      </div>
      <div class="controls">
        <label for="event-family-filter">Catalyst Family:
          <select id="event-family-filter">
            <option value="ALL">All 4 Catalyst Families ({report.n_events})</option>
            <option value="FOMC">FOMC Rate Decisions</option>
            <option value="CPI">Core CPI Surprises</option>
            <option value="LABOR">Labor (U-3 / NFP)</option>
            <option value="CREDIT_G19">Fed G.19 Consumer Credit</option>
          </select>
        </label>
        <label for="event-window-filter">Time Window:
          <select id="event-window-filter">
            <option value="ALL">All Half-Year Windows</option>
            <option value="2024-H1">2024-H1</option>
            <option value="2024-H2">2024-H2</option>
            <option value="2025-H1">2025-H1</option>
            <option value="2025-H2">2025-H2</option>
            <option value="2026-H1">2026-H1</option>
            <option value="2026-H2">2026-H2</option>
          </select>
        </label>
        <span id="event-count-status" class="dim">Showing {report.n_events} of {report.n_events} events</span>
      </div>
      <div class="scroll">
        <table id="event-registry-table">
          <thead>
            <tr>
              <th>Event ID</th>
              <th>Family</th>
              <th>Catalyst Contract &amp; Threshold Rule</th>
              <th>Release Date</th>
              <th>Forecast (p)</th>
              <th>Realized Outcome (y)</th>
              <th>Brier (p − y)²</th>
              <th>Publisher &amp; Official Release</th>
              <th>Provenance</th>
            </tr>
          </thead>
          <tbody>
            {"".join(event_rows_html)}
          </tbody>
        </table>
      </div>
    </section>

    <section id="notices-section" class="panel" aria-labelledby="notices-heading">
      <div class="sectionhead">
        <div>
          <h2 id="notices-heading">Publisher Attribution, FRED® API Terms &amp; Provenance Notices</h2>
          <p class="hint">Required legal and methodological notices carried across code, fixtures, and static builds.</p>
        </div>
      </div>
      <div class="notice-grid">
        {notices_html}
      </div>
    </section>

    <footer>
      <span>Macro Market Calibration (v{_esc(__version__)}) · Bridges <a href="https://samueljwebber.github.io/market-calibration-atlas/">Market Calibration Atlas</a> &amp; <a href="https://samueljwebber.github.io/credit-card-data/">US Credit Card Data</a></span>
      <span>Code: MIT · Data: U.S. Federal Reserve Board, BLS, BEA (via FRED® API under Terms of Use)</span>
    </footer>
  </main>

  <script>
    (function () {{
      var driftSelect = document.getElementById("drift-family-filter");
      if (driftSelect) {{
        driftSelect.addEventListener("change", function () {{
          var val = driftSelect.value;
          var rows = document.querySelectorAll("#calibration-drift-table tbody tr");
          rows.forEach(function (row) {{
            var fam = row.getAttribute("data-drift-family");
            row.hidden = (val !== "ALL_ROWS" && fam !== val);
          }});
        }});
      }}

      var famSelect = document.getElementById("event-family-filter");
      var winSelect = document.getElementById("event-window-filter");
      var statusEl = document.getElementById("event-count-status");
      function filterEvents() {{
        if (!famSelect || !winSelect) return;
        var fam = famSelect.value;
        var win = winSelect.value;
        var rows = document.querySelectorAll("#event-registry-table tbody tr.event-row");
        var shown = 0;
        rows.forEach(function (row) {{
          var rFam = row.getAttribute("data-family");
          var rWin = row.getAttribute("data-window");
          var match = (fam === "ALL" || rFam === fam) && (win === "ALL" || rWin === win);
          row.hidden = !match;
          if (match) shown += 1;
        }});
        if (statusEl) {{
          statusEl.textContent = "Showing " + shown + " of " + rows.length + " events";
        }}
      }}
      if (famSelect) famSelect.addEventListener("change", filterEvents);
      if (winSelect) winSelect.addEventListener("change", filterEvents);
    }})();
  </script>
</body>
</html>
"""
    with output_path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(page_html)
    return output_path
