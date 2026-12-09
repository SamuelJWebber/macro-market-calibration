"""Pipeline for loading, validating, and scoring macro forecast-vs-realized event records.

Bridges `market-calibration-atlas` and `credit-card-data`:
- Validates provenance fields, publisher attributions, and evidence tiers
  (`fixture-proven`, `seen on the data`, `seen live`).
- Refuses any record attempting to redistribute raw unlicensed third-party parquet feeds.
- Computes overall and per-catalyst-family Murphy Brier scorecards, reliability bins,
  Wilson 95% confidence intervals, ECE, Log-Loss, and time-window calibration drift.
- Tracks upcoming macro release schedules across FOMC, CPI, Jobs (BLS Employment Situation),
  BEA Personal Income & Outlays (PIO), and Federal Reserve G.19 Consumer Credit.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

from macro_cal.fred import DEFAULT_CORE_SERIES, verify_fred_series
from macro_cal.metrics import (
    HORIZON_ORDER,
    CalibrationDriftRow,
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
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FIXTURE_PATH = REPO_ROOT / "data" / "fixtures" / "macro_events_benchmark.json"
DEFAULT_OUTPUT_HTML = REPO_ROOT / "docs" / "index.html"
DEFAULT_SUMMARY_JSON = REPO_ROOT / "docs" / "summary.json"

ALLOWED_CATALYST_FAMILIES = ("FOMC", "CPI", "LABOR", "CREDIT_G19")
ALLOWED_EVIDENCE_TIERS = ("fixture-proven", "seen on the data", "seen live")

CATALYST_METADATA: dict[str, dict[str, str]] = {
    "FOMC": {
        "display_name": "FOMC Rate Decisions",
        "short_label": "FOMC",
        "publisher": "Board of Governors of the Federal Reserve System",
        "primary_release": "FOMC Statement & Implementation Note (H.15 / DFEDTARU)",
        "fred_series": "DFEDTARU, DFEDTARL, EFFR",
        "cadence": "8 scheduled meetings per year",
        "bridge_note": "Target federal funds rate upper-bound hold/cut/hike binary threshold contracts.",
    },
    "CPI": {
        "display_name": "Core CPI Inflation Surprises",
        "short_label": "Core CPI",
        "publisher": "U.S. Bureau of Labor Statistics (credited directly; redistributed via FRED)",
        "primary_release": "BLS Consumer Price Index News Release (CPILFESL / CPIAUCSL)",
        "fred_series": "CPILFESL, CPIAUCSL",
        "cadence": "Monthly (~10th–15th of month, 08:30 ET)",
        "bridge_note": "Core CPI All Items Less Food & Energy YoY and MoM consensus threshold events.",
    },
    "LABOR": {
        "display_name": "Labor Market & Unemployment Ticks",
        "short_label": "Labor (U-3 / NFP)",
        "publisher": "U.S. Bureau of Labor Statistics (credited directly; redistributed via FRED)",
        "primary_release": "BLS Employment Situation Summary (UNRATE / PAYEMS)",
        "fred_series": "UNRATE, PAYEMS",
        "cadence": "Monthly (first Friday, 08:30 ET)",
        "bridge_note": "Civilian unemployment rate (U-3) threshold ticks and nonfarm payroll expansion benchmarks.",
    },
    "CREDIT_G19": {
        "display_name": "Fed G.19 Revolving Credit & Card Stress",
        "short_label": "Consumer Credit (G.19)",
        "publisher": "Board of Governors of the Federal Reserve System / FFIEC Call Reports",
        "primary_release": "Federal Reserve G.19 Consumer Credit & Commercial Bank Charge-Off Releases",
        "fred_series": "REVOLSL, CORCCACBS, DRCCLACBS",
        "cadence": "Monthly (G.19, 5th business day of 2nd month) & Quarterly (Call Reports)",
        "bridge_note": "Bridges credit-card-data: revolving consumer credit SAAR growth and bank card net charge-off thresholds.",
    },
}

PUBLISHER_NOTICES: list[dict[str, str]] = [
    {
        "source_id": "fred_api",
        "title": "FRED® API Attribution & Non-Endorsement Notice",
        "text": (
            "This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank "
            "of St. Louis. Series redistributed by FRED (such as Bureau of Labor Statistics CPI/Employment "
            "and Bureau of Economic Analysis Personal Income & Outlays) are credited directly to their "
            "originating statistical agencies in accordance with FRED® API Terms of Use."
        ),
        "url": "https://fred.stlouisfed.org/docs/api/terms_of_use.html",
    },
    {
        "source_id": "kalshi_redistribution_guard",
        "title": "Third-Party Prediction Market Data Hygiene Policy",
        "text": (
            "In accordance with market-calibration-atlas R2-7 governance rules, no raw Kalshi parquet price files "
            "(downloads/forward-kalshi-*.parquet) or unlicensed third-party order-book dumps are stored or "
            "redistributed in this public repository. All benchmark probability records carry explicit "
            "evidence-tier tags (fixture-proven, seen on the data, or seen live). The forecast probabilities are "
            "illustrative hand-entered values, not market prices."
        ),
        "url": "https://samueljwebber.github.io/market-calibration-atlas/",
    },
    {
        "source_id": "federal_releases",
        "title": "Federal Reserve Board, BLS & BEA Public Statistical Releases",
        "text": (
            "Realized macro outcomes are meant to trace to official U.S. government statistical publications: Federal Reserve "
            "Board FOMC Implementation Notes and G.19 Consumer Credit (12 C.F.R. public release), U.S. Bureau of "
            "Labor Statistics (CPI and Employment Situation), and U.S. Bureau of Economic Analysis (Personal "
            "Income and Outlays / PCE). Each event's value_check field says whether its realized value was checked "
            "against a public release (checked) or not (unverified); unverified values are not claimed as sourced."
        ),
        "url": "https://samueljwebber.github.io/credit-card-data/",
    },
]

REQUIRED_EVENT_FIELDS = (
    "event_id",
    "catalyst_family",
    "title",
    "reference_period",
    "release_date",
    "horizon_days",
    "forecast_prob",
    "realized_outcome",
    "realized_value",
    "threshold_rule",
    "fred_series_id",
    "publisher",
    "source_release",
    "evidence_tier",
    "forecast_source",
    "value_check",
)

VALUE_CHECK_STATUSES = ("checked", "unverified")


@dataclass(frozen=True)
class MacroEventRecord:
    """Validated macro catalyst forecast-vs-realized event record."""

    event_id: str
    catalyst_family: str
    title: str
    reference_period: str
    release_date: str
    horizon_days: int
    forecast_prob: float
    realized_outcome: int
    realized_value: str
    threshold_rule: str
    fred_series_id: str
    publisher: str
    source_release: str
    evidence_tier: str
    window_label: str
    horizon_forecasts: dict[str, float] | None = None
    forecast_source: str = ""
    value_check: dict[str, Any] | None = None

    @property
    def brier_contribution(self) -> float:
        return (self.forecast_prob - self.realized_outcome) ** 2

    @property
    def signed_error(self) -> float:
        return self.forecast_prob - self.realized_outcome


@dataclass(frozen=True)
class CatalystScorecard:
    """Per-catalyst-family calibration scorecard."""

    catalyst_family: str
    display_name: str
    publisher: str
    fred_series: str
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
    evidence_tier_counts: dict[str, int]


@dataclass(frozen=True)
class UpcomingCatalyst:
    """Scheduled upcoming macro release entry for calendar tracking."""

    release_id: str
    catalyst_type: str
    release_name: str
    reference_period: str
    scheduled_date: str
    scheduled_time_et: str
    publisher: str
    fred_series: str
    consensus_focus: str
    evidence_tier: str
    days_until_release: int


@dataclass(frozen=True)
class CalibrationReport:
    """Complete pipeline report ready for JSON export and static HTML dashboard rendering."""

    dataset_name: str
    as_of_date: str
    default_evidence_tier: str
    n_events: int
    overall_decomposition: MurphyDecomposition
    overall_log_loss: float
    overall_ece: float
    overall_mean_predicted: float
    overall_realized_frequency: float
    reliability_bins: list[ReliabilityBin]
    exact_level_bins: list[ReliabilityBin]
    catalyst_scorecards: list[CatalystScorecard]
    drift_rows: list[CalibrationDriftRow]
    upcoming_calendar: list[UpcomingCatalyst]
    events: list[MacroEventRecord]
    notices: list[dict[str, str]]
    horizon_comparisons: list[PairedHorizonComparison] = field(default_factory=list)
    forecast_provenance: str = ""


def _derive_window_label(release_date: str) -> str:
    parsed = dt.date.fromisoformat(release_date)
    half = "H1" if parsed.month <= 6 else "H2"
    return f"{parsed.year}-{half}"


def validate_event_record(raw: dict[str, Any], index: int = 0) -> MacroEventRecord:
    """Validate all required fields, value domains, and provenance rules on an event record."""
    missing = [f for f in REQUIRED_EVENT_FIELDS if f not in raw or raw[f] in (None, "")]
    if missing:
        raise ValueError(f"Event at index {index} missing required fields: {missing}")

    event_id = str(raw["event_id"]).strip()
    family = str(raw["catalyst_family"]).strip()
    if family not in ALLOWED_CATALYST_FAMILIES:
        raise ValueError(
            f"Event {event_id}: catalyst_family {family!r} not in {ALLOWED_CATALYST_FAMILIES}"
        )

    evidence_tier = str(raw["evidence_tier"]).strip()
    if evidence_tier not in ALLOWED_EVIDENCE_TIERS:
        raise ValueError(
            f"Event {event_id}: evidence_tier {evidence_tier!r} not in {ALLOWED_EVIDENCE_TIERS}"
        )

    release_date = str(raw["release_date"]).strip()
    try:
        dt.date.fromisoformat(release_date)
    except ValueError as exc:
        raise ValueError(
            f"Event {event_id}: release_date {release_date!r} must be YYYY-MM-DD"
        ) from exc

    horizon_days = int(raw["horizon_days"])
    if horizon_days < 0 or horizon_days > 365:
        raise ValueError(f"Event {event_id}: horizon_days must be in [0, 365], got {horizon_days}")

    forecast_prob = float(raw["forecast_prob"])
    if forecast_prob < 0.0 or forecast_prob > 1.0:
        raise ValueError(
            f"Event {event_id}: forecast_prob must be in [0.0, 1.0], got {forecast_prob}"
        )

    outcome_raw = raw["realized_outcome"]
    if outcome_raw not in (0, 1, False, True):
        raise ValueError(
            f"Event {event_id}: realized_outcome must be binary 0 or 1, got {outcome_raw!r}"
        )
    realized_outcome = int(outcome_raw)

    publisher = str(raw["publisher"]).strip()
    # Enforce credit-card-data attribution rule: BLS series must credit BLS, not the Fed
    if family in ("CPI", "LABOR") and "Bureau of Labor Statistics" not in publisher and "BLS" not in publisher:
        raise ValueError(
            f"Event {event_id}: {family} series must credit the U.S. Bureau of Labor Statistics as publisher, got {publisher!r}"
        )

    source_release = str(raw["source_release"]).strip()
    if "forward-kalshi-" in source_release.lower() or ".parquet" in source_release.lower():
        raise ValueError(
            f"Event {event_id}: raw Kalshi parquet redistribution is prohibited by repository hygiene policy"
        )

    forecast_source = str(raw["forecast_source"]).strip()
    if not forecast_source:
        raise ValueError(f"Event {event_id}: forecast_source must be non-empty")
    value_check = raw["value_check"]
    if not isinstance(value_check, dict) or value_check.get("status") not in VALUE_CHECK_STATUSES:
        raise ValueError(
            f"Event {event_id}: value_check must be an object with status in {VALUE_CHECK_STATUSES}"
        )
    if value_check["status"] == "checked" and not (value_check.get("source") and value_check.get("vintage")):
        raise ValueError(f"Event {event_id}: a checked value_check must cite a source and vintage")

    window_label = str(raw.get("window_label") or _derive_window_label(release_date))

    horizon_forecasts: dict[str, float] | None = None
    if "horizon_forecasts" in raw and raw["horizon_forecasts"] is not None:
        raw_hf = raw["horizon_forecasts"]
        if not isinstance(raw_hf, dict):
            raise ValueError(f"Event {event_id}: horizon_forecasts must be a JSON object mapping")
        cleaned_hf: dict[str, float] = {}
        for h_key in HORIZON_ORDER:
            if h_key not in raw_hf:
                raise ValueError(
                    f"Event {event_id}: horizon_forecasts missing required horizon {h_key!r}"
                )
        for h_key, h_val in raw_hf.items():
            hp = float(h_val)
            if hp < 0.0 or hp > 1.0:
                raise ValueError(
                    f"Event {event_id}: horizon_forecasts[{h_key!r}] must be in [0.0, 1.0], got {hp}"
                )
            cleaned_hf[str(h_key)] = hp
        if horizon_days == 7 and abs(cleaned_hf["7d"] - forecast_prob) > 1e-12:
            raise ValueError(
                f"Event {event_id}: horizon_forecasts['7d'] ({cleaned_hf['7d']}) must match forecast_prob ({forecast_prob})"
            )
        horizon_forecasts = cleaned_hf

    return MacroEventRecord(
        event_id=event_id,
        catalyst_family=family,
        title=str(raw["title"]).strip(),
        reference_period=str(raw["reference_period"]).strip(),
        release_date=release_date,
        horizon_days=horizon_days,
        forecast_prob=forecast_prob,
        realized_outcome=realized_outcome,
        realized_value=str(raw["realized_value"]).strip(),
        threshold_rule=str(raw["threshold_rule"]).strip(),
        fred_series_id=str(raw["fred_series_id"]).strip(),
        publisher=publisher,
        source_release=source_release,
        evidence_tier=evidence_tier,
        window_label=window_label,
        horizon_forecasts=horizon_forecasts,
        forecast_source=forecast_source,
        value_check=dict(value_check),
    )


def build_upcoming_calendar(as_of: dt.date | None = None) -> list[UpcomingCatalyst]:
    """Return the upcoming macro catalyst schedule across FOMC, CPI, Jobs, BEA PIO, and Fed G.19.

    Dates are anchored relative to `as_of` (defaults to the benchmark snapshot date 2026-11-22)
    so deterministic tests and static builds render consistent countdowns.
    """
    ref_date = as_of or dt.date(2026, 11, 22)
    raw_schedule = [
        {
            "release_id": "CAL-BEA-PIO-2026-11",
            "catalyst_type": "BEA PIO",
            "release_name": "BEA Personal Income & Outlays (Oct 2026 PCE & Personal Saving Rate)",
            "reference_period": "2026-10",
            "scheduled_date": "2026-11-25",
            "scheduled_time_et": "08:30 ET",
            "publisher": "U.S. Bureau of Economic Analysis (BEA)",
            "fred_series": "PCEPILFE, PCEPI, PSAVERT, DSPIC96",
            "consensus_focus": "Core PCE Price Index YoY <= 2.70% & household interest payments trajectory",
            "evidence_tier": "fixture-proven",
        },
        {
            "release_id": "CAL-LABOR-2026-12",
            "catalyst_type": "Jobs",
            "release_name": "BLS Employment Situation (Nov 2026 Nonfarm Payrolls & U-3 Unemployment)",
            "reference_period": "2026-11",
            "scheduled_date": "2026-12-04",
            "scheduled_time_et": "08:30 ET",
            "publisher": "U.S. Bureau of Labor Statistics (BLS)",
            "fred_series": "UNRATE, PAYEMS, CES0500000003",
            "consensus_focus": "Civilian unemployment rate (U-3) <= 4.2% & headline payroll additions >= 150k",
            "evidence_tier": "fixture-proven",
        },
        {
            "release_id": "CAL-G19-2026-12",
            "catalyst_type": "Fed G.19",
            "release_name": "Federal Reserve G.19 Consumer Credit (Oct 2026 Revolving & Nonrevolving)",
            "reference_period": "2026-10",
            "scheduled_date": "2026-12-07",
            "scheduled_time_et": "15:00 ET",
            "publisher": "Board of Governors of the Federal Reserve System",
            "fred_series": "REVOLSL, TOTALSL, TERMCBCCALLNS",
            "consensus_focus": "Revolving consumer credit annualized growth (SAAR) >= 4.0% & card APR spread",
            "evidence_tier": "fixture-proven",
        },
        {
            "release_id": "CAL-CPI-2026-12",
            "catalyst_type": "CPI",
            "release_name": "BLS Consumer Price Index (Nov 2026 Core CPI & Headline CPI-U)",
            "reference_period": "2026-11",
            "scheduled_date": "2026-12-10",
            "scheduled_time_et": "08:30 ET",
            "publisher": "U.S. Bureau of Labor Statistics (BLS)",
            "fred_series": "CPILFESL, CPIAUCSL",
            "consensus_focus": "Core CPI MoM <= 0.25% (3.2% YoY threshold) ahead of December FOMC",
            "evidence_tier": "fixture-proven",
        },
        {
            "release_id": "CAL-FOMC-2026-12",
            "catalyst_type": "FOMC",
            "release_name": "FOMC Rate Decision & Summary of Economic Projections (Dec 2026 Meeting)",
            "reference_period": "2026-Q4",
            "scheduled_date": "2026-12-16",
            "scheduled_time_et": "14:00 ET",
            "publisher": "Board of Governors of the Federal Reserve System",
            "fred_series": "DFEDTARU, DFEDTARL, EFFR",
            "consensus_focus": "25 bps target range reduction vs hold at December FOMC policy meeting",
            "evidence_tier": "fixture-proven",
        },
        {
            "release_id": "CAL-BEA-PIO-2026-12",
            "catalyst_type": "BEA PIO",
            "release_name": "BEA Personal Income & Outlays (Nov 2026 Core PCE Deflator & Card Spend Context)",
            "reference_period": "2026-11",
            "scheduled_date": "2026-12-23",
            "scheduled_time_et": "08:30 ET",
            "publisher": "U.S. Bureau of Economic Analysis (BEA)",
            "fred_series": "PCEPILFE, PCE, A068RC1",
            "consensus_focus": "Core PCE MoM <= 0.20% & personal interest payments share of DPI",
            "evidence_tier": "fixture-proven",
        },
        {
            "release_id": "CAL-G19-2027-01",
            "catalyst_type": "Fed G.19",
            "release_name": "Federal Reserve G.19 Consumer Credit (Nov 2026 Holiday Revolving Balances)",
            "reference_period": "2026-11",
            "scheduled_date": "2027-01-08",
            "scheduled_time_et": "15:00 ET",
            "publisher": "Board of Governors of the Federal Reserve System",
            "fred_series": "REVOLSL, CORCCACBS, DRCCLACBS",
            "consensus_focus": "Q4 holiday revolving balance expansion & commercial bank card delinquency check",
            "evidence_tier": "fixture-proven",
        },
    ]

    calendar: list[UpcomingCatalyst] = []
    for item in raw_schedule:
        sched_date = dt.date.fromisoformat(item["scheduled_date"])
        days_until = (sched_date - ref_date).days
        calendar.append(
            UpcomingCatalyst(
                release_id=item["release_id"],
                catalyst_type=item["catalyst_type"],
                release_name=item["release_name"],
                reference_period=item["reference_period"],
                scheduled_date=item["scheduled_date"],
                scheduled_time_et=item["scheduled_time_et"],
                publisher=item["publisher"],
                fred_series=item["fred_series"],
                consensus_focus=item["consensus_focus"],
                evidence_tier=item["evidence_tier"],
                days_until_release=days_until,
            )
        )
    return calendar


def _exact_probability_bins(
    forecasts: Sequence[float],
    outcomes: Sequence[int],
) -> list[ReliabilityBin]:
    """Group events by exact quoted probability (no 10-point bands), matching Market Calibration Atlas."""
    from macro_cal.metrics import wilson_ci

    grouped: dict[float, list[int]] = {}
    for p, y in zip(forecasts, outcomes):
        key = round(p, 4)
        grouped.setdefault(key, []).append(y)

    result: list[ReliabilityBin] = []
    for idx, p_val in enumerate(sorted(grouped.keys())):
        ys = grouped[p_val]
        cnt = len(ys)
        pos = sum(ys)
        freq = pos / cnt
        w_low, w_high = wilson_ci(pos, cnt)
        result.append(
            ReliabilityBin(
                bin_index=idx,
                lower_bound=p_val,
                upper_bound=p_val,
                count=cnt,
                positives=pos,
                mean_predicted=p_val,
                realized_frequency=freq,
                wilson_lower=w_low,
                wilson_upper=w_high,
                abs_calibration_gap=abs(p_val - freq),
            )
        )
    return result


def load_benchmark_events(fixture_path: Path = DEFAULT_FIXTURE_PATH) -> tuple[dict[str, Any], list[MacroEventRecord]]:
    """Load and validate the macro events JSON dataset."""
    payload = json.loads(fixture_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or "events" not in payload:
        raise ValueError(f"Fixture at {fixture_path} must be a JSON object with an 'events' list")

    raw_events = payload["events"]
    if not isinstance(raw_events, list) or len(raw_events) == 0:
        raise ValueError("Fixture 'events' list must be non-empty")

    seen_ids: set[str] = set()
    validated: list[MacroEventRecord] = []
    for idx, raw in enumerate(raw_events):
        rec = validate_event_record(raw, index=idx)
        if rec.event_id in seen_ids:
            raise ValueError(f"Duplicate event_id {rec.event_id!r} at index {idx}")
        seen_ids.add(rec.event_id)
        validated.append(rec)

    return payload, validated


def run_pipeline(
    fixture_path: Path = DEFAULT_FIXTURE_PATH,
    n_bins: int = 10,
    as_of: dt.date | None = None,
) -> CalibrationReport:
    """Run the full validation and calibration scoring pipeline on the macro event dataset."""
    payload, events = load_benchmark_events(fixture_path)
    as_of_date = str(payload.get("as_of_date") or (as_of or dt.date(2026, 11, 22)).isoformat())
    ref_date = as_of or dt.date.fromisoformat(as_of_date)

    all_p = [e.forecast_prob for e in events]
    all_y = [e.realized_outcome for e in events]

    overall_decomp = murphy_decomposition(all_p, all_y, n_bins=n_bins)
    overall_ll = log_loss(all_p, all_y)
    overall_ece = expected_calibration_error(all_p, all_y, n_bins=n_bins)
    bins = reliability_bins(all_p, all_y, n_bins=n_bins)
    exact_bins = _exact_probability_bins(all_p, all_y)

    scorecards: list[CatalystScorecard] = []
    for family in ALLOWED_CATALYST_FAMILIES:
        fam_events = [e for e in events if e.catalyst_family == family]
        if not fam_events:
            continue
        fp = [e.forecast_prob for e in fam_events]
        fy = [e.realized_outcome for e in fam_events]
        f_decomp = murphy_decomposition(fp, fy, n_bins=min(5, n_bins))
        f_ll = log_loss(fp, fy)
        f_ece = expected_calibration_error(fp, fy, n_bins=min(5, n_bins))
        mean_p = sum(fp) / len(fp)
        freq_y = f_decomp.base_rate

        tier_counts: dict[str, int] = {}
        for e in fam_events:
            tier_counts[e.evidence_tier] = tier_counts.get(e.evidence_tier, 0) + 1

        meta = CATALYST_METADATA[family]
        scorecards.append(
            CatalystScorecard(
                catalyst_family=family,
                display_name=meta["display_name"],
                publisher=meta["publisher"],
                fred_series=meta["fred_series"],
                n_events=len(fam_events),
                mean_predicted=mean_p,
                realized_frequency=freq_y,
                signed_bias=mean_p - freq_y,
                brier=f_decomp.brier,
                reliability=f_decomp.reliability,
                resolution=f_decomp.resolution,
                uncertainty=f_decomp.uncertainty,
                brier_skill_score=f_decomp.brier_skill_score,
                log_loss=f_ll,
                ece=f_ece,
                evidence_tier_counts=tier_counts,
            )
        )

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
    drift_rows = calibration_drift(drift_input, n_bins=5)

    horizon_comparisons: list[PairedHorizonComparison] = []
    if all(e.horizon_forecasts is not None for e in events):
        horizon_input = [
            {
                "catalyst_family": e.catalyst_family,
                "realized_outcome": e.realized_outcome,
                "horizon_forecasts": e.horizon_forecasts,
            }
            for e in events
        ]
        horizon_comparisons = paired_horizon_comparison(
            horizon_input,
            horizons=HORIZON_ORDER,
            n_bins=min(5, n_bins),
            portfolio_n_bins=n_bins,
            family_order=ALLOWED_CATALYST_FAMILIES,
        )

    upcoming = build_upcoming_calendar(as_of=ref_date)
    if "upcoming_releases" in payload and isinstance(payload["upcoming_releases"], list):
        custom_upcoming: list[UpcomingCatalyst] = []
        for item in payload["upcoming_releases"]:
            s_date = dt.date.fromisoformat(str(item["scheduled_date"]))
            custom_upcoming.append(
                UpcomingCatalyst(
                    release_id=str(item["release_id"]),
                    catalyst_type=str(item["catalyst_type"]),
                    release_name=str(item["release_name"]),
                    reference_period=str(item["reference_period"]),
                    scheduled_date=str(item["scheduled_date"]),
                    scheduled_time_et=str(item.get("scheduled_time_et", "08:30 ET")),
                    publisher=str(item["publisher"]),
                    fred_series=str(item["fred_series"]),
                    consensus_focus=str(item["consensus_focus"]),
                    evidence_tier=str(item.get("evidence_tier", "fixture-proven")),
                    days_until_release=(s_date - ref_date).days,
                )
            )
        if custom_upcoming:
            upcoming = custom_upcoming

    return CalibrationReport(
        dataset_name=str(payload.get("dataset_name", "US Macro Catalyst Calibration Benchmark")),
        as_of_date=as_of_date,
        default_evidence_tier=str(payload.get("default_evidence_tier", "fixture-proven")),
        forecast_provenance=str(payload.get("forecast_provenance", "")),
        n_events=len(events),
        overall_decomposition=overall_decomp,
        overall_log_loss=overall_ll,
        overall_ece=overall_ece,
        overall_mean_predicted=sum(all_p) / len(all_p),
        overall_realized_frequency=overall_decomp.base_rate,
        reliability_bins=bins,
        exact_level_bins=exact_bins,
        catalyst_scorecards=scorecards,
        drift_rows=drift_rows,
        upcoming_calendar=upcoming,
        events=events,
        notices=PUBLISHER_NOTICES,
        horizon_comparisons=horizon_comparisons,
    )


def export_summary_json(report: CalibrationReport, output_path: Path = DEFAULT_SUMMARY_JSON) -> Path:
    """Write machine-readable summary JSON for reproducibility and data download."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "dataset_name": report.dataset_name,
        "as_of_date": report.as_of_date,
        "default_evidence_tier": report.default_evidence_tier,
        "forecast_provenance": report.forecast_provenance,
        "n_events": report.n_events,
        "overall": {
            **asdict(report.overall_decomposition),
            "log_loss": report.overall_log_loss,
            "ece": report.overall_ece,
            "mean_predicted": report.overall_mean_predicted,
            "realized_frequency": report.overall_realized_frequency,
        },
        "catalyst_scorecards": [asdict(s) for s in report.catalyst_scorecards],
        "horizon_comparisons": [asdict(c) for c in report.horizon_comparisons],
        "reliability_bins": [asdict(b) for b in report.reliability_bins],
        "exact_level_bins": [asdict(b) for b in report.exact_level_bins],
        "calibration_drift": [asdict(d) for d in report.drift_rows],
        "upcoming_calendar": [asdict(u) for u in report.upcoming_calendar],
        "notices": report.notices,
    }
    with output_path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(payload, indent=2) + "\n")
    return output_path


