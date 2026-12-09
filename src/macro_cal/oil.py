"""Oil price forecasts: the EIA Short-Term Energy Outlook against the futures strip and no-change.

Implements `docs/SPEC-oil-experts-vs-futures.md` with the standard library only. Inputs are the
tidy CSVs written by `scripts/fetch_oil_data.py` plus the sourced event list
`data/oil/policy_events.json`. Nothing here touches the network.

Point forecasts are scored by mean squared forecast error (MSFE) ratios and Diebold-Mariano tests
with a Newey-West long-run variance, the comparison of Alquist and Kilian (2010), "What do we learn
from the price of crude oil futures?", Journal of Applied Econometrics 25(4), 539-573.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import math
from pathlib import Path
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
OIL_DIR = REPO_ROOT / "data" / "oil"
EVIDENCE_TIER = "seen on the data"

WINDOW_DAYS = 5
LAST_WINDOW_DAY_OF_MONTH = 17
STEO_HORIZONS = (1, 3, 6, 12)
FUTURES_HORIZONS = (1, 2, 3, 4)
OVERLAY_HORIZONS = (1, 3)
MIN_GROUP = 12
SPLIT_FIRST_LATE_ORIGIN = "2015-01"
EVENT_CLASSES = ("SPR", "OPEC", "CHINA_QUOTA")
DIESEL_SERIES = "EER_EPD2DXL0_PF4_Y35NY_DPG"
GALLONS_PER_BARREL = 42


# ---------------------------------------------------------------------------
# Small numerical tools
# ---------------------------------------------------------------------------


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction for the incomplete beta function (Lentz's method)."""
    tiny = 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 400):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-15:
            break
    return h


def regularized_incomplete_beta(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    ln_front = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x)
    front = math.exp(ln_front)
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


def student_t_sf(t: float, df: float) -> float:
    """P(T > t) for Student's t with `df` degrees of freedom."""
    if df <= 0:
        raise ValueError("df must be positive")
    tail = 0.5 * regularized_incomplete_beta(df / 2.0, 0.5, df / (df + t * t))
    return tail if t >= 0 else 1.0 - tail


def newey_west_lrv(x: Sequence[float], lag: int) -> float:
    """Long-run variance of `x` (about its mean): Bartlett kernel, truncation `lag`."""
    n = len(x)
    mean = sum(x) / n
    dev = [v - mean for v in x]
    lrv = sum(v * v for v in dev) / n
    for k in range(1, min(lag, n - 1) + 1):
        gamma = sum(dev[i] * dev[i - k] for i in range(k, n)) / n
        lrv += 2.0 * (1.0 - k / (lag + 1.0)) * gamma
    return lrv


def diebold_mariano(loss_a: Sequence[float], loss_b: Sequence[float], h: int) -> dict[str, Any]:
    """Test equal accuracy of A and B. Positive statistic: A has the lower loss.

    d = loss_b - loss_a; Newey-West variance with lag `h`; Harvey-Leybourne-Newbold factor;
    two-sided p from Student's t with n-1 degrees of freedom.
    """
    if len(loss_a) != len(loss_b):
        raise ValueError("loss series must have equal length")
    n = len(loss_a)
    if n < 3:
        return {"n": n, "mean_diff": None, "stat": None, "p_two_sided": None}
    d = [b - a for a, b in zip(loss_a, loss_b)]
    mean = sum(d) / n
    lrv = newey_west_lrv(d, h)
    if lrv <= 0.0:
        return {"n": n, "mean_diff": mean, "stat": None, "p_two_sided": None}
    stat = mean / math.sqrt(lrv / n)
    factor = (n + 1.0 - 2.0 * h + h * (h - 1.0) / n) / n
    if factor > 0:
        stat *= math.sqrt(factor)
    p = 2.0 * student_t_sf(abs(stat), n - 1)
    return {"n": n, "mean_diff": mean, "stat": stat, "p_two_sided": min(1.0, p)}


