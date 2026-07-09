"""Tehzeeb Bakers (Islamabad/Rawalpindi bakery chain) — own Magento 2 store.

Category pages at tehzeeb.com/<category>.html are server-rendered product
grids. Product detail pages are fetched (politely) for descriptions.
"""
from __future__ import annotations

import re
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from .base import MenuItem, clean_price, make_session, polite_get

BASE = "https://tehzeeb.com/"

# Discovered from the homepage nav; harvest_categories() refreshes this live.
FALLBACK_CATEGORIES = [
    "beverages", "biscuits", "bread", "burger-amp-sandwich", "burger", "cake",
    "cakes", "donut", "gifting", "kanas-ketchup", "mango-cake-seasonal",
    "nimko", "packed-items", "pastry", "pizza", "puff", "royal-biscuits",
    "salad", "snacks",
]


def harvest_categories(session: httpx.Client) -> list[str]:
    try:
        resp = polite_get(session, BASE, delay=0.2)
        cats = sorted(set(re.findall(
            r'href="https://tehzeeb\.com/([a-z0-9\-]+)(?:\.html)"', resp.text)))
        return cats or FALLBACK_CATEGORIES
    except Exception:  # noqa: BLE001
        return FALLBACK_CATEGORIES


def _fetch_description(session: httpx.Client, url: str) -> str:
    try:
        resp = polite_get(session, url, delay=0.15, timeout=25)
        soup = BeautifulSoup(resp.text, "lxml")
        
        # Try custom theme .product_description structure first
        desc_el = soup.select_one(".product_description")
        if desc_el:
            paragraphs = desc_el.select("p.product_info")
            text = " ".join(p.get_text(" ", strip=True) for p in paragraphs)
            if text:
                return text
                
        overview = soup.select_one(".product.attribute.overview, "
                                   ".product.attribute.description")
        if overview:
            text = overview.get_text(" ", strip=True)
            if text:
                return text
        meta = soup.select_one('meta[name="description"]')
        return meta.get("content", "").strip() if meta else ""
    except Exception:  # noqa: BLE001
        return ""


def scrape(raw_dir: Path | None = None, fetch_descriptions: bool = True,
           session: httpx.Client | None = None) -> list[MenuItem]:
    session = session or make_session()
    seen_urls: set[str] = set()
    items: list[MenuItem] = []

    for cat in harvest_categories(session):
        url = f"{BASE}{cat}.html"
        try:
            resp = polite_get(session, url, delay=0.25)
        except Exception:  # noqa: BLE001
            continue
        soup = BeautifulSoup(resp.text, "lxml")
        cat_label = cat.replace("-amp-", " & ").replace("-", " ").title()
        for prod in soup.select("li.product-item"):
            link = prod.select_one("a.product-item-link")
            price_el = prod.select_one("[data-price-type=finalPrice]") or \
                prod.select_one("span.price")
            old_el = prod.select_one("[data-price-type=oldPrice]")
            if not link:
                continue
            href = link.get("href", "")
            if href in seen_urls:
                continue
            seen_urls.add(href)
            name = link.get_text(strip=True)
            desc = _fetch_description(session, href) if (
                fetch_descriptions and href) else ""
            items.append(MenuItem(
                chain="Tehzeeb Bakers",
                branch="Tehzeeb Bakers - Blue Area",
                category=cat_label,
                item_name=name,
                description=desc,
                price_pkr=clean_price(price_el.get_text() if price_el else None),
                original_price_pkr=clean_price(old_el.get_text() if old_el else None),
                source="Official website (Magento)",
                source_url=href or url,
            ))
    return items