def _cmd_build(argv: Sequence[str]) -> int:
    from macro_cal.render import render_dashboard

    parser = argparse.ArgumentParser(
        prog="macro-cal",
        description=(
            "Validate macro catalyst forecast fixtures, compute Murphy Brier decomposition "
            "& multi-horizon comparisons, and render docs/index.html. "
            "Run `macro-cal fetch-fred --help` for optional key-aware FRED release verification."
        ),
    )
    parser.add_argument(
        "--fixture",
        type=Path,
        default=DEFAULT_FIXTURE_PATH,
        help="Path to macro_events_benchmark.json fixture",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_HTML,
        help="Destination path for static HTML dashboard (default: docs/index.html)",
    )
    parser.add_argument(
        "--summary-json",
        type=Path,
        default=DEFAULT_SUMMARY_JSON,
        help="Destination path for summary JSON artifact (default: docs/summary.json)",
    )
    parser.add_argument(
        "--bins",
        type=int,
        default=10,
        help="Number of probability bins for reliability diagram (default: 10)",
    )
    args = parser.parse_args(argv)

    report = run_pipeline(fixture_path=args.fixture, n_bins=args.bins)
    export_summary_json(report, output_path=args.summary_json)
    render_dashboard(report, output_path=args.output)
    oil_note = _build_oil_page(report, args.output.parent)
    horizon_suffix = ""
    if report.horizon_comparisons:
        all_h = next((c for c in report.horizon_comparisons if c.catalyst_family == "ALL"), None)
        if all_h is not None:
            horizon_suffix = (
                f" | Paired ΔBSS(1d-30d)={all_h.bss_gain_30d_to_1d:+.1%}"
                f" (30d={all_h.brier_30d:.4f} -> 1d={all_h.brier_1d:.4f})"
            )
    print(
        f"macro-cal: scored {report.n_events} macro catalyst events | "
        f"Brier={report.overall_decomposition.brier:.4f} "
        f"(REL={report.overall_decomposition.reliability:.4f}, "
        f"RES={report.overall_decomposition.resolution:.4f}, "
        f"UNC={report.overall_decomposition.uncertainty:.4f}) | "
        f"ECE={report.overall_ece:.4f}{horizon_suffix} -> {args.output.name}"
    )
    if oil_note:
        print(oil_note)
    return 0


