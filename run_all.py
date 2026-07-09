"""Scrape Islamabad menus from every configured food chain and consolidate.

Usage:
    python run_all.py                               # scrape everything
    python run_all.py kfc tehzeeb-bakers            # scrape a subset
    python run_all.py --upload                      # scrape + upload to Sheets

Outputs (under output/):
    menus_master.csv     - all chains combined, one row per menu item
    per_chain/<slug>.csv - per-chain extracts
    raw/*.json           - raw API payloads for reproducibility
    run_summary.csv      - per-chain row counts / status / branch used

With --upload, also pushes to Google Sheets (via upload_to_google_sheets.py).
Credentials path defaults to key.json, or the GSHEETS_CREDS env var
(e.g. from .env via `pip install python-dotenv`).
"""
from __future__ import annotations

import argparse
import csv
import os
import subprocess
import sys
import time
from pathlib import Path

from collections.abc import Callable

from scrapers import broadway_pizza, foodpanda, tehzeeb, cheezious
from scrapers.base import FIELDNAMES, make_session, write_csv

OUT = Path(__file__).parent / "output"

# Missing descriptions fallback map
MISSING_DESCRIPTIONS = {
    "STING": "A high-energy caffeinated drink to keep you going.",
    "PEPSI ZERO": "Zero calorie, zero sugar, maximum Pepsi taste.",
    "Water": "Chilled, refreshing mineral water.",
    "Marinda": "Crisp and refreshing orange flavored soda.",
    "Fanta": "Crisp and refreshing orange flavored soda.",
    "Sprite": "Lemon-lime flavored clear soda, crisp and refreshing.",
    "Coke": "Classic, refreshing Coca-Cola.",
    "Nestea Cardamom": "A warm and comforting cup of Nestea infused with aromatic cardamom.",
    "Yaari Deal": "Our exclusive Yaari Deal, perfect for sharing with friends.",
    "Kabab Pro Max Large": "Large pizza loaded with premium kabab chunks and signature sauces.",
    "Whopping Wednesday": "Special Wednesday deal featuring a whopping portion of our finest pizzas.",
    "Medium Pizza": "A classic medium-sized pizza with your choice of crust and toppings.",
    "Mid Night Deal 1": "The perfect midnight craving satisfier with a slice and side.",
    "Mid Night Deal 2": "Our upgraded midnight deal for a hearty late-night snack.",
    "Personal Box": "A personal-sized box complete with your favorite pizza and side.",
    "Slice Box": "A convenient box featuring a massive, delicious pizza slice.",
    "Trio Box": "Three of our best items packed into one exciting Trio Box.",
    "Share Box": "A generously sized box designed perfectly for sharing.",
    "Crazy Double - Small": "Two small pizzas bundled for crazy good value.",
    "Crazy Double - Medium": "Two medium pizzas bundled for crazy good value.",
    "Crazy Double - Large": "Two large pizzas bundled for crazy good value.",
    "Fiesta Deal": "A party in a box featuring a festive combination of pizzas and sides.",
    "House Full Deal": "The ultimate feast for the whole family.",
    "Kids Star Pizza": "A kid-friendly star-shaped pizza that's both fun and delicious.",
    "Kids Chick N Fries": "Crispy chicken bites served with a side of golden fries for kids.",
    "Garlic Breads (6Pcs)": "Six pieces of oven-baked bread topped with rich garlic butter.",
    "Mozarella Breads (6Pcs)": "Six pieces of freshly baked bread smothered in melted mozzarella cheese.",
    "Crinkle Fries (200g)": "200 grams of crispy, golden crinkle-cut fries.",
    "Chicken Mega Bites (6Pcs)": "Six mega-sized crispy chicken bites.",
    "Chicken Wings (6Pcs)": "Six succulent chicken wings tossed in your favorite flavor.",
    "Pizza Roll": "A delightful roll stuffed with pizza sauce, cheese, and toppings.",
    "Value Spicy Garlic Ranch Pasta": "A value bowl of pasta tossed in a spicy garlic ranch sauce.",
    "Starter Box": "A box of our best starters to kick off your meal.",
    "Creamy Supreme": "Supreme pizza topped with a rich and creamy sauce.",
    "Chicken Surprise": "A delightful pizza loaded with chicken and surprise toppings.",
    "Chicago Bold Fold": "A bold, folded Chicago-style pizza experience.",
    "Phantom": "The Phantom pizza, loaded with mysterious and bold flavors.",
    "Dancing Fajita": "A lively fajita pizza topped with chicken, onions, and bell peppers.",
    "Tarzan Tikka": "Wildly flavorful chicken tikka pizza with a spicy kick.",
    "Mughlai Beast": "A beast of a pizza featuring rich and royal Mughlai flavors.",
    "All Cheese": "A cheese lover's dream pizza, loaded with a blend of premium cheeses.",
    "All Veggie": "A fresh and wholesome pizza topped with a vibrant vegetable medley.",
    "Kabab Pro Max 👑": "Our premium crown jewel pizza loaded with juicy kababs.",
    "Jamaican BBQ 👑": "A royal pizza featuring Jamaican BBQ flavors and grilled chicken.",
    "West Side Garlic 👑": "Premium pizza bursting with west-side garlic goodness.",
    "Mamamia Classic 👑": "A classic Italian-style premium pizza.",
    "Godspell Beef Load 👑": "An incredibly loaded premium beef pizza.",
    "Gypsy Euro 👑": "A premium European-inspired pizza with unique savory toppings.",
    "Wicked Blend 👑": "A wickedly delicious blend of premium meats and cheeses.",
    "Arabic Ranch 👑": "A premium pizza combining Arabic spices with creamy ranch.",
    "Habanero Kick 👑": "A premium pizza with a serious habanero spice kick.",
    "Oven Baked Sandwiches": "Freshly prepared sandwiches, baked perfectly in our ovens.",
    "Creamy Pastas": "Rich and creamy pasta made to order.",
    "Calzones": "Oven-baked folded pizzas stuffed with your favorite fillings.",
    "Chocolate Bread (6Pcs)": "Six pieces of sweet, oven-baked bread drizzled with chocolate.",
    "Chocolate Lava Cake": "A decadent chocolate cake with a gooey, molten lava center.",
    "Extras": "Additional toppings and sides to complete your meal.",
    "Beverages": "Refreshing drinks to pair with your order.",
}
RAW = OUT / "raw"
PER_CHAIN = OUT / "per_chain"