def hac_dummy_regression(y: Sequence[float], flag: Sequence[int], lag: int) -> dict[str, Any]:
    """OLS of y on a constant and a 0/1 flag, with a Bartlett HAC standard error for the flag.

    Returns the coefficient (mean of flagged minus mean of unflagged), its t statistic and the
    one-sided p-value for a positive coefficient.
    """
    n = len(y)
    n1 = sum(flag)
    n0 = n - n1
    out: dict[str, Any] = {"n": n, "n_flagged": n1, "n_unflagged": n0, "coef": None, "stat": None, "p_one_sided": None}
    if n1 == 0 or n0 == 0:
        return out
    m1 = sum(v for v, f in zip(y, flag) if f) / n1
    m0 = sum(v for v, f in zip(y, flag) if not f) / n0
    out.update({"mean_flagged": m1, "mean_unflagged": m0, "coef": m1 - m0})
    if n1 < MIN_GROUP or n0 < MIN_GROUP:
        return out
    resid = [v - (m1 if f else m0) for v, f in zip(y, flag)]
    # Score vectors g_t = x_t * u_t with x_t = (1, flag_t).
    g = [(u, u * f) for u, f in zip(resid, flag)]

    def cov(k: int) -> list[list[float]]:
        s = [[0.0, 0.0], [0.0, 0.0]]
        for i in range(k, n):
            for a in range(2):
                for b in range(2):
                    s[a][b] += g[i][a] * g[i - k][b]
        return s

    s0 = cov(0)
    meat = [[s0[a][b] for b in range(2)] for a in range(2)]
    for k in range(1, min(lag, n - 1) + 1):
        w = 1.0 - k / (lag + 1.0)
        sk = cov(k)
        for a in range(2):
            for b in range(2):
                meat[a][b] += w * (sk[a][b] + sk[b][a])
    # (X'X)^-1 for X = [1, flag]
    det = n * n1 - n1 * n1
    inv = [[n1 / det, -n1 / det], [-n1 / det, n / det]]
    var_b1 = sum(inv[1][a] * meat[a][b] * inv[b][1] for a in range(2) for b in range(2))
    if var_b1 <= 0.0:
        return out
    stat = (m1 - m0) / math.sqrt(var_b1)
    out.update({"stat": stat, "p_one_sided": student_t_sf(stat, n - 2)})
    return out


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


def add_months(ym: str, k: int) -> str:
    y, m = int(ym[:4]), int(ym[5:7])
    idx = y * 12 + (m - 1) + k
    return f"{idx // 12}-{idx % 12 + 1:02d}"


def month_end(ym: str) -> str:
    first_next = dt.date.fromisoformat(add_months(ym, 1) + "-01")
    return (first_next - dt.timedelta(days=1)).isoformat()


def load_daily_prices(path: Path) -> dict[str, list[tuple[str, float]]]:
    out: dict[str, list[tuple[str, float]]] = {}
    with path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            out.setdefault(row["series"], []).append((row["date"], float(row["usd_per_bbl"])))
    for series in out.values():
        series.sort()
    return out


def load_steo_vintages(path: Path) -> dict[str, dict[str, Any]]:
    """{vintage: {"release_date": ..., "WTI": {month: value}, "BRENT": {...}}}"""
    out: dict[str, dict[str, Any]] = {}
    with path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            v = out.setdefault(row["vintage"], {"release_date": row["release_date"], "WTI": {}, "BRENT": {}})
            v[row["series"]][row["month"]] = float(row["usd_per_bbl"])
    return out


def load_policy_events(path: Path) -> list[dict[str, Any]]:
    """One event per (class, date); a month-precision event covers the whole month."""
    raw = json.loads(path.read_text(encoding="utf-8"))["events"]
    seen: set[tuple[str, str]] = set()
    events = []
    for e in raw:
        cls = e["class"]
        if cls not in EVENT_CLASSES:
            raise ValueError(f"unknown event class {cls!r} in {e.get('id')}")
        if not str(e.get("source_url", "")).startswith("http"):
            raise ValueError(f"event {e.get('id')} has no source URL")
        key = (cls, e["date"])
        if key in seen:
            continue
        seen.add(key)
        if len(e["date"]) == 7:
            start, end = e["date"] + "-01", month_end(e["date"])
        else:
            start = end = e["date"]
        events.append({"id": e["id"], "class": cls, "start": start, "end": end})
    return sorted(events, key=lambda ev: ev["start"])


