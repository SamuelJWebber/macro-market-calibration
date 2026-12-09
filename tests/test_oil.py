"""Oil study: numerical tools, timing rules, the overlay flag, and the rendered page."""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import pytest

from macro_cal import oil
from macro_cal.render_oil import render_oil_page


def test_student_t_tail_matches_known_values() -> None:
    # Two-sided 5% critical values from standard tables.
    assert 2 * oil.student_t_sf(2.228, 10) == pytest.approx(0.05, abs=2e-4)
    assert 2 * oil.student_t_sf(1.984, 100) == pytest.approx(0.05, abs=2e-4)
    assert oil.student_t_sf(0.0, 7) == pytest.approx(0.5)
    assert oil.student_t_sf(-1.5, 12) == pytest.approx(1 - oil.student_t_sf(1.5, 12))


def test_newey_west_reduces_to_variance_at_lag_zero() -> None:
    x = [1.0, 3.0, 2.0, 5.0, 4.0]
    mean = sum(x) / len(x)
    assert oil.newey_west_lrv(x, 0) == pytest.approx(sum((v - mean) ** 2 for v in x) / len(x))


def test_diebold_mariano_sign_symmetry_and_ties() -> None:
    a = [1.0, 0.5, 2.0, 0.2, 1.1, 0.4, 0.9, 1.6, 0.3, 0.8]
    b = [2.0, 1.5, 2.5, 1.0, 1.0, 1.4, 2.2, 1.9, 0.9, 1.7]
    ab, ba = oil.diebold_mariano(a, b, 1), oil.diebold_mariano(b, a, 1)
    assert ab["stat"] > 0  # A has the lower loss
    assert ab["stat"] == pytest.approx(-ba["stat"])
    assert ab["p_two_sided"] == pytest.approx(ba["p_two_sided"])
    assert 0.0 < ab["p_two_sided"] < 1.0
    assert oil.diebold_mariano(a, a, 1)["stat"] is None  # zero variance: no test


def test_hac_dummy_regression_recovers_group_means_and_needs_group_size() -> None:
    y = [0.0, 1.0] * 20 + [2.0, 3.0] * 20
    flag = [0] * 40 + [1] * 40
    out = oil.hac_dummy_regression(y, flag, 1)
    assert out["coef"] == pytest.approx(2.0)
    assert out["stat"] > 5 and out["p_one_sided"] < 0.001
    small = oil.hac_dummy_regression([1.0, 2.0, 3.0, 4.0], [1, 0, 0, 0], 1)
    assert small["coef"] is not None and small["stat"] is None  # below MIN_GROUP: no test


def test_month_helpers() -> None:
    assert oil.add_months("2025-11", 3) == "2026-02"
    assert oil.add_months("2026-01", -1) == "2025-12"
    assert oil.month_end("2024-02") == "2024-02-29"


def test_monthly_average_drops_the_incomplete_last_month() -> None:
    daily = [("2026-01-05", 10.0), ("2026-01-06", 20.0), ("2026-02-02", 30.0)]
    assert oil.monthly_averages(daily) == {"2026-01": 15.0}


