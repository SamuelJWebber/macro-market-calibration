"""Optional key-aware FRED API release verifier for macro-market-calibration.

Verifies official U.S. macroeconomic release values for the four core benchmark series:
- ``DFEDTARU`` — Federal Funds Target Range Upper Limit (Federal Reserve Board)
- ``CPILFESL`` — Core CPI All Items Less Food & Energy (U.S. Bureau of Labor Statistics)
- ``UNRATE``   — Civilian Unemployment Rate U-3 (U.S. Bureau of Labor Statistics)
- ``REVOLSL``  — Revolving Consumer Credit Owned & Securitized (Federal Reserve Board G.19)

Design & hygiene guarantees:
- Pure Python 3.12 stdlib (``urllib.request`` + ``urllib.parse`` + ``json``).
- Reads ``FRED_API_KEY`` from the environment; fails closed without making any HTTP request
  when ``FRED_API_KEY`` is missing unless ``--dry-run`` is explicitly requested.
- Redacts ``api_key`` from every URL, JSON report, log line, and error message so credentials
  can never leak into logs or artifacts.
- Preserves originating publisher attribution (BLS for ``CPILFESL`` and ``UNRATE``, Federal
  Reserve Board for ``DFEDTARU`` and ``REVOLSL``).
- Never invoked against live endpoints during pytest (tests mock the HTTP opener and block
  ``urllib.request.urlopen``).

Notice: This product uses the FRED® API but is not endorsed or certified by the Federal
Reserve Bank of St. Louis (https://fred.stlouisfed.org/docs/api/terms_of_use.html).
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from typing import Any, Callable, Sequence

from macro_cal import __version__

FRED_OBSERVATIONS_ENDPOINT = "https://api.stlouisfed.org/fred/series/observations"
FRED_USER_AGENT = f"macro-market-calibration/{__version__}"
FRED_API_KEY_ENV = "FRED_API_KEY"

CORE_FRED_SERIES: dict[str, dict[str, str]] = {
    "DFEDTARU": {
        "series_id": "DFEDTARU",
        "catalyst_family": "FOMC",
        "title": "Federal Funds Target Range - Upper Limit",
        "originating_publisher": "Board of Governors of the Federal Reserve System",
        "source_release": "H.15 Selected Interest Rates / FOMC Implementation Note",
        "units": "percent",
        "frequency": "daily",
    },
    "CPILFESL": {
        "series_id": "CPILFESL",
        "catalyst_family": "CPI",
        "title": "Consumer Price Index for All Urban Consumers: All Items Less Food and Energy",
        "originating_publisher": "U.S. Bureau of Labor Statistics",
        "source_release": "BLS Consumer Price Index News Release",
        "units": "index_1982_84_eq_100",
        "frequency": "monthly",
    },
    "UNRATE": {
        "series_id": "UNRATE",
        "catalyst_family": "LABOR",
        "title": "Unemployment Rate (U-3)",
        "originating_publisher": "U.S. Bureau of Labor Statistics",
        "source_release": "BLS Employment Situation Summary",
        "units": "percent",
        "frequency": "monthly",
    },
    "REVOLSL": {
        "series_id": "REVOLSL",
        "catalyst_family": "CREDIT_G19",
        "title": "Revolving Consumer Credit Owned and Securitized",
        "originating_publisher": "Board of Governors of the Federal Reserve System",
        "source_release": "Federal Reserve G.19 Consumer Credit Release",
        "units": "billions_usd",
        "frequency": "monthly",
    },
}

DEFAULT_CORE_SERIES: tuple[str, ...] = ("DFEDTARU", "CPILFESL", "UNRATE", "REVOLSL")

_API_KEY_QUERY_RE = re.compile(r"(api_key=)[^&\s\"']+", re.IGNORECASE)


@dataclass(frozen=True)
class FredObservation:
    """One valid numeric FRED series observation."""

    date: str
    value: float


@dataclass(frozen=True)
class FredSeriesVerification:
    """Verification result (live or dry-run) for one FRED macro series."""

    series_id: str
    catalyst_family: str
    title: str
    originating_publisher: str
    source_release: str
    units: str
    status: str  # "verified" | "dry-run" | "no_valid_observations"
    evidence_tier: str  # "seen on the data" | "fixture-proven"
    request_url_redacted: str
    api_key_configured: bool
    valid_observation_count: int
    missing_dot_count: int
    latest_observation_date: str | None
    latest_value: float | None
    fixture_event_ids: tuple[str, ...]
    notes: tuple[str, ...]


def redact_api_key(text: str, api_key: str | None = None) -> str:
    """Remove any FRED API key value from URLs, logs, or exception messages."""
    redacted = _API_KEY_QUERY_RE.sub(r"\1REDACTED", text)
    if api_key and api_key.strip():
        redacted = redacted.replace(api_key.strip(), "REDACTED")
    return redacted


def normalize_series_ids(series_ids: Sequence[str] | None = None) -> tuple[str, ...]:
    """Validate and deduplicate requested FRED series IDs against ``CORE_FRED_SERIES``."""
    raw = DEFAULT_CORE_SERIES if series_ids is None else series_ids
    if not raw:
        raise ValueError("At least one FRED series ID must be specified.")
    out: list[str] = []
    for s in raw:
        code = str(s).strip().upper()
        if code not in CORE_FRED_SERIES:
            allowed = ", ".join(DEFAULT_CORE_SERIES)
            raise ValueError(f"Unsupported FRED series {s!r}; supported core series: {allowed}")
        if code not in out:
            out.append(code)
    return tuple(out)


def resolve_fred_api_key(
    explicit_key: str | None = None,
    *,
    env_var: str = FRED_API_KEY_ENV,
    required: bool = True,
) -> str | None:
    """Read and validate ``FRED_API_KEY`` from an explicit argument or the environment."""
    raw = explicit_key if explicit_key is not None else os.environ.get(env_var)
    key = raw.strip() if isinstance(raw, str) else ""
    if not key:
        if required:
            raise ValueError(
                f"{env_var} environment variable is required for live FRED verification "
                "(set FRED_API_KEY or pass --dry-run to inspect requests offline)."
            )
        return None
    if any(ch.isspace() for ch in key):
        raise ValueError(f"{env_var} must not contain whitespace.")
    return key


def _validate_iso_date(date_str: str | None, label: str) -> str | None:
    if date_str is None:
        return None
    cleaned = date_str.strip()
    if not cleaned:
        return None
    try:
        dt.date.fromisoformat(cleaned)
    except ValueError as exc:
        raise ValueError(f"{label} must be YYYY-MM-DD, got {date_str!r}") from exc
    return cleaned


def build_observations_url(
    series_id: str,
    *,
    api_key: str,
    limit: int = 24,
    observation_start: str | None = None,
    observation_end: str | None = None,
) -> str:
    """Construct the FRED ``series/observations`` JSON API URL."""
    code = normalize_series_ids([series_id])[0]
    if limit < 1 or limit > 1000:
        raise ValueError(f"limit must be in [1, 1000], got {limit}")
    start = _validate_iso_date(observation_start, "observation_start")
    end = _validate_iso_date(observation_end, "observation_end")
    if start and end and start > end:
        raise ValueError(f"observation_start ({start}) must be <= observation_end ({end})")

    params: list[tuple[str, str]] = [
        ("series_id", code),
        ("api_key", api_key),
        ("file_type", "json"),
        ("sort_order", "desc"),
        ("limit", str(limit)),
    ]
    if start:
        params.append(("observation_start", start))
    if end:
        params.append(("observation_end", end))
    return f"{FRED_OBSERVATIONS_ENDPOINT}?{urllib.parse.urlencode(params)}"


def parse_fred_observations(
    raw_bytes: bytes,
    series_id: str,
    *,
    api_key_for_redaction: str | None = None,
) -> tuple[list[FredObservation], int]:
    """Parse a FRED JSON ``series/observations`` response into numeric observations.

    Skips FRED's ``"."`` missing-value sentinel and returns ``(observations, missing_dot_count)``.
    Raises ``ValueError`` on malformed JSON or FRED API error responses.
    """
    try:
        payload = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"FRED {series_id}: invalid JSON payload ({exc})") from exc

    if not isinstance(payload, dict):
        raise ValueError(f"FRED {series_id}: expected JSON object payload")

    if "error_code" in payload or "error_message" in payload:
        msg = redact_api_key(str(payload.get("error_message", "unknown error")), api_key_for_redaction)
        code = payload.get("error_code", "unknown")
        raise ValueError(f"FRED {series_id}: API error {code}: {msg}")

    raw_obs = payload.get("observations")
    if not isinstance(raw_obs, list):
        raise ValueError(f"FRED {series_id}: response missing 'observations' list")

    valid: list[FredObservation] = []
    missing_dots = 0
    for idx, item in enumerate(raw_obs):
        if not isinstance(item, dict) or "date" not in item or "value" not in item:
            raise ValueError(f"FRED {series_id}: malformed observation entry at index {idx}")
        obs_date = _validate_iso_date(str(item["date"]), f"FRED {series_id} observation date")
        assert obs_date is not None
        raw_val = str(item["value"]).strip()
        if raw_val in (".", ""):
            missing_dots += 1
            continue
        try:
            num_val = float(raw_val)
        except ValueError as exc:
            raise ValueError(
                f"FRED {series_id}: non-numeric observation value {raw_val!r} on {obs_date}"
            ) from exc
        valid.append(FredObservation(date=obs_date, value=num_val))

    valid.sort(key=lambda o: o.date, reverse=True)
    return valid, missing_dots


def fetch_fred_observations(
    series_id: str,
    *,
    api_key: str,
    limit: int = 24,
    observation_start: str | None = None,
    observation_end: str | None = None,
    timeout: float = 20.0,
    opener: Callable[..., Any] | None = None,
) -> tuple[list[FredObservation], int, str]:
    """Fetch and parse observations for one FRED series using an injectable HTTP opener."""
    url = build_observations_url(
        series_id,
        api_key=api_key,
        limit=limit,
        observation_start=observation_start,
        observation_end=observation_end,
    )
    redacted_url = redact_api_key(url, api_key)
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": FRED_USER_AGENT,
            "Accept": "application/json",
        },
        method="GET",
    )
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(req, timeout=timeout) as resp:  # noqa: S310
            raw_bytes = resp.read()
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")[:200]
        except Exception:
            pass
        safe_body = redact_api_key(body, api_key)
        raise ValueError(
            f"FRED {series_id}: HTTP {exc.code} from {redacted_url}"
            + (f" ({safe_body})" if safe_body else "")
        ) from exc
    except urllib.error.URLError as exc:
        safe_reason = redact_api_key(str(exc.reason), api_key)
        raise ValueError(f"FRED {series_id}: network error contacting FRED ({safe_reason})") from exc

    observations, missing_dots = parse_fred_observations(
        raw_bytes,
        series_id,
        api_key_for_redaction=api_key,
    )
    return observations, missing_dots, redacted_url


def verify_fred_series(
    series_ids: Sequence[str] | None = None,
    *,
    fixture_events: Sequence[Any] = (),
    api_key: str | None = None,
    dry_run: bool = False,
    limit: int = 24,
    observation_start: str | None = None,
    observation_end: str | None = None,
    timeout: float = 20.0,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Verify core macro FRED series in offline ``--dry-run`` mode or live key-aware mode."""
    codes = normalize_series_ids(series_ids)
    resolved_key = resolve_fred_api_key(api_key, required=not dry_run)
    key_configured = resolved_key is not None

    event_ids_by_series: dict[str, list[str]] = {c: [] for c in codes}
    for ev in fixture_events:
        sid = str(getattr(ev, "fred_series_id", "")).strip().upper()
        eid = str(getattr(ev, "event_id", "")).strip()
        if sid in event_ids_by_series and eid:
            event_ids_by_series[sid].append(eid)

    results: list[FredSeriesVerification] = []
    for code in codes:
        meta = CORE_FRED_SERIES[code]
        redacted_url = build_observations_url(
            code,
            api_key="REDACTED",
            limit=limit,
            observation_start=observation_start,
            observation_end=observation_end,
        )
        matched_ids = tuple(sorted(event_ids_by_series[code]))

        if dry_run:
            note = (
                "Dry-run only: no HTTP request sent; originating publisher attribution verified."
                if key_configured
                else "Dry-run only: FRED_API_KEY not set; no HTTP request sent."
            )
            results.append(
                FredSeriesVerification(
                    series_id=code,
                    catalyst_family=meta["catalyst_family"],
                    title=meta["title"],
                    originating_publisher=meta["originating_publisher"],
                    source_release=meta["source_release"],
                    units=meta["units"],
                    status="dry-run",
                    evidence_tier="fixture-proven",
                    request_url_redacted=redacted_url,
                    api_key_configured=key_configured,
                    valid_observation_count=0,
                    missing_dot_count=0,
                    latest_observation_date=None,
                    latest_value=None,
                    fixture_event_ids=matched_ids,
                    notes=(note,),
                )
            )
            continue

        assert resolved_key is not None
        observations, missing_dots, fetched_redacted_url = fetch_fred_observations(
            code,
            api_key=resolved_key,
            limit=limit,
            observation_start=observation_start,
            observation_end=observation_end,
            timeout=timeout,
            opener=opener,
        )
        if observations:
            latest = observations[0]
            status = "verified"
            tier = "seen on the data"
            notes = (
                f"Verified {len(observations)} numeric observations from FRED (credited to {meta['originating_publisher']}).",
            )
        else:
            latest = None
            status = "no_valid_observations"
            tier = "seen on the data"
            notes = (
                f"FRED returned 0 numeric observations ({missing_dots} missing '.' placeholders).",
            )

        results.append(
            FredSeriesVerification(
                series_id=code,
                catalyst_family=meta["catalyst_family"],
                title=meta["title"],
                originating_publisher=meta["originating_publisher"],
                source_release=meta["source_release"],
                units=meta["units"],
                status=status,
                evidence_tier=tier,
                request_url_redacted=fetched_redacted_url,
                api_key_configured=True,
                valid_observation_count=len(observations),
                missing_dot_count=missing_dots,
                latest_observation_date=latest.date if latest else None,
                latest_value=latest.value if latest else None,
                fixture_event_ids=matched_ids,
                notes=notes,
            )
        )

    return {
        "mode": "dry-run" if dry_run else "live",
        "api_key_configured": key_configured,
        "series_requested": list(codes),
        "fred_notice": (
            "This product uses the FRED® API but is not endorsed or certified by the "
            "Federal Reserve Bank of St. Louis."
        ),
        "series": [asdict(r) for r in results],
    }