def _build_oil_page(report: CalibrationReport, out_dir: Path) -> str:
    """Score the oil study and the FOMC limit case from the committed data files; write oil.html and oil_summary.json."""
    from macro_cal.oil import fomc_surprise_count, run_oil_study
    from macro_cal.render_oil import render_oil_page

    study = run_oil_study()
    fomc = fomc_surprise_count()
    fomc_brier = next((s.brier for s in report.catalyst_scorecards if s.catalyst_family == "FOMC"), None)
    render_oil_page(study, fomc, out_dir / "oil.html", fomc_brier_7d=fomc_brier)
    with (out_dir / "oil_summary.json").open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"oil_study": study, "fomc_limit_case": fomc}, indent=2) + "\n")
    if not study:
        return "macro-cal: oil data files absent, oil.html written without scores"
    f3 = next(r for r in study["futures_vs_steo"] if r["h"] == 3)
    return (
        f"macro-cal: oil study ({study['evidence_tier']}) | {study['n_vintages']} STEO vintages | "
        f"futures/STEO MSFE at 3 months = {f3['usd']['ratio']:.3f} (DM p={f3['usd']['dm_p']:.3f}, n={f3['n']}) -> oil.html"
    )


def _cmd_fetch_fred(
    argv: Sequence[str],
    *,
    opener: Callable[..., Any] | None = None,
) -> int:
    parser = argparse.ArgumentParser(
        prog="macro-cal fetch-fred",
        description=(
            "Verify core macro FRED series (DFEDTARU, CPILFESL, UNRATE, REVOLSL) "
            "using FRED_API_KEY from the environment, or inspect offline with --dry-run."
        ),
    )
    parser.add_argument(
        "--series",
        nargs="+",
        default=list(DEFAULT_CORE_SERIES),
        help="FRED series IDs to verify (default: DFEDTARU CPILFESL UNRATE REVOLSL).",
    )
    parser.add_argument(
        "--fixture",
        type=Path,
        default=DEFAULT_FIXTURE_PATH,
        help="Benchmark fixture JSON for cross-referencing event IDs.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=24,
        help="Maximum observations to request per series (default: 24).",
    )
    parser.add_argument(
        "--observation-start",
        default=None,
        help="Optional YYYY-MM-DD start date filter.",
    )
    parser.add_argument(
        "--observation-end",
        default=None,
        help="Optional YYYY-MM-DD end date filter.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate series and print redacted FRED request URLs without any HTTP call.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit machine-readable JSON verification report.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional destination path to save the redacted JSON verification report.",
    )
    args = parser.parse_args(argv)

    fixture_events: list[MacroEventRecord] = []
    if args.fixture and args.fixture.is_file():
        _, fixture_events = load_benchmark_events(args.fixture)

    try:
        report = verify_fred_series(
            args.series,
            fixture_events=fixture_events,
            dry_run=args.dry_run,
            limit=args.limit,
            observation_start=args.observation_start,
            observation_end=args.observation_end,
            opener=opener,
        )
    except ValueError as exc:
        print(f"macro-cal fetch-fred ERROR: {exc}", file=sys.stderr)
        return 1

    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(report, indent=2) + "\n")

    if args.as_json:
        print(json.dumps(report, indent=2))
        return 0

    print(
        f"macro-cal fetch-fred ({report['mode']}) | "
        f"FRED_API_KEY configured: {'yes' if report['api_key_configured'] else 'no'}"
    )
    for item in report["series"]:
        latest_txt = (
            f"latest {item['latest_observation_date']} = {item['latest_value']}"
            if item["latest_observation_date"] is not None
            else "no live fetch (dry-run)"
        )
        print(
            f"  {item['series_id']:8s} [{item['catalyst_family']:10s}] "
            f"status={item['status']} ({item['evidence_tier']}) | "
            f"publisher={item['originating_publisher']} | {latest_txt}"
        )
        if args.dry_run:
            print(f"    url={item['request_url_redacted']}")
    print(f"Notice: {report['fred_notice']}")
    return 0


def main(
    argv: Sequence[str] | None = None,
    *,
    fred_opener: Callable[..., Any] | None = None,
) -> int:
    """CLI entry point for building docs/index.html or running `macro-cal fetch-fred`."""
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] == "fetch-fred":
        return _cmd_fetch_fred(raw_argv[1:], opener=fred_opener)
    if raw_argv and raw_argv[0] == "build":
        return _cmd_build(raw_argv[1:])
    return _cmd_build(raw_argv)


if __name__ == "__main__":
    raise SystemExit(main())
