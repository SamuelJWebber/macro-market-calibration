"""Provenance tests: every event carries a forecast source and a value check; corrected records hold."""

from __future__ import annotations

import json

import pytest

from macro_cal.pipeline import DEFAULT_FIXTURE_PATH, validate_event_record

ILLUSTRATIVE = "illustrative: hand-entered; no venue, contract or timestamp"

CORRECTED = {
    "FOMC-2026-03": {
        "title": "FOMC holds federal funds target upper bound at 3.75% (Mar 2026)",
        "realized_value": "3.75% upper bound (hold, 3.50-3.75%)",
        "realized_outcome": 1,
    },
    "FOMC-2026-09": {"realized_value": "4.00% upper bound (+25 bps hike to 3.75-4.00%)"},
    "CPI-2025-09": {"release_date": "2025-10-24"},
    "CPI-2026-01": {"release_date": "2026-02-13"},
    "LABOR-2025-11": {
        "release_date": "2025-12-16",
        "realized_outcome": 0,
        "realized_value": "4.5% U-3 (latest vintage; first print not on file)",
    },
    "G19-2026-05": {"realized_value": "2.92% DRCCLACBS", "realized_outcome": 1},
    "G19-2024-11": {"realized_value": "3.23% DRCCLACBS"},
    "LABOR-2026-09": {"realized_value": "4.2% U-3", "realized_outcome": 1},
}


@pytest.fixture(scope="module")
def payload() -> dict:
    return json.loads(DEFAULT_FIXTURE_PATH.read_text(encoding="utf-8"))


def test_dataset_says_probabilities_are_illustrative(payload: dict) -> None:
    assert "illustrative" in payload["forecast_provenance"].lower()
    assert "not the performance" in payload["forecast_provenance"]


def test_every_event_has_forecast_source_and_value_check(payload: dict) -> None:
    assert len(payload["events"]) == 52
    for ev in payload["events"]:
        assert ev["forecast_source"] == ILLUSTRATIVE, ev["event_id"]
        vc = ev["value_check"]
        assert vc["status"] in ("checked", "unverified"), ev["event_id"]
        if vc["status"] == "checked":
            assert vc["source"] and vc["vintage"], ev["event_id"]
        validate_event_record(ev)


def test_corrected_records_hold_their_values(payload: dict) -> None:
    by_id = {e["event_id"]: e for e in payload["events"]}
    for event_id, expected in CORRECTED.items():
        for key, value in expected.items():
            assert by_id[event_id][key] == value, (event_id, key)


def test_checked_records_cite_public_sources_only(payload: dict) -> None:
    text = json.dumps(payload)
    assert "market-calibration-atlas/studies" not in text
    assert "studies/consumer-baseline" not in text
    assert "studies/news-clock" not in text
    by_id = {e["event_id"]: e for e in payload["events"]}
    assert by_id["G19-2026-05"]["value_check"]["status"] == "checked"
    assert by_id["G19-2024-11"]["value_check"]["status"] == "checked"
    for event_id in ("FOMC-2026-03", "FOMC-2026-09", "LABOR-2026-09", "LABOR-2025-11"):
        assert by_id[event_id]["value_check"]["status"] == "checked"
    for event_id in ("G19-2024-03", "G19-2026-02"):
        assert by_id[event_id]["value_check"]["status"] == "unverified"


def test_evidence_tiers_unchanged(payload: dict) -> None:
    assert {e["evidence_tier"] for e in payload["events"]} == {"fixture-proven"}


def test_validator_rejects_missing_forecast_source(payload: dict) -> None:
    base = dict(payload["events"][0])
    del base["forecast_source"]
    with pytest.raises(ValueError, match="forecast_source"):
        validate_event_record(base)
    with pytest.raises(ValueError, match="forecast_source"):
        validate_event_record({**base, "forecast_source": "  "})


def test_validator_rejects_bad_value_check(payload: dict) -> None:
    base = dict(payload["events"][0])
    with pytest.raises(ValueError, match="value_check"):
        validate_event_record({**base, "value_check": {"status": "maybe"}})
    with pytest.raises(ValueError, match="source and vintage"):
        validate_event_record({**base, "value_check": {"status": "checked", "source": None, "vintage": None}})