def monthly_averages(daily: Sequence[tuple[str, float]]) -> dict[str, float]:
    """Mean of daily prices by month, for months that are complete in the series."""
    if not daily:
        return {}
    last_month = daily[-1][0][:7]
    sums: dict[str, list[float]] = {}
    for date, value in daily:
        sums.setdefault(date[:7], []).append(value)
    return {ym: sum(v) / len(v) for ym, v in sums.items() if ym < last_month}


# ---------------------------------------------------------------------------
# Forecast table
# ---------------------------------------------------------------------------


def snapshot_window(spot: Sequence[tuple[str, float]], release_date: str) -> list[str]:
    """The five most recent spot dates strictly before the release date."""
    dates = [d for d, _ in spot if d < release_date]
    return dates[-WINDOW_DAYS:]


def build_forecast_rows(
    steo: dict[str, dict[str, Any]],
    prices: dict[str, list[tuple[str, float]]],
) -> list[dict[str, Any]]:
    """One row per (vintage, horizon) with whatever forecasts and outcome exist."""
    wti_spot = prices.get("RWTC", [])
    brent_spot = prices.get("RBRTE", [])
    wti_actual = monthly_averages(wti_spot)
    brent_actual = monthly_averages(brent_spot)
    wti_by_date = dict(wti_spot)
    contracts = {k: dict(prices.get(f"RCLC{k}", [])) for k in FUTURES_HORIZONS}
    horizons = sorted(set(STEO_HORIZONS) | set(FUTURES_HORIZONS))

    rows: list[dict[str, Any]] = []
    for vintage in sorted(steo):
        v = steo[vintage]
        release = v["release_date"]
        origin_month = release[:7]
        window = snapshot_window(wti_spot, release)
        if len(window) < WINDOW_DAYS:
            continue
        window_end = window[-1]
        nochange = sum(wti_by_date[d] for d in window) / WINDOW_DAYS
        late = window_end[:7] != origin_month and window_end[:7] != add_months(origin_month, -1)
        late = late or (window_end[:7] == origin_month and int(window_end[8:10]) > LAST_WINDOW_DAY_OF_MONTH)
        b_window = snapshot_window(brent_spot, release)
        b_by_date = dict((d, p) for d, p in brent_spot if b_window and d >= b_window[0] and d <= b_window[-1])
        brent_nochange = sum(b_by_date[d] for d in b_window) / len(b_window) if len(b_window) == WINDOW_DAYS else None
        for h in horizons:
            target = add_months(origin_month, h)
            futures = None
            if h in contracts and not late:
                vals = [contracts[h].get(d) for d in window]
                if all(x is not None for x in vals):
                    futures = sum(vals) / WINDOW_DAYS  # type: ignore[arg-type]
            rows.append(
                {
                    "vintage": vintage,
                    "release_date": release,
                    "window_end": window_end,
                    "late_window": late,
                    "h": h,
                    "target": target,
                    "actual": wti_actual.get(target),
                    "steo": v["WTI"].get(target),
                    "futures": futures,
                    "nochange": nochange,
                    "brent_actual": brent_actual.get(target),
                    "brent_steo": v["BRENT"].get(target),
                    "brent_nochange": brent_nochange,
                }
            )
    return rows


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------


def _losses(rows: Sequence[dict[str, Any]], a: str, b: str, actual: str, log: bool) -> tuple[list[float], list[float], int]:
    la, lb, dropped = [], [], 0
    for r in rows:
        fa, fb, y = r[a], r[b], r[actual]
        if log:
            if min(fa, fb, y) <= 0:
                dropped += 1
                continue
            la.append((math.log(fa) - math.log(y)) ** 2)
            lb.append((math.log(fb) - math.log(y)) ** 2)
        else:
            la.append((fa - y) ** 2)
            lb.append((fb - y) ** 2)
    return la, lb, dropped


