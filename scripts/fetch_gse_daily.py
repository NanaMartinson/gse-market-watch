"""
GSE Daily Share Price Fetcher

Pulls the official "Daily Shares & ETFs" table from the Ghana Stock Exchange
website (https://gse.com.gh/trading-and-data/) and adds every trading day that
is newer than the latest date already in seeds/ to the per-stock seed CSVs.

The table on the GSE site is a wpDataTables table (id 39) loaded through
WordPress admin-ajax. This script:
  1. loads the Trading & Data page to read the table's public nonce,
  2. requests the table newest-first, 500 rows at a time,
  3. stops once it reaches a date already in the seeds,
  4. prepends the new rows to seeds/<SYMBOL>.csv (newest on top), creating a
     seed file for any newly listed share code.

Usage:
    python scripts/fetch_gse_daily.py            # fetch everything new
    python scripts/fetch_gse_daily.py --since 25/09/2026
    python scripts/fetch_gse_daily.py --file "Daily Shares.csv"   # import a CSV
                                                 # downloaded from the GSE site

Exits with status 1 if the GSE site cannot be reached (for example if its
security check blocks the request), so the GitHub Action shows a failure
instead of silently publishing stale data.
"""

import argparse
import csv
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests

SCRIPT_DIR = Path(__file__).parent.resolve()
PROJECT_ROOT = SCRIPT_DIR.parent
SEEDS_FOLDER = PROJECT_ROOT / "seeds"

PAGE_URL = "https://gse.com.gh/trading-and-data/"
AJAX_URL = "https://gse.com.gh/wp-admin/admin-ajax.php"
TABLE_ID = 39
PAGE_SIZE = 500
MAX_PAGES = 400  # safety stop (the full table is ~190k rows)

SEED_COLUMNS = [
    "Daily Date",
    "Share Code",
    "Year High (GH¢)",
    "Year Low (GH¢)",
    "Previous Closing Price - VWAP (GH¢)",
    "Opening Price (GH¢)",
    "Last Transaction Price (GH¢)",
    "Closing Price - VWAP (GH¢)",
    "Price Change (GH¢)",
    "Closing Bid Price (GH¢)",
    "Closing Offer Price (GH¢)",
    "Total Shares Traded",
    "Total Value Traded (GH¢)",
]