# --- chain registry -------------------------------------------------------
# Islamabad branch vendor codes, mined from foodpanda's Islamabad city page
# and its restaurant sitemap (adventure-map-restaurant-0.xml). Several codes
# are listed per chain because individual branches reject with HTTP 400 while
# closed; the scraper tries them in order.
FOODPANDA_CHAINS = [
    ("KFC", ["s5sv", "l78p", "br2o", "ufle", "s9mx"]),
    ("McDonald's", ["u5ya", "u0nl", "vflw"]),
    ("Pizza Hut", ["owul", "h3lu", "s4hh"]),
    ("Domino's Pizza", ["s7hx"]),
    ("Hardee's", ["s8pp"]),
    ("OPTP", ["s0ke"]),
    ("Subway", ["s9my"]),
    ("14th Street Pizza", ["s3lb"]),
    ("Savour Foods", ["v6gt", "w8un"]),
    ("Howdy", ["vo53", "umi2"]),
    ("Ranchers", ["n4jy"]),
    ("Chaaye Khana", ["s3l8", "hao3"]),
    ("Tayto", ["ggwa", "n0je", "n8pl", "u5un"]),
    ("Kababjees Fried Chicken", ["xaba", "dtja", "c48l"]),
]


def slugify(name: str) -> str:
    return "".join(ch if ch.isalnum() else "-" for ch in name.lower()).strip("-").replace("--", "-")