def compare(rows: Sequence[dict[str, Any]], a: str, b: str, h: int, actual: str = "actual") -> dict[str, Any]:
    """Paired comparison of forecaster `a` with `b` at horizon `h` on rows where both exist."""
    use = [r for r in rows if r["h"] == h and r[a] is not None and r[b] is not None and r[actual] is not None]
    use.sort(key=lambda r: r["release_date"])
    out: dict[str, Any] = {"a": a, "b": b, "h": h, "n": len(use)}
    if not use:
        return out
    out["first_origin"], out["last_origin"] = use[0]["vintage"], use[-1]["vintage"]
    for name, log in (("usd", False), ("log", True)):
        la, lb, dropped = _losses(use, a, b, actual, log)
        n = len(la)
        msfe_a, msfe_b = sum(la) / n, sum(lb) / n
        dm = diebold_mariano(la, lb, h)
        out[name] = {
            "n": n,
            "dropped_nonpositive": dropped,
            "msfe_a": msfe_a,
            "msfe_b": msfe_b,
            "ratio": msfe_a / msfe_b if msfe_b > 0 else None,
            "dm_stat": dm["stat"],
            "dm_p": dm["p_two_sided"],
        }
    for key in (a, b):
        errs = [r[key] - r[actual] for r in use]
        out[f"bias_{key}"] = sum(errs) / len(errs)
        out[f"rmse_{key}"] = math.sqrt(sum(e * e for e in errs) / len(errs))
    return out


def subperiod_ratio(rows: Sequence[dict[str, Any]], a: str, b: str, h: int, early: bool) -> dict[str, Any]:
    use = [
        r
        for r in rows
        if r["h"] == h
        and r[a] is not None
        and r[b] is not None
        and r["actual"] is not None
        and ((r["vintage"] < SPLIT_FIRST_LATE_ORIGIN) == early)
    ]
    la, lb, _ = _losses(use, a, b, "actual", False)
    ratio = (sum(la) / sum(lb)) if la and sum(lb) > 0 else None
    return {"n": len(la), "ratio": ratio}


def flag_rows(rows: Sequence[dict[str, Any]], events: Sequence[dict[str, Any]]) -> None:
    """Add `flag_any`, `flag_SPR`, ... : an event after the window and by the end of the target month."""
    for r in rows:
        lo, hi = r["window_end"], month_end(r["target"])
        for cls in EVENT_CLASSES:
            r[f"flag_{cls}"] = int(any(e["class"] == cls and e["end"] > lo and e["start"] <= hi for e in events))
        r["flag_any"] = int(any(r[f"flag_{cls}"] for cls in EVENT_CLASSES))


def overlay(rows: Sequence[dict[str, Any]], h: int, flag: str) -> dict[str, Any]:
    """H1: the futures' edge over STEO (log squared-error gap) is larger in flagged windows."""
    use = [r for r in rows if r["h"] == h and r["steo"] is not None and r["futures"] is not None and r["actual"] is not None]
    use = [r for r in use if min(r["steo"], r["futures"], r["actual"]) > 0]
    use.sort(key=lambda r: r["release_date"])
    out: dict[str, Any] = {"h": h, "flag": flag, "n": len(use)}
    if not use:
        return out
    flags = [r[flag] for r in use]
    d_log = [(math.log(r["steo"] / r["actual"])) ** 2 - (math.log(r["futures"] / r["actual"])) ** 2 for r in use]
    out["test_log"] = hac_dummy_regression(d_log, flags, h)
    d_usd = [(r["steo"] - r["actual"]) ** 2 - (r["futures"] - r["actual"]) ** 2 for r in use]
    out["test_usd"] = hac_dummy_regression(d_usd, flags, h)
    for label, want in (("flagged", 1), ("unflagged", 0)):
        grp = [r for r in use if r[flag] == want]
        entry: dict[str, Any] = {"n": len(grp)}
        if grp:
            for name, log in (("usd", False), ("log", True)):
                lf, ls, _ = _losses(grp, "futures", "steo", "actual", log)
                entry[f"ratio_{name}"] = sum(lf) / sum(ls) if sum(ls) > 0 else None
                entry[f"msfe_steo_{name}"] = sum(ls) / len(ls)
                entry[f"msfe_futures_{name}"] = sum(lf) / len(lf)
        out[label] = entry
    return out


