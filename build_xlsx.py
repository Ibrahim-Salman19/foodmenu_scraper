"""Build a formatted, Google-Sheets-ready workbook from menus_master.csv.

Sheets:
  Menu Data - one row per item; frozen bold header, autofilter, banded rows,
              PKR number format, clickable source URLs.
  Summary   - per-chain stats computed with live Excel formulas over Menu Data.
  About     - provenance and column dictionary.

Run:  python build_xlsx.py   ->   output/menus_islamabad.xlsx
"""
from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

OUT = Path(__file__).parent / "output"
MASTER = OUT / "menus_master.csv"
XLSX = OUT / "menus_islamabad.xlsx"

FONT = "Arial"
GREEN = "26562E"       # header fill
GREEN_LIGHT = "EFF6F0"  # band
INK = "1A1A1A"

HEADERS = ["Chain", "Branch", "City", "Category", "Item Name", "Description",
           "Price (PKR)", "Original Price (PKR)", "Branch Rating", "Branch Reviews",
           "Source", "Source URL", "Scraped At"]
KEYS = ["chain", "branch", "city", "category", "item_name", "description",
        "price_pkr", "original_price_pkr", "rating", "reviews_count",
        "source", "source_url", "scraped_at"]
NUMERIC = {"price_pkr", "original_price_pkr", "rating", "reviews_count"}


