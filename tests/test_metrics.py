"""Mathematical identity and boundary tests for macro_cal.metrics."""

from __future__ import annotations

import math
import random

import pytest

from macro_cal.metrics import (
    brier_score,
    calibration_drift,
    expected_calibration_error,
    log_loss,
    murphy_decomposition,
    paired_horizon_comparison,
    reliability_bins,
    wilson_ci,
)
from macro_cal.pipeline import load_benchmark_events


@pytest.mark.parametrize("n_bins", [None, 1, 2, 5, 10, 15, 20])
def test_murphy_brier_decomposition_identity_on_benchmark(n_bins: int | None) -> None:
    """Reliability - Resolution + Uncertainty == Brier within 1e-12 across all bin settings."""
    _, events = load_benchmark_events()
    forecasts = [e.forecast_prob for e in events]
    outcomes = [e.realized_outcome for e in events]

    decomp = murphy_decomposition(forecasts, outcomes, n_bins=n_bins)
    direct_brier = brier_score(forecasts, outcomes)

    assert abs(decomp.brier - direct_brier) <= 1e-12
    reconstructed = decomp.reliability - decomp.resolution + decomp.uncertainty
    assert abs(reconstructed - decomp.brier) <= 1e-12
    assert decomp.uncertainty >= 0.0
    assert decomp.resolution >= 0.0
    if n_bins is None:
        assert decomp.reliability >= 0.0
        assert abs(decomp.within_bin_variance) <= 1e-15
        assert abs(decomp.within_bin_covariance) <= 1e-15


@pytest.mark.parametrize("seed", [7, 42, 99, 2026, 31415])
def test_murphy_identity_holds_for_arbitrary_continuous_probabilities(seed: int) -> None:
    """Exact Murphy/Stephenson decomposition holds within 1e-12 for continuous random forecasts."""
    rng = random.Random(seed)
    n = 80
    forecasts = [rng.random() for _ in range(n)]
    outcomes = [1 if rng.random() < p else 0 for p in forecasts]

    for n_bins in (None, 5, 10, 12):
        decomp = murphy_decomposition(forecasts, outcomes, n_bins=n_bins)
        lhs = decomp.reliability - decomp.resolution + decomp.uncertainty
        assert abs(lhs - decomp.brier) <= 1e-12
        assert abs(decomp.brier - brier_score(forecasts, outcomes)) <= 1e-12


def test_murphy_special_cases_perfect_and_climatology() -> None:
    """Perfect forecasts achieve Brier=0, REL=0, RES=UNC, BSS=1; constant base-rate has RES=0, REL=0, BS=UNC."""
    outcomes = [1, 0, 1, 1, 0, 0, 1, 0, 1, 1]
    perfect = [float(y) for y in outcomes]
    d_perf = murphy_decomposition(perfect, outcomes, n_bins=10)
    assert abs(d_perf.brier) <= 1e-12
    assert abs(d_perf.reliability) <= 1e-12
    assert abs(d_perf.resolution - d_perf.uncertainty) <= 1e-12
    assert abs(d_perf.brier_skill_score - 1.0) <= 1e-12

    base = sum(outcomes) / len(outcomes)
    clim = [base for _ in outcomes]
    d_clim = murphy_decomposition(clim, outcomes, n_bins=10)
    assert abs(d_clim.reliability) <= 1e-12
    assert abs(d_clim.resolution) <= 1e-12
    assert abs(d_clim.brier - d_clim.uncertainty) <= 1e-12
    assert abs(d_clim.brier_skill_score) <= 1e-12