def case_2026(steo: dict[str, dict[str, Any]], prices: dict[str, list[tuple[str, float]]]) -> dict[str, Any]:
    """Numbers for the 2026 case study that come straight from the cached EIA files."""
    out: dict[str, Any] = {"monthly": [], "vintages": []}
    brent = [(d, p) for d, p in prices.get("RBRTE", []) if d.startswith("2026")]
    wti = [(d, p) for d, p in prices.get("RWTC", []) if d.startswith("2026")]
    if not brent:
        return out
    b_avg, w_avg = monthly_averages(prices["RBRTE"]), monthly_averages(prices["RWTC"])
    d_avg = monthly_averages(prices.get(DIESEL_SERIES, []))  # dollars per gallon
    for m in range(1, 13):
        ym = f"2026-{m:02d}"
        if ym in b_avg:
            diesel_bbl = d_avg[ym] * GALLONS_PER_BARREL if ym in d_avg else None
            out["monthly"].append(
                {
                    "month": ym,
                    "brent": b_avg[ym],
                    "wti": w_avg.get(ym),
                    "diesel_per_bbl": diesel_bbl,
                    "diesel_crack": diesel_bbl - b_avg[ym] if diesel_bbl is not None else None,
                }
            )
    base = [d_avg[k] * GALLONS_PER_BARREL - b_avg[k] for k in d_avg if k.startswith("2025") and k in b_avg]
    out["diesel_crack_2025_mean"] = sum(base) / len(base) if base else None
    base_bw = [b_avg[k] - w_avg[k] for k in b_avg if k.startswith("2025") and k in w_avg]
    out["brent_minus_wti_2025_mean"] = sum(base_bw) / len(base_bw) if base_bw else None
    diesel_2026 = [(d, p * GALLONS_PER_BARREL) for d, p in prices.get(DIESEL_SERIES, []) if d.startswith("2026")]
    if diesel_2026:
        dpk = max(diesel_2026, key=lambda t: t[1])
        out["diesel_peak"] = {"date": dpk[0], "usd_per_bbl": dpk[1]}
        out["days_diesel_above_200"] = sum(1 for _, p in diesel_2026 if p > 200)
    peak = max(brent, key=lambda t: t[1])
    out["brent_peak"] = {"date": peak[0], "usd": peak[1]}
    if wti:
        wpeak = max(wti, key=lambda t: t[1])
        out["wti_peak"] = {"date": wpeak[0], "usd": wpeak[1]}
    pre = [(d, p) for d, p in brent if d < "2026-02-28"]
    if pre:
        out["brent_prewar"] = {"date": pre[-1][0], "usd": pre[-1][1]}
    out["brent_latest"] = {"date": brent[-1][0], "usd": brent[-1][1]}
    out["days_brent_above_150"] = sum(1 for _, p in brent if p > 150)
    for vintage in sorted(v for v in steo if v.startswith("2026")):
        v = steo[vintage]
        window = snapshot_window(prices["RBRTE"], v["release_date"])
        by_date = dict(prices["RBRTE"])
        spot = sum(by_date[d] for d in window) / len(window) if window else None
        origin = v["release_date"][:7]
        entry: dict[str, Any] = {"vintage": vintage, "release_date": v["release_date"], "brent_spot_window": spot}
        for h in (1, 3):
            t = add_months(origin, h)
            entry[f"steo_h{h}"] = v["BRENT"].get(t)
            entry[f"actual_h{h}"] = b_avg.get(t)
            entry[f"target_h{h}"] = t
        path = [val for ym, val in v["BRENT"].items() if ym >= origin]
        entry["steo_path_max"] = max(path) if path else None
        out["vintages"].append(entry)
    return out


