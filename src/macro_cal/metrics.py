"""Exact mathematical implementations of forecast calibration metrics.

Implements:
- Brier Score: BS = (1/N) * sum((p_i - y_i)^2)
- Murphy (1973) & Stephenson et al. (2008) Brier Score Decomposition:
  Reliability - Resolution + Uncertainty = Brier (exact identity within 1e-12)
- Binary Log-Loss (cross-entropy) with numerical clipping
- Reliability-bin aggregation with Wilson 95% confidence intervals
- Expected Calibration Error (ECE)
- Calibration drift across time windows and macro catalyst families
- Multi-horizon paired Brier & Murphy decomposition comparisons (30d vs 7d vs 1d)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Sequence

Z_95 = 1.959963984540054  # Φ^{-1}(0.975) for two-sided 95% Wilson score interval
HORIZON_ORDER: tuple[str, ...] = ("30d", "7d", "1d")
HORIZON_DAYS_MAP: dict[str, int] = {"30d": 30, "7d": 7, "1d": 1}


@dataclass(frozen=True)
class MurphyDecomposition:
    """Murphy (1973) partition of the Brier score with Stephenson (2008) within-bin terms.

    Guarantees the exact identity:
        reliability - resolution + uncertainty == brier
    to machine precision (within 1e-12), whether forecasts are grouped by exact
    distinct probability levels (n_bins=None) or partitioned into fixed-width bins.
    """

    brier: float
    reliability: float
    resolution: float
    uncertainty: float
    brier_skill_score: float
    reliability_binned: float
    within_bin_variance: float
    within_bin_covariance: float
    base_rate: float
    n_events: int
    n_bins_used: int


@dataclass(frozen=True)
class ReliabilityBin:
    """One probability bin in a reliability diagram with Wilson 95% CI."""

    bin_index: int
    lower_bound: float
    upper_bound: float
    count: int
    positives: int
    mean_predicted: float
    realized_frequency: float
    wilson_lower: float
    wilson_upper: float
    abs_calibration_gap: float


@dataclass(frozen=True)
class CalibrationDriftRow:
    """Calibration metrics for a (time_window, catalyst_family) slice."""

    window_label: str
    catalyst_family: str
    n_events: int
    mean_predicted: float
    realized_frequency: float
    signed_bias: float
    brier: float
    reliability: float
    resolution: float
    uncertainty: float
    log_loss: float
    ece: float
    brier_delta_vs_prior: float | None


def _validate_inputs(
    forecasts: Sequence[float],
    outcomes: Sequence[int | float],
) -> tuple[list[float], list[int]]:
    if len(forecasts) != len(outcomes):
        raise ValueError(
            f"forecasts length ({len(forecasts)}) must match outcomes length ({len(outcomes)})"
        )
    if len(forecasts) == 0:
        raise ValueError("forecasts and outcomes must be non-empty")

    clean_p: list[float] = []
    clean_y: list[int] = []
    for idx, (p_raw, y_raw) in enumerate(zip(forecasts, outcomes)):
        p = float(p_raw)
        if math.isnan(p) or p < 0.0 or p > 1.0:
            raise ValueError(f"forecast at index {idx} must be in [0, 1], got {p_raw!r}")
        if y_raw not in (0, 1, 0.0, 1.0, False, True):
            raise ValueError(f"outcome at index {idx} must be binary 0 or 1, got {y_raw!r}")
        clean_p.append(p)
        clean_y.append(int(y_raw))
    return clean_p, clean_y


def brier_score(forecasts: Sequence[float], outcomes: Sequence[int | float]) -> float:
    """Compute the mean squared probability error: (1/N) * sum((p_i - y_i)^2)."""
    p_list, y_list = _validate_inputs(forecasts, outcomes)
    n = len(p_list)
    return sum((p - y) ** 2 for p, y in zip(p_list, y_list)) / n


def log_loss(
    forecasts: Sequence[float],
    outcomes: Sequence[int | float],
    eps: float = 1e-15,
) -> float:
    """Compute binary cross-entropy (Log-Loss) with boundary clipping [eps, 1 - eps]."""
    if eps <= 0.0 or eps >= 0.5:
        raise ValueError(f"eps must be in (0, 0.5), got {eps}")
    p_list, y_list = _validate_inputs(forecasts, outcomes)
    n = len(p_list)
    total = 0.0
    for p, y in zip(p_list, y_list):
        p_clipped = min(max(p, eps), 1.0 - eps)
        if y == 1:
            total -= math.log(p_clipped)
        else:
            total -= math.log(1.0 - p_clipped)
    return total / n


def wilson_ci(positives: int, total: int, z: float = Z_95) -> tuple[float, float]:
    """Compute the Wilson (1927) score confidence interval for a binomial proportion.

    Always stays within [0.0, 1.0] even for small samples or extreme counts (0/n or n/n).
    """
    if total < 0 or positives < 0 or positives > total:
        raise ValueError(f"Invalid binomial counts: positives={positives}, total={total}")
    if z <= 0.0:
        raise ValueError(f"z must be positive, got {z}")
    if total == 0:
        return (0.0, 1.0)

    p_hat = positives / total
    z2 = z * z
    denom = 1.0 + z2 / total
    center = (p_hat + z2 / (2.0 * total)) / denom
    radicand = (p_hat * (1.0 - p_hat)) / total + z2 / (4.0 * total * total)
    half_width = (z * math.sqrt(max(0.0, radicand))) / denom

    lower = 0.0 if positives == 0 else max(0.0, min(1.0, center - half_width))
    upper = 1.0 if positives == total else max(0.0, min(1.0, center + half_width))
    return (lower, upper)


def _bin_index(p: float, n_bins: int) -> int:
    """Map probability p in [0, 1] to bin index in 0..n_bins-1, with p=1.0 in last bin."""
    if p >= 1.0:
        return n_bins - 1
    idx = int(math.floor(p * n_bins))
    return max(0, min(n_bins - 1, idx))


def reliability_bins(
    forecasts: Sequence[float],
    outcomes: Sequence[int | float],
    n_bins: int = 10,
    z: float = Z_95,
) -> list[ReliabilityBin]:
    """Aggregate forecasts and binary outcomes into uniform probability bins with Wilson CIs."""
    if n_bins < 1:
        raise ValueError(f"n_bins must be >= 1, got {n_bins}")
    p_list, y_list = _validate_inputs(forecasts, outcomes)

    buckets_p: list[list[float]] = [[] for _ in range(n_bins)]
    buckets_y: list[list[int]] = [[] for _ in range(n_bins)]
    for p, y in zip(p_list, y_list):
        b = _bin_index(p, n_bins)
        buckets_p[b].append(p)
        buckets_y[b].append(y)

    result: list[ReliabilityBin] = []
    for b in range(n_bins):
        low = b / n_bins
        high = (b + 1) / n_bins
        cnt = len(buckets_p[b])
        if cnt == 0:
            midpoint = 0.5 * (low + high)
            result.append(
                ReliabilityBin(
                    bin_index=b,
                    lower_bound=low,
                    upper_bound=high,
                    count=0,
                    positives=0,
                    mean_predicted=midpoint,
                    realized_frequency=0.0,
                    wilson_lower=0.0,
                    wilson_upper=1.0,
                    abs_calibration_gap=0.0,
                )
            )
        else:
            pos = sum(buckets_y[b])
            mean_p = sum(buckets_p[b]) / cnt
            freq_y = pos / cnt
            w_low, w_high = wilson_ci(pos, cnt, z=z)
            result.append(
                ReliabilityBin(
                    bin_index=b,
                    lower_bound=low,
                    upper_bound=high,
                    count=cnt,
                    positives=pos,
                    mean_predicted=mean_p,
                    realized_frequency=freq_y,
                    wilson_lower=w_low,
                    wilson_upper=w_high,
                    abs_calibration_gap=abs(mean_p - freq_y),
                )
            )
    return result


def expected_calibration_error(
    forecasts: Sequence[float],
    outcomes: Sequence[int | float],
    n_bins: int = 10,
) -> float:
    """Compute Expected Calibration Error: sum_k (n_k / N) * |mean_p_k - freq_y_k|."""
    bins = reliability_bins(forecasts, outcomes, n_bins=n_bins)
    total = sum(b.count for b in bins)
    return sum((b.count / total) * b.abs_calibration_gap for b in bins if b.count > 0)


def murphy_decomposition(
    forecasts: Sequence[float],
    outcomes: Sequence[int | float],
    n_bins: int | None = 10,
) -> MurphyDecomposition:
    """Compute the Murphy (1973) Brier Score decomposition:

        Brier = Reliability - Resolution + Uncertainty

    When `n_bins` is None, forecasts are grouped by exact distinct probability value
    (classic discrete Murphy partition), where within-bin variance and covariance are 0.
    When `n_bins` is an integer >= 1, forecasts are grouped into `n_bins` uniform bins
    on [0, 1] and the Stephenson et al. (2008) within-bin residual
    (within_bin_variance - 2 * within_bin_covariance) is folded into `reliability`
    so that `reliability - resolution + uncertainty == brier` holds identically to
    machine precision (< 1e-12), while `reliability_binned` also records the raw bin-mean term.
    """
    p_list, y_list = _validate_inputs(forecasts, outcomes)
    n = len(p_list)
    brier = sum((p - y) ** 2 for p, y in zip(p_list, y_list)) / n
    base_rate = sum(y_list) / n
    uncertainty = base_rate * (1.0 - base_rate)

    groups: dict[int | float, tuple[list[float], list[int]]] = {}
    if n_bins is None:
        for p, y in zip(p_list, y_list):
            key = round(p, 12)
            if key not in groups:
                groups[key] = ([], [])
            groups[key][0].append(p)
            groups[key][1].append(y)
    else:
        if n_bins < 1:
            raise ValueError(f"n_bins must be >= 1 or None, got {n_bins}")
        for p, y in zip(p_list, y_list):
            key = _bin_index(p, n_bins)
            if key not in groups:
                groups[key] = ([], [])
            groups[key][0].append(p)
            groups[key][1].append(y)

    rel_binned_num = 0.0
    res_num = 0.0
    wbv_num = 0.0
    wbc_num = 0.0

    for g_p, g_y in groups.values():
        n_k = len(g_p)
        p_bar_k = sum(g_p) / n_k
        y_bar_k = sum(g_y) / n_k
        rel_binned_num += n_k * ((p_bar_k - y_bar_k) ** 2)
        res_num += n_k * ((y_bar_k - base_rate) ** 2)
        for p_i, y_i in zip(g_p, g_y):
            wbv_num += (p_i - p_bar_k) ** 2
            wbc_num += (p_i - p_bar_k) * (y_i - y_bar_k)

    rel_binned = rel_binned_num / n
    resolution = res_num / n
    wbv = wbv_num / n
    wbc = wbc_num / n
    reliability = rel_binned + wbv - 2.0 * wbc

    if uncertainty > 0.0:
        bss = (resolution - reliability) / uncertainty
    else:
        bss = 0.0

    return MurphyDecomposition(
        brier=brier,
        reliability=reliability,
        resolution=resolution,
        uncertainty=uncertainty,
        brier_skill_score=bss,
        reliability_binned=rel_binned,
        within_bin_variance=wbv,
        within_bin_covariance=wbc,
        base_rate=base_rate,
        n_events=n,
        n_bins_used=len(groups),
    )


def calibration_drift(
    events: Iterable[dict[str, object]],
    n_bins: int = 5,
) -> list[CalibrationDriftRow]:
    """Compute calibration drift across time windows and macro catalyst families.

    Each event mapping must provide:
    - `window_label` (or `release_date` YYYY-MM-DD from which `YYYY-H1` / `YYYY-H2` is derived)
    - `catalyst_family` (e.g. 'FOMC', 'CPI', 'LABOR', 'CREDIT_G19', plus an 'ALL' rollup)
    - `forecast_prob` (float in [0, 1])
    - `realized_outcome` (int 0 or 1)
    """
    records = list(events)
    if not records:
        raise ValueError("events must not be empty")

    grouped: dict[tuple[str, str], tuple[list[float], list[int]]] = {}
    windows_seen: list[str] = []
    families_seen: list[str] = []

    for rec in records:
        p = float(rec["forecast_prob"])  # type: ignore[arg-type]
        y = int(rec["realized_outcome"])  # type: ignore[arg-type]
        family = str(rec["catalyst_family"])
        if "window_label" in rec and rec["window_label"]:
            win = str(rec["window_label"])
        else:
            date_str = str(rec["release_date"])
            year = date_str[:4]
            month = int(date_str[5:7])
            half = "H1" if month <= 6 else "H2"
            win = f"{year}-{half}"

        if win not in windows_seen:
            windows_seen.append(win)
        if family not in families_seen:
            families_seen.append(family)

        for fam_key in (family, "ALL"):
            key = (win, fam_key)
            if key not in grouped:
                grouped[key] = ([], [])
            grouped[key][0].append(p)
            grouped[key][1].append(y)

    windows_sorted = sorted(windows_seen)
    families_ordered = sorted(families_seen) + ["ALL"]

    rows: list[CalibrationDriftRow] = []
    for fam in families_ordered:
        prior_brier: float | None = None
        for win in windows_sorted:
            key = (win, fam)
            if key not in grouped:
                continue
            p_list, y_list = grouped[key]
            decomp = murphy_decomposition(p_list, y_list, n_bins=n_bins)
            ll = log_loss(p_list, y_list)
            ece_val = expected_calibration_error(p_list, y_list, n_bins=n_bins)
            mean_p = sum(p_list) / len(p_list)
            freq_y = decomp.base_rate
            delta = (decomp.brier - prior_brier) if prior_brier is not None else None
            prior_brier = decomp.brier
            rows.append(
                CalibrationDriftRow(
                    window_label=win,
                    catalyst_family=fam,
                    n_events=len(p_list),
                    mean_predicted=mean_p,
                    realized_frequency=freq_y,
                    signed_bias=mean_p - freq_y,
                    brier=decomp.brier,
                    reliability=decomp.reliability,
                    resolution=decomp.resolution,
                    uncertainty=decomp.uncertainty,
                    log_loss=ll,
                    ece=ece_val,
                    brier_delta_vs_prior=delta,
                )
            )
    return rows


@dataclass(frozen=True)
class HorizonScorecard:
    """Murphy Brier decomposition and calibration metrics at a single pre-release horizon."""

    catalyst_family: str
    horizon_label: str
    horizon_days: int
    n_events: int
    mean_predicted: float
    realized_frequency: float
    signed_bias: float
    brier: float
    reliability: float
    resolution: float
    uncertainty: float
    brier_skill_score: float
    log_loss: float
    ece: float


@dataclass(frozen=True)
class PairedHorizonComparison:
    """Paired multi-horizon Brier & Murphy decomposition comparison across 30d, 7d, and 1d.

    Because all three horizons evaluate the exact same underlying binary outcomes,
    climatological uncertainty (UNC) is identical across horizons and the paired skill
    improvement satisfies:
        BSS_1d - BSS_30d == (Brier_30d - Brier_1d) / UNC
                         == ((RES_1d - RES_30d) - (REL_1d - REL_30d)) / UNC
    whenever UNC > 0.
    """

    catalyst_family: str
    n_events: int
    horizons: tuple[HorizonScorecard, ...]
    brier_30d: float
    brier_7d: float
    brier_1d: float
    bss_30d: float
    bss_7d: float
    bss_1d: float
    brier_reduction_30d_to_7d: float
    brier_reduction_7d_to_1d: float
    brier_reduction_30d_to_1d: float
    bss_gain_30d_to_7d: float
    bss_gain_7d_to_1d: float
    bss_gain_30d_to_1d: float
    rel_change_30d_to_1d: float
    res_change_30d_to_1d: float
    paired_improved_count: int
    paired_tied_count: int
    paired_worsened_count: int
    paired_win_rate_1d_vs_30d: float
    paired_t_stat_1d_vs_30d: float | None


def _parse_horizon_days(label: str) -> int:
    if label in HORIZON_DAYS_MAP:
        return HORIZON_DAYS_MAP[label]
    stripped = label.strip().lower().rstrip("d")
    if stripped.isdigit():
        return int(stripped)
    raise ValueError(f"Unsupported horizon label {label!r}; expected e.g. '30d', '7d', '1d'")


def _paired_t_stat(diffs: Sequence[float]) -> float | None:
    """Two-sided paired Student-t statistic on event-level Brier reductions (bs_30d - bs_1d)."""
    n = len(diffs)
    if n < 2:
        return None
    mean_d = sum(diffs) / n
    var_d = sum((d - mean_d) ** 2 for d in diffs) / (n - 1)
    if var_d <= 0.0:
        return None
    return mean_d / math.sqrt(var_d / n)


def paired_horizon_comparison(
    events: Iterable[dict[str, object]],
    horizons: Sequence[str] = HORIZON_ORDER,
    n_bins: int = 5,
    portfolio_n_bins: int = 10,
    family_order: Sequence[str] | None = None,
) -> list[PairedHorizonComparison]:
    """Compute paired multi-horizon Brier & Murphy comparisons per catalyst family and ALL rollup.

    Each event mapping must supply:
    - ``catalyst_family`` (str)
    - ``realized_outcome`` (binary 0/1)
    - ``horizon_forecasts`` (mapping containing all requested horizon keys, e.g. ``30d``, ``7d``, ``1d``)
    """
    records = list(events)
    if not records:
        raise ValueError("events must not be empty")
    h_tuple = tuple(horizons)
    if not {"30d", "7d", "1d"}.issubset(set(h_tuple)):
        raise ValueError("horizons must include '30d', '7d', and '1d' for paired comparison")

    by_family: dict[str, list[dict[str, object]]] = {}
    for idx, rec in enumerate(records):
        hf = rec.get("horizon_forecasts")
        if not isinstance(hf, dict):
            raise ValueError(f"Event at index {idx} missing 'horizon_forecasts' mapping")
        for h_key in h_tuple:
            if h_key not in hf:
                raise ValueError(f"Event at index {idx} missing horizon {h_key!r} in horizon_forecasts")
        fam = str(rec["catalyst_family"])
        by_family.setdefault(fam, []).append(rec)

    if family_order is not None:
        ordered_fams = [f for f in family_order if f in by_family] + [
            f for f in sorted(by_family) if f not in family_order
        ]
    else:
        ordered_fams = sorted(by_family)
    ordered_fams.append("ALL")

    results: list[PairedHorizonComparison] = []
    for fam in ordered_fams:
        fam_recs = records if fam == "ALL" else by_family[fam]
        bins_for_fam = portfolio_n_bins if fam == "ALL" else n_bins
        outcomes = [int(r["realized_outcome"]) for r in fam_recs]  # type: ignore[arg-type]

        cards: list[HorizonScorecard] = []
        by_h: dict[str, HorizonScorecard] = {}
        forecasts_by_h: dict[str, list[float]] = {}

        for h_key in h_tuple:
            probs = [float(r["horizon_forecasts"][h_key]) for r in fam_recs]  # type: ignore[index,arg-type]
            clean_p, clean_y = _validate_inputs(probs, outcomes)
            forecasts_by_h[h_key] = clean_p
            decomp = murphy_decomposition(clean_p, clean_y, n_bins=bins_for_fam)
            ll = log_loss(clean_p, clean_y)
            ece_val = expected_calibration_error(clean_p, clean_y, n_bins=bins_for_fam)
            mean_p = sum(clean_p) / len(clean_p)
            card = HorizonScorecard(
                catalyst_family=fam,
                horizon_label=h_key,
                horizon_days=_parse_horizon_days(h_key),
                n_events=len(clean_p),
                mean_predicted=mean_p,
                realized_frequency=decomp.base_rate,
                signed_bias=mean_p - decomp.base_rate,
                brier=decomp.brier,
                reliability=decomp.reliability,
                resolution=decomp.resolution,
                uncertainty=decomp.uncertainty,
                brier_skill_score=decomp.brier_skill_score,
                log_loss=ll,
                ece=ece_val,
            )
            cards.append(card)
            by_h[h_key] = card

        c30, c7, c1 = by_h["30d"], by_h["7d"], by_h["1d"]
        p30, p1 = forecasts_by_h["30d"], forecasts_by_h["1d"]
        diffs = [((a - y) ** 2) - ((b - y) ** 2) for a, b, y in zip(p30, p1, outcomes)]
        improved = sum(1 for d in diffs if d > 1e-12)
        worsened = sum(1 for d in diffs if d < -1e-12)
        tied = len(diffs) - improved - worsened

        results.append(
            PairedHorizonComparison(
                catalyst_family=fam,
                n_events=len(fam_recs),
                horizons=tuple(cards),
                brier_30d=c30.brier,
                brier_7d=c7.brier,
                brier_1d=c1.brier,
                bss_30d=c30.brier_skill_score,
                bss_7d=c7.brier_skill_score,
                bss_1d=c1.brier_skill_score,
                brier_reduction_30d_to_7d=c30.brier - c7.brier,
                brier_reduction_7d_to_1d=c7.brier - c1.brier,
                brier_reduction_30d_to_1d=c30.brier - c1.brier,
                bss_gain_30d_to_7d=c7.brier_skill_score - c30.brier_skill_score,
                bss_gain_7d_to_1d=c1.brier_skill_score - c7.brier_skill_score,
                bss_gain_30d_to_1d=c1.brier_skill_score - c30.brier_skill_score,
                rel_change_30d_to_1d=c1.reliability - c30.reliability,
                res_change_30d_to_1d=c1.resolution - c30.resolution,
                paired_improved_count=improved,
                paired_tied_count=tied,
                paired_worsened_count=worsened,
                paired_win_rate_1d_vs_30d=improved / len(fam_recs),
                paired_t_stat_1d_vs_30d=_paired_t_stat(diffs),
            )
        )
    return results