# Column names the wpDataTables endpoint expects, in table order.
# Index 0 is the hidden row id; indexes 1-13 match SEED_COLUMNS.
WDT_COLUMN_NAMES = [
    "wdt_ID", "dailydate", "sharecode", "yearhigh", "yearlow",
    "previousclosingprice", "openingprice", "lasttransactionprice",
    "closingprice", "pricechange", "closingbidprice", "closingofferprice",
    "totalsharestraded", "totalvaluetraded",
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


def parse_date(value):
    return datetime.strptime(value.strip(), "%d/%m/%Y").date()


def clean_symbol(symbol):
    """GSE marks some codes with asterisks (e.g. **ALW**, PBC**)."""
    return str(symbol).replace("*", "").strip().upper()


def latest_seed_date():
    """Most recent Daily Date found in any seed CSV."""
    latest = None
    for f in SEEDS_FOLDER.glob("*.csv"):
        try:
            dates = pd.read_csv(f, usecols=["Daily Date"])["Daily Date"]
        except Exception:
            continue
        parsed = pd.to_datetime(dates, format="%d/%m/%Y", errors="coerce").dropna()
        if not parsed.empty:
            d = parsed.max().date()
            latest = d if latest is None or d > latest else latest
    return latest


def get_nonce(session):
    resp = session.get(PAGE_URL, timeout=60)
    if resp.status_code != 200 or "wdtNonce" not in resp.text:
        raise RuntimeError(
            f"Could not load {PAGE_URL} (HTTP {resp.status_code}). "
            "The GSE site may be showing a security check to automated requests."
        )
    for pattern in (
        rf'id="wdtNonceFrontendServerSide_{TABLE_ID}"[^>]*value="([^"]+)"',
        rf'id="wdtNonceFrontendEdit_{TABLE_ID}"[^>]*value="([^"]+)"',
        rf'value="([^"]+)"[^>]*id="wdtNonceFrontend\w*_{TABLE_ID}"',
    ):
        m = re.search(pattern, resp.text)
        if m:
            return m.group(1)
    raise RuntimeError("Found the GSE page but not the table nonce.")


def build_payload(nonce, start, length, draw):
    payload = {
        "draw": draw,
        "start": start,
        "length": length,
        "order[0][column]": 1,
        "order[0][dir]": "desc",
        "search[value]": "",
        "search[regex]": "false",
        "wdtNonce": nonce,
        "sRangeSeparator": "|",
    }
    for i, name in enumerate(WDT_COLUMN_NAMES):
        payload[f"columns[{i}][data]"] = i
        payload[f"columns[{i}][name]"] = name
        payload[f"columns[{i}][searchable]"] = "true"
        payload[f"columns[{i}][orderable]"] = "true"
        payload[f"columns[{i}][search][value]"] = "|" if name == "dailydate" else ""
        payload[f"columns[{i}][search][regex]"] = "false"
    return payload


def fetch_rows_since(since):
    """Return GSE rows (lists of 13 strings) dated after `since`, newest first."""
    session = requests.Session()
    session.headers.update(HEADERS)
    nonce = get_nonce(session)

    rows = []
    for page in range(MAX_PAGES):
        payload = build_payload(nonce, page * PAGE_SIZE, PAGE_SIZE, page + 1)
        for attempt in range(3):
            try:
                resp = session.post(
                    AJAX_URL,
                    params={"action": "get_wdtable", "table_id": TABLE_ID},
                    data=payload,
                    headers={"Referer": PAGE_URL, "X-Requested-With": "XMLHttpRequest"},
                    timeout=90,
                )
                resp.raise_for_status()
                data = resp.json()["data"]
                break
            except Exception as exc:  # network error or non-JSON reply
                if attempt == 2:
                    raise RuntimeError(f"GSE table request failed: {exc}")
                time.sleep(5 * (attempt + 1))

        if not data:
            break
        reached_old = False
        for raw in data:
            row = [str(v if v is not None else "").strip() for v in raw[1:14]]
            try:
                day = parse_date(row[0])
            except ValueError:
                continue
            if since is not None and day <= since:
                reached_old = True
                continue
            rows.append(row)
        print(f"  page {page + 1}: {len(data)} rows (kept {len(rows)} so far)")
        if reached_old:
            break
        time.sleep(1)
    return rows


def seed_path_for(symbol):
    for f in SEEDS_FOLDER.glob("*.csv"):
        if f.stem.upper() == symbol:
            return f
    return SEEDS_FOLDER / f"{symbol}.csv"


def write_rows(rows):
    """Prepend new rows to each stock's seed file, newest first, no duplicates."""
    by_symbol = {}
    for row in rows:
        row[1] = clean_symbol(row[1])
        by_symbol.setdefault(row[1], []).append(row)

    for symbol, new_rows in sorted(by_symbol.items()):
        path = seed_path_for(symbol)
        existing = []
        if path.exists():
            with open(path, newline="", encoding="utf-8") as fh:
                reader = csv.reader(fh)
                next(reader, None)
                existing = [r for r in reader if r]
        have = {r[0] for r in existing}
        fresh = [r for r in new_rows if r[0] not in have]
        if not fresh:
            continue
        fresh.sort(key=lambda r: parse_date(r[0]), reverse=True)
        with open(path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(SEED_COLUMNS)
            writer.writerows(fresh + existing)
        print(f"  {symbol}: +{len(fresh)} day(s) -> {path.name}")


def read_csv_rows(path):
    """Rows from a Daily Shares CSV downloaded from the GSE site."""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.reader(fh)
        header = next(reader)
        if [h.strip() for h in header[:2]] != SEED_COLUMNS[:2]:
            raise ValueError(f"{path} does not look like a GSE Daily Shares CSV")
        return [[v.strip() for v in r[:13]] for r in reader if len(r) >= 13 and r[1].strip()]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--since", help="only add days after this date (DD/MM/YYYY)")
    parser.add_argument("--file", action="append", help="import a GSE Daily Shares CSV instead of fetching")
    args = parser.parse_args()

    if args.file:
        for path in args.file:
            rows = read_csv_rows(path)
            print(f"Importing {len(rows)} rows from {path}")
            write_rows(rows)
        return

    since = parse_date(args.since) if args.since else latest_seed_date()
    print(f"Latest date already in seeds: {since}")

    try:
        rows = fetch_rows_since(since)
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        sys.exit(1)

    if not rows:
        print("No new trading days on the GSE site.")
        return
    days = sorted({parse_date(r[0]) for r in rows})
    print(f"Fetched {len(rows)} rows covering {days[0]} to {days[-1]} ({len(days)} trading days)")
    write_rows(rows)


if __name__ == "__main__":
    main()