def test_wilson_ci_bounds_symmetry_and_monotonicity() -> None:
    """Wilson 95% CI stays inside [0, 1], encloses p_hat, is symmetric, and narrows with sample size."""
    assert wilson_ci(0, 0) == (0.0, 1.0)

    for n in (1, 2, 5, 10, 25, 100):
        for k in range(0, n + 1):
            low, high = wilson_ci(k, n)
            p_hat = k / n
            assert 0.0 <= low <= p_hat + 1e-12
            assert p_hat - 1e-12 <= high <= 1.0
            assert low < high

            # Symmetry check: CI(k, n) mirrors 1 - CI(n - k, n)
            mirror_low, mirror_high = wilson_ci(n - k, n)
            assert abs(low - (1.0 - mirror_high)) <= 1e-12
            assert abs(high - (1.0 - mirror_low)) <= 1e-12

    # Non-degenerate extreme intervals
    low_zero, high_zero = wilson_ci(0, 10)
    assert low_zero == 0.0 and high_zero > 0.20
    low_all, high_all = wilson_ci(10, 10)
    assert low_all < 0.80 and high_all == 1.0

    # Monotonic narrowing at p_hat = 0.5
    widths = [wilson_ci(n // 2, n)[1] - wilson_ci(n // 2, n)[0] for n in (10, 40, 160, 640)]
    assert widths == sorted(widths, reverse=True)


def test_ece_and_reliability_bins_bounds() -> None:
    """ECE is strictly in [0, 1], 0 for perfectly calibrated forecasts, and bin counts sum to N."""
    forecasts = [0.2, 0.2, 0.2, 0.2, 0.2, 0.8, 0.8, 0.8, 0.8, 0.8]
    outcomes = [0, 1, 0, 0, 0, 1, 1, 1, 1, 0]
    ece_zero = expected_calibration_error(forecasts, outcomes, n_bins=10)
    assert abs(ece_zero) <= 1e-12

    bins = reliability_bins(forecasts, outcomes, n_bins=10)
    assert len(bins) == 10
    assert sum(b.count for b in bins) == len(forecasts)
    for b in bins:
        assert 0.0 <= b.wilson_lower <= b.wilson_upper <= 1.0

    worst_ece = expected_calibration_error([1.0, 1.0, 0.0, 0.0], [0, 0, 1, 1], n_bins=10)
    assert abs(worst_ece - 1.0) <= 1e-12


def test_log_loss_properties_and_boundary_safety() -> None:
    """Log-loss clips boundary probabilities safely and rewards sharper truthful forecasts."""
    val_perfect = log_loss([1.0, 0.0, 1.0], [1, 0, 1])
    assert 0.0 <= val_perfect < 1e-12

    val_sharp = log_loss([0.9, 0.1], [1, 0])
    val_weak = log_loss([0.6, 0.4], [1, 0])
    assert val_sharp < val_weak
    assert math.isfinite(log_loss([0.0, 1.0], [1, 0]))


def test_calibration_drift_computation_and_deltas() -> None:
    """Calibration drift computes window-over-window Brier deltas per catalyst family and ALL rollup."""
    _, events = load_benchmark_events()
    drift_input = [
        {
            "window_label": e.window_label,
            "release_date": e.release_date,
            "catalyst_family": e.catalyst_family,
            "forecast_prob": e.forecast_prob,
            "realized_outcome": e.realized_outcome,
        }
        for e in events
    ]
    rows = calibration_drift(drift_input, n_bins=5)
    assert len(rows) > 0

    all_rows = [r for r in rows if r.catalyst_family == "ALL"]
    assert len(all_rows) == 6  # 2024-H1 through 2026-H2
    assert all_rows[0].brier_delta_vs_prior is None
    for prev, curr in zip(all_rows, all_rows[1:]):
        assert curr.brier_delta_vs_prior is not None
        assert abs(curr.brier_delta_vs_prior - (curr.brier - prev.brier)) <= 1e-12
        assert abs((curr.reliability - curr.resolution + curr.uncertainty) - curr.brier) <= 1e-12


def test_input_validation_errors() -> None:
    """Invalid inputs raise clear ValueError exceptions."""
    with pytest.raises(ValueError, match="non-empty"):
        brier_score([], [])
    with pytest.raises(ValueError, match="length"):
        brier_score([0.5, 0.6], [1])
    with pytest.raises(ValueError, match="\\[0, 1\\]"):
        brier_score([1.2], [1])
    with pytest.raises(ValueError, match="binary"):
        brier_score([0.5], [2])
    with pytest.raises(ValueError, match="Invalid binomial counts"):
        wilson_ci(5, 3)


def test_paired_horizon_comparison_identities_and_skill_improvement() -> None:
    """Multi-horizon paired 30d/7d/1d decomposition preserves Murphy identities and exact BSS gain."""
    _, events = load_benchmark_events()
    horizon_input = [
        {
            "catalyst_family": e.catalyst_family,
            "realized_outcome": e.realized_outcome,
            "horizon_forecasts": e.horizon_forecasts,
        }
        for e in events
    ]
    comparisons = paired_horizon_comparison(
        horizon_input,
        n_bins=5,
        portfolio_n_bins=10,
        family_order=("FOMC", "CPI", "LABOR", "CREDIT_G19"),
    )
    assert [c.catalyst_family for c in comparisons] == ["FOMC", "CPI", "LABOR", "CREDIT_G19", "ALL"]

    for comp in comparisons:
        assert [h.horizon_label for h in comp.horizons] == ["30d", "7d", "1d"]
        c30, c7, c1 = comp.horizons

        # Exact Murphy identity at every horizon
        for hc in comp.horizons:
            assert abs((hc.reliability - hc.resolution + hc.uncertainty) - hc.brier) <= 1e-12
            assert 0.0 <= hc.ece <= 1.0

        # Paired outcomes guarantee identical climatological uncertainty across all 3 horizons
        assert abs(c30.uncertainty - c7.uncertainty) <= 1e-12
        assert abs(c7.uncertainty - c1.uncertainty) <= 1e-12

        # Exact paired skill improvement identity: BSS_1d - BSS_30d == (BS_30d - BS_1d) / UNC
        unc = c30.uncertainty
        assert abs(comp.bss_gain_30d_to_1d - (comp.brier_reduction_30d_to_1d / unc)) <= 1e-12
        assert abs(
            comp.bss_gain_30d_to_1d - ((comp.res_change_30d_to_1d - comp.rel_change_30d_to_1d) / unc)
        ) <= 1e-12

        # Benchmark exhibits monotonic Brier decay and positive paired skill improvement
        assert comp.brier_30d > comp.brier_7d > comp.brier_1d
        assert comp.bss_1d > comp.bss_7d > comp.bss_30d
        assert comp.bss_gain_30d_to_1d > 0.20
        assert comp.paired_improved_count + comp.paired_tied_count + comp.paired_worsened_count == comp.n_events
        assert comp.paired_t_stat_1d_vs_30d is not None and comp.paired_t_stat_1d_vs_30d > 0.0

    # Validation checks on malformed horizon payloads
    with pytest.raises(ValueError, match="non-empty|not be empty"):
        paired_horizon_comparison([])
    with pytest.raises(ValueError, match="horizon_forecasts"):
        paired_horizon_comparison([{"catalyst_family": "FOMC", "realized_outcome": 1}])
    with pytest.raises(ValueError, match="missing horizon"):
        paired_horizon_comparison(
            [{"catalyst_family": "FOMC", "realized_outcome": 1, "horizon_forecasts": {"30d": 0.5, "7d": 0.6}}]
        )
