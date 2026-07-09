"""Upload the scraped menu data to a properly formatted Google Sheet.

Prerequisites (one-time, ~2 minutes):
  1. pip install gspread google-auth
  2. Create a Google Cloud service account with the "Google Sheets API" and
     "Google Drive API" enabled, and download its JSON key.
     (console.cloud.google.com -> APIs & Services -> Credentials)
  3. Run:  python upload_to_google_sheets.py --creds path\to\key.json ^
               --share you@example.com

The script creates (or reuses) a spreadsheet named "Islamabad Food Chains -
Menu Data" with three formatted tabs:
  * "Menu Data"  - one row per menu item, frozen/bold header, filter, banding
  * "Summary"    - per-chain item counts, price stats, rating
  * "About"      - source notes and scrape timestamp

Alternative without a service account: open sheets.google.com -> Blank ->
File -> Import -> Upload -> output/menus_islamabad.xlsx -> Replace
spreadsheet. The xlsx already carries the same formatting.
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

TITLE = "Islamabad Food Chains - Menu Data"
SHEET_ID = "1xzddKd1LwWVULbtkILh8UQJ7ZxaKRiNz938JPbDfQSY"
MASTER = Path(__file__).parent / "output" / "menus_master.csv"

HEADER = ["Chain", "Branch", "City", "Category", "Item Name", "Description",
          "Price (PKR)", "Original Price (PKR)", "Branch Rating", "Branch Reviews",
          "Source", "Source URL", "Scraped At"]
CSV_KEYS = ["chain", "branch", "city", "category", "item_name", "description",
            "price_pkr", "original_price_pkr", "rating", "reviews_count",
            "source", "source_url", "scraped_at"]


def load_rows() -> list[list]:
    with MASTER.open(encoding="utf-8-sig") as fh:
        raw = list(csv.DictReader(fh))
    rows = []
    for r in raw:
        row = []
        for k in CSV_KEYS:
            v = r.get(k, "")
            if k in ("price_pkr", "original_price_pkr", "rating") and v:
                try:
                    v = float(v)
                except ValueError:
                    pass
            elif k == "reviews_count" and v:
                try:
                    v = int(float(v))
                except ValueError:
                    pass
            row.append(v)
        rows.append(row)
    return rows


def summarise(rows: list[list]) -> list[list]:
    by_chain: dict[str, list[list]] = defaultdict(list)
    for r in rows:
        by_chain[r[0]].append(r)
    out = [["Chain", "Items", "Categories", "Min Price (PKR)",
            "Median Price (PKR)", "Max Price (PKR)", "Branch Rating", "Branch Reviews",
            "Source"]]
    import statistics
    for chain in sorted(by_chain):
        rs = by_chain[chain]
        prices = sorted(float(r[6]) for r in rs
                        if isinstance(r[6], (int, float)) and r[6])
        med = round(statistics.median(prices)) if prices else ""
        out.append([
            chain, len(rs), len({r[3] for r in rs}),
            min(prices) if prices else "", med, max(prices) if prices else "",
            rs[0][8], rs[0][9], rs[0][10],
        ])
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--creds", help="path to service-account JSON key")
    ap.add_argument("--share", action="append", default=[],
                    help="email(s) to share the sheet with (repeatable)")
    args = ap.parse_args()

    try:
        import gspread
        from gspread.utils import rowcol_to_a1
    except ImportError:
        print("pip install gspread google-auth  # then re-run", file=sys.stderr)
        return 1

    gc = gspread.service_account(filename=args.creds) if args.creds \
        else gspread.service_account()

    rows = load_rows()
    summary = summarise(rows)
    about = [
        ["Islamabad Food Chains - Menu Scrape"],
        ["Generated", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")],
        ["Chains", len({r[0] for r in rows})],
        ["Menu items", len(rows)],
        [""],
        ["Sources: official ordering APIs/websites (Broadway Pizza, Tehzeeb "
         "Bakers) and foodpanda.pk Islamabad branch listings (all other "
         "chains). Ratings are vendor-level foodpanda ratings."],
        ["Prices are PKR delivery-menu prices at scrape time."],
    ]

    sh = gc.open_by_key(SHEET_ID)

    def upsert(name: str, values: list[list], ncols: int) -> "gspread.Worksheet":
        try:
            ws = sh.worksheet(name)
            ws.clear()
            ws.resize(rows=max(len(values) + 10, 50), cols=ncols)
        except gspread.WorksheetNotFound:
            ws = sh.add_worksheet(name, rows=max(len(values) + 10, 50),
                                  cols=ncols)
        ws.update(values, "A1")
        return ws

    ws_data = upsert("Menu Data", [HEADER] + rows, len(HEADER))
    ws_sum = upsert("Summary", summary, len(summary[0]))
    upsert("About", about, 3)

    # drop the default empty sheet if present
    try:
        default = sh.worksheet("Sheet1")
        if default.row_count and not default.get_values("A1"):
            sh.del_worksheet(default)
    except gspread.WorksheetNotFound:
        pass

    # formatting: frozen bold header, filter, sensible widths, banding
    for ws, ncols in ((ws_data, len(HEADER)), (ws_sum, len(summary[0]))):
        ws.freeze(rows=1)
        ws.format(f"A1:{rowcol_to_a1(1, ncols)}", {
            "textFormat": {"bold": True,
                           "foregroundColor": {"red": 1, "green": 1, "blue": 1}},
            "backgroundColor": {"red": 0.15, "green": 0.34, "blue": 0.24},
            "horizontalAlignment": "CENTER",
        })
        ws.set_basic_filter(f"A1:{rowcol_to_a1(ws.row_count, ncols)}")
    widths = [130, 170, 90, 160, 240, 380, 100, 120, 70, 90, 170, 260, 140]
    reqs = [{
        "updateDimensionProperties": {
            "range": {"sheetId": ws_data.id, "dimension": "COLUMNS",
                      "startIndex": i, "endIndex": i + 1},
            "properties": {"pixelSize": w}, "fields": "pixelSize"}}
        for i, w in enumerate(widths)]
    reqs.append({"addBanding": {"bandedRange": {
        "range": {"sheetId": ws_data.id, "startRowIndex": 0,
                  "startColumnIndex": 0, "endColumnIndex": len(HEADER)},
        "rowProperties": {
            "headerColor": {"red": 0.15, "green": 0.34, "blue": 0.24},
            "firstBandColor": {"red": 1, "green": 1, "blue": 1},
            "secondBandColor": {"red": 0.94, "green": 0.97, "blue": 0.95}},
    }}})
    try:
        sh.batch_update({"requests": reqs})
    except Exception as exc:  # noqa: BLE001 - banding may already exist on re-run
        print(f"(non-fatal formatting step skipped: {exc})", file=sys.stderr)

    for email in args.share:
        sh.share(email, perm_type="user", role="writer")

    print("Spreadsheet ready:", sh.url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
