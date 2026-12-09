"""Download the EIA files behind the oil study and write tidy CSVs.

Run by hand, never by the pipeline or the tests:

    python scripts/fetch_oil_data.py            # download what is missing, then extract
    python scripts/fetch_oil_data.py --extract  # re-extract from the raw cache only

Needs `xlrd` (for .xls) and `openpyxl` (for .xlsx); the scoring code needs neither.

Polite by construction: one request a second, an identified User-Agent, files already in
`data/oil/raw/` are not requested again, and any HTTP error stops the run (no retry loop).
The raw workbooks stay out of git (about 270 MB); `data/oil/sources.json` records the URL,
fetch date, size and SHA-256 of each.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "data" / "oil"
RAW = OUT / "raw"
USER_AGENT = "macro-market-calibration 70870645+SamuelJWebber@users.noreply.github.com"
ARCHIVE_PAGE = "https://www.eia.gov/outlooks/steo/outlook.php"
ARCHIVE_BASE = "https://www.eia.gov/outlooks/steo/"
PRICE_SERIES = {
    "RWTC": "Cushing, OK WTI spot price FOB",
    "RBRTE": "Europe Brent spot price FOB",
    "RCLC1": "Cushing, OK crude oil future contract 1",
    "RCLC2": "Cushing, OK crude oil future contract 2",
    "RCLC3": "Cushing, OK crude oil future contract 3",
    "RCLC4": "Cushing, OK crude oil future contract 4",
}
PRICE_URL = "https://www.eia.gov/dnav/pet/hist_xls/{key}d.xls"
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
STEO_CODES = {"WTIPUUS": "WTI", "BREPUUS": "BRENT"}
PAUSE_SECONDS = 1.0


def fetch(url: str, dest: Path) -> bool:
    """Download `url` to `dest` unless it is already cached. Returns True when a request was made."""
    if dest.exists() and dest.stat().st_size > 0:
        return False
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:  # an HTTP error raises and stops the run
        data = resp.read()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    time.sleep(PAUSE_SECONDS)
    return True


def load_manifest() -> dict[str, dict]:
    path = OUT / "sources.json"
    if path.exists():
        return {e["file"]: e for e in json.loads(path.read_text(encoding="utf-8"))["files"]}
    return {}


def record(manifest: dict[str, dict], name: str, url: str, path: Path, fetched_now: bool, extra: dict | None = None) -> None:
    data = path.read_bytes()
    entry = manifest.get(name, {})
    if fetched_now or "fetched" not in entry:
        entry["fetched"] = dt.date.today().isoformat()
    entry.update({"file": name, "url": url, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    if extra:
        entry.update(extra)
    manifest[name] = entry


def parse_archive_page(html: str) -> list[dict]:
    """Rows of the archive table: vintage month, release date and workbook link."""
    rows = []
    date_cell = re.compile(r"<td>\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*</td>")  # EIA pads some dates and not others
    link = re.compile(r'href="(archives/([a-z]{3})(\d{2})_base\.xlsx?)"')
    for block in html.split("</tr>"):  # rows end with </tr>; three 2019 rows have no opening tag
        m_link = link.search(block)
        dates = list(date_cell.finditer(block[: m_link.start()])) if m_link else []
        m_date = dates[-1] if dates else None
        if not m_link or not m_date:
            continue
        href, mon, yy = m_link.groups()
        mm, dd, yyyy = m_date.groups()
        rows.append({"vintage": f"20{yy}-{MONTHS[mon]:02d}", "release_date": f"{yyyy}-{int(mm):02d}-{int(dd):02d}", "href": href})
    return sorted(rows, key=lambda r: r["vintage"])


def _rows(path: Path):
    """Yield (sheet name, list of rows) for either workbook format."""
    if path.suffix == ".xlsx":
        import openpyxl

        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        for ws in wb.worksheets:
            yield ws.title, [list(r) for r in ws.iter_rows(values_only=True)]
    else:
        import xlrd

        wb = xlrd.open_workbook(str(path), logfile=open(__import__("os").devnull, "w"))
        for ws in wb.sheets():
            yield ws.name, [ws.row_values(i) for i in range(ws.nrows)]


def _month_columns(rows: list[list], code_row: int) -> dict[int, str]:
    """Map column index to YYYY-MM from the header above a data row.

    Two layouts exist: a `DATEX` row of yyyymm numbers (2004 to 2006), and a year row over a
    month-name row (`2tab`, later vintages).
    """
    for r in range(code_row - 1, -1, -1):
        row = rows[r]
        if row and str(row[0]).strip() == "DATEX":
            out = {}
            for c, v in enumerate(row):
                if isinstance(v, (int, float)) and 190001 <= v <= 210012:
                    out[c] = f"{int(v) // 100}-{int(v) % 100:02d}"
            return out
        names = [str(v).strip().lower()[:3] if isinstance(v, str) else "" for v in row]
        if sum(n in MONTHS for n in names) >= 12 and r >= 1:
            years = rows[r - 1]
            out, year = {}, None
            for c, n in enumerate(names):
                yv = years[c] if c < len(years) else None
                if isinstance(yv, (int, float)) and 1990 <= yv <= 2100:
                    year = int(yv)
                if n in MONTHS and year is not None:
                    out[c] = f"{year}-{MONTHS[n]:02d}"
            return out
    return {}


def extract_steo(path: Path) -> dict[str, dict[str, float]]:
    """Return {series: {YYYY-MM: value}} for the crude price rows of one workbook."""
    found: dict[str, dict[str, float]] = {}
    for _name, rows in _rows(path):
        for i, row in enumerate(rows):
            code = str(row[0]).strip() if row and row[0] is not None else ""
            if code in STEO_CODES and STEO_CODES[code] not in found:
                cols = _month_columns(rows, i)
                vals = {}
                for c, ym in cols.items():
                    v = row[c] if c < len(row) else None
                    if isinstance(v, (int, float)):
                        vals[ym] = float(v)
                if len(vals) >= 12:
                    found[STEO_CODES[code]] = vals
        if len(found) == len(STEO_CODES):
            break
    return found


def extract_prices(path: Path) -> list[tuple[str, float]]:
    import xlrd

    wb = xlrd.open_workbook(str(path))
    ws = wb.sheet_by_name("Data 1")
    out = []
    for i in range(3, ws.nrows):
        d, v = ws.row_values(i)[:2]
        if isinstance(d, float) and isinstance(v, float):
            date = xlrd.xldate_as_datetime(d, wb.datemode).date().isoformat()
            out.append((date, v))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--extract", action="store_true", help="do not download; re-extract from the raw cache")
    args = ap.parse_args(argv)

    RAW.mkdir(parents=True, exist_ok=True)
    manifest = load_manifest()

    page = RAW / "steo_outlook.html"
    if not args.extract:
        record(manifest, page.name, ARCHIVE_PAGE, page, fetch(ARCHIVE_PAGE, page))
    vintages = parse_archive_page(page.read_text(encoding="utf-8", errors="replace"))
    print(f"archive page lists {len(vintages)} workbooks, {vintages[0]['vintage']} to {vintages[-1]['vintage']}")

    for key in PRICE_SERIES:
        dest = RAW / f"{key}d.xls"
        url = PRICE_URL.format(key=key)
        if not args.extract:
            record(manifest, dest.name, url, dest, fetch(url, dest), {"series": key, "description": PRICE_SERIES[key]})
    for v in vintages:
        dest = RAW / Path(v["href"]).name
        url = ARCHIVE_BASE + v["href"]
        if not args.extract:
            made = fetch(url, dest)
            record(manifest, dest.name, url, dest, made, {"vintage": v["vintage"], "release_date": v["release_date"]})
            if made:
                print("fetched", dest.name, flush=True)

    # Daily prices: one long CSV.
    with (OUT / "eia_daily_prices.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["series", "date", "usd_per_bbl"])
        for key in PRICE_SERIES:
            for date, value in extract_prices(RAW / f"{key}d.xls"):
                w.writerow([key, date, f"{value:.2f}"])

    # STEO forecasts: every month each vintage reports, history and forecast alike.
    problems = []
    with (OUT / "steo_crude_price_vintages.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["vintage", "release_date", "series", "month", "usd_per_bbl"])
        for v in vintages:
            series = extract_steo(RAW / Path(v["href"]).name)
            if "WTI" not in series:
                problems.append(v["vintage"])
            for name in ("WTI", "BRENT"):
                for ym, value in sorted(series.get(name, {}).items()):
                    w.writerow([v["vintage"], v["release_date"], name, ym, f"{value:.4f}"])
    if problems:
        print("no WTI row found in:", ", ".join(problems))

    (OUT / "sources.json").write_text(
        json.dumps(
            {
                "publisher": "U.S. Energy Information Administration",
                "note": "Raw files are cached in data/oil/raw/ and not committed. EIA data are U.S. government works in the public domain.",
                "user_agent_form": "<project name> <no-reply contact address>",
                "files": [manifest[k] for k in sorted(manifest)],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print("wrote", OUT / "eia_daily_prices.csv", "and", OUT / "steo_crude_price_vintages.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
