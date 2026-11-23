"""Strictly offline unit tests for macro_cal.fred and `macro-cal fetch-fred` CLI."""

from __future__ import annotations

import io
import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from macro_cal.fred import (
    CORE_FRED_SERIES,
    DEFAULT_CORE_SERIES,
    build_observations_url,
    normalize_series_ids,
    parse_fred_observations,
    redact_api_key,
    resolve_fred_api_key,
    verify_fred_series,
)
from macro_cal.pipeline import DEFAULT_FIXTURE_PATH, load_benchmark_events, main


@pytest.fixture(autouse=True)
def _block_live_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Guarantee pytest can never contact api.stlouisfed.org or any live host."""

    def _forbid(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Tests must NEVER perform live HTTP requests to FRED")

    monkeypatch.setattr(urllib.request, "urlopen", _forbid)


class _FakeHTTPResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return self._payload

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        return None


def test_core_series_originating_publisher_attribution() -> None:
    """BLS series credit U.S. Bureau of Labor Statistics; Fed series credit the Federal Reserve Board."""
    assert set(DEFAULT_CORE_SERIES) == {"DFEDTARU", "CPILFESL", "UNRATE", "REVOLSL"}
    assert "Bureau of Labor Statistics" in CORE_FRED_SERIES["CPILFESL"]["originating_publisher"]
    assert "Bureau of Labor Statistics" in CORE_FRED_SERIES["UNRATE"]["originating_publisher"]
    assert "Federal Reserve" in CORE_FRED_SERIES["DFEDTARU"]["originating_publisher"]
    assert "Federal Reserve" in CORE_FRED_SERIES["REVOLSL"]["originating_publisher"]


def test_resolve_api_key_fail_closed_and_redaction(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    assert resolve_fred_api_key(required=False) is None
    with pytest.raises(ValueError, match="FRED_API_KEY"):
        resolve_fred_api_key(required=True)

    dummy_key = "example_fred_key_0123456789abcdef"
    monkeypatch.setenv("FRED_API_KEY", dummy_key)
    assert resolve_fred_api_key(required=True) == dummy_key

    with pytest.raises(ValueError, match="whitespace"):
        resolve_fred_api_key("bad key with spaces", required=True)

    url = build_observations_url("DFEDTARU", api_key=dummy_key, limit=12)
    redacted = redact_api_key(url, dummy_key)
    assert dummy_key not in redacted
    assert "api_key=REDACTED" in redacted
    assert "series_id=DFEDTARU" in redacted
    assert "limit=12" in redacted


def test_url_builder_and_series_validation() -> None:
    assert normalize_series_ids(["dfedtaru", "unrate", "DFEDTARU"]) == ("DFEDTARU", "UNRATE")
    with pytest.raises(ValueError, match="Unsupported FRED series"):
        normalize_series_ids(["UNKNOWN_SERIES"])
    with pytest.raises(ValueError, match="At least one"):
        normalize_series_ids([])

    url = build_observations_url(
        "CPILFESL",
        api_key="REDACTED",
        limit=10,
        observation_start="2025-01-01",
        observation_end="2026-10-01",
    )
    assert "observation_start=2025-01-01" in url
    assert "observation_end=2026-10-01" in url

    with pytest.raises(ValueError, match="limit must be"):
        build_observations_url("UNRATE", api_key="REDACTED", limit=0)
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        build_observations_url("UNRATE", api_key="REDACTED", observation_start="10/01/2026")
    with pytest.raises(ValueError, match="<="):
        build_observations_url(
            "UNRATE",
            api_key="REDACTED",
            observation_start="2026-10-01",
            observation_end="2025-01-01",
        )


def test_parse_fred_observations_handles_missing_dots_and_errors() -> None:
    sample = json.dumps(
        {
            "observations": [
                {"date": "2026-09-01", "value": "."},
                {"date": "2026-08-01", "value": "4.2"},
                {"date": "2026-10-01", "value": "4.3"},
            ]
        }
    ).encode("utf-8")
    obs, missing = parse_fred_observations(sample, "UNRATE")
    assert missing == 1
    assert [(o.date, o.value) for o in obs] == [("2026-10-01", 4.3), ("2026-08-01", 4.2)]

    # FRED error payload redacts API key
    dummy_key = "secret_placeholder_key_999"
    err_payload = json.dumps(
        {
            "error_code": 400,
            "error_message": f"Bad Request. api_key={dummy_key} is not registered.",
        }
    ).encode("utf-8")
    with pytest.raises(ValueError, match="API error 400") as exc_info:
        parse_fred_observations(err_payload, "DFEDTARU", api_key_for_redaction=dummy_key)
    assert dummy_key not in str(exc_info.value)
    assert "REDACTED" in str(exc_info.value)

    with pytest.raises(ValueError, match="invalid JSON"):
        parse_fred_observations(b"{not json", "REVOLSL")
    with pytest.raises(ValueError, match="missing 'observations'"):
        parse_fred_observations(b"{}", "REVOLSL")
    with pytest.raises(ValueError, match="non-numeric"):
        parse_fred_observations(
            json.dumps({"observations": [{"date": "2026-10-01", "value": "NaN-text"}]}).encode("utf-8"),
            "REVOLSL",
        )


def test_verify_fred_series_dry_run_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    _, events = load_benchmark_events(DEFAULT_FIXTURE_PATH)
    report = verify_fred_series(fixture_events=events, dry_run=True)

    assert report["mode"] == "dry-run"
    assert report["api_key_configured"] is False
    assert report["series_requested"] == ["DFEDTARU", "CPILFESL", "UNRATE", "REVOLSL"]
    assert "FRED® API" in report["fred_notice"]

    by_id = {item["series_id"]: item for item in report["series"]}
    assert set(by_id) == {"DFEDTARU", "CPILFESL", "UNRATE", "REVOLSL"}
    for sid, item in by_id.items():
        assert item["status"] == "dry-run"
        assert item["evidence_tier"] == "fixture-proven"
        assert "api_key=REDACTED" in item["request_url_redacted"]
        assert len(item["fixture_event_ids"]) >= 4, f"Expected benchmark events referencing {sid}"


def test_verify_fred_series_mocked_live_and_http_error_redaction() -> None:
    dummy_key = "mock_fred_api_key_123456"
    mock_payloads = {
        "DFEDTARU": {"observations": [{"date": "2026-09-17", "value": "3.75"}, {"date": "2026-09-16", "value": "."}]},
        "CPILFESL": {"observations": [{"date": "2026-09-01", "value": "324.85"}]},
        "UNRATE": {"observations": [{"date": "2026-09-01", "value": "4.3"}]},
        "REVOLSL": {"observations": [{"date": "2026-08-01", "value": "1385.4"}]},
    }
    seen_headers: list[str] = []

    def fake_opener(req: urllib.request.Request, timeout: float = 20.0) -> _FakeHTTPResponse:
        seen_headers.append(req.get_header("User-agent") or "")
        for sid, payload in mock_payloads.items():
            if f"series_id={sid}" in req.full_url:
                return _FakeHTTPResponse(json.dumps(payload).encode("utf-8"))
        raise AssertionError(f"Unexpected URL: {req.full_url}")

    _, events = load_benchmark_events(DEFAULT_FIXTURE_PATH)
    report = verify_fred_series(
        fixture_events=events,
        api_key=dummy_key,
        dry_run=False,
        opener=fake_opener,
    )

    assert report["mode"] == "live"
    assert report["api_key_configured"] is True
    assert all("macro-market-calibration/" in ua for ua in seen_headers)
    # Credential must NEVER appear anywhere in serialized output
    serialized = json.dumps(report)
    assert dummy_key not in serialized

    by_id = {item["series_id"]: item for item in report["series"]}
    assert by_id["DFEDTARU"]["status"] == "verified"
    assert by_id["DFEDTARU"]["evidence_tier"] == "seen on the data"
    assert by_id["DFEDTARU"]["latest_value"] == pytest.approx(3.75)
    assert by_id["DFEDTARU"]["missing_dot_count"] == 1
    assert by_id["CPILFESL"]["latest_value"] == pytest.approx(324.85)
    assert by_id["UNRATE"]["latest_value"] == pytest.approx(4.3)
    assert by_id["REVOLSL"]["latest_value"] == pytest.approx(1385.4)

    # HTTP error must also scrub api_key from the raised ValueError
    def failing_opener(req: urllib.request.Request, timeout: float = 20.0) -> Any:
        raise urllib.error.HTTPError(
            req.full_url,
            403,
            "Forbidden",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(f"Invalid key {dummy_key}".encode("utf-8")),
        )

    with pytest.raises(ValueError, match="HTTP 403") as exc_info:
        verify_fred_series(["DFEDTARU"], api_key=dummy_key, dry_run=False, opener=failing_opener)
    assert dummy_key not in str(exc_info.value)
    assert "REDACTED" in str(exc_info.value)


def test_cli_fetch_fred_dry_run_missing_key_and_mocked_live(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.delenv("FRED_API_KEY", raising=False)

    # Missing FRED_API_KEY without --dry-run fails closed with exit code 1
    assert main(["fetch-fred"]) == 1
    err = capsys.readouterr().err
    assert "FRED_API_KEY" in err

    # --dry-run succeeds offline in both text and JSON modes
    assert main(["fetch-fred", "--dry-run"]) == 0
    txt = capsys.readouterr().out
    for sid in ("DFEDTARU", "CPILFESL", "UNRATE", "REVOLSL"):
        assert sid in txt
    assert "api_key=REDACTED" in txt

    assert main(["fetch-fred", "--dry-run", "--json"]) == 0
    dry_payload = json.loads(capsys.readouterr().out)
    assert dry_payload["mode"] == "dry-run"
    assert len(dry_payload["series"]) == 4

    # Mocked live CLI run with FRED_API_KEY set + --output artifact
    dummy_key = "cli_mock_fred_key_7890"
    monkeypatch.setenv("FRED_API_KEY", dummy_key)
    out_file = tmp_path / "fred_verify.json"

    def fake_opener(req: urllib.request.Request, timeout: float = 20.0) -> _FakeHTTPResponse:
        return _FakeHTTPResponse(
            json.dumps({"observations": [{"date": "2026-10-01", "value": "4.25"}]}).encode("utf-8")
        )

    rc = main(
        ["fetch-fred", "--series", "DFEDTARU", "UNRATE", "--json", "--output", str(out_file)],
        fred_opener=fake_opener,
    )
    assert rc == 0
    stdout_json = capsys.readouterr().out
    assert dummy_key not in stdout_json
    saved = json.loads(out_file.read_text(encoding="utf-8"))
    assert dummy_key not in out_file.read_text(encoding="utf-8")
    assert saved["mode"] == "live"
    assert len(saved["series"]) == 2
    assert saved["series"][0]["status"] == "verified"