def _write_fixture(tmp: Path) -> Path:
    """Three years of synthetic daily prices and monthly outlooks; futures always equal the outcome."""
    import datetime as dt

    d = tmp / "oil"
    d.mkdir()
    days = []
    day = dt.date(2019, 1, 1)
    while day < dt.date(2022, 3, 1):
        if day.weekday() < 5:
            days.append(day)
        day += dt.timedelta(days=1)

    def level(ym: str) -> float:
        y, m = int(ym[:4]), int(ym[5:7])
        return 50.0 + 3.0 * ((y * 12 + m) % 7)

    with (d / "eia_daily_prices.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["series", "date", "usd_per_bbl"])
        for x in days:
            ym = x.isoformat()[:7]
            w.writerow(["RWTC", x.isoformat(), level(ym)])
            w.writerow(["RBRTE", x.isoformat(), level(ym) + 4])
            for k in (1, 2, 3, 4):
                # Perfect foresight while the mapping "contract k = month t+k" holds (days up to the 17th).
                w.writerow([f"RCLC{k}", x.isoformat(), level(oil.add_months(ym, k))])
    with (d / "steo_crude_price_vintages.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["vintage", "release_date", "series", "month", "usd_per_bbl"])
        for i in range(24):
            v = oil.add_months("2019-02", i)
            for h in range(0, 13):
                t = oil.add_months(v, h)
                w.writerow([v, f"{v}-10", "WTI", t, level(t) + 2.0 + (i % 3)])
                w.writerow([v, f"{v}-10", "BRENT", t, level(t) + 5.0])
    events = {
        "events": [
            {"id": "SPR-a", "class": "SPR", "date": "2019-05-20", "source_url": "https://example.org/a"},
            {"id": "SPR-a2", "class": "SPR", "date": "2019-05-20", "source_url": "https://example.org/a2"},
            {"id": "OPEC-b", "class": "OPEC", "date": "2020-03", "date_precision": "month", "source_url": "https://example.org/b"},
        ]
    }
    (d / "policy_events.json").write_text(json.dumps(events), encoding="utf-8")
    return d


def test_study_on_synthetic_data_follows_the_spec(tmp_path: Path) -> None:
    d = _write_fixture(tmp_path)
    study = oil.run_oil_study(d)
    assert study is not None and study["evidence_tier"] == "seen on the data"
    assert study["n_vintages"] == 24
    assert study["events"]["n"] == 2  # same class and day counts once
    # Futures equal the outcome by construction, so their error is zero at every scored horizon.
    for row in study["futures_vs_nochange"]:
        assert row["n"] > 0
        assert row["rmse_futures"] == pytest.approx(0.0, abs=1e-9)
        assert row["usd"]["ratio"] == pytest.approx(0.0, abs=1e-12)
    # The outlook carries a +2 to +4 error by construction.
    one = next(r for r in study["steo_vs_nochange"] if r["h"] == 1)
    assert 2.0 <= one["bias_steo"] <= 4.0
    assert [r["h"] for r in study["steo_vs_nochange"]] == [1, 3, 6, 12]
    assert [r["h"] for r in study["futures_vs_steo"]] == [1, 2, 3, 4]


def test_snapshot_window_is_strictly_before_release_and_flags_cover_the_target_month(tmp_path: Path) -> None:
    d = _write_fixture(tmp_path)
    prices = oil.load_daily_prices(d / "eia_daily_prices.csv")
    steo = oil.load_steo_vintages(d / "steo_crude_price_vintages.csv")
    rows = oil.build_forecast_rows(steo, prices)
    assert all(r["window_end"] < r["release_date"] for r in rows)
    oil.flag_rows(rows, oil.load_policy_events(d / "policy_events.json"))
    by = {(r["vintage"], r["h"]): r for r in rows}
    assert by[("2019-05", 1)]["flag_SPR"] == 1  # 20 May falls after the window and before end of June
    assert by[("2019-06", 1)]["flag_SPR"] == 0  # already past
    assert by[("2019-03", 1)]["flag_SPR"] == 0  # target month April ends before the event
    assert by[("2019-03", 3)]["flag_SPR"] == 1
    assert by[("2020-02", 1)]["flag_OPEC"] == 1  # month-precision event covers all of March 2020
    assert by[("2020-04", 1)]["flag_OPEC"] == 0


def test_policy_events_need_a_source_and_a_known_class(tmp_path: Path) -> None:
    bad = tmp_path / "e.json"
    bad.write_text(json.dumps({"events": [{"id": "x", "class": "SPR", "date": "2020-01-01", "source_url": ""}]}), encoding="utf-8")
    with pytest.raises(ValueError):
        oil.load_policy_events(bad)
    bad.write_text(json.dumps({"events": [{"id": "x", "class": "TWEET", "date": "2020-01-01", "source_url": "https://example.org"}]}), encoding="utf-8")
    with pytest.raises(ValueError):
        oil.load_policy_events(bad)


def test_committed_data_scores_and_page_is_self_contained(tmp_path: Path) -> None:
    study = oil.run_oil_study()
    if study is None:
        pytest.skip("oil data files not present")
    # Every comparison with futures stops where EIA's futures series stops.
    assert study["last_futures_date"] == "2024-04-05"
    for row in study["futures_vs_steo"]:
        assert row["last_origin"] <= "2024-03"
        assert 0.0 < row["usd"]["ratio"] < 2.0 and 0.0 <= row["usd"]["dm_p"] <= 1.0
    events = json.loads((oil.OIL_DIR / "policy_events.json").read_text(encoding="utf-8"))["events"]
    assert all(e["source_url"].startswith("https://") and e["source_checked"] in ("fetched", "snippet") for e in events)

    fomc = oil.fomc_surprise_count()
    assert fomc is not None
    assert fomc["n_meetings"] == fomc["n_priced_80_or_more_and_happened"] + fomc["n_no_outcome_at_80"] + fomc["n_against_80"]

    out = render_oil_page(study, fomc, tmp_path / "oil.html", fomc_brier_7d=0.0646)
    text = out.read_text(encoding="utf-8")
    assert "<script" not in text and 'rel="stylesheet"' not in text and "<img" not in text
    assert "seen on the data" in text and "Alquist" in text
    assert "could not be found in any published" in text  # the unsourced figure is said to be unsourced
    assert text.count("<svg") == 2
    assert not math.isnan(study["case_2026"]["brent_peak"]["usd"])


def test_page_renders_without_data(tmp_path: Path) -> None:
    out = render_oil_page(None, None, tmp_path / "oil.html", case_path=tmp_path / "none.json")
    assert "No oil data files found" in out.read_text(encoding="utf-8")