def load() -> list[dict]:
    with MASTER.open(encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def style_header(ws, ncols: int) -> None:
    fill = PatternFill("solid", fgColor=GREEN)
    for c in range(1, ncols + 1):
        cell = ws.cell(row=1, column=c)
        cell.font = Font(name=FONT, bold=True, color="FFFFFF", size=11)
        cell.fill = fill
        cell.alignment = Alignment(horizontal="center", vertical="center",
                                   wrap_text=True)
    ws.row_dimensions[1].height = 30
    ws.freeze_panes = "A2"


def build_menu_sheet(wb: Workbook, rows: list[dict]) -> None:
    ws = wb.active
    ws.title = "Menu Data"
    ws.append(HEADERS)

    thin = Side(style="thin", color="D9D9D9")
    border = Border(bottom=thin)
    for r in rows:
        excel_row = []
        for k in KEYS:
            v = r.get(k, "")
            if k in NUMERIC and v not in ("", None):
                try:
                    v = float(v) if k in ("price_pkr", "original_price_pkr",
                                          "rating") else int(float(v))
                except ValueError:
                    pass
            excel_row.append(v)
        ws.append(excel_row)

    style_header(ws, len(HEADERS))
    nrows = len(rows) + 1

    # column formats
    widths = {"A": 20, "B": 24, "C": 12, "D": 22, "E": 34, "F": 52,
              "G": 13, "H": 17, "I": 9, "J": 10, "K": 22, "L": 40, "M": 15}
    for col, w in widths.items():
        ws.column_dimensions[col].width = w

    for row in ws.iter_rows(min_row=2, max_row=nrows, max_col=len(HEADERS)):
        for cell in row:
            cell.font = Font(name=FONT, size=10, color=INK)
            cell.border = border
            cell.alignment = Alignment(vertical="top")
        row[5].alignment = Alignment(vertical="top", wrap_text=True)  # Description
        for idx in (6, 7):  # prices
            row[idx].number_format = '#,##0;;-'
            row[idx].alignment = Alignment(vertical="top", horizontal="right")
        row[8].number_format = '0.0'  # rating
        row[8].alignment = Alignment(vertical="top", horizontal="center")
        row[9].number_format = '#,##0'  # reviews
        row[9].alignment = Alignment(vertical="top", horizontal="center")
        url = row[11].value
        if url:
            row[11].hyperlink = url
            row[11].font = Font(name=FONT, size=10, color="1155CC",
                                underline="single")

    ws.auto_filter.ref = f"A1:{get_column_letter(len(HEADERS))}{nrows}"
    table = Table(displayName="MenuData",
                  ref=f"A1:{get_column_letter(len(HEADERS))}{nrows}")
    table.tableStyleInfo = TableStyleInfo(
        name="TableStyleLight1", showRowStripes=True, showColumnStripes=False)
    # a table gives Google Sheets clean banding + filters on import
    ws.add_table(table)


def build_summary_sheet(wb: Workbook, rows: list[dict]) -> None:
    ws = wb.create_sheet("Summary")
    chains = sorted({r["chain"] for r in rows})
    n = len(rows) + 1  # last data row in Menu Data
    hdr = ["Chain", "Items", "Categories", "Min Price (PKR)",
           "Avg Price (PKR)", "Max Price (PKR)", "Branch Rating", "Branch Reviews", "Source"]
    ws.append(hdr)

    # meta ranges on Menu Data
    C = f"'Menu Data'!$A$2:$A${n}"   # chain
    D = f"'Menu Data'!$D$2:$D${n}"   # category
    G = f"'Menu Data'!$G$2:$G${n}"   # price
    I = f"'Menu Data'!$I$2:$I${n}"   # rating
    J = f"'Menu Data'!$J$2:$J${n}"   # reviews
    K = f"'Menu Data'!$K$2:$K${n}"   # source

    for i, chain in enumerate(chains):
        r = i + 2
        a = f"$A{r}"
        ws.cell(r, 1, chain)
        ws.cell(r, 2, f'=COUNTIF({C},{a})')
        # distinct categories for this chain: self-referencing COUNTIFS
        # denominator (>=1 for every row) so there is never a divide-by-zero.
        ws.cell(r, 3, f'=SUMPRODUCT(({C}={a})/COUNTIFS({C},{C},{D},{D}))')
        ws.cell(r, 4, f'=MINIFS({G},{C},{a})')
        ws.cell(r, 5, f'=IFERROR(AVERAGEIFS({G},{C},{a},{G},">0"),"-")')
        ws.cell(r, 6, f'=MAXIFS({G},{C},{a})')
        ws.cell(r, 7, f'=IFERROR(AVERAGEIFS({I},{C},{a},{I},">0"),"-")')
        ws.cell(r, 8, f'=MAXIFS({J},{C},{a})')
        ws.cell(r, 9, f'=IFERROR(INDEX({K},MATCH({a},{C},0)),"")')

    total_r = len(chains) + 2
    ws.cell(total_r, 1, "TOTAL")
    ws.cell(total_r, 2, f'=SUM(B2:B{total_r - 1})')
    ws.cell(total_r, 6, f'=MAX(F2:F{total_r - 1})')

    style_header(ws, len(hdr))
    widths = {"A": 24, "B": 8, "C": 11, "D": 15, "E": 15, "F": 15, "G": 9,
              "H": 11, "I": 24}
    for col, w in widths.items():
        ws.column_dimensions[col].width = w
    for row in ws.iter_rows(min_row=2, max_row=total_r, max_col=len(hdr)):
        for cell in row:
            cell.font = Font(name=FONT, size=10, color=INK)
        for idx in (3, 4, 5):
            row[idx].number_format = '#,##0'
        row[6].number_format = '0.0'
        row[7].number_format = '#,##0'
    for cell in ws[total_r]:
        cell.font = Font(name=FONT, size=10, bold=True, color=INK)
        cell.fill = PatternFill("solid", fgColor=GREEN_LIGHT)


def build_about_sheet(wb: Workbook, rows: list[dict]) -> None:
    ws = wb.create_sheet("About")
    chains = sorted({r["chain"] for r in rows})
    lines = [
        ("Islamabad Food Chains - Menu Data", ""),
        ("", ""),
        ("Generated (UTC)", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")),
        ("Chains", len(chains)),
        ("Menu items", len(rows)),
        ("City", "Islamabad, Pakistan"),
        ("Currency", "PKR"),
        ("", ""),
        ("Chains covered", ", ".join(chains)),
        ("", ""),
        ("Sources", "Official ordering APIs/sites for Broadway Pizza "
                    "(services.broadwaypizza.com.pk) and Tehzeeb Bakers "
                    "(tehzeeb.com); foodpanda.pk Islamabad-branch listings for "
                    "all other chains."),
        ("Ratings", "Vendor-level ratings & review counts from foodpanda "
                    "(per-item ratings are not published by these sources)."),
        ("Prices", "Delivery-menu prices in PKR at scrape time; Original Price "
                   "is filled only when the item was discounted."),
        ("Variations", "Multi-size items (e.g. pizzas) appear as one row per "
                       "size."),
        ("", ""),
        ("Column", "Meaning"),
        ("Chain", "Restaurant / food chain name"),
        ("Branch", "Specific Islamabad outlet the menu was read from"),
        ("Category", "Menu section as labelled by the source"),
        ("Item Name", "Dish name (with size/variation in parentheses)"),
        ("Description", "Item description where the source provides one"),
        ("Price (PKR)", "Current price"),
        ("Original Price (PKR)", "Pre-discount price, if discounted"),
        ("Rating", "Vendor rating out of 5"),
        ("Reviews", "Number of vendor reviews"),
        ("Source", "Where the row came from"),
        ("Source URL", "Direct link to the menu/page"),
        ("Scraped At", "UTC timestamp of collection"),
    ]
    for a, b in lines:
        ws.append([a, b])
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 96
    ws["A1"].font = Font(name=FONT, bold=True, size=14, color=GREEN)
    for row in ws.iter_rows(min_row=2, max_row=len(lines), max_col=2):
        row[0].font = Font(name=FONT, bold=True, size=10, color=INK)
        row[1].font = Font(name=FONT, size=10, color=INK)
        row[1].alignment = Alignment(wrap_text=True, vertical="top")
    ws["A16"].font = Font(name=FONT, bold=True, color="FFFFFF")
    ws["B16"].font = Font(name=FONT, bold=True, color="FFFFFF")
    for c in ("A16", "B16"):
        ws[c].fill = PatternFill("solid", fgColor=GREEN)


def main() -> None:
    rows = load()
    wb = Workbook()
    build_menu_sheet(wb, rows)
    build_summary_sheet(wb, rows)
    build_about_sheet(wb, rows)
    wb.move_sheet("About", -(len(wb.sheetnames)))  # About first
    wb.active = wb["Menu Data"]
    XLSX.parent.mkdir(parents=True, exist_ok=True)
    wb.save(XLSX)
    print(f"wrote {XLSX} ({len(rows)} items, {len({r['chain'] for r in rows})} chains)")


if __name__ == "__main__":
    main()
