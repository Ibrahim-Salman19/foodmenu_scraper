"""Broadway Pizza — scraped from the chain's own public menu API.

The web app at broadwaypizza.com.pk calls
services.broadwaypizza.com.pk/BroadwayAPI.aspx?Method=GetMenu&Platform=Web&City=<city>
which returns the full nested menu for that city, including discounts.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import requests

from .base import MenuItem, clean_price, make_session, polite_get

API = ("https://services.broadwaypizza.com.pk/BroadwayAPI.aspx"
       "?Method=GetMenu&Platform=Web&City=Islamabad")
MENU_PAGE = "https://broadwaypizza.com.pk/menu"


def _strip_html(text: str) -> str:
    return re.sub(r"<[^>]+>", " ", text or "")


def scrape(raw_dir: Path | None = None,
           session: httpx.Client | None = None) -> list[MenuItem]:
    session = session or make_session()
    resp = polite_get(session, API)
    data = resp.json()
    if raw_dir is not None:
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / "broadway_pizza.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    nested = data.get("Data", {}).get("NestedMenuForMobile", [])
    categories = nested[0].get("MenuCategoryList", []) if nested else []

    items: list[MenuItem] = []
    for cat in categories:
        cat_name = (cat.get("Name") or "").strip()
        for entry in cat.get("MenuItemsList", []) or []:
            name = (entry.get("Name") or "").strip()
            if not name:
                continue
            base_price = clean_price(entry.get("Price"))
            discounted = clean_price(entry.get("DiscountedPrice"))
            min_del = clean_price(entry.get("MinDeliveryPrice"))
            sizes = entry.get("MenuSizesList") or []

            def add(label: str, price, original) -> None:
                items.append(MenuItem(
                    chain="Broadway Pizza",
                    branch="Broadway Pizza - Centaurus Mall",
                    category=cat_name,
                    item_name=label,
                    description=_strip_html(entry.get("Description") or ""),
                    price_pkr=price,
                    original_price_pkr=(
                        original if original and price and original > price else None),
                    source="Official website API",
                    source_url=MENU_PAGE,
                ))

            if sizes:
                for size in sizes:
                    size_name = (size.get("Size") or size.get("Name") or "").strip()
                    label = f"{name} ({size_name})" if size_name else name
                    s_price = clean_price(size.get("DiscountedPrice")) or clean_price(
                        size.get("Price"))
                    add(label, s_price, clean_price(size.get("Price")))
            else:
                price = discounted or base_price or min_del
                add(name, price, base_price)
    return items