def run_oil_study(oil_dir: Path = OIL_DIR) -> dict[str, Any] | None:
    """Score everything in the SPEC. Returns None when the data files are absent."""
    prices_path = oil_dir / "eia_daily_prices.csv"
    steo_path = oil_dir / "steo_crude_price_vintages.csv"
    if not prices_path.exists() or not steo_path.exists():
        return None
    prices = load_daily_prices(prices_path)
    steo = load_steo_vintages(steo_path)
    rows = build_forecast_rows(steo, prices)

    study: dict[str, Any] = {
        "evidence_tier": EVIDENCE_TIER,
        "spec": "docs/SPEC-oil-experts-vs-futures.md",
        "n_vintages": len(steo),
        "first_vintage": min(steo),
        "last_vintage": max(steo),
        "last_spot_date": prices["RWTC"][-1][0],
        "last_futures_date": prices["RCLC1"][-1][0] if prices.get("RCLC1") else None,
        "late_window_vintages": sorted({r["vintage"] for r in rows if r["late_window"]}),
    }
    study["steo_vs_nochange"] = [compare(rows, "steo", "nochange", h) for h in STEO_HORIZONS]
    study["futures_vs_nochange"] = [compare(rows, "futures", "nochange", h) for h in FUTURES_HORIZONS]
    study["futures_vs_steo"] = [compare(rows, "futures", "steo", h) for h in FUTURES_HORIZONS]
    study["brent_steo_vs_nochange"] = [
        compare(rows, "brent_steo", "brent_nochange", h, actual="brent_actual") for h in STEO_HORIZONS
    ]
    # STEO vs no-change restricted to the origins that also have futures, so the three line up.
    common = [r for r in rows if r["futures"] is not None]
    study["steo_vs_nochange_futures_sample"] = [compare(common, "steo", "nochange", h) for h in FUTURES_HORIZONS]
    study["subperiods"] = [
        {
            "h": h,
            "pair": f"{a} / {b}",
            "to_2014": subperiod_ratio(rows, a, b, h, True),
            "from_2015": subperiod_ratio(rows, a, b, h, False),
        }
        for h in OVERLAY_HORIZONS
        for a, b in (("futures", "nochange"), ("steo", "nochange"), ("futures", "steo"))
    ]

    events_path = oil_dir / "policy_events.json"
    if events_path.exists():
        events = load_policy_events(events_path)
        flag_rows(rows, events)
        study["events"] = {
            "n": len(events),
            "by_class": {c: sum(1 for e in events if e["class"] == c) for c in EVENT_CLASSES},
            "first": events[0]["start"],
            "last": events[-1]["start"],
        }
        study["overlay"] = [overlay(rows, h, f) for h in OVERLAY_HORIZONS for f in ("flag_any", "flag_SPR", "flag_OPEC")]
    study["case_2026"] = case_2026(steo, prices)
    return study


def fomc_surprise_count(path: Path = REPO_ROOT / "data" / "fomc" / "surprise_evidence.json") -> dict[str, Any] | None:
    """Count scheduled FOMC decisions that went against a sourced market probability of 80% or more.

    A meeting enters the count when it was scheduled and a dated news report gives the market
    probability of the outcome that happened. It is "against" when that probability is 0.20 or
    less. The probabilities are single facts cited from news reports, not a redistributed series.
    """
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    counted = [
        m
        for m in data["meetings"]
        if m.get("scheduled") and isinstance(m.get("market_prob_of_actual_outcome"), (int, float))
    ]
    counted.sort(key=lambda m: m["date"])
    window = [m for m in counted if m["date"] >= "2025-01-01"]
    against = [m for m in window if m["market_prob_of_actual_outcome"] <= 0.20]
    favoured_80 = [m for m in window if m["market_prob_of_actual_outcome"] >= 0.80]
    return {
        "evidence_tier": EVIDENCE_TIER,
        "window": f"{window[0]['date']} to {window[-1]['date']}" if window else None,
        "n_meetings": len(window),
        "n_priced_80_or_more_and_happened": len(favoured_80),
        "n_no_outcome_at_80": len(window) - len(favoured_80) - len(against),
        "n_against_80": len(against),
        "meetings": [
            {
                "date": m["date"],
                "decision": m["decision"],
                "prob": m["market_prob_of_actual_outcome"],
                "prob_measured": m.get("prob_measured"),
                "prob_source": m.get("prob_source"),
                "prob_source_url": m.get("prob_source_url"),
            }
            for m in window
        ],
        "earlier_cases": [
            {
                "date": m["date"],
                "decision": m["decision"],
                "prob": m["market_prob_of_actual_outcome"],
                "prob_measured": m.get("prob_measured"),
                "note": m.get("note"),
                "prob_source_url": m.get("prob_source_url"),
            }
            for m in counted
            if m["date"] < "2025-01-01"
        ],
        "cme_terms": data.get("cme_fedwatch_terms", {}).get("summary"),
    }
