"""Macro Market Calibration: Brier decomposition, multi-horizon decay, ECE, Wilson CIs, and FRED verification."""

from __future__ import annotations

__version__ = "0.2.0"

from macro_cal.metrics import (
    HORIZON_ORDER,
    CalibrationDriftRow,
    HorizonScorecard,
    MurphyDecomposition,
    PairedHorizonComparison,
    ReliabilityBin,
    brier_score,
    calibration_drift,
    expected_calibration_error,
    log_loss,
    murphy_decomposition,
    paired_horizon_comparison,
    reliability_bins,
    wilson_ci,
)

__all__ = [
    "__version__",
    "HORIZON_ORDER",
    "CalibrationDriftRow",
    "HorizonScorecard",
    "MurphyDecomposition",
    "PairedHorizonComparison",
    "ReliabilityBin",
    "brier_score",
    "calibration_drift",
    "expected_calibration_error",
    "log_loss",
    "murphy_decomposition",
    "paired_horizon_comparison",
    "reliability_bins",
    "wilson_ci",
]
