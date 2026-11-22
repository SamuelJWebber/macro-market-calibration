"""Macro Market Calibration: Brier decomposition, ECE, Wilson CIs, and public macro catalyst scorecards."""

from __future__ import annotations

__version__ = "0.1.0"

from macro_cal.metrics import (
    CalibrationDriftRow,
    MurphyDecomposition,
    ReliabilityBin,
    brier_score,
    calibration_drift,
    expected_calibration_error,
    log_loss,
    murphy_decomposition,
    reliability_bins,
    wilson_ci,
)

__all__ = [
    "__version__",
    "CalibrationDriftRow",
    "MurphyDecomposition",
    "ReliabilityBin",
    "brier_score",
    "calibration_drift",
    "expected_calibration_error",
    "log_loss",
    "murphy_decomposition",
    "reliability_bins",
    "wilson_ci",
]