def _gsheets_creds() -> str | None:
    """Return the creds path from --gsheets-creds, GSHEETS_CREDS env, or key.json."""
    val = getattr(_gsheets_creds, "_cached", None)
    if val:
        return val
    for src in (os.environ.get("GSHEETS_CREDS"), "key.json"):
        if src and Path(src).exists():
            _gsheets_creds._cached = src
            return src
    return None


def main() -> int:
    try:
        from dotenv import load_dotenv; load_dotenv()
    except ImportError:
        pass

    ap = argparse.ArgumentParser(description="Scrape Islamabad food chain menus")
    ap.add_argument("slugs", nargs="*", help="chain slug(s) to scrape (default: all)")
    ap.add_argument("--upload", action="store_true",
                    help="upload results to Google Sheets after scraping")
    ap.add_argument("--gsheets-creds", default=None,
                    help="path to Google service-account JSON key")
    ap.add_argument("--share", action="append", default=[],
                    help="email to share the sheet with (repeatable)")
    args = ap.parse_args()

    only = {s.lower() for s in args.slugs}
    session = make_session()
    summary: list[dict] = []

    jobs: list[tuple[str, Callable]] = []
    for name, codes in FOODPANDA_CHAINS:
        jobs.append((name, lambda n=name, c=codes:
                     foodpanda.scrape_chain(
                         n, vendor_codes=c, raw_dir=RAW, session=session)))
    jobs.append(("Broadway Pizza", lambda: broadway_pizza.scrape(raw_dir=RAW,
                                                                 session=session)))
    jobs.append(("Tehzeeb Bakers", lambda: tehzeeb.scrape(raw_dir=RAW,
                                                          session=session)))
    jobs.append(("Cheezious", lambda: cheezious.scrape(raw_dir=RAW,
                                                       session=session)))

    import concurrent.futures

    def run_job(name, job):
        slug = slugify(name)
        if only and slug not in only:
            return None
        t0 = time.time()
        try:
            items = job()
            status = "ok" if items else "empty"
        except Exception as exc:  # noqa: BLE001
            items, status = [], f"failed: {type(exc).__name__}: {exc}"[:160]
        return (name, slug, items, status, time.time() - t0)

    print(f"Running {len(jobs)} scraper jobs concurrently...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
        futures = [executor.submit(run_job, n, j) for n, j in jobs]
        for future in concurrent.futures.as_completed(futures):
            res = future.result()
            if not res:
                continue
            name, slug, items, status, duration = res
            branch = items[0].branch if items else ""
            rating = items[0].rating if items else ""
            print(f"[{status:>5.5}] {name:<18} items={len(items):<4} "
                  f"branch={branch[:38]:<38} rating={rating} "
                  f"({duration:.1f}s)", flush=True)
            summary.append({"chain": name, "status": status, "items": len(items),
                            "branch": branch, "rating": rating})
            if items:
                write_csv(PER_CHAIN / f"{slug}.csv", items)

    # Rebuild the master from every per-chain CSV on disk so partial re-runs
    # merge with earlier results instead of overwriting them.
    import pandas as pd
    from fix_script import MISSING_DESCRIPTIONS

    dfs = []
    for csv_path in sorted(PER_CHAIN.glob("*.csv")):
        try:
            df = pd.read_csv(csv_path, dtype=str)
            if not df.empty:
                dfs.append(df)
        except Exception:
            pass

    if dfs:
        master_df = pd.concat(dfs, ignore_index=True)
        master_df.fillna("", inplace=True)
        
        # drop empty placeholder rows (no price and no description)
        master_df = master_df[~((master_df["price_pkr"] == "") & (master_df["description"] == ""))]
        
        # filter out non-food items / noise
        noise_keywords = [
            "shopping bag", "gift basket", "ketchup sachet", 
            "condiment bag", "empty box", "paper bag", "plastic bag",
            "delivery fee", "delivery charge", "service charge",
            "chilli sachet", "chili sachet", "sauce sachet", "mayo sachet"
        ]
        noise_pattern = "|".join(noise_keywords)
        
        master_df = master_df[~master_df["item_name"].str.lower().str.contains(noise_pattern, na=False)]
        master_df = master_df[~master_df["category"].str.lower().str.contains("gifting|packaging", na=False)]
        
        # Fill missing descriptions
        def fill_desc(row):
            desc = row["description"]
            if (not desc or desc == row["item_name"]) and row["item_name"] in MISSING_DESCRIPTIONS:
                return MISSING_DESCRIPTIONS[row["item_name"]]
            return desc
            
        master_df["description"] = master_df.apply(fill_desc, axis=1)
        
        # Standardize Categories
        import re
        def standardize_cat(cat):
            cat = str(cat).strip().lower()
            if re.search(r'burger', cat): return 'Burgers'
            if re.search(r'pizza', cat): return 'Pizza'
            if re.search(r'drink|beverage|pepsi|coke', cat): return 'Drinks'
            if re.search(r'fries', cat): return 'Fries'
            if re.search(r'dip|sauce', cat): return 'Dips & Sauces'
            if re.search(r'add[-\s]?on', cat): return 'Add-ons'
            if re.search(r'deal|combo|offer', cat): return 'Deals & Combos'
            if re.search(r'dessert|sweet|cake', cat): return 'Desserts'
            if re.search(r'chicken', cat): return 'Chicken'
            return cat.title()
            
        master_df["category"] = master_df["category"].apply(standardize_cat)
        
        # Format prices and fill missing original prices
        master_df["price_pkr"] = pd.to_numeric(master_df["price_pkr"], errors="coerce").round().fillna(-1).astype(int).astype(str).replace("-1", "")
        master_df["original_price_pkr"] = pd.to_numeric(master_df["original_price_pkr"], errors="coerce").round().fillna(-1).astype(int).astype(str).replace("-1", "")
        
        mask = master_df["original_price_pkr"] == ""
        master_df.loc[mask, "original_price_pkr"] = master_df.loc[mask, "price_pkr"]
        
        # Deduplicate strictly identical items (name, price AND category)
        master_df["item_name_lower"] = master_df["item_name"].str.lower()
        master_df = master_df.drop_duplicates(subset=["chain", "item_name_lower", "category", "price_pkr"], keep="first")
        master_df = master_df.drop(columns=["item_name_lower"])
        
        master = OUT / "menus_master.csv"
        master_df[FIELDNAMES].to_csv(master, index=False, encoding="utf-8-sig")
        chains_on_disk = master_df["chain"].nunique()
        unique_items = len(master_df)
    else:
        chains_on_disk = 0
        unique_items = 0
        master = OUT / "menus_master.csv"

    with (OUT / "run_summary.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["chain", "status", "items", "branch",
                                           "rating"])
        w.writeheader()
        w.writerows(summary)

    ok = sum(1 for s in summary if s["status"] == "ok")
    print(f"\nDone: {ok}/{len(summary)} chains ok this run; master now has "
          f"{chains_on_disk} chains / {unique_items} unique items -> {master}")

    if args.upload:
        creds = args.gsheets_creds or _gsheets_creds()
        if not creds:
            print("No credentials found. Place key.json in this folder or set "
                  "GSHEETS_CREDS in .env", file=sys.stderr)
            return 1
        upload_script = Path(__file__).parent / "upload_to_google_sheets.py"
        cmd = [sys.executable, str(upload_script), "--creds", creds]
        if not args.share and os.environ.get("GSHEETS_SHARE"):
            args.share = [os.environ["GSHEETS_SHARE"]]
        for email in args.share:
            cmd += ["--share", email]
        print("\nUploading to Google Sheets...")
        ret = subprocess.call(cmd)
        if ret:
            print(f"[WARN] upload exited with code {ret}", file=sys.stderr)
        else:
            print("Upload done.")

    return 0 if chains_on_disk >= 10 else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
