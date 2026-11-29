"""Tests for macro_cal.pipeline and macro_cal.render static HTML dashboard generation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from macro_cal.pipeline import (
    ALLOWED_CATALYST_FAMILIES,
    DEFAULT_FIXTURE_PATH,
    export_summary_json,
    load_benchmark_events,
    main,
    run_pipeline,
    validate_event_record,
)
from macro_cal.render import render_dashboard


def test_benchmark_fixture_has_52_events_across_all_4_families() -> None:
    """Benchmark fixture has 52 validated events (13 per catalyst family) and full provenance."""
    payload, events = load_benchmark_events(DEFAULT_FIXTURE_PATH)
    assert len(events) >= 48
    assert len(events) == 52

    counts = {fam: 0 for fam in ALLOWED_CATALYST_FAMILIES}
    for ev in events:
        counts[ev.catalyst_family] += 1
        assert ev.evidence_tier in ("fixture-proven", "seen on the data", "seen live")
        assert 0.0 <= ev.forecast_prob <= 1.0
        assert ev.realized_outcome in (0, 1)
        assert ev.horizon_forecasts is not None
        assert set(ev.horizon_forecasts) == {"30d", "7d", "1d"}
        assert abs(ev.horizon_forecasts["7d"] - ev.forecast_prob) <= 1e-12
        for prob in ev.horizon_forecasts.values():
            assert 0.0 <= prob <= 1.0

    for fam, cnt in counts.items():
        assert cnt >= 12, f"Expected at least 12 events for {fam}, got {cnt}"
    assert "FRED" in payload["fred_attribution"]


def test_pipeline_rejects_bad_provenance_and_raw_kalshi_parquet() -> None:
    """Pipeline enforces BLS publisher attribution and blocks raw Kalshi parquet redistribution."""
    valid_base = {
        "event_id": "CPI-TEST-01",
        "catalyst_family": "CPI",
        "title": "Test Core CPI event",
        "reference_period": "2026-01",
        "release_date": "2026-02-11",
        "horizon_days": 7,
        "forecast_prob": 0.55,
        "realized_outcome": 1,
        "realized_value": "2.8% YoY",
        "threshold_rule": "CPILFESL_YOY <= 3.0%",
        "fred_series_id": "CPILFESL",
        "publisher": "U.S. Bureau of Labor Statistics",
        "source_release": "BLS Consumer Price Index News Release",
        "evidence_tier": "fixture-proven",
        "forecast_source": "illustrative: hand-entered; no venue, contract or timestamp",
        "value_check": {"status": "unverified", "source": None, "vintage": None},
    }
    rec = validate_event_record(valid_base)
    assert rec.window_label == "2026-H1"

    # Misattributing a BLS series to the Federal Reserve must fail (credit-card-data rule)
    bad_pub = {**valid_base, "publisher": "Federal Reserve Bank of St. Louis (FRED)"}
    with pytest.raises(ValueError, match="Bureau of Labor Statistics"):
        validate_event_record(bad_pub)

    # Attempting to cite raw Kalshi parquet dumps must fail (market-calibration-atlas R2-7 rule)
    bad_kalshi = {**valid_base, "source_release": "downloads/forward-kalshi-2026.parquet"}
    with pytest.raises(ValueError, match="prohibited"):
        validate_event_record(bad_kalshi)

    # Invalid evidence tier must fail
    bad_tier = {**valid_base, "evidence_tier": "unverified-guess"}
    with pytest.raises(ValueError, match="evidence_tier"):
        validate_event_record(bad_tier)

    # Mismatched 7d horizon_forecasts vs forecast_prob must fail
    bad_horizon_match = {
        **valid_base,
        "horizon_forecasts": {"30d": 0.45, "7d": 0.60, "1d": 0.70},
    }
    with pytest.raises(ValueError, match="must match forecast_prob"):
        validate_event_record(bad_horizon_match)

    # Missing required horizon key must fail
    bad_horizon_missing = {
        **valid_base,
        "horizon_forecasts": {"30d": 0.45, "7d": 0.55},
    }
    with pytest.raises(ValueError, match="missing required horizon"):
        validate_event_record(bad_horizon_missing)


def test_pipeline_upcoming_calendar_covers_all_five_streams() -> None:
    """Upcoming macro catalyst calendar tracks FOMC, CPI, Jobs, BEA PIO, and Fed G.19."""
    report = run_pipeline()
    streams = {c.catalyst_type for c in report.upcoming_calendar}
    assert {"FOMC", "CPI", "Jobs", "BEA PIO", "Fed G.19"}.issubset(streams)

    for sc in report.catalyst_scorecards:
        lhs = sc.reliability - sc.resolution + sc.uncertainty
        assert abs(lhs - sc.brier) <= 1e-12
        assert 0.0 <= sc.ece <= 1.0


def test_render_dashboard_generates_self_contained_svg_html(tmp_path: Path) -> None:
    """HTML dashboard renders inline SVG reliability diagram, Murphy table, calendar, and FRED notices."""
    out_html = tmp_path / "docs" / "index.html"
    out_json = tmp_path / "docs" / "summary.json"

    rc = main(["--output", str(out_html), "--summary-json", str(out_json)])
    assert rc == 0
    assert out_html.is_file()
    assert out_json.is_file()

    html_text = out_html.read_text(encoding="utf-8")
    summary_data = json.loads(out_json.read_text(encoding="utf-8"))

    assert summary_data["n_events"] == 52
    assert len(summary_data["catalyst_scorecards"]) == 4
    assert len(summary_data["horizon_comparisons"]) == 5

    # Check inline SVG reliability diagram elements
    assert "<svg" in html_text
    assert 'class="perfect-diagonal"' in html_text
    assert 'class="wilson-ci-bar"' in html_text
    assert 'class="sample-marker"' in html_text
    assert "45° Perfect calibration (y = x)" in html_text

    # Check inline SVG multi-horizon decay & skill charts and paired tables
    assert 'id="horizon-section"' in html_text
    assert 'class="cal-svg horizon-decay-svg"' in html_text
    assert 'class="cal-svg horizon-skill-svg"' in html_text
    assert 'id="horizon-comparison-table"' in html_text
    assert 'id="horizon-murphy-table"' in html_text
    assert "Multi-Horizon Brier Decay (30d → 7d → 1d)" in html_text
    assert "Paired Skill Improvement (BSS_1d − BSS_30d)" in html_text

    # Check all 4 catalyst families and decomposition headers
    for fam in ("FOMC Rate Decisions", "Core CPI Inflation Surprises", "Labor Market &amp; Unemployment Ticks", "Fed G.19 Revolving Credit"):
        assert fam in html_text

    # Check upcoming calendar streams and required notices
    for stream in ("BEA PIO", "Jobs", "Fed G.19", "CPI", "FOMC"):
        assert stream in html_text
    assert "This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis." in html_text
    assert "forward-kalshi-" in html_text
    assert "fixture-proven" in html_text

    # Self-contained check: no external CDN script or stylesheet tags
    assert '<script src="http' not in html_text
    assert '<link rel="stylesheet" href="http' not in html_text
    assert "52 Fixture-Proven Releases" in html_text


def test_readme_benchmark_summary_matches_pipeline() -> None:
    """README.md Benchmark Summary table figures must match run_pipeline() outputs exactly."""
    repo_root = DEFAULT_FIXTURE_PATH.parents[2]
    readme_text = (repo_root / "README.md").read_text(encoding="utf-8")
    report = run_pipeline()

    assert "52 Fixture-Proven Benchmark Events" in readme_text

    for sc in report.catalyst_scorecards:
        expected_fragment = (
            f"| {sc.n_events} | {sc.brier:.4f} | {sc.reliability:.4f} | "
            f"{sc.resolution:.4f} | {sc.uncertainty:.4f} | {sc.brier_skill_score:+.1%} | {sc.ece:.4f} |"
        )
        assert expected_fragment in readme_text, (
            f"README.md missing exact row metrics for {sc.catalyst_family}: {expected_fragment}"
        )

    od = report.overall_decomposition
    expected_rollup = (
        f"| **{report.n_events}** | **{od.brier:.4f}** | **{od.reliability:.4f}** | "
        f"**{od.resolution:.4f}** | **{od.uncertainty:.4f}** | **{od.brier_skill_score:+.1%}** | **{report.overall_ece:.4f}** |"
    )
    assert expected_rollup in readme_text, f"README.md missing exact portfolio rollup metrics: {expected_rollup}"

    # Verify v0.2 multi-horizon paired table rows also match run_pipeline()
    for comp in report.horizon_comparisons:
        if comp.catalyst_family == "ALL":
            expected_h = (
                f"| **{comp.n_events}** | **{comp.brier_30d:.4f} ({comp.bss_30d:+.1%})** | "
                f"**{comp.brier_7d:.4f} ({comp.bss_7d:+.1%})** | **{comp.brier_1d:.4f} ({comp.bss_1d:+.1%})** | "
                f"**{-comp.brier_reduction_30d_to_1d:+.4f}** | **{comp.bss_gain_30d_to_1d:+.1%}** |"
            )
        else:
            expected_h = (
                f"| {comp.n_events} | {comp.brier_30d:.4f} ({comp.bss_30d:+.1%}) | "
                f"{comp.brier_7d:.4f} ({comp.bss_7d:+.1%}) | {comp.brier_1d:.4f} ({comp.bss_1d:+.1%}) | "
                f"{-comp.brier_reduction_30d_to_1d:+.4f} | {comp.bss_gain_30d_to_1d:+.1%} |"
            )
        assert expected_h in readme_text, (
            f"README.md missing exact multi-horizon metrics for {comp.catalyst_family}: {expected_h}"
        )

